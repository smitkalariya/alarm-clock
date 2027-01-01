"""Entry point: creates the objects, connects them and handles shutdown."""

import argparse
import io
import logging
import sys
from pathlib import Path

from .cli import AlarmShell
from .scheduler import AlarmScheduler
from .service import AlarmService
from .storage import AlarmStorage

DEFAULT_FILE = Path.home() / ".alarm_clock.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="alarm_clock", description="A simple alarm clock.")
    parser.add_argument(
        "--file",
        type=Path,
        default=DEFAULT_FILE,
        help="where alarms are saved (default: %(default)s)",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")

    # When redirected, these may use an encoding without emoji; show "?" instead of crashing.
    for stream in (sys.stdin, sys.stdout):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="replace")

    try:
        service = AlarmService(AlarmStorage(args.file))
    except OSError as error:
        print(f"Cannot open alarm file: {error}", file=sys.stderr)
        return 1

    shell = AlarmShell(service)
    scheduler = AlarmScheduler(service, on_result=shell.show_result)
    scheduler.start()
    try:
        shell.cmdloop()
    except KeyboardInterrupt:
        print("\nGoodbye.")
    finally:
        scheduler.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
