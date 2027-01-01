"""The interactive shell: reads commands and displays results."""

import cmd
import datetime as dt
import re
from collections.abc import Callable
from typing import TextIO

from .models import Alarm, AlarmError, CheckResult
from .service import AlarmService

DAY_NAMES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DEFAULT_SNOOZE_MINUTES = 5

HELP_TEXT = """\
Commands:
  add HH:MM [label] [--days mon,wed]   Add an alarm (24-hour time, --days goes last)
  list                                 Show all alarms
  remove ID                            Delete an alarm
  enable ID                            Turn an alarm on
  disable ID                           Turn an alarm off
  snooze [minutes]                     Ring again later (default 5, maximum 60)
  dismiss                              Stop all ringing alarms
  help                                 Show this help
  quit                                 Exit (alarms only ring while this is open)"""


def parse_time(text: str) -> dt.time:
    match = re.fullmatch(r"([0-9]{1,2}):([0-9]{2})", text)
    if match:
        hour, minute = int(match[1]), int(match[2])
        if hour <= 23 and minute <= 59:
            return dt.time(hour, minute)
    raise AlarmError(f"Invalid time '{text}'. Use 24-hour HH:MM, such as 07:30 or 18:45.")


def parse_days(text: str) -> frozenset[int]:
    names = [name for name in re.split(r"[,\s]+", text.lower()) if name]
    if not names:
        raise AlarmError("--days needs at least one day, such as --days mon,wed.")
    for name in names:
        if name not in DAY_NAMES:
            raise AlarmError(f"Unknown day '{name}'. Use: {', '.join(DAY_NAMES)}.")
    return frozenset(DAY_NAMES.index(name) for name in names)


def parse_whole_number(text: str, name: str) -> int:
    if not re.fullmatch(r"[0-9]{1,9}", text):
        raise AlarmError(f"{name} must be a whole number.")
    return int(text)


def parse_add(line: str) -> tuple[dt.time, str, frozenset[int]]:
    """Split the text after `add` into a time, a label and days."""
    main_part, days_option, days_text = line.partition("--days")
    words = main_part.split()
    if not words:
        raise AlarmError("Usage: add HH:MM [label] [--days mon,wed]")

    time, label_words = parse_time(words[0]), words[1:]
    # Without this, "7:30 pm" would silently become a 07:30 alarm labelled "pm".
    if label_words and label_words[0].lower() in ("am", "pm"):
        raise AlarmError("Use 24-hour time without am or pm, such as 19:30.")
    for word in label_words:
        if word.startswith("--"):
            raise AlarmError(f"Unknown option '{word}'. The only option is --days.")

    days = parse_days(days_text) if days_option else frozenset()
    return time, " ".join(label_words), days


def format_days(alarm: Alarm) -> str:
    if not alarm.days:
        return "Once"
    if len(alarm.days) == len(DAY_NAMES):
        return "Every day"
    return ", ".join(DAY_NAMES[day].capitalize() for day in sorted(alarm.days))


def format_trigger(alarm: Alarm) -> str:
    return alarm.next_trigger.strftime("%a %d %b %H:%M") if alarm.next_trigger else "-"


def format_name(alarm: Alarm) -> str:
    return f"{alarm.time:%H:%M} {alarm.label}".strip()


class AlarmShell(cmd.Cmd):
    intro = "Alarm Clock. Type 'help' for commands or 'quit' to exit."
    prompt = "> "

    def __init__(
        self,
        service: AlarmService,
        clock: Callable[[], dt.datetime] = dt.datetime.now,
        stdout: TextIO | None = None,
    ) -> None:
        super().__init__(stdout=stdout)
        self._service = service
        self._clock = clock

    # Commands

    def do_add(self, line: str) -> None:
        time, label, days = parse_add(line)
        alarm = self._service.add(time, label, days, self._clock())
        self._print(
            f"Alarm {alarm.id} set: {format_name(alarm)} ({format_days(alarm)}). "
            f"Next: {format_trigger(alarm)}"
        )

    def do_list(self, line: str) -> None:
        alarms = self._service.list_alarms()
        if not alarms:
            self._print("No alarms set.")
            return
        row = "{:<4} {:<6} {:<28} {:<9} {:<17} {}"
        self._print(row.format("ID", "Time", "Days", "Status", "Next ring", "Label").rstrip())
        for alarm in alarms:
            self._print(
                row.format(
                    alarm.id,
                    f"{alarm.time:%H:%M}",
                    format_days(alarm),
                    "enabled" if alarm.enabled else "disabled",
                    format_trigger(alarm),
                    alarm.label,
                ).rstrip()
            )

    def do_remove(self, line: str) -> None:
        alarm_id = parse_whole_number(line, "Alarm ID")
        self._service.remove(alarm_id)
        self._print(f"Alarm {alarm_id} removed.")

    def do_enable(self, line: str) -> None:
        alarm_id = parse_whole_number(line, "Alarm ID")
        alarm = self._service.set_enabled(alarm_id, True, self._clock())
        self._print(f"Alarm {alarm.id} enabled. Next: {format_trigger(alarm)}")

    def do_disable(self, line: str) -> None:
        alarm_id = parse_whole_number(line, "Alarm ID")
        self._service.set_enabled(alarm_id, False, self._clock())
        self._print(f"Alarm {alarm_id} disabled.")

    def do_snooze(self, line: str) -> None:
        minutes = parse_whole_number(line, "Snooze minutes") if line else DEFAULT_SNOOZE_MINUTES
        for alarm in self._service.snooze(minutes, self._clock()):
            self._print(f"Alarm {alarm.id} snoozed until {alarm.next_trigger:%H:%M}.")

    def do_dismiss(self, line: str) -> None:
        for alarm in self._service.dismiss():
            self._print(f"Alarm {alarm.id} dismissed.")

    def do_help(self, line: str) -> None:
        self._print(HELP_TEXT)

    def do_quit(self, line: str) -> bool:
        self._print("Goodbye.")
        return True

    def do_EOF(self, line: str) -> bool:
        """End of input: Ctrl+Z then Enter on Windows, Ctrl+D elsewhere."""
        self._print("")
        return self.do_quit(line)

    # cmd.Cmd behaviour

    def onecmd(self, line: str) -> bool:
        """Run one command, showing expected errors as a short message."""
        try:
            return bool(super().onecmd(line))
        except AlarmError as error:
            self._print(f"Error: {error}")
            return False

    def emptyline(self) -> bool:
        return False  # By default, cmd.Cmd repeats the previous command

    def default(self, line: str) -> None:
        raise AlarmError(f"Unknown command '{line.split()[0]}'. Type 'help' for commands.")

    # Scheduler output

    def show_result(self, result: CheckResult) -> None:
        """Display a scheduler check. Called from the scheduler thread."""
        messages = [
            f"Missed alarm {alarm.id}: {format_name(alarm)} (due {format_trigger(alarm)})"
            for alarm in result.missed
        ]
        messages += [
            f"Alarm {alarm.id} stopped ringing after no response." for alarm in result.expired
        ]
        messages += [
            f"*** ALARM {alarm.id}: {format_name(alarm)} *** (type 'snooze' or 'dismiss')"
            for alarm in result.started
        ]
        if messages:
            # The user is at the prompt, so start a new line and show the prompt again.
            self.stdout.write("\n" + "\n".join(messages) + "\n" + self.prompt)
        if result.ringing:
            self.stdout.write("\a")  # Terminal bell, repeated on every check
        self.stdout.flush()

    def _print(self, text: str) -> None:
        self.stdout.write(text + "\n")
        self.stdout.flush()
