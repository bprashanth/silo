"""google_api.client(): a laptop's Desktop client in the config folder, or a server's Web client named by
IDLI_GOOGLE_CLIENT_FILE (silo's setup page keeps it outside every tester's sandbox)."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from lib import google_api


class Client(unittest.TestCase):
    def test_desktop_client_in_config_folder(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'io_oauth_client_gcp.json').write_text(json.dumps({'installed': {'client_id': 'i', 'client_secret': 's'}}))
            with mock.patch.dict(os.environ, {'IDLI_GOOGLE_CONFIG': d}, clear=False):
                os.environ.pop('IDLI_GOOGLE_CLIENT_FILE', None)
                self.assertEqual(google_api.client(), ('i', 's'))

    def test_web_client_named_by_env(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'web.json'
            f.write_text(json.dumps({'web': {'client_id': 'w', 'client_secret': 'x'}}))
            with mock.patch.dict(os.environ, {'IDLI_GOOGLE_CONFIG': d + '/empty', 'IDLI_GOOGLE_CLIENT_FILE': str(f)}):
                self.assertEqual(google_api.client(), ('w', 'x'))

    def test_missing_client_says_so(self):
        with mock.patch.dict(os.environ, {'IDLI_GOOGLE_CLIENT_FILE': '/nonexistent/client.json'}):
            with self.assertRaises(ValueError):
                google_api.client()


if __name__ == '__main__':
    unittest.main()
