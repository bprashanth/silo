"""One read-only WhatsApp linked device per person, started only when needed (docs/server.md).

The container (main.go, image bprashanth/silo-wa-sync:<VERSION>, the same one setup.sh pulls) runs in three short-lived ways:
  link    while the person links on the setup page; exits once history has arrived (or after 15 minutes)
  fetch   `--once` before a sync: connect, take what WhatsApp queued while it was off, save snapshot.json, exit
  forget  `--logout` on /disconnect: unlink the device, then its folder is deleted

Its folder holds the linked-device keys and is never mounted into the core container, where model-written SQL
runs. Only snapshot.json is, read-only, for the length of a sync:
  <state>/wa/<tester_id>/whatsmeow.db     the keys (0700 folder)
  <state>/wa/<tester_id>/snapshot.json    the last 14 days of messages, groups and one-to-one chats
  <state>/wa/<tester_id>/groups.json      the same, groups only: the only WhatsApp file core ever sees
  <state>/wa/<tester_id>/link.json        the local port and page token while linking
"""
import json
import os
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
IMAGE = os.environ.get('IDLI_WA_IMAGE') or 'bprashanth/silo-wa-sync:' + (HERE / 'VERSION').read_text().strip()
DAYS = 14
LINK_MAX = '15m'
LINK_QUIET = '45s'
FETCH_TIMEOUT = 180
IN_CONTAINER_SNAPSHOT = '/run/idli/whatsapp-snapshot.json'


def folder(tester):
    """<state>/wa/<tester_id>, next to <state>/testers/<tester_id> (the sandbox), never inside it."""
    return Path(tester['sandbox_dir']).resolve().parents[1] / 'wa' / tester['tester_id']


def snapshot(tester):
    return folder(tester) / 'snapshot.json'


def groups_snapshot(tester):
    """Write groups.json (snapshot.json without one-to-one chats) and return its path. Only groups are offered
    and synced: a person's DMs never reach the core container."""
    src, dst = snapshot(tester), folder(tester) / 'groups.json'
    data = json.loads(src.read_text())
    data['dms'] = []
    tmp = dst.with_suffix('.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(data, f)
    os.replace(tmp, dst)
    return dst


def linked(tester):
    """A device has been linked here (it may since have been unlinked from the phone; a fetch finds out)."""
    return (folder(tester) / 'whatsmeow.db').is_file() and snapshot(tester).is_file()


def _name(tester):
    return f"silo-wa-{tester['tester_id']}"


def _docker(*args, timeout=60):
    return subprocess.run(['docker', *args], capture_output=True, text=True, timeout=timeout)


def running(tester):
    p = _docker('ps', '-q', '--filter', f'name=^{_name(tester)}$')
    return bool(p.stdout.strip())


def _base(tester, d):
    return ['run', '--rm', '--name', _name(tester), '--user', f'{os.getuid()}:{os.getgid()}',
            '--read-only', '--tmpfs', '/tmp', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--memory', '256m',
            '-v', f'{d}:/state']


def _free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def start_link(tester):
    """Start the linking container if it isn't running. Returns its link info."""
    d = folder(tester)
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    info_p = d / 'link.json'
    if running(tester) and info_p.is_file():
        return json.loads(info_p.read_text())
    port = _free_port()
    (d / 'url').unlink(missing_ok=True)
    p = _docker(*_base(tester, d), '-d', '-p', f'127.0.0.1:{port}:18766', IMAGE, '--state', '/state',
                '--days', str(DAYS), '--public-base', f'http://127.0.0.1:{port}',
                '--max-run', LINK_MAX, '--exit-when-linked', LINK_QUIET)
    if p.returncode:
        raise RuntimeError('WhatsApp linking could not start')
    for _ in range(50):
        if (d / 'url').is_file():
            break
        time.sleep(0.1)
    url = (d / 'url').read_text().strip()
    info = {'port': port, 'base': url}
    fd = os.open(info_p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(info, f)
    return info


def _call(tester, path, body=None, timeout=5):
    info = json.loads((folder(tester) / 'link.json').read_text())
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(info['base'] + path, data, {'Content-Type': 'application/json'} if data else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def link_status(tester):
    """What the setup page shows: the QR code and phone code while linking, counts once linked."""
    if running(tester) and (folder(tester) / 'link.json').is_file():
        try:
            st = _call(tester, '/status')
            st['linking'] = True
            return st
        except (OSError, ValueError, urllib.error.URLError):
            return {'linking': True, 'status': 'starting', 'paired': False}
    if linked(tester):
        groups = list_chats(snapshot(tester))
        return {'linking': False, 'paired': True, 'status': 'linked', 'window_days': DAYS,
                'groups': len(groups), 'messages': sum(c['messages'] for c in groups)}
    return {'linking': False, 'paired': False, 'status': 'not linked'}


def pair_phone(tester, phone):
    return _call(tester, '/pair-phone', {'phone': phone}, timeout=30)


def fetch(tester):
    """Before a sync: bring snapshot.json up to date. Returns '' or a reason for the person."""
    if not linked(tester):
        return 'Link WhatsApp on the setup page first.'
    if running(tester):
        return ''  # still linking: it keeps snapshot.json current itself
    d = folder(tester)
    try:
        p = _docker(*_base(tester, d), IMAGE, '--state', '/state', '--days', str(DAYS), '--once',
                    '--once-timeout', '120s', timeout=FETCH_TIMEOUT)
    except subprocess.TimeoutExpired:
        _docker('rm', '-f', _name(tester))
        return 'WhatsApp took too long to answer.'
    if p.returncode in (3, 4):  # 3: never finished linking; 4: unlinked from the phone
        (d / 'whatsmeow.db').unlink(missing_ok=True)
        return ('WhatsApp unlinked this device. Link it again on the setup page.' if p.returncode == 4
                else 'Link WhatsApp on the setup page first.')
    if p.returncode:
        return 'WhatsApp could not be reached.'
    return ''


def forget(tester):
    """On /disconnect: unlink the device from WhatsApp and delete its folder."""
    d = folder(tester)
    if not d.exists():
        return
    _docker('rm', '-f', _name(tester))
    if (d / 'whatsmeow.db').is_file():
        try:
            _docker(*_base(tester, d), IMAGE, '--state', '/state', '--logout', timeout=60)
        except subprocess.TimeoutExpired:
            _docker('rm', '-f', _name(tester))
    if d.parent.name == 'wa':
        shutil.rmtree(d, ignore_errors=True)


def list_chats(snapshot_path, groups_only=True):
    """Group names and message counts from a snapshot.json (one-to-one chats too only if groups_only=False)."""
    p = Path(snapshot_path).expanduser() if snapshot_path else None
    if not p or not p.is_file():
        return []
    try:
        data = json.loads(p.read_text())
    except (OSError, ValueError):
        return []
    out = []
    for kind, key in (('group', 'groups'), ('dm', 'dms'))[:1 if groups_only else 2]:
        for item in data.get(key) or []:
            name = (item.get('name') or '').strip()
            cnt = int(item.get('fetched') or len(item.get('rows') or item.get('messages') or []))
            if name and cnt > 0:
                out.append({'name': name, 'kind': kind, 'messages': cnt, 'active_at': item.get('active_at') or ''})
    out.sort(key=lambda x: (0 if x['kind'] == 'group' else 1, -x['messages'], x['name'].lower()))
    return out
