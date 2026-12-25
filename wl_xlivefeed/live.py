"""Each task's live blocks: wl-xgameover's own blocks, run on the trials seen so far (the plan's Task 5;
Call 4; Review Focus 3 and 5).

**The math lives once, in wl-xgameover.** A live block is `BLOCKS[name]`, run by wl-xgameover's
`runner.run_block` on the task's slice of a `SessionView` built from every line seen
(`lines.session_view`), with an empty past. Nothing here computes a number: every
`every_trials`-th line of a task, its slice is rebuilt and its live blocks run again, so a live
number is the offline function's output on the rows seen, by construction. `run_block` isolates a
block as wl-xgameover's runner does: unmet needs and a block's `Skip` are `skipped`, any other
exception `failed`, and the task's other blocks still run.

**What runs live is the declaration's to say.** A task's `tasks/<task>/analysis.toml` in wl-xtasks
is read once per session and task, through wl-xgameover's `declaration.load` with no library
(`library_keys=None`: the live PC holds no `library.bib`; wl-xtasks' CI runs the full check), and
its version kept. Its blocks marked `online` or `both` run here; `offline` ones never do. A task
with no declaration, one refused (with its lines), or one marking no block live is said so, on the
task's view, and runs nothing; the session's other tasks run.

**A block needing more than the trials is said not run**, "no live source carries <need>", never
failed. wl-xgameover's check already refuses a declaration that marks one `online` or `both` (its
XE1), so this is reached only if that check ever lets one through.

**State is kept by session id and task**, as the rig's one `wlx taskd` serves many sessions and
tasks: a second task gets its own declaration and blocks, and a resume (a new publisher, the same
session id) continues the counts, the tracker saying the stream restarted. Each block carries, as
its `inputs`, the tracker's labels for the session, and `partial`, both as they stand when the view is
made (`snapshot`), so a view never says two things of what was missed: `rig_scored` always, and a late
join, a restart, lines lost or unreadable, where they apply.

**An animal's trials are its own.** A session whose lines name another animal shows that animal's
tasks, counted apart from the first's (`labels.another_animal`); back again, its own go on. A line that
names no animal, in a session whose others do, could be anyone's and is counted unreadable.

**A task's trials are its own**, as in wl-xgameover's slice (`session.for_task`). The eye calibration's
dots shown again partway through a run come under the calibration's name, with the index of the run
they interrupted (wl-xcon's `interlude` lines): they join that run's task, held apart, and are held here
until a trial of the run has named it; until then no task of the animal's says how many it has. They, and a trial that ended because another animal came to
the screen, are counted apart (`calibration_trials`, `uncounted_trials`), never in `trials_seen`.

**What compares with earlier sessions does not run live**: a block that `runs_last` (`history`) would
show this session as the animal's first, so it is said not run.

**A line the table cannot be built from** (`lines.Unreadable`, a key read here missing) is counted
unreadable on the tracker, its key named, and left out; the next line is read.

**A line costs an append; the blocks run on a refresh** (XO-009, ruled 2026-12-06). `add` turns
the line into its row and appends it to the task's rows, which are kept, never rebuilt from the
lines. The blocks run only in `refresh`: at most once every `refresh_s` seconds on `clock` (the
`wlxlf run` flag `--refresh`), and then only for a task with `every_trials` or more lines since its
blocks last ran. A session's end forces a last refresh of its tasks with any line not yet run
(`finish`): when a line of another session arrives, and when the caller says the stream went quiet
or the replay ended. So a view's numbers are, as before, the offline function's on every row seen
when its blocks last ran, by construction; between refreshes they are those of the last refresh,
and the view's `trials_seen` already counts the lines since. Before this, every line rebuilt the
task's table and ran its blocks, a cost that grew with the lines seen (measured under
`docs/measurements/dev-machine/`).

**What it keeps is bounded** (the controller's carry to Task 6). It keeps the state of the
`sessions` sessions seen most recently, as the tracker does, and forgets the oldest beyond them,
never the current one; a forgotten session seen again starts again from its next line. The figures
a block drew are kept for the current session alone, each task's as last drawn, and let go when
another session's line arrives. Within a session, what grows is one row a trial: the live blocks
are recomputed on every row seen at each refresh (Call 4).

**A figure is looked up, not rendered, here** (`figure`): the HTTP threads render it on request
(`httpd.py`), keyed by the session, the animal, the task, the block, the figure and how many of the
task's rows its block had when it drew it, so a figure is rendered again only when it changed.
"""

from __future__ import annotations

import collections
import dataclasses
import time
from collections.abc import Callable, Mapping
from pathlib import Path

from wl_xgameover import runner
from wl_xgameover.blocks import BLOCKS, Block, Figure
from wl_xgameover.declaration import LIVE_NEEDS, BlockUse, DeclarationError, declaration_path, load
from wl_xgameover.past import Past
from wl_xgameover.report import BlockEntry
from wl_xgameover.session import INTERLUDE, SessionView, task_name

from wl_xlivefeed import labels, lines
from wl_xlivefeed.labels import Label
from wl_xlivefeed.lines import Unreadable
from wl_xlivefeed.tracker import SESSIONS, Accepted, Tracker, animal_id, check_sessions
from wl_xlivefeed.views import RECENT_TRIALS, FigureKey, FigureRef, LiveBlock, RecentTrial, SessionInfo, TaskView, pane_hint

__all__ = ["LIVE", "RECENT_TRIALS", "REFRESH_S", "LiveRunner", "Unreadable", "not_live"]

#: The `when`s that run live.
LIVE = ("online", "both")

#: Seconds between refreshes, at the least: the default of `wlxlf run --refresh`, a choice,
#: unmeasured. wl.works pulls the views no oftener than every 5 s (its answer to W1/W2,
#: 2026-12-06), so blocks run oftener would be drawn for nobody there.
REFRESH_S = 5.0


def not_live(block: type[Block]) -> list[str]:
    """Why `block` cannot run live, one line per thing it needs that the live PC does not have; empty
    when it can."""
    lacking = [f"no live source carries {need}" for need in sorted(block.needs - LIVE_NEEDS)]
    if getattr(block, "runs_last", False):
        lacking.append("the live PC holds none of the animal's earlier sessions")
    return lacking


@dataclasses.dataclass
class _Task:
    """One task of one session: its declared name, its declaration's path and version, what is said
    of it, its live blocks, the rows seen by run, and its blocks as last run with their figures."""

    recorded: str
    name: str | None = None
    version: str | None = None
    said: list[Label] = dataclasses.field(default_factory=list)
    uses: list[BlockUse] = dataclasses.field(default_factory=list)
    rows: dict[int, list[dict]] = dataclasses.field(default_factory=dict)
    #: Its trials seen; the dots and the trials that count for no one, apart; and every row, all three.
    seen: int = 0
    dots: int = 0
    uncounted: int = 0
    taken: int = 0
    since: int = 0
    recent: collections.deque[RecentTrial] = dataclasses.field(
        default_factory=lambda: collections.deque(maxlen=RECENT_TRIALS))
    blocks: list[LiveBlock] = dataclasses.field(default_factory=list)
    #: The rows taken when its blocks last drew, and their figures by block name, replaced as one
    #: pair so a reader on another thread never reads one without the other.
    drawn: tuple[int, dict[str, tuple[Figure, ...]]] = (0, {})


@dataclasses.dataclass
class _Session:
    """One session: the animal last named (as its line names it, and its ID), each animal's tasks by
    its ID, each run's task by the animal and the rig's run index, and the calibration dots whose run
    no trial has named yet."""

    subject: str | None = None
    animal: str | None = None
    demo: bool = False
    animals: dict[str | None, dict[str, _Task]] = dataclasses.field(default_factory=dict)
    runs: dict[tuple, tuple[_Task, int]] = dataclasses.field(default_factory=dict)
    dots: dict[tuple, list[dict]] = dataclasses.field(default_factory=dict)

    @property
    def tasks(self) -> dict[str, _Task]:
        """The tasks of the animal last named."""
        return self.animals.setdefault(self.animal, {})


class LiveRunner:
    """The live blocks of each task of each session, from the lines the tracker accepted.

    `xtasks_root` is the wl-xtasks checkout holding the declarations; `every_trials`, how many new
    lines of a task a refresh needs before it runs the task's blocks again; `tracker`, the
    `Tracker` that accepted the lines, whose labels each block carries; `registry`, the blocks by
    name (wl-xgameover's `BLOCKS` when None); `sessions`, how many sessions' state it keeps, the most
    recent; `refresh_s`, the least seconds on `clock` between two refreshes that run blocks."""

    def __init__(self, xtasks_root: Path, *, every_trials: int, tracker: Tracker,
                 registry: Mapping[str, type[Block]] | None = None, sessions: int = SESSIONS,
                 refresh_s: float = REFRESH_S, clock: Callable[[], float] = time.monotonic) -> None:
        if isinstance(every_trials, bool) or not isinstance(every_trials, int) or every_trials < 1:
            raise ValueError(f"every_trials is a whole number, 1 or more, not {every_trials!r}")
        if isinstance(refresh_s, bool) or not isinstance(refresh_s, (int, float)) or not 0 <= refresh_s < float("inf"):
            raise ValueError(f"refresh_s is a number of seconds, 0 or more, not {refresh_s!r}")
        self._root = Path(xtasks_root)
        self._every = every_trials
        self._refresh_s, self._clock = float(refresh_s), clock
        #: When blocks last ran, on `clock`; None before they first did.
        self._refreshed: float | None = None
        self._tracker = tracker
        self._registry = BLOCKS if registry is None else registry
        self._keep = check_sessions(sessions)
        #: Each session's state, the most recently seen last.
        self._sessions: dict[str, _Session] = {}
        self._current: str | None = None

    def _session(self, session_id: str) -> _Session:
        """`session_id`'s state, made when there is none and moved to the most recent; on a change
        of session, the others' figures let go and the oldest sessions beyond those kept forgotten.
        The current session's state never leaves the map, and a new one enters it before it is
        made current, so `figure`, on another thread, always finds the session it names."""
        if session_id == self._current:
            return self._sessions[session_id]
        self.finish()
        session = self._sessions.pop(session_id, None)
        session = self._sessions[session_id] = _Session() if session is None else session
        self._current = session_id
        for other, held in list(self._sessions.items()):
            if other != session_id:
                for task in (task for tasks in held.animals.values() for task in tasks.values()):
                    task.drawn = (task.drawn[0], {})
        for old in list(self._sessions)[:max(0, len(self._sessions) - self._keep)]:
            del self._sessions[old]
        return session

    def add(self, accepted: Accepted) -> None:
        """One line the tracker accepted: appended to its task's rows. No block runs here, ever:
        they run in `refresh` and `finish`. A line of a session other than the last line's ends
        that one, which `finish`es it first."""
        envelope, line = accepted.frame.envelope, accepted.line
        session = self._session(envelope.session)
        if envelope.demo:
            session.demo = True
        subject = lines.subject(line)
        if subject is None and session.subject is not None:
            self._tracker.note(labels.unreadable("a line that names no animal, in a session whose others do"))
            return
        if animal_id(subject) != session.animal:
            self.finish()  # the end of the one before, for now
            session.animals.setdefault(animal_id(subject), {})
            session.animal = animal_id(subject)
        session.subject = subject
        try:
            row = lines.trial_row(line, run_number=lines.run_number(line))
        except Unreadable as error:
            self._tracker.note(labels.unreadable(error.why))
            if not lines.is_dot(line):
                self._task(session, envelope.task)  # its task is seen all the same
            return
        run = (session.animal, line["run"])
        if row[INTERLUDE]:
            if run in session.runs:
                self._take(*session.runs[run], row)
            else:
                session.dots.setdefault(run, []).append(row)
            return
        task = self._task(session, envelope.task)
        session.runs[run] = task, row["run_number"]
        for dot in session.dots.pop(run, ()):
            self._take(task, row["run_number"], dot)
        self._take(task, row["run_number"], row)
        if lines.counted(row):
            task.recent.append(RecentTrial(trial_number=row["trial_number"], condition=row["condition"],
                                           outcome=row["rig_outcome"], rig_rt_s=lines.rig_rt_s(line)))

    def _task(self, session: _Session, recorded: str) -> _Task:
        task = session.tasks.get(recorded)
        if task is None:
            task = session.tasks[recorded] = self._open(recorded)
        return task

    @staticmethod
    def _take(task: _Task, run_number: int, row: dict) -> None:
        """One row of `task`'s run `run_number`: counted as what it is, and kept where a block reads it."""
        if row[INTERLUDE]:
            task.dots += 1
        elif lines.counted(row):
            task.seen += 1
        else:
            task.uncounted += 1
        task.taken += 1
        if task.uses:
            task.rows.setdefault(run_number, []).append({**row, "run_number": run_number})
            task.since += 1

    def refresh(self) -> bool:
        """The current session's live blocks run again, for each task with `every_trials` or more
        lines since they last ran, when `refresh_s` seconds have passed since blocks last ran (or
        none ever did). Whether any ran."""
        now = self._clock()
        if self._refreshed is not None and now - self._refreshed < self._refresh_s:
            return False
        return self._refresh(self._every, now)

    def finish(self) -> bool:
        """The current session's end: its live blocks run again for each task with any line since
        they last ran, whenever blocks last ran. Whether any ran."""
        return self._refresh(1, self._clock())

    def _refresh(self, least: int, now: float) -> bool:
        session_id = self._current
        if session_id is None:
            return False
        session, ran = self._sessions[session_id], False
        for task in session.tasks.values():
            if task.seen and task.since >= least:
                task.since = 0
                self._run(session_id, session, task)
                ran = True
        if ran:
            self._refreshed = now
        return ran

    def _open(self, recorded: str) -> _Task:
        """A task first seen in a session: its declaration read, once."""
        task = _Task(recorded=recorded)
        task.name, _ = task_name(recorded, None)
        if task.name is None:
            task.said.append(labels.no_declaration("the stream names no task"))
            return task
        try:
            path = declaration_path(self._root, task.name)
        except ValueError:
            task.said.append(labels.no_declaration(f"{task.name!r} breaks the name rule, so no declaration is "
                                                   "named by it"))
            return task
        relative = path.relative_to(self._root).as_posix()
        if not path.is_file():
            task.said.append(labels.no_declaration(f"wl-xtasks holds no {relative}"))
            return task
        try:
            loaded = load(path, library_keys=None, registry=self._registry)
        except DeclarationError as refused:
            task.said.append(labels.declaration_refused(relative, refused.lines))
            return task
        except (OSError, UnicodeDecodeError) as error:
            task.said.append(labels.declaration_refused(relative, [f"it cannot be read: {error}"]))
            return task
        task.version = loaded.version
        task.uses = [use for use in loaded.declaration.blocks if use.when in LIVE]
        if not task.uses:
            task.said.append(labels.no_live_blocks(relative))
        return task

    def _run(self, session_id: str, session: _Session, task: _Task) -> None:
        """The task's live blocks, run on every row of it seen."""
        slice_ = self._rows(session_id, session, task).for_task(task.name)
        blocks, figures = [], {}
        for use in task.uses:
            block = self._registry[use.name]
            if beyond := not_live(block):
                entry = BlockEntry(name=block.name, version=block.version, status="skipped",
                                   reason="; ".join(beyond))
                numbers, drawn = None, ()
            else:
                entry, numbers, drawn = runner.run_block(block, slice_, use.settings, Past.empty())
            figures[block.name] = drawn
            refs = [FigureRef(name=figure.name, title=figure.title, alt=figure.alt,
                              href=f"/views/{task.name}/{block.name}/{figure.name}.png") for figure in entry.figures]
            # `partial` and `inputs` are the session's as each view is made: `snapshot` fills them.
            blocks.append(LiveBlock(entry=entry, numbers=numbers, partial=True, figures=refs,
                                    pane=pane_hint(block.name, numbers)))
        task.blocks, task.drawn = blocks, (task.taken, figures)

    @staticmethod
    def _rows(session_id: str, session: _Session, task: _Task) -> SessionView:
        return lines.session_view(task.rows, session=session_id, subject=session.subject or "", task=task.recorded,
                                  demo=session.demo)

    def rows(self, task: str) -> SessionView | None:
        """The rows task `task` of the current session's animal was seen to hold, as its blocks are
        handed them; None where none is kept: what the integration gate holds to the offline rows."""
        session = None if self._current is None else self._sessions[self._current]
        held = [one for one in (() if session is None else session.tasks.values()) if one.name == task and one.rows]
        return self._rows(self._current, session, held[0]) if held else None

    def figure(self, task: str, block: str, name: str) -> tuple[FigureKey, Figure] | None:
        """The figure `name` that block `block` of task `task` of the current session last drew,
        with its key; None when it holds none by those names. Read on the HTTP threads, it reads each
        piece the analysis thread replaces whole, once: the animal is found by the subject the key names."""
        session_id = self._current
        session = None if session_id is None else self._sessions.get(session_id)
        if session is None:
            return None
        subject = session.subject
        for held in list(session.animals.get(animal_id(subject), {}).values()):
            if held.name == task:
                seen, figures = held.drawn
                for figure in figures.get(block, ()):
                    if figure.name == name:
                        return FigureKey(session_id, subject, task, block, name, seen), figure
        return None

    def snapshot(self) -> tuple[SessionInfo | None, list[TaskView]]:
        """The session of the last line added, and each of its animal's tasks, in the order first seen;
        `(None, [])` before any line."""
        if self._current is None:
            return None, []
        session = self._sessions[self._current]
        info = SessionInfo(id=self._current, subject=session.subject, demo=session.demo)
        said = {"partial": self._tracker.partial(self._current), "inputs": list(self._tracker.labels(self._current))}
        waiting = any(animal == session.animal for animal, _ in session.dots)
        return info, [TaskView(task=task.name or task.recorded, declaration_version=task.version,
                               trials_seen=task.seen, partial=said["partial"],
                               calibration_trials=None if waiting else task.dots,
                               uncounted_trials=task.uncounted, recent=list(task.recent), labels=list(task.said),
                               blocks=[block.model_copy(update=said) for block in task.blocks])
                      for task in session.tasks.values()]
