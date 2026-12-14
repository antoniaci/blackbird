"""Offline tests for proxy and TLS settings.

Requests go to servers on 127.0.0.1 or are faked, so nothing leaves the machine.
Run with: python -m unittest tests/test_network.py
"""

import asyncio
import http.server
import io
import logging
import os
import socket
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

from rich.console import Console

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.append(os.path.join(REPO, "src"))
sys.path.append(os.path.join(REPO, "src", "modules"))

from src.modules.core import email as emailCheck
from src.modules.core import username as usernameCheck
from src.modules.utils import http_client

# logError writes to the root logger; keep test output clean
logging.getLogger().addHandler(logging.NullHandler())

PROXY_VARIABLES = ("http_proxy", "https_proxy", "all_proxy", "no_proxy")


def makeConfig(**extra):
    cfg = SimpleNamespace(
        console=Console(file=io.StringIO()),
        proxy=None,
        verbose=False,
        timeout=5,
        dump=False,
        ai=False,
        aiModel=None,
        pdf=False,
        userAgent="blackbird-tests",
        max_concurrent_requests=5,
        metadata_params={"sites": {}},
        currentUser="alice",
        currentEmail="alice@example.test",
        EMAIL_LIST_PATH=os.path.join(REPO, "data", "email-data.json"),
    )
    cfg.__dict__.update(extra)
    return cfg


def proxyEnvironment(**variables):
    # The current environment without any proxy settings, plus the given ones
    env = {
        name: value
        for name, value in os.environ.items()
        if name.lower() not in PROXY_VARIABLES
    }
    env.update(variables)
    return mock.patch.dict(os.environ, env, clear=True)


class FakeProxy(http.server.BaseHTTPRequestHandler):
    """Answers every request. A proxied request arrives in absolute form."""

    seen = []

    def do_GET(self):
        FakeProxy.seen.append(self.path)
        body = b"profile page"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def closedPort():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


class TestProxyFromEnvironment(unittest.TestCase):
    def setUp(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeProxy)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        FakeProxy.seen = []
        self.proxyUrl = f"http://127.0.0.1:{server.server_address[1]}"
        # Nothing listens on the target port, so a check can only succeed
        # through the proxy
        self.target = f"http://127.0.0.1:{closedPort()}/u/{{account}}"

    def site(self, **extra):
        site = {"name": "Lab", "uri_check": self.target, "e_code": 200,
                "e_string": "profile", "m_string": "missing", "m_code": 404,
                "cat": "social"}
        site.update(extra)
        return site

    def test_username_checks_use_http_proxy(self):
        cfg = makeConfig(username_sites=[self.site()])
        with proxyEnvironment(HTTP_PROXY=self.proxyUrl, http_proxy=self.proxyUrl):
            result = asyncio.run(usernameCheck.fetchResults("alice", cfg))
        self.assertEqual(result["results"][0]["status"], "FOUND")
        self.assertEqual(FakeProxy.seen, [self.target.replace("{account}", "alice")])

    def test_email_checks_use_http_proxy(self):
        site = self.site(data=None, method="GET", headers=None, input_operation=None,
                         metadata=None, pre_check=None)
        cfg = makeConfig(email_sites=[site])
        with proxyEnvironment(HTTP_PROXY=self.proxyUrl, http_proxy=self.proxyUrl):
            result = asyncio.run(emailCheck.fetchResults("alice@example.test", cfg))
        self.assertEqual(result["results"][0]["status"], "FOUND")
        self.assertEqual(len(FakeProxy.seen), 1)

    def test_proxy_option_wins_over_environment(self):
        cfg = makeConfig(proxy="http://cli-proxy.invalid:8080")
        with proxyEnvironment(HTTPS_PROXY="http://env-proxy.invalid:3128"):
            self.assertEqual(
                http_client.getAsyncProxy("https://example.com/alice", cfg),
                "http://cli-proxy.invalid:8080",
            )

    def test_proxy_for_each_scheme(self):
        cfg = makeConfig()
        with proxyEnvironment(
            HTTP_PROXY="http://plain-proxy.invalid:3128",
            HTTPS_PROXY="http://tls-proxy.invalid:3128",
        ):
            self.assertEqual(
                http_client.getAsyncProxy("http://example.com/alice", cfg),
                "http://plain-proxy.invalid:3128",
            )
            self.assertEqual(
                http_client.getAsyncProxy("https://example.com/alice", cfg),
                "http://tls-proxy.invalid:3128",
            )

    def test_no_proxy_is_respected(self):
        cfg = makeConfig()
        with proxyEnvironment(
            HTTPS_PROXY="http://env-proxy.invalid:3128", NO_PROXY="example.com"
        ):
            self.assertIsNone(http_client.getAsyncProxy("https://example.com/a", cfg))
            self.assertIsNone(http_client.getAsyncProxy("https://www.example.com/a", cfg))
            self.assertEqual(
                http_client.getAsyncProxy("https://example.org/a", cfg),
                "http://env-proxy.invalid:3128",
            )


if __name__ == "__main__":
    unittest.main()
