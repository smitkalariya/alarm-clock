"""Data types shared by the rest of the application."""

import datetime as dt
from dataclasses import dataclass, field
from typing import Any


class AlarmError(Exception):
    """A problem the user can fix, such as invalid input or an unknown ID."""


@dataclass(frozen=True)
class Alarm:
    """One alarm. Immutable, so threads can share it; changes create a new object."""

    id: int
    time: dt.time
    label: str = ""
    days: frozenset[int] = frozenset()  # Monday is 0; empty means one-time
    enabled: bool = True
    next_trigger: dt.datetime | None = None  # None when disabled

    def next_occurrence(self, after: dt.datetime) -> dt.datetime:
        """Return the first valid date and time strictly later than `after`."""
        # Offset 7 covers a weekly alarm whose time has already passed today.
        for offset in range(8):
            day = after.date() + dt.timedelta(days=offset)
            candidate = dt.datetime.combine(day, self.time)
            if candidate > after and (not self.days or day.weekday() in self.days):
                return candidate
        raise ValueError(f"Alarm {self.id} has no valid days")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "time": self.time.strftime("%H:%M"),
            "label": self.label,
            "days": sorted(self.days),
            "enabled": self.enabled,
            "next_trigger": self.next_trigger.isoformat() if self.next_trigger else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Alarm":
        """Build an alarm from saved data, raising an error if it is not usable."""
        days = frozenset(data["days"])
        if not days <= set(range(7)):
            raise ValueError("days must be between 0 and 6")

        time = dt.time.fromisoformat(data["time"])
        saved_trigger = data["next_trigger"]
        next_trigger = dt.datetime.fromisoformat(saved_trigger) if saved_trigger else None
        enabled = bool(data["enabled"])
        if enabled and next_trigger is None:
            raise ValueError("an enabled alarm needs a next_trigger")
        # Python cannot compare times that have a time zone with the local times used here.
        if time.tzinfo or (next_trigger and next_trigger.tzinfo):
            raise ValueError("times must not include a time zone")

        return cls(
            id=int(data["id"]),
            time=time,
            label=str(data["label"]),
            days=days,
            enabled=enabled,
            next_trigger=next_trigger,
        )


@dataclass
class CheckResult:
    """What happened during one scheduler check.

    Alarms in `started` and `missed` are shown as they were before being
    rescheduled, so `next_trigger` is the time they were due.
    """

    started: list[Alarm] = field(default_factory=list)
    missed: list[Alarm] = field(default_factory=list)
    expired: list[Alarm] = field(default_factory=list)
    ringing: list[Alarm] = field(default_factory=list)
