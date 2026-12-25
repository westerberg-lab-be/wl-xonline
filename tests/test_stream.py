"""The subscriber (`wl_xlivefeed/stream.py`): the SUB end of the rig's trial stream, holding a
reader's key, on a thread of its own that never blocks on the analysis.

These tests need no wl-xcon checkout: the publisher is a CURVE PUB made here, and a reader's key
file is written here in the form wl-xcon's `make_reader_key` writes. That the two agree is
`tests/test_stream_contract.py`'s, against the rig's own code.
"""

from __future__ import annotations

import json
import subprocess
import threading
import time
from pathlib import Path

import pytest

zmq = pytest.importorskip("zmq")

from wl_xlivefeed import stream  # noqa: E402
from wl_xlivefeed.labels import Label  # noqa: E402
from wl_xlivefeed.stream import (  # noqa: E402
    Frame,
    KeyRefused,
    ReaderKey,
    Subscriber,
    keyed,
    read_reader_key,
)

LOOPBACK = "tcp://127.0.0.1:0"


def _certificate(public: bytes, secret: bytes, rig: bytes | None) -> str:
    """A reader's key file as wl-xcon's `make_reader_key` writes one (its `_certificate` and
    the `stream` section after it)."""
    text = (f"#   a reader's key\n\nmetadata\ncurve\n    public-key = \"{public.decode()}\"\n"
            f"    secret-key = \"{secret.decode()}\"\n")
    if rig is not None:
        text += f"stream\n    rig-public-key = \"{rig.decode()}\"\n"
    return text


class _Rig:
    """A CURVE server PUB bound on loopback, and a reader's key file for it."""

    def __init__(self, folder: Path) -> None:
        self.public, self.secret = zmq.curve_keypair()
        reader_public, reader_secret = zmq.curve_keypair()
        self.key_file = folder / "live-pc.key"
        self.key_file.write_text(_certificate(reader_public, reader_secret, self.public))
        self.context = zmq.Context()
        self.pub = self.context.socket(zmq.PUB)
        self.pub.setsockopt(zmq.LINGER, 0)
        self.pub.setsockopt(zmq.CURVE_SERVER, 1)
        self.pub.setsockopt(zmq.CURVE_SECRETKEY, self.secret)
        self.pub.bind(LOOPBACK)
        self.endpoint = self.pub.getsockopt_string(zmq.LAST_ENDPOINT)

    def send(self, seq: int) -> None:
        envelope = {"schema": 1, "publisher": "a1b2c3d4e5f60718", "seq": seq,
                    "session": "2027-01-14_01", "task": "t", "run": 0, "demo": False}
        self.pub.send_multipart([json.dumps(envelope, sort_keys=True).encode(),
                                 json.dumps({"trial_number": seq + 1}).encode()])

    def close(self) -> None:
        self.pub.close(linger=0)
        self.context.term()


@pytest.fixture
def rig(tmp_path):
    made = _Rig(tmp_path)
    yield made
    made.close()


@pytest.fixture
def subscribers():
    """Make subscribers that are closed at teardown, whatever the test did."""
    made: list[Subscriber] = []

    def make(*args, **kwargs) -> Subscriber:
        sub = Subscriber(*args, **kwargs)
        made.append(sub)
        return sub

    yield make
    for sub in made:
        sub.close()


def _joined(rig: _Rig, sub: Subscriber, *, within: float = 10.0) -> None:
    """Probe until `sub` has a probe, so nothing published after this is lost to a subscription
    still in flight (ZeroMQ's slow joiner); every probe is read away. One probe is in flight at
    a time, so none overflows the subscriber's queue."""
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        rig.pub.send_multipart([b"probe", b""])
        if sub.get(0.02) is not None:
            break
    else:
        raise AssertionError(f"no probe reached the subscriber within {within:g} s")
    while (read := sub.get(0.1)) is not None:
        assert isinstance(read, Label) and read.kind == "unreadable"


# --- The queue ---------------------------------------------------------------------------------


def test_the_subscriber_never_blocks_on_a_full_queue(rig, subscribers):
    """`queue=2`, 50 lines published and never drained: the thread takes all 50 off the socket,
    keeps the first two and counts the other 48 as fallen behind."""
    sub = subscribers(rig.endpoint, key=read_reader_key(rig.key_file), rcvhwm=1000, queue=2)
    sub.start()
    _joined(rig, sub)
    assert sub.fell_behind == 0
    for seq in range(50):
        rig.send(seq)
    deadline = time.monotonic() + 10
    while sub.fell_behind < 48 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert sub.fell_behind == 48
    first, second = sub.get(1.0), sub.get(1.0)
    assert isinstance(first, Frame) and isinstance(second, Frame)
    assert (first.envelope.seq, second.envelope.seq) == (0, 1)
    assert sub.get(0.05) is None
    assert sub.fell_behind == 48


def test_each_frame_carries_the_clocks_reading_at_receipt(rig, subscribers):
    sub = subscribers(rig.endpoint, key=read_reader_key(rig.key_file), rcvhwm=1000, queue=100,
                      clock=lambda: 1234.5)
    sub.start()
    _joined(rig, sub)
    rig.send(7)
    read = sub.get(5.0)
    assert isinstance(read, Frame)
    assert (read.envelope.seq, read.received_s, read.line) == (7, 1234.5, b'{"trial_number": 8}')


def test_get_waits_no_longer_than_its_timeout(rig, subscribers):
    sub = subscribers(rig.endpoint, key=read_reader_key(rig.key_file), rcvhwm=1000, queue=4)
    sub.start()
    began = time.monotonic()
    assert sub.get(0.2) is None
    assert 0.15 <= time.monotonic() - began < 2.0


def test_a_reader_whose_key_names_another_rig_receives_nothing(rig, tmp_path, subscribers):
    """CURVE: a reader holding another rig's public key fails the handshake and reads nothing,
    while the reader holding this rig's reads the line."""
    other_rig, _ = zmq.curve_keypair()
    public, secret = zmq.curve_keypair()
    (tmp_path / "other.key").write_text(_certificate(public, secret, other_rig))
    right = subscribers(rig.endpoint, key=read_reader_key(rig.key_file), rcvhwm=1000, queue=100)
    wrong = subscribers(rig.endpoint, key=read_reader_key(tmp_path / "other.key"), rcvhwm=1000,
                        queue=100)
    right.start()
    wrong.start()
    _joined(rig, right)
    for seq in range(5):
        rig.send(seq)
    assert isinstance(right.get(5.0), Frame)
    assert wrong.get(0.5) is None


# --- Its thread --------------------------------------------------------------------------------


def test_close_ends_the_thread(rig, subscribers):
    sub = subscribers(rig.endpoint, key=read_reader_key(rig.key_file), rcvhwm=1000, queue=4)
    sub.start()
    thread = sub._thread
    assert thread.is_alive()
    began = time.monotonic()
    sub.close()
    thread.join(timeout=2.0)
    assert not thread.is_alive()
    assert time.monotonic() - began < 2.0
    sub.close()  # a second close does nothing


def test_a_subscriber_never_started_closes(rig):
    sub = Subscriber(rig.endpoint, key=read_reader_key(rig.key_file), rcvhwm=1000, queue=4)
    sub.close()


def test_a_subscriber_starts_once(rig, subscribers):
    sub = subscribers(rig.endpoint, key=read_reader_key(rig.key_file), rcvhwm=1000, queue=4)
    sub.start()
    with pytest.raises(RuntimeError, match="once"):
        sub.start()


@pytest.mark.parametrize("endpoint, kwargs, message", [
    ("ipc:///tmp/x", {}, "tcp://"),
    (None, {}, "tcp://"),
    (LOOPBACK, {"queue": 0}, "queue"),
    (LOOPBACK, {"queue": True}, "queue"),
    (LOOPBACK, {"queue": 2.0}, "queue"),
    (LOOPBACK, {"rcvhwm": -1}, "rcvhwm"),
    (LOOPBACK, {"rcvhwm": "1000"}, "rcvhwm"),
    (LOOPBACK, {"rcvhwm": False}, "rcvhwm"),
])
def test_a_subscriber_refuses_what_it_cannot_use(rig, endpoint, kwargs, message):
    settings = {"rcvhwm": 1000, "queue": 4, **kwargs}
    with pytest.raises(ValueError, match=message):
        Subscriber(endpoint, key=read_reader_key(rig.key_file), **settings)


def test_a_subscriber_needs_a_readers_key(rig):
    with pytest.raises(TypeError, match="reader's key"):
        Subscriber(rig.endpoint, key=str(rig.key_file), rcvhwm=1000, queue=4)


def test_an_rcvhwm_of_zero_is_no_limit_and_is_set(rig, subscribers):
    sub = subscribers(rig.endpoint, key=read_reader_key(rig.key_file), rcvhwm=0, queue=4)
    sub.start()
    _joined(rig, sub)
    rig.send(0)
    assert isinstance(sub.get(5.0), Frame)


def test_the_socket_is_set_as_given(rig, subscribers, monkeypatch):
    """The SUB is made with the reader's key, the high-water mark given and no linger, and
    connected to the endpoint: read off the socket as it connects. (libzmq gives no CURVE key
    back through `getsockopt`, so the key is seen handed to `keyed`.)"""
    seen = {}
    real_connect, real_keyed = zmq.Socket.connect, stream.keyed

    def connect(self, endpoint):
        seen.update(rcvhwm=self.getsockopt(zmq.RCVHWM), linger=self.getsockopt(zmq.LINGER),
                    endpoint=endpoint)
        return real_connect(self, endpoint)

    def keyed(socket, key):
        seen["keyed"] = key
        return real_keyed(socket, key)

    monkeypatch.setattr(zmq.Socket, "connect", connect)
    monkeypatch.setattr(stream, "keyed", keyed)
    key = read_reader_key(rig.key_file)
    sub = subscribers(rig.endpoint, key=key, rcvhwm=17, queue=4)
    sub.start()
    assert seen["rcvhwm"] == 17 and seen["linger"] == 0
    assert seen["keyed"] is key
    assert seen["endpoint"] == rig.endpoint


def test_a_subscriber_that_cannot_connect_says_so_and_leaves_nothing_open(rig):
    sub = Subscriber("tcp://127.0.0.1:notaport", key=read_reader_key(rig.key_file), rcvhwm=10,
                     queue=2)
    with pytest.raises(RuntimeError, match="could not start"):
        sub.start()
    assert sub._context.closed and sub._socket.closed and sub._thread is None
    sub.close()


def test_the_messages_are_read_on_the_subscribers_own_thread(rig, subscribers, monkeypatch):
    threads = set()
    real = zmq.Socket.recv_multipart

    def recv_multipart(self, *args, **kwargs):
        threads.add(threading.current_thread().name)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(zmq.Socket, "recv_multipart", recv_multipart)
    sub = subscribers(rig.endpoint, key=read_reader_key(rig.key_file), rcvhwm=10, queue=4)
    sub.start()
    _joined(rig, sub)
    assert threads == {"wlxlf-trial-stream"}


# --- The reader's key ------------------------------------------------------------------------


def _key(folder: Path, text: str | bytes, name: str = "live-pc.key") -> Path:
    path = folder / name
    path.write_bytes(text if isinstance(text, bytes) else text.encode())
    return path


def test_a_readers_key_is_read(tmp_path):
    rig, _ = zmq.curve_keypair()
    public, secret = zmq.curve_keypair()
    key = read_reader_key(_key(tmp_path, _certificate(public, secret, rig)))
    assert key == ReaderKey(public=public, secret=secret, rig=rig)
    assert secret.decode() not in repr(key)


class _Socket:
    """Records what is set on it, as a socket's CURVE options are set."""

    def __init__(self) -> None:
        self.__dict__["set"] = {}

    def __setattr__(self, name, value):
        self.set[name] = value


def test_keyed_makes_the_socket_a_curve_client_of_the_rig(tmp_path):
    rig, _ = zmq.curve_keypair()
    public, secret = zmq.curve_keypair()
    key = read_reader_key(_key(tmp_path, _certificate(public, secret, rig)))
    socket = _Socket()
    keyed(socket, key)
    assert socket.set == {"curve_serverkey": rig, "curve_publickey": public,
                          "curve_secretkey": secret}


def _refused(path: Path, *words: str) -> None:
    with pytest.raises(KeyRefused) as refused:
        read_reader_key(path)
    said = str(refused.value)
    assert str(path) in said, said
    for word in words:
        assert word in said, said


def test_a_readers_key_is_refused_with_a_sentence_and_never_its_contents(tmp_path):
    rig, _ = zmq.curve_keypair()
    public, secret = zmq.curve_keypair()
    other_public, _ = zmq.curve_keypair()
    good = _certificate(public, secret, rig)
    cases = {
        "missing": (None, "does not exist"),
        "a folder": ("folder", "folder"),
        "not ASCII": (good.replace("a reader's key", "a reader’s key").encode(), "not ASCII"),
        "the rig's own": (good + "readers\n    live-pc = \"" + public.decode() + "\"\n",
                          "the rig's key"),
        "no secret": (good.replace("    secret-key", "#   secret-key"), "no secret key"),
        "no public": (good.replace("    public-key", "#   public-key"), "no public key"),
        "a public half not Z85": (good.replace(public.decode(), "~" * 40), "public-key",
                                  "not a CURVE key"),
        "a secret half too short": (good.replace(secret.decode(), secret.decode()[:39]),
                                    "secret-key", "not a CURVE key"),
        "halves of two keys": (good.replace(public.decode(), other_public.decode()),
                               "do not belong together"),
        "no rig": (_certificate(public, secret, None), "names no rig"),
        "a rig key not Z85": (good.replace(rig.decode(), rig.decode()[:30]), "rig-public-key",
                              "not a CURVE key"),
    }
    for name, (text, *words) in cases.items():
        folder = tmp_path / name.replace(" ", "-").replace("'", "")
        folder.mkdir()
        path = folder / "live-pc.key"
        if text == "folder":
            path.mkdir()
        elif text is not None:
            _key(folder, text)
        with pytest.raises(KeyRefused) as refused:
            read_reader_key(path)
        said = str(refused.value)
        assert str(path) in said, (name, said)
        assert secret.decode() not in said and public.decode() not in said, name
        for word in words:
            assert word in said, (name, said)


def test_a_readers_key_inside_a_git_checkout_is_refused(tmp_path):
    rig, _ = zmq.curve_keypair()
    public, secret = zmq.curve_keypair()
    subprocess.run(["git", "init", "-q", str(tmp_path / "repo")], check=True)
    inside = tmp_path / "repo" / "keys"
    inside.mkdir()
    path = _key(inside, _certificate(public, secret, rig))
    _refused(path, "inside a git checkout")
    # A worktree's `.git` is a file, and counts the same.
    (tmp_path / "tree").mkdir()
    (tmp_path / "tree" / ".git").write_text("gitdir: elsewhere\n")
    _refused(_key(tmp_path / "tree", _certificate(public, secret, rig)), "inside a git checkout")


def test_a_key_file_that_cannot_be_read_is_refused(tmp_path):
    rig, _ = zmq.curve_keypair()
    public, secret = zmq.curve_keypair()
    path = _key(tmp_path, _certificate(public, secret, rig))
    path.chmod(0)
    try:
        if path.stat().st_mode & 0o444 or _readable(path):
            pytest.skip("this user reads a file of mode 0 (root)")
        _refused(path, "cannot be read")
    finally:
        path.chmod(0o600)


def _readable(path: Path) -> bool:
    try:
        path.read_bytes()
    except PermissionError:
        return False
    return True
