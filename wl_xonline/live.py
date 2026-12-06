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
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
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
from wl_xonline.tracker import Accepted, Tracker
from wl_xonline.views import FigureRef, LiveBlock, SessionInfo, TaskView

__all__ = ["LIVE", "LiveRunner", "Unreadable"]

#: The `when`s that run live.
LIVE = ("online", "both")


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
    figures: dict[str, tuple[Figure, ...]] = dataclasses.field(default_factory=dict)


@dataclasses.dataclass
class _Session:
    subject: str | None = None
    demo: bool = False
    tasks: dict[str, _Task] = dataclasses.field(default_factory=dict)


class LiveRunner:
    """The live blocks of each task of each session, from the lines the tracker accepted.

    `xtasks_root` is the wl-xtasks checkout holding the declarations; `every_trials`, how many new
    lines of a task between runs of its blocks; `tracker`, the `Tracker` that accepted the lines,
    whose labels each block carries; `registry`, the blocks by name (wl-xeval's `BLOCKS` when
    None)."""

    def __init__(self, xtasks_root: Path, *, every_trials: int, tracker: Tracker,
                 registry: Mapping[str, type[Block]] | None = None) -> None:
        if isinstance(every_trials, bool) or not isinstance(every_trials, int) or every_trials < 1:
            raise ValueError(f"every_trials is a whole number, 1 or more, not {every_trials!r}")
        self._root = Path(xtasks_root)
        self._every = every_trials
        self._tracker = tracker
        self._registry = BLOCKS if registry is None else registry
        self._sessions: dict[str, _Session] = {}
        self._current: str | None = None

    def add(self, accepted: Accepted) -> None:
        """One line the tracker accepted: kept as its task's row, and the task's live blocks run
        again when it is the `every_trials`-th since they last ran."""
        envelope, line = accepted.frame.envelope, accepted.line
        session = self._sessions.setdefault(envelope.session, _Session())
        self._current = envelope.session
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
        if task.since >= self._every:
            task.since = 0
            self._run(envelope.session, session, task)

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
            blocks.append(LiveBlock(entry=entry, numbers=numbers, inputs=inputs, figures=refs))
        task.blocks, task.figures = blocks, figures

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
