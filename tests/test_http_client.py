import os
import sys
import unittest

sys.path.append(os.path.join(os.path.dirname(__file__), "..", "src"))

from modules.utils.http_client import decode_bytes


class TestDecodeBytes(unittest.TestCase):
    def test_decodes_detected_encoding(self):
        self.assertEqual(decode_bytes("olá".encode("iso-8859-1")), "olá")

    def test_falls_back_for_unknown_encoding(self):
        self.assertEqual(decode_bytes(b"\xff\xfeplain"), "ÿþplain")

    def test_empty_content(self):
        self.assertEqual(decode_bytes(b""), "")


if __name__ == "__main__":
    unittest.main()
