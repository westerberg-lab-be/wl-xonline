"""The tracker (`wl_xlivefeed/tracker.py`), what `parse` makes of a message (`wl_xlivefeed/stream.py`),
and the labels both give (`wl_xlivefeed/labels.py`): every trial the live PC did not see is named,
and a line lost on the network is never confused with a trial that wrote none.

The frames are built by the rig's own `trialstream.frames`, imported from the wl-xcon checkout
(the plan's Task 4), so the envelope read here is the one the rig writes. A malformed frame is
built by hand, since the rig cannot make one.

Review Focus 1 is `test_a_late_join_names_the_trials_not_seen`, and Review Focus 2 is
`test_a_seq_gap_is_dropped_and_a_trial_number_gap_is_no_line`.
"""

from __future__ import annotations

import json

import pytest

from wl_xlivefeed import labels
from wl_xlivefeed.labels import LABEL_KINDS, Label
from wl_xlivefeed.stream import Envelope, Frame, parse
from wl_xlivefeed.tracker import Accepted, Tracker

P1, P2, P3 = "a1b2c3d4e5f60718", "0f1e2d3c4b5a6978", "99aa88bb77cc66dd"
S1, S2 = "2027-01-14_01", "2027-01-14_02"
TASK = "popout_search"


@pytest.fixture
def frame(trialstream):
    """`make(trial_number, seq=..., ...)`: one line's message as the rig frames it, read by
    `parse`. `line`, when given, is part 1's text in place of a line naming `trial_number`."""

    def make(trial_number=None, *, seq, publisher=P1, session=S1, task=TASK, run=0,
             demo=False, line=None, received_s=1.0):
        text = (json.dumps({"trial_number": trial_number, "outcome": "correct"})
                if line is None else line)
        parts = trialstream.frames(text, publisher=publisher, seq=seq, session=session,
                                   task=task, run=run, demo=demo)
        read = parse(list(parts), received_s)
        assert isinstance(read, Frame), read
        return read

    return make


def _feed(tracker: Tracker, frames) -> list:
    return [tracker.see(f) for f in frames]


def _kinds(tracker: Tracker, session: str = S1) -> list[str]:
    return [label.kind for label in tracker.labels(session)]


def _one(tracker: Tracker, kind: str, session: str = S1) -> Label:
    found = [label for label in tracker.labels(session) if label.kind == kind]
    assert len(found) == 1, (kind, tracker.labels(session))
    return found[0]


# --- The labels -----------------------------------------------------------------------------


def test_the_label_kinds_are_the_designs():
    """The design's table ("Labels"), exactly: a kind added or lost is a change the pane and
    wl.works must hear of."""
    assert LABEL_KINDS == frozenset({
        "rig_scored", "late_join", "dropped", "no_line", "restarted", "unreadable",
        "fell_behind", "stream_schema", "no_declaration", "declaration_refused",
        "no_live_blocks", "demo", "another_animal",
    })


def test_a_label_of_no_known_kind_is_refused():
    with pytest.raises(ValueError, match="kind"):
        Label(kind="late", text="joined late")


def test_trials_are_written_as_runs():
    assert labels.spans((1, 2, 3)) == "trials 1-3"
    assert labels.spans((11,)) == "trial 11"
    assert labels.spans((15, 11, 16, 12, 20)) == "trials 11-12, 15-16, 20"


# --- Review Focus 1: a late join ----------------------------------------------------------


def test_a_late_join_names_the_trials_not_seen(frame):
    tracker = Tracker()
    accepted = _feed(tracker, [frame(41, seq=40), frame(42, seq=41), frame(43, seq=42)])
    assert all(isinstance(a, Accepted) for a in accepted)
    assert _kinds(tracker) == ["rig_scored", "late_join"]
    late = _one(tracker, "late_join")
    assert late.trials == tuple(range(1, 41))
    assert late.text == "joined at trial 41; trials 1-40 not seen"
    assert tracker.lines == 3 and tracker.current_session == S1


def test_a_join_one_trial_late_names_that_trial(frame):
    tracker = Tracker()
    tracker.see(frame(2, seq=1))
    late = _one(tracker, "late_join")
    assert (late.trials, late.text) == ((1,), "joined at trial 2; trial 1 not seen")


def test_a_join_at_the_first_trial_is_no_late_join(frame):
    tracker = Tracker()
    _feed(tracker, [frame(1, seq=0), frame(2, seq=1)])
    assert tracker.labels(S1) == (labels.rig_scored(),)
    assert tracker.labels(S1)[0].text == "outcomes are the rig's online scoring"


# --- Review Focus 2: a line lost against a trial with no line ------------------------------


def test_a_seq_gap_is_dropped_and_a_trial_number_gap_is_no_line(frame):
    # seq 5 -> 8: two lines lost on the network (trials 7 and 8 among them), and no trial is
    # said to have written no line.
    lost = Tracker()
    _feed(lost, [frame(n + 1, seq=n) for n in range(6)] + [frame(9, seq=8)])
    assert _kinds(lost) == ["rig_scored", "dropped"]
    dropped = _one(lost, "dropped")
    assert (dropped.count, dropped.text) == (2, "2 lines lost on the network")

    # trial_number 10 -> 12 with seq 9 -> 10: trial 11 wrote no line, and nothing was lost.
    unwritten = Tracker()
    _feed(unwritten, [frame(n + 1, seq=n) for n in range(10)] + [frame(12, seq=10)])
    assert _kinds(unwritten) == ["rig_scored", "no_line"]
    no_line = _one(unwritten, "no_line")
    assert (no_line.trials, no_line.count, no_line.text) == ((11,), 1, "trial 11 wrote no line")

    # Both in one stream: both labels, and nothing else.
    both = Tracker()
    _feed(both, [frame(n + 1, seq=n) for n in range(6)] + [frame(9, seq=8), frame(10, seq=9),
                                                           frame(12, seq=10)])
    assert _kinds(both) == ["rig_scored", "dropped", "no_line"]
    assert _one(both, "dropped").count == 2
    assert _one(both, "no_line").trials == (11,)


def test_gaps_add_up_across_the_session(frame):
    tracker = Tracker()
    _feed(tracker, [frame(1, seq=0), frame(3, seq=1), frame(5, seq=3), frame(6, seq=6),
                    frame(9, seq=7)])
    assert _one(tracker, "dropped").count == 3
    assert _one(tracker, "dropped").text == "3 lines lost on the network"
    no_line = _one(tracker, "no_line")
    assert (no_line.trials, no_line.count) == ((2, 7, 8), 3)
    assert no_line.text == "trials 2, 7-8 wrote no line"


def test_one_line_lost_is_said_in_the_singular(frame):
    tracker = Tracker()
    _feed(tracker, [frame(1, seq=0), frame(3, seq=2)])
    assert _one(tracker, "dropped").text == "1 line lost on the network"
    assert "no_line" not in _kinds(tracker)


def test_more_trials_missing_than_lines_lost_says_some_wrote_none_without_naming_them(frame):
    """Trials 2-5 are missing and one line was lost: three of them wrote no line, and which
    three is not known, so none is named."""
    tracker = Tracker()
    _feed(tracker, [frame(1, seq=0), frame(6, seq=2)])
    assert _one(tracker, "dropped").count == 1
    no_line = _one(tracker, "no_line")
    assert (no_line.trials, no_line.count) == ((), 3)
    assert no_line.text == ("3 of trials 2-5 wrote no line; which is unknown, as lines were "
                            "also lost or unreadable there")


def test_a_line_whose_trial_number_goes_back_raises_no_gap(frame):
    tracker = Tracker()
    _feed(tracker, [frame(5, seq=0), frame(6, seq=1), frame(3, seq=2), frame(7, seq=3)])
    assert _kinds(tracker) == ["rig_scored", "late_join"]


# --- Restarts and sessions ----------------------------------------------------------------


def test_a_new_publisher_for_a_known_session_is_a_restart(frame):
    tracker = Tracker()
    _feed(tracker, [frame(n + 1, seq=n) for n in range(5)])
    _feed(tracker, [frame(6, seq=3, publisher=P2), frame(7, seq=4, publisher=P2)])
    assert _kinds(tracker) == ["rig_scored", "restarted"]
    restarted = _one(tracker, "restarted")
    assert (restarted.count, restarted.trials) == (1, ())
    assert restarted.text == "the rig's stream restarted"
    assert tracker.lines == 7


def test_trials_missing_across_a_restart_are_said_not_seen_and_never_no_line(frame):
    tracker = Tracker()
    _feed(tracker, [frame(1, seq=0), frame(2, seq=1)])
    _feed(tracker, [frame(5, seq=0, publisher=P2), frame(6, seq=1, publisher=P2)])
    _feed(tracker, [frame(7, seq=0, publisher=P3), frame(8, seq=1, publisher=P3)])
    assert _kinds(tracker) == ["rig_scored", "restarted"]
    restarted = _one(tracker, "restarted")
    assert (restarted.count, restarted.trials) == (2, (3, 4))
    assert restarted.text == "the rig's stream restarted 2 times; trials 3-4 not seen across it"


def test_a_new_session_resets_the_expectation(frame):
    tracker = Tracker()
    _feed(tracker, [frame(n + 1, seq=n) for n in range(5)])
    _feed(tracker, [frame(1, seq=5, session=S2), frame(2, seq=6, session=S2)])
    assert tracker.labels(S2) == (labels.rig_scored(),)
    assert tracker.labels(S1) == (labels.rig_scored(),)
    assert tracker.current_session == S2
    # The new session's own late join is its own.
    tracker.see(frame(4, seq=7, session="2027-01-14_03"))
    assert _kinds(tracker, "2027-01-14_03") == ["rig_scored", "late_join"]
    assert _one(tracker, "late_join", "2027-01-14_03").trials == (1, 2, 3)


def test_a_drop_across_sessions_is_still_a_drop_from_that_publisher(frame):
    tracker = Tracker()
    _feed(tracker, [frame(1, seq=0), frame(2, seq=1)])
    tracker.see(frame(1, seq=4, session=S2))
    assert _kinds(tracker, S2) == ["rig_scored", "dropped"]
    assert _one(tracker, "dropped", S2).count == 2


def test_a_session_never_seen_has_no_labels():
    assert Tracker().labels(S1) == ()


def test_lines_lost_between_two_sessions_may_be_either_ones(frame):
    """A gap shown by the first line of another session: the lost lines may have been the last of
    the one before, so both are labeled and neither's counts are taken as whole."""
    tracker = Tracker()
    _feed(tracker, [frame(1, seq=0), frame(2, seq=1)])
    assert tracker.partial(S1) is False
    tracker.see(frame(1, seq=4, session=S2))
    for session in (S1, S2):
        assert _one(tracker, "dropped", session).count == 2
        assert tracker.partial(session) is True


def test_lines_this_pc_dropped_are_said_in_the_session_that_shows_the_gap(frame):
    """Dropped here while another session was the last seen: the session back again is missing trials
    3 and 4, and says why."""
    tracker = Tracker()
    tracker.take(frame(1, seq=0), 0)
    tracker.take(frame(2, seq=1), 0)
    tracker.take(frame(1, seq=2, session=S2), 0)
    tracker.take(frame(5, seq=5), 2)
    assert _one(tracker, "fell_behind", S2).count == 2 and _one(tracker, "fell_behind").count == 2
    assert tracker.partial(S1) is True and "dropped" not in _kinds(tracker)


def test_partial_is_whether_a_trial_may_not_have_been_seen(frame):
    """Every way a trial of a session is missed marks it, a session never seen too; a restart with
    nothing missing, a demo and another animal do not."""
    whole = [frame(1, seq=0), frame(2, seq=1)]
    ways = {
        "whole": (whole, False),
        "a demo": ([frame(1, seq=0, demo=True)], False),
        "restarted, none missing": ([*whole, frame(3, seq=0, publisher=P2)], False),
        "restarted, some missing": ([*whole, frame(5, seq=0, publisher=P2)], True),
        "joined late": ([frame(2, seq=1)], True),
        "lost on the network": ([*whole, frame(4, seq=3)], True),
        "wrote no line": ([*whole, frame(4, seq=2)], True),
        "unreadable": ([*whole, frame(line="{", seq=2)], True),
    }
    for name, (frames, partial) in ways.items():
        tracker = Tracker()
        _feed(tracker, frames)
        assert tracker.partial(S1) is partial, name
    behind = Tracker()
    behind.take(whole[0], 0)
    behind.take(None, 1)
    assert behind.partial(S1) is True
    some = Tracker()  # one line lost and three trials missing: which wrote none is not known
    _feed(some, [frame(1, seq=0), frame(6, seq=2)])
    assert some.partial(S1) is True
    assert Tracker().partial(S1) is True


def test_the_animal_changing_is_said_once_for_each_change(frame):
    """By the animal's ID, A to Z lowercased (wl-xcon's rule); a line naming none changes nothing."""
    def line(trial: int, subject) -> str:
        return json.dumps({"trial_number": trial, "outcome": "correct", "subject": subject})

    tracker = Tracker()
    _feed(tracker, [frame(line=line(n, name), seq=n - 1) for n, name in enumerate(
        ("Ziggy", "ziggy", None, "ziggy", "bowie", "bowie"), start=1)])
    said = _one(tracker, "another_animal")
    assert (said.trials, said.count) == ((5,), 1)
    assert tracker.partial(S1) is True  # the line naming none could be either's
    named = Tracker()
    _feed(named, [frame(line=line(1, "ziggy"), seq=0), frame(line=line(2, "bowie"), seq=1)])
    assert named.partial(S1) is False
    unnamed = Tracker()  # no line of the session names any: there is no one else's to tell apart
    _feed(unnamed, [frame(1, seq=0), frame(2, seq=1)])
    assert unnamed.partial(S1) is False and "another_animal" not in _kinds(unnamed)
    later = Tracker()
    _feed(later, [frame(1, seq=0), frame(line=line(2, "ziggy"), seq=1)])
    assert _one(later, "another_animal").trials == (2,) and later.partial(S1) is True


# --- The schema and unreadable frames -----------------------------------------------------


def _envelope(**change) -> bytes:
    envelope = {"schema": 1, "publisher": P1, "seq": 0, "session": S1, "task": TASK, "run": 0,
                "demo": False}
    envelope.update(change)
    for key in [k for k, v in change.items() if v is _GONE]:
        del envelope[key]
    return json.dumps(envelope, sort_keys=True, separators=(",", ":")).encode("utf-8")


_GONE = object()


def test_unknown_stream_schema_is_said_with_its_number_and_nothing_read():
    read = parse([_envelope(schema=2, seq="not even a number"), b'{"trial_number": 1}'], 1.0)
    assert isinstance(read, Label) and read.kind == "stream_schema"
    assert "stream schema 2" in read.text and P1 in read.text
    assert "reads schema 1" in read.text

    tracker = Tracker()
    for _ in range(3):
        assert tracker.take(parse([_envelope(schema=2), b'{"trial_number": 1}'], 1.0)) is None
    assert tracker.lines == 0 and tracker.current_session is None
    (said,) = tracker.labels(None)
    assert (said.kind, said.count) == ("stream_schema", 3)


def test_a_schema_that_is_no_number_is_unreadable():
    for schema in ("1", True, 1.0, None):
        read = parse([_envelope(schema=schema), b"{}"], 1.0)
        assert (read.kind, read.text) == (
            "unreadable", "unreadable: an envelope whose schema is not a whole number"), schema


#: Each unreadable message, and the reason it is labeled with.
UNREADABLE = {
    "one part": ([_envelope()], "a message of 1 part, where a line is 2 (its envelope, the line)"),
    "three parts": ([_envelope(), b"{}", b"{}"],
                    "a message of 3 parts, where a line is 2 (its envelope, the line)"),
    "half a character in the envelope": ([_envelope(session="x").replace(b'"x"', b'"\\uD800"'), b"{}"],
                                         "an envelope holding half a character"),
    "bad JSON envelope": ([b'{"schema": 1,', b"{}"], "an envelope that is not JSON"),
    "an envelope not UTF-8": ([b'{"schema": 1, "x": "\xff"}', b"{}"],
                              "an envelope that is not JSON"),
    "an envelope not an object": ([b"[1]", b"{}"], "an envelope that is not a JSON object"),
    "no schema": ([_envelope(schema=_GONE), b"{}"], "an envelope with no schema"),
    "missing envelope key": ([_envelope(seq=_GONE), b"{}"], "an envelope with no seq"),
    "no task": ([_envelope(task=_GONE), b"{}"], "an envelope with no task"),
    "a seq that is text": ([_envelope(seq="3"), b"{}"],
                           "an envelope whose seq is not a whole number, 0 or more"),
    "a negative seq": ([_envelope(seq=-1), b"{}"],
                       "an envelope whose seq is not a whole number, 0 or more"),
    "a seq that is true": ([_envelope(seq=True), b"{}"],
                           "an envelope whose seq is not a whole number, 0 or more"),
    "a run that is text": ([_envelope(run="0"), b"{}"],
                           "an envelope whose run is not a whole number, 0 or more"),
    "a publisher that is a number": ([_envelope(publisher=7), b"{}"],
                                     "an envelope whose publisher is not text"),
    "a session that is empty": ([_envelope(session=""), b"{}"],
                                "an envelope whose session is not text"),
    "a task that is a list": ([_envelope(task=[]), b"{}"], "an envelope whose task is not text"),
    "demo that is 0": ([_envelope(demo=0), b"{}"], "an envelope whose demo is not true or false"),
}

#: Each line the envelope carries well but that cannot be read, and its reason.
UNREADABLE_LINES = {
    "part 1 not UTF-8": (b'{"trial_number": 1, "x": "\xff"}', "a line that is not UTF-8"),
    "half a character in part 1": (b'{"trial_number": 1, "subject": "x\\ud83d"}', "a line holding half a character"),
    "part 1 not JSON": (b'{"trial_number": 1', "a line that is not JSON"),
    "part 1 not an object": (b"[1, 2]", "a line that is not a JSON object"),
    "no trial number": (b'{"outcome": "correct"}', "a line with no trial_number"),
    "a trial number that is text": (b'{"trial_number": "4"}',
                                    "a line whose trial_number is not a whole number, 1 or more"),
    "a trial number of 0": (b'{"trial_number": 0}',
                            "a line whose trial_number is not a whole number, 1 or more"),
}


class _Spy(Tracker):
    def __init__(self) -> None:
        super().__init__()
        self.seen: list = []

    def see(self, frame):
        self.seen.append(frame)
        return super().see(frame)


def test_unreadable_frames_are_counted_by_why():
    """One part, three parts, a bad JSON envelope, a missing envelope key: `parse` says why, and
    the tracker's `see` is never called with it. Part 1 not UTF-8, not JSON: the envelope is
    read, the line is not, and `see` labels it and accepts nothing. Each reason is counted
    apart, twice over."""
    tracker = _Spy()
    for name, (parts, why) in UNREADABLE.items():
        read = parse(parts, 1.0)
        assert isinstance(read, Label), name
        assert (read.kind, read.text, read.count) == ("unreadable", f"unreadable: {why}", 1), name
        assert tracker.take(read) is None and tracker.take(parse(parts, 1.0)) is None
    assert tracker.seen == [], "a message parse could not read reached see"
    assert tracker.current_session is None
    before = {label.text: label.count for label in tracker.labels(None)}
    assert before == {f"unreadable: {why}": 2 * sum(1 for _, w in UNREADABLE.values() if w == why)
                      for _, why in UNREADABLE.values()}

    for seq, (name, (line, why)) in enumerate(UNREADABLE_LINES.items()):
        read = parse([_envelope(seq=2 * seq), line], 1.0)
        assert isinstance(read, Frame), name
        assert tracker.take(read) is None, name
        assert tracker.see(parse([_envelope(seq=2 * seq + 1), line], 1.0)) is None, name
    assert tracker.lines == 0
    counted = {label.text: label.count for label in tracker.labels(S1) if label.kind == "unreadable"}
    assert counted == {f"unreadable: {why}": 2 * sum(1 for _, w in UNREADABLE_LINES.values()
                                                       if w == why)
                       for _, why in UNREADABLE_LINES.values()}
    # Labels noted while a session is current belong to it.
    tracker.take(parse([_envelope()], 1.0))
    assert {label.text: label.count for label in tracker.labels(S1)}[
        "unreadable: a message of 1 part, where a line is 2 (its envelope, the line)"] == 1


def test_a_trial_whose_line_arrived_unreadable_is_never_said_to_have_written_none(frame):
    """Trial 2's line arrived and could not be read: it is unreadable, not "no line". Trials 5
    and 6 are missing with one unreadable line between, so one of them wrote none, unnamed."""
    tracker = Tracker()
    _feed(tracker, [frame(1, seq=0), frame(line="{", seq=1), frame(3, seq=2)])
    assert _kinds(tracker) == ["rig_scored", "unreadable"]
    _feed(tracker, [frame(4, seq=3), frame(line="[", seq=4), frame(7, seq=5)])
    no_line = _one(tracker, "no_line")
    assert (no_line.trials, no_line.count) == ((), 1)
    assert no_line.text.startswith("1 of trials 5-6 wrote no line")


def test_only_what_parse_and_the_subscriber_say_is_noted():
    with pytest.raises(ValueError, match="late_join"):
        Tracker().note(labels.late_join(3))


# --- What is accepted, and what the tracker counts -----------------------------------------


def test_a_line_read_is_accepted_whole(frame):
    tracker = Tracker()
    first = frame(1, seq=0, received_s=12.5)
    accepted = tracker.see(first)
    assert accepted == Accepted(frame=first, line={"trial_number": 1, "outcome": "correct"})
    assert first.envelope == Envelope(schema=1, publisher=P1, seq=0, session=S1, task=TASK,
                                      run=0, demo=False)
    assert (tracker.lines, tracker.last_received_s, tracker.current_session) == (1, 12.5, S1)
    tracker.see(frame(line="{", seq=1, received_s=13.0))
    assert (tracker.lines, tracker.last_received_s) == (1, 13.0)


def test_a_fresh_tracker_has_seen_nothing():
    tracker = Tracker()
    assert (tracker.lines, tracker.last_received_s, tracker.current_session) == (0, None, None)
    assert tracker.labels(None) == ()
    assert tracker.take(None) is None


def test_a_frame_parsed_keeps_its_line_bytes_and_receipt_time(trialstream):
    parts = trialstream.frames('{"trial_number": 1}', publisher=P1, seq=4, session=S1, task=TASK,
                               run=2, demo=True)
    read = parse(list(parts), 99.25)
    assert read == Frame(envelope=Envelope(schema=1, publisher=P1, seq=4, session=S1, task=TASK,
                                           run=2, demo=True),
                         line=b'{"trial_number": 1}', received_s=99.25)


# --- Lines dropped on this PC ----------------------------------------------------------------


def test_lines_dropped_on_this_pc_are_never_said_lost_on_the_network(frame):
    """The subscriber's own queue overflowed for two lines: the seq gap they leave is this PC's,
    said `fell_behind`, and no `dropped` label appears."""
    tracker = Tracker()
    tracker.take(frame(1, seq=0), 0)
    tracker.take(frame(4, seq=3), 2)
    assert _kinds(tracker) == ["rig_scored", "fell_behind"]
    behind = _one(tracker, "fell_behind")
    assert (behind.count, behind.text) == (
        2, "2 lines dropped on this PC: its analysis fell behind")
    # One more fell behind here and two were lost on the network: each is said as what it is.
    tracker.take(frame(8, seq=7), 3)
    assert _kinds(tracker) == ["rig_scored", "dropped", "fell_behind"]
    assert (_one(tracker, "dropped").count, _one(tracker, "fell_behind").count) == (2, 3)
    assert _one(tracker, "fell_behind").text == (
        "3 lines dropped on this PC: its analysis fell behind")
    # The count is the subscriber's running total: the same total again adds nothing.
    tracker.take(frame(9, seq=8), 3)
    assert _one(tracker, "fell_behind").count == 3
    assert "no_line" not in _kinds(tracker)


def test_one_line_dropped_on_this_pc_is_said_in_the_singular():
    tracker = Tracker()
    tracker.take(None, 1)
    (behind,) = tracker.labels(None)
    assert behind.text == "1 line dropped on this PC: its analysis fell behind"


# --- Demo ------------------------------------------------------------------------------------


def test_demo_is_labeled(frame):
    tracker = Tracker()
    _feed(tracker, [frame(1, seq=0, demo=True), frame(2, seq=1, demo=True)])
    assert _kinds(tracker) == ["rig_scored", "demo"]
    assert _one(tracker, "demo").text == (
        "a demo session: its gaze is a mouse on the demo page, not an animal's eye")
    real = Tracker()
    _feed(real, [frame(1, seq=0, session=S2)])
    assert _kinds(real, S2) == ["rig_scored"]


# --- A line received twice, and a broken one ------------------------------------------------


def test_a_line_received_again_is_not_taken_again(frame):
    """The same `seq` of the same publisher: not a second trial, and nothing is said of it."""
    tracker = Tracker()
    frames = [frame(n, seq=n - 1) for n in range(1, 11)]
    accepted = _feed(tracker, [*frames[:5], frames[4], *frames[5:], frames[0], frames[9]])
    assert [a.line["trial_number"] for a in accepted if a is not None] == list(range(1, 11))
    assert tracker.lines == 10 and _kinds(tracker) == ["rig_scored"] and tracker.partial(S1) is False
    # A broken line is one too, and another publisher's same seq is another line.
    broken = frame(seq=10, line="{")
    assert _feed(tracker, [broken, broken]) == [None, None]
    assert _one(tracker, "unreadable").count == 1
    assert tracker.see(frame(11, seq=0, publisher=P2)) is not None
    assert tracker.see(frames[3]) is None and _one(tracker, "restarted").count == 1  # the first's, still known


def test_a_line_of_an_earlier_session_received_again_does_not_bring_it_back(frame):
    tracker = Tracker()
    first = frame(1, seq=0)
    _feed(tracker, [first, frame(1, seq=1, session=S2), first])
    assert tracker.current_session == S2


def test_a_line_that_comes_late_is_taken_once(frame):
    """A `seq` a gap passed over was never seen: its line counts when it comes, once. What was said
    lost stays said, the careful side."""
    tracker = Tracker()
    late, before = frame(4, seq=3), frame(1, seq=0)
    accepted = _feed(tracker, [frame(2, seq=1), frame(6, seq=5), late, late, frame(5, seq=4), before, before])
    assert [None if a is None else a.line["trial_number"] for a in accepted] == [2, 6, 4, None, 5, 1, None]
    assert tracker.partial(S1) is True
    assert tracker.see(frame(7, seq=6)) is not None
    assert _one(tracker, "dropped").count == 3  # after line 6, not after the late one: no new gap


def test_what_is_remembered_of_the_lines_seen_stays_small(frame, monkeypatch):
    """Whole or with every other line lost, a long session keeps at most `GAPS_KEPT` gaps."""
    monkeypatch.setattr("wl_xlivefeed.tracker.GAPS_KEPT", 5)
    tracker = Tracker()
    frames = {n: frame(n, seq=2 * n) for n in range(1, 40)}
    _feed(tracker, frames.values())
    (heard,) = tracker._heard.values()
    assert len(heard.gaps) == 5
    assert _feed(tracker, frames.values()) == [None] * 39 and tracker.lines == 39


def test_absurdly_nested_json_is_a_broken_line(frame):
    tracker = Tracker()
    deep = "[" * 200_000 + "]" * 200_000
    assert tracker.see(frame(seq=0, line='{"trial_number": 1, "params": ' + deep + "}")) is None
    assert _one(tracker, "unreadable").text == "unreadable: a line nested too deep to read"
    said = parse([deep.encode(), b"{}"], 1.0)
    assert (said.kind, said.text) == ("unreadable", "unreadable: an envelope nested too deep to read")


# --- Long labels ----------------------------------------------------------------------------


def test_a_long_list_of_trials_is_cut_and_says_so():
    """The first trials are named, how many are not is said, and the count is of all."""
    most = labels.TRIALS_NAMED
    whole = labels.late_join(most + 1)
    assert len(whole.trials) == most and whole.trials_left_out == 0
    late = labels.late_join(20_000)
    assert late.trials == tuple(range(1, most + 1))
    assert (late.count, late.trials_left_out) == (19_999, 19_999 - most)
    assert late.text == "joined at trial 20000; trials 1-19999 not seen"

    odd = range(1, 20_001, 2)
    for label, count in ((labels.no_line(odd), 10_000), (labels.restarted(1, odd), 1),
                         (labels.another_animal(odd), 10_000)):
        assert (label.count, label.trials_left_out) == (count, 10_000 - most), label.kind
        assert len(label.text) < 400, label.kind
    assert labels.spans(odd).endswith(", 39 and 9980 more")
    assert "at trials 1, 3, 5, " in labels.another_animal(odd).text
    assert labels.another_animal(odd).text.endswith(
        ", 39 and 9980 more: only the trials of the animal named are counted")

    gaps = labels.no_line((), [(1, n, n + 3) for n in range(1, 2000, 5)])
    assert gaps.count == 400 and len(gaps.text) < 2500
    assert gaps.text.endswith("; 380 more trials in 380 other gaps wrote no line")


def test_a_refused_declarations_many_problems_are_cut_and_say_so():
    said = labels.declaration_refused("a.toml", [f"problem {n} " + "x" * 5000 for n in range(300)])
    assert said.count == 300 and len(said.text) < 7000 and said.text.endswith("; and 280 more")


def test_a_whole_character_written_as_two_halves_is_read():
    read = parse([_envelope(session="x").replace(b'"x"', b'"\\ud83d\\ude00"'),
                  b'{"trial_number": 1, "subject": "\\ud83d\\ude00"}'], 1.0)
    assert read.envelope.session == "\U0001f600"
    assert Tracker().see(read).line["subject"] == "\U0001f600"


def test_a_message_whose_envelope_cannot_be_read_is_not_said_lost_too(frame):
    """It arrived, and left the gap its `seq` would have filled: unreadable, and no more. A line lost
    beside it is still lost, and a gap after a line that left none is the network's."""
    broken = parse([b"{", b"{}"], 1.0)
    tracker = Tracker()
    for item in (frame(1, seq=0), broken, frame(3, seq=2)):
        tracker.take(item)
    assert _kinds(tracker) == ["rig_scored", "unreadable"] and tracker.partial(S1) is True
    for item in (broken, frame(6, seq=5)):
        tracker.take(item)
    assert _one(tracker, "dropped").count == 1 and _one(tracker, "unreadable").count == 2
    for item in (broken, frame(7, seq=6), frame(9, seq=8)):  # this one took no `seq` of the rig's
        tracker.take(item)
    assert _one(tracker, "dropped").count == 2
    # A line that was read, and left out later (`note`), took its own `seq`: it fills no gap.
    tracker.note(labels.unreadable("a line with no block"))
    tracker.take(frame(11, seq=10))
    assert _one(tracker, "dropped").count == 3
