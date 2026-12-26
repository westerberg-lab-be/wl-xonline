"""The rig's trial line as a row of wl-xgameover's trials table, and the rows seen as its `SessionView`
(the plan's Task 5).

**Identical inputs.** A live block is wl-xgameover's own block, so the one thing that could make a live
number differ from the later one is its input. Each row here is the row wl-xgameover's rig-record
reader (`wl_xgameover.preproc.read_rig_session`, through wl-xsavefile's `events.rigtrials`) builds from
the same line, column for column: `tests/test_lines.py` holds the two equal on every session
wl-xgameover's tests copy. The line is read the way wl-xsavefile reads it (`events/rigfields.py`, read
at its `c178b144`): `outcome`, `block` and `condition` as text whatever they hold (a null block or
condition is ""), and every other field read as none when it holds the wrong kind, never refused for
it. wl-xsavefile is not imported:
it is no dependency of the live PC, and wl-xgameover's own readers import it only when called.

**Where the two must part:**
- `start_s` and `stop_s` are NaN. The line carries no trial times; offline they come from the
  strobed words, which no live source carries (wl-xlivefeed phase 2).
- `block_id` is the line's `block_in_session`, and `run_number` its `run_in_session` (or `run` + 1
  where that is not a whole number, as wl-xsavefile numbers a run whose start row it lacks). Offline
  they come from the strobed `BLOCK_START` payload and `runs.jsonl`'s start row, which the rig
  writes from the same counters; the test asserts they agree.
- **An array's `set_size` counts every place when no object of the line says `drawn`.** wl-xgameover's
  reader decides that once for the session: when any line says `drawn`, a place that does not is
  not known. The two part only on a session resumed across the wl-xcon build that added `drawn`
  (XC-543, 2026-11-19), which no rig that streams its lines can write: the stream came later.

- **A line whose `outcome` is null or empty is a trial the rig did not score**: `rig_outcome` is
  missing and `outcome` says so, as wl-xgameover holds a trial the rig's record has no outcome for
  (`session.strobed`). wl-xsavefile's reader would give the text "None", which reads as an outcome
  nobody gave. wl-xcon writes no such line (a trial it cut is `hang`).

**Some keys are optional** (`OPTIONAL`), as wl-xsavefile reads them: a line without `eased` was not
eased, one without `interlude` is no eye-calibration dot shown again partway through a run, and one
without `rig_rt_s` is a trial with no reaction time of the rig's. No line says which program ran the
run, so the live runs' `software` is missing.

**A line missing a key read here (`USED`) is unreadable**, named by the key (`Unreadable`), and
never guessed. A key not read here is ignored, whatever it holds.

**The settings.** Each row keeps its line's `params` under `"params"`; `session_view` splits them
into `setting_<name>` columns (a name whose value varies) and each condition's constants, with
wl-xgameover's own `split_settings`, as its reader does, over the trials that count (`is_counted`): a
calibration dot shown again partway, and a trial another animal ended, have settings of their own. The split is over the task's rows, where
wl-xgameover's reader splits over the session's: the two agree for a session of one task.
"""

from __future__ import annotations

import math
from collections.abc import Mapping

from wl_xgameover.preproc import BLOCK_COLUMNS, RUN_COLUMNS, TRIAL_COLUMNS
from wl_xgameover.session import (INTERLUDE, Identity, SessionView, array_columns, is_counted, split_settings,
                                   strobed)
from wl_xgameover.table import Table

#: The keys of a line read here. A line missing one is `Unreadable`.
USED: frozenset[str] = frozenset({
    "trial_number", "run", "run_in_session", "block_in_session", "block", "condition", "outcome",
    "trial_kind", "stepped", "fluid_ml", "shaping", "params", "stimuli",
})

#: The keys read here that a line may leave out.
OPTIONAL: frozenset[str] = frozenset({"eased", "interlude", "subject", "rig_rt_s"})

#: `USED` in the order a missing key is looked for, so the one named is always the same.
_ORDER = ("trial_number", "run", "run_in_session", "block_in_session", "block", "condition", "outcome",
          "trial_kind", "stepped", "fluid_ml", "shaping", "params", "stimuli")

#: The columns of an empty events table, wl-xgameover's reader's own.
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
    """Text, or none for anything else (wl-xsavefile's `TEXT`)."""
    return value if isinstance(value, str) else None


def _number(value: object) -> float | None:
    """A finite number as a float, or none (wl-xsavefile's `NUMBER`)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _boolean(value: object) -> bool | None:
    return value if isinstance(value, bool) else None


def _name(value: object) -> str:
    """A block's or condition's name, "" for a null (wl-xsavefile's `rigtrials._name`)."""
    return "" if value is None else str(value)


def _eased(value: object) -> int:
    """1 where the line names a setting a person's live change eased, else 0 (wl-xsavefile's `TEXTS`:
    a list of text, or none)."""
    return int(isinstance(value, list) and bool(value) and all(isinstance(item, str) for item in value))


def _objects(value: object) -> list[dict] | None:
    """A list of objects, or none (wl-xsavefile's `OBJECTS`)."""
    if isinstance(value, list) and all(isinstance(item, dict) for item in value):
        return value
    return None


def _says_drawn(stimuli: list[dict]) -> bool:
    """Whether any object of any entry, or of either eye's, carries `drawn` (wl-xsavefile's
    `object_drawn`)."""
    for entry in stimuli:
        holders = [entry, *(eye for eye in (entry.get("left"), entry.get("right")) if isinstance(eye, dict))]
        for holder in holders:
            if any("drawn" in item for item in _objects(holder.get("objects")) or ()):
                return True
    return False


def _array(stimuli: object) -> dict[str, object]:
    """The four array columns after `trial_number`, by wl-xgameover's own `array_columns`: from the one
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
    not a whole number, as wl-xsavefile numbers a run."""
    for key in ("run", "run_in_session"):
        if key not in line:
            raise Unreadable(key)
    if _whole(line["run_in_session"]):
        return line["run_in_session"]
    if _whole(line["run"]):
        return line["run"] + 1
    raise Unreadable("run_in_session", "a line whose run_in_session and run are not whole numbers")


def trial_row(line: dict, *, run_number: int) -> dict:
    """One row of wl-xgameover's `TaskSlice.trials` from one trial line, with the line's `params` under
    `"params"` for `session_view` to split."""
    for key in _ORDER:
        if key not in line:
            raise Unreadable(key)
    if not isinstance(line["params"], dict):
        raise Unreadable("params", "a line whose params is not an object")
    stepped = _boolean(line["stepped"])
    block = line["block_in_session"]
    scored = None if line["outcome"] in (None, "") else str(line["outcome"])
    return {
        "trial_id": line["trial_number"], "run_number": run_number, "block_id": block if _whole(block) else -1,
        "block_type": _name(line["block"]), "start_s": math.nan, "stop_s": math.nan,
        "outcome": strobed(None) if scored is None else scored, "rig_outcome": scored,
        "trial_kind": _text(line["trial_kind"]), "stepped": -1 if stepped is None else int(stepped),
        "condition": _name(line["condition"]), "fluid_ml": _number(line["fluid_ml"]),
        "shaping": _text(line["shaping"]), "eased": _eased(line.get("eased")),
        "rig_rt_s": _number(line.get("rig_rt_s")),
        INTERLUDE: _text(line.get("interlude")), "trial_number": line["trial_number"],
        **_array(line["stimuli"]),
        "params": line["params"],
    }


def subject(line: dict) -> str | None:
    """The animal the line names; None where it names none."""
    return _text(line.get("subject")) or None


def rig_rt_s(line: dict) -> float | None:
    """The rig's own online estimate of the trial's reaction time, in seconds; None where the line
    has none (no go, no response, a break before the answer, a catch trial), never 0 for it."""
    value = _number(line.get("rig_rt_s"))
    return None if value is None or value < 0 else value


def is_dot(line: dict) -> bool:
    """Whether the line is an interlude's: an eye-calibration dot shown again partway through a run."""
    return bool(_text(line.get("interlude")))


def counted(row: dict) -> bool:
    """Whether a row is a trial of its task and its animal (wl-xgameover's `is_counted`)."""
    return is_counted(row[INTERLUDE], row["outcome"])


def session_view(rows_by_run: Mapping[int, list[dict]], *, session: str, subject: str, task: str,
                 demo: bool) -> SessionView:
    """The rows seen of one task, by run number, as wl-xgameover's `SessionView`: its source
    `"live_stream"`, its events empty and its eye `None`, and what the line cannot say (times, the
    task's file and hash, the date) missing."""
    rows = [row for number in sorted(rows_by_run) for row in rows_by_run[number]]
    own = [row for row in rows if counted(row)]
    settings, constants = split_settings([row["condition"] for row in own], [row["params"] for row in own])
    held = [{name: row[name] for name in TRIAL_COLUMNS} for row in rows]
    for position, row in enumerate(row for row, full in zip(held, rows, strict=True) if counted(full)):
        row.update({name: values[position] for name, values in settings.items()})
    trials = Table.from_rows(held, columns=[*TRIAL_COLUMNS, *settings])
    runs = Table.from_rows([{"run_number": number, "task": task, "marked_bad": False} for number in sorted(rows_by_run)],
                           columns=RUN_COLUMNS)
    blocks: dict[int, dict] = {}
    for row in rows:
        if row[INTERLUDE]:  # a calibration dot is a trial of no block: its line's block numbers are 0
            continue
        block = blocks.setdefault(row["block_id"], {"block_id": row["block_id"], "run_number": row["run_number"],
                                                    "block_type": row["block_type"], "n_trials": 0})
        block["n_trials"] += 1
    identity = Identity(identifier=session, subject=subject, session_id=session, session_datetime=None, rig=None,
                        montage_id=None, activation_id=None, supersedes_activation_id=None, demo=demo,
                        source="live_stream")
    return SessionView(identity=identity, runs=runs, blocks=Table.from_rows(blocks.values(), columns=BLOCK_COLUMNS),
                       trials=trials, conditions=constants, events=Table.from_rows([], columns=EVENT_COLUMNS))
