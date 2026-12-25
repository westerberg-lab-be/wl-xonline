"""What the live PC saw of each session, and what it did not (the plan's Task 4; Review Focus 1
and 2).

The tracker is handed each message the subscriber took (`take`, or `see` for a frame), decodes
the line, and keeps, by session id, what every live number must be labeled with
(`labels.py`):

- **a late join** (`late_join`): the first line of a session seen is a trial after the first, and
  every trial before it is named not seen;
- **a line lost on the network** (`dropped`): a gap in one publisher's `seq`, which rises by one
  for every line the rig offers, sent or not. `seq` runs on across the sessions one `wlx taskd`
  serves, so a gap is read per publisher, never per session, and said in the session whose line
  showed it;
- **a trial that wrote no line** (`no_line`): a gap in `trial_number` with `seq` unbroken, a trial
  cut short by a crash or a resume. Where lines were also lost, or arrived unreadable, in the
  same gap, only how many of its trials wrote none is known, and none is named;
- **a restart** (`restarted`): a new publisher for a session already seen. Its `seq` starts again,
  so nothing is said lost across it, and trials missing across it are said not seen, since neither
  stream can say whether they were lost or never written;
- **a line dropped on this PC** (`fell_behind`): the subscriber's own count, handed in with each
  item, so that the `seq` gap it leaves is said as this PC's and never as the network's;
- what `parse` could not read (`unreadable`, `stream_schema`), and lines it read whose part 1
  cannot be (`unreadable`), each counted by its reason. The gap a message leaves whose envelope could
  not be read is not said lost as well;
- **a line received again** (the same `seq` of the same publisher) is not taken again, and nothing is
  said of it: every line counts once. One that comes late, into a gap, is new; that it was said lost
  stays said, so a count is still "at least";
- **another animal** (`another_animal`): a line naming another than the last named. The live runner
  counts each animal's trials apart (`live.py`);
- **a demo** (`demo`), and on every session that the outcomes are the rig's scoring (`rig_scored`).

**`partial` says whether a trial of the session may not have been seen**, by any of the above that
can hide one: then every count of it is the least it can be, and the views say so. Lines lost
between two sessions of one publisher may have been either's, so both are labeled and partial.
**What it cannot say**: lines lost after the last one seen, which only the next line shows.

What arrives while no session has been seen is kept under `None`. It holds counts and trial
numbers only: no statistic is computed here (the plan's Global Constraints, "Math lives once").

**What it keeps is bounded** (the controller's carry to Task 6: memory must not grow without limit
on a live PC that runs for days). It keeps the accounts of the `sessions` sessions seen most
recently, and forgets the oldest beyond them, never the current one; and it keeps the last
`seq`, and the last `GAPS_KEPT` gaps before it, only of the publishers those sessions heard. A forgotten session seen again starts a new
account, read as one never seen (a late join, where its first line is not trial 1), and a
forgotten publisher heard again has no `seq` to read a gap against, so nothing is said lost
before its first line. Within a session, what grows is one entry for each trial named not seen.
"""

from __future__ import annotations

import string
from dataclasses import dataclass, field, replace

from wl_xlivefeed import labels, lines
from wl_xlivefeed.labels import Label
from wl_xlivefeed.stream import Frame, read_json

#: The kinds `note` takes: what `parse` and the subscriber say.
_NOTED = frozenset({"unreadable", "stream_schema", "fell_behind"})

#: How many of a publisher's gaps in `seq` are remembered, the most recent: an engineering default. A
#: line that comes late into one is new; into a gap forgotten, it is taken for a repeat and left out,
#: its loss said already.
GAPS_KEPT = 1000

#: How many sessions' state the tracker and the live runner keep, the most recent, by default:
#: `wlxlf run --sessions` (a choice, unmeasured). The rig runs its sessions one after another, so
#: a few more than one covers a resume after a demo or a test session in between.
SESSIONS = 8


_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)


def animal_id(name: str | None) -> str | None:
    """The animal a name is, by wl-xcon's rule (its `animals.animal_id`): A to Z lowercased, every
    other character as it is. None for no name."""
    return None if name is None else name.translate(_LOWER)


def check_sessions(sessions: object) -> int:
    """`sessions`, when it is a whole number, 1 or more; otherwise a `ValueError` saying so."""
    if isinstance(sessions, bool) or not isinstance(sessions, int) or sessions < 1:
        raise ValueError(f"sessions is a whole number, 1 or more, not {sessions!r}")
    return sessions


@dataclass(frozen=True)
class Accepted:
    """A line read: its frame, and part 1 decoded, a JSON object with a `trial_number`."""

    frame: Frame
    line: dict


@dataclass
class _Seen:
    """One session's account."""

    publisher: str | None = None
    #: Every publisher heard for it: one, and one more for each restart.
    publishers: set = field(default_factory=set)
    last_trial: int | None = None
    late_join: int | None = None
    demo: bool = False
    dropped: int = 0
    fell_behind: int = 0
    no_line: list = field(default_factory=list)
    unknown: list = field(default_factory=list)
    restarts: int = 0
    #: Lines whose part 1 could not be read since the last line read: each took a `seq`.
    unread: int = 0
    unseen: list = field(default_factory=list)
    #: The animal last named, by its ID; each trial at which another was; whether a line named none.
    animal: str | None = None
    changes: list = field(default_factory=list)
    nameless: bool = False
    #: The labels counted by their text (`unreadable`, `stream_schema`), in the order first seen.
    counted: dict = field(default_factory=dict)

    def count(self, label: Label) -> None:
        held = self.counted.get(label.text)
        self.counted[label.text] = (label if held is None
                                    else replace(held, count=held.count + label.count))


@dataclass
class _Heard:
    """What was heard of one publisher: its highest `seq`, the session of that line, and the gaps
    below it, each its first and last `seq`, that no line has filled."""

    last: int
    session: str
    gaps: list = field(default_factory=list)

    def repeats(self, seq: int) -> bool:
        """Whether line `seq` was seen before; one that was not, and is below the highest, leaves its gap."""
        if seq > self.last:
            return False
        for at, (first, last) in enumerate(self.gaps):
            if first <= seq <= last:
                self.gaps[at:at + 1] = [span for span in ((first, seq - 1), (seq + 1, last)) if span[0] <= span[1]]
                return False
        return True


class Tracker:
    """Each session's account of what the live PC saw, of the `sessions` sessions seen most
    recently. `lines`, lines read; `last_received_s`, the receipt time of the last frame seen;
    `current_session`, the session of the last frame seen."""

    def __init__(self, *, sessions: int = SESSIONS) -> None:
        self._keep = check_sessions(sessions)
        #: Each session's account, the most recently seen last.
        self._sessions: dict[str | None, _Seen] = {}
        self._heard: dict[str, _Heard] = {}
        #: Lines dropped on this PC that no `seq` gap has accounted for yet.
        self._local = 0
        #: Messages whose envelope could not be read since the last frame: each may have taken a `seq`.
        self._headless = 0
        #: The subscriber's `fell_behind` as last handed in.
        self._fell_behind = 0
        self.lines = 0
        self.last_received_s: float | None = None
        self.current_session: str | None = None

    def _account(self, session: str | None) -> _Seen:
        """`session`'s account, made when there is none, and moved to the most recent."""
        seen = self._sessions.pop(session, None)
        self._sessions[session] = _Seen() if seen is None else seen
        return self._sessions[session]

    def _forget(self) -> None:
        """Forget the oldest sessions beyond the `sessions` kept, never the current one nor what
        came before any session, and every publisher no kept session heard."""
        named = [session for session in self._sessions if session is not None]
        for session in named[:max(0, len(named) - self._keep)]:
            if session != self.current_session:
                del self._sessions[session]
        heard = {publisher for seen in self._sessions.values() for publisher in seen.publishers}
        for publisher in [publisher for publisher in self._heard if publisher not in heard]:
            del self._heard[publisher]

    def take(self, item: Frame | Label | None, fell_behind: int = 0) -> Accepted | None:
        """One item from `Subscriber.get`, with the subscriber's `fell_behind` read **after** it
        (`tracker.take(sub.get(t), sub.fell_behind)`), so every line dropped on this PC before
        the item is known before its `seq` is read."""
        if fell_behind > self._fell_behind:
            self.note(labels.fell_behind(fell_behind - self._fell_behind))
            self._fell_behind = fell_behind
        if item is None:
            return None
        if isinstance(item, Label):
            self.note(item)
            self._headless += item.kind == "unreadable"
            return None
        return self.see(item)

    def note(self, label: Label) -> None:
        """A label `parse` or the subscriber gave, kept for the current session."""
        if label.kind not in _NOTED:
            raise ValueError(f"only {sorted(_NOTED)} are noted, not {label.kind}")
        seen = self._account(self.current_session)
        if label.kind == "fell_behind":
            seen.fell_behind += label.count
            self._local += label.count
        else:
            seen.count(label)

    def see(self, frame: Frame) -> Accepted | None:
        """One frame: its gaps accounted for, its line decoded. `None` when the line cannot be
        read, which is labeled with why, or when it was seen before (the same `seq` of the same
        publisher), of which nothing is said."""
        envelope = frame.envelope
        self.last_received_s = frame.received_s
        heard = self._heard.get(envelope.publisher)
        if heard is not None and heard.repeats(envelope.seq):
            return None
        before, self.current_session = self.current_session, envelope.session
        seen = self._account(envelope.session)

        gap = 0
        if heard is None:
            heard = self._heard[envelope.publisher] = _Heard(-1, envelope.session)
            if envelope.seq:
                heard.gaps.append((0, envelope.seq - 1))
        elif envelope.seq > heard.last + 1:
            gap = envelope.seq - heard.last - 1
            heard.gaps = [*heard.gaps, (heard.last + 1, envelope.seq - 1)][-GAPS_KEPT:]
            here = min(gap, self._local)
            self._local -= here
            lost = gap - here - min(gap - here, self._headless)
            seen.dropped += lost
            if heard.session != envelope.session and heard.session in self._sessions:
                self._sessions[heard.session].dropped += lost
            if before != envelope.session:  # noted (`note`) in the session seen before this one
                seen.fell_behind += here
        if envelope.seq > heard.last:
            heard.last, heard.session = envelope.seq, envelope.session
        self._headless = 0
        restart = seen.publisher is not None and seen.publisher != envelope.publisher
        if restart:
            seen.restarts += 1
        seen.publisher = envelope.publisher
        seen.publishers.add(envelope.publisher)
        if envelope.demo:
            seen.demo = True

        self._forget()

        line = self._decode(frame.line, seen)
        if line is None:
            seen.unread += 1
            return None
        # Lines not read between this one and the last read: lost, or here but unreadable.
        unread, seen.unread = seen.unread, 0
        trial = line["trial_number"]
        if seen.last_trial is None:
            if trial > 1 and seen.late_join is None:
                seen.late_join = trial
        elif trial > seen.last_trial + 1:
            missing = list(range(seen.last_trial + 1, trial))
            if restart:
                seen.unseen += missing
            elif gap + unread == 0:
                seen.no_line += missing
            elif len(missing) > gap + unread:
                seen.unknown.append((len(missing) - gap - unread, seen.last_trial, trial))
        animal = animal_id(lines.subject(line))
        if animal is None:
            seen.nameless = True
        elif animal != seen.animal:
            if seen.last_trial is not None:
                seen.changes.append(trial)
            seen.animal = animal
        seen.last_trial = trial if seen.last_trial is None else max(trial, seen.last_trial)
        self.lines += 1
        return Accepted(frame=frame, line=line)

    @staticmethod
    def _decode(raw: bytes, seen: _Seen) -> dict | None:
        """Part 1 as a JSON object with a whole-number `trial_number` of 1 or more, or `None`,
        counted unreadable with why."""
        why = None
        try:
            line = read_json(raw)
        except UnicodeDecodeError:
            why = "a line that is not UTF-8"
        except UnicodeEncodeError:
            why = "a line holding half a character"
        except ValueError:
            why = "a line that is not JSON"
        except RecursionError:
            why = "a line nested too deep to read"
        else:
            if not isinstance(line, dict):
                why = "a line that is not a JSON object"
            elif "trial_number" not in line:
                why = "a line with no trial_number"
            elif (not isinstance(line["trial_number"], int)
                  or isinstance(line["trial_number"], bool) or line["trial_number"] < 1):
                why = "a line whose trial_number is not a whole number, 1 or more"
        if why is not None:
            seen.count(labels.unreadable(why))
            return None
        return line

    def partial(self, session: str | None) -> bool:
        """Whether a trial of `session` may not have been seen, or not be known to be its animal's:
        its counts are then the least they can be. True of a session never seen."""
        seen = self._sessions.get(session)
        return seen is None or bool(
            seen.late_join is not None or seen.unseen or seen.dropped or seen.fell_behind or seen.no_line
            or seen.unknown or seen.counted or (seen.nameless and seen.animal is not None))

    def labels(self, session: str | None) -> tuple[Label, ...]:
        """What `session`'s numbers must be labeled with, in a fixed order: `rig_scored` first,
        then a demo, another animal, a late join, restarts, lines lost on the network and on this PC, trials
        with no line, and what could not be read. `None` gives what arrived before any session;
        a session never seen has none."""
        seen = self._sessions.get(session)
        if seen is None:
            return ()
        said: list[Label] = [] if session is None else [labels.rig_scored()]
        if seen.demo:
            said.append(labels.demo())
        if seen.changes:
            said.append(labels.another_animal(seen.changes))
        if seen.late_join is not None:
            said.append(labels.late_join(seen.late_join))
        if seen.restarts:
            said.append(labels.restarted(seen.restarts, seen.unseen))
        if seen.dropped:
            said.append(labels.dropped(seen.dropped))
        if seen.fell_behind:
            said.append(labels.fell_behind(seen.fell_behind))
        if seen.no_line or seen.unknown:
            said.append(labels.no_line(seen.no_line, seen.unknown))
        said += seen.counted.values()
        return tuple(said)
