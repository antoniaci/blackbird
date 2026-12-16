"""Offline tests for how WhatsMyName entries are checked.

They use fake responses or a local aiohttp server bound to 127.0.0.1 and never
contact a real site. Run with: python -m unittest tests/test_detection.py
"""

import asyncio
import io
import os
import sys
import unittest
from unittest import mock

from aiohttp import web
from aiohttp.test_utils import TestServer
from rich.console import Console

sys.path.append(os.path.join(os.path.dirname(__file__), "..", "src"))

import config
from src.modules.core import username


def setUpConfig():
    config.console = Console(file=io.StringIO())
    config.userAgent = "blackbird-tests"
    config.proxy = None
    config.timeout = 5
    config.verbose = False
    config.ai = False
    config.aiModel = None
    config.dump = False
    config.pdf = False
    config.filter = None
    config.no_nsfw = False
    config.instagram_session_id = None
    config.currentUser = "alice"
    config.max_concurrent_requests = 5
    config.metadata_params = {"sites": {}}


def site(name, e_code, e_string, m_code, m_string, uri="http://127.0.0.1/{account}"):
    return {
        "name": name,
        "uri_check": uri,
        "e_code": e_code,
        "e_string": e_string,
        "m_code": m_code,
        "m_string": m_string,
        "known": ["alice"],
        "cat": "misc",
    }


# Shapes of live WhatsMyName entries
FLICKR = site("Flickr", 200, "| Flickr", 404, "")
BLOGMARKS = site("Blogmarks", 200, "Public marks from", 200, "")
ACADEMIA = site("Independent academia", 200, "- Academia.edu", 404, "Academia.edu")
SAME_CODES = site("Same codes", 200, '"id":', 200, '"error":"not found"')


async def statusFor(entry, statusCode, body):
    async def fakeRequest(*args, **kwargs):
        return {
            "url": "http://127.0.0.1/alice",
            "status_code": statusCode,
            "headers": {},
            "content": body,
            "json": None,
        }

    with mock.patch.object(username, "do_async_request", fakeRequest):
        result = await username.checkSite(
            site=entry,
            method="GET",
            url="http://127.0.0.1/alice",
            session=None,
            semaphore=asyncio.Semaphore(1),
            config=config,
        )
    return result["status"]


class TestMatchRules(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        setUpConfig()

    async def test_empty_m_string_does_not_block_a_match(self):
        self.assertEqual(
            await statusFor(FLICKR, 200, "<title>alice | Flickr</title>"), "FOUND"
        )

    async def test_m_string_inside_e_string_does_not_block_a_match(self):
        self.assertEqual(
            await statusFor(ACADEMIA, 200, "<title>Alice - Academia.edu</title>"),
            "FOUND",
        )

    async def test_e_string_decides_when_codes_match_and_m_string_is_empty(self):
        self.assertEqual(
            await statusFor(BLOGMARKS, 200, "Public marks from alice"), "FOUND"
        )
        self.assertNotEqual(await statusFor(BLOGMARKS, 200, "No such user"), "FOUND")

    async def test_missing_status_code_is_not_found(self):
        self.assertEqual(
            await statusFor(FLICKR, 404, "Page not found | Flickr"), "NOT-FOUND"
        )

    async def test_usable_m_string_still_rules_an_account_out(self):
        self.assertEqual(await statusFor(SAME_CODES, 200, '{"id": 1}'), "FOUND")
        self.assertNotEqual(
            await statusFor(SAME_CODES, 200, '{"id": null, "error":"not found"}'),
            "FOUND",
        )


class TestFollowsRedirects(unittest.TestCase):
    def test_redirect_codes_and_inert_m_strings_are_not_followed(self):
        self.assertFalse(username.followsRedirects(site("a", 301, "x", 404, "y")))
        self.assertFalse(username.followsRedirects(site("b", 200, "x", 302, "y")))
        self.assertFalse(username.followsRedirects(FLICKR))
        self.assertFalse(username.followsRedirects(ACADEMIA))

    def test_other_entries_follow_redirects(self):
        self.assertTrue(username.followsRedirects(site("c", 200, "x", 404, "y")))
        self.assertTrue(username.followsRedirects(SAME_CODES))


class TestRedirects(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        setUpConfig()
        self.routes = {}
        self.requested = []
        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", self.handle)
        self.server = TestServer(app, host="127.0.0.1")
        await self.server.start_server()

    async def asyncTearDown(self):
        await self.server.close()

    async def handle(self, request):
        self.requested.append(request.path)
        status, body, location = self.routes[request.path]
        headers = {"Location": location} if location else None
        return web.Response(status=status, text=body, headers=headers)

    def entry(self, name, e_code, e_string, m_code, m_string):
        uri = f"http://127.0.0.1:{self.server.port}/{name}/" + "{account}"
        return site(name, e_code, e_string, m_code, m_string, uri=uri)

    async def scan(self, *entries):
        config.username_sites = list(entries)
        results = await username.fetchResults("alice", config)
        return {result["name"]: result["status"] for result in results["results"]}

    async def test_redirect_e_code_is_found(self):
        # Strava: an existing athlete answers with a 301 to the profile
        self.routes = {
            "/strava/alice": (301, 'You are being <a href="/athletes/1">', "/athletes/1"),
            "/athletes/1": (200, "Alice's profile", None),
        }
        entry = self.entry("strava", 301, "/athletes/", 404, "Page not found")
        self.assertEqual(await self.scan(entry), {"strava": "FOUND"})
        self.assertNotIn("/athletes/1", self.requested)

    async def test_missing_account_redirect_is_not_followed(self):
        # Researchgate: a missing profile answers with a 301 to the search page,
        # whose title contains the generic e_string " | "
        self.routes = {
            "/researchgate/alice": (301, "Moved Permanently", "/search"),
            "/search": (200, "<title>Search | ResearchGate</title>", None),
        }
        entry = self.entry("researchgate", 200, " | ", 301, "researchers on ResearchGate")
        self.assertEqual(await self.scan(entry), {"researchgate": "NOT-FOUND"})
        self.assertNotIn("/search", self.requested)

    async def test_inert_m_string_entry_is_found_without_following_redirects(self):
        self.routes = {
            "/flickr/alice": (200, "<title>alice | Flickr</title>", None),
            "/flickr/nobody": (302, "Found", "/explore"),
            "/explore": (200, "<title>Explore | Flickr</title>", None),
        }
        entry = self.entry("flickr", 200, "| Flickr", 404, "")
        self.assertEqual(await self.scan(entry), {"flickr": "FOUND"})
        config.username_sites = [entry]
        results = await username.fetchResults("nobody", config)
        self.assertNotEqual(results["results"][0]["status"], "FOUND")
        self.assertNotIn("/explore", self.requested)

    async def test_other_entries_still_follow_redirects(self):
        self.routes = {
            "/github/alice": (301, "Moved Permanently", "/users/alice"),
            "/users/alice": (200, '{"login": "alice"}', None),
        }
        entry = self.entry("github", 200, '"login":', 404, "Not Found")
        self.assertEqual(await self.scan(entry), {"github": "FOUND"})
        self.assertIn("/users/alice", self.requested)


class TestInvalidEntries(unittest.TestCase):
    def setUp(self):
        setUpConfig()

    def test_entries_marked_invalid_are_skipped(self):
        broken = dict(site("7cup", 200, "Profile - 7 Cups", 404, "Not Found"))
        broken["valid"] = False
        working = site("GitHub", 200, '"login":', 404, "Not Found")
        scanned = []

        async def fakeFetchResults(user, config):
            scanned.extend(entry["name"] for entry in config.username_sites)
            return {"results": [], "username": user}

        with mock.patch.object(username, "fetchResults", fakeFetchResults):
            username.verifyUsername(
                "alice",
                config,
                sitesToSearch=[broken, working],
                metadata_params={"sites": {}},
            )
        self.assertEqual(scanned, ["GitHub"])


if __name__ == "__main__":
    unittest.main()
