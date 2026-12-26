"""The rig's trial line as wl-xgameover's row (`wl_xlivefeed/lines.py`): **identical inputs, asserted.**

Every live number is wl-xgameover's block run on these rows, so the rows are held to the ones
wl-xgameover's own rig-record reader builds (`wl_xgameover.preproc.read_rig_session`, through
wl-xsavefile's readers) from the same `trials.jsonl`, on every session wl-xgameover's tests copied from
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
from wl_xgameover.preproc import read_rig_session
from wl_xgameover.table import plain

from wl_xlivefeed.lines import USED, Unreadable, counted, rig_rt_s, run_number, session_view, subject, trial_row
from wl_xlivefeed.stream import Envelope, Frame
from wl_xlivefeed.tracker import Tracker

#: The columns the live row and wl-xgameover's rig-record row share, compared value by value. Only
#: `start_s` and `stop_s` are left out: the line carries no trial times (they are NaN live).
SHARED = ("trial_id", "run_number", "block_id", "block_type", "outcome", "rig_outcome", "trial_kind", "stepped",
          "condition", "fluid_ml", "shaping", "eased", "rig_rt_s", "interlude", "trial_number", "target_place", "target_direction_deg",
          "target_eccentricity_deg", "set_size")


def _lines(folder: Path) -> list[dict]:
    text = (folder / "xcon" / "trials.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _same(a: object, b: object) -> bool:
    """Equal as plain JSON holds them: numpy scalars as Python values, NaN as None, so NaN equals
    NaN."""
    return plain(a) == plain(b)


def _bare(trial: int = 1) -> dict:
    """A line holding the keys every line must, and no other."""
    return {"trial_number": trial, "run": 0, "run_in_session": 1, "block_in_session": 4, "block": "b", "condition": "c",
            "outcome": "correct", "trial_kind": None, "stepped": None, "fluid_ml": 0.1, "shaping": None,
            "params": {"x": 1}, "stimuli": None}


def _offline(folder: Path):
    subject = _lines(folder)[0]["subject"]
    return read_rig_session(folder, subject, identifier="offline")


def _popout_line(xgameover_sessions) -> dict:
    return _lines(xgameover_sessions["popout-standard/sessions/2027-01-14_01"])[0]


def test_the_live_rows_equal_wl_xgameovers_rig_record_rows(xgameover_sessions, xsavefile_root):
    """Row by row, every column the two share is equal; the session's table, its `setting_<name>`
    columns included, and each condition's constants, are equal too."""
    for name, folder in xgameover_sessions.items():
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


def test_the_rigs_reaction_time_is_the_same_live_and_later(xsavefile_root):
    """wl-xcon's token sample, 23 trials whose lines say `rig_rt_s` where the trial had one: the same
    column from each reader."""
    folder = xsavefile_root / "docs" / "fixtures" / "nwb" / "v7" / "tokens" / "inputs"
    rows = [trial_row(line, run_number=run_number(line)) for line in _lines(folder)]
    held = [row["rig_rt_s"] for row in rows]
    assert len(held) == 23 and 0 < held.count(None) < 23
    assert held == [plain(value) for value in _offline(folder).trials["rig_rt_s"]]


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


def test_a_line_missing_a_used_key_is_unreadable_and_named(xgameover_sessions):
    """Each key read, removed in turn, makes the line unreadable, naming that key; and the runner
    counts it unreadable and reads the next line."""
    from wl_xlivefeed.live import LiveRunner

    line = _popout_line(xgameover_sessions)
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


def test_unknown_keys_are_ignored(xgameover_sessions):
    line = _popout_line(xgameover_sessions)
    assert trial_row({**line, "a_key_from_later": {"anything": [1, None]}}, run_number=1) == trial_row(
        line, run_number=1)


def test_the_run_number_falls_back_to_run_as_wl_xsavefile_does():
    assert run_number({"run": 0, "run_in_session": 3}) == 3
    assert run_number({"run": 4, "run_in_session": None}) == 5
    with pytest.raises(Unreadable, match="not whole numbers"):
        run_number({"run": "x", "run_in_session": True})


def test_the_line_is_read_as_wl_xsavefile_reads_it(xgameover_sessions):
    """`stepped` true, false and null are 1, 0 and -1; a field of the wrong kind is none, never a
    refusal; `outcome`, `block` and `condition` are text whatever they hold."""
    line = _popout_line(xgameover_sessions)
    assert [trial_row({**line, "stepped": value}, run_number=1)["stepped"] for value in (True, False, None, 1)] == [
        1, 0, -1, -1]
    odd = trial_row({**line, "fluid_ml": "lots", "trial_kind": 3, "shaping": ["on"], "block_in_session": "b",
                     "outcome": 7, "block": None, "condition": 2.5}, run_number=1)
    assert (odd["fluid_ml"], odd["trial_kind"], odd["shaping"], odd["block_id"]) == (None, None, None, -1)
    assert (odd["outcome"], odd["rig_outcome"], odd["block_type"], odd["condition"]) == ("7", "7", "", "2.5")
    assert trial_row({**line, "fluid_ml": float("inf")}, run_number=1)["fluid_ml"] is None
    assert trial_row({**line, "fluid_ml": 2}, run_number=1)["fluid_ml"] == 2.0
    row = trial_row(line, run_number=7)
    assert (row["run_number"], row["trial_id"], row["params"]) == (7, line["trial_number"], line["params"])


def test_an_eased_trial_is_marked_and_a_line_that_does_not_say_is_not():
    """`eased` is the list of settings a person's live change eased (wl-xcon's C3): 1 when it names
    one, 0 when it is empty, missing or no list of names."""
    line = _bare()
    assert [trial_row({**line, "eased": value}, run_number=1)["eased"]
            for value in (["hold"], ["hold", "size"], [], None, True, "hold", [1])] == [1, 1, 0, 0, 0, 0, 0]
    assert trial_row(line, run_number=1)["eased"] == 0


def test_a_trial_the_rig_did_not_score_has_no_outcome_of_the_rigs():
    """A null or empty outcome is none: never the text "None", which would read as an outcome."""
    for nothing in (None, ""):
        row = trial_row({**_bare(), "outcome": nothing}, run_number=1)
        assert (row["outcome"], row["rig_outcome"]) == ("strobed_nothing", None)
    cut = trial_row({**_bare(), "outcome": "hang"}, run_number=1)
    assert (cut["outcome"], cut["rig_outcome"]) == ("hang", "hang")


def test_the_rigs_reaction_time_is_none_where_the_line_has_none():
    """Missing, null, not a number, infinite or negative: None, never 0; a true 0 stays 0."""
    assert rig_rt_s(_bare()) is None
    for nothing in (None, "0.2", True, float("nan"), float("inf"), -0.1):
        assert rig_rt_s({"rig_rt_s": nothing}) is None, nothing
    assert rig_rt_s({"rig_rt_s": 0.2}) == 0.2 and rig_rt_s({"rig_rt_s": 0}) == 0.0


def test_the_animal_is_the_one_the_line_names():
    assert subject({"subject": "ani1"}) == "ani1"
    for nothing in ({}, {"subject": None}, {"subject": ""}, {"subject": 3}):
        assert subject(nothing) is None


def test_trials_that_count_for_no_one_lend_the_task_no_settings():
    """A calibration dot shown again partway, and a trial another animal ended, are held apart by
    wl-xgameover's slice: their settings make no column and no condition of the task's, and the dot
    is no trial of a block."""
    dot = {**_bare(2), "interlude": "eye_calibration", "block": None, "condition": None, "block_in_session": 0,
           "params": {"dot": 4}}
    gone = {**_bare(3), "outcome": "animal_changed", "condition": "other", "params": {"x": 9}}
    left = {**_bare(4), "outcome": "left"}
    rows = [trial_row(line, run_number=1) for line in (_bare(1), dot, gone, left)]
    assert [counted(row) for row in rows] == [True, False, False, True]
    view = session_view({1: rows}, session="s", subject="A", task="popout_search", demo=False)
    task = view.for_task("popout_search")
    assert (list(task.trials["trial_number"]), list(task.interludes["trial_number"]),
            list(task.uncounted["trial_number"])) == ([1, 4], [2], [3])
    assert view.conditions == {"c": {"x": 1}}
    assert not [name for name in view.trials.columns if name.startswith("setting_")]
    assert [(row["block_id"], row["n_trials"]) for row in view.blocks.rows()] == [(4, 3)]
    varied = [*rows, trial_row({**_bare(5), "params": {"x": 2}}, run_number=1)]
    view = session_view({1: varied}, session="s", subject="A", task="popout_search", demo=False)
    assert list(view.for_task("popout_search").trials["setting_x"]) == [1, 1, 2]


def _array_line(xgameover_sessions, objects: list[dict], target, **entry) -> dict:
    line = copy.deepcopy(_popout_line(xgameover_sessions))
    (search,) = [stimulus for stimulus in line["stimuli"] if stimulus.get("objects")]
    search.update(objects=objects, target=target, **entry)
    return line


def test_target_place_follows_the_array_target(xgameover_sessions):
    """A pop-out line's `target: 2` gives `target_place` 2, that object's angles and the array's
    set size; a fixation-only task gives nulls."""
    objects = [{"direction": 10.0 * place, "eccentricity": 8.0 + place, "drawn": True} for place in range(4)]
    row = trial_row(_array_line(xgameover_sessions, objects, 2), run_number=1)
    assert (row["target_place"], row["target_direction_deg"], row["target_eccentricity_deg"], row["set_size"]) == (
        2, 20.0, 10.0, 4)

    renamed = [{"polar": 5.0, "eccentricity": 3, "drawn": True}, {"polar": 6.0, "eccentricity": 4, "drawn": False}]
    row = trial_row(_array_line(xgameover_sessions, renamed, 1), run_number=1)
    assert (row["target_place"], row["target_direction_deg"], row["target_eccentricity_deg"], row["set_size"]) == (
        1, 6.0, 4.0, 1)

    catch = trial_row(_array_line(xgameover_sessions, objects, None), run_number=1)
    assert (catch["target_place"], catch["target_direction_deg"], catch["set_size"]) == (None, None, 4)
    outside = trial_row(_array_line(xgameover_sessions, objects, 9), run_number=1)
    assert (outside["target_place"], outside["set_size"]) == (None, 4)
    unknown = [{"direction": 1.0, "eccentricity": 2.0, "drawn": True}, {"direction": 1.0, "eccentricity": 2.0}]
    assert trial_row(_array_line(xgameover_sessions, unknown, 0), run_number=1)["set_size"] is None
    undrawn = [{"direction": 1.0, "eccentricity": 2.0}, {"direction": 3.0, "eccentricity": 4.0}]
    assert trial_row(_array_line(xgameover_sessions, undrawn, 0), run_number=1)["set_size"] == 2
    eyes = _array_line(xgameover_sessions, undrawn, 0, left={"objects": [{"drawn": True}]})
    assert trial_row(eyes, run_number=1)["set_size"] is None
    as_update = _array_line(xgameover_sessions, objects, 2, kind="update")
    assert trial_row(as_update, run_number=1)["target_place"] is None

    fixation = _lines(xgameover_sessions["fuzz/c3fuzzblfo8er8/task/2027-01-14_01"])[0]
    row = trial_row(fixation, run_number=1)
    assert all(row[name] is None for name in ("target_place", "target_direction_deg", "target_eccentricity_deg",
                                              "set_size"))
    two = copy.deepcopy(_popout_line(xgameover_sessions))
    two["stimuli"] += [stimulus for stimulus in copy.deepcopy(two["stimuli"]) if stimulus.get("objects")]
    assert trial_row(two, run_number=1)["set_size"] is None
    assert trial_row({**fixation, "stimuli": "none"}, run_number=1)["set_size"] is None


def test_the_live_rows_need_no_wl_xsavefile(xgameover_sessions):
    """The live PC holds no wl-xsavefile: with it unimportable, the live modules import and a line
    becomes a row and a view."""
    line = json.dumps(_popout_line(xgameover_sessions))
    script = (
        "import json, sys\n"
        "sys.modules['wl_xsavefile'] = None\n"
        "from wl_xlivefeed import live, lines\n"
        f"line = json.loads({line!r})\n"
        "row = lines.trial_row(line, run_number=1)\n"
        "view = lines.session_view({1: [row]}, session='s', subject='A', task='popout_search', demo=False)\n"
        "assert len(view.for_task('popout_search').trials) == 1\n"
        "assert 'wl_xsavefile.contracts' not in sys.modules\n")
    done = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
