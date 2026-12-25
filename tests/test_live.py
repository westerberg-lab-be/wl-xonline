"""Each task's live blocks (`wl_xlivefeed/live.py`): wl-xgameover's own blocks, from the task's
declaration, on the trials seen so far, **giving the offline numbers on the same rows**.

The lines are the session records wl-xgameover's tests copied from wl-xcon (`xgameover_sessions`), framed
here by hand as the rig frames them, so these run against wl-xcon's `main`. The declarations are
`tests/fixtures/declarations/`, each placed in a wl-xtasks tree of the test's own under the task's
name.

Review Focus 3 is `test_a_second_task_gets_its_own_blocks` and
`test_a_resume_continues_the_counts_and_says_the_stream_restarted`; Review Focus 5,
`test_a_task_without_live_blocks_says_so`.
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest
from pydantic import BaseModel, ConfigDict
from wl_xgameover import runner as xgameover_runner
from wl_xgameover.blocks import BLOCKS, BlockResult, Metric
from wl_xgameover.past import Past
from wl_xgameover.preproc import read_rig_session

from wl_xlivefeed import live
from wl_xlivefeed.live import RECENT_TRIALS, LiveRunner
from wl_xlivefeed.stream import Envelope, Frame
from wl_xlivefeed.tracker import Tracker
from wl_xlivefeed.views import FigureRef, RecentTrial

ROOT = Path(__file__).resolve().parents[1]
DECLARATIONS = Path(__file__).resolve().parent / "fixtures" / "declarations"
SESSION, LATER = "2027-01-14_01", "2027-01-15_01"
PUB_A, PUB_B = "a1b2c3d4e5f60718", "0f1e2d3c4b5a6978"
POPOUT = "popout-standard/sessions/2027-01-14_01"
FUZZ = "fuzz/c3fuzzblfo8er8/task/2027-01-14_01"


class _Stub:
    """A block of the test registry: one metric, its settings none."""

    version = 1
    needs = frozenset({"trials"})

    class Settings(BaseModel):
        model_config = ConfigDict(extra="forbid")

    metrics = {"n": Metric("trials", "The trials.", flaggable=False)}

    def run(self, task, settings, past) -> BlockResult:
        return BlockResult(metrics={"n": len(task.trials)})


class StubOffline(_Stub):
    name = "stub_offline"


class DividesByZero(_Stub):
    name = "divides_by_zero"

    def run(self, task, settings, past) -> BlockResult:
        raise ZeroDivisionError("division by zero")


class ReactionTimes(_Stub):
    name = "reaction_times"
    needs = frozenset({"trials", "events"})


class PastReader(_Stub):
    """Gives how many earlier sessions it was handed: a live block compares with none."""

    name = "past_reader"

    def run(self, task, settings, past) -> BlockResult:
        return BlockResult(metrics={"n": len(past.sessions()) + len(past.notes)})


REGISTRY = {**BLOCKS, **{block.name: block for block in (StubOffline, DividesByZero, ReactionTimes, PastReader)}}


def _lines(folder: Path) -> list[dict]:
    text = (folder / "xcon" / "trials.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _place(root: Path, task: str, fixture: str) -> Path:
    """`fixture` placed in the wl-xtasks tree at `root` as `task`'s declaration, named for it."""
    text = (DECLARATIONS / fixture).read_text(encoding="utf-8")
    text, found = re.subn(r'(?m)^task = "[^"]*"$', f'task = "{task}"', text)
    assert found == 1, fixture
    path = root / "tasks" / task / "analysis.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return root


def _feed(runner: LiveRunner, tracker: Tracker, lines, *, task: str, session: str = SESSION,
          publisher: str = PUB_A, seq: int = 0, demo: bool = False, end: bool = True,
          refresh: bool = False) -> int:
    """Each line framed as the rig frames it, accepted by the tracker and added, with a refresh
    after each when `refresh`, as the analysis thread does; then, when `end`, the session's end
    (`finish`). The next `seq`."""
    for line in lines:
        frame = Frame(Envelope(1, publisher, seq, session, task, line.get("run", 0), demo),
                      json.dumps(line).encode("utf-8"), 1.0)
        accepted = tracker.see(frame)
        assert accepted is not None
        runner.add(accepted)
        if refresh:
            runner.refresh()
        seq += 1
    if end:
        runner.finish()
    return seq


class Clock:
    """A clock the test moves."""

    def __init__(self, now: float = 100.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def _view(runner: LiveRunner, task: str):
    (found,) = [view for view in runner.snapshot()[1] if view.task == task]
    return found


def _block(view, name: str):
    (found,) = [block for block in view.blocks if block.entry.name == name]
    return found


@pytest.fixture
def spy(monkeypatch):
    """The name of each block wl-xgameover's `run_block` was called with, in order."""
    called: list[str] = []
    real = xgameover_runner.run_block

    def run_block(block, task, settings, past):
        called.append(block.name)
        return real(block, task, settings, past)

    monkeypatch.setattr(xgameover_runner, "run_block", run_block)
    return called


def test_only_online_and_both_blocks_run_live(tmp_path, xgameover_sessions, spy):
    root = _place(tmp_path, "popout_search", "each_when.toml")
    tracker = Tracker()
    runner = LiveRunner(root, every_trials=3, tracker=tracker, registry=REGISTRY)
    _feed(runner, tracker, _lines(xgameover_sessions[POPOUT]), task="popout_search")
    assert spy == ["outcome_grid", "behavior_summary"]
    view = _view(runner, "popout_search")
    assert [block.entry.name for block in view.blocks] == ["outcome_grid", "behavior_summary"]
    assert all(block.entry.status == "ran" for block in view.blocks)


def test_the_live_numbers_equal_the_offline_numbers_on_the_same_rows(tmp_path, xgameover_sessions, xsavefile_root):
    """After a session's last line, each live block's entry and numbers are `run_block`'s on wl-xgameover's
    own rig-record slice of the same folder: on the pop-out's session, and on every other copied."""
    assert POPOUT in xgameover_sessions
    for name, folder in xgameover_sessions.items():
        lines = _lines(folder)
        offline = read_rig_session(folder, lines[0]["subject"], identifier="offline")
        (task,) = offline.tasks()
        root = _place(tmp_path / name, task, "popout_live.toml")
        tracker = Tracker()
        runner = LiveRunner(root, every_trials=1, tracker=tracker)
        _feed(runner, tracker, lines, task=task)
        view = _view(runner, task)
        assert view.trials_seen == len(lines)
        assert [block.entry.name for block in view.blocks] == ["outcome_grid", "behavior_summary"], name
        for block in view.blocks:
            entry, numbers, figures = xgameover_runner.run_block(BLOCKS[block.entry.name], offline.for_task(task), {},
                                                             Past.empty())
            assert entry.status == "ran", (name, entry)
            assert block.entry == entry, name
            assert block.numbers == numbers, (name, block.entry.name)
            assert block.figures == [FigureRef(name=figure.name, title=figure.title, alt=figure.alt,
                                               href=f"/views/{task}/{block.entry.name}/{figure.name}.png")
                                     for figure in figures]
            assert block.figures, name


def test_numbers_build_up_trial_by_trial(tmp_path, xgameover_sessions):
    root = _place(tmp_path, "fuzzed", "popout_live.toml")
    tracker = Tracker()
    runner = LiveRunner(root, every_trials=1, tracker=tracker)
    seq = 0
    for k, line in enumerate(_lines(xgameover_sessions[FUZZ])[:30], start=1):
        seq = _feed(runner, tracker, [line], task="fuzzed", seq=seq)
        view = _view(runner, "fuzzed")
        assert view.trials_seen == k
        assert _block(view, "outcome_grid").numbers.metrics["n_trials"] == k
        assert _block(view, "behavior_summary").numbers.metrics["n_trials"] == k


def test_every_trials_is_honored(tmp_path, xgameover_sessions, spy):
    """`every_trials=10` and 25 lines, each refresh due: two runs, the last on 20 lines, while the
    view counts 25; the session's end runs the last 5."""
    root = _place(tmp_path, "fuzzed", "popout_live.toml")
    tracker = Tracker()
    runner = LiveRunner(root, every_trials=10, tracker=tracker, refresh_s=0)
    _feed(runner, tracker, _lines(xgameover_sessions[FUZZ])[:25], task="fuzzed", end=False, refresh=True)
    assert spy == ["outcome_grid", "behavior_summary"] * 2
    view = _view(runner, "fuzzed")
    assert view.trials_seen == 25
    assert _block(view, "outcome_grid").numbers.metrics["n_trials"] == 20
    assert runner.finish() is True and runner.finish() is False
    assert _block(_view(runner, "fuzzed"), "outcome_grid").numbers.metrics["n_trials"] == 25
    assert spy == ["outcome_grid", "behavior_summary"] * 3


def test_every_trials_is_a_whole_number_from_one(tmp_path):
    for wrong in (0, -1, True, 1.0, "1"):
        with pytest.raises(ValueError, match="every_trials"):
            LiveRunner(tmp_path, every_trials=wrong, tracker=Tracker())


def test_refresh_s_is_a_number_of_seconds_from_zero(tmp_path):
    for wrong in (-1, -0.5, True, float("nan"), float("inf"), "5"):
        with pytest.raises(ValueError, match="refresh_s"):
            LiveRunner(tmp_path, every_trials=1, tracker=Tracker(), refresh_s=wrong)
    for right in (0, 0.25, 5):
        LiveRunner(tmp_path, every_trials=1, tracker=Tracker(), refresh_s=right)


# --- XO-009: a line is appended; the blocks run on a refresh -----------------------------------


@pytest.fixture
def sizes(monkeypatch):
    """How many trials each of wl-xgameover's `run_block` calls was handed, in order."""
    handed: list[int] = []
    real = xgameover_runner.run_block

    def run_block(block, task, settings, past):
        handed.append(len(task.trials))
        return real(block, task, settings, past)

    monkeypatch.setattr(xgameover_runner, "run_block", run_block)
    return handed


def test_no_block_runs_between_refreshes(tmp_path, xgameover_sessions, sizes):
    """`add` never runs a block, however many lines arrive; a refresh runs them at most once every
    `refresh_s` on the runner's clock, and the view counts every line in between."""
    root = _place(tmp_path, "fuzzed", "popout_live.toml")
    clock = Clock()
    tracker = Tracker()
    runner = LiveRunner(root, every_trials=1, tracker=tracker, refresh_s=5.0, clock=clock)
    lines = _lines(xgameover_sessions[FUZZ])
    _feed(runner, tracker, lines[:30], task="fuzzed", end=False)
    assert sizes == []
    assert _view(runner, "fuzzed").trials_seen == 30 and _view(runner, "fuzzed").blocks == []

    assert runner.refresh() is True  # none ran yet: the first refresh is due at once
    assert sizes == [30, 30]
    seq = 30
    for line in lines[30:60]:  # a line a second, a refresh after each, as the analysis thread does
        clock.now += 1.0
        seq = _feed(runner, tracker, [line], task="fuzzed", seq=seq, end=False)
        runner.refresh()
    # due at 105, 110, ..., 130: six refreshes in 30 s, on the lines seen by then
    assert sizes == [30, 30, 35, 35, 40, 40, 45, 45, 50, 50, 55, 55, 60, 60]
    clock.now += 4.999
    seq = _feed(runner, tracker, lines[60:62], task="fuzzed", seq=seq, end=False)
    assert runner.refresh() is False and len(sizes) == 14
    view = _view(runner, "fuzzed")
    assert view.trials_seen == 62 and _block(view, "outcome_grid").numbers.metrics["n_trials"] == 60
    clock.now += 0.001
    assert runner.refresh() is True and sizes[-2:] == [62, 62]
    assert runner.refresh() is False  # nothing new, and not due
    clock.now += 60.0
    assert runner.refresh() is False and len(sizes) == 16  # due, but no line since: nothing runs
    _feed(runner, tracker, lines[62:63], task="fuzzed", seq=seq, end=False)
    assert runner.refresh() is True and sizes[-2:] == [63, 63]  # a refresh that ran nothing is not one


def test_the_views_after_a_refresh_equal_a_full_rebuild(tmp_path, xgameover_sessions):
    """After each refresh along a stream fed a line a second, the views equal those of a new runner
    handed the same lines and run once: the rows kept between refreshes lose none and add none.
    The stream holds a resume (a second publisher) and a second task."""
    root = _place(tmp_path, "fuzzed", "popout_live.toml")
    _place(root, "popout_search", "popout_live.toml")
    fuzz = _lines(xgameover_sessions[FUZZ])
    popout = [{**line, "subject": "A", "trial_number": 59 + number, "run": 1, "run_in_session": 2}
              for number, line in enumerate(_lines(xgameover_sessions[POPOUT]), start=1)]
    stream = ([(line, "fuzzed", PUB_A) for line in fuzz[:40]] + [(line, "fuzzed", PUB_B) for line in fuzz[40:59]]
              + [(line, "popout_search", PUB_B) for line in popout])

    def added(runner: LiveRunner, tracker: Tracker, seq: int, item) -> None:
        line, task, publisher = item
        runner.add(tracker.see(Frame(Envelope(1, publisher, seq, SESSION, task, line.get("run", 0), False),
                                     json.dumps(line).encode("utf-8"), 1.0)))

    def rebuilt(k: int):
        tracker = Tracker()
        runner = LiveRunner(root, every_trials=1, tracker=tracker)
        for seq, item in enumerate(stream[:k]):
            added(runner, tracker, seq, item)
        assert runner.finish() is True
        return runner.snapshot()

    clock = Clock()
    tracker = Tracker()
    runner = LiveRunner(root, every_trials=1, tracker=tracker, refresh_s=3.0, clock=clock)
    compared = []
    for seq, item in enumerate(stream):
        added(runner, tracker, seq, item)
        clock.now += 1.0
        if runner.refresh():
            assert runner.snapshot() == rebuilt(seq + 1), seq + 1
            compared.append(seq + 1)
    assert len(compared) == 21 and compared[0] == 1 and compared[-1] == 61
    runner.finish()
    assert runner.snapshot() == rebuilt(len(stream))
    counts = {view.task: _block(view, "outcome_grid").numbers.metrics["n_trials"] for view in runner.snapshot()[1]}
    assert counts == {"fuzzed": 59, "popout_search": 3}


def test_a_sessions_end_forces_a_final_refresh(tmp_path, xgameover_sessions, sizes):
    """A refresh not yet due: the first line of another session runs the last one's blocks on all
    its lines before it is left, and `finish` runs the current one's, due or not."""
    root = _place(tmp_path, "fuzzed", "popout_live.toml")
    clock = Clock()
    tracker = Tracker()
    runner = LiveRunner(root, every_trials=10, tracker=tracker, refresh_s=5.0, clock=clock)
    lines = _lines(xgameover_sessions[FUZZ])
    seq = _feed(runner, tracker, lines[:10], task="fuzzed", end=False, refresh=True)
    seq = _feed(runner, tracker, lines[10:17], task="fuzzed", seq=seq, end=False, refresh=True)
    assert sizes == [10, 10]  # one refresh, at the 10th line; the clock has not moved since
    seq = _feed(runner, tracker, lines[:3], task="fuzzed", session=LATER, publisher=PUB_B, end=False)
    assert sizes == [10, 10, 17, 17]  # the earlier session's end, on its 17 lines
    assert runner.snapshot()[0].id == LATER and _view(runner, "fuzzed").blocks == []
    assert runner.finish() is True and sizes[-2:] == [3, 3]
    view = _view(runner, "fuzzed")
    assert view.trials_seen == 3 and _block(view, "outcome_grid").numbers.metrics["n_trials"] == 3
    # The earlier session, seen again, holds what its end ran.
    _feed(runner, tracker, lines[17:18], task="fuzzed", publisher=PUB_A, seq=17, end=False)
    assert sizes[-2:] == [3, 3]  # LATER had nothing new to run
    view = _view(runner, "fuzzed")
    assert view.trials_seen == 18 and _block(view, "outcome_grid").numbers.metrics["n_trials"] == 17


def test_a_failing_block_fails_alone(tmp_path, xgameover_sessions):
    root = _place(tmp_path, "popout_search", "failing.toml")
    tracker = Tracker()
    runner = LiveRunner(root, every_trials=1, tracker=tracker, registry=REGISTRY)
    _feed(runner, tracker, _lines(xgameover_sessions[POPOUT]), task="popout_search")
    view = _view(runner, "popout_search")
    failed = _block(view, "divides_by_zero")
    assert failed.entry.status == "failed"
    assert failed.entry.reason == "ZeroDivisionError: division by zero"
    grid = _block(view, "outcome_grid")
    assert grid.entry.status == "ran" and grid.numbers.metrics["n_trials"] == 3


def test_a_live_block_is_handed_an_empty_past(tmp_path, xgameover_sessions):
    """A live view compares with no earlier session: the past each block is handed holds none."""
    root = _place(tmp_path, "popout_search", "events_both.toml")
    path = root / "tasks" / "popout_search" / "analysis.toml"
    path.write_text(path.read_text(encoding="utf-8").replace('"reaction_times"', '"past_reader"'), encoding="utf-8")
    tracker = Tracker()
    runner = LiveRunner(root, every_trials=1, tracker=tracker, registry=REGISTRY)
    _feed(runner, tracker, _lines(xgameover_sessions[POPOUT]), task="popout_search")
    (block,) = _view(runner, "popout_search").blocks
    assert (block.entry.status, block.numbers.metrics) == ("ran", {"n": 0})


def test_a_block_needing_events_is_said_not_run(tmp_path, xgameover_sessions, spy, monkeypatch):
    """`reaction_times` marked `both`: wl-xgameover's check refuses the declaration, so the task says
    so and runs nothing; and were the check ever to let it through, it is skipped live, saying no
    live source carries events, never failed and never run."""
    root = _place(tmp_path, "popout_search", "events_both.toml")
    tracker = Tracker()
    runner = LiveRunner(root, every_trials=1, tracker=tracker, registry=REGISTRY)
    _feed(runner, tracker, _lines(xgameover_sessions[POPOUT]), task="popout_search")
    view = _view(runner, "popout_search")
    (label,) = view.labels
    assert label.kind == "declaration_refused"
    assert "blocks[0].when: no live source carries events (" in label.text
    assert view.blocks == [] and spy == []

    import wl_xgameover.declaration

    monkeypatch.setattr(wl_xgameover.declaration, "check", lambda *args, **kwargs: [])
    tracker = Tracker()
    runner = LiveRunner(root, every_trials=1, tracker=tracker, registry=REGISTRY)
    _feed(runner, tracker, _lines(xgameover_sessions[POPOUT]), task="popout_search")
    view = _view(runner, "popout_search")
    assert view.labels == []
    (block,) = view.blocks
    assert (block.entry.name, block.entry.status, block.entry.reason) == (
        "reaction_times", "skipped", "no live source carries events")
    assert block.numbers is None and block.figures == [] and spy == []


def test_a_task_without_live_blocks_says_so(tmp_path, xgameover_sessions, spy):
    """No declaration, a refused one (its lines said), and one marking nothing live: each said on
    its task's view, and no block run, while the session's other task runs."""
    _place(tmp_path, "refused_task", "refused.toml")
    _place(tmp_path, "offline_task", "offline_only.toml")
    _place(tmp_path, "popout_search", "popout_live.toml")
    unreadable = tmp_path / "tasks" / "unreadable_task" / "analysis.toml"
    unreadable.parent.mkdir(parents=True)
    unreadable.write_bytes(b"\xff\xfe not text")
    (tmp_path / "tasks" / "folder_task" / "analysis.toml").mkdir(parents=True)
    tracker = Tracker()
    runner = LiveRunner(tmp_path, every_trials=1, tracker=tracker)
    line = _lines(xgameover_sessions[POPOUT])[0]
    tasks = ("missing_task", "refused_task", "offline_task", "unreadable_task", "folder_task", "Not-A-Name", "",
             "popout_search")
    seq = 0
    for number, task in enumerate(tasks, start=1):
        seq = _feed(runner, tracker, [{**line, "trial_number": number}], task=task, seq=seq)
    assert spy == ["outcome_grid", "behavior_summary"]
    views = {view.task: view for view in runner.snapshot()[1]}
    assert list(views) == ["missing_task", "refused_task", "offline_task", "unreadable_task", "folder_task",
                           "Not-A-Name", "", "popout_search"]
    said = {task: [(label.kind, label.text) for label in view.labels] for task, view in views.items()}
    assert said["missing_task"] == [("no_declaration", "no analysis declaration: wl-xtasks holds no "
                                                       "tasks/missing_task/analysis.toml, so nothing runs live")]
    (refused,) = views["refused_task"].labels
    assert refused.kind == "declaration_refused" and refused.count == 2
    assert refused.text.startswith("tasks/refused_task/analysis.toml is refused, so nothing runs live: ")
    assert "blocks[0].name: no block is named 'no_such_block'" in refused.text
    assert "blocks[1].settings.shade: Extra inputs are not permitted" in refused.text
    assert said["offline_task"] == [("no_live_blocks", "tasks/offline_task/analysis.toml marks no block online "
                                                       "or both, so nothing runs live")]
    (cannot,) = views["unreadable_task"].labels
    assert cannot.kind == "declaration_refused" and "it cannot be read: " in cannot.text
    assert said["folder_task"] == [("no_declaration", "no analysis declaration: wl-xtasks holds no "
                                                      "tasks/folder_task/analysis.toml, so nothing runs live")]
    assert said["Not-A-Name"] == [("no_declaration", "no analysis declaration: 'Not-A-Name' breaks the name "
                                                     "rule, so no declaration is named by it, so nothing runs live")]
    assert said[""] == [("no_declaration", "no analysis declaration: the stream names no task, so nothing runs "
                                           "live")]
    for task in tasks[:-1]:
        assert views[task].blocks == [] and views[task].trials_seen == 1
    assert views["offline_task"].declaration_version.startswith("sha256:")
    assert views["missing_task"].declaration_version is None and views["refused_task"].declaration_version is None
    assert said["popout_search"] == [] and len(views["popout_search"].blocks) == 2


def test_a_task_recorded_by_its_path_reads_its_declared_name(tmp_path, xgameover_sessions):
    """A run recorded before the paradigm build names its task by the file's path: its stem is the
    declared name, as wl-xgameover reads it."""
    root = _place(tmp_path, "popout_search", "popout_live.toml")
    tracker = Tracker()
    runner = LiveRunner(root, every_trials=1, tracker=tracker)
    _feed(runner, tracker, _lines(xgameover_sessions[POPOUT]), task="/placeholder-root/tasks/popout_search.py")
    (view,) = runner.snapshot()[1]
    assert view.task == "popout_search" and view.trials_seen == 3
    assert _block(view, "outcome_grid").figures[0].href == "/views/popout_search/outcome_grid/grid.png"


def test_a_second_task_gets_its_own_blocks(tmp_path, xgameover_sessions):
    """Two tasks in one session: each its own declaration, blocks and counts, and more lines of one
    leave the other's as they were."""
    _place(tmp_path, "fuzzed", "offline_only.toml")
    path = tmp_path / "tasks" / "fuzzed" / "analysis.toml"
    path.write_text(path.read_text(encoding="utf-8").replace('name = "behavior_summary"',
                                                             'name = "behavior_summary"\nwhen = "online"'),
                    encoding="utf-8")
    _place(tmp_path, "popout_search", "each_when.toml")
    tracker = Tracker()
    runner = LiveRunner(tmp_path, every_trials=1, tracker=tracker, registry=REGISTRY)
    fuzz = _lines(xgameover_sessions[FUZZ])
    popout = [{**line, "subject": "A", "trial_number": 10 + number, "run": 1, "run_in_session": 2}
              for number, line in enumerate(_lines(xgameover_sessions[POPOUT]), start=1)]
    seq = _feed(runner, tracker, fuzz[:10], task="fuzzed")
    seq = _feed(runner, tracker, popout, task="popout_search", seq=seq)
    first, second = runner.snapshot()[1]
    assert (first.task, first.trials_seen, second.task, second.trials_seen) == ("fuzzed", 10, "popout_search", 3)
    assert [block.entry.name for block in first.blocks] == ["behavior_summary"]
    assert [block.entry.name for block in second.blocks] == ["outcome_grid", "behavior_summary"]
    assert _block(first, "behavior_summary").numbers.metrics["n_trials"] == 10
    assert _block(second, "behavior_summary").numbers.metrics["n_trials"] == 3
    assert first.declaration_version != second.declaration_version

    _feed(runner, tracker, [{**line, "trial_number": 13 + number} for number, line in enumerate(fuzz[10:15], 1)],
          task="fuzzed", seq=seq)
    first, second = runner.snapshot()[1]
    assert (first.trials_seen, second.trials_seen) == (15, 3)
    assert _block(first, "behavior_summary").numbers.metrics["n_trials"] == 15
    assert _block(second, "outcome_grid").numbers.metrics["n_trials"] == 3


def test_the_declaration_is_read_once_per_session_and_task(tmp_path, xgameover_sessions, monkeypatch):
    root = _place(tmp_path, "fuzzed", "popout_live.toml")
    read: list[Path] = []
    real = live.load

    def load(path, **kwargs):
        read.append(path)
        return real(path, **kwargs)

    monkeypatch.setattr(live, "load", load)
    tracker = Tracker()
    runner = LiveRunner(root, every_trials=1, tracker=tracker)
    lines = _lines(xgameover_sessions[FUZZ])
    seq = _feed(runner, tracker, lines[:5], task="fuzzed")
    version = _view(runner, "fuzzed").declaration_version
    _place(root, "fuzzed", "failing.toml")  # changed on disk mid-session: not read again
    seq = _feed(runner, tracker, lines[5:10], task="fuzzed", seq=seq)
    assert len(read) == 1 and _view(runner, "fuzzed").declaration_version == version
    assert [block.entry.name for block in _view(runner, "fuzzed").blocks] == ["outcome_grid", "behavior_summary"]

    _feed(runner, tracker, lines[:2], task="fuzzed", session=LATER, seq=seq)
    assert len(read) == 2
    info, views = runner.snapshot()
    assert info.id == LATER and views[0].trials_seen == 2 and views[0].declaration_version != version
    assert [label.kind for label in views[0].labels] == ["declaration_refused"]


def test_a_resume_continues_the_counts_and_says_the_stream_restarted(tmp_path, xgameover_sessions):
    """Lines 1-20 from publisher A, 21-40 from B, one session: one count of 40, one restart."""
    root = _place(tmp_path, "fuzzed", "popout_live.toml")
    tracker = Tracker()
    runner = LiveRunner(root, every_trials=1, tracker=tracker)
    lines = _lines(xgameover_sessions[FUZZ])[:40]
    _feed(runner, tracker, lines[:20], task="fuzzed", publisher=PUB_A)
    _feed(runner, tracker, lines[20:], task="fuzzed", publisher=PUB_B)
    view = _view(runner, "fuzzed")
    assert view.trials_seen == 40
    for block in view.blocks:
        assert block.numbers.metrics["n_trials"] == 40
        restarts = [label for label in block.inputs if label.kind == "restarted"]
        assert [(label.count, label.text) for label in restarts] == [(1, "the rig's stream restarted")]


def test_every_block_carries_rig_scored(tmp_path, xgameover_sessions):
    """`rig_scored` on every block, a late join where the first line seen came late, and a demo
    where the rig says so; the session's subject and demo said."""
    root = _place(tmp_path, "fuzzed", "popout_live.toml")
    lines = _lines(xgameover_sessions[FUZZ])

    tracker = Tracker()
    runner = LiveRunner(root, every_trials=1, tracker=tracker)
    _feed(runner, tracker, lines[:3], task="fuzzed")
    info, (view,) = runner.snapshot()
    assert (info.id, info.subject, info.demo) == (SESSION, "A", False)
    for block in view.blocks:
        assert [label.kind for label in block.inputs] == ["rig_scored"]

    tracker = Tracker()
    runner = LiveRunner(root, every_trials=1, tracker=tracker)
    _feed(runner, tracker, [{key: value for key, value in line.items() if key != "subject"} for line in lines[4:8]],
          task="fuzzed", demo=True)
    info, (view,) = runner.snapshot()
    assert (info.subject, info.demo) == (None, True)
    for block in view.blocks:
        assert [label.kind for label in block.inputs] == ["rig_scored", "demo", "late_join"]
        (late,) = [label for label in block.inputs if label.kind == "late_join"]
        assert late.trials == (1, 2, 3, 4)
        assert block.numbers.metrics["n_trials"] == 4


def test_what_is_kept_is_bounded_by_sessions(tmp_path, xgameover_sessions):
    """The tracker and the runner keep the `sessions` sessions seen most recently: an older one is
    forgotten, and seen again starts again from its next line, said as a late join; a publisher no
    kept session last heard from is forgotten with it, so no gap is read against its old `seq`.
    Kept, the same lines continue the counts and a gap is said."""
    lines = _lines(xgameover_sessions[POPOUT])
    publishers = ["a1b2c3d4e5f60718", "0f1e2d3c4b5a6978", "1111222233334444", "5555666677778888"]
    for keep, forgotten in ((2, True), (8, False)):
        root = _place(tmp_path / str(keep), "popout_search", "popout_live.toml")
        tracker = Tracker(sessions=keep)
        runner = LiveRunner(root, every_trials=1, tracker=tracker, sessions=keep)
        for session, publisher in zip(("s-a", "s-b", "s-c"), publishers, strict=False):
            _feed(runner, tracker, lines, task="popout_search", session=session, publisher=publisher)
        assert (tracker.labels("s-a") == ()) is forgotten
        _feed(runner, tracker, lines[2:], task="popout_search", session="s-a", publisher=publishers[3])
        (view,) = runner.snapshot()[1]
        assert view.trials_seen == (1 if forgotten else 4), keep
        kinds = [label.kind for label in tracker.labels("s-a")]
        assert ("late_join" in kinds) is forgotten and ("restarted" in kinds) is not forgotten, kinds
        # s-b's publisher's next line, 10 past its last: lost lines only while s-b is kept.
        _feed(runner, tracker, lines[:1], task="popout_search", session="s-d", publisher=publishers[1], seq=12)
        assert ("dropped" in [label.kind for label in tracker.labels("s-d")]) is not forgotten, keep


def test_a_figure_is_held_for_the_current_session_alone(tmp_path, xgameover_sessions):
    """`figure` names a figure of the current session's task as last drawn, with its key; another
    session's line lets the earlier session's figures go, and they are not found on its return
    until its blocks draw again."""
    root = _place(tmp_path, "popout_search", "popout_live.toml")
    tracker = Tracker()
    runner = LiveRunner(root, every_trials=3, tracker=tracker)
    lines = _lines(xgameover_sessions[POPOUT])
    _feed(runner, tracker, lines, task="popout_search")
    key, figure = runner.figure("popout_search", "outcome_grid", "grid")
    assert key == (SESSION, "REFERENCE", "popout_search", "outcome_grid", "grid", 3)
    assert figure.name == "grid" and figure.figure is not None
    assert runner.figure("popout_search", "outcome_grid", "nothing") is None
    assert runner.figure("popout_search", "behavior_summary", "grid") is None
    assert runner.figure("other_task", "outcome_grid", "grid") is None
    _feed(runner, tracker, lines[:1], task="popout_search", session=LATER, publisher=PUB_B, end=False)
    assert runner.figure("popout_search", "outcome_grid", "grid") is None
    _feed(runner, tracker, lines[:1], task="popout_search", session=SESSION, publisher=PUB_A, seq=3, end=False)
    assert runner.figure("popout_search", "outcome_grid", "grid") is None
    _feed(runner, tracker, lines[1:3], task="popout_search", session=SESSION, publisher=PUB_A, seq=4)
    assert runner.figure("popout_search", "outcome_grid", "grid")[0][-1] == 6
    assert _block(_view(runner, "popout_search"), "outcome_grid").pane is not None


def test_sessions_is_a_whole_number_from_one(tmp_path):
    for sessions in (0, -1, True, 1.5, "2"):
        with pytest.raises(ValueError):
            Tracker(sessions=sessions)
        with pytest.raises(ValueError):
            LiveRunner(tmp_path, every_trials=1, tracker=Tracker(), sessions=sessions)


def test_nothing_is_said_before_a_line():
    assert LiveRunner(Path("/nonexistent"), every_trials=1, tracker=Tracker()).snapshot() == (None, [])


# --- What is unknown stays unknown; what is not the task's is in no count ------------------------


def _renumbered(lines, start: int = 1) -> list[dict]:
    return [{**line, "trial_number": number} for number, line in enumerate(lines, start=start)]


def _dot(trial: int, run: int = 0, **keys) -> dict:
    """A dot of the eye calibration shown again partway through run `run`, as wl-xcon writes it: its
    index -1, its block and condition null, its places in the run 0, its fluid real."""
    return {"trial_number": trial, "index": -1, "run": run, "run_in_session": 0, "block_in_session": 0, "block": None,
            "condition": None, "outcome": "correct", "trial_kind": None, "stepped": None, "fluid_ml": 0.25,
            "shaping": None, "eased": [], "params": {"dot": trial}, "stimuli": None, "subject": "A",
            "interlude": "eye_calibration", "rig_rt_s": 0.4, **keys}


STATS = """format = 1
task = "popout_search"
title = "A test declaration"
designed_by = ["builder"]

[[blocks]]
name = "behavior_summary"
when = "both"

[[blocks]]
name = "session_stats"
when = "both"
"""


def _declared(root: Path, text: str = STATS, task: str = "popout_search") -> Path:
    path = root / "tasks" / task / "analysis.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return root


def _runner(root: Path) -> tuple[LiveRunner, Tracker]:
    tracker = Tracker()
    return LiveRunner(root, every_trials=1, tracker=tracker), tracker


def test_calibration_dots_shown_again_are_in_no_count_of_the_task(tmp_path, xgameover_sessions):
    """The dots come under the calibration's name, in the task's run (their own `run_in_session` is
    0). They make no task of their own and are no trial of the task's; its numbers are those without
    them, and only their fluid is held, apart, with the run they interrupted."""
    lines = _lines(xgameover_sessions[POPOUT])
    runner, tracker = _runner(_declared(tmp_path / "with"))
    seq = _feed(runner, tracker, [{**lines[0], "trial_number": 1}], task="popout_search")
    seq = _feed(runner, tracker, [_dot(2, subject="REFERENCE"), _dot(3, subject="REFERENCE")], task="gaze_calibration", seq=seq)
    _feed(runner, tracker, _renumbered(lines[1:], 4), task="popout_search", seq=seq)
    (view,) = runner.snapshot()[1]
    assert (view.task, view.trials_seen, view.calibration_trials, view.uncounted_trials) == ("popout_search", 3, 2, 0)
    assert [trial.trial_number for trial in view.recent] == [1, 4, 5]

    plain, tracker = _runner(_declared(tmp_path / "without"))
    _feed(plain, tracker, lines, task="popout_search")
    without = _view(plain, "popout_search")
    for name in ("percent_correct", "n_trials", "n_scored"):
        assert (_block(view, "behavior_summary").numbers.metrics[name]
                == _block(without, "behavior_summary").numbers.metrics[name]), name
    stats, bare = _block(view, "session_stats").numbers, _block(without, "session_stats").numbers
    assert stats.metrics["total_trials"] == 3 and stats.metrics["n_runs"] == 1
    assert stats.metrics["fluid_trials_ml"] == bare.metrics["fluid_trials_ml"]
    assert any("2 trials of eye-calibration dots shown again partway are in no count here" in note
               for note in stats.notes), stats.notes
    # What the stream does not carry (the console's rewards) leaves the whole fluid not known.
    assert stats.metrics["fluid_commanded_ml"] is None and stats.metrics["fluid_manual_ml"] is None


def test_a_dot_seen_before_its_run_waits_for_the_runs_task(tmp_path, xgameover_sessions):
    """A live PC that joined among the dots knows which run they interrupted, not yet its task: they
    are held until a trial of that run names it, and are nobody's until then."""
    runner, tracker = _runner(_declared(tmp_path))
    seq = _feed(runner, tracker, [_dot(1)], task="gaze_calibration")
    assert runner.snapshot()[1] == [] and runner.snapshot()[0].subject == "A"
    lines = [{**line, "subject": "A"} for line in _renumbered(_lines(xgameover_sessions[POPOUT]), 2)]
    _feed(runner, tracker, lines, task="popout_search", seq=seq)
    (view,) = runner.snapshot()[1]
    assert (view.task, view.trials_seen, view.calibration_trials) == ("popout_search", 3, 1)


def test_the_calibration_block_of_a_session_is_a_task_of_its_own(tmp_path):
    """The session-start block is a run of its own, its lines no interlude's: counted as any task's."""
    runner, tracker = _runner(tmp_path)
    line = _dot(1, run_in_session=1, block="b", condition="")
    del line["interlude"]
    _feed(runner, tracker, [line], task="gaze_calibration")
    (view,) = runner.snapshot()[1]
    assert (view.task, view.trials_seen, view.calibration_trials) == ("gaze_calibration", 1, 0)


def test_a_trial_another_animal_ended_counts_for_neither_and_one_it_left_is_its_own(tmp_path, xgameover_sessions):
    lines = _lines(xgameover_sessions[POPOUT])
    lines[1]["outcome"], lines[2]["outcome"] = "animal_changed", "left"
    runner, tracker = _runner(_declared(tmp_path))
    _feed(runner, tracker, lines, task="popout_search")
    view = _view(runner, "popout_search")
    assert (view.trials_seen, view.uncounted_trials) == (2, 1)
    assert [(trial.trial_number, trial.outcome) for trial in view.recent] == [(1, lines[0]["outcome"]), (3, "left")]
    numbers = _block(view, "behavior_summary").numbers
    assert numbers.metrics["n_trials"] == 2 and numbers.metrics["n_answered"] == 1


def test_a_task_with_no_trial_of_its_own_runs_no_block(tmp_path, xgameover_sessions, spy):
    """As wl-xgameover's `no_trials`: no block is run on nothing, so none says 0."""
    runner, tracker = _runner(_declared(tmp_path))
    line = {**_lines(xgameover_sessions[POPOUT])[0], "outcome": "animal_changed"}
    _feed(runner, tracker, [line], task="popout_search")
    view = _view(runner, "popout_search")
    assert spy == [] and view.blocks == [] and (view.trials_seen, view.uncounted_trials) == (0, 1)


def test_a_trial_the_rig_did_not_score_is_seen_and_not_scored(tmp_path, xgameover_sessions):
    lines = _lines(xgameover_sessions[POPOUT])
    lines[1]["outcome"] = None
    runner, tracker = _runner(_declared(tmp_path))
    _feed(runner, tracker, lines, task="popout_search")
    view = _view(runner, "popout_search")
    assert view.trials_seen == 3 and view.recent[1].outcome is None
    numbers = _block(view, "behavior_summary").numbers
    assert (numbers.metrics["n_trials"], numbers.metrics["n_scored"]) == (3, 2)
    assert "None" not in json.dumps(numbers.tables)


def test_another_animal_in_a_session_gets_its_own_counts(tmp_path, xgameover_sessions):
    """The view is of the animal on the last line, and of its trials alone: another's are never
    added to them, and back, its own counts go on. `Ziggy` and `ziggy` are one animal (wl-xcon's ID
    rule)."""
    lines = _lines(xgameover_sessions[POPOUT])
    runner, tracker = _runner(_declared(tmp_path))

    def feed(subject: str, start: int, seq: int, of=lines) -> int:
        return _feed(runner, tracker, [{**line, "subject": subject} for line in _renumbered(of, start)],
                     task="popout_search", seq=seq)

    seq = feed("Ziggy", 1, 0)
    assert [label.kind for label in tracker.labels(SESSION)] == ["rig_scored"]
    seq = feed("bowie", 4, seq, lines[:2])
    info, (view,) = runner.snapshot()
    assert (info.subject, view.trials_seen) == ("bowie", 2)
    assert _block(view, "behavior_summary").numbers.metrics["n_trials"] == 2
    (said,) = [label for label in tracker.labels(SESSION) if label.kind == "another_animal"]
    assert (said.count, said.trials) == (1, (4,))
    assert said.text == "another animal from trial 4: only the trials of the animal named are counted"
    feed("ziggy", 6, seq, lines[:1])
    info, (view,) = runner.snapshot()
    assert (info.subject, view.trials_seen) == ("ziggy", 4)
    assert _block(view, "behavior_summary").numbers.metrics["n_trials"] == 4
    (said,) = [label for label in tracker.labels(SESSION) if label.kind == "another_animal"]
    assert (said.count, said.trials) == (2, (4, 6))
    assert said.text == ("the animal changed 2 times, at trials 4, 6: only the trials of the animal named are counted")


def test_an_animal_leaving_has_its_blocks_run_on_every_trial_it_did(tmp_path, xgameover_sessions):
    """No refresh was due, and none is made for an animal gone: so its blocks run as it leaves, and
    when it is back at the screen the view shows them on all its trials before."""
    lines = _lines(xgameover_sessions[POPOUT])
    tracker = Tracker()
    runner = LiveRunner(_declared(tmp_path), every_trials=100, tracker=tracker)
    came = [{**lines[0], "subject": animal} for animal in ("a", "a", "b", "a")]
    _feed(runner, tracker, _renumbered(came), task="popout_search", end=False)
    _, (view,) = runner.snapshot()
    assert view.trials_seen == 3
    assert _block(view, "behavior_summary").numbers.metrics["n_trials"] == 2


def test_a_line_naming_no_animal_is_no_one_animals_trial(tmp_path, xgameover_sessions):
    """In a session whose lines name an animal, a line that names none could be anyone's: it is
    counted unreadable, and in no animal's numbers, which are then the least they can be."""
    lines = _lines(xgameover_sessions[POPOUT])
    lines[1]["subject"] = None
    runner, tracker = _runner(_declared(tmp_path))
    _feed(runner, tracker, lines, task="popout_search")
    info, (view,) = runner.snapshot()
    assert info.subject == lines[0]["subject"] and view.trials_seen == 2 and view.partial is True
    assert [label.text for label in tracker.labels(SESSION) if label.kind == "unreadable"] == [
        "unreadable: a line that names no animal, in a session whose others do"]


def test_counts_are_marked_partial_while_a_trial_may_be_missing(tmp_path, xgameover_sessions):
    """`partial`, on the task and on each block: a trial of the session may not have been seen, so
    every count is the least it can be. False only when every line was seen and read."""
    lines = _lines(xgameover_sessions[POPOUT])
    root = _declared(tmp_path)

    def partial(feed) -> set:
        runner, tracker = _runner(root)
        feed(runner, tracker)
        view = _view(runner, "popout_search")
        return {view.partial, *(block.partial for block in view.blocks)}

    assert partial(lambda *run: _feed(*run, lines, task="popout_search")) == {False}
    assert partial(lambda *run: _feed(*run, lines[1:], task="popout_search")) == {True}  # joined late

    def lost(*run):
        _feed(*run, lines[:1], task="popout_search")
        _feed(*run, lines[2:], task="popout_search", seq=2)

    def resumed(*run):
        _feed(*run, lines[:1], task="popout_search")
        _feed(*run, lines[1:], task="popout_search", publisher=PUB_B)

    assert partial(lost) == {True}
    assert partial(resumed) == {False}  # a restart alone loses nothing


def test_the_last_trials_show_the_rigs_own_reaction_time(tmp_path, xgameover_sessions):
    """Each of the last trials with the rig's outcome and its own estimate of the reaction time:
    null where the line has none, never 0; the last `RECENT_TRIALS`, whatever the task declares."""
    lines = [dict(line) for line in _lines(xgameover_sessions[FUZZ])]
    assert len(lines) > RECENT_TRIALS
    for line in lines:
        line.pop("rig_rt_s", None)
    lines[-1]["rig_rt_s"], lines[-3]["rig_rt_s"] = 0.2, None
    runner, tracker = _runner(tmp_path)
    _feed(runner, tracker, lines, task="fuzzed")
    view = _view(runner, "fuzzed")
    assert len(view.recent) == RECENT_TRIALS == 50
    assert [trial.trial_number for trial in view.recent] == [line["trial_number"] for line in lines[-50:]]
    assert view.recent[-1] == RecentTrial(trial_number=lines[-1]["trial_number"], condition=lines[-1]["condition"],
                                          outcome=lines[-1]["outcome"], rig_rt_s=0.2)
    assert all(trial.rig_rt_s is None for trial in view.recent[:-1])


def test_a_history_is_not_run_live(tmp_path, xgameover_sessions):
    """The live PC holds none of the animal's earlier sessions, so a history would say this is its
    first: it is skipped, saying so."""
    text = STATS + '\n[[blocks]]\nname = "history"\nwhen = "both"\n[blocks.settings]\n' \
                   'series = ["behavior_summary.percent_correct"]\n'
    runner, tracker = _runner(_declared(tmp_path, text))
    _feed(runner, tracker, _lines(xgameover_sessions[POPOUT]), task="popout_search")
    block = _block(_view(runner, "popout_search"), "history")
    assert (block.entry.status, block.entry.reason) == (
        "skipped", "the live PC holds none of the animal's earlier sessions")
    assert block.numbers is None and block.figures == []


def test_another_animals_figure_is_never_served_for_this_ones(tmp_path, xgameover_sessions):
    """Two animals with as many trials each: the keys differ, so a figure held for one is drawn again
    for the other."""
    lines = _lines(xgameover_sessions[POPOUT])
    runner, tracker = _runner(_place(tmp_path, "popout_search", "popout_live.toml"))
    seq = _feed(runner, tracker, [{**line, "subject": "one"} for line in lines], task="popout_search")
    first, _ = runner.figure("popout_search", "outcome_grid", "grid")
    _feed(runner, tracker, [{**line, "subject": "two"} for line in _renumbered(lines, 4)], task="popout_search", seq=seq)
    second, _ = runner.figure("popout_search", "outcome_grid", "grid")
    assert first != second and (first[1], second[1], first[-1], second[-1]) == ("one", "two", 3, 3)


def test_a_figures_key_names_the_animal_it_was_looked_up_for(tmp_path, xgameover_sessions):
    """Another animal's line, or another session's, comes while the figure is being looked up, here at
    the moment its drawing is read: the key still names the one whose drawing it is."""
    lines = _lines(xgameover_sessions[POPOUT])
    for change in ({"session": SESSION}, {"session": LATER}):
        runner, tracker = _runner(_place(tmp_path / change["session"], "popout_search", "popout_live.toml"))
        seq = _feed(runner, tracker, [{**line, "subject": "One"} for line in lines], task="popout_search")
        came = []

        class Interrupted(dict):
            def get(self, *asked):
                came.append(asked)
                _feed(runner, tracker, [{**lines[0], "trial_number": 4, "subject": "two"}], task="popout_search",
                      seq=seq, **change)
                return super().get(*asked)

        task = runner._sessions[SESSION].tasks["popout_search"]
        task.drawn = (task.drawn[0], Interrupted(task.drawn[1]))
        key, figure = runner.figure("popout_search", "outcome_grid", "grid")
        assert len(came) == 1 and (runner.snapshot()[0].id, runner.snapshot()[0].subject) == (change["session"], "two")
        assert (key.session, key.subject, figure.name) == (SESSION, "One", "grid")


#: What a module may compute: counters of lines and labels, and sequence arithmetic, which is
#: addition and subtraction; and a path joined with `/`, by function name.
DIVISION_ALLOWED = {("stream.py", "_checkout_containing")}
#: Calls that compute a statistic, by name, wherever they are reached from.
STATISTICS = {"sum", "mean", "median", "fmean", "stdev", "pstdev", "variance", "pvariance", "average", "std",
              "var", "nanmean", "nanmedian", "percentile", "quantile", "mode"}
#: Modules a statistic would come from; any call through one is refused.
MATH_MODULES = {"statistics", "numpy", "np", "math", "scipy"}
DIVIDING = (ast.Div, ast.FloorDiv, ast.Mod, ast.Pow, ast.MatMult)


def _math_in(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[str] = []

    def visit(node: ast.AST, function: str | None) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            function = node.name
        where = f"{path.name}:{getattr(node, 'lineno', '?')} in {function}"
        if isinstance(node, (ast.BinOp, ast.AugAssign)) and isinstance(node.op, DIVIDING) and (
                path.name, function) not in DIVISION_ALLOWED:
            found.append(f"{where}: {type(node.op).__name__}")
        if isinstance(node, ast.Call):
            called = node.func
            name = called.id if isinstance(called, ast.Name) else called.attr if isinstance(
                called, ast.Attribute) else None
            owner = called.value.id if isinstance(called, ast.Attribute) and isinstance(called.value,
                                                                                       ast.Name) else None
            if name in STATISTICS or owner in MATH_MODULES and name not in {"nan", "isfinite"}:
                found.append(f"{where}: calls {owner + '.' if owner else ''}{name}")
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [alias.name for alias in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            found.extend(f"{where}: imports {name}" for name in names
                         if name.split(".")[0] in MATH_MODULES - {"math"})
        for child in ast.iter_child_nodes(node):
            visit(child, function)

    visit(tree, None)
    return found


def test_no_math_here():
    """No module of the package computes a statistic: no `sum`, `statistics`, numpy, mean or
    median, and no division, but for the path joins allowed by function name. `math` gives only
    `isfinite` and `nan`."""
    found = [problem for path in sorted((ROOT / "wl_xlivefeed").glob("*.py")) for problem in _math_in(path)]
    assert found == []


def test_the_math_check_finds_math(tmp_path):
    """The check above, on a module that computes: it says each way."""
    module = tmp_path / "computes.py"
    module.write_text("import statistics\nimport numpy as np\nimport math\n\n"
                      "def f(xs):\n    a = sum(xs) / len(xs)\n    b = statistics.median(xs)\n"
                      "    c = np.mean(xs)\n    a //= 2\n    d = math.fsum(xs)\n    return xs.mean(), a % 2\n",
                      encoding="utf-8")
    found = _math_in(module)
    assert [problem.split(": ", 1)[1] for problem in found] == [
        "imports statistics", "imports numpy", "Div", "calls sum", "calls statistics.median", "calls np.mean",
        "FloorDiv", "calls math.fsum", "calls xs.mean", "Mod"]


def test_a_view_never_says_two_things_of_what_was_missed(tmp_path, xgameover_sessions):
    """What was missed after the blocks last ran is in their labels and `partial` too, though they
    do not run again; so is it for an animal's blocks when it is back."""
    lines = _lines(xgameover_sessions[POPOUT])
    runner, tracker = _runner(_declared(tmp_path))

    def agree(partial: bool) -> None:
        _, (view,) = runner.snapshot()
        assert view.blocks and view.partial is partial
        for block in view.blocks:
            assert block.partial is partial and block.inputs == list(tracker.labels(SESSION))

    seq = _feed(runner, tracker, _renumbered(lines), task="popout_search")
    agree(False)
    cut = Frame(Envelope(1, PUB_A, seq, SESSION, "popout_search", 0, False), b'{"trial_number": 4, "out', 1.0)
    assert tracker.see(cut) is None and runner.finish() is False
    agree(True)

    runner, tracker = _runner(_declared(tmp_path))
    seq = _feed(runner, tracker, _renumbered(lines), task="popout_search")
    assert tracker.take(None, 2) is None
    agree(True)

    runner, tracker = _runner(_declared(tmp_path))
    seq = _feed(runner, tracker, [{**line, "subject": "a"} for line in _renumbered(lines[:2])], task="popout_search")
    seq = _feed(runner, tracker, _renumbered([{**lines[0], "subject": "b"}], 3), task="popout_search", seq=seq + 1)
    _feed(runner, tracker, _renumbered([{**lines[0], "subject": "a"}], 4), task="popout_search", seq=seq, end=False)
    agree(True)


def test_dots_of_a_run_not_yet_named_are_not_said_to_be_none(tmp_path, xgameover_sessions):
    """Which task a run is of is known from its trials. Until one is seen, its dots may be any
    task's, so none of the animal's says how many it has; another animal's do."""
    lines = _lines(xgameover_sessions[POPOUT])
    runner, tracker = _runner(_declared(tmp_path))
    subject = lines[0]["subject"]

    def dots() -> list:
        return [view.calibration_trials for view in runner.snapshot()[1]]

    seq = _feed(runner, tracker, _renumbered(lines[:1]), task="popout_search")
    seq = _feed(runner, tracker, [_dot(2, run=0, subject=subject)], task="gaze_calibration", seq=seq)
    assert dots() == [1]
    seq = _feed(runner, tracker, [_dot(3, run=1, subject=subject)], task="gaze_calibration", seq=seq)
    assert dots() == [None]
    seq = _feed(runner, tracker, [{**lines[0], "trial_number": 4, "subject": "other"}], task="popout_search", seq=seq)
    assert dots() == [0]
    _feed(runner, tracker, [{**lines[0], "trial_number": 5, "run": 1, "run_in_session": 2}], task="popout_search",
          seq=seq)
    assert dots() == [2]


def test_a_dot_joins_its_own_animals_run(tmp_path, xgameover_sessions):
    """Two animals' runs of one index are two: a dot of the first's is not the second's."""
    lines = _lines(xgameover_sessions[POPOUT])
    runner, tracker = _runner(_declared(tmp_path))
    seq = 0
    for trial, animal in enumerate(("a", "b"), 1):
        seq = _feed(runner, tracker, [{**lines[0], "trial_number": trial, "subject": animal}], task="popout_search",
                    seq=seq)
    seq = _feed(runner, tracker, [_dot(3, subject="a")], task="gaze_calibration", seq=seq)
    assert [(view.trials_seen, view.calibration_trials) for view in runner.snapshot()[1]] == [(1, 1)]
    _feed(runner, tracker, [{**lines[0], "trial_number": 4, "subject": "b"}], task="popout_search", seq=seq)
    assert [(view.trials_seen, view.calibration_trials) for view in runner.snapshot()[1]] == [(2, 0)]
