"""`wlxlf`: run the live PC, check a task's live blocks, and export the views' schema (the plan's
Tasks 6 and 7).

    wlxlf run --stream ENDPOINT --stream-key PATH --xtasks DIR --http HOST:PORT --token-file PATH
             [--queue N] [--rcvhwm N] [--every-trials N] [--refresh S] [--sessions N]
             [--quiet-after S]
    wlxlf check TASK --xtasks DIR --xcon DIR --sessions DIR...
    wlxlf schemas export DIR

**`wlxlf check`** is check 10 of the integration gate (`gate.py`): the task's live blocks on the
simulated session folders given, replayed through the rig's framing from the wl-xcon checkout
given, streamed over loopback, and held to wl-xgameover's numbers. It prints one line, `check 10 (live
analysis): passed: ...` or `... failed: <why>`, and exits 0 on a pass and 1 on a fail.

**`wlxlf run`** reads the rig's trial stream as a listed reader (`--stream-key`, the reader's key
file `wlx trial-stream-key reader` made on the rig; the PI's "Require a key", 2026-12-06), runs
each task's live blocks with wl-xgameover's code on the lines seen, and serves the views read-only
(`httpd.py`) behind the token in `--token-file`. Three threads, as the plan's "Threads on the live
PC": the subscriber's, which never blocks on the analysis; this one, the analysis, which owns the
tracker and the live runner and swaps in each new view whole; and the HTTP server's. It sends
nothing to the rig, and never connects to its command or mark socket (CLAUDE.md, "Only show").
It runs until it is interrupted or sent SIGTERM.

**Every number is a flag** whose default is labeled "(default, a choice, unmeasured)" in its help
(the plan's Global Constraints). `WAKE_S`, how often the analysis thread looks up from an empty
queue to see whether it was asked to stop, is not one: it bounds only how long a stop waits, and
changes nothing a view shows.

**A line is appended; the blocks run on a refresh** (XO-009): at most once every `--refresh`
seconds, for a task with `--every-trials` new lines or more, and once more, for any line not yet
run, when the stream goes quiet (`--quiet-after`) or another session's line arrives
(`LiveRunner.refresh` and `finish`). The analysis thread looks for a refresh after each line and
each time it wakes from an empty queue.

**Receiving** is a fact about this PC: a line arrived within `--quiet-after` seconds on its own
monotonic clock. While it does not, `GET /health` is `degraded`, saying so, and names no session,
so wl.works' *Live now* goes when the rig's stream goes quiet (wl.works' spec, section 5).

**Exit codes** of `wlxlf run`: 0 on a stop; 2 for a usage error (argparse's); 1 when it cannot start: the
address cannot be bound, or the token, the stream's key or wl-xtasks cannot be read. A refusal is
one sentence naming the file by its path and never its contents.
"""

from __future__ import annotations

import argparse
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from wl_xlivefeed import __version__, gate, httpd, stream
from wl_xlivefeed import views as _views
from wl_xlivefeed.live import REFRESH_S, LiveRunner
from wl_xlivefeed.stream import Frame
from wl_xlivefeed.tracker import SESSIONS, Tracker
from wl_xlivefeed.views import RunnerInfo, StreamState, Views

__all__ = ["DEFAULTS", "WAKE_S", "TokenRefused", "main", "read_token"]

#: Each process number's default, every one a choice, unmeasured (the plan's Task 6, and the
#: controller's carry for `--sessions`; `--quiet-after` for /health's `session` reading; `--refresh`
#: for XO-009, 2026-12-06).
DEFAULTS = {"queue": 10000, "rcvhwm": 10000, "every_trials": 1, "refresh": REFRESH_S, "sessions": SESSIONS,
            "quiet_after": 300.0}

#: Seconds the analysis thread waits on an empty queue before it looks whether it was asked to stop.
WAKE_S = 0.5

_UNMEASURED = "(default, a choice, unmeasured)"


class TokenRefused(Exception):
    """The views' token file cannot be used: a sentence naming the file, never its contents."""


def read_token(path: Path | str) -> str:
    """The bearer token in the file at `path`, read now, its surrounding whitespace dropped.
    Refused, naming the file and never its contents: inside a git checkout, missing, a folder,
    unreadable, not ASCII, empty, or holding a space or a control character."""
    where = f"the views' token file {path}"
    resolved = Path(path).expanduser().resolve()
    checkout = stream._checkout_containing(resolved)
    if checkout is not None:
        raise TokenRefused(f"{where} is inside a git checkout ({checkout}), one `git add` from being "
                           f"published; keep it outside any checkout, as the sync box's token is kept")
    try:
        raw = resolved.read_bytes()
    except FileNotFoundError:
        raise TokenRefused(f"{where} does not exist") from None
    except IsADirectoryError:
        raise TokenRefused(f"{where} is a folder, not a file") from None
    except PermissionError:
        raise TokenRefused(f"{where} cannot be read (permission denied)") from None
    except OSError as error:
        raise TokenRefused(f"{where} cannot be read ({type(error).__name__})") from None
    try:
        token = raw.decode("ascii").strip()
    except UnicodeDecodeError:
        raise TokenRefused(f"{where} is not ASCII text") from None
    if not token:
        raise TokenRefused(f"{where} is empty")
    if any(not (33 <= ord(character) <= 126) for character in token):
        raise TokenRefused(f"{where} holds a space or a control character within its token")
    return token


def _whole(least: int):
    def parse(text: str) -> int:
        try:
            value = int(text)
        except ValueError:
            raise argparse.ArgumentTypeError(f"{text!r} is not a whole number") from None
        if value < least:
            raise argparse.ArgumentTypeError(f"{value} is less than {least}")
        return value

    return parse


def _seconds(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number of seconds") from None
    if not value > 0 or value == float("inf"):
        raise argparse.ArgumentTypeError(f"{text} is not a number of seconds above 0")
    return value


def _address(text: str) -> tuple[str, int]:
    host, colon, port = text.rpartition(":")
    if not colon or not host:
        raise argparse.ArgumentTypeError(f"{text!r} is not HOST:PORT")
    try:
        number = int(port)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} has no port number after its colon") from None
    if not 0 <= number <= 65535:
        raise argparse.ArgumentTypeError(f"port {number} is not 0 to 65535")
    return host.strip("[]"), number


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wlxlf", description="wl-xlivefeed: each task's live analyses during a session, read-only.")
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser(
        "run", help="read the rig's trial stream, run each task's live blocks, and serve the views read-only",
        description="Read the rig's trial stream as a listed reader, run each task's live blocks with "
        "wl-xgameover's code on the lines seen, and serve GET /health, GET /views and the views' figures, "
        "read-only, behind a bearer token. It sends nothing to the rig.")
    run.add_argument("--stream", required=True, metavar="ENDPOINT",
                     help="the rig's trial stream, a tcp:// endpoint (its --trial-stream)")
    run.add_argument("--stream-key", required=True, type=Path, metavar="PATH",
                     help="this reader's key file, made on the rig by `wlx trial-stream-key reader`; only a "
                     "reader the rig's key lists can read the stream")
    run.add_argument("--xtasks", required=True, type=Path, metavar="DIR",
                     help="the wl-xtasks checkout whose tasks/<task>/analysis.toml say which blocks run live")
    run.add_argument("--http", required=True, type=_address, metavar="HOST:PORT",
                     help="where the views are served, read-only (GET and HEAD only); port 0 picks a free one, "
                     "which the started line names. Plain HTTP, the token too: an address on the lab's own "
                     "network only")
    run.add_argument("--token-file", required=True, type=Path, metavar="PATH",
                     help="the bearer token every request must carry, read once at the start; it is never "
                     "printed, logged or put in a view. Keep it outside any git checkout")
    run.add_argument("--queue", type=_whole(1), default=DEFAULTS["queue"], metavar="N",
                     help="lines held between the stream's thread and the analysis; a line with no room is "
                     f"dropped and said, never waited for. {DEFAULTS['queue']} {_UNMEASURED}")
    run.add_argument("--rcvhwm", type=_whole(0), default=DEFAULTS["rcvhwm"], metavar="N",
                     help=f"ZeroMQ's receive high-water mark on the stream (0: no limit). {DEFAULTS['rcvhwm']} "
                     f"{_UNMEASURED}")
    run.add_argument("--every-trials", type=_whole(1), default=DEFAULTS["every_trials"], metavar="N",
                     help="a refresh runs a task's live blocks again only once N of its lines have "
                     "arrived since they last ran (a session's end runs them on any). "
                     f"{DEFAULTS['every_trials']} {_UNMEASURED}")
    run.add_argument("--refresh", type=_seconds, default=DEFAULTS["refresh"], metavar="S",
                     help="the least seconds between two runs of the live blocks, on this PC's clock; a line "
                     "only counts and is kept in between. wl.works pulls the views no oftener than every 5 s. "
                     f"{DEFAULTS['refresh']:g} {_UNMEASURED}")
    run.add_argument("--sessions", type=_whole(1), default=DEFAULTS["sessions"], metavar="N",
                     help="how many sessions' state is kept, the most recent; an older one's is forgotten. "
                     f"{DEFAULTS['sessions']} {_UNMEASURED}")
    run.add_argument("--quiet-after", type=_seconds, default=DEFAULTS["quiet_after"], metavar="S",
                     help="seconds without a line, on this PC's clock, after which it is not receiving: "
                     "GET /health is then degraded and names no session. "
                     f"{DEFAULTS['quiet_after']:g} {_UNMEASURED}")

    check = commands.add_parser(
        "check", help="check 10 of the integration gate: a task's live blocks on its simulated sessions",
        description="Check 10 of the integration gate: the task's declaration marks at least one live block; "
        "its live blocks run on each simulated session replayed through the rig's own framing and on one "
        "streamed over loopback, none failing; and they equal wl-xgameover's where the inputs are the same. One "
        "line; exit 0 on a pass, 1 on a fail.")
    check.add_argument("task", metavar="TASK", help="the task's declared name, as tasks/TASK/analysis.toml")
    check.add_argument("--xtasks", required=True, type=Path, metavar="DIR",
                       help="the wl-xtasks checkout holding tasks/TASK/analysis.toml")
    check.add_argument("--xcon", required=True, type=Path, metavar="DIR",
                       help="the wl-xcon checkout whose trial stream frames the lines")
    check.add_argument("--sessions", required=True, nargs="+", type=Path, metavar="DIR",
                       help="the simulated session folders, each the folder holding xcon/")

    schemas = commands.add_parser("schemas", help="the views' JSON Schema")
    schema_commands = schemas.add_subparsers(dest="schemas_command", required=True)
    export = schema_commands.add_parser("export", help=f"write {_views.SCHEMA_FILE} into DIR")
    export.add_argument("directory", type=Path, metavar="DIR")
    return parser


def _commit(root: Path) -> str | None:
    """The commit checked out at `root`, or None where git cannot say."""
    try:
        done = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "HEAD"], capture_output=True,
                              text=True, check=False)
    except OSError:
        return None
    text = done.stdout.strip()
    return text if done.returncode == 0 and text else None


class _Live:
    """The analysis: the tracker, the live runner, and the views they make, swapped in whole."""

    def __init__(self, *, endpoint: str, xtasks: Path, every_trials: int, sessions: int, quiet_after: float,
                 refresh: float = REFRESH_S, clock=time.monotonic) -> None:
        import wl_xgameover

        self.tracker = Tracker(sessions=sessions)
        self.runner = LiveRunner(xtasks, every_trials=every_trials, tracker=self.tracker, sessions=sessions,
                                 refresh_s=refresh, clock=clock)
        self._info = RunnerInfo(wl_xlivefeed_version=__version__, wl_xgameover_version=wl_xgameover.__version__,
                                xtasks_commit=_commit(xtasks))
        self._endpoint, self._quiet, self._clock = endpoint, quiet_after, clock
        self._envelope = None
        self._fell_behind = 0
        self._published: tuple[Views, float | None] = (self._build(), None)

    def take(self, item, fell_behind: int) -> None:
        """One item from the subscriber (or None), through the tracker and the runner; a refresh
        when one is due, and a session's last when the stream has gone quiet since its last line;
        the views rebuilt when anything arrived or blocks ran."""
        if isinstance(item, Frame):
            self._envelope = item.envelope
        accepted = self.tracker.take(item, fell_behind)
        if accepted is not None:
            self.runner.add(accepted)
        ran = self.runner.refresh()
        last = self.tracker.last_received_s
        if last is not None and self._clock() - last > self._quiet:
            ran = self.runner.finish() or ran  # nothing to run once run: a quiet stream adds no line
        if ran or item is not None or fell_behind != self._fell_behind:
            self._fell_behind = fell_behind
            self._published = (self._build(), self.tracker.last_received_s)

    def _build(self) -> Views:
        info, tasks = self.runner.snapshot()
        said = list(self.tracker.labels(info.id)) if info is not None else []
        said += self.tracker.labels(None)
        envelope = self._envelope
        state = StreamState(endpoint=self._endpoint, receiving=False,
                            publisher=None if envelope is None else envelope.publisher,
                            stream_schema=None if envelope is None else envelope.schema,
                            lines=self.tracker.lines)
        return Views(runner=self._info, stream=state, session=info, labels=said, tasks=tasks)

    def views(self) -> Views:
        """The current views, with the last line's age read now (on the HTTP threads)."""
        built, last = self._published
        age = None if last is None else max(0.0, self._clock() - last)
        stream_ = built.stream.model_copy(update={
            "last_line_age_s": age, "receiving": age is not None and age <= self._quiet})
        return built.model_copy(update={"stream": stream_})

    def render(self, task: str, block: str, name: str):
        """`httpd.Render`: the figure's key and how to make its PNG, by wl-xgameover's own renderer."""
        found = self.runner.figure(task, block, name)
        if found is None:
            return None
        key, figure = found

        def make() -> bytes:
            from wl_xgameover.figures import render_png  # here: only a figure asked for loads matplotlib

            return render_png(figure.figure)

        return key, make


def _refused(text: str) -> int:
    print(f"wlxlf run: refused: {text}", file=sys.stderr, flush=True)
    return 1


def _run(args: argparse.Namespace) -> int:
    xtasks = args.xtasks.expanduser().resolve()
    if not xtasks.joinpath("tasks").is_dir():
        return _refused(f"--xtasks {args.xtasks} holds no tasks folder: it is not a wl-xtasks checkout")
    try:
        token = read_token(args.token_file)
    except TokenRefused as refused:
        return _refused(str(refused))
    try:
        key = stream.read_reader_key(args.stream_key)
    except stream.KeyRefused as refused:
        return _refused(str(refused))
    try:
        subscriber = stream.Subscriber(args.stream, key=key, rcvhwm=args.rcvhwm, queue=args.queue)
    except ValueError as refused:
        return _refused(str(refused))
    live = _Live(endpoint=args.stream, xtasks=xtasks, every_trials=args.every_trials, sessions=args.sessions,
                 quiet_after=args.quiet_after, refresh=args.refresh)
    host, port = args.http
    try:
        server = httpd.serve(live.views, host=host, port=port, token=token, render=live.render)
    except OSError as error:
        return _refused(f"--http {host}:{port} cannot be bound: {error.strerror or type(error).__name__}")
    stop = threading.Event()
    previous = signal.signal(signal.SIGTERM, lambda *_: stop.set())
    try:
        try:
            subscriber.start()
        except RuntimeError as error:
            return _refused(str(error))
        print(f"wlxlf run: serving the live views read-only at {server.url} (GET /health, GET /views and its "
              f"figures, behind the token in {args.token_file}); reading the trial stream at {args.stream} as "
              f"the reader in {args.stream_key}", flush=True)
        try:
            while not stop.is_set():
                live.take(subscriber.get(WAKE_S), subscriber.fell_behind)
        except KeyboardInterrupt:
            pass
    finally:
        signal.signal(signal.SIGTERM, previous)
        server.close()
        subscriber.close()
    print("wlxlf run: stopped", flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "schemas":
        print(_views.export_schema(args.directory))
        return 0
    if args.command == "check":
        line = gate.check_live(args.task, xtasks_root=args.xtasks.expanduser().resolve(),
                               xcon_root=args.xcon.expanduser().resolve(), sessions=args.sessions)
        print(line, flush=True)
        return 0 if line.passed else 1
    return _run(args)


if __name__ == "__main__":
    raise SystemExit(main())
