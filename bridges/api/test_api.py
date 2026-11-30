"""Desktop pairing through Signal and the per-tester `idli` API (bridges/api, bridges/onboard, bridges/signal).

Fast tests use a stub core and the local runner. The container test runs the real core image (silo-core:<VERSION>)
and checks that one tester's `idli query` cannot read another tester's sandbox; it is skipped without Docker.
"""
import datetime as dt
import json
import os
import shutil
import stat
import subprocess
import tempfile
import threading
import time
import unittest
from unittest import mock
import urllib.error
import urllib.request
from pathlib import Path

from bridges.api import sync
from bridges.api.server import IMAGE, Config, check_args, run_idli, start_server
from bridges.onboard.store import OnboardStore
from bridges.signal.bridge import handle_multi_turn
from bridges.whatsapp import workspace as wa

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
                        'exit 0; fi\necho "sandbox=$IDLI_SANDBOX account=$IDLI_GOOGLE_ACCOUNT client=$IDLI_GOOGLE_CLIENT_FILE args=$*"\n')
        self.client = self.tmp / 'web-client.json'
        self.client.write_text('{"web": {"client_id": "c", "client_secret": "s"}}')
        stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
        self.stub = stub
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
        self.assertIn(f"sandbox={Path(a['sandbox_dir']).resolve()} account=a@example.org client= args=list mail --count",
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

    def google_tester(self, aci='aci-g', email='g@example.org', **scope):
        t = active_tester(self.store, aci, email)
        sync.save_google_token(t['sandbox_dir'], email, {'refresh_token': 'r', 'access_token': 'a', 'expires_in': 3600})
        return self.store.update_tester(t['tester_id'], **scope)

    def wait_sync(self, token):
        for _ in range(100):
            st, got = self.call('/v1/sync', token=token)
            if got.get('state') != 'running':
                return got
            time.sleep(0.05)
        self.fail('sync never finished')

    def test_sync_runs_the_saved_scope_from_a_paired_computer(self):
        t = self.google_tester(sync_gmail=True, sync_calendar=False, selected_drive_folders=['My Drive/Projects'])
        tok = self.pair('aci-g')['token']
        self.assertEqual(self.call('/v1/sync', token=tok)[1], {'state': 'never'})
        with mock.patch.dict(os.environ, {'IDLI_GOOGLE_CLIENT_FILE': str(self.client)}):
            st, got = self.call('/v1/sync', {}, tok)
            self.assertEqual(st, 202)
            done = self.wait_sync(tok)
        self.assertEqual(done['state'], 'done', done)
        said = [d['said'] for d in done['done']]
        self.assertIn('args=sync gmail', said[0])
        self.assertIn('args=sync drive --in My Drive/Projects', said[1])
        self.assertIn(f'client={self.client}', said[0])  # the client file is passed, never copied into the sandbox
        self.assertFalse(list(Path(t['sandbox_dir']).glob('*client*')))
        self.assertIn('Last sync finished', handle_multi_turn(self.store, 'aci-g', 'status', BASE))
        # the raw verb stays refused: the scope comes from the setup page
        self.assertEqual(self.call('/v1/idli', {'args': ['sync', 'gmail']}, tok)[0], 400)

    def test_sync_refused_without_google_or_scope(self):
        active_tester(self.store, 'aci-a', 'a@example.org')
        tok = self.pair('aci-a')['token']
        with mock.patch.dict(os.environ, {'IDLI_GOOGLE_CLIENT_FILE': str(self.client)}):
            st, got = self.call('/v1/sync', {}, tok)
            self.assertEqual((st, got['state']), (400, 'refused'))
            self.assertIn('Connect Google', got['error'])
            self.google_tester('aci-n', 'n@example.org', sync_gmail=False, sync_calendar=False)
            self.assertIn('Nothing to sync', handle_multi_turn(self.store, 'aci-n', 'sync', BASE,
                                                               sync_fn=lambda st, t: sync.start(None, t, None)))

    def test_signal_sync_and_all_of_drive(self):
        self.google_tester(sync_gmail=False, sync_calendar=True, selected_drive_folders=['*'])
        self.assertEqual(sync.plan(self.store.get_tester_by_aci('aci-g')), [['sync', 'gcalendar'], ['sync', 'drive']])
        self.assertIn('all of Drive', handle_multi_turn(self.store, 'aci-g', 'status', BASE))
        with mock.patch.dict(os.environ, {'IDLI_GOOGLE_CLIENT_FILE': str(self.client)}):
            local = lambda store, t: sync.start(Config(store, runner='local', cli=self.stub), t, run_idli)  # noqa: E731
            self.assertRegex(handle_multi_turn(self.store, 'aci-g', 'sync', BASE, sync_fn=local),
                             'Syncing now|Last sync finished')  # the stub can finish first
            t = self.store.get_tester_by_aci('aci-g')
            for _ in range(100):
                if sync.status(t)['state'] != 'running':
                    break
                time.sleep(0.05)
        self.assertEqual(sync.status(t)['state'], 'done')

    def test_old_data_gets_a_sync_hint_under_answers(self):
        t = self.google_tester(sync_gmail=True)
        sbx = Path(t['sandbox_dir'])
        ask = lambda q, **k: 'An answer.'  # noqa: E731
        with mock.patch.dict(os.environ, {'IDLI_GOOGLE_CLIENT_FILE': str(self.client)}):
            r = handle_multi_turn(self.store, 'aci-g', 'what is new?', BASE, ask_fn=ask)
            self.assertIn("hasn't been synced yet. Reply /sync", r)
            self.assertEqual(handle_multi_turn(self.store, 'aci-g', 'and?', BASE, ask_fn=ask), 'An answer.')  # once
            (sbx / '.sync-hint').unlink()
            old = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=3)
            (sbx / '.sync-status.json').write_text(json.dumps({'state': 'done', 'finished_at': old.isoformat()}))
            self.assertIn('last updated 3 days ago', handle_multi_turn(self.store, 'aci-g', 'q', BASE, ask_fn=ask))
            (sbx / '.sync-hint').unlink()
            (sbx / '.sync-status.json').write_text(json.dumps(
                {'state': 'done', 'finished_at': dt.datetime.now(dt.timezone.utc).isoformat()}))
            self.assertEqual(handle_multi_turn(self.store, 'aci-g', 'q', BASE, ask_fn=ask), 'An answer.')  # fresh
        # no Google client on the server: a `sync` couldn't help, so no hint
        (sbx / '.sync-status.json').unlink()
        with mock.patch.dict(os.environ, {'IDLI_GOOGLE_CLIENT_FILE': ''}):
            self.assertEqual(handle_multi_turn(self.store, 'aci-g', 'q', BASE, ask_fn=ask), 'An answer.')

    def test_slash_commands_and_help_never_reach_ask(self):
        asked = []
        ask = lambda q, **k: asked.append(q) or 'An answer.'  # noqa: E731
        self.assertIn('/sync', handle_multi_turn(self.store, 'aci-new', '/help', BASE))  # works before setup too
        self.assertIsNone(self.store.get_tester_by_aci('aci-new'))  # and doesn't start one
        active_tester(self.store, 'aci-a', 'a@example.org')
        for msg in ('/help', 'help', '/HELP', '?'):
            self.assertIn('/disconnect', handle_multi_turn(self.store, 'aci-a', msg, BASE, ask_fn=ask))
        self.assertEqual(handle_multi_turn(self.store, 'aci-a', '/bogus thing', BASE, ask_fn=ask),
                         "I don't know /bogus. Send /help for the list.")
        self.assertIn('Workspace active', handle_multi_turn(self.store, 'aci-a', '/status', BASE, ask_fn=ask))
        self.assertIn('Workspace active', handle_multi_turn(self.store, 'aci-a', 'status', BASE, ask_fn=ask))
        self.assertEqual(asked, [])
        handle_multi_turn(self.store, 'aci-a', 'status of my order?', BASE, ask_fn=ask)  # not a command
        self.assertEqual(asked, ['status of my order?'])

    def wa_tester(self, aci='aci-w', chats=('Jam Buns',)):
        """Active, no Google, WhatsApp linked (a keys file and a snapshot in <state>/wa/<id>/), chats picked."""
        tok, t = self.store.create_setup_session(aci)
        self.store.update_tester(t['tester_id'], wa_connected=True, selected_wa_chats=list(chats),
                                 sync_gmail=False, sync_calendar=False)
        self.store.confirm_from_signal(aci, self.store.issue_confirm_code(tok))
        t = self.store.get_tester_by_aci(aci)
        d = wa.folder(t)
        d.mkdir(parents=True)
        (d / 'whatsmeow.db').write_text('KEYS-CANARY-5521')
        (d / 'snapshot.json').write_text(json.dumps({'provider': 'whatsapp', 'groups': [
            {'id': 'g1', 'name': 'Jam Buns', 'rows': [{'id': 'm1', 't': '2026-11-28T10:00:00+05:30',
                                                     'sender': 'A', 'sender_id': 'u1', 'body': 'the DICE doc'}]},
            {'id': 'g2', 'name': 'Family', 'rows': [{'id': 'm2', 't': '2026-11-28T11:00:00+05:30',
                                                   'sender': 'B', 'sender_id': 'u2', 'body': 'FAMILY-CANARY'}]}],
            'dms': [{'id': 'd1', 'name': 'Jam Buns', 'rows': [{'id': 'm3', 't': '2026-11-28T12:00:00+05:30',
                                                              'sender': 'C', 'sender_id': 'u3', 'body': 'DM-CANARY'}]}]}))
        return t

    def test_whatsapp_in_the_plan_and_its_refusals(self):
        t = self.wa_tester()
        self.assertEqual(sync.plan(t), [['sync', 'whatsapp', '--from-snapshot', wa.IN_CONTAINER_SNAPSHOT,
                                         '--in', 'Jam Buns']])
        self.assertEqual(sync.problem(t), '')  # no Google needed for WhatsApp alone
        self.assertNotIn(Path(t['sandbox_dir']), wa.folder(t).parents)  # the keys live outside the sandbox
        (wa.folder(t) / 'whatsmeow.db').unlink()
        self.assertEqual(sync.problem(t), 'Link WhatsApp on the setup page first.')
        tok, n = self.store.create_setup_session('aci-none')
        self.assertIn('Connect Google or link WhatsApp', sync.problem(self.store.get_tester(n['tester_id'])))

    def test_whatsapp_sync_fetches_then_ingests_only_the_snapshot(self):
        t = self.wa_tester()
        cfg = Config(self.store, runner='local', cli=self.stub)
        fetched = []
        st = sync.run(cfg, t, run_idli, fetch_wa=lambda x: fetched.append(x['tester_id']) or '')
        self.assertEqual((st['state'], fetched), ('done', [t['tester_id']]), st)
        self.assertIn(f"args=sync whatsapp --from-snapshot {wa.folder(t) / 'groups.json'} --in Jam Buns", st['done'][0]['said'])
        self.assertEqual(json.loads((wa.folder(t) / 'groups.json').read_text())['dms'], [])  # DMs never reach core
        st = sync.run(cfg, t, run_idli, fetch_wa=lambda x: 'WhatsApp unlinked this device. Link it again on the setup page.')
        self.assertEqual(st['state'], 'failed')
        self.assertIn('unlinked', handle_multi_turn(self.store, 'aci-w', '/status', BASE))

    def test_token_kept_in_cores_format_and_refresh_token_survives(self):
        t = active_tester(self.store, 'aci-a', 'a@example.org')
        self.assertTrue(sync.save_google_token(t['sandbox_dir'], 'A@example.org', {'refresh_token': 'r1', 'access_token': 'x', 'expires_in': 60}))
        self.assertTrue(sync.save_google_token(t['sandbox_dir'], 'a@example.org', {'access_token': 'y', 'expires_in': 60}))
        p = Path(t['sandbox_dir']) / '.google' / 'google-tokens' / 'a@example.org.json'
        j = json.loads(p.read_text())
        self.assertEqual((j['refresh_token'], j['access_token']), ('r1', 'y'))
        self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o600)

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
        """Two walls: the core turns DuckDB's file access off (lib/recstore.connect), and B's container doesn't
        have A's folder at all."""
        tmp = Path(tempfile.mkdtemp())
        try:
            store = OnboardStore(tmp / 'state')
            a = active_tester(store, 'aci-a', 'a@example.org')
            b = active_tester(store, 'aci-b', 'b@example.org')
            secret = Path(a['sandbox_dir']) / 'canary.txt'
            secret.write_text('CANARY-A-7731')
            sql = f"SELECT content FROM read_text('{secret}')"
            for cfg in (Config(store, runner='docker'), Config(store, runner='local')):
                got = run_idli(cfg, b, ['query', sql])
                self.assertNotIn('CANARY-A-7731', got['stdout'] + got['stderr'], cfg.runner)
            got = run_idli(Config(store, runner='docker'), a, ['query', "SELECT content FROM read_text('/sandbox/canary.txt')"])
            self.assertNotIn('CANARY-A-7731', got['stdout'], 'the core blocks reading even its own folder')
        finally:
            subprocess.run(['chmod', '-R', 'u+rwX', str(tmp)])
            shutil.rmtree(tmp, ignore_errors=True)

    def test_signal_questions_run_in_the_testers_container(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            store = OnboardStore(tmp / 'state')
            a = active_tester(store, 'aci-a', 'a@example.org')
            calls = []
            with mock.patch('bridges.api.server.run_idli',
                            side_effect=lambda cfg, t, args, **k: calls.append((cfg.runner, t['tester_id'], args))
                            or {'exit': 0, 'stdout': 'An answer.', 'stderr': ''}):
                self.assertEqual(handle_multi_turn(store, 'aci-a', 'what is new?', BASE), 'An answer.')
            self.assertEqual(calls, [('docker', a['tester_id'], ['ask', '--output', 'humanize', '--', 'what is new?'])])
            from bridges.api.server import tester_env
            with mock.patch.dict(os.environ, {'IDLI_JUDGE': 'clef'}):  # hosted Clef never judges a tester's records
                self.assertEqual(tester_env(a, '/sandbox')['IDLI_JUDGE'], 'nine_compressed')
        finally:
            subprocess.run(['chmod', '-R', 'u+rwX', str(tmp)])
            shutil.rmtree(tmp, ignore_errors=True)

    def test_whatsapp_sync_sees_the_snapshot_never_the_keys(self):
        """A real container: the picked chat is ingested from the read-only snapshot; the other chat isn't; and the
        WhatsApp keys file can't be read from inside, because its folder isn't mounted."""
        tmp = Path(tempfile.mkdtemp())
        try:
            t = Api.wa_tester(type('T', (), {'store': OnboardStore(tmp / 'state')})(), 'aci-w')
            cfg = Config(OnboardStore(tmp / 'state'), runner='docker')
            run = run_idli
            st = sync.run(cfg, t, run, fetch_wa=lambda x: '')
            self.assertEqual(st['state'], 'done', st)
            got = run(cfg, t, ['query', 'SELECT string_agg(body, \' \') FROM messages'])
            self.assertIn('DICE', got['stdout'], got['stderr'])
            self.assertNotIn('FAMILY-CANARY', got['stdout'])
            self.assertNotIn('DM-CANARY', got['stdout'])  # a one-to-one chat, even one named like the group
            keys = wa.folder(t) / 'whatsmeow.db'
            leak = run(cfg, t, ['query', f"SELECT content FROM read_text('{keys}')"])
            self.assertNotIn('KEYS-CANARY-5521', leak['stdout'] + leak['stderr'])
        finally:
            subprocess.run(['chmod', '-R', 'u+rwX', str(tmp)])
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
