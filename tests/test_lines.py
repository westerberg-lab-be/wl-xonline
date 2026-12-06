"""The rig's trial line as wl-xeval's row (`wl_xonline/lines.py`): **identical inputs, asserted.**

Every live number is wl-xeval's block run on these rows, so the rows are held to the ones
wl-xeval's own rig-record reader builds (`wl_xeval.preproc.read_rig_session`, through
wl-preproc's readers) from the same `trials.jsonl`, on every session wl-xeval's tests copied from
wl-xcon: the pop-out's, the two reference sessions and the three fuzzed ones.

Review Focus 5 is `test_a_line_missing_a_used_key_is_unreadable_and_named`.
"""

from __future__ import annotations

import copy
import json
import math
import subprocess
import sys
from pathlib import Path

import pytest
from wl_xeval.preproc import read_rig_session
from wl_xeval.table import plain

from wl_xonline.lines import USED, Unreadable, run_number, session_view, trial_row
from wl_xonline.stream import Envelope, Frame
from wl_xonline.tracker import Tracker

#: The columns the live row and wl-xeval's rig-record row share, compared value by value. Only
#: `start_s` and `stop_s` are left out: the line carries no trial times (they are NaN live).
SHARED = ("trial_id", "run_number", "block_id", "block_type", "outcome", "rig_outcome", "trial_kind", "stepped",
          "condition", "fluid_ml", "shaping", "trial_number", "target_place", "target_direction_deg",
          "target_eccentricity_deg", "set_size")


def _lines(folder: Path) -> list[dict]:
    text = (folder / "xcon" / "trials.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _same(a: object, b: object) -> bool:
    """Equal as plain JSON holds them: numpy scalars as Python values, NaN as None, so NaN equals
    NaN."""
    return plain(a) == plain(b)


def _offline(folder: Path):
    subject = _lines(folder)[0]["subject"]
    return read_rig_session(folder, subject, identifier="offline")


def _popout_line(xeval_sessions) -> dict:
    return _lines(xeval_sessions["popout-standard/sessions/2027-01-14_01"])[0]


def test_the_live_rows_equal_wl_xevals_rig_record_rows(xeval_sessions, preproc_root):
    """Row by row, every column the two share is equal; the session's table, its `setting_<name>`
    columns included, and each condition's constants, are equal too."""
    for name, folder in xeval_sessions.items():
        offline = _offline(folder)
        lines_ = _lines(folder)
        assert len(lines_) == len(offline.trials), name
        rows = [trial_row(line, run_number=run_number(line)) for line in lines_]
        for index, row in enumerate(rows):
            for column in SHARED:
                assert _same(row[column], offline.trials[column][index]), (
                    name, index, column, row[column], offline.trials[column][index])
            assert math.isnan(row["start_s"]) and math.isnan(row["stop_s"])
            assert row["rig_outcome"] == row["outcome"]

        by_run: dict[int, list[dict]] = {}
        for row in rows:
            by_run.setdefault(row["run_number"], []).append(row)
        (task,) = offline.tasks()
        live = session_view(by_run, session="live", subject="A", task=task, demo=False)
        live_trials, offline_trials = live.for_task(task).trials, offline.for_task(task).trials
        columns = [column for column in offline_trials.columns if column not in ("start_s", "stop_s")]
        assert columns == [column for column in live_trials.columns if column not in ("start_s", "stop_s")], name
        assert any(column.startswith("setting_") for column in columns), name
        for column in columns:
            assert all(_same(a, b) for a, b in zip(live_trials[column], offline_trials[column], strict=True)), (
                name, column)
        assert live.conditions == offline.conditions, name


def test_the_live_view_is_a_live_streams():
    """Its source is the live stream, it has no events and no eye, and the task's runs are its."""
    line = {"trial_number": 3, "run": 1, "run_in_session": 2, "block_in_session": 4, "block": "b", "condition": "c",
            "outcome": "correct", "trial_kind": None, "stepped": None, "fluid_ml": 0.1, "shaping": None,
            "params": {"x": 1}, "stimuli": None}
    view = session_view({2: [trial_row(line, run_number=2)]}, session="2027-01-14_01", subject="A",
                        task="popout_search", demo=True)
    identity = view.identity
    assert (identity.source, identity.session_id, identity.subject, identity.demo) == (
        "live_stream", "2027-01-14_01", "A", True)
    assert identity.session_datetime is None and view.eye is None and len(view.events) == 0
    assert view.tasks() == ["popout_search"]
    task = view.for_task("popout_search")
    assert task.run_numbers == (2,) and list(task.trials["trial_number"]) == [3]
    assert view.blocks.rows() == [{"block_id": 4, "run_number": 2, "block_type": "b", "start_s": None,
                                   "stop_s": None, "n_trials": 1}]
    assert view.conditions == {"c": {"x": 1}}


def test_a_line_missing_a_used_key_is_unreadable_and_named(xeval_sessions):
    """Each key read, removed in turn, makes the line unreadable, naming that key; and the runner
    counts it unreadable and reads the next line."""
    from wl_xonline.live import LiveRunner

    line = _popout_line(xeval_sessions)
    assert USED == {"trial_number", "run", "run_in_session", "block_in_session", "block", "condition", "outcome",
                    "trial_kind", "stepped", "fluid_ml", "shaping", "params", "stimuli"}
    for key in sorted(USED):
        broken = {name: value for name, value in line.items() if name != key}
        with pytest.raises(Unreadable) as raised:
            trial_row(broken, run_number=1)
        assert raised.value.key == key and str(raised.value) == f"a line with no {key}"
    for key in ("run", "run_in_session"):
        with pytest.raises(Unreadable) as raised:
            run_number({name: value for name, value in line.items() if name != key})
        assert raised.value.key == key
    with pytest.raises(Unreadable, match="params is not an object"):
        trial_row({**line, "params": [1]}, run_number=1)

    tracker = Tracker()
    runner = LiveRunner(Path("/nonexistent"), every_trials=1, tracker=tracker)
    for seq, trial in enumerate((1, 2, 3)):
        sent = {**line, "trial_number": trial}
        if trial == 2:
            del sent["stepped"]
        accepted = tracker.see(Frame(Envelope(1, "a1b2c3d4e5f60718", seq, "2027-01-14_01", "popout_search", 0,
                                              False), json.dumps(sent).encode("utf-8"), 1.0))
        runner.add(accepted)
    unread = [label for label in tracker.labels("2027-01-14_01") if label.kind == "unreadable"]
    assert [(label.text, label.count) for label in unread] == [("unreadable: a line with no stepped", 1)]
    assert runner.snapshot()[1][0].trials_seen == 2


def test_unknown_keys_are_ignored(xeval_sessions):
    line = _popout_line(xeval_sessions)
    assert trial_row({**line, "a_key_from_later": {"anything": [1, None]}}, run_number=1) == trial_row(
        line, run_number=1)


def test_the_run_number_falls_back_to_run_as_wl_preproc_does():
    assert run_number({"run": 0, "run_in_session": 3}) == 3
    assert run_number({"run": 4, "run_in_session": None}) == 5
    with pytest.raises(Unreadable, match="not whole numbers"):
        run_number({"run": "x", "run_in_session": True})


def test_the_line_is_read_as_wl_preproc_reads_it(xeval_sessions):
    """`stepped` true, false and null are 1, 0 and -1; a field of the wrong kind is none, never a
    refusal; `outcome`, `block` and `condition` are text whatever they hold."""
    line = _popout_line(xeval_sessions)
    assert [trial_row({**line, "stepped": value}, run_number=1)["stepped"] for value in (True, False, None, 1)] == [
        1, 0, -1, -1]
    odd = trial_row({**line, "fluid_ml": "lots", "trial_kind": 3, "shaping": ["on"], "block_in_session": "b",
                     "outcome": 7, "block": None, "condition": 2.5}, run_number=1)
    assert (odd["fluid_ml"], odd["trial_kind"], odd["shaping"], odd["block_id"]) == (None, None, None, -1)
    assert (odd["outcome"], odd["rig_outcome"], odd["block_type"], odd["condition"]) == ("7", "7", "None", "2.5")
    assert trial_row({**line, "fluid_ml": float("inf")}, run_number=1)["fluid_ml"] is None
    assert trial_row({**line, "fluid_ml": 2}, run_number=1)["fluid_ml"] == 2.0
    row = trial_row(line, run_number=7)
    assert (row["run_number"], row["trial_id"], row["params"]) == (7, line["trial_number"], line["params"])


def _array_line(xeval_sessions, objects: list[dict], target, **entry) -> dict:
    line = copy.deepcopy(_popout_line(xeval_sessions))
    (search,) = [stimulus for stimulus in line["stimuli"] if stimulus.get("objects")]
    search.update(objects=objects, target=target, **entry)
    return line


def test_target_place_follows_the_array_target(xeval_sessions):
    """A pop-out line's `target: 2` gives `target_place` 2, that object's angles and the array's
    set size; a fixation-only task gives nulls."""
    objects = [{"direction": 10.0 * place, "eccentricity": 8.0 + place, "drawn": True} for place in range(4)]
    row = trial_row(_array_line(xeval_sessions, objects, 2), run_number=1)
    assert (row["target_place"], row["target_direction_deg"], row["target_eccentricity_deg"], row["set_size"]) == (
        2, 20.0, 10.0, 4)

    renamed = [{"polar": 5.0, "eccentricity": 3, "drawn": True}, {"polar": 6.0, "eccentricity": 4, "drawn": False}]
    row = trial_row(_array_line(xeval_sessions, renamed, 1), run_number=1)
    assert (row["target_place"], row["target_direction_deg"], row["target_eccentricity_deg"], row["set_size"]) == (
        1, 6.0, 4.0, 1)

    catch = trial_row(_array_line(xeval_sessions, objects, None), run_number=1)
    assert (catch["target_place"], catch["target_direction_deg"], catch["set_size"]) == (None, None, 4)
    outside = trial_row(_array_line(xeval_sessions, objects, 9), run_number=1)
    assert (outside["target_place"], outside["set_size"]) == (None, 4)
    unknown = [{"direction": 1.0, "eccentricity": 2.0, "drawn": True}, {"direction": 1.0, "eccentricity": 2.0}]
    assert trial_row(_array_line(xeval_sessions, unknown, 0), run_number=1)["set_size"] is None
    undrawn = [{"direction": 1.0, "eccentricity": 2.0}, {"direction": 3.0, "eccentricity": 4.0}]
    assert trial_row(_array_line(xeval_sessions, undrawn, 0), run_number=1)["set_size"] == 2
    eyes = _array_line(xeval_sessions, undrawn, 0, left={"objects": [{"drawn": True}]})
    assert trial_row(eyes, run_number=1)["set_size"] is None
    as_update = _array_line(xeval_sessions, objects, 2, kind="update")
    assert trial_row(as_update, run_number=1)["target_place"] is None

    fixation = _lines(xeval_sessions["fuzz/c3fuzzblfo8er8/task/2027-01-14_01"])[0]
    row = trial_row(fixation, run_number=1)
    assert all(row[name] is None for name in ("target_place", "target_direction_deg", "target_eccentricity_deg",
                                              "set_size"))
    two = copy.deepcopy(_popout_line(xeval_sessions))
    two["stimuli"] += [stimulus for stimulus in copy.deepcopy(two["stimuli"]) if stimulus.get("objects")]
    assert trial_row(two, run_number=1)["set_size"] is None
    assert trial_row({**fixation, "stimuli": "none"}, run_number=1)["set_size"] is None


def test_the_live_rows_need_no_wl_preproc(xeval_sessions):
    """The live PC holds no wl-preproc: with it unimportable, the live modules import and a line
    becomes a row and a view."""
    line = json.dumps(_popout_line(xeval_sessions))
    script = (
        "import json, sys\n"
        "sys.modules['wl_preproc'] = None\n"
        "from wl_xonline import live, lines\n"
        f"line = json.loads({line!r})\n"
        "row = lines.trial_row(line, run_number=1)\n"
        "view = lines.session_view({1: [row]}, session='s', subject='A', task='popout_search', demo=False)\n"
        "assert len(view.for_task('popout_search').trials) == 1\n"
        "assert 'wl_preproc.contracts' not in sys.modules\n")
    done = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
