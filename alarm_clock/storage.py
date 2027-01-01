"""Saves alarms to a JSON file and loads them back."""

import json
import logging
import os
from pathlib import Path

from .models import Alarm

logger = logging.getLogger(__name__)


class AlarmStorage:
    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> list[Alarm]:
        """Return the saved alarms, or an empty list if there are none.

        A corrupt file is kept as a backup. An unreadable file raises OSError,
        so that the caller does not start empty and later overwrite it.
        """
        try:
            text = self._path.read_text(encoding="utf-8")
            return [Alarm.from_dict(item) for item in json.loads(text)]
        except FileNotFoundError:
            return []
        except (ValueError, KeyError, TypeError) as error:
            backup = self._path.with_name(self._path.name + ".corrupt")
            os.replace(self._path, backup)
            logger.warning(
                "Alarm file is corrupt (%s). Starting empty; the old file is now %s",
                error,
                backup,
            )
            return []

    def save(self, alarms: list[Alarm]) -> None:
        """Write to a temporary file, then swap it in, so a crash cannot leave half a file."""
        temporary = self._path.with_name(self._path.name + ".tmp")
        content = json.dumps([alarm.to_dict() for alarm in alarms], indent=2)
        temporary.write_text(content, encoding="utf-8")
        os.replace(temporary, self._path)
