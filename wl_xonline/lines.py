"""The rig's trial line as a row of wl-xeval's trials table, and the rows seen as its `SessionView`
(the plan's Task 5).

**Identical inputs.** A live block is wl-xeval's own block, so the one thing that could make a live
number differ from the later one is its input. Each row here is the row wl-xeval's rig-record
reader (`wl_xeval.preproc.read_rig_session`, through wl-preproc's `events.rigtrials`) builds from
the same line, column for column: `tests/test_lines.py` holds the two equal on every session
wl-xeval's tests copy. The line is read the way wl-preproc reads it (`events/rigfields.py`, read
at its `df87f9c`): `outcome`, `block` and `condition` as text whatever they hold, and every other
field read as none when it holds the wrong kind, never refused for it. wl-preproc is not imported:
it is no dependency of the live PC, and wl-xeval's own readers import it only when called.

**Where the two must part:**
- `start_s` and `stop_s` are NaN. The line carries no trial times; offline they come from the
  strobed words, which no live source carries (wl-xonline phase 2).
- `block_id` is the line's `block_in_session`, and `run_number` its `run_in_session` (or `run` + 1
  where that is not a whole number, as wl-preproc numbers a run whose start row it lacks). Offline
  they come from the strobed `BLOCK_START` payload and `runs.jsonl`'s start row, which the rig
  writes from the same counters; the test asserts they agree.
- **An array's `set_size` counts every place when no object of the line says `drawn`.** wl-xeval's
  reader decides that once for the session: when any line says `drawn`, a place that does not is
  not known. The two part only on a session resumed across the wl-xcon build that added `drawn`
  (XC-543, 2026-11-19), which no rig that streams its lines can write: the stream came later.

**A line missing a key read here (`USED`) is unreadable**, named by the key (`Unreadable`), and
never guessed. A key not read here is ignored, whatever it holds.

**The settings.** Each row keeps its line's `params` under `"params"`; `session_view` splits them
into `setting_<name>` columns (a name whose value varies) and each condition's constants, with
wl-xeval's own `split_settings`, as its reader does. The split is over the task's rows, where
wl-xeval's reader splits over the session's: the two agree for a session of one task.
"""

from __future__ import annotations

import math
from collections.abc import Mapping

from wl_xeval.preproc import BLOCK_COLUMNS, RUN_COLUMNS, TRIAL_COLUMNS
from wl_xeval.session import Identity, SessionView, array_columns, split_settings
from wl_xeval.table import Table

#: The keys of a line read here. A line missing one is `Unreadable`.
USED: frozenset[str] = frozenset({
    "trial_number", "run", "run_in_session", "block_in_session", "block", "condition", "outcome",
    "trial_kind", "stepped", "fluid_ml", "shaping", "params", "stimuli",
})

#: `USED` in the order a missing key is looked for, so the one named is always the same.
_ORDER = ("trial_number", "run", "run_in_session", "block_in_session", "block", "condition", "outcome",
          "trial_kind", "stepped", "fluid_ml", "shaping", "params", "stimuli")

#: The columns of an empty events table, wl-xeval's reader's own.
EVENT_COLUMNS = ("time_s", "code", "trial_id")


class Unreadable(Exception):
    """A line the live table cannot be built from: `key` names the key, and `why` says what is
    wrong with it, as the label shows it."""

    def __init__(self, key: str, why: str | None = None):
        self.key = key
        self.why = why or f"a line with no {key}"
        super().__init__(self.why)


def _whole(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _text(value: object) -> str | None:
    """Text, or none for anything else (wl-preproc's `TEXT`)."""
    return value if isinstance(value, str) else None


def _number(value: object) -> float | None:
    """A finite number as a float, or none (wl-preproc's `NUMBER`)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _boolean(value: object) -> bool | None:
    return value if isinstance(value, bool) else None


def _objects(value: object) -> list[dict] | None:
    """A list of objects, or none (wl-preproc's `OBJECTS`)."""
    if isinstance(value, list) and all(isinstance(item, dict) for item in value):
        return value
    return None


def _says_drawn(stimuli: list[dict]) -> bool:
    """Whether any object of any entry, or of either eye's, carries `drawn` (wl-preproc's
    `object_drawn`)."""
    for entry in stimuli:
        holders = [entry, *(eye for eye in (entry.get("left"), entry.get("right")) if isinstance(eye, dict))]
        for holder in holders:
            if any("drawn" in item for item in _objects(holder.get("objects")) or ()):
                return True
    return False


def _array(stimuli: object) -> dict[str, object]:
    """The four array columns after `trial_number`, by wl-xeval's own `array_columns`: from the one
    `show` entry with objects of its own, its `target`, and each object's polar angle (`polar`, or
    `direction` before its rename), eccentricity and `drawn`."""
    entries = _objects(stimuli) or []
    says_drawn = _says_drawn(entries)
    arrays = [entry for entry in entries
              if _text(entry.get("kind")) == "show" and _objects(entry.get("objects"))]
    if len(arrays) != 1:
        return array_columns(None, (), says_drawn)
    (entry,) = arrays
    target = entry.get("target")
    places = [(_number(place.get("polar" if "polar" in place else "direction")),
               _number(place.get("eccentricity")), _boolean(place.get("drawn")))
              for place in entry["objects"]]
    return array_columns(target if _whole(target) else None, places, says_drawn)


def run_number(line: dict) -> int:
    """The run's number in the session: the line's `run_in_session`, or its `run` + 1 where that is
    not a whole number, as wl-preproc numbers a run."""
    for key in ("run", "run_in_session"):
        if key not in line:
            raise Unreadable(key)
    if _whole(line["run_in_session"]):
        return line["run_in_session"]
    if _whole(line["run"]):
        return line["run"] + 1
    raise Unreadable("run_in_session", "a line whose run_in_session and run are not whole numbers")


def trial_row(line: dict, *, run_number: int) -> dict:
    """One row of wl-xeval's `TaskSlice.trials` from one trial line, with the line's `params` under
    `"params"` for `session_view` to split."""
    for key in _ORDER:
        if key not in line:
            raise Unreadable(key)
    if not isinstance(line["params"], dict):
        raise Unreadable("params", "a line whose params is not an object")
    stepped = _boolean(line["stepped"])
    block = line["block_in_session"]
    return {
        "trial_id": line["trial_number"], "run_number": run_number, "block_id": block if _whole(block) else -1,
        "block_type": str(line["block"]), "start_s": math.nan, "stop_s": math.nan,
        "outcome": str(line["outcome"]), "rig_outcome": str(line["outcome"]),
        "trial_kind": _text(line["trial_kind"]), "stepped": -1 if stepped is None else int(stepped),
        "condition": str(line["condition"]), "fluid_ml": _number(line["fluid_ml"]),
        "shaping": _text(line["shaping"]), "trial_number": line["trial_number"],
        **_array(line["stimuli"]),
        "params": line["params"],
    }


def session_view(rows_by_run: Mapping[int, list[dict]], *, session: str, subject: str, task: str,
                 demo: bool) -> SessionView:
    """The rows seen of one task, by run number, as wl-xeval's `SessionView`: its source
    `"live_stream"`, its events empty and its eye `None`, and what the line cannot say (times, the
    task's file and hash, the date) missing."""
    rows = [row for number in sorted(rows_by_run) for row in rows_by_run[number]]
    settings, constants = split_settings([row["condition"] for row in rows], [row["params"] for row in rows])
    trials = Table.from_rows(
        [{**{name: row[name] for name in TRIAL_COLUMNS},
          **{name: values[position] for name, values in settings.items()}} for position, row in enumerate(rows)],
        columns=[*TRIAL_COLUMNS, *settings])
    runs = Table.from_rows([{"run_number": number, "task": task, "marked_bad": False} for number in sorted(rows_by_run)],
                           columns=RUN_COLUMNS)
    blocks: dict[int, dict] = {}
    for row in rows:
        block = blocks.setdefault(row["block_id"], {"block_id": row["block_id"], "run_number": row["run_number"],
                                                    "block_type": row["block_type"], "n_trials": 0})
        block["n_trials"] += 1
    identity = Identity(identifier=session, subject=subject, session_id=session, session_datetime=None, rig=None,
                        montage_id=None, activation_id=None, supersedes_activation_id=None, demo=demo,
                        source="live_stream")
    return SessionView(identity=identity, runs=runs, blocks=Table.from_rows(blocks.values(), columns=BLOCK_COLUMNS),
                       trials=trials, conditions=constants, events=Table.from_rows([], columns=EVENT_COLUMNS))
