import os
import queue
from pathlib import Path
import sys
import threading
import tempfile
import unittest
from unittest import mock

from blackbird_gui import (
    BlackbirdGui,
    _build_command,
    _build_environment,
    _parse_targets,
    _project_python,
)
from src.modules.utils.filter import filterAccounts


class TestBlackbirdGuiCommand(unittest.TestCase):
    def test_username_is_passed_as_one_argument_without_shell_interpolation(self):
        root = Path("C:/blackbird")
        username = "--json & whoami"

        command = _build_command(
            [username],
            project_root=root,
            python_executable="C:/Python/python.exe",
        )

        self.assertEqual(
            command,
            [
                "C:/Python/python.exe",
                "-u",
                str(root / "blackbird.py"),
                f"--username={username}",
            ],
        )

    def test_lines_detect_emails_without_separate_input_or_flag(self):
        usernames, emails = _parse_targets(
            "hagirama\nme@example.com\n\nsecond-name"
        )

        self.assertEqual(usernames, ["hagirama", "second-name"])
        self.assertEqual(emails, ["me@example.com"])

    def test_mixed_targets_are_single_safe_arguments(self):
        command = _build_command(
            ["hagirama", "second-name"],
            ["me@example.com"],
            options=["--no-nsfw", "--csv"],
            project_root=Path("C:/blackbird"),
            python_executable="C:/Python/python.exe",
        )

        self.assertEqual(
            command,
            [
                "C:/Python/python.exe",
                "-u",
                str(Path("C:/blackbird") / "blackbird.py"),
                "--username=hagirama",
                "second-name",
                "--email=me@example.com",
                "--no-nsfw",
                "--csv",
            ],
        )

    def test_documented_filter_expression_evaluates(self):
        expression = "name~Mastodon and cat=social or e_code<=200"

        self.assertTrue(
            filterAccounts(
                expression,
                {"name": "Mastodon", "cat": "social", "e_code": 404},
            )
        )
        self.assertTrue(
            filterAccounts(
                expression,
                {"name": "Example", "cat": "other", "e_code": 200},
            )
        )
        self.assertFalse(
            filterAccounts(
                expression,
                {"name": "Example", "cat": "other", "e_code": 404},
            )
        )

    def test_subprocess_argument_error_is_reported_to_gui_queue(self):
        app = BlackbirdGui.__new__(BlackbirdGui)
        app.stop_requested = threading.Event()
        app.output_queue = queue.Queue()

        with mock.patch(
            "blackbird_gui.subprocess.Popen",
            side_effect=ValueError("invalid argument"),
        ):
            app._run_cli(["username"], [], [], False, False)

        self.assertEqual(
            app.output_queue.get_nowait(), ("error", "invalid argument")
        )

    def test_cli_output_is_streamed_to_gui_queue_as_utf8(self):
        app = BlackbirdGui.__new__(BlackbirdGui)
        app.stop_requested = threading.Event()
        app.output_queue = queue.Queue()

        with mock.patch(
            "blackbird_gui._build_command",
            return_value=[
                sys.executable,
                "-u",
                "-c",
                "print('FOUND account'); print('Результат поиска')",
            ],
        ):
            app._run_cli(["username"], [], [], False, False)

        self.assertEqual(
            app.output_queue.get_nowait(), ("output", "FOUND account\n")
        )
        self.assertEqual(
            app.output_queue.get_nowait(), ("output", "Результат поиска\n")
        )
        self.assertEqual(app.output_queue.get_nowait(), ("finished", 0))

    def test_gui_disables_cli_file_logging(self):
        environment = _build_environment()

        self.assertEqual(environment["BLACKBIRD_LOG_PATH"], os.devnull)

    def test_gui_forces_utf8_for_cli_output(self):
        environment = _build_environment()

        self.assertEqual(environment["PYTHONUTF8"], "1")
        self.assertEqual(environment["PYTHONIOENCODING"], "utf-8")
        self.assertEqual(environment["PYTHONUNBUFFERED"], "1")

    def test_pythonw_prefers_console_python_sibling(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            pythonw = Path(temporary_directory) / "pythonw.exe"
            python = Path(temporary_directory) / "python.exe"
            pythonw.touch()
            python.touch()
            executable = _project_python(
                Path(temporary_directory), str(pythonw)
            )

        self.assertEqual(executable, str(python))

    def test_project_virtual_environment_is_preferred(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            project_root = Path(temporary_directory)
            virtual_environment_python = (
                project_root / ".venv" / "Scripts" / "python.exe"
            )
            virtual_environment_python.parent.mkdir(parents=True)
            virtual_environment_python.touch()

            executable = _project_python(project_root, "C:/Python/python.exe")

        self.assertEqual(executable, str(virtual_environment_python))


if __name__ == "__main__":
    unittest.main()
