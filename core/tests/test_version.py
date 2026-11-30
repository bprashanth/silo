"""`idli version` is the client contract check (docs/clients.md): no store or network, stable JSON keys."""
import io
import json
import unittest
from contextlib import redirect_stdout

from lib import idlicli


class Version(unittest.TestCase):
    def test_json_shape(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(idlicli.main(['version', '-o', 'json']), 0)
        info = json.loads(out.getvalue())
        self.assertEqual(set(info), {'core', 'contract', 'commit'})
        self.assertEqual(info['contract'], idlicli.CONTRACT)
        self.assertRegex(info['core'], r'^\d+\.\d+\.\d+$')

    def test_plain(self):
        out = io.StringIO()
        with redirect_stdout(out):
            idlicli.main(['version'])
        self.assertIn(f'contract {idlicli.CONTRACT}', out.getvalue())


if __name__ == '__main__':
    unittest.main()
