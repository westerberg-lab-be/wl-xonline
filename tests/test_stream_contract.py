"""This package against the rig's own trial stream (wl-xcon's `wl_xcon/trialstream.py`): its key
files, its publisher, and a simulated session streamed as the rig streams one.

**Reading the reader's key, not importing it.** wl-xlivefeed reads a reader's key file itself
(`stream.read_reader_key`, `stream.keyed`) rather than importing wl-xcon's: wl-xcon is a checkout
the tests read, never a dependency of the live PC (the plan's Global Constraints list pyzmq alone,
and wl-xgameover from T5). So these tests pin the two readers against each other: every file wl-xcon
reads, this package reads the same, and every file wl-xcon refuses, this package refuses.

**Needs wl-xcon's trial stream** (the `trialstream` fixture). The session is wl-xcon's own pop-out search on its simulated eye, built by its tests' own helpers
(`tests/test_popout_search.py`), read from the checkout.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest

zmq = pytest.importorskip("zmq")

from wl_xlivefeed import stream  # noqa: E402
from wl_xlivefeed.labels import Label  # noqa: E402
from wl_xlivefeed.lines import is_dot, rig_rt_s  # noqa: E402
from wl_xlivefeed.stream import Frame, Subscriber  # noqa: E402
from wl_xlivefeed.tracker import Accepted, Tracker  # noqa: E402

LOOPBACK = "tcp://127.0.0.1:0"
TRIALS = 60
HOST = 1_700_000_000.0


def _keys(trialstream, folder: Path):
    """The rig's key file and one listed reader's, made by wl-xcon."""
    folder.mkdir(parents=True, exist_ok=True)
    trialstream.make_rig_key(folder / "rig.key")
    trialstream.make_reader_key(folder / "live-pc.key", rig=folder / "rig.key", name="live-pc")
    return folder / "rig.key", folder / "live-pc.key"


# --- The reader's key, pinned against wl-xcon's ---------------------------------------------


def test_a_readers_key_wl_xcon_makes_is_read_the_same_here(trialstream, tmp_path):
    rig_file, reader_file = _keys(trialstream, tmp_path / "keys")
    theirs = trialstream.read_reader_key(reader_file)
    ours = stream.read_reader_key(reader_file)
    assert (ours.public, ours.secret, ours.rig) == (theirs.public, theirs.secret, theirs.rig)
    assert ours.rig == trialstream.read_rig_key(rig_file).public


def test_what_wl_xcon_refuses_as_a_readers_key_is_refused_here(trialstream, tmp_path):
    """The rig's own file, and a reader's file broken in each way wl-xcon's reader refuses: both
    readers refuse each, and both read the file unbroken."""
    rig_file, reader_file = _keys(trialstream, tmp_path / "keys")
    good = reader_file.read_text()
    public = trialstream.read_reader_key(reader_file).public.decode()
    secret = trialstream.read_reader_key(reader_file).secret.decode()
    rig = trialstream.read_reader_key(reader_file).rig.decode()
    other_public = zmq.curve_keypair()[0].decode()
    broken = {
        "the rig's file": rig_file.read_text(),
        "not ASCII": good + "# é\n",
        "no secret": good.replace("    secret-key", "#   secret-key"),
        "no public": good.replace("    public-key", "#   public-key"),
        "a public half not Z85": good.replace(public, "~" * 40),
        "a secret half too short": good.replace(secret, secret[:39]),
        "halves of two keys": good.replace(public, other_public),
        "no rig": good.replace("    rig-public-key", "#   rig-public-key"),
        "a rig key not Z85": good.replace(rig, rig[:30]),
        "a readers section": good + "readers\n",
        "a rig key in the wrong section": good.replace("stream\n", "streams\n"),
    }
    for name, text in broken.items():
        path = tmp_path / name.replace(" ", "-").replace("'", "") / "live-pc.key"
        path.parent.mkdir()
        path.write_text(text, encoding="utf-8")
        with pytest.raises(trialstream.KeyRefused):
            trialstream.read_reader_key(path)
        with pytest.raises(stream.KeyRefused):
            stream.read_reader_key(path)
    for missing in (tmp_path / "none.key", tmp_path / "keys"):
        with pytest.raises(trialstream.KeyRefused):
            trialstream.read_reader_key(missing)
        with pytest.raises(stream.KeyRefused):
            stream.read_reader_key(missing)
    # Reformatted as ZPL allows (tabs, single quotes, comments between): both read it alike.
    loose = (good.replace("    ", "\t").replace('"', "'")
             .replace("stream\n", "# a comment\nstream\n"))
    (tmp_path / "loose").mkdir()
    (tmp_path / "loose" / "live-pc.key").write_text(loose)
    theirs = trialstream.read_reader_key(tmp_path / "loose" / "live-pc.key")
    ours = stream.read_reader_key(tmp_path / "loose" / "live-pc.key")
    assert (ours.public, ours.secret, ours.rig) == (theirs.public, theirs.secret, theirs.rig)


class _Socket:
    """Records what is set on it, as a socket's CURVE options are set (libzmq gives no CURVE key
    back through `getsockopt`)."""

    def __init__(self) -> None:
        self.__dict__["set"] = {}

    def __setattr__(self, name, value):
        self.set[name] = value


def test_keyed_sets_what_wl_xcons_keyed_sets(trialstream, tmp_path):
    _, reader_file = _keys(trialstream, tmp_path / "keys")
    theirs, ours = _Socket(), _Socket()
    trialstream.keyed(theirs, trialstream.read_reader_key(reader_file))
    stream.keyed(ours, stream.read_reader_key(reader_file))
    assert ours.set == theirs.set and len(ours.set) == 3


# --- The rig's stream, end to end ------------------------------------------------------------


@pytest.fixture
def popout(xcon_root, xtasks_root, monkeypatch):
    """wl-xcon's pop-out search test module, imported from the checkout's `tests/`, appended to
    `sys.path` so none of its test modules shadows one of this repository's."""
    folder = str(xcon_root / "tests")
    if folder not in sys.path:
        sys.path.append(folder)
    import test_popout_search

    assert Path(test_popout_search.__file__).resolve().is_relative_to(xcon_root)
    assert test_popout_search.XTASKS is not None, "wl-xcon's tests found no wl-xtasks checkout"
    from wl_xcon import hostclock

    # The host clock read as unknown, as wl-xcon's own suite reads it in what it starts.
    monkeypatch.setenv(hostclock.ENV, "unread")
    return test_popout_search


def _session(popout, xcon_root: Path, root: Path, stream_):
    """The pop-out search on the simulated eye, `TRIALS` trials, then a stop at the boundary."""
    from wl_xcon.actor import Box
    from wl_xcon.dio import Simulated as Card
    from wl_xcon.link import Simulated, Stop
    from wl_xcon.taskd import Session
    from wl_xcon.welfare import Simulated as Pump

    class StopAt(Simulated):
        def __init__(self, stop: int) -> None:
            super().__init__()
            self.stop, self.drains = stop, 0

        def drain(self) -> list:
            self.drains += 1
            if self.drains == self.stop:
                self.queue(Stop(by=Box("trainer")))
            return super().drain()

    spec = replace(popout._spec(root, seed=5),
                   allocation=str(xcon_root / "tasks" / "allocation.py"))
    session = Session(spec, card=Card(), pump=Pump(), link=StopAt(TRIALS + 1),
                      host_time=lambda: HOST)
    session.trial_stream = stream_
    session.wall_clock = lambda: HOST + session.now()
    session.left_cage(at=session.wall_now())
    session.head_fixed(at=session.wall_now())
    return session


def test_every_line_of_a_simulated_session_arrives_labeled_rig_scored_only(
        trialstream, popout, xcon_root, tmp_path):
    """A real `ZmqTrialStream` with the rig's key, this package's subscriber with a reader's key
    wl-xcon made, connected before the session starts: all 60 lines arrive, in order, each
    line's bytes the file's and decoded the file's, and the tracker says only that the outcomes
    are the rig's scoring."""
    rig_file, reader_file = _keys(trialstream, tmp_path / "keys")
    with trialstream.ZmqTrialStream(LOOPBACK, hwm=1000, key=trialstream.read_rig_key(rig_file)) \
            as rig:
        sub = Subscriber(rig.endpoint, key=stream.read_reader_key(reader_file), rcvhwm=1000,
                         queue=1000)
        try:
            sub.start()
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                # takes no seq; `_out` is the in-process end the relay thread forwards to the PUB
                # (wl-xcon's trial-stream b1abd2d1 moved the PUB onto that thread)
                rig._out.send_multipart([b"probe", b""])
                if sub.get(0.02) is not None:
                    break
            else:
                raise AssertionError("no probe reached the subscriber")
            while (probe := sub.get(0.1)) is not None:
                assert isinstance(probe, Label) and probe.kind == "unreadable"

            session = _session(popout, xcon_root, tmp_path / "record", rig)
            session.run()
            tracker, accepted = Tracker(), []
            deadline = time.monotonic() + 30
            while len(accepted) < TRIALS and time.monotonic() < deadline:
                taken = tracker.take(sub.get(0.1), sub.fell_behind)
                if taken is not None:
                    accepted.append(taken)
            assert sub.get(0.2) is None
            assert sub.fell_behind == 0
        finally:
            sub.close()
        assert (rig.seq, rig.sent, rig.dropped, rig.failed) == (TRIALS, TRIALS, 0, 0)
        assert rig.admitted >= 1

    lines = (session.directory / "trials.jsonl").read_bytes().splitlines()
    assert len(lines) == TRIALS
    assert len(accepted) == TRIALS
    assert all(isinstance(a, Accepted) and isinstance(a.frame, Frame) for a in accepted)
    assert [a.frame.line for a in accepted] == lines
    assert [a.line for a in accepted] == [json.loads(line) for line in lines]
    assert [a.frame.envelope.seq for a in accepted] == list(range(TRIALS))
    assert {a.frame.envelope.session for a in accepted} == {session.spec.session_id}
    assert {a.frame.envelope.publisher for a in accepted} == {rig.publisher}
    assert [label.kind for label in tracker.labels(session.spec.session_id)] == ["rig_scored"]
    assert tracker.labels(None) == ()
    assert tracker.lines == TRIALS
    assert tracker.current_session == session.spec.session_id
    # The rig's own reaction time (its XC-953): on every correct trial, and on none that never fixated.
    times = {a.line["trial_number"]: rig_rt_s(a.line) for a in accepted}
    outcomes = {a.line["trial_number"]: a.line["outcome"] for a in accepted}
    assert {"correct", "no_fixation"} <= set(outcomes.values())
    for trial, outcome in outcomes.items():
        if outcome == "correct":
            assert 0 < times[trial] < 5, trial
        if outcome == "no_fixation":
            assert times[trial] is None and "rig_rt_s" not in accepted[trial - 1].line, trial


def test_the_rigs_words_for_a_dot_shown_again_and_an_eased_trial_are_the_ones_read(xcon_root):
    """`interlude` is the key, `eye_calibration` its word, and `eased` a list of names, as wl-xcon's
    record writes them."""
    from wl_xcon import record

    line = {"interlude": record.INTERLUDE}
    assert record.INTERLUDE == "eye_calibration" and is_dot(line) and not is_dot({})
    import inspect

    assert {"interlude", "eased", "rig_rt_s"} <= set(inspect.signature(record.SessionRecord.trial).parameters)


def test_a_reader_the_rig_does_not_list_reads_nothing(trialstream, tmp_path):
    """This package's subscriber holding a key of its own that the rig's list does not name: the
    rig's gate refuses it, and it reads nothing while a listed reader reads the line."""
    rig_file, reader_file = _keys(trialstream, tmp_path / "keys")
    other_rig = tmp_path / "other" / "rig.key"
    other_rig.parent.mkdir()
    trialstream.make_rig_key(other_rig)
    trialstream.make_reader_key(tmp_path / "other" / "stranger.key", rig=other_rig,
                                name="stranger")
    stranger_text = (tmp_path / "other" / "stranger.key").read_text().replace(
        trialstream.read_rig_key(other_rig).public.decode(),
        trialstream.read_rig_key(rig_file).public.decode())
    (tmp_path / "stranger").mkdir()
    (tmp_path / "stranger" / "stranger.key").write_text(stranger_text)
    with trialstream.ZmqTrialStream(LOOPBACK, hwm=1000, key=trialstream.read_rig_key(rig_file)) \
            as rig:
        listed = Subscriber(rig.endpoint, key=stream.read_reader_key(reader_file), rcvhwm=1000,
                            queue=1000)
        stranger = Subscriber(rig.endpoint,
                              key=stream.read_reader_key(tmp_path / "stranger" / "stranger.key"),
                              rcvhwm=1000, queue=1000)
        try:
            listed.start()
            stranger.start()
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                rig.offer('{"trial_number": 1}', session="s", task="t", run=0, demo=False)
                if listed.get(0.02) is not None:
                    break
            else:
                raise AssertionError("the listed reader read nothing")
            assert stranger.get(0.5) is None
            assert rig.refused >= 1
        finally:
            listed.close()
            stranger.close()


def test_the_subscribers_thread_is_its_own(trialstream, tmp_path):
    """`get` is answered from the queue: the socket is never touched on the caller's thread."""
    _, reader_file = _keys(trialstream, tmp_path / "keys")
    sub = Subscriber("tcp://127.0.0.1:9", key=stream.read_reader_key(reader_file), rcvhwm=10,
                     queue=2)
    try:
        sub.start()
        assert sub._thread is not threading.current_thread() and sub._thread.daemon
    finally:
        sub.close()
