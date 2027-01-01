# Alarm Clock

An interactive command-line alarm clock written in Python. It supports one-time and repeating alarms, snooze, and saving alarms between runs.

## Requirements

Python 3.10 or later. There are no other dependencies.

## Setup

There is nothing to install. Open a terminal in this folder and check your Python version:

```
python --version
```

On macOS or Linux, you may need to type `python3` instead of `python`.

## Run

```
python -m alarm_clock
```

Keep the program open, because alarms only ring while it is running. Alarms are saved in `.alarm_clock.json` in your home folder. To use another file, add `--file path/to/alarms.json`.

## Commands

| Command | What it does |
|---|---|
| `add HH:MM [label] [--days mon,wed]` | Add an alarm in 24-hour time. It rings once unless you give days. `--days` goes last. |
| `list` | Show all alarms and when each rings next |
| `remove ID` | Delete an alarm |
| `enable ID` / `disable ID` | Turn an alarm on or off |
| `snooze [minutes]` | Make ringing alarms ring again later (1 to 60 minutes, default 5) |
| `dismiss` | Stop all ringing alarms |
| `help` / `quit` | Show the commands / exit |

```
> add 07:30 Gym --days mon,wed,fri
Alarm 1 set: 07:30 Gym (Mon, Wed, Fri). Next: Mon 04 Jan 07:30
```

## Test

```
python -m unittest
```

Add `-v` to see each test name. Tests use a simulated clock, so they finish in about a second.

## Design

| File | Responsibility |
|---|---|
| `models.py` | Alarm data and the next-ring calculation |
| `service.py` | All alarm rules and state, protected by one lock |
| `storage.py` | Reading and writing the JSON file |
| `scheduler.py` | Background thread that checks for due alarms every second |
| `cli.py` | Parsing commands and displaying results |
| `__main__.py` | Startup, shutdown and connecting the parts |

Each alarm stores the exact date and time of its next ring. When it is due, it is rescheduled or disabled in the same locked step that detects it, so it cannot ring twice for the same occurrence.

## Limitations

- An alarm more than 60 seconds late, for example after the computer sleeps, is reported as missed.
- Ringing stops after 60 seconds without a response.
- The sound is the terminal bell, which some terminals mute. A message always appears as well.
- Times follow the computer's local clock, with no special handling for daylight saving changes.
- Run only one copy at a time for each alarm file.
