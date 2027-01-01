"""All alarm rules and state. Never prints and never reads the clock."""

import datetime as dt
import logging
import threading
from collections.abc import Iterable
from dataclasses import replace

from .models import Alarm, AlarmError, CheckResult
from .storage import AlarmStorage

logger = logging.getLogger(__name__)

RING_DURATION = dt.timedelta(seconds=60)
MISSED_AFTER = dt.timedelta(seconds=60)
MAX_LABEL_LENGTH = 50
MAX_SNOOZE_MINUTES = 60


class AlarmService:
    """Manages alarms for both the shell and the scheduler thread.

    Every public method holds the lock. Private methods expect it to be held.
    """

    def __init__(self, storage: AlarmStorage) -> None:
        self._storage = storage
        self._lock = threading.Lock()
        self._alarms: dict[int, Alarm] = {alarm.id: alarm for alarm in storage.load()}
        self._ringing: dict[int, dt.datetime] = {}  # alarm ID -> when it started ringing

    def add(self, time: dt.time, label: str, days: Iterable[int], now: dt.datetime) -> Alarm:
        if len(label) > MAX_LABEL_LENGTH:
            raise AlarmError(f"Label must be {MAX_LABEL_LENGTH} characters or fewer.")
        with self._lock:
            alarm_id = max(self._alarms, default=0) + 1
            alarm = Alarm(id=alarm_id, time=time, label=label, days=frozenset(days))
            alarm = replace(alarm, next_trigger=alarm.next_occurrence(now))
            self._alarms[alarm_id] = alarm
            self._save()
            return alarm

    def remove(self, alarm_id: int) -> None:
        with self._lock:
            self._get(alarm_id)
            del self._alarms[alarm_id]
            self._ringing.pop(alarm_id, None)
            self._save()

    def set_enabled(self, alarm_id: int, enabled: bool, now: dt.datetime) -> Alarm:
        with self._lock:
            alarm = self._get(alarm_id)
            if not enabled:
                self._ringing.pop(alarm_id, None)
            if alarm.enabled == enabled:
                return alarm  # Leaves the next ring of a snoozed alarm unchanged

            next_trigger = alarm.next_occurrence(now) if enabled else None
            alarm = replace(alarm, enabled=enabled, next_trigger=next_trigger)
            self._alarms[alarm_id] = alarm
            self._save()
            return alarm

    def list_alarms(self) -> list[Alarm]:
        """Return alarms ordered by next ring, with disabled alarms last."""
        with self._lock:
            return sorted(
                self._alarms.values(),
                key=lambda alarm: (alarm.next_trigger or dt.datetime.max, alarm.id),
            )

    def check_due(self, now: dt.datetime) -> CheckResult:
        """Start any due alarms and report what changed.

        Each due alarm is rescheduled or disabled before the lock is released,
        so the same occurrence can never be found twice.
        """
        result = CheckResult()
        with self._lock:
            for alarm_id, started_at in list(self._ringing.items()):
                # abs() stops the alarm if the clock jumps back, rather than ringing for hours.
                if abs(now - started_at) >= RING_DURATION:
                    del self._ringing[alarm_id]
                    result.expired.append(self._alarms[alarm_id])

            for alarm in list(self._alarms.values()):
                if alarm.next_trigger is None or now < alarm.next_trigger:
                    continue
                if now - alarm.next_trigger > MISSED_AFTER:
                    result.missed.append(alarm)
                else:
                    self._ringing[alarm.id] = now
                    result.started.append(alarm)
                self._alarms[alarm.id] = self._after_trigger(alarm, now)

            if result.started or result.missed:
                self._save()
            result.ringing = [self._alarms[alarm_id] for alarm_id in self._ringing]
        return result

    def snooze(self, minutes: int, now: dt.datetime) -> list[Alarm]:
        """Make every ringing alarm ring again in the given number of minutes."""
        if not 1 <= minutes <= MAX_SNOOZE_MINUTES:
            raise AlarmError(f"Snooze must be between 1 and {MAX_SNOOZE_MINUTES} minutes.")
        with self._lock:
            next_trigger = now + dt.timedelta(minutes=minutes)
            for alarm_id in self._ringing_ids():
                self._alarms[alarm_id] = replace(
                    self._alarms[alarm_id], enabled=True, next_trigger=next_trigger
                )
            snoozed = self._stop_ringing()
            self._save()
            return snoozed

    def dismiss(self) -> list[Alarm]:
        """Stop every ringing alarm. They were already rescheduled when they started."""
        with self._lock:
            self._ringing_ids()
            return self._stop_ringing()

    @staticmethod
    def _after_trigger(alarm: Alarm, now: dt.datetime) -> Alarm:
        if alarm.days:
            return replace(alarm, next_trigger=alarm.next_occurrence(now))
        return replace(alarm, enabled=False, next_trigger=None)

    def _get(self, alarm_id: int) -> Alarm:
        try:
            return self._alarms[alarm_id]
        except KeyError:
            raise AlarmError(f"Alarm {alarm_id} not found.") from None

    def _ringing_ids(self) -> list[int]:
        if not self._ringing:
            raise AlarmError("No alarm is ringing.")
        return list(self._ringing)

    def _stop_ringing(self) -> list[Alarm]:
        stopped = [self._alarms[alarm_id] for alarm_id in self._ringing]
        self._ringing.clear()
        return stopped

    def _save(self) -> None:
        # Must not raise: in check_due, an error here would stop a due alarm from ringing.
        try:
            self._storage.save(list(self._alarms.values()))
        except OSError as error:
            logger.warning("Could not save alarms: %s", error)
