"""Offline tests for proxy and TLS settings.

Requests go to servers on 127.0.0.1 or are faked, so nothing leaves the machine.
Run with: python -m unittest tests/test_network.py
"""

import asyncio
import http.server
import json
import shutil
import io
import logging
import os
import socket
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

import requests
from rich.console import Console

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.append(os.path.join(REPO, "src"))
sys.path.append(os.path.join(REPO, "src", "modules"))

from src.modules.ai import client as aiClient
from src.modules.ai import key_manager
from src.modules.core import email as emailCheck
from src.modules.core import username as usernameCheck
from src.modules.sites import instagram
from src.modules.utils import http_client
from src.modules.whatsmyname import list_operations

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


def fakeJsonResponse(payload):
    response = mock.Mock(status_code=200, headers={"Content-Type": "application/json"})
    response.json.return_value = payload
    return response


class TestTlsVerification(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self.cfg = makeConfig(
            api_url="https://ai.example.invalid",
            USERNAME_LIST_URL="https://lists.example.invalid/wmn-data.json",
            USERNAME_LIST_PATH=os.path.join(tmp, "wmn-data.json"),
        )

    def assertVerified(self, request):
        self.assertTrue(request.called)
        for call in request.call_args_list:
            self.assertIs(call.kwargs.get("verify"), True, call.kwargs.get("url"))

    def test_site_list_download(self):
        payload = {"sites": []}
        with mock.patch("requests.request", return_value=fakeJsonResponse(payload)) as request:
            list_operations.checkUpdates(self.cfg)
        self.assertVerified(request)

    def test_instagram_session_requests(self):
        payload = {"data": {"user": {"id": "1"}}, "user": {}}
        with mock.patch("requests.request", return_value=fakeJsonResponse(payload)) as request:
            instagram.get_instagram_account_info("alice", "SESSIONID", self.cfg)
        self.assertEqual(request.call_count, 3)
        self.assertVerified(request)

    def test_ai_analysis_request(self):
        with mock.patch.object(aiClient, "load_api_key_from_file", return_value="KEY"), \
                mock.patch.object(aiClient, "show_results"), \
                mock.patch("requests.request",
                           return_value=fakeJsonResponse({"success": False})) as request:
            aiClient.send_prompt("GitHub, Reddit", self.cfg)
        self.assertVerified(request)

    def test_ai_key_request(self):
        payload = {"success": False, "status": 500, "message": "x"}
        with mock.patch.object(key_manager, "save_api_key_to_file"), \
                mock.patch("requests.request", return_value=fakeJsonResponse(payload)) as request:
            key_manager.fetch_api_key_from_server(self.cfg)
        self.assertVerified(request)

    def test_site_checks_are_not_verified(self):
        # Checking a site must work whatever its certificate
        with mock.patch("requests.request", return_value=fakeJsonResponse({})) as request:
            http_client.do_sync_request("GET", "https://example.com/alice", self.cfg)
        self.assertIs(request.call_args.kwargs["verify"], False)

    def test_certificate_failure_keeps_local_list(self):
        original = {"sites": [{"name": "Local"}]}
        with open(self.cfg.USERNAME_LIST_PATH, "w", encoding="UTF-8") as f:
            json.dump(original, f)
        error = requests.exceptions.SSLError("certificate verify failed")
        with mock.patch("requests.request", side_effect=error):
            self.assertTrue(list_operations.checkUpdates(self.cfg))
        with open(self.cfg.USERNAME_LIST_PATH, encoding="UTF-8") as f:
            self.assertEqual(json.load(f), original)


if __name__ == "__main__":
    unittest.main()
