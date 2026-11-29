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
if args[0] == 'run':
    state = args[args.index('-v') + 1].split(':')[0]
    if '--once' in args:
        code = int(os.environ.get('FAKE_ONCE_EXIT', '0'))
        if code == 0:
            open(os.path.join(state, 'snapshot.json'), 'w').write('{"groups": [], "dms": []}')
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

    def test_without_docker(self):
        with mock.patch.dict(os.environ, {'PATH': str(self.tmp / 'nothing')}):
            with self.assertRaisesRegex(ValueError, 'needs Docker'):
                wl.ensure_snapshot()


if __name__ == '__main__':
    unittest.main()
