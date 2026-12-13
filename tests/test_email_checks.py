"""Offline tests for the email checks in data/email-data.json.

Requests are captured or faked and never reach a real site.
Run with: python -m unittest tests/test_email_checks.py
"""

import asyncio
import hashlib
import io
import json
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock
from urllib.parse import parse_qs, unquote, urlsplit

from aiohttp import web
from aiohttp.test_utils import TestServer
from rich.console import Console

sys.path.append(os.path.join(os.path.dirname(__file__), "..", "src"))

import config
from src.modules.core import email as emailCheck
from src.modules.utils.filter import applyFilters
from src.modules.utils.input import processInput

with open(
    os.path.join(os.path.dirname(__file__), "..", "data", "email-data.json"),
    encoding="UTF-8",
) as f:
    EMAIL_SITES = {entry["name"]: entry for entry in json.load(f)["sites"]}


def setUpConfig():
    config.console = Console(file=io.StringIO())
    config.userAgent = "blackbird-tests"
    config.proxy = None
    config.timeout = 5
    config.verbose = False
    config.dump = False
    config.filter = None
    config.no_nsfw = False
    config.currentEmail = "john.doe@example.com"
    config.max_concurrent_requests = 5


class TestGravatarHash(unittest.TestCase):
    def setUp(self):
        setUpConfig()

    def test_hash_ignores_case_and_surrounding_whitespace(self):
        expected = hashlib.sha256(b"john.doe@example.com").hexdigest()
        for email in (
            "john.doe@example.com",
            "John.Doe@Example.COM",
            " john.doe@example.com\t",
        ):
            with self.subTest(email=email):
                self.assertEqual(processInput(email, "hash-sha256", config), expected)


# Every value a standard server would decode from a request
def decodedValues(rawPathQs, body):
    parts = urlsplit(rawPathQs)
    values = [unquote(segment) for segment in parts.path.split("/")]
    values += [value for items in parse_qs(parts.query).values() for value in items]
    if body.lstrip().startswith("{"):
        values += [str(value) for value in json.loads(body).values()]
    elif body:
        values += [value for items in parse_qs(body).values() for value in items]
    return values


class TestEmailEncoding(unittest.IsolatedAsyncioTestCase):
    # Query string, path, form body, query plus body, and JSON body entries
    SITES = ["Duolingo", "Spotify", "NetShoes", "Imageshack", "Xvideos", "Adobe"]

    async def asyncSetUp(self):
        setUpConfig()
        self.received = {}
        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", self.handle)
        self.server = TestServer(app, host="127.0.0.1")
        await self.server.start_server()

    async def asyncTearDown(self):
        await self.server.close()

    async def handle(self, request):
        self.received[request.path.split("/")[1]] = (
            request.raw_path,
            await request.text(),
        )
        return web.Response(status=404, text="not found")

    def localEntry(self, name):
        # Same path, query and body template, served by the local server
        entry = dict(EMAIL_SITES[name])
        parts = urlsplit(entry["uri_check"])
        local = f"http://127.0.0.1:{self.server.port}/{name}{parts.path}"
        entry["uri_check"] = local + (f"?{parts.query}" if parts.query else "")
        return entry

    async def test_plus_addressed_email_arrives_intact(self):
        address = "john.doe+osint@example.com"
        config.email_sites = [self.localEntry(name) for name in self.SITES]
        await emailCheck.fetchResults(address, config)
        self.assertEqual(sorted(self.received), sorted(self.SITES))
        for name, (rawPathQs, body) in self.received.items():
            with self.subTest(site=name):
                self.assertIn(address, decodedValues(rawPathQs, body))
        # Xvideos sends the email twice: check the query and the body separately
        rawPathQs, body = self.received["Xvideos"]
        self.assertEqual(parse_qs(urlsplit(rawPathQs).query)["email"], [address])
        self.assertEqual(parse_qs(body)["email"], [address])
        # In a path "+" is literal, so it is sent as it is
        self.assertTrue(self.received["NetShoes"][0].endswith("/" + address))

    def test_ordinary_email_requests_are_unchanged(self):
        address = "first.last-1_x@sub.example.co.uk"
        for name, entry in EMAIL_SITES.items():
            with self.subTest(site=name):
                self.assertEqual(
                    emailCheck.formatUrl(entry["uri_check"], address),
                    entry["uri_check"].replace("{account}", address),
                )
                if entry["data"]:
                    self.assertEqual(
                        emailCheck.formatBody(entry["data"], address, entry["headers"]),
                        entry["data"].replace("{account}", address),
                    )

    def test_json_bodies_stay_valid(self):
        address = 'q"uote\\@example.com'
        body = emailCheck.formatBody(
            EMAIL_SITES["Adobe"]["data"], address, EMAIL_SITES["Adobe"]["headers"]
        )
        self.assertEqual(json.loads(body)["username"], address)


class TestPreCheck(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        setUpConfig()
        self.sent = []

    async def checkEventbrite(self, preCheckResponse):
        entry = EMAIL_SITES["Eventbrite"]

        async def fakeRequest(method, url, session, config, data=None, headers=None):
            self.sent.append(headers)
            return {
                "url": url,
                "status_code": 403,
                "headers": {},
                "content": "CSRF verification failed",
                "json": None,
            }

        with mock.patch(
            "src.modules.utils.precheck.do_sync_request",
            return_value=preCheckResponse,
        ), mock.patch.object(emailCheck, "do_async_request", fakeRequest):
            result = await emailCheck.checkSite(
                site=entry,
                method=entry["method"],
                url=entry["uri_check"],
                session=None,
                semaphore=asyncio.Semaphore(1),
                config=config,
                data=entry["data"].replace("{account}", "john.doe@example.com"),
                headers=entry["headers"],
            )
        return result["status"]

    async def test_failed_pre_check_is_an_error(self):
        self.assertEqual(await self.checkEventbrite(None), "ERROR")
        self.assertEqual(self.sent, [])

    async def test_missing_cookie_is_an_error(self):
        self.assertEqual(
            await self.checkEventbrite(SimpleNamespace(cookies={})), "ERROR"
        )
        self.assertEqual(self.sent, [])

    async def test_acquired_cookie_is_sent(self):
        await self.checkEventbrite(SimpleNamespace(cookies={"csrftoken": "tok"}))
        self.assertEqual(self.sent[0]["X-Csrftoken"], "tok")
        self.assertEqual(self.sent[0]["Cookie"], "csrftoken=tok")
        self.assertEqual(
            EMAIL_SITES["Eventbrite"]["headers"]["X-Csrftoken"], "{csrftoken_value}"
        )


class TestEmailCategories(unittest.TestCase):
    def setUp(self):
        setUpConfig()

    def test_category_filters_select_the_right_sites(self):
        sites = list(EMAIL_SITES.values())
        for filterValue, expected in (
            ("cat=social", {"Strava", "Twitter", "Eventbrite"}),
            ("cat=music", {"Spotify"}),
            ("cat=news", {"El Mundo"}),
        ):
            with self.subTest(filter=filterValue):
                config.filter = filterValue
                selected = {site["name"] for site in applyFilters(sites, config)}
                self.assertEqual(selected, expected)


if __name__ == "__main__":
    unittest.main()
