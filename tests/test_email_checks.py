"""Offline tests for the email checks in data/email-data.json.

Requests are captured or faked and never reach a real site.
Run with: python -m unittest tests/test_email_checks.py
"""

import hashlib
import io
import os
import sys
import unittest

from rich.console import Console

sys.path.append(os.path.join(os.path.dirname(__file__), "..", "src"))

import config
from src.modules.utils.input import processInput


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


if __name__ == "__main__":
    unittest.main()
