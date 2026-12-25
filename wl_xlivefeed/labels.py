"""What every live number is labeled with: what the live PC did not see, could not read, or should
not read as an animal's (the plan's design, "Labels").

A `Label` is a plain sentence the pane and wl.works show as given, with the trials it names and a
count where it counts something. Each kind has one builder here, so a sentence is written once.
`LABEL_KINDS` is the design's table, pinned by `tests/test_tracker.py`.

The kinds the tracker gives (`tracker.py`) are `rig_scored`, `late_join`, `dropped`, `no_line`,
`restarted`, `unreadable`, `fell_behind`, `stream_schema`, `demo` and `another_animal`. `no_declaration`,
`declaration_refused` and `no_live_blocks` are the live runner's (`live.py`), each said of one task.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

#: The most trials a label names, and the most runs of trials, gaps or problems its sentence spells
#: out: engineering defaults. A long session's label would otherwise outgrow the answer it is in; a
#: label says how many it does not name, and its `count` is always of all.
TRIALS_NAMED = 50
RUNS_NAMED = 20
#: The most characters of one problem of a refused declaration.
PROBLEM_CHARS = 300

#: The design's table of kinds, exactly, and `another_animal` (2026-12-25).
LABEL_KINDS = frozenset({
    "rig_scored", "late_join", "dropped", "no_line", "restarted", "unreadable", "fell_behind",
    "stream_schema", "no_declaration", "declaration_refused", "no_live_blocks", "demo", "another_animal",
})


@dataclass(frozen=True)
class Label:
    """One thing a live view must say: its `kind` (one of `LABEL_KINDS`), the sentence shown
    (`text`), the trials it names (the first `TRIALS_NAMED`), how many of what it counts, and how many
    more trials it is about than it names."""

    kind: str
    text: str
    trials: tuple[int, ...] = ()
    count: int = 0
    trials_left_out: int = 0

    def __post_init__(self) -> None:
        if self.kind not in LABEL_KINDS:
            raise ValueError(f"a label's kind is one of {sorted(LABEL_KINDS)}, not {self.kind!r}")


def _plural(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def spans(trials: Iterable[int]) -> str:
    """`trials`, sorted, written as runs: "trial 11", "trials 1-40", "trials 11-12, 15-16, 20";
    of more than `RUNS_NAMED` runs the first, and how many trials more."""
    ordered = sorted(set(trials))
    runs: list[list[int]] = []
    for trial in ordered:
        if runs and trial == runs[-1][1] + 1:
            runs[-1][1] = trial
        else:
            runs.append([trial, trial])
    written = ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in runs[:RUNS_NAMED])
    if len(runs) > RUNS_NAMED:
        written += f" and {len(ordered) - ordered.index(runs[RUNS_NAMED][0])} more"
    return f"{'trial' if len(ordered) == 1 else 'trials'} {written}"


def rig_scored() -> Label:
    """Every task's: the outcomes the live PC reads are the rig's own online scoring."""
    return Label("rig_scored", "outcomes are the rig's online scoring")


def late_join(first: int) -> Label:
    """The first line seen of a session was trial `first`: trials 1 to `first - 1` not seen."""
    unseen = range(1, first)
    said = f"trials 1-{first - 1}" if first > 2 else "trial 1"
    return Label("late_join", f"joined at trial {first}; {said} not seen", tuple(unseen[:TRIALS_NAMED]), len(unseen),
                 len(unseen[TRIALS_NAMED:]))


def dropped(count: int) -> Label:
    """`count` lines missing from one publisher's `seq`: lost on the network."""
    return Label("dropped", f"{_plural(count, 'line', 'lines')} lost on the network",
                 count=count)


def no_line(trials: Iterable[int], unknown: Iterable[tuple[int, int, int]] = ()) -> Label:
    """Trials that wrote no line: `trials`, each named where the stream says so (a gap in
    `trial_number` with `seq` unbroken), and in `unknown` each `(how many, after, before)` gap
    where more trials are missing than lines were lost or unreadable, so that many wrote none and which is not
    known."""
    named = tuple(sorted(set(trials)))
    parts = [f"{spans(named)} wrote no line"] if named else []
    total = len(named)
    unknown = list(unknown)
    for count, after, before in unknown[:RUNS_NAMED]:
        between = spans(range(after + 1, before))
        parts.append(f"{count} of {between} wrote no line; which is unknown, as lines were also "
                     f"lost or unreadable there")
        total += count
    if rest := unknown[RUNS_NAMED:]:
        more = 0
        for count, _, _ in rest:
            more += count
        parts.append(f"{_plural(more, 'more trial', 'more trials')} in "
                     f"{_plural(len(rest), 'other gap', 'other gaps')} wrote no line")
        total += more
    return Label("no_line", "; ".join(parts), named[:TRIALS_NAMED], total, len(named[TRIALS_NAMED:]))


def restarted(count: int, unseen: Iterable[int] = ()) -> Label:
    """The rig's stream restarted `count` times within a session (a new publisher for it), and
    the trials missing across a restart, which neither stream's `seq` can account for."""
    unseen = tuple(sorted(set(unseen)))
    text = "the rig's stream restarted" + ("" if count == 1 else f" {count} times")
    if unseen:
        text += f"; {spans(unseen)} not seen across it"
    return Label("restarted", text, unseen[:TRIALS_NAMED], count, len(unseen[TRIALS_NAMED:]))


def unreadable(why: str, count: int = 1) -> Label:
    """`count` messages or lines that could not be read, all for one reason, `why`."""
    return Label("unreadable", f"unreadable: {why}", count=count)


def fell_behind(count: int) -> Label:
    """`count` lines the live PC's own queue had no room for."""
    return Label("fell_behind",
                 f"{_plural(count, 'line', 'lines')} dropped on this PC: its analysis fell behind",
                 count=count)


def stream_schema(schema: object, publisher: object, reads: int, count: int = 1) -> Label:
    """`count` messages of a stream schema this runner does not read, from `publisher`."""
    who = (f"publisher {publisher}" if isinstance(publisher, str) and publisher
           else "a publisher that names none")
    return Label("stream_schema",
                 f"stream schema {schema} from {who}: this runner reads schema {reads}, so "
                 f"nothing of it was read", count=count)


def demo() -> Label:
    """The rig says the session is a demo: the gaze is a person's mouse, not an animal's eye."""
    return Label("demo", "a demo session: its gaze is a mouse on the demo page, not an animal's eye")


def another_animal(trials: Iterable[int]) -> Label:
    """The session's lines named another animal from each of `trials` on."""
    trials = tuple(trials)
    more = len(trials[RUNS_NAMED:])
    text = (f"another animal from trial {trials[0]}" if len(trials) == 1 else
            f"the animal changed {len(trials)} times, at trials {', '.join(map(str, trials[:RUNS_NAMED]))}"
            + (f" and {more} more" if more else ""))
    return Label("another_animal", f"{text}: only the trials of the animal named are counted", trials[:TRIALS_NAMED],
                 len(trials), len(trials[TRIALS_NAMED:]))


def no_declaration(why: str) -> Label:
    """The task has no declaration the live runner can read, and `why`."""
    return Label("no_declaration", f"no analysis declaration: {why}, so nothing runs live")


def declaration_refused(path: str, lines: Iterable[str]) -> Label:
    """The task's declaration at `path` (relative to wl-xtasks) is refused, with one line per
    problem as wl-xgameover's checks give them."""
    lines = tuple(lines)
    said = [line if len(line) <= PROBLEM_CHARS else line[:PROBLEM_CHARS] + "..." for line in lines[:RUNS_NAMED]]
    if more := len(lines[RUNS_NAMED:]):
        said.append(f"and {more} more")
    return Label("declaration_refused", f"{path} is refused, so nothing runs live: {'; '.join(said)}",
                 count=len(lines))


def no_live_blocks(path: str) -> Label:
    """The task's declaration at `path` marks no block `online` or `both`."""
    return Label("no_live_blocks", f"{path} marks no block online or both, so nothing runs live")
