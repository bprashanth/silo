"""`idli sync whatsapp` on your own computer (lib/whatsapp_local.py), with a fake `docker` on PATH: link when not
linked (printing the page), fetch with --once when linked, and say so plainly when WhatsApp unlinked it."""
import contextlib
import io
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from lib import whatsapp_local as wl

FAKE = r'''#!/usr/bin/env python3
import os, sys
args = sys.argv[1:]
open(os.environ['FAKE_LOG'], 'a').write(' '.join(args) + '\n')
if args[0] == 'ps' and 'name=^silo-wa-local$' in args and os.environ.get('FAKE_OLD_RUNNING'):
    print('oldcid')
if args[0] == 'run':
    state = args[args.index('-v') + 1].split(':')[0]
    if '--once' in args:
        code = int(os.environ.get('FAKE_ONCE_EXIT', '0'))
        if code == 0:
            open(os.path.join(state, 'snapshot.json'), 'w').write(
                '{"groups": [{"name": "Jam Buns", "fetched": 7}], "dms": [{"name": "Asha", "fetched": 3}]}')
        sys.exit(code)
    if '-d' in args:  # linking: the page URL, then the link and the first history
        port = args[args.index('-p') + 1].split(':')[1]
        open(os.path.join(state, 'url'), 'w').write(f'http://127.0.0.1:{port}/pair/tok\n')
        open(os.path.join(state, 'whatsmeow.db'), 'w').write('keys')
        open(os.path.join(state, 'snapshot.json'), 'w').write('{"groups": [], "dms": []}')
        print('cid')
sys.exit(0)
'''


class LocalWhatsApp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        bin_ = self.tmp / 'bin'
        bin_.mkdir()
        d = bin_ / 'docker'
        d.write_text(FAKE)
        d.chmod(d.stat().st_mode | stat.S_IEXEC)
        self.log = self.tmp / 'docker.log'
        self.env = mock.patch.dict(os.environ, {'PATH': f'{bin_}:{os.environ["PATH"]}', 'FAKE_LOG': str(self.log),
                                                'IDLI_WHATSAPP_STATE': str(self.tmp / 'wa')})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def run_it(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            return wl.ensure_snapshot(), err.getvalue()

    def test_not_linked_prints_the_page_then_has_a_snapshot(self):
        snap, said = self.run_it()
        self.assertTrue(snap.is_file())
        self.assertIn('/pair/tok', said)
        self.assertIn('Linked devices', said)
        self.assertIn('--exit-when-linked', self.log.read_text())  # the linking container exits on its own

    def test_linked_fetches_with_once(self):
        self.run_it()
        self.log.write_text('')
        snap, said = self.run_it()
        self.assertIn('--once', self.log.read_text())
        self.assertNotIn('/pair/', said)
        self.assertEqual(stat.S_IMODE((self.tmp / 'wa').stat().st_mode), 0o700)  # keys folder private

    def test_unlinked_from_the_phone_says_so(self):
        self.run_it()
        with mock.patch.dict(os.environ, {'FAKE_ONCE_EXIT': '4'}):
            with self.assertRaisesRegex(ValueError, 'unlinked this computer'):
                self.run_it()
        self.assertFalse((self.tmp / 'wa' / 'whatsmeow.db').exists())

    def test_old_always_on_reader_is_stopped_and_its_keys_reused(self):
        old = self.tmp / 'repo' / '.silo' / 'wa'  # an older team .env: IDLI_WHATSAPP_SNAPSHOT, the reader running
        old.mkdir(parents=True)
        (old / 'whatsmeow.db').write_text('keys')
        (old / 'snapshot.json').write_text('{"groups": [], "dms": []}')
        env = {'IDLI_WHATSAPP_SNAPSHOT': str(old / 'snapshot.json'), 'FAKE_OLD_RUNNING': '1'}
        with mock.patch.dict(os.environ, env):
            del os.environ['IDLI_WHATSAPP_STATE']
            self.assertTrue(wl.wanted())
            snap, said = self.run_it()
        self.assertEqual(snap, old / 'snapshot.json')
        self.assertIn('rm -f silo-wa-local', self.log.read_text())
        self.assertIn('--once', self.log.read_text())
        self.assertIn('old always-on', said)

    def test_a_plain_snapshot_file_is_read_as_is(self):
        plain = self.tmp / 'export.json'
        plain.write_text('{}')
        with mock.patch.dict(os.environ, {'IDLI_WHATSAPP_SNAPSHOT': str(plain)}):
            del os.environ['IDLI_WHATSAPP_STATE']
            self.assertFalse(wl.wanted())

    def test_setup_fetches_only_if_linked_then_lists_groups_not_chats(self):
        (self.tmp / 'wa').mkdir()
        (self.tmp / 'wa' / 'whatsmeow.db').write_text('')  # the reader makes this before linking finishes
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(wl.main(['--if-linked']), 0)
        self.assertIn('not linked', err.getvalue())
        self.assertFalse(self.log.exists() and 'run' in self.log.read_text())  # nothing started
        self.run_it()
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(wl.main(['--if-linked']), 0)
        self.assertIn('Jam Buns  (7 messages)', err.getvalue())
        self.assertNotIn('Asha', err.getvalue())

    def test_without_docker(self):
        with mock.patch.dict(os.environ, {'PATH': str(self.tmp / 'nothing')}):
            with self.assertRaisesRegex(ValueError, 'needs Docker'):
                wl.ensure_snapshot()


if __name__ == '__main__':
    unittest.main()
