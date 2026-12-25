"""The SUB end of the rig's trial stream: a reader's key, the framing read, and a subscriber on a
thread of its own (the plan's Task 4).

**What arrives** (wl-xcon's `wl_xcon/trialstream.py`, the plan's Call 2). Each trial's
`trials.jsonl` line, as one two-part ZeroMQ message: part 0 the envelope, compact JSON with the
seven keys `schema`, `publisher`, `seq`, `session`, `task`, `run` and `demo`; part 1 the line's
UTF-8 bytes. `parse` reads part 0 and keeps part 1 as bytes; the line is decoded by the tracker
(`tracker.Tracker.see`), which labels a line it cannot read. A message `parse` cannot read is a
`Label` saying why (`unreadable`), or, for an envelope of a stream schema other than `SCHEMA`,
which one (`stream_schema`): the envelope's other keys are then not read at all, since another
schema may name them otherwise. A publisher's schema is a constant of the rig's code, fixed for
its life, so every message of that publisher is refused alike. Unknown envelope keys are ignored.

**Who may read it: a reader the rig lists** (the PI, 2026-12-06, "Require a key"; separate keys,
the controller's ruling on wl-xcon's Task 2). A reader holds its own CURVE keypair and the rig's
public key, in a key file wl-xcon's `wlx trial-stream-key reader` makes on the rig and that is
copied to the live PC, as the sync box's token is copied to the rig. **The file is read here, not
through wl-xcon's `read_reader_key`**: wl-xcon is a checkout the tests read, never a dependency
of the live PC (the plan's Global Constraints: pyzmq, and wl-xgameover from Task 5). So
`read_reader_key` and `keyed` read and use the same file the same way, refuse what wl-xcon's
refuses, and `tests/test_stream_contract.py` holds the two to each other on files wl-xcon makes.

**The subscriber** (the design's "Threads on the live PC"). `Subscriber` owns its SUB socket on a
thread of its own and puts each message, with the clock's reading at its receipt, on a queue of
`queue` items. **It never blocks on the analysis**: a message with no room on the queue is
dropped and counted (`fell_behind`), and the thread goes on reading the socket. `get` takes the
next item off the queue and parses it on the caller's thread. A line dropped here leaves a gap in
`seq` that is this PC's own, never the network's, so the analysis hands the tracker `fell_behind`
with each item (`tracker.Tracker.take`), which says it as such.

**ZeroMQ's behavior relied on** (libzmq.readthedocs.io, pages updated 2026-07-26, read
2026-12-06). zmq_setsockopt(3), `ZMQ_RCVHWM`: "a hard limit on the maximum number of outstanding
messages 0MQ shall queue in memory for any single peer"; "A value of zero means no limit"; and at
the limit the action depends on the socket type (zmq_socket(3): a PUB drops for that peer, never
blocks, as wl-xcon's module quotes). zmq_ctx_term(3): "Any blocking operations currently in
progress on sockets open within 'context' shall return immediately" with `ETERM`, and the call
blocks until "All sockets open within 'context' have been closed". That is how `close` wakes and
ends the thread, with no timeout of its own to choose (`tests/test_stream.py`,
`test_close_ends_the_thread`). A connect returns before any peer is reached, and a reader the rig
does not admit fails CURVE's handshake and reads nothing (`tests/test_stream.py` and
`tests/test_stream_contract.py` show both; the reasons are wl-xcon's module's to cite).
"""

from __future__ import annotations

import json
import queue as _queue
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from wl_xlivefeed import labels
from wl_xlivefeed.labels import Label

#: The stream schema this runner reads: wl-xcon's `trialstream.SCHEMA` (the plan's Call 1).
SCHEMA = 1


@dataclass(frozen=True)
class Envelope:
    """Part 0 of one line's message, read: its schema, the publisher (fixed for one rig stream's
    life), `seq` (from 0, rising by one for every line offered, sent or not), the record
    folder's session id, the task, the run, and whether the session is a demo."""

    schema: int
    publisher: str
    seq: int
    session: str
    task: str
    run: int
    demo: bool


@dataclass(frozen=True)
class Frame:
    """One line's message, its envelope read and its line kept as the rig sent it (the
    record's bytes without their `\\n`), with the live PC's monotonic clock at its receipt."""

    envelope: Envelope
    line: bytes
    received_s: float


def _whole(value: object, least: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= least


def _text(value: object) -> bool:
    return isinstance(value, str) and value != ""


#: The envelope's keys after `schema`, each with its check and what the check asks.
_KEYS = (
    ("publisher", _text, "text"),
    ("seq", lambda v: _whole(v, 0), "a whole number, 0 or more"),
    ("session", _text, "text"),
    ("task", _text, "text"),
    ("run", lambda v: _whole(v, 0), "a whole number, 0 or more"),
    ("demo", lambda v: isinstance(v, bool), "true or false"),
)


def read_json(raw: bytes) -> object:
    """`raw` as JSON. Beside what `json.loads` raises, a `UnicodeEncodeError` for text holding half a
    character (one `\\ud800` to `\\udfff` without its other half): JSON can write it, UTF-8 cannot, so no view
    naming it could be served."""
    value = json.loads(raw.decode("utf-8"))
    if b"\\ud" in raw.lower():
        json.dumps(value, ensure_ascii=False).encode("utf-8")
    return value


def parse(parts: list[bytes], received_s: float) -> Frame | Label:
    """One message off the socket, received at `received_s`: a `Frame`, or a `Label` saying why
    it is not one (`unreadable`), or that its stream schema is not one read here
    (`stream_schema`). Part 1 is kept as bytes, unread."""
    if len(parts) != 2:
        return labels.unreadable(
            f"a message of {len(parts)} part{'' if len(parts) == 1 else 's'}, where a line is 2 "
            f"(its envelope, the line)")
    head, line = parts
    try:
        envelope = read_json(bytes(head))
    except UnicodeEncodeError:
        return labels.unreadable("an envelope holding half a character")
    except ValueError:
        return labels.unreadable("an envelope that is not JSON")
    except RecursionError:
        return labels.unreadable("an envelope nested too deep to read")
    if not isinstance(envelope, dict):
        return labels.unreadable("an envelope that is not a JSON object")
    if "schema" not in envelope:
        return labels.unreadable("an envelope with no schema")
    schema = envelope["schema"]
    if not _whole(schema, 0):
        return labels.unreadable("an envelope whose schema is not a whole number")
    if schema != SCHEMA:
        return labels.stream_schema(schema, envelope.get("publisher"), SCHEMA)
    for key, check, asked in _KEYS:
        if key not in envelope:
            return labels.unreadable(f"an envelope with no {key}")
        if not check(envelope[key]):
            return labels.unreadable(f"an envelope whose {key} is not {asked}")
    return Frame(
        envelope=Envelope(schema=schema, **{key: envelope[key] for key, _, _ in _KEYS}),
        line=bytes(line), received_s=received_s)


# --- The reader's key ----------------------------------------------------------------------


class KeyRefused(Exception):
    """A reader's key file cannot be used: a sentence naming the file, never its contents."""


@dataclass(frozen=True)
class ReaderKey:
    """A reader's key: its own CURVE keypair and the rig's public key, each Z85 text (40
    bytes), as wl-xcon's `trialstream.ReaderKey`. The secret never appears in its `repr`."""

    public: bytes
    secret: bytes = field(repr=False)
    rig: bytes


#: The characters of Z85, the text form of a CURVE key (ZeroMQ RFC 32).
_Z85 = frozenset(
    "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ.-:+=^!/*?&<>()[]{}@%$#"
)

_READER = "the trial stream's reader key file"


def _is_z85_key(value: str) -> bool:
    return len(value) == 40 and set(value) <= _Z85


def _sections(text: str) -> dict[str, list[tuple[str, str]]]:
    """A key file read as ZeroMQ's certificate text (ZPL, ZeroMQ RFC 4, as far as these files
    use it), as wl-xcon's `trialstream._Parsed` reads it: an unindented line opens a section, an
    indented `name = "value"` belongs to the section above it, and a `#` line is a comment. Each
    section's pairs in the file's order."""
    sections: dict[str, list[tuple[str, str]]] = {}
    current: str | None = None
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        name, equals, value = stripped.partition("=")
        if raw[:1] not in (" ", "\t"):
            # A section, or a property at the root, which no key file uses.
            current = None if equals else stripped
            if current is not None:
                sections.setdefault(current, [])
            continue
        if current is not None and equals:
            sections[current].append((name.strip(), value.strip().strip("'\"")))
    return sections


def _first(sections: dict, section: str, name: str) -> str | None:
    for key, value in sections.get(section, ()):
        if key == name:
            return value
    return None


def _checkout_containing(path: Path) -> Path | None:
    """The nearest of `path` and its parents with a `.git` entry, a file or a folder (a
    worktree's `.git` is a file)."""
    for candidate in (path, *path.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def read_reader_key(path: Path | str) -> ReaderKey:
    """A reader's key, read from its file now. Refused, naming the file and never its contents,
    as wl-xcon's `trialstream.read_reader_key` refuses: inside a git checkout, missing, a
    folder, unreadable, not ASCII text, the rig's own key (it lists readers), without a secret or
    a public key, a half that is no CURVE key, two halves that are not one keypair, no rig named,
    or a rig key that is no CURVE key."""
    import zmq

    where = f"{_READER} {path}"
    resolved = Path(path).expanduser().resolve()
    checkout = _checkout_containing(resolved)
    if checkout is not None:
        raise KeyRefused(
            f"{where} is inside a git checkout ({checkout}), one `git add` from being "
            f"published; keep it outside any checkout, as the sync box's token is kept")
    try:
        raw = resolved.read_bytes()
    except FileNotFoundError:
        raise KeyRefused(f"{where} does not exist") from None
    except IsADirectoryError:
        raise KeyRefused(f"{where} is a folder, not a file") from None
    except PermissionError:
        raise KeyRefused(f"{where} cannot be read (permission denied)") from None
    except OSError as error:
        raise KeyRefused(f"{where} cannot be read ({type(error).__name__})") from None
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        raise KeyRefused(f"{where} is not a key file: it is not ASCII text") from None
    sections = _sections(text)
    if "readers" in sections:
        raise KeyRefused(
            f"{where} is the rig's key (it lists readers), not a reader's; the rig's key never "
            f"leaves the rig")
    secret = _first(sections, "curve", "secret-key")
    public = _first(sections, "curve", "public-key")
    if secret is None:
        raise KeyRefused(
            f"{where} holds no secret key: a key file is the whole certificate, its secret half "
            f"with its public one")
    if public is None:
        raise KeyRefused(f"{where} holds no public key beside its secret one")
    for half, value in (("public-key", public), ("secret-key", secret)):
        if not _is_z85_key(value):
            raise KeyRefused(f"{where}'s {half} is not a CURVE key (40 characters of Z85)")
    try:
        derived = zmq.curve_public(secret.encode("ascii"))
    except (zmq.ZMQError, ValueError, TypeError):
        derived = None
    if derived != public.encode("ascii"):
        raise KeyRefused(f"{where}'s public and secret keys do not belong together")
    rig = _first(sections, "stream", "rig-public-key")
    if rig is None:
        raise KeyRefused(f"{where} names no rig to read: a reader's key is made on the rig with "
                         f"`wlx trial-stream-key reader`, which writes the rig's public key in it")
    if not _is_z85_key(rig):
        raise KeyRefused(f"{where}'s rig-public-key is not a CURVE key (40 characters of Z85)")
    return ReaderKey(public=public.encode("ascii"), secret=secret.encode("ascii"),
                     rig=rig.encode("ascii"))


def keyed(socket, key: ReaderKey) -> None:
    """Make `socket` (a SUB, before it connects) a CURVE client holding `key`: the rig's public
    key as the server's, and the reader's own keypair, as wl-xcon's `trialstream.keyed` does."""
    socket.curve_serverkey = key.rig
    socket.curve_publickey = key.public
    socket.curve_secretkey = key.secret


# --- The subscriber ------------------------------------------------------------------------


class Subscriber:
    """The trial stream's SUB socket, connected to `endpoint` (TCP, where CURVE applies) with
    the reader's `key` and receive high-water mark `rcvhwm` (0: no limit), on a thread of its
    own that puts each message on a queue of `queue` items. `fell_behind` counts the messages
    the queue had no room for. `clock` stamps each message as it is taken off the socket.
    Construction opens nothing; `start` opens and connects; `close` ends it."""

    def __init__(self, endpoint: str, *, key: ReaderKey, rcvhwm: int, queue: int,
                 clock=time.monotonic) -> None:
        if not isinstance(endpoint, str) or not endpoint.startswith("tcp://"):
            raise ValueError(
                f"the trial stream is read at a tcp:// endpoint, not {endpoint!r}: its key is "
                f"CURVE, which ZeroMQ applies on the TCP transport")
        if not _whole(rcvhwm, 0):
            raise ValueError(f"rcvhwm is a whole number of messages, 0 or more (0: no limit), "
                             f"not {rcvhwm!r}")
        if not _whole(queue, 1):
            raise ValueError(f"queue is a whole number of messages, 1 or more, not {queue!r}")
        if not isinstance(key, ReaderKey):
            raise TypeError("the subscriber needs a reader's key (stream.read_reader_key)")
        self.endpoint, self._key, self._rcvhwm, self._clock = endpoint, key, rcvhwm, clock
        self._queue: _queue.Queue = _queue.Queue(maxsize=queue)
        #: Messages the queue had no room for, counted by the thread alone.
        self.fell_behind = 0
        self._context = None
        self._socket = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Open the socket, set it and connect it, here, so whatever stops it is raised here;
        then hand it to the subscriber's own thread, which alone uses it from then on (a socket
        may move between threads behind a full memory barrier, which starting a thread is)."""
        if self._thread is not None:
            raise RuntimeError("a subscriber is started once")
        import zmq

        self._context = zmq.Context()
        try:
            sub = self._socket = self._context.socket(zmq.SUB)
            sub.setsockopt(zmq.LINGER, 0)
            sub.setsockopt(zmq.RCVHWM, self._rcvhwm)
            keyed(sub, self._key)
            sub.setsockopt(zmq.SUBSCRIBE, b"")
            sub.connect(self.endpoint)
        except zmq.ZMQError as error:
            self.close()
            raise RuntimeError(f"the trial stream's subscriber could not start: {error}") from None
        self._thread = threading.Thread(target=self._read, args=(sub,),
                                        name="wlxlf-trial-stream", daemon=True)
        self._thread.start()

    def _read(self, sub) -> None:
        """The thread: take each message off `sub` and queue it, or count it fallen behind. It
        ends when `close` terminates the context, which fails the receive it waits in, and
        closes the socket as it ends."""
        import zmq

        put, clock = self._queue.put_nowait, self._clock
        try:
            while True:
                parts = sub.recv_multipart()
                try:
                    put((parts, clock()))
                except _queue.Full:
                    self.fell_behind += 1
        except zmq.ZMQError:
            return
        finally:
            sub.close(linger=0)

    def get(self, timeout: float) -> Frame | Label | None:
        """The next message, parsed (`parse`), waiting at most `timeout` seconds; `None` when
        none came."""
        try:
            parts, received_s = self._queue.get(timeout=timeout)
        except _queue.Empty:
            return None
        return parse(parts, received_s)

    def close(self) -> None:
        """End the thread and release the socket and the context. A thread that has already
        ended leaves its socket to be closed here, since nothing else uses it then; a live one
        closes its own when the termination wakes it. A second call does nothing."""
        if self._socket is not None and not self._socket.closed and (
                self._thread is None or not self._thread.is_alive()):
            self._socket.close(linger=0)
        if self._context is not None and not self._context.closed:
            self._context.term()
        if self._thread is not None:
            self._thread.join()
