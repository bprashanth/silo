"""Silo's API for clients such as the desktop app: pair a computer through Signal, then run `idli` in that tester's
own container. The contract is the `idli` command itself (docs/clients.md); this service only carries it.

  POST /v1/pair/start   {"label": "Asha's laptop"}       -> {"pair_id", "code", "poll", "expires_at", "say"}
  POST /v1/pair/claim   {"pair_id", "poll"}              -> 202 pending | 200 {"token", "google_email"} | 410
  POST /v1/idli         {"args": ["list", "mail", ...]}  -> {"exit", "stdout", "stderr"}   (Authorization: Bearer)
  POST /v1/sync                                          -> 202 {"state": "running", ...} | 400 {"state": "refused"}
  GET  /v1/sync                                          -> {"state": never|running|done|failed|interrupted, ...}
  GET  /v1/version                                       -> the core's `idli version -o json`
  GET  /v1/health

Pairing: the person sends `pair <code>` to Idli on Signal (bridges/signal, multi-tester mode). Only an active
tester (set up and confirmed through bridges/onboard) can pair, and the device token maps to that tester alone.

Each call runs in a fresh container that mounts only that tester's sandbox folder (`--runner docker`, the
default), so a model-written `idli query` cannot read another tester's files. `--runner local` runs core/idli as a
subprocess with no such wall: for tests and a single-owner DGX only.

  python3 -m bridges.api.server --state ~/.local/share/silo-onboard --port 18771
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from bridges.api import sync
from bridges.api.sync import IN_CONTAINER_CLIENT
from bridges.onboard.store import OnboardStore

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / 'core' / 'idli'
IMAGE = 'silo-core:' + ((ROOT / 'core' / 'VERSION').read_text().strip() if (ROOT / 'core' / 'VERSION').exists() else 'dev')
# Verbs a paired computer may run. `sync` is left out: syncing goes through the onboarding page, which picks the
# tester's scope (and Google tokens are not this service's to hand out).
VERBS = {'list', 'count', 'get', 'help', 'explain', 'describe', 'read', 'summarise', 'summarize', 'define', 'judge',
         'query', 'view', 'draft', 'ask', 'date', 'version'}
MAX_ARGS, MAX_ARG = 64, 4000
TIMEOUT = 600
MODEL_ENV = ('IDLI_9B_URL', 'IDLI_9B_BF16_URL', 'IDLI_EMBED_URL', 'IDLI_RERANK_URL', 'IDLI_MAPPER')


class Config:
    def __init__(self, store, runner='docker', image=IMAGE, cli=CLI, timeout=TIMEOUT):
        self.store, self.runner, self.image, self.cli, self.timeout = store, runner, image, Path(cli), timeout


def check_args(args):
    if not isinstance(args, list) or not args or not all(isinstance(a, str) for a in args):
        return 'args must be a non-empty list of strings'
    if len(args) > MAX_ARGS or any(len(a) > MAX_ARG for a in args):
        return 'too many or too long arguments'
    verb = next((a for a in args if not re.fullmatch(r'-v+', a)), '')
    if verb not in VERBS:
        return f'`{verb}` is not available from a paired computer' + (
            ' (POST /v1/sync syncs the scope chosen on the setup page)' if verb == 'sync' else '')
    return ''


def tester_env(tester, inside):
    """The environment core/idli sees for this tester. `inside` is the sandbox path as the process sees it."""
    # IDLI_JUDGE: the local 9B labels rows. Hosted Clef would see real people's records (docs/privacy.agent.md).
    env = {'IDLI_SANDBOX': inside, 'IDLI_CHIPS': '0', 'IDLI_JUDGE': 'nine_compressed', 'HOME': inside + '/.home',
           'IDLI_GOOGLE_CONFIG': inside + '/.google', 'PYTHONDONTWRITEBYTECODE': '1'}
    if tester.get('google_email'):
        env['IDLI_GOOGLE_ACCOUNT'] = tester['google_email']
    env.update({k: os.environ[k] for k in MODEL_ENV if os.environ.get(k)})
    return env


def run_idli(cfg, tester, args, google_client=None, wa_snapshot=None, timeout=None):
    """Run `idli <args>` for this tester: in a fresh container that mounts only their sandbox (docker), or as a
    subprocess (local, tests only). `google_client` (a host path) is the OAuth client a sync refreshes tokens with;
    it is mounted read-only for that call alone (bridges/api/sync.py). `wa_snapshot` (a host path) likewise: the
    person's WhatsApp snapshot.json, never the folder with their WhatsApp keys (bridges/whatsapp/workspace.py)."""
    from bridges.whatsapp.workspace import IN_CONTAINER_SNAPSHOT
    sbx = Path(tester['sandbox_dir']).resolve()
    if cfg.store.sandboxes_dir not in sbx.parents:
        raise RuntimeError('sandbox outside the onboarding state')
    for d in (sbx / '.home', sbx / '.google'):
        d.mkdir(parents=True, exist_ok=True, mode=0o700)
    if cfg.runner == 'local':
        env = {'PATH': os.environ.get('PATH', '/usr/bin:/bin'), **tester_env(tester, str(sbx))}
        if google_client:
            env['IDLI_GOOGLE_CLIENT_FILE'] = str(google_client)
        cmd = [str(cfg.cli), *(str(wa_snapshot) if a == IN_CONTAINER_SNAPSHOT else a for a in args)]
    else:
        env = None
        e = tester_env(tester, '/sandbox')
        mounts = ['-v', f'{sbx}:/sandbox']
        if google_client:
            e['IDLI_GOOGLE_CLIENT_FILE'] = IN_CONTAINER_CLIENT
            mounts += ['-v', f'{Path(google_client).resolve()}:{IN_CONTAINER_CLIENT}:ro']
        if wa_snapshot:
            mounts += ['-v', f'{Path(wa_snapshot).resolve()}:{IN_CONTAINER_SNAPSHOT}:ro']
        cmd = ['docker', 'run', '--rm', '-i', '--network', 'host', '--read-only', '--tmpfs', '/tmp',
               '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--pids-limit', '256',
               '--memory', '4g', '--user', f'{os.getuid()}:{os.getgid()}',
               '--name', f"silo-core-{tester['tester_id']}-{time.time_ns()}",
               *mounts, *sum((['-e', f'{k}={v}'] for k, v in e.items()), []),
               cfg.image, *args]
    p = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                       timeout=timeout or cfg.timeout)
    return {'exit': p.returncode, 'stdout': p.stdout, 'stderr': p.stderr[-4000:]}


def core_version(cfg):
    cmd = [str(cfg.cli), 'version', '-o', 'json'] if cfg.runner == 'local' else \
        ['docker', 'run', '--rm', '--network', 'none', '--read-only', cfg.image, 'version', '-o', 'json']
    return json.loads(subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout)


def make_handler(cfg):
    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # no request bodies or tokens in the log
            sys.stderr.write(f'{self.command} {self.path.split("?")[0]} {args[1] if len(args) > 1 else ""}\n')

        def _json(self, obj, status=HTTPStatus.OK):
            b = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(b)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(b)

        def _body(self):
            n = int(self.headers.get('Content-Length') or 0)
            if n > 1_000_000:
                raise ValueError('body too large')
            return json.loads(self.rfile.read(n) or b'{}')

        def _tester(self):
            auth = self.headers.get('Authorization') or ''
            return cfg.store.tester_for_device(auth[7:].strip() if auth.startswith('Bearer ') else '')

        def do_GET(self):
            if self.path == '/v1/sync':
                tester = self._tester()
                if not tester:
                    return self._json({'error': 'not paired, or the pairing was removed'}, HTTPStatus.UNAUTHORIZED)
                return self._json(sync.status(tester))
            if self.path == '/v1/health':
                return self._json({'ok': True})
            if self.path == '/v1/version':
                try:
                    return self._json(core_version(cfg))
                except (ValueError, OSError, subprocess.SubprocessError):
                    return self._json({'error': 'core unavailable'}, HTTPStatus.SERVICE_UNAVAILABLE)
            return self._json({'error': 'not found'}, HTTPStatus.NOT_FOUND)

        def do_POST(self):
            try:
                body = self._body()
            except ValueError:
                return self._json({'error': 'bad JSON'}, HTTPStatus.BAD_REQUEST)
            if self.path == '/v1/pair/start':
                p = cfg.store.start_device_pairing(str(body.get('label') or ''))
                return self._json({**p, 'say': f"Send /pair {p['code']} to Idli on Signal."})
            if self.path == '/v1/pair/claim':
                state, got = cfg.store.claim_device_pairing(str(body.get('pair_id') or ''), str(body.get('poll') or ''))
                if state == 'pending':
                    return self._json({'status': 'pending'}, HTTPStatus.ACCEPTED)
                if state != 'ok':
                    return self._json({'status': 'expired'}, HTTPStatus.GONE)
                t = got['tester']
                return self._json({'status': 'ok', 'token': got['token'], 'device_id': got['device_id'],
                                   'google_email': t.get('google_email') or '', 'label': t.get('label') or ''})
            if self.path == '/v1/sync':
                tester = self._tester()
                if not tester:
                    return self._json({'error': 'not paired, or the pairing was removed'}, HTTPStatus.UNAUTHORIZED)
                st = sync.start(cfg, tester, run_idli)
                return self._json(st, HTTPStatus.BAD_REQUEST if st['state'] == 'refused' else HTTPStatus.ACCEPTED)
            if self.path == '/v1/idli':
                tester = self._tester()
                if not tester:
                    return self._json({'error': 'not paired, or the pairing was removed'}, HTTPStatus.UNAUTHORIZED)
                err = check_args(body.get('args'))
                if err:
                    return self._json({'error': err}, HTTPStatus.BAD_REQUEST)
                try:
                    return self._json(run_idli(cfg, tester, body['args']))
                except subprocess.TimeoutExpired:
                    return self._json({'error': 'Idli timed out'}, HTTPStatus.GATEWAY_TIMEOUT)
                except (OSError, RuntimeError):
                    return self._json({'error': 'could not run Idli'}, HTTPStatus.INTERNAL_SERVER_ERROR)
            return self._json({'error': 'not found'}, HTTPStatus.NOT_FOUND)
    return H


def start_server(cfg, host='127.0.0.1', port=18771):
    return ThreadingHTTPServer((host, port), make_handler(cfg))


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('--state', default=os.environ.get('IDLI_ONBOARD_STATE', '~/.local/share/silo-onboard'))
    a.add_argument('--host', default='127.0.0.1')
    a.add_argument('--port', type=int, default=18771)
    a.add_argument('--runner', choices=['docker', 'local'], default='docker')
    a.add_argument('--image', default=IMAGE)
    o = a.parse_args()
    os.umask(0o077)
    srv = start_server(Config(OnboardStore(o.state), o.runner, o.image), o.host, o.port)
    print(f'silo api on {o.host}:{o.port} ({o.runner}{", " + o.image if o.runner == "docker" else ""})', flush=True)
    srv.serve_forever()


if __name__ == '__main__':
    main()
