import contextlib
import datetime as dt
import io
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from alarm_clock.__main__ import main
from alarm_clock.cli import AlarmShell, parse_add, parse_days, parse_time
from alarm_clock.models import Alarm, AlarmError
from alarm_clock.service import AlarmService
from alarm_clock.storage import AlarmStorage
from tests.test_service import DUE, NOW, FakeStorage


class ParsingTests(unittest.TestCase):
    def test_valid_times(self):
        for text, expected in {
            "00:00": dt.time(0, 0),
            "7:30": dt.time(7, 30),
            "23:59": dt.time(23, 59),
        }.items():
            with self.subTest(text=text):
                self.assertEqual(parse_time(text), expected)

    def test_invalid_times(self):
        out_of_range = ("24:00", "25:00", "12:60", "99:99", "-1:30")
        wrong_format = ("", "abc", "7.30", "7:3", "0730", "12:", ":30", "007:30", "07:30:00", "7:30pm")
        for text in out_of_range + wrong_format:
            with self.subTest(text=text), self.assertRaisesRegex(AlarmError, "Invalid time"):
                parse_time(text)

    def test_days(self):
        self.assertEqual(parse_days(" Mon,WED, mon"), {0, 2})
        for text in ("", "funday", "mon,xyz"):
            with self.subTest(text=text), self.assertRaises(AlarmError):
                parse_days(text)

    def test_add_arguments(self):
        self.assertEqual(
            parse_add("07:30 Mom's birthday --days mon,fri"),
            (dt.time(7, 30), "Mom's birthday", {0, 4}),
        )
        self.assertEqual(parse_add("07:30"), (dt.time(7, 30), "", frozenset()))

    def test_invalid_add_arguments(self):
        for text in ("", "7:30 pm Gym", "07:30 Gym --day mon", "07:30 --days"):
            with self.subTest(text=text), self.assertRaises(AlarmError):
                parse_add(text)


class ShellTests(unittest.TestCase):
    def setUp(self):
        self.output = io.StringIO()
        self.service = AlarmService(FakeStorage())
        self.shell = AlarmShell(self.service, clock=lambda: NOW, stdout=self.output)

    def run_command(self, line: str) -> str:
        """Run a command that should not exit, and return only its output."""
        self.output.seek(0)
        self.output.truncate()
        self.assertFalse(self.shell.onecmd(line))
        return self.output.getvalue()

    def test_add_list_disable_enable_remove(self):
        self.assertIn("Next: Mon 04 Jan 07:30", self.run_command("add 07:30 Gym"))
        self.assertIn("Gym", self.run_command("list"))
        self.assertIn("disabled", self.run_command("disable 1"))
        self.assertIn("disabled", self.run_command("list"))
        self.assertIn("enabled", self.run_command("enable 1"))
        self.assertIn("removed", self.run_command("remove 1"))
        self.assertIn("No alarms set", self.run_command("list"))

    def test_all_seven_days_are_shown_as_every_day(self):
        output = self.run_command("add 07:30 --days mon,tue,wed,thu,fri,sat,sun")
        self.assertIn("(Every day)", output)

    def test_selected_days_are_listed_in_week_order(self):
        self.assertIn("(Mon, Wed)", self.run_command("add 07:30 --days wed,mon"))

    def test_help_lists_every_command(self):
        output = self.run_command("help")
        for name in ("add", "list", "remove", "enable", "disable", "snooze", "dismiss", "quit"):
            with self.subTest(name=name):
                self.assertIn(f"  {name}", output)

    def test_missed_alarm_is_shown_without_a_beep(self):
        self.run_command("add 07:30 Gym")
        self.shell.show_result(self.service.check_due(DUE + dt.timedelta(hours=2)))
        self.assertIn("Missed alarm 1: 07:30 Gym (due Mon 04 Jan 07:30)", self.output.getvalue())
        self.assertNotIn("\a", self.output.getvalue())

    def test_bad_commands_show_an_error(self):
        for line in ("add 25:00", "remove", "remove abc", "remove 9", "snooze x", "dismiss", "fly"):
            with self.subTest(line=line):
                self.assertTrue(self.run_command(line).startswith("Error: "))

    def test_invalid_add_creates_nothing(self):
        for line in ("add 25:00 Gym", "add 7:30 pm", "add 07:30 --days funday"):
            with self.subTest(line=line):
                self.run_command(line)
                self.assertEqual(self.service.list_alarms(), [])

    def test_blank_line_does_not_repeat_the_last_command(self):
        self.run_command("add 07:30")
        self.assertEqual(self.run_command(""), "")
        self.assertEqual(len(self.service.list_alarms()), 1)

    def test_ringing_alarm_is_shown_and_snoozed(self):
        self.run_command("add 07:30 Gym")
        self.shell.show_result(self.service.check_due(DUE))
        self.assertIn("*** ALARM 1: 07:30 Gym ***", self.output.getvalue())
        self.assertIn("\a", self.output.getvalue())
        self.assertIn("snoozed until 07:05", self.run_command("snooze"))

    def test_quit_and_end_of_input_exit(self):
        self.assertTrue(self.shell.onecmd("quit"))
        self.assertTrue(self.shell.onecmd("EOF"))


class StartupAndShutdownTests(unittest.TestCase):
    def test_unreadable_alarm_file_exits_with_a_message(self):
        with tempfile.TemporaryDirectory() as folder:  # A folder cannot be read as a file
            with contextlib.redirect_stderr(io.StringIO()) as errors:
                exit_code = main(["--file", folder])
        self.assertEqual(exit_code, 1)
        self.assertIn("Cannot open alarm file", errors.getvalue())

    def test_emoji_does_not_crash_redirected_input_or_output(self):
        # 0x81 is not valid in cp1252, and cp1252 cannot represent an emoji.
        stdin = io.TextIOWrapper(io.BytesIO(b"list\nadd 07:30 \x81\nquit\n"), encoding="cp1252")
        stdout = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "alarms.json"
            AlarmStorage(path).save([Alarm(1, dt.time(7, 30), "\u2615 Coffee", enabled=False)])
            with patch("sys.stdin", stdin), patch("sys.stdout", stdout):
                exit_code = main(["--file", str(path)])
        stdout.seek(0)
        self.assertEqual(exit_code, 0)
        self.assertIn("? Coffee", stdout.read())

    def test_ctrl_c_exits_cleanly(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch("builtins.input", side_effect=KeyboardInterrupt):
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    exit_code = main(["--file", str(Path(folder) / "alarms.json")])
        self.assertEqual(exit_code, 0)
        self.assertIn("Goodbye", output.getvalue())
        self.assertNotIn("alarm-scheduler", [thread.name for thread in threading.enumerate()])


if __name__ == "__main__":
    unittest.main()
