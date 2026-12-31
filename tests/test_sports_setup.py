"""The shared creation drawer can embed only its local sports setup page."""
import threading
import unittest
from urllib.request import urlopen
from desktop_app import JettHTTPServer, JettHandler


class SportsSetupHeadersTest(unittest.TestCase):
    def test_only_setup_form_allows_same_origin_embedding(self):
        server = JettHTTPServer(('127.0.0.1', 0), JettHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for path, policy in [
                ('/sports.html?new=football&embed=setup', 'SAMEORIGIN'),
                ('/sports.html?embed=other', 'DENY'),
                ('/sports.html?project=example', 'DENY'),
                ('/?embed=setup', 'DENY'),
                ('/api/health?embed=setup', 'DENY'),
            ]:
                with self.subTest(path=path), urlopen(f'http://127.0.0.1:{server.server_port}'+path) as response:
                    self.assertEqual(response.headers['X-Frame-Options'], policy)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)
