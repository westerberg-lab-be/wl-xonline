"""Check 10 of the integration gate (`wl_xlivefeed/gate.py`): a task's live blocks on its simulated
sessions, replayed through the rig's own framing and streamed over a real socket, equal to wl-xgameover
where the inputs are the same.

The sessions are the ones wl-xgameover's tests copied from wl-xcon (`xgameover_sessions`): the pop-out's
and the two reference sessions, all of `popout_search`. The declarations are
`tests/fixtures/declarations/`, placed in a wl-xtasks tree of the test's own. The checks past the
declaration need wl-xcon's trial stream (the `trialstream` fixture).
"""

from __future__ import annotations

import json
import math
import re
import shutil
import time
from pathlib import Path

import pytest
from pydantic import BaseModel, ConfigDict
from wl_xgameover.blocks import BLOCKS, BlockResult, Metric

from wl_xlivefeed import gate, lines
from wl_xlivefeed.cli import main
from wl_xlivefeed.gate import NEURAL, PI_RULE, GateLine, check_live

DECLARATIONS = Path(__file__).resolve().parent / "fixtures" / "declarations"
POPOUT = ("popout-standard/sessions/2027-01-14_01", "reference-mac/sessions/2026-12-05_01",
          "reference-linux/sessions/2026-12-05_01")


class _Stub:
    version = 1
    needs = frozenset({"trials"})

    class Settings(BaseModel):
        model_config = ConfigDict(extra="forbid")


class DividesByZero(_Stub):
    name = "divides_by_zero"
    metrics = {"n": Metric("trials", "The trials.", flaggable=False)}

    def run(self, task, settings, past) -> BlockResult:
        raise ZeroDivisionError("division by zero")


class TimedTrials(_Stub):
    """Counts the trials with a start time: the one input the live line does not carry."""

    name = "timed_trials"
    metrics = {"n_timed": Metric("trials", "The trials with a start time.", flaggable=False)}

    def run(self, task, settings, past) -> BlockResult:
        return BlockResult(metrics={"n_timed": len([t for t in task.trials["start_s"] if math.isfinite(t)])})


def _timed(task) -> int:
    return len([t for t in task.trials["start_s"] if math.isfinite(t)])


class TimedTable(_Stub):
    """Its metric the same live and offline; its table, its notes or its skip reason not."""

    name = "timed_table"
    metrics = {"n": Metric("trials", "The trials.", flaggable=False)}
    part = "table"

    def run(self, task, settings, past) -> BlockResult:
        from wl_xgameover.blocks import Skip
        from wl_xgameover.table import Table

        if self.part == "skip":
            raise Skip(f"{_timed(task)} timed trials")
        if self.part == "notes":
            return BlockResult(metrics={"n": len(task.trials)}, notes=(f"{_timed(task)} timed",))
        return BlockResult(metrics={"n": len(task.trials)}, tables={"timed": Table({"n": [_timed(task)]})})


class SkipsUntimed(_Stub):
    """Runs offline, skips live: no numbers on one side."""

    name = "skips_untimed"
    metrics = {"n": Metric("trials", "The trials.", flaggable=False)}

    def run(self, task, settings, past) -> BlockResult:
        from wl_xgameover.blocks import Skip

        if not _timed(task):
            raise Skip("no trial times")
        return BlockResult(metrics={"n": len(task.trials)})


class UnitMap(_Stub):
    """A neural block: it needs sorted units."""

    name = "unit_map"
    needs = frozenset({"trials", "units"})
    metrics = {"n_units": Metric("units", "The units.", flaggable=False)}

    def run(self, task, settings, past) -> BlockResult:
        return BlockResult(metrics={"n_units": 0})


class ReactionTimes(_Stub):
    """A block needing the events, which no live source carries."""

    name = "reaction_times"
    needs = frozenset({"trials", "events"})
    metrics = {"n": Metric("trials", "The trials.", flaggable=False)}

    def run(self, task, settings, past) -> BlockResult:
        return BlockResult(metrics={"n": 0})


REGISTRY = {**BLOCKS, **{block.name: block for block in (DividesByZero, TimedTrials, UnitMap, ReactionTimes,
                                                    TimedTable, SkipsUntimed)}}


def _declare(root: Path, fixture: str | None = None, *, text: str | None = None, task: str = "popout_search") -> Path:
    """A wl-xtasks tree at `root` with `fixture` (or `text`) as `task`'s declaration."""
    text = (DECLARATIONS / fixture).read_text(encoding="utf-8") if text is None else text
    text = re.sub(r'(?m)^task = "[^"]*"$', f'task = "{task}"', text)
    path = root / "tasks" / task / "analysis.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return root


def _blocks(*uses: tuple[str, str]) -> str:
    body = "".join(f'\n[[blocks]]\nname = "{name}"\nwhen = "{when}"\n' for name, when in uses)
    return f'format = 1\ntask = "popout_search"\ntitle = "A test declaration"\ndesigned_by = ["builder"]\n{body}'


@pytest.fixture
def popout(xgameover_sessions) -> list[Path]:
    return [xgameover_sessions[name] for name in POPOUT]


def test_the_popout_passes_check_10(tmp_path, trialstream, xcon_root, popout, xsavefile_root):
    """The pop-out's live blocks (`outcome_grid` online, `behavior_summary` both), on its three
    simulated sessions: they load, run replayed and streamed, and equal wl-xgameover's."""
    root = _declare(tmp_path / "xtasks", "popout_live.toml")
    line = check_live("popout_search", xtasks_root=root, xcon_root=xcon_root, sessions=popout)
    assert line == GateLine(check=10, passed=True, reason=line.reason), line
    assert line.reason == ("popout_search's live blocks (outcome_grid, behavior_summary) ran on 3 simulated "
                           "sessions replayed and one streamed over loopback, and equal wl-xgameover's where the "
                           "inputs are the same")
    assert str(line).startswith("check 10 (live analysis): passed: popout_search's live blocks")


def test_the_labs_own_pop_out_declaration_passes(xtasks_root, xcon_root, popout):
    """wl-xtasks' `tasks/popout_search/analysis.toml` itself, whose live panels the PI chose (2026-12-06)."""
    line = check_live("popout_search", xtasks_root=xtasks_root, xcon_root=xcon_root, sessions=popout)
    assert line.passed and line.reason.startswith("popout_search's live blocks (outcome_grid, behavior_summary) ran on 3"), line


def test_a_task_with_no_live_block_fails_with_the_pis_rule(tmp_path, popout):
    """A declaration marking every block offline, and no declaration at all: each fails, quoting
    the PI's rule, before anything is replayed."""
    assert PI_RULE == "a task needs at least one live block (the PI, 2026-12-06)"
    root = _declare(tmp_path / "offline", "offline_only.toml")
    line = check_live("popout_search", xtasks_root=root, xcon_root=tmp_path / "no-xcon", sessions=popout)
    assert not line.passed
    assert line.reason == ("tasks/popout_search/analysis.toml marks no block online or both: a task needs at least "
                           "one live block (the PI, 2026-12-06)")
    (tmp_path / "empty" / "tasks").mkdir(parents=True)
    line = check_live("popout_search", xtasks_root=tmp_path / "empty", xcon_root=tmp_path / "no-xcon",
                      sessions=popout)
    assert not line.passed and line.reason.endswith("at least one live block (the PI, 2026-12-06)")
    assert line.reason.startswith("wl-xtasks holds no tasks/popout_search/analysis.toml")


def test_a_refused_declaration_fails_with_its_lines(tmp_path, popout):
    root = _declare(tmp_path / "x", "refused.toml")
    line = check_live("popout_search", xtasks_root=root, xcon_root=tmp_path, sessions=popout)
    assert not line.passed and line.reason.startswith("tasks/popout_search/analysis.toml is refused: ")
    assert "no block is named 'no_such_block'" in line.reason
    line = check_live("Not-A-Name", xtasks_root=root, xcon_root=tmp_path, sessions=popout)
    assert not line.passed and line.reason.startswith("'Not-A-Name' breaks the name rule: ")


def test_a_block_the_live_pc_did_not_run_fails_naming_it(tmp_path, trialstream, xcon_root, popout, xsavefile_root,
                                                          monkeypatch):
    """The live runner reading the declaration otherwise than the check (here, refusing it): its
    blocks are not there to compare, and the check says which."""
    from wl_xgameover.declaration import DeclarationError

    from wl_xlivefeed import live

    def refused(path, **kwargs):
        raise DeclarationError(["refused for the test"], path)

    root = _declare(tmp_path / "x", "popout_live.toml")
    monkeypatch.setattr(live, "load", refused)
    line = check_live("popout_search", xtasks_root=root, xcon_root=xcon_root, sessions=popout)
    assert not line.passed and line.reason == f"{popout[0]}: live block outcome_grid did not run"


def test_a_live_block_that_raises_fails_the_check_naming_it(tmp_path, trialstream, xcon_root, popout, xsavefile_root):
    root = _declare(tmp_path / "x", "failing.toml")
    line = check_live("popout_search", xtasks_root=root, xcon_root=xcon_root, sessions=popout, registry=REGISTRY)
    assert not line.passed
    assert line.reason == (f"live block divides_by_zero failed on {popout[0]} replayed: ZeroDivisionError: "
                           "division by zero")


def test_disagreeing_rows_fail_the_check_naming_the_column(tmp_path, trialstream, xcon_root, popout, xsavefile_root,
                                                           monkeypatch):
    """`trial_row` made to lose the condition's value: the check names the column, and the first
    row it differs in."""
    root = _declare(tmp_path / "x", "popout_live.toml")
    real = lines.trial_row

    def trial_row(line, *, run_number):
        return {**real(line, run_number=run_number), "condition": ""}

    monkeypatch.setattr(lines, "trial_row", trial_row)
    line = check_live("popout_search", xtasks_root=root, xcon_root=xcon_root, sessions=popout)
    assert not line.passed
    assert line.reason.startswith(f"{popout[0]}: the live rows differ from wl-xgameover's in column 'condition', first "
                                  "at row 1 (live '', wl-xgameover ")


@pytest.mark.parametrize("column", ["rig_outcome", "outcome", "stepped", "eased", "fluid_ml", "target_place"])
def test_every_column_but_the_times_is_compared(tmp_path, trialstream, xcon_root, popout, xsavefile_root, monkeypatch,
                                                column):
    """Offline, the rig's outcome is read from its record, so the live one is held to it too."""
    root = _declare(tmp_path / "x", "popout_live.toml")
    real = lines.trial_row
    monkeypatch.setattr(lines, "trial_row", lambda line, *, run_number: {
        **real(line, run_number=run_number), column: 77 if column in ("stepped", "eased", "target_place") else
        77.5 if column == "fluid_ml" else "odd"})
    line = check_live("popout_search", xtasks_root=root, xcon_root=xcon_root, sessions=popout)
    assert not line.passed and f"differ from wl-xgameover's in column {column!r}" in line.reason, line.reason


def test_a_column_one_side_lacks_is_named(tmp_path, trialstream, xcon_root, popout, xsavefile_root, monkeypatch):
    """A column wl-xgameover's rows hold and the live ones do not, and the other way round."""
    root = _declare(tmp_path / "x", "popout_live.toml")
    from wl_xgameover import preproc

    for columns, said in (((*[c for c in preproc.TRIAL_COLUMNS if c != "set_size"],), "wl-xgameover's rows hold column "
                                                                                        "'set_size', the live rows "
                                                                                        "do not"),
                          ((*preproc.TRIAL_COLUMNS, "extra"), "the live rows hold column 'extra', wl-xgameover's do "
                                                              "not")):
        monkeypatch.setattr(lines, "TRIAL_COLUMNS", columns)
        if "extra" in columns:
            real = lines.trial_row
            monkeypatch.setattr(lines, "trial_row", lambda line, *, run_number, real=real: {
                **real(line, run_number=run_number), "extra": 1})
        line = check_live("popout_search", xtasks_root=root, xcon_root=xcon_root, sessions=popout)
        assert not line.passed and line.reason == f"{popout[0]}: {said}", line.reason


def test_disagreeing_numbers_fail_the_check_naming_the_metric(tmp_path, trialstream, xcon_root, popout,
                                                              xsavefile_root):
    """A live block reading the trial times, which the line does not carry: its metric is named."""
    root = _declare(tmp_path / "x", text=_blocks(("outcome_grid", "online"), ("timed_trials", "online")))
    line = check_live("popout_search", xtasks_root=root, xcon_root=xcon_root, sessions=popout, registry=REGISTRY)
    assert not line.passed
    assert line.reason == (f"{popout[0]}: live block timed_trials's metric 'n_timed' differs from wl-xgameover's "
                           "(live 0, wl-xgameover 3)")


def test_a_table_notes_numbers_or_entry_that_differ_are_named(tmp_path, trialstream, xcon_root, popout,
                                                               xsavefile_root, monkeypatch):
    """Metrics equal, and still: a table, the notes, numbers on one side only, or the entry's skip
    reason differing fails the check, naming what differs."""
    root = _declare(tmp_path / "t", text=_blocks(("timed_table", "online")))
    expected = {"table": f"{popout[0]}: live block timed_table's table 'timed' differs from wl-xgameover's",
                "notes": f"{popout[0]}: live block timed_table's numbers differ from wl-xgameover's in 'notes'",
                "skip": (f"{popout[0]}: live block timed_table's reason differs from wl-xgameover's (live '0 timed "
                         "trials', wl-xgameover '3 timed trials')")}
    for part, said in expected.items():
        monkeypatch.setattr(TimedTable, "part", part)
        line = check_live("popout_search", xtasks_root=root, xcon_root=xcon_root, sessions=popout,
                          registry=REGISTRY)
        assert not line.passed and line.reason == said, (part, line.reason)
    root = _declare(tmp_path / "s", text=_blocks(("skips_untimed", "online")))
    line = check_live("popout_search", xtasks_root=root, xcon_root=xcon_root, sessions=popout, registry=REGISTRY)
    assert not line.passed and line.reason == f"{popout[0]}: live block skips_untimed gave no numbers, wl-xgameover its"


def test_a_neural_live_block_fails_until_phase_2(tmp_path, popout, monkeypatch):
    """A block needing units marked online, or both: the check says neural live blocks have no
    source yet, by wl-xgameover's refusal and, were that ever to let one through, by its own."""
    assert NEURAL == "neural live blocks have no source yet (this package's phase 2)"
    for when in ("online", "both"):
        root = _declare(tmp_path / when, text=_blocks(("outcome_grid", "online"), ("unit_map", when)))
        line = check_live("popout_search", xtasks_root=root, xcon_root=tmp_path, sessions=popout, registry=REGISTRY)
        assert not line.passed and line.reason.startswith(f"{NEURAL}: tasks/popout_search/analysis.toml: "), line
        assert "blocks[1].when: no live source carries units (" in line.reason
    root = _declare(tmp_path / "offline", text=_blocks(("outcome_grid", "online"), ("unit_map", "offline")))
    line = check_live("popout_search", xtasks_root=root, xcon_root=tmp_path, sessions=popout, registry=REGISTRY)
    assert NEURAL not in line.reason  # offline, it is wl-xgameover's, and this check goes on (to no wl-xcon here)

    import wl_xgameover.declaration

    monkeypatch.setattr(wl_xgameover.declaration, "check", lambda *args, **kwargs: [])
    root = _declare(tmp_path / "through", text=_blocks(("outcome_grid", "online"), ("unit_map", "both")))
    line = check_live("popout_search", xtasks_root=root, xcon_root=tmp_path, sessions=popout, registry=REGISTRY)
    assert not line.passed and line.reason == f"{NEURAL}: unit_map is marked both and needs units"
    root = _declare(tmp_path / "events", text=_blocks(("reaction_times", "online")))
    line = check_live("popout_search", xtasks_root=root, xcon_root=tmp_path, sessions=popout, registry=REGISTRY)
    assert not line.passed and line.reason == "reaction_times is marked online, but no live source carries events"


def test_an_unreadable_line_fails_the_replay(tmp_path, trialstream, xcon_root, popout, xsavefile_root):
    """A session whose second line lacks a key the live table reads: the replay names it."""
    root = _declare(tmp_path / "x", "popout_live.toml")
    copy = tmp_path / "session"
    shutil.copytree(popout[0], copy)
    path = copy / "xcon" / "trials.jsonl"
    written = path.read_text(encoding="utf-8").splitlines()
    second = json.loads(written[1])
    del second["stepped"]
    written[1] = json.dumps(second)
    path.write_text("\n".join(written) + "\n", encoding="utf-8")
    line = check_live("popout_search", xtasks_root=root, xcon_root=xcon_root, sessions=[copy])
    assert not line.passed
    assert line.reason == f"{copy}: the live PC cannot read every line: unreadable: a line with no stepped"


def test_what_the_check_cannot_read_is_its_failure(tmp_path, trialstream, xcon_root, popout):
    root = _declare(tmp_path / "x", "popout_live.toml")
    line = check_live("popout_search", xtasks_root=root, xcon_root=xcon_root, sessions=[])
    assert line == GateLine(passed=False, reason="no simulated session was given to replay")
    line = check_live("popout_search", xtasks_root=root, xcon_root=xcon_root, sessions=[tmp_path / "nowhere"])
    assert not line.passed and line.reason.startswith(f"{tmp_path / 'nowhere'} is no simulated session record: ")
    other = _declare(tmp_path / "y", "popout_live.toml", task="other_task")
    line = check_live("other_task", xtasks_root=other, xcon_root=xcon_root, sessions=popout)
    assert not line.passed and line.reason == f"{popout[0]} holds no line of other_task"


def test_a_wl_xcon_without_the_trial_stream_fails_naming_why(tmp_path, popout):
    """The check reads the rig's own framing; a wl-xcon checkout without it fails the check,
    never passing it unstreamed."""
    root = _declare(tmp_path / "x", "popout_live.toml")
    (tmp_path / "xcon" / "wl_xcon").mkdir(parents=True)
    line = check_live("popout_search", xtasks_root=root, xcon_root=tmp_path / "xcon", sessions=popout)
    assert not line.passed
    assert line.reason == (f"the wl-xcon checkout at {tmp_path / 'xcon'} has no wl_xcon/trialstream.py, the rig's "
                           "trial stream")


def test_the_socket_part_runs_what_arrives(tmp_path, trialstream, xcon_root, popout, xsavefile_root, monkeypatch):
    """Over the socket, a line lost is allowed (the replay holds every line), but nothing
    arriving fails the check, and so does a block failing on what did."""
    root = _declare(tmp_path / "x", "popout_live.toml")
    real = trialstream.ZmqTrialStream.offer
    lost = {"first": 0}

    def losing(self, line, *, session, task, run, demo):
        if session != gate._PROBE and lost["first"] < lost.get("limit", 1):
            lost["first"] += 1
            self.seq += 1
            return None
        return real(self, line, session=session, task=task, run=run, demo=demo)

    monkeypatch.setattr(trialstream.ZmqTrialStream, "offer", losing)
    started = time.monotonic()
    line = check_live("popout_search", xtasks_root=root, xcon_root=xcon_root, sessions=popout)
    assert line.passed, line
    assert lost["first"] == 1
    assert time.monotonic() - started < gate.SOCKET_WAIT_S  # a lost line is not waited for to the end

    lost.update(first=0, limit=10**6)
    monkeypatch.setattr(gate, "SOCKET_WAIT_S", 1.0)
    line = check_live("popout_search", xtasks_root=root, xcon_root=xcon_root, sessions=popout)
    assert not line.passed
    assert line.reason == f"{popout[0]} streamed over loopback: no line arrived within 1 s"

    # A block that fails only on what the socket brought: the replay passes, the socket does not.
    lost.update(first=0, limit=0)
    from wl_xgameover import runner as xgameover_runner

    replaying = {"on": True}
    real_run = gate._replay

    def replay(*args, **kwargs):
        replaying["on"] = True
        try:
            return real_run(*args, **kwargs)
        finally:
            replaying["on"] = False

    real_block = xgameover_runner.run_block

    def run_block(block, task, settings, past):
        entry, numbers, figures = real_block(block, task, settings, past)
        if not replaying["on"] and task.session.identity.source == "live_stream":
            return entry.model_copy(update={"status": "failed", "reason": "broken on the socket"}), numbers, ()
        return entry, numbers, figures

    monkeypatch.setattr(gate, "_replay", replay)
    monkeypatch.setattr(xgameover_runner, "run_block", run_block)
    line = check_live("popout_search", xtasks_root=root, xcon_root=xcon_root, sessions=popout)
    assert not line.passed
    assert line.reason == (f"live block outcome_grid failed on {popout[0]} streamed over loopback: broken on the "
                           "socket")


def test_a_history_marked_live_fails_saying_what_the_live_pc_lacks(tmp_path, popout):
    root = _declare(tmp_path / "x", text=_blocks(("outcome_grid", "online"), ("behavior_summary", "both"))
                    + '\n[[blocks]]\nname = "history"\nwhen = "both"\n[blocks.settings]\n'
                      'series = ["behavior_summary.percent_correct"]\n')
    line = check_live("popout_search", xtasks_root=root, xcon_root=tmp_path, sessions=popout)
    assert not line.passed
    assert line.reason == "history is marked both, but the live PC holds none of the animal's earlier sessions"


def test_dots_shown_again_partway_pass_the_check(tmp_path, trialstream, xcon_root, popout, xsavefile_root):
    """A session with the eye calibration run again in the middle of the task: live and offline hold
    its dots apart alike, so the rows and the numbers still agree."""
    root = _declare(tmp_path / "x", "popout_live.toml")
    folder = tmp_path / "session"
    shutil.copytree(popout[0], folder)
    trials, starts = folder / "xcon" / "trials.jsonl", folder / "xcon" / "trial_starts.jsonl"
    written = [json.loads(line) for line in trials.read_text(encoding="utf-8").splitlines()]
    dot = {**written[0], "trial_number": 4, "index": -1, "block": None, "condition": None, "interlude": "eye_calibration",
           "run_in_session": 0, "block_in_session": 0, "trial_in_run": 0, "params": {"dot": 1}, "stimuli": []}
    start = {**json.loads(starts.read_text(encoding="utf-8").splitlines()[0]), "trial_number": 4,
             "task": "gaze_calibration"}
    for path, row in ((trials, dot), (starts, start)):
        with path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(row) + "\n")
    line = check_live("popout_search", xtasks_root=root, xcon_root=xcon_root, sessions=[folder])
    assert line.passed, line


def test_the_check_never_raises(tmp_path, popout, monkeypatch):
    root = _declare(tmp_path / "x", "popout_live.toml")

    def broken(*args, **kwargs):
        raise KeyError("something")

    monkeypatch.setattr(gate, "_trialstream", broken)
    line = check_live("popout_search", xtasks_root=root, xcon_root=tmp_path, sessions=popout)
    assert line == GateLine(passed=False, reason="the check itself broke: KeyError: 'something'")


def test_one_line_per_check(tmp_path, trialstream, xcon_root, popout, xsavefile_root, capsys):
    """`wlxlf check` prints exactly one line, and exits 0 on a pass and 1 on a fail."""
    root = _declare(tmp_path / "x", "popout_live.toml")
    argv = ["check", "popout_search", "--xtasks", str(root), "--xcon", str(xcon_root), "--sessions",
            *map(str, popout)]
    assert main(argv) == 0
    out = capsys.readouterr().out
    assert out.count("\n") == 1 and out.startswith("check 10 (live analysis): passed: popout_search's live blocks")
    offline = _declare(tmp_path / "y", "offline_only.toml")
    assert main(["check", "popout_search", "--xtasks", str(offline), "--xcon", str(xcon_root), "--sessions",
                 str(popout[0])]) == 1
    out = capsys.readouterr().out
    assert out == ("check 10 (live analysis): failed: tasks/popout_search/analysis.toml marks no block online or "
                   "both: a task needs at least one live block (the PI, 2026-12-06)\n")
    # A reason holding a line break is still one line.
    assert str(GateLine(passed=False, reason="one\ntwo  three")) == "check 10 (live analysis): failed: one two three"
    with pytest.raises(SystemExit) as stopped:
        main(["check", "popout_search", "--xtasks", str(root), "--xcon", str(xcon_root)])
    assert stopped.value.code == 2
