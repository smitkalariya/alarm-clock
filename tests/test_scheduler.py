import datetime as dt
import threading
import unittest

from alarm_clock.scheduler import AlarmScheduler
from alarm_clock.service import AlarmService
from tests.test_service import DUE, NOW, FakeStorage


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.service = AlarmService(FakeStorage())
        self.service.add(dt.time(7, 30), "", (), NOW)

    def test_run_once_uses_the_clock_and_reports_the_result(self):
        results = []
        times = iter([NOW, DUE])
        scheduler = AlarmScheduler(self.service, results.append, clock=lambda: next(times))
        scheduler.run_once()
        scheduler.run_once()
        self.assertEqual([len(result.started) for result in results], [0, 1])

    def test_thread_survives_an_error_and_stops(self):
        recovered = threading.Event()
        calls = []

        def fail_first_time(result):
            calls.append(result)
            if len(calls) == 1:
                raise RuntimeError("display failed")
            recovered.set()

        scheduler = AlarmScheduler(
            self.service, fail_first_time, clock=lambda: NOW, interval=0.01
        )
        with self.assertLogs("alarm_clock.scheduler", "ERROR"):
            scheduler.start()
            self.assertTrue(recovered.wait(timeout=5))
            scheduler.stop()
        self.assertNotIn("alarm-scheduler", [thread.name for thread in threading.enumerate()])


if __name__ == "__main__":
    unittest.main()
