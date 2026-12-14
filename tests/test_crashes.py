"""Offline tests for crashes and lost results.

Every HTTP call is faked, so no request leaves the machine.
Run with: python -m unittest tests/test_crashes.py
"""

import asyncio
import contextlib
import copy
import io
import json
import logging
import os
import shutil
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import requests
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas as reportlabCanvas
from multidict import CIMultiDict, CIMultiDictProxy
from rich.console import Console

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.append(os.path.join(REPO, "src"))
sys.path.append(os.path.join(REPO, "src", "modules"))
sys.path.append(REPO)

import blackbird
import config

from src.modules.ai import key_manager
from src.modules.core import email as emailCheck
from src.modules.core import username as usernameCheck
from src.modules.export import dump
from src.modules.export import pdf as pdfExport
from src.modules.export.file_operations import createSaveDirectory
from src.modules.utils import http_client, parse
from src.modules.utils.file_operations import getLinesFromFile
from src.modules.utils.log import logError
from src.modules.whatsmyname import list_operations

# logError writes to the root logger; keep test output clean
logging.getLogger().addHandler(logging.NullHandler())

VALID_LIST = {
    "license": [],
    "authors": [],
    "categories": ["social"],
    "sites": [
        {
            "name": "Example",
            "uri_check": "https://example.invalid/{account}",
            "e_code": 200,
            "e_string": "profile",
            "m_string": "missing",
            "m_code": 404,
            "cat": "social",
        }
    ],
}


def makeConfig(directory, **extra):
    cfg = SimpleNamespace(
        verbose=False,
        console=Console(file=io.StringIO()),
        proxy=None,
        timeout=5,
        userAgent="blackbird-tests",
        USERNAME_LIST_URL="https://list.invalid/wmn-data.json",
        USERNAME_LIST_PATH=os.path.join(directory, "wmn-data.json"),
        EMAIL_LIST_PATH=os.path.join(REPO, "data", "email-data.json"),
        pdf=False,
        dump=False,
        currentUser=None,
        currentEmail=None,
        saveDirectory=directory,
    )
    cfg.__dict__.update(extra)
    return cfg


class FakeSyncResponse:
    def __init__(self, status_code=200, text="", headers=None, content=b""):
        self.status_code = status_code
        self.text = text
        self.headers = requests.structures.CaseInsensitiveDict(headers or {})
        self.content = content

    def json(self):
        # Raises on invalid JSON the way requests does
        return requests.models.complexjson.loads(self.text)


class TempDirTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)


class TestSiteListUpdate(TempDirTestCase):
    def setUp(self):
        super().setUp()
        self.cfg = makeConfig(self.tmp)
        with open(self.cfg.USERNAME_LIST_PATH, "w", encoding="UTF-8") as f:
            json.dump(VALID_LIST, f)
        with open(self.cfg.USERNAME_LIST_PATH, "rb") as f:
            self.original = f.read()

    def assertListIntact(self):
        with open(self.cfg.USERNAME_LIST_PATH, "rb") as f:
            self.assertEqual(f.read(), self.original)
        self.assertEqual(os.listdir(self.tmp), ["wmn-data.json"])

    def checkUpdatesWith(self, response):
        with mock.patch.object(
            list_operations, "do_sync_request", return_value=response
        ):
            return list_operations.checkUpdates(self.cfg)

    def test_failed_request_keeps_local_list(self):
        # Offline, DNS failure, connection refused, --timeout 0
        self.assertTrue(self.checkUpdatesWith(None))
        self.assertListIntact()

    def test_error_page_keeps_local_list(self):
        # 503, 429 or a captive portal
        response = FakeSyncResponse(503, "<html>Service Unavailable</html>")
        self.assertTrue(self.checkUpdatesWith(response))
        self.assertListIntact()

    def test_json_that_is_not_a_site_list_is_not_written(self):
        response = FakeSyncResponse(200, '{"message": "API rate limit exceeded"}')
        self.assertTrue(self.checkUpdatesWith(response))
        self.assertListIntact()

    def test_download_list_never_truncates(self):
        with mock.patch.object(list_operations, "do_sync_request", return_value=None):
            self.assertFalse(list_operations.downloadList(self.cfg))
        self.assertListIntact()

    def test_no_list_and_no_download_is_reported(self):
        os.remove(self.cfg.USERNAME_LIST_PATH)
        self.assertFalse(self.checkUpdatesWith(None))
        self.assertEqual(os.listdir(self.tmp), [])

    def test_successful_update_still_replaces_list(self):
        os.chmod(self.cfg.USERNAME_LIST_PATH, 0o640)
        new = dict(VALID_LIST, sites=VALID_LIST["sites"] * 2)
        self.assertTrue(self.checkUpdatesWith(FakeSyncResponse(200, json.dumps(new))))
        with open(self.cfg.USERNAME_LIST_PATH, encoding="UTF-8") as f:
            self.assertEqual(len(json.load(f)["sites"]), 2)
        self.assertEqual(os.stat(self.cfg.USERNAME_LIST_PATH).st_mode & 0o777, 0o640)
        self.assertEqual(os.listdir(self.tmp), ["wmn-data.json"])


class TestLogErrorWithoutConfig(TempDirTestCase):
    def test_log_error_accepts_no_config(self):
        try:
            raise ValueError("boom")
        except ValueError as e:
            logError(e, "message", None)

    def test_corrupt_key_file_is_treated_as_missing(self):
        cfg = makeConfig(self.tmp)
        keyPath = os.path.join(self.tmp, ".ai_key.json")
        for content in ['{"api_key": "TEST-KE', "", '"TEST-KEY"', "[]"]:
            with self.subTest(content=content):
                with open(keyPath, "w") as f:
                    f.write(content)
                with mock.patch.object(key_manager, "KEY_PATH", key_manager.Path(keyPath)):
                    self.assertIsNone(key_manager.load_api_key_from_file(cfg))


class TestAvatarDownload(TempDirTestCase):
    PARAMS = [
        {"schema": "JSON", "type": "Image", "name": "Avatar", "path": ["avatar"]},
        {"schema": "JSON", "type": "String", "name": "Name", "path": ["name"]},
    ]
    RESPONSE = {
        "json": {"avatar": "https://img.invalid/a.png", "name": "Jane Doe"},
        "content": "",
    }

    def extract(self, avatarResponse):
        os.makedirs(os.path.join(self.tmp, "images_jane"))
        cfg = makeConfig(self.tmp, pdf=True, currentUser="jane")
        with mock.patch.object(parse, "do_sync_request", return_value=avatarResponse):
            items = parse.extractMetadata(
                copy.deepcopy(self.PARAMS), self.RESPONSE, "Site", cfg
            )
        byName = {item["name"]: item for item in items}
        self.assertEqual(byName["Name"]["value"], "Jane Doe")
        return byName["Avatar"]

    def test_failed_avatar_request_keeps_metadata(self):
        self.assertFalse(self.extract(None)["downloaded"])

    def test_avatar_without_content_type_keeps_metadata(self):
        response = FakeSyncResponse(200, headers={}, content=b"\x89PNG")
        self.assertFalse(self.extract(response)["downloaded"])

    def test_avatar_is_still_downloaded(self):
        response = FakeSyncResponse(
            200, headers={"Content-Type": "image/png"}, content=b"\x89PNG"
        )
        self.assertTrue(self.extract(response)["downloaded"])
        with open(os.path.join(self.tmp, "images_jane", "Site_image.jpg"), "rb") as f:
            self.assertEqual(f.read(), b"\x89PNG")


class FakeAiohttpResponse:
    """A response labelled application/json, parsed the way aiohttp 3.12 does."""

    def __init__(self, body, status=200):
        self.body = body
        self.status = status
        self.headers = CIMultiDictProxy(
            CIMultiDict({"Content-Type": "application/json; charset=utf-8"})
        )

    async def text(self):
        return self.body.decode("utf-8")

    async def read(self):
        return self.body

    async def json(self, **kwargs):
        stripped = self.body.strip()
        return json.loads(stripped.decode("utf-8")) if stripped else None


class FakeSession:
    def __init__(self, response):
        self.response = response

    async def request(self, *args, **kwargs):
        return self.response


class TestJsonBodies(TempDirTestCase):
    def request(self, body, status=200):
        session = FakeSession(FakeAiohttpResponse(body, status))
        return asyncio.run(
            http_client.do_async_request(
                "GET", "https://example.invalid/u", session, makeConfig(self.tmp)
            )
        )

    def test_body_that_is_not_strict_json_is_still_checked(self):
        for body in [
            b'\xef\xbb\xbf{"uuid": "1"}',  # UTF-8 BOM
            b'jsonLoaded({"uuid": "1"})',  # JSONP
            b')]}\'\n{"uuid": "1"}',  # XSSI prefix
        ]:
            with self.subTest(body=body):
                response = self.request(body)
                self.assertIsNotNone(response)
                self.assertEqual(response["status_code"], 200)
                self.assertIn('"uuid"', response["content"])
                self.assertIsNone(response["json"])

    def test_html_error_page_labelled_as_json(self):
        response = self.request(b"<html>Not Found</html>", status=404)
        self.assertIsNotNone(response)
        self.assertEqual(response["status_code"], 404)

    def test_valid_json_is_still_parsed(self):
        self.assertEqual(self.request(b'{"uuid": "1"}')["json"], {"uuid": "1"})


class TestDump(TempDirTestCase):
    def dump(self, name, headers, content, parsed):
        response = {
            "headers": CIMultiDictProxy(CIMultiDict(headers)),
            "content": content,
            "json": parsed,
        }
        cfg = makeConfig(self.tmp, dump=True)
        return dump.dumpContent(self.tmp, {"name": name}, response, cfg)

    def readOnlyFile(self):
        files = os.listdir(self.tmp)
        self.assertEqual(len(files), 1, files)
        with open(os.path.join(self.tmp, files[0]), encoding="utf-8") as f:
            return files[0], f.read()

    def test_response_without_content_type(self):
        self.assertTrue(self.dump("No CType", {}, "FOUNDMARK", None))
        self.assertEqual(self.readOnlyFile(), ("No_CType.txt", "FOUNDMARK"))

    def test_falsy_json_bodies(self):
        for raw, parsed in [("false", False), ("null", None), ("0", 0), ("[]", []), ("{}", {})]:
            with self.subTest(body=raw):
                for name in os.listdir(self.tmp):
                    os.remove(os.path.join(self.tmp, name))
                headers = {"Content-Type": "application/json"}
                self.assertTrue(self.dump("Strava", headers, raw, parsed))
                self.assertEqual(self.readOnlyFile(), ("Strava.json", raw))

    def test_json_and_html_bodies(self):
        body = '{"name": "Zoë"}'
        headers = {"Content-Type": "application/json; charset=utf-8"}
        self.assertTrue(self.dump("J", headers, body, json.loads(body)))
        self.assertEqual(self.readOnlyFile(), ("J.json", body))
        os.remove(os.path.join(self.tmp, "J.json"))
        self.assertTrue(self.dump("H", {"Content-Type": "text/html"}, "<p>hi</p>", None))
        self.assertEqual(self.readOnlyFile(), ("H.html", "<p>hi</p>"))


class TestMarkupInText(TempDirTestCase):
    PARAMS = [
        {"schema": "JSON", "type": "String", "name": "Name", "path": ["name"]},
        {"schema": "JSON", "type": "String", "name": "Bio", "path": ["bio"]},
        {"schema": "JSON", "type": "Array", "name": "Links", "path": ["links"],
         "item-path": ["url"]},
    ]
    PROFILE = {
        "name": "Jane Doe [she/her]",
        "bio": "mod of [/r/python]",
        "links": [{"url": "[link=https://evil.example]Paris[/link]"}, {"url": 12345}],
    }

    def output(self, cfg):
        return cfg.console.file.getvalue()

    def test_profile_metadata_is_printed_as_text(self):
        cfg = makeConfig(self.tmp)
        items = parse.extractMetadata(
            copy.deepcopy(self.PARAMS), {"json": self.PROFILE, "content": ""}, "Site", cfg
        )
        byName = {item["name"]: item["value"] for item in items}
        # Stored values stay raw for the exports
        self.assertEqual(byName["Name"], "Jane Doe [she/her]")
        self.assertEqual(byName["Bio"], "mod of [/r/python]")
        self.assertEqual(byName["Links"][1], 12345)
        out = self.output(cfg)
        self.assertIn("Jane Doe [she/her]", out)
        self.assertIn("mod of [/r/python]", out)
        self.assertIn("[link=https://evil.example]Paris[/link]", out)

    def test_verbose_error_with_brackets_is_printed(self):
        cfg = makeConfig(self.tmp, verbose=True)
        try:
            raise ValueError("closing tag '[/b]' doesn't match any open tag")
        except ValueError as e:
            logError(e, "Coudn't check Site https://example.invalid/john[/]", cfg)
        out = self.output(cfg)
        self.assertIn("john[/]", out)
        self.assertIn("'[/b]'", out)

    def test_progress_line_shows_target_with_brackets(self):
        for module, target, sitesAttr in [
            (usernameCheck, "john[/]", "username_sites"),
            (emailCheck, "john[/]@example.com", "email_sites"),
        ]:
            with self.subTest(target=target):
                site = {"name": "Example", "uri_check": "https://example.invalid/{account}",
                        "input_operation": None, "data": None, "headers": None,
                        "method": "GET", "pre_check": None}
                cfg = makeConfig(self.tmp, max_concurrent_requests=1, **{sitesAttr: [site]})
                checked = mock.AsyncMock(return_value={"name": "Example", "status": "NONE"})
                with mock.patch.object(module, "checkSite", checked):
                    results = asyncio.run(module.fetchResults(target, cfg))
                self.assertEqual(len(results["results"]), 1)
                self.assertIn(f'"{target}"', self.output(cfg))


class TestCommandLine(unittest.TestCase):
    # blackbird.initiate() reads the arguments from the working directory's
    # point of view, like the CLI, and fills the shared config module
    def setUp(self):
        saved = dict(vars(config))
        self.addCleanup(lambda: (vars(config).clear(), vars(config).update(saved)))
        os.chdir(REPO)

    def parse(self, *argv):
        with mock.patch.object(sys, "argv", ["blackbird.py", *argv]):
            with contextlib.redirect_stderr(io.StringIO()):
                blackbird.initiate()
        return config

    def assertRejected(self, *argv):
        with self.assertRaises(SystemExit) as raised:
            self.parse(*argv)
        self.assertEqual(raised.exception.code, 2)

    def test_numbers_below_one_are_rejected(self):
        for argv in [
            ("--max-concurrent-requests", "0"),
            ("--max-concurrent-requests", "-1"),
            ("--timeout", "0"),
            ("--timeout", "-5"),
        ]:
            with self.subTest(argv=argv):
                self.assertRejected("-u", "alice", *argv)

    def test_valid_numbers_are_accepted(self):
        cfg = self.parse("-u", "alice", "--timeout", "5", "--max-concurrent-requests", "1")
        self.assertEqual((cfg.timeout, cfg.max_concurrent_requests), (5, 1))
        cfg = self.parse("-u", "alice")
        self.assertEqual((cfg.timeout, cfg.max_concurrent_requests), (30, 30))

    def test_empty_targets_are_rejected(self):
        for argv in [("-u", ""), ("-u", "alice", "  "), ("-e", "")]:
            with self.subTest(argv=argv):
                self.assertRejected(*argv, "--csv")

    def test_targets_are_trimmed(self):
        self.assertEqual(self.parse("-u", " alice ", "bob").username, ["alice", "bob"])
        self.assertEqual(self.parse("-e", "\tjane@example.com ").email, ["jane@example.com"])


class TestTargetFiles(TempDirTestCase):
    def test_blank_lines_and_whitespace_are_skipped(self):
        path = os.path.join(self.tmp, "targets.txt")
        with open(path, "w", newline="") as f:
            f.write("alice\n\n  bob \r\n\t\ncarol\n\n")
        self.assertEqual(getLinesFromFile(path), ["alice", "bob", "carol"])


class RecordingCanvas(reportlabCanvas.Canvas):
    """The real reportlab canvas, recording where each string is drawn."""

    drawn = []

    def drawString(self, x, y, text, *args, **kwargs):
        RecordingCanvas.drawn.append((self.getPageNumber(), y, str(text)))
        return super().drawString(x, y, text, *args, **kwargs)


class TestPdfPagination(unittest.TestCase):
    def setUp(self):
        saved = dict(vars(config))
        self.addCleanup(lambda: (vars(config).clear(), vars(config).update(saved)))
        os.chdir(REPO)
        config.console = Console(file=io.StringIO())
        config.verbose = False
        config.dump = False
        config.pdf = True
        config.ai_analysis = None
        config.currentEmail = None
        config.currentUser = "pagination-test"
        config.dateRaw = "01_01_2026"
        config.datePretty = "January 01, 2026"
        createSaveDirectory(config)
        self.addCleanup(shutil.rmtree, config.saveDirectory, ignore_errors=True)
        RecordingCanvas.drawn = []

    def test_metadata_at_the_bottom_of_a_page_continues_on_the_next(self):
        # 18 results without metadata fill page 1; the 19th has metadata
        accounts = [
            {"name": f"Site{i}", "url": f"https://site{i}.invalid/x", "status": "FOUND",
             "metadata": None}
            for i in range(18)
        ]
        values = [f"value-{i}" for i in range(8)]
        metadata = [
            {"schema": "JSON", "type": "String", "name": f"Field{i}", "path": [str(i)],
             "value": value}
            for i, value in enumerate(values)
        ]
        metadata.append({"schema": "JSON", "type": "Array", "name": "Items", "path": ["a"],
                         "item-path": ["v"], "value": ["item-a", "item-b", "item-c"]})
        accounts.append({"name": "WithMetadata", "url": "https://meta.invalid/x",
                         "status": "FOUND", "metadata": metadata})

        with mock.patch.object(
            pdfExport, "canvas", SimpleNamespace(Canvas=RecordingCanvas)
        ):
            self.assertTrue(pdfExport.saveToPdf(accounts, "username", config))

        for expected in ["WithMetadata"] + values + ["item-a", "item-b", "item-c"]:
            hits = [(page, y) for page, y, text in RecordingCanvas.drawn if text == expected]
            self.assertEqual(len(hits), 1, expected)
            page, y = hits[0]
            # Anything drawn outside the page is silently lost
            self.assertTrue(0 <= y <= letter[1], f"{expected!r} drawn at y={y} on page {page}")


if __name__ == "__main__":
    unittest.main()
