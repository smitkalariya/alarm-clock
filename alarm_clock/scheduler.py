"""Checks for due alarms in the background. Contains no alarm rules."""

import datetime as dt
import logging
import threading
from collections.abc import Callable

from .models import CheckResult
from .service import AlarmService

logger = logging.getLogger(__name__)


class AlarmScheduler:
    def __init__(
        self,
        service: AlarmService,
        on_result: Callable[[CheckResult], None],
        clock: Callable[[], dt.datetime] = dt.datetime.now,
        interval: float = 1.0,
    ) -> None:
        self._service = service
        self._on_result = on_result
        self._clock = clock
        self._interval = interval
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="alarm-scheduler", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        """Ask the thread to finish and wait briefly for it."""
        self._stop_event.set()
        if self._thread.is_alive():
            self._thread.join(timeout=2)

    def run_once(self) -> None:
        """Do a single check. Tests call this directly, without a thread."""
        self._on_result(self._service.check_due(self._clock()))

    def _loop(self) -> None:
        # Waiting on the event, rather than sleeping, lets stop() take effect at once.
        while not self._stop_event.wait(self._interval):
            try:
                self.run_once()
            except Exception:
                logger.exception("Alarm check failed; will try again")
