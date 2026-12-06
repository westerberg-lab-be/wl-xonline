"""Each task's live blocks: wl-xeval's own blocks, run on the trials seen so far (the plan's Task 5;
Call 4; Review Focus 3 and 5).

**The math lives once, in wl-xeval.** A live block is `BLOCKS[name]`, run by wl-xeval's
`runner.run_block` on the task's slice of a `SessionView` built from every line seen
(`lines.session_view`), with an empty past. Nothing here computes a number: every
`every_trials`-th line of a task, its slice is rebuilt and its live blocks run again, so a live
number is the offline function's output on the rows seen, by construction. `run_block` isolates a
block as wl-xeval's runner does: unmet needs and a block's `Skip` are `skipped`, any other
exception `failed`, and the task's other blocks still run.

**What runs live is the declaration's to say.** A task's `tasks/<task>/analysis.toml` in wl-xtasks
is read once per session and task, through wl-xeval's `declaration.load` with no library
(`library_keys=None`: the live PC holds no `library.bib`; wl-xtasks' CI runs the full check), and
its version kept. Its blocks marked `online` or `both` run here; `offline` ones never do. A task
with no declaration, one refused (with its lines), or one marking no block live is said so, on the
task's view, and runs nothing; the session's other tasks run.

**A block needing more than the trials is said not run**, "no live source carries <need>", never
failed. wl-xeval's check already refuses a declaration that marks one `online` or `both` (its
XE1), so this is reached only if that check ever lets one through.

**State is kept by session id and task**, as the rig's one `wlx taskd` serves many sessions and
tasks: a second task gets its own declaration and blocks, and a resume (a new publisher, the same
session id) continues the counts, the tracker saying the stream restarted. Each block carries, as
its `inputs`, the tracker's labels for the session as they stood when it ran: `rig_scored` always,
and a late join, a restart, lines lost or unreadable, where they apply.

**A line the table cannot be built from** (`lines.Unreadable`, a key read here missing) is counted
unreadable on the tracker, its key named, and left out; the next line is read.

**A line costs an append; the blocks run on a refresh** (XO-009, ruled 2026-12-06). `add` turns
the line into its row and appends it to the task's rows, which are kept, never rebuilt from the
lines. The blocks run only in `refresh`: at most once every `refresh_s` seconds on `clock` (the
`wlxo run` flag `--refresh`), and then only for a task with `every_trials` or more lines since its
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
(`httpd.py`), keyed by the session, the task, the block, the figure and how many of the task's
lines its block had seen when it drew it, so a figure is rendered again only when it changed.
"""

from __future__ import annotations

import dataclasses
import time
from collections.abc import Callable, Mapping
from pathlib import Path

from wl_xeval import runner
from wl_xeval.blocks import BLOCKS, Block, Figure
from wl_xeval.declaration import LIVE_NEEDS, BlockUse, DeclarationError, declaration_path, load
from wl_xeval.past import Past
from wl_xeval.report import BlockEntry
from wl_xeval.session import task_name

from wl_xonline import labels, lines
from wl_xonline.labels import Label
from wl_xonline.lines import Unreadable
from wl_xonline.tracker import SESSIONS, Accepted, Tracker, check_sessions
from wl_xonline.views import FigureRef, LiveBlock, SessionInfo, TaskView, pane_hint

__all__ = ["LIVE", "REFRESH_S", "LiveRunner", "Unreadable"]

#: The `when`s that run live.
LIVE = ("online", "both")

#: Seconds between refreshes, at the least: the default of `wlxo run --refresh`, a choice,
#: unmeasured. wl.works pulls the views no oftener than every 5 s (its answer to W1/W2,
#: 2026-12-06), so blocks run oftener would be drawn for nobody there.
REFRESH_S = 5.0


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
    seen: int = 0
    since: int = 0
    blocks: list[LiveBlock] = dataclasses.field(default_factory=list)
    #: The lines seen when its blocks last drew, and their figures by block name, replaced as one
    #: pair so a reader on another thread never reads one without the other.
    drawn: tuple[int, dict[str, tuple[Figure, ...]]] = (0, {})


@dataclasses.dataclass
class _Session:
    subject: str | None = None
    demo: bool = False
    tasks: dict[str, _Task] = dataclasses.field(default_factory=dict)


class LiveRunner:
    """The live blocks of each task of each session, from the lines the tracker accepted.

    `xtasks_root` is the wl-xtasks checkout holding the declarations; `every_trials`, how many new
    lines of a task a refresh needs before it runs the task's blocks again; `tracker`, the
    `Tracker` that accepted the lines, whose labels each block carries; `registry`, the blocks by
    name (wl-xeval's `BLOCKS` when None); `sessions`, how many sessions' state it keeps, the most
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
                for task in held.tasks.values():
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
        if session.subject is None and isinstance(line.get("subject"), str):
            session.subject = line["subject"]
        task = session.tasks.get(envelope.task)
        if task is None:
            task = session.tasks[envelope.task] = self._open(envelope.task)
        try:
            row = lines.trial_row(line, run_number=lines.run_number(line))
        except Unreadable as error:
            self._tracker.note(labels.unreadable(error.why))
            return
        task.seen += 1
        if not task.uses:
            return
        task.rows.setdefault(row["run_number"], []).append(row)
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
            if task.uses and task.since >= least:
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
        view = lines.session_view(task.rows, session=session_id, subject=session.subject or "",
                                  task=task.recorded, demo=session.demo)
        slice_ = view.for_task(task.name)
        inputs = list(self._tracker.labels(session_id))
        blocks, figures = [], {}
        for use in task.uses:
            block = self._registry[use.name]
            beyond = sorted(block.needs - LIVE_NEEDS)
            if beyond:
                entry = BlockEntry(name=block.name, version=block.version, status="skipped",
                                   reason="; ".join(f"no live source carries {need}" for need in beyond))
                numbers, drawn = None, ()
            else:
                entry, numbers, drawn = runner.run_block(block, slice_, use.settings, Past.empty())
            figures[block.name] = drawn
            refs = [FigureRef(name=figure.name, title=figure.title, alt=figure.alt,
                              href=f"/views/{task.name}/{block.name}/{figure.name}.png") for figure in entry.figures]
            blocks.append(LiveBlock(entry=entry, numbers=numbers, inputs=inputs, figures=refs,
                                    pane=pane_hint(block.name, numbers)))
        task.blocks, task.drawn = blocks, (task.seen, figures)

    def figure(self, task: str, block: str, name: str) -> tuple[tuple, Figure] | None:
        """The figure `name` that block `block` of task `task` of the current session last drew,
        with its key, `(session, task, block, name, lines seen when drawn)`; None when it holds
        none by those names. Read on the HTTP threads, it reads each piece the analysis thread
        replaces whole, once."""
        session_id = self._current
        session = None if session_id is None else self._sessions.get(session_id)
        if session is None:
            return None
        for held in list(session.tasks.values()):
            if held.name == task:
                seen, figures = held.drawn
                for figure in figures.get(block, ()):
                    if figure.name == name:
                        return (session_id, task, block, name, seen), figure
        return None

    def snapshot(self) -> tuple[SessionInfo | None, list[TaskView]]:
        """The session of the last line added, and each of its tasks, in the order first seen;
        `(None, [])` before any line."""
        if self._current is None:
            return None, []
        session = self._sessions[self._current]
        info = SessionInfo(id=self._current, subject=session.subject, demo=session.demo)
        return info, [TaskView(task=task.name or task.recorded, declaration_version=task.version,
                               trials_seen=task.seen, labels=list(task.said), blocks=list(task.blocks))
                      for task in session.tasks.values()]
