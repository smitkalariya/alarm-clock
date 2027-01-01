"""Tests the shell, scheduler and service together, using a mocked clock."""

import datetime as dt
import io
import unittest
from unittest.mock import Mock

from alarm_clock.cli import AlarmShell
from alarm_clock.scheduler import AlarmScheduler
from alarm_clock.service import AlarmService
from tests.test_service import NOW, FakeStorage


class AlarmFlowTests(unittest.TestCase):
    def setUp(self):
        self.clock = Mock(return_value=NOW)
        self.output = io.StringIO()
        service = AlarmService(FakeStorage())
        self.shell = AlarmShell(service, clock=self.clock, stdout=self.output)
        self.scheduler = AlarmScheduler(service, self.shell.show_result, clock=self.clock)

    def advance(self, **duration: int) -> None:
        """Move the mocked clock forward, checking once per simulated second."""
        for _ in range(int(dt.timedelta(**duration).total_seconds())):
            self.clock.return_value += dt.timedelta(seconds=1)
            self.scheduler.run_once()

    def times_rung(self) -> int:
        return self.output.getvalue().count("*** ALARM 1")

    def test_add_ring_snooze_ring_dismiss(self):
        self.shell.onecmd("add 07:30 Gym")
        self.advance(minutes=29, seconds=59)
        self.assertEqual(self.times_rung(), 0)

        self.advance(seconds=1)
        self.assertEqual(self.times_rung(), 1)

        self.shell.onecmd("snooze 10")
        self.advance(minutes=10)
        self.assertEqual(self.times_rung(), 2)

        self.shell.onecmd("dismiss")
        self.advance(hours=1)
        self.assertEqual(self.times_rung(), 2)

    def test_disabled_then_removed_alarm_stays_silent(self):
        self.shell.onecmd("add 07:30 Gym")
        self.shell.onecmd("disable 1")
        self.advance(minutes=31)
        self.shell.onecmd("remove 1")
        self.advance(minutes=1)
        self.assertEqual(self.times_rung(), 0)
        self.assertNotIn("\a", self.output.getvalue())


if __name__ == "__main__":
    unittest.main()
