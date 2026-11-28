"""Desktop pairing through Signal and the per-tester `idli` API (bridges/api, bridges/onboard, bridges/signal).

Fast tests use a stub core and the local runner. The container test runs the real core image (silo-core:<VERSION>)
and checks that one tester's `idli query` cannot read another tester's sandbox; it is skipped without Docker.
"""
import json
import os
import shutil
import stat
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from bridges.api.server import IMAGE, Config, check_args, start_server
from bridges.onboard.store import OnboardStore
from bridges.signal.bridge import handle_multi_turn

BASE = 'https://silo.example'


def active_tester(store, aci, email):
    """Onboard a tester the way the Signal and web flow does, up to `confirm <code>`."""
    tok, tester = store.create_setup_session(aci)
    store.update_tester(tester['tester_id'], google_email=email)
    code = store.issue_confirm_code(tok)
    t, err = store.confirm_from_signal(aci, code)
    assert not err, err
    return t


class Api(unittest.TestCase):
    runner = 'local'

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.store = OnboardStore(self.tmp / 'state')
        stub = self.tmp / 'idli'
        stub.write_text('#!/bin/sh\nif [ "$1" = version ]; then echo \'{"core": "0.6.0", "contract": 1, "commit": null}\'; '
                        'exit 0; fi\necho "sandbox=$IDLI_SANDBOX account=$IDLI_GOOGLE_ACCOUNT args=$*"\n')
        stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
        self.srv = start_server(Config(self.store, runner='local', cli=stub), port=0)
        self.url = f'http://127.0.0.1:{self.srv.server_address[1]}'
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def call(self, path, body=None, token=None):
        req = urllib.request.Request(self.url + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={'Content-Type': 'application/json',
                                              **({'Authorization': 'Bearer ' + token} if token else {})})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def pair(self, aci, label='test laptop'):
        _, p = self.call('/v1/pair/start', {'label': label})
        self.assertEqual(self.call('/v1/pair/claim', {'pair_id': p['pair_id'], 'poll': p['poll']})[0], 202)
        reply = handle_multi_turn(self.store, aci, f"pair {p['code']}", BASE)
        self.assertIn('Paired test laptop', reply)
        st, got = self.call('/v1/pair/claim', {'pair_id': p['pair_id'], 'poll': p['poll']})
        self.assertEqual(st, 200)
        # the token is handed out once
        self.assertEqual(self.call('/v1/pair/claim', {'pair_id': p['pair_id'], 'poll': p['poll']})[0], 410)
        return got

    def test_pair_then_run_in_own_sandbox(self):
        a = active_tester(self.store, 'aci-a', 'a@example.org')
        b = active_tester(self.store, 'aci-b', 'b@example.org')
        ga, gb = self.pair('aci-a'), self.pair('aci-b')
        self.assertEqual(ga['google_email'], 'a@example.org')
        st, out = self.call('/v1/idli', {'args': ['list', 'mail', '--count']}, ga['token'])
        self.assertEqual(st, 200)
        self.assertIn(f"sandbox={Path(a['sandbox_dir']).resolve()} account=a@example.org args=list mail --count",
                      out['stdout'])
        _, out = self.call('/v1/idli', {'args': ['ask', 'hello']}, gb['token'])
        self.assertIn(f"sandbox={Path(b['sandbox_dir']).resolve()}", out['stdout'])
        self.assertIn('1 paired computer', handle_multi_turn(self.store, 'aci-a', 'status', BASE))

    def test_no_token_wrong_token_and_poll_secret(self):
        active_tester(self.store, 'aci-a', 'a@example.org')
        self.assertEqual(self.call('/v1/idli', {'args': ['help']})[0], 401)
        self.assertEqual(self.call('/v1/idli', {'args': ['help']}, 'idd_nope')[0], 401)
        _, p = self.call('/v1/pair/start', {})
        handle_multi_turn(self.store, 'aci-a', f"pair {p['code']}", BASE)
        # someone who saw the code but not the poll secret cannot take the token
        self.assertEqual(self.call('/v1/pair/claim', {'pair_id': p['pair_id'], 'poll': 'guess'})[0], 410)
        self.assertEqual(self.call('/v1/pair/claim', {'pair_id': p['pair_id'], 'poll': p['poll']})[0], 200)

    def test_only_active_testers_pair_and_wrong_codes_are_limited(self):
        self.store.create_setup_session('aci-new')            # said hi, never confirmed
        _, p = self.call('/v1/pair/start', {})
        self.assertIn('Finish setting up', handle_multi_turn(self.store, 'aci-new', f"pair {p['code']}", BASE))
        active_tester(self.store, 'aci-a', 'a@example.org')
        for _ in range(5):
            self.assertIn("doesn’t match", handle_multi_turn(self.store, 'aci-a', 'pair 000000', BASE))
        self.assertIn('Too many', handle_multi_turn(self.store, 'aci-a', f"pair {p['code']}", BASE))

    def test_unpair_and_disconnect_revoke(self):
        a = active_tester(self.store, 'aci-a', 'a@example.org')
        tok = self.pair('aci-a')['token']
        self.assertIn('1 paired computer', handle_multi_turn(self.store, 'aci-a', 'status', BASE))
        self.assertEqual(handle_multi_turn(self.store, 'aci-a', 'unpair', BASE), 'Removed 1 paired computer(s).')
        self.assertEqual(self.call('/v1/idli', {'args': ['help']}, tok)[0], 401)
        tok = self.pair('aci-a')['token']
        self.store.disconnect_tester(a['tester_id'], delete_data=True)
        self.assertEqual(self.call('/v1/idli', {'args': ['help']}, tok)[0], 401)

    def test_verbs_and_version(self):
        self.assertIn('setup page', check_args(['sync', 'gmail']))
        self.assertEqual(check_args(['-v', 'list', 'mail']), '')
        self.assertTrue(check_args([]))
        self.assertTrue(check_args(['list', 1]))
        self.assertEqual(self.call('/v1/version')[1]['contract'], 1)

    def test_two_computers_pair_to_one_workspace(self):
        """A laptop and the DGX both paired: both work, `status` names them, `unpair` removes both."""
        a = active_tester(self.store, 'aci-a', 'a@example.org')
        one, two = self.pair('aci-a', 'test laptop')['token'], self.pair('aci-a', 'test laptop')['token']
        for tok in (one, two):
            st, out = self.call('/v1/idli', {'args': ['help']}, tok)
            self.assertEqual(st, 200)
            self.assertIn(f"sandbox={Path(a['sandbox_dir']).resolve()}", out['stdout'])
        self.assertIn('2 paired computer(s): test laptop, test laptop',
                      handle_multi_turn(self.store, 'aci-a', 'status', BASE))
        self.assertEqual(handle_multi_turn(self.store, 'aci-a', 'unpair', BASE), 'Removed 2 paired computer(s).')
        self.assertEqual(self.call('/v1/idli', {'args': ['help']}, one)[0], 401)

    def test_admin_activate_then_pair(self):
        """The owner path: activated by bridges.onboard.admin (no web setup), then pairs over Signal like anyone."""
        from bridges.onboard.admin import activate
        src = self.tmp / 'synced'
        src.mkdir()
        (src / 'store.duckdb').write_bytes(b'db')
        aci = '00000000-0000-4000-8000-000000000001'
        t = activate(self.store, aci, 'o@example.org', 'owner', str(src))
        self.assertEqual(t['status'], 'active')
        self.assertEqual((Path(t['sandbox_dir']) / 'store.duckdb').read_bytes(), b'db')
        with self.assertRaises(SystemExit):  # never overwrites a tester's store
            activate(self.store, aci, 'o@example.org', 'owner', str(src))
        _, out = self.call('/v1/idli', {'args': ['help']}, self.pair(aci)['token'])
        self.assertIn('account=o@example.org', out['stdout'])

    def test_existing_signal_commands_unchanged(self):
        """Pairing is additive: hi, confirm, status and questions route as before."""
        r = handle_multi_turn(self.store, 'aci-x', 'hi', BASE)
        self.assertIn(f'{BASE}/setup/', r)
        active_tester(self.store, 'aci-x', 'x@example.org')
        asked = []
        handle_multi_turn(self.store, 'aci-x', 'pairs of shoes I bought?', BASE, ask_fn=lambda q, **k: asked.append(q))
        self.assertEqual(asked, ['pairs of shoes I bought?'])


def _docker_image():
    try:
        return subprocess.run(['docker', 'image', 'inspect', IMAGE], capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


@unittest.skipUnless(shutil.which('docker') and _docker_image(), f'needs Docker and the {IMAGE} image')
class ContainerWall(unittest.TestCase):
    """The reason for one container per tester: model-written SQL can read files, so a shared process would let
    tester B read tester A's sandbox. In B's container, A's folder doesn't exist."""

    def test_query_cannot_read_another_testers_sandbox(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            store = OnboardStore(tmp / 'state')
            a = active_tester(store, 'aci-a', 'a@example.org')
            b = active_tester(store, 'aci-b', 'b@example.org')
            secret = Path(a['sandbox_dir']) / 'canary.txt'
            secret.write_text('CANARY-A-7731')
            cfg = Config(store, runner='docker')
            from bridges.api.server import run_idli
            own = run_idli(cfg, a, ['query', "SELECT content FROM read_text('/sandbox/canary.txt')"])
            self.assertIn('CANARY-A-7731', own['stdout'], own['stderr'])
            other = run_idli(cfg, b, ['query', f"SELECT content FROM read_text('{secret}')"])
            self.assertNotIn('CANARY-A-7731', other['stdout'] + other['stderr'])
            # the same query outside a container does read it: why --runner local is for tests only
            loc = run_idli(Config(store, runner='local'), b, ['query', f"SELECT content FROM read_text('{secret}')"])
            self.assertIn('CANARY-A-7731', loc['stdout'], loc['stderr'])
        finally:
            subprocess.run(['chmod', '-R', 'u+rwX', str(tmp)])
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
