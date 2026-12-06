"""Check 10 of the integration gate: a task's live blocks, on its simulated sessions, as the live PC
would run them (the plan's Task 7; the gate's design, wl-xcon `base-analyses`,
`docs/superpowers/specs/2026-12-06-integration-gate-design.md`, check 10).

The PI, 2026-12-06: "having an xpreproc, xeval, and xonline is a gate. the data must be
interpretable at these stages before a new xtask is deployed". This is the xonline stage. It
passes a task only when all of these hold, and says the first that does not, in one line:

1. **The declaration.** `tasks/<task>/analysis.toml` in wl-xtasks loads (wl-xeval's own
   `declaration.load`, without the library: wl-xtasks' CI checks the citations), and marks at least
   one block `online` or `both` (the PI, 2026-12-06: "Yes, at least one"). Every live block's
   `needs` are what a live source carries (wl-xeval's `LIVE_NEEDS`).
2. **The replay.** Each simulated session's `xcon/trials.jsonl`, line by line, is framed by the
   rig's own `trialstream.frames` (read from the wl-xcon checkout given), read by this package's
   `stream.parse`, `Tracker` and `LiveRunner`, and run to its end (`LiveRunner.finish`). No line
   may be unreadable and no live block may fail.
3. **The equality.** Live and offline agree where their inputs are the same: the live rows
   (`lines.trial_row`, as the runner builds them) equal wl-xeval's rig-record rows
   (`preproc.read_rig_session`) in every column both hold, which is every column but the trial
   times the line does not carry; and each live block's entry and numbers equal wl-xeval's
   `runner.run_block` on wl-xeval's own slice of the same session.
4. **The socket.** The first session, offered line by line to a real `ZmqTrialStream` on loopback
   with a key made for the check, read by this package's `Subscriber` with a reader's key the
   rig lists: what arrives runs with no block failing. Labels (a line lost on loopback, say) are
   allowed there; the replay above holds every line.
5. **Neural.** A declaration marking a block that needs neural data `online` or `both` fails,
   saying "neural live blocks have no source yet (wl-xonline phase 2)". It never passes silently.

**Nothing here computes.** The numbers are wl-xeval's blocks', on both sides; the check compares
them, value by value, as plain JSON holds them (wl-xeval's `table.plain`: NaN as null, so NaN
equals NaN).

**What it costs** is not said here: `tools/measure_live.py --gate` times one check on one machine,
and its result, committed under `docs/measurements/`, is the only place that number may appear.
"""

from __future__ import annotations

import dataclasses
import importlib
import json
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from pathlib import Path

from wl_xeval.blocks import BLOCKS, Block
from wl_xeval.declaration import LIVE_NEEDS, NEURAL_NEEDS, DeclarationError, declaration_path, load
from wl_xeval.past import Past
from wl_xeval.session import task_name
from wl_xeval.table import plain

from wl_xonline import lines as _lines
from wl_xonline import stream
from wl_xonline.live import LIVE, LiveRunner
from wl_xonline.tracker import Accepted, Tracker

__all__ = ["CHECK", "NEURAL", "PI_RULE", "SOCKET_QUIET_S", "SOCKET_WAIT_S", "GateLine", "check_live"]

#: This check's number in the gate.
CHECK = 10
#: What a task marking a neural block live is told.
NEURAL = "neural live blocks have no source yet (wl-xonline phase 2)"
#: The PI's rule, as a refused task is told it.
PI_RULE = "a task needs at least one live block (the PI, 2026-12-06)"
#: Seconds the socket part waits for the reader to connect, and then for the lines to arrive. It
#: bounds only how long a failing check waits; a passing one ends when the last line arrives.
SOCKET_WAIT_S = 30.0
#: Seconds without a line, once one has arrived, after which the rest are taken as lost on the way
#: (said by the tracker's labels, which the socket part allows). It too bounds only a wait.
SOCKET_QUIET_S = 1.0
#: The publisher the replay's frames name, as the rig names one (`secrets.token_hex(8)`).
REPLAY_PUBLISHER = "0c0ffee0d15ea5e0"
#: The trial times the line does not carry (NaN live); offline they come from the strobed words.
_TIMES = ("start_s", "stop_s")


@dataclasses.dataclass(frozen=True, kw_only=True)
class GateLine:
    """One check's line: whether it passed, and why, in one sentence."""

    check: int = CHECK
    passed: bool
    reason: str

    def __str__(self) -> str:
        reason = " ".join(self.reason.split())
        return f"check {self.check} (live analysis): {'passed' if self.passed else 'failed'}: {reason}"


class _Failed(Exception):
    """The check's first failure: why, in one sentence."""


def check_live(task: str, *, xtasks_root: Path, xcon_root: Path, sessions: Sequence[Path],
               registry: Mapping[str, type[Block]] | None = None) -> GateLine:
    """Check 10 on `task`: its declaration in the wl-xtasks checkout at `xtasks_root`, its live
    blocks replayed and streamed through the wl-xcon checkout at `xcon_root` on each of the
    simulated session folders in `sessions` (each the folder holding `xcon/`), held to wl-xeval
    run on the same folders. `registry` is the blocks by name (wl-xeval's `BLOCKS` when None).
    Never raises: anything the check cannot do is its failure, said."""
    registry = BLOCKS if registry is None else registry
    try:
        uses = _declared(task, Path(xtasks_root), registry)
        if not sessions:
            raise _Failed("no simulated session was given to replay")
        trialstream = _trialstream(Path(xcon_root))
        folders = [Path(folder) for folder in sessions]
        for folder in folders:
            _equal(task, folder, _replay(task, folder, Path(xtasks_root), trialstream, registry), uses, registry)
        _socket(task, folders[0], Path(xtasks_root), trialstream, registry)
    except _Failed as failed:
        return GateLine(passed=False, reason=str(failed))
    except Exception as error:  # the check never passes by breaking
        return GateLine(passed=False, reason=f"the check itself broke: {type(error).__name__}: {error}")
    names = ", ".join(use.name for use in uses)
    count = len(folders)
    return GateLine(passed=True, reason=f"{task}'s live blocks ({names}) ran on {count} simulated "
                    f"session{'' if count == 1 else 's'} replayed and one streamed over loopback, and equal "
                    f"wl-xeval's where the inputs are the same")


# --- 1. The declaration ----------------------------------------------------------------------


def _declared(task: str, xtasks_root: Path, registry: Mapping[str, type[Block]]) -> list:
    """The declaration's live block uses, or the check's failure."""
    try:
        path = declaration_path(xtasks_root, task)
    except ValueError as error:
        raise _Failed(str(error)) from None
    relative = path.relative_to(xtasks_root).as_posix()
    if not path.is_file():
        raise _Failed(f"wl-xtasks holds no {relative}, so nothing would run live: {PI_RULE}")
    try:
        loaded = load(path, library_keys=None, registry=registry)
    except DeclarationError as refused:
        neural = [line for line in refused.lines if any(
            line.endswith(f"no live source carries {need} (wl-xonline phase 2)") for need in NEURAL_NEEDS)]
        if neural:
            raise _Failed(f"{NEURAL}: {relative}: {'; '.join(neural)}") from None
        raise _Failed(f"{relative} is refused: {'; '.join(refused.lines)}") from None
    uses = [use for use in loaded.declaration.blocks if use.when in LIVE]
    if not uses:
        raise _Failed(f"{relative} marks no block online or both: {PI_RULE}")
    for use in uses:
        beyond = sorted(registry[use.name].needs - LIVE_NEEDS)
        if set(beyond) & NEURAL_NEEDS:
            raise _Failed(f"{NEURAL}: {use.name} is marked {use.when} and needs {', '.join(beyond)}")
        if beyond:
            raise _Failed(f"{use.name} is marked {use.when}, but no live source carries {', '.join(beyond)}")
    return uses


# --- 2. The replay -----------------------------------------------------------------------------


def _trialstream(xcon_root: Path):
    """wl-xcon's `wl_xcon.trialstream`, imported from the checkout at `xcon_root`."""
    where = xcon_root.joinpath("wl_xcon", "trialstream.py")
    if not where.is_file():
        raise _Failed(f"the wl-xcon checkout at {xcon_root} has no wl_xcon/trialstream.py, the rig's trial stream "
                      "(on wl-xcon's trial-stream branch until it merges: XO-006)")
    if str(xcon_root) not in sys.path:
        sys.path.insert(0, str(xcon_root))
    module = importlib.import_module("wl_xcon.trialstream")
    if not Path(module.__file__).resolve().is_relative_to(xcon_root.resolve()):
        raise _Failed(f"wl_xcon is already imported from {Path(module.__file__).parent.parent}, not from the "
                      f"wl-xcon checkout given, {xcon_root}")
    return module


@dataclasses.dataclass
class _Session:
    """One simulated session: its folder, id, subject and demo, each line with the task its run
    names, and the live runner once it read them."""

    folder: Path
    id: str
    subject: str
    demo: bool
    lines: list[tuple[str, str, int]]  # (the line as written, its run's task, its run)
    runner: LiveRunner | None = None
    accepted: list[Accepted] = dataclasses.field(default_factory=list)


def _read(folder: Path, task: str) -> _Session:
    """The session at `folder`: its lines, each with its run's task as `trial_starts.jsonl`
    writes it (the rig's `run.task`, what the stream's envelope names)."""
    xcon = folder.joinpath("xcon")
    try:
        written = xcon.joinpath("trials.jsonl").read_text(encoding="utf-8").splitlines()
        starts = [json.loads(row) for row in xcon.joinpath("trial_starts.jsonl").read_text(encoding="utf-8").splitlines()
                  if row.strip()]
        config = json.loads(xcon.joinpath("config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise _Failed(f"{folder} is no simulated session record: {error}") from None
    tasks = {row.get("trial_number"): row.get("task") for row in starts}
    found, subject = [], None
    for text in (row for row in written if row.strip()):
        try:
            line = json.loads(text)
        except ValueError:
            raise _Failed(f"{folder}: a line of xcon/trials.jsonl is not JSON") from None
        if not isinstance(line, dict) or not isinstance(tasks.get(line.get("trial_number")), str):
            raise _Failed(f"{folder}: trial {line.get('trial_number') if isinstance(line, dict) else '?'} has no "
                          "row in xcon/trial_starts.jsonl naming its task")
        subject = subject or (line.get("subject") if isinstance(line.get("subject"), str) else None)
        found.append((text, tasks[line["trial_number"]], line.get("run", 0)))
    if not found:
        raise _Failed(f"{folder} holds no trial line")
    if not any(task_name(recorded, None)[0] == task for _, recorded, _ in found):
        raise _Failed(f"{folder} holds no line of {task}")
    if subject is None:
        raise _Failed(f"{folder}: no line names its subject")
    session = config.get("session_id") if isinstance(config.get("session_id"), str) else folder.name
    return _Session(folder=folder, id=session, subject=subject, demo=config.get("demo") is not None, lines=found)


def _runner(xtasks_root: Path, registry: Mapping[str, type[Block]]) -> tuple[Tracker, LiveRunner]:
    tracker = Tracker()
    return tracker, LiveRunner(xtasks_root, every_trials=1, tracker=tracker, registry=registry)


def _replay(task: str, folder: Path, xtasks_root: Path, trialstream, registry) -> _Session:
    """The session's lines framed by the rig's `frames`, through this package's reader, tracker
    and live runner, to the session's end."""
    session = _read(folder, task)
    tracker, runner = _runner(xtasks_root, registry)
    for seq, (text, recorded, run) in enumerate(session.lines):
        parts = trialstream.frames(text, publisher=REPLAY_PUBLISHER, seq=seq, session=session.id, task=recorded,
                                   run=run, demo=session.demo)
        accepted = tracker.take(stream.parse(list(parts), 0.0))
        if accepted is None:
            continue
        session.accepted.append(accepted)
        runner.add(accepted)
    runner.finish()
    said = [label for label in tracker.labels(session.id) + tracker.labels(None)
            if label.kind in ("unreadable", "stream_schema")]
    if said:
        raise _Failed(f"{folder}: the live PC cannot read every line: {said[0].text}")
    session.runner = runner
    _ran(task, session, runner, "replayed")
    return session


def _ran(task: str, session: _Session, runner: LiveRunner, how: str) -> None:
    """The task's view after the session: no block failed. (A view whose declaration the runner
    could not read runs no block, which the equality then names.)"""
    views = [view for view in runner.snapshot()[1] if view.task == task]
    if not views:
        raise _Failed(f"{session.folder} {how}: the live PC saw no line of {task}")
    (view,) = views
    for block in view.blocks:
        if block.entry.status == "failed":
            raise _Failed(f"live block {block.entry.name} failed on {session.folder} {how}: {block.entry.reason}")


# --- 3. The equality ---------------------------------------------------------------------------


def _same(a: object, b: object) -> bool:
    return plain(a) == plain(b)


def _equal(task: str, folder: Path, session: _Session, uses: list, registry: Mapping[str, type[Block]]) -> None:
    """The live rows equal wl-xeval's in every column both hold, and each live block's entry and
    numbers equal wl-xeval's own on its own slice of the same session."""
    from wl_xeval import runner as xeval_runner
    from wl_xeval.preproc import read_rig_session

    try:
        offline = read_rig_session(folder, session.subject, identifier="offline")
    except ImportError as error:
        raise _Failed(f"wl-xeval's rig-record reader needs wl-preproc, which cannot be imported: {error}") from None
    if task not in offline.tasks():
        raise _Failed(f"wl-xeval reads no run of {task} in {folder}")
    offline_slice = offline.for_task(task)

    recorded, rows = None, {}
    for accepted in session.accepted:
        if task_name(accepted.frame.envelope.task, None)[0] != task:
            continue
        recorded = accepted.frame.envelope.task
        line = accepted.line
        row = _lines.trial_row(line, run_number=_lines.run_number(line))
        rows.setdefault(row["run_number"], []).append(row)
    live = _lines.session_view(rows, session=session.id, subject=session.subject, task=recorded,
                               demo=session.demo).for_task(task).trials
    theirs = offline_slice.trials
    ours_columns = [column for column in live.columns if column not in _TIMES]
    their_columns = [column for column in theirs.columns if column not in _TIMES]
    for column in their_columns:
        if column not in ours_columns:
            raise _Failed(f"{folder}: wl-xeval's rows hold column {column!r}, the live rows do not")
    for column in ours_columns:
        if column not in their_columns:
            raise _Failed(f"{folder}: the live rows hold column {column!r}, wl-xeval's do not")
    for column in their_columns:
        for index, (ours, their) in enumerate(zip(live[column], theirs[column], strict=True)):
            if not _same(ours, their):
                raise _Failed(f"{folder}: the live rows differ from wl-xeval's in column {column!r}, first at row "
                              f"{index + 1} (live {plain(ours)!r}, wl-xeval {plain(their)!r})")

    views = [view for view in session.runner.snapshot()[1] if view.task == task]
    (view,) = views
    blocks = {block.entry.name: block for block in view.blocks}
    for use in uses:
        block = blocks.get(use.name)
        if block is None:
            raise _Failed(f"{folder}: live block {use.name} did not run")
        entry, numbers, _ = xeval_runner.run_block(registry[use.name], offline_slice, use.settings, Past.empty())
        _numbers_equal(folder, use.name, block.numbers, numbers)
        for field in type(entry).model_fields:
            if not _same(getattr(block.entry, field), getattr(entry, field)):
                raise _Failed(f"{folder}: live block {use.name}'s {field} differs from wl-xeval's (live "
                              f"{plain(getattr(block.entry, field))!r}, wl-xeval {plain(getattr(entry, field))!r})")


def _numbers_equal(folder: Path, name: str, ours, theirs) -> None:
    """Block `name`'s live numbers equal wl-xeval's, metric by metric, then table by table, then
    the rest; the first that differs is named."""
    if ours is None or theirs is None:
        if ours is not theirs:
            raise _Failed(f"{folder}: live block {name} gave {'no' if ours is None else 'its'} numbers, wl-xeval "
                          f"{'none' if theirs is None else 'its'}")
        return
    for metric in sorted(set(ours.metrics) | set(theirs.metrics)):
        mine, their = ours.metrics.get(metric, "missing"), theirs.metrics.get(metric, "missing")
        if not _same(mine, their):
            raise _Failed(f"{folder}: live block {name}'s metric {metric!r} differs from wl-xeval's (live "
                          f"{plain(mine)!r}, wl-xeval {plain(their)!r})")
    for table in sorted(set(ours.tables) | set(theirs.tables)):
        if not _same(ours.tables.get(table), theirs.tables.get(table)):
            raise _Failed(f"{folder}: live block {name}'s table {table!r} differs from wl-xeval's")
    for field in type(ours).model_fields:
        if not _same(getattr(ours, field), getattr(theirs, field)):
            raise _Failed(f"{folder}: live block {name}'s numbers differ from wl-xeval's in {field!r}")


# --- 4. The socket -----------------------------------------------------------------------------


def _socket(task: str, folder: Path, xtasks_root: Path, trialstream, registry) -> None:
    """The session at `folder`, offered line by line to a real `ZmqTrialStream` on loopback, read
    by this package's `Subscriber`, and run: no block may fail."""
    session = _read(folder, task)
    room = max(1000, len(session.lines) + 100)
    with tempfile.TemporaryDirectory(prefix="wlxo-check-") as keys:
        rig_file, reader_file = Path(keys).joinpath("rig.key"), Path(keys).joinpath("check.key")
        trialstream.make_rig_key(rig_file)
        trialstream.make_reader_key(reader_file, rig=rig_file, name="wlxo-check")
        reader = stream.read_reader_key(reader_file)
        with trialstream.ZmqTrialStream("tcp://127.0.0.1:0", hwm=room, key=trialstream.read_rig_key(rig_file)) as rig:
            sub = stream.Subscriber(rig.endpoint, key=reader, rcvhwm=room, queue=room)
            try:
                sub.start()
                _connected(rig, sub)
                for text, recorded, run in session.lines:
                    rig.offer(text, session=session.id, task=recorded, run=run, demo=session.demo)
                tracker, runner = _runner(xtasks_root, registry)
                deadline, arrived = time.monotonic() + SOCKET_WAIT_S, 0
                while arrived < len(session.lines) and time.monotonic() < deadline:
                    item = sub.get(SOCKET_QUIET_S if arrived else 0.05)
                    if item is None and arrived:
                        break
                    if item is None or getattr(getattr(item, "envelope", None), "session", None) == _PROBE:
                        continue
                    arrived += 1
                    accepted = tracker.take(item, sub.fell_behind)
                    if accepted is not None:
                        runner.add(accepted)
            finally:
                sub.close()
    if not arrived:
        raise _Failed(f"{folder} streamed over loopback: no line arrived within {SOCKET_WAIT_S:g} s")
    runner.finish()
    _ran(task, session, runner, "streamed over loopback")


#: The session a probe line names, never a session's.
_PROBE = "wlxo-check-probe"


def _connected(rig, sub) -> None:
    """Probe lines offered until one arrives, so no line of the session is offered before the
    reader is connected (a PUB drops what no subscriber is connected for); then the probes still
    on their way taken off."""
    deadline = time.monotonic() + SOCKET_WAIT_S
    while time.monotonic() < deadline:
        rig.offer('{"trial_number": 0}', session=_PROBE, task="probe", run=0, demo=False)
        if sub.get(0.02) is not None:
            break
    else:
        raise _Failed(f"the check's reader did not connect to the loopback stream within {SOCKET_WAIT_S:g} s")
    while sub.get(0.1) is not None:
        pass
