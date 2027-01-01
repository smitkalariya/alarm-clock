import datetime as dt
import tempfile
import unittest
from pathlib import Path

from alarm_clock.models import Alarm
from alarm_clock.storage import AlarmStorage


class StorageTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "alarms.json"
        self.storage = AlarmStorage(self.path)

    def test_save_and_reload(self):
        alarms = [
            Alarm(1, dt.time(7, 30), "Café", frozenset({0, 2}), True, dt.datetime(2027, 1, 4, 7, 30)),
            Alarm(2, dt.time(22, 0), enabled=False),
        ]
        self.storage.save(alarms)
        self.assertEqual(self.storage.load(), alarms)
        self.assertEqual([file.name for file in self.path.parent.iterdir()], ["alarms.json"])

    def test_missing_file_is_empty(self):
        self.assertEqual(self.storage.load(), [])

    def test_corrupt_file_is_backed_up(self):
        bad_contents = (
            "{not json",
            "42",
            '["text"]',
            '[{"id": 1}]',
            '[{"id": 1, "time": "07:30", "label": "", "days": [7], "enabled": false,'
            ' "next_trigger": null}]',
            '[{"id": 1, "time": "07:30", "label": "", "days": [], "enabled": true,'
            ' "next_trigger": null}]',
            '[{"id": 1, "time": "07:30", "label": "", "days": [], "enabled": true,'
            ' "next_trigger": "2027-01-04T07:30:00+00:00"}]',
            '[{"id": 1, "time": "07:30+00:00", "label": "", "days": [], "enabled": true,'
            ' "next_trigger": "2027-01-04T07:30:00"}]',
        )
        for content in bad_contents:
            with self.subTest(content=content):
                self.path.write_text(content, encoding="utf-8")
                with self.assertLogs("alarm_clock.storage", "WARNING"):
                    self.assertEqual(self.storage.load(), [])
                backup = self.path.with_name("alarms.json.corrupt")
                self.assertEqual(backup.read_text(encoding="utf-8"), content)
                self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
