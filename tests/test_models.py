import datetime as dt
import unittest

from alarm_clock.models import Alarm

MONDAY = dt.datetime(2027, 1, 4, 7, 0)  # Monday 4 January 2027, 07:00


def alarm_at(hour: int, minute: int, *days: int) -> Alarm:
    return Alarm(id=1, time=dt.time(hour, minute), days=frozenset(days))


class NextOccurrenceTests(unittest.TestCase):
    def test_later_today(self):
        self.assertEqual(
            alarm_at(7, 30).next_occurrence(MONDAY), dt.datetime(2027, 1, 4, 7, 30)
        )

    def test_passed_time_moves_to_tomorrow(self):
        self.assertEqual(alarm_at(6, 0).next_occurrence(MONDAY), dt.datetime(2027, 1, 5, 6, 0))

    def test_current_minute_moves_to_tomorrow(self):
        for seconds in (0, 20):
            with self.subTest(seconds=seconds):
                now = MONDAY + dt.timedelta(seconds=seconds)
                self.assertEqual(
                    alarm_at(7, 0).next_occurrence(now), dt.datetime(2027, 1, 5, 7, 0)
                )

    def test_next_selected_weekday(self):
        self.assertEqual(
            alarm_at(6, 0, 0, 2).next_occurrence(MONDAY), dt.datetime(2027, 1, 6, 6, 0)
        )

    def test_same_weekday_rolls_over_to_next_week(self):
        self.assertEqual(
            alarm_at(6, 0, 0).next_occurrence(MONDAY), dt.datetime(2027, 1, 11, 6, 0)
        )

    def test_year_rollover(self):
        new_years_eve = dt.datetime(2027, 12, 31, 23, 59)
        self.assertEqual(
            alarm_at(0, 0).next_occurrence(new_years_eve), dt.datetime(2028, 1, 1, 0, 0)
        )


if __name__ == "__main__":
    unittest.main()
