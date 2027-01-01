import datetime as dt
import unittest
from concurrent.futures import ThreadPoolExecutor

from alarm_clock.models import Alarm, AlarmError
from alarm_clock.service import AlarmService

NOW = dt.datetime(2027, 1, 4, 7, 0)  # Monday 4 January 2027, 07:00
DUE = dt.datetime(2027, 1, 4, 7, 30)
SECOND = dt.timedelta(seconds=1)
EVERY_DAY = range(7)


class FakeStorage:
    """Keeps alarms in memory and can simulate a full or read-only disk."""

    def __init__(self, alarms: list[Alarm] | None = None, fail: bool = False) -> None:
        self.saved = alarms or []
        self.fail = fail

    def load(self) -> list[Alarm]:
        return list(self.saved)

    def save(self, alarms: list[Alarm]) -> None:
        if self.fail:
            raise OSError("disk full")
        self.saved = alarms


class ServiceTestCase(unittest.TestCase):
    def setUp(self):
        self.storage = FakeStorage()
        self.service = AlarmService(self.storage)

    def add(self, days=(), label="Gym") -> Alarm:
        return self.service.add(dt.time(7, 30), label, days, NOW)

    def only_alarm(self) -> Alarm:
        (alarm,) = self.service.list_alarms()
        return alarm


class ManagingAlarmsTests(ServiceTestCase):
    def test_add_schedules_and_saves(self):
        alarm = self.add()
        self.assertEqual((alarm.id, alarm.next_trigger), (1, DUE))
        self.assertEqual(self.storage.saved, [alarm])

    def test_label_too_long(self):
        with self.assertRaises(AlarmError):
            self.add(label="x" * 51)
        self.assertEqual(self.service.list_alarms(), [])

    def test_remove(self):
        self.add()
        self.service.remove(1)
        self.assertEqual(self.service.list_alarms(), [])
        self.assertEqual(self.storage.saved, [])

    def test_unknown_id(self):
        with self.assertRaisesRegex(AlarmError, "Alarm 9 not found"):
            self.service.remove(9)
        with self.assertRaisesRegex(AlarmError, "Alarm 9 not found"):
            self.service.set_enabled(9, True, NOW)

    def test_disabled_alarm_does_not_ring(self):
        self.add()
        self.service.set_enabled(1, False, NOW)
        self.assertEqual(self.service.check_due(DUE).started, [])

    def test_enable_recalculates_next_trigger(self):
        self.add()
        self.service.set_enabled(1, False, NOW)
        alarm = self.service.set_enabled(1, True, DUE + SECOND)
        self.assertEqual(alarm.next_trigger, DUE + dt.timedelta(days=1))

    def test_new_id_follows_saved_alarms_after_restart(self):
        self.add()
        restarted = AlarmService(self.storage)
        self.assertEqual(restarted.add(dt.time(8, 0), "", (), NOW).id, 2)

    def test_removing_one_alarm_keeps_the_others(self):
        self.add(label="First")
        self.add(label="Second")
        self.service.remove(1)
        self.assertEqual(self.only_alarm().label, "Second")
        self.assertEqual([alarm.id for alarm in self.service.check_due(DUE).started], [2])

    def test_disabling_twice_is_harmless(self):
        self.add()
        self.service.set_enabled(1, False, NOW)
        alarm = self.service.set_enabled(1, False, NOW)
        self.assertEqual((alarm.enabled, alarm.next_trigger), (False, None))

    def test_enabled_state_is_saved(self):
        self.add()
        self.service.set_enabled(1, False, NOW)
        self.assertFalse(self.storage.saved[0].enabled)
        self.service.set_enabled(1, True, NOW)
        self.assertTrue(self.storage.saved[0].enabled)

    def test_re_enabled_alarm_rings(self):
        self.add()
        self.service.set_enabled(1, False, NOW)
        self.service.set_enabled(1, True, NOW)
        self.assertEqual(len(self.service.check_due(DUE).started), 1)

    def test_list_is_empty_at_first(self):
        self.assertEqual(self.service.list_alarms(), [])

    def test_list_is_ordered_by_next_ring_not_clock_time(self):
        self.service.add(dt.time(6, 0), "Tomorrow", (), NOW)
        self.service.add(dt.time(9, 0), "Later today", (), NOW)
        self.service.add(dt.time(8, 0), "Soonest", (), NOW)
        labels = [alarm.label for alarm in self.service.list_alarms()]
        self.assertEqual(labels, ["Soonest", "Later today", "Tomorrow"])

    def test_list_puts_disabled_alarms_last(self):
        self.add()
        self.add()
        self.service.set_enabled(1, False, NOW)
        self.assertEqual([alarm.id for alarm in self.service.list_alarms()], [2, 1])


class DuplicateAlarmTests(ServiceTestCase):
    """Identical alarms are allowed, and each one behaves independently."""

    def setUp(self):
        super().setUp()
        self.first = self.add()
        self.second = self.add()

    def test_duplicates_get_their_own_ids(self):
        self.assertEqual((self.first.id, self.second.id), (1, 2))
        self.assertEqual(len(self.service.list_alarms()), 2)

    def test_each_duplicate_rings_exactly_once(self):
        started = []
        for i in range(120):
            started += self.service.check_due(DUE + i * SECOND).started
        self.assertEqual([alarm.id for alarm in started], [1, 2])

    def test_disabling_one_duplicate_leaves_the_other_active(self):
        self.service.set_enabled(1, False, NOW)
        self.assertEqual([alarm.id for alarm in self.service.check_due(DUE).started], [2])


class TriggeringTests(ServiceTestCase):
    def test_does_not_ring_early(self):
        self.add()
        self.assertEqual(self.service.check_due(DUE - SECOND).started, [])

    def test_one_time_alarm_rings_once_then_is_disabled(self):
        self.add()
        started = [len(self.service.check_due(DUE + i * SECOND).started) for i in range(120)]
        self.assertEqual(sum(started), 1)
        self.assertFalse(self.only_alarm().enabled)

    def test_repeating_alarm_rings_once_per_day(self):
        self.add(days=EVERY_DAY)
        minutes_in_three_days = 3 * 24 * 60
        started = [
            len(self.service.check_due(NOW + dt.timedelta(minutes=i)).started)
            for i in range(minutes_in_three_days)
        ]
        self.assertEqual(sum(started), 3)

    def test_clock_moving_back_does_not_ring_again(self):
        self.add(days=EVERY_DAY)
        self.service.check_due(DUE)
        self.service.check_due(DUE - dt.timedelta(minutes=5))
        self.assertEqual(self.service.check_due(DUE).started, [])

    def test_simultaneous_checks_ring_once(self):
        self.add()
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(self.service.check_due, [DUE] * 50))
        self.assertEqual(sum(len(result.started) for result in results), 1)

    def test_restart_does_not_ring_again(self):
        self.add(days=EVERY_DAY)
        self.service.check_due(DUE)
        restarted = AlarmService(self.storage)
        self.assertEqual(restarted.check_due(DUE + SECOND).started, [])

    def test_late_alarm_is_missed_not_rung(self):
        self.add(days=EVERY_DAY)
        result = self.service.check_due(DUE + dt.timedelta(hours=2))
        self.assertEqual((len(result.missed), result.started, result.ringing), (1, [], []))
        self.assertEqual(self.only_alarm().next_trigger, DUE + dt.timedelta(days=1))

    def test_missed_limit_is_sixty_seconds(self):
        for seconds_late, started, missed in ((60, 1, 0), (61, 0, 1)):
            with self.subTest(seconds_late=seconds_late):
                service = AlarmService(FakeStorage())
                service.add(dt.time(7, 30), "", (), NOW)
                result = service.check_due(DUE + seconds_late * SECOND)
                self.assertEqual((len(result.started), len(result.missed)), (started, missed))

    def test_missed_alarm_is_reported_once(self):
        self.add()
        late = DUE + dt.timedelta(hours=2)
        self.assertEqual(len(self.service.check_due(late).missed), 1)
        self.assertEqual(self.service.check_due(late + SECOND).missed, [])
        self.assertFalse(self.only_alarm().enabled)

    def test_ringing_stops_after_a_minute(self):
        self.add()
        self.service.check_due(DUE)
        self.assertEqual(len(self.service.check_due(DUE + 59 * SECOND).ringing), 1)
        result = self.service.check_due(DUE + 60 * SECOND)
        self.assertEqual((len(result.expired), result.ringing), (1, []))

    def test_clock_moving_back_an_hour_stops_the_ringing(self):
        self.add()
        self.service.check_due(DUE)
        self.assertEqual(len(self.service.check_due(DUE - SECOND).ringing), 1)
        result = self.service.check_due(DUE - dt.timedelta(hours=1))
        self.assertEqual((len(result.expired), result.ringing), (1, []))

    def test_failed_save_does_not_stop_the_alarm(self):
        self.add()
        self.storage.fail = True
        with self.assertLogs("alarm_clock.service", "WARNING"):
            result = self.service.check_due(DUE)
        self.assertEqual(len(result.started), 1)


class RespondingTests(ServiceTestCase):
    def test_snooze_rings_again_once(self):
        self.add()
        self.service.check_due(DUE)
        self.service.snooze(10, DUE)
        later = DUE + dt.timedelta(minutes=10)
        self.assertEqual(self.service.check_due(later - SECOND).started, [])
        self.assertEqual(len(self.service.check_due(later).started), 1)
        self.assertEqual(self.service.check_due(later + SECOND).started, [])

    def test_repeating_alarm_returns_to_schedule_after_snooze(self):
        self.add(days=EVERY_DAY)
        self.service.check_due(DUE)
        self.service.snooze(10, DUE)
        self.service.check_due(DUE + dt.timedelta(minutes=10))
        self.assertEqual(self.only_alarm().next_trigger, DUE + dt.timedelta(days=1))

    def test_snooze_applies_to_every_ringing_alarm(self):
        self.add()
        self.add()
        self.service.check_due(DUE)
        self.assertEqual([alarm.id for alarm in self.service.snooze(5, DUE)], [1, 2])
        self.assertEqual(self.service.check_due(DUE + SECOND).ringing, [])
        later = DUE + dt.timedelta(minutes=5)
        self.assertEqual(len(self.service.check_due(later).started), 2)

    def test_snoozed_alarm_survives_a_restart(self):
        self.add()
        self.service.check_due(DUE)
        self.service.snooze(10, DUE)
        restarted = AlarmService(self.storage)
        later = DUE + dt.timedelta(minutes=10)
        self.assertEqual(len(restarted.check_due(later).started), 1)

    def test_enabling_a_snoozed_alarm_keeps_the_snooze(self):
        self.add(days=EVERY_DAY)
        self.service.check_due(DUE)
        self.service.snooze(10, DUE)
        alarm = self.service.set_enabled(1, True, DUE)
        self.assertEqual(alarm.next_trigger, DUE + dt.timedelta(minutes=10))

    def test_shortest_and_longest_snooze(self):
        for minutes in (1, 60):
            with self.subTest(minutes=minutes):
                service = AlarmService(FakeStorage())
                service.add(dt.time(7, 30), "", (), NOW)
                service.check_due(DUE)
                (alarm,) = service.snooze(minutes, DUE)
                self.assertEqual(alarm.next_trigger, DUE + dt.timedelta(minutes=minutes))

    def test_snooze_range(self):
        self.add()
        self.service.check_due(DUE)
        for minutes in (0, 61):
            with self.subTest(minutes=minutes), self.assertRaises(AlarmError):
                self.service.snooze(minutes, DUE)

    def test_dismiss_stops_ringing(self):
        self.add()
        self.service.check_due(DUE)
        self.service.dismiss()
        self.assertEqual(self.service.check_due(DUE + SECOND).ringing, [])

    def test_nothing_ringing(self):
        with self.assertRaisesRegex(AlarmError, "No alarm is ringing"):
            self.service.dismiss()
        with self.assertRaisesRegex(AlarmError, "No alarm is ringing"):
            self.service.snooze(5, NOW)

    def test_removing_or_disabling_stops_ringing(self):
        self.add()
        self.add()
        self.service.check_due(DUE)
        self.service.remove(1)
        self.service.set_enabled(2, False, DUE)
        self.assertEqual(self.service.check_due(DUE + SECOND).ringing, [])


if __name__ == "__main__":
    unittest.main()
