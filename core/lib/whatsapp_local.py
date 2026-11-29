"""`idli sync whatsapp` on your own computer: link WhatsApp once, then each sync fetches what's new.

It uses silo's read-only WhatsApp container (bridges/whatsapp, needs Docker) the way silo's server does
(docs/sandboxes.md), only while linking or syncing, never left running:
  not linked yet   start it in linking mode, print the page with the QR code (or an 8-digit code with --phone),
                   wait until history has arrived
  linked           `--once`: connect, take what WhatsApp queued while it was off, save snapshot.json, exit
The keys and snapshot.json stay in IDLI_WHATSAPP_STATE (default ~/idli-insights/whatsapp), outside the sandbox.
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

WA_DIR = Path(__file__).resolve().parents[2] / 'bridges' / 'whatsapp'
NAME = 'idli-wa-local'
LINK_WAIT = 15 * 60


def state():
    return Path(os.environ.get('IDLI_WHATSAPP_STATE') or '~/idli-insights/whatsapp').expanduser()


def image():
    return 'silo-wa-sync:' + (WA_DIR / 'VERSION').read_text().strip()


def _docker(*args, timeout=60):
    return subprocess.run(['docker', *args], capture_output=True, text=True, timeout=timeout)


def _tell(msg):
    print(msg, file=sys.stderr, flush=True)


def _running():
    return bool(_docker('ps', '-q', '--filter', f'name=^{NAME}$').stdout.strip())


def _base(d):
    return ['run', '--rm', '--name', NAME, '--user', f'{os.getuid()}:{os.getgid()}', '--read-only', '--tmpfs', '/tmp',
            '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--memory', '256m', '-v', f'{d}:/state']


def ensure_image():
    if not shutil.which('docker') or _docker('info', timeout=30).returncode:
        raise ValueError('Syncing WhatsApp needs Docker running on this computer.')
    if _docker('image', 'inspect', image()).returncode == 0:
        return
    if not (WA_DIR / 'main.go').is_file():
        raise ValueError(f'The WhatsApp reader ({image()}) is missing and its source isn\'t in {WA_DIR}.')
    _tell('Building the WhatsApp reader (one time, a few minutes)...')
    if _docker('build', '-q', '-t', image(), str(WA_DIR), timeout=1800).returncode:
        raise ValueError('Building the WhatsApp reader failed. Try: docker build -t ' + image() + ' ' + str(WA_DIR))


def fetch(d):
    p = _docker(*_base(d), image(), '--state', '/state', '--once', '--once-timeout', '120s', timeout=180)
    if p.returncode == 3:  # linking was never finished
        return False
    if p.returncode == 4:
        (d / 'whatsmeow.db').unlink(missing_ok=True)
        raise ValueError('WhatsApp unlinked this computer. Run `idli sync whatsapp` again to link it.')
    if p.returncode:
        raise ValueError('WhatsApp could not be reached. Try again in a minute.')
    return True


def link(d, phone=None, wait=LINK_WAIT):
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    (d / 'url').unlink(missing_ok=True)
    p = _docker(*_base(d), '-d', '-p', f'127.0.0.1:{port}:18766', image(), '--state', '/state',
                '--public-base', f'http://127.0.0.1:{port}', '--max-run', '15m', '--exit-when-linked', '45s')
    if p.returncode:
        raise ValueError('WhatsApp linking could not start.')
    for _ in range(50):
        if (d / 'url').is_file():
            break
        time.sleep(0.1)
    url = (d / 'url').read_text().strip()
    _tell(f'To link WhatsApp, open this page and scan the QR code\n'
          f'(in WhatsApp: Linked devices, then Link a device):\n\n    {url}\n\n'
          f'On another computer: ssh -L {port}:127.0.0.1:{port} <this computer>, then open the page there.\n'
          f'Or run `idli sync whatsapp --phone <your number with country code>` for an 8-digit code instead.')
    if phone:
        req = urllib.request.Request(url + '/pair-phone', json.dumps({'phone': phone}).encode(),
                                     {'Content-Type': 'application/json'})
        time.sleep(2)
        with urllib.request.urlopen(req, timeout=30) as r:
            got = json.load(r)
        if got.get('pair_code'):
            _tell(f"\nOr enter this code in WhatsApp (Linked devices, Link with phone number instead):\n\n"
                  f"    {got['pair_code']}\n")
        else:
            _tell(got.get('pair_error') or 'No phone code came back; use the page.')
    _tell('Waiting (up to 15 minutes)...')
    end, said = time.time() + wait, False
    try:
        while time.time() < end and _running():
            if not said and (d / 'whatsmeow.db').is_file() and (d / 'snapshot.json').is_file():
                _tell('Linked. Fetching your recent messages...')
                said = True
            time.sleep(2)
    except KeyboardInterrupt:  # don't leave the linking container behind
        _docker('rm', '-f', NAME)
        raise
    if _running():
        _docker('rm', '-f', NAME)
    if not (d / 'snapshot.json').is_file():
        raise ValueError('WhatsApp wasn\'t linked. Run `idli sync whatsapp` again to get a fresh page.')


def ensure_snapshot(phone=None):
    """Link if needed, else fetch what's new. Returns the snapshot.json path for `sync whatsapp` to read."""
    d = state()
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    ensure_image()
    if _running():
        raise ValueError('WhatsApp is already linking or syncing on this computer (container idli-wa-local).')
    if not ((d / 'whatsmeow.db').is_file() and (d / 'snapshot.json').is_file() and fetch(d)):
        link(d, phone)
    return d / 'snapshot.json'
