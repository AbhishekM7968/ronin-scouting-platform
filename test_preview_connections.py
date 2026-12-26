"""Loopback regression: an idle browser preconnect must not stall saved preview."""

from http.client import HTTPConnection
from pathlib import Path
import socket
import threading
import unittest
from unittest.mock import patch
from wsgiref.simple_server import make_server

from competition_web import SavedPreviewApp, SavedPreviewServer
from competition_web_backend import CompetitionBackend


class PreviewConnectionTests(unittest.TestCase):
    def test_idle_connection_does_not_block_another_preview_request(self):
        app = SavedPreviewApp(CompetitionBackend(Path("unused")), 0)
        with make_server(
            "127.0.0.1", 0, app, server_class=SavedPreviewServer
        ) as server:
            app.host = "127.0.0.1:" + str(server.server_port)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            idle = socket.create_connection(server.server_address, timeout=2)
            connection = HTTPConnection(*server.server_address, timeout=2)
            try:
                with (
                    patch.object(
                        app.backend,
                        "generate",
                        side_effect=AssertionError("No paid generation"),
                    ),
                    patch.object(
                        app.backend,
                        "load",
                        side_effect=AssertionError("No scouting retrieval"),
                    ),
                ):
                    connection.request("GET", "/")
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200)
                    self.assertIn(b"DEVELOPMENT PREVIEW", response.read())
                    connection.request("POST", "/", body="action=generate")
                    response = connection.getresponse()
                    self.assertEqual(response.status, 405)
                    self.assertIn(b"read-only", response.read())
            finally:
                connection.close()
                idle.close()
                server.shutdown()
                thread.join(timeout=3)

    def test_idle_connection_does_not_block_protected_normal_server(self):
        from tempfile import TemporaryDirectory
        from test_phase9_journeys import fixture_platform

        with TemporaryDirectory() as root:
            app, gate, web = fixture_platform(root, 0)
            with make_server(
                "127.0.0.1", 0, web, server_class=SavedPreviewServer
            ) as server:
                app.host = web.host = "127.0.0.1:" + str(server.server_port)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                idle = socket.create_connection(server.server_address, timeout=2)
                connection = HTTPConnection(*server.server_address, timeout=2)
                try:
                    connection.request("GET", "/?view=strategy")
                    response = connection.getresponse()
                    self.assertEqual(response.status, 303)
                    response.read()
                    connection.request("GET", "/")
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200)
                    self.assertIn(b"Scout Hub", response.read())
                finally:
                    connection.close()
                    idle.close()
                    server.shutdown()
                    thread.join(timeout=3)
