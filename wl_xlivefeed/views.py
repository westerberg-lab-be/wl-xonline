"""What the live PC publishes for wl.works and the rig's console: the models of the plan's "The
views" (its Task 5), their dump to strict JSON, their exported schema (`docs/schemas/views.json`),
their byte bounds and `PANE_HINTS` (its Task 6).

Every model forbids a key it does not name (`extra="forbid"`) and is frozen: the analysis thread
builds a new `Views` and swaps it in whole, and the HTTP threads only read it. A block's entry and
numbers are wl-xgameover's own models (`wl_xgameover.report.BlockEntry`, `BlockNumbers`), so a live block
reads as the report's block does. A label is `labels.Label`, its sentence shown as given.

**Strict JSON.** `dump` writes what `GET /views` answers: UTF-8, compact, NaN and infinity as null
(wl-xgameover's `plain_json`), anything else that is not plain JSON refused (`allow_nan=False`).

**Byte bounds** (wl.works' ask (b), answered 2026-12-06). `views.json` states `x-max-bytes` on the
answer to `GET /views` (`VIEWS_MAX_BYTES`, at its top) and on each figure's PNG (`FIGURE_MAX_BYTES`,
on `FigureRef`), so wl.works sets its caps from them. They are engineering defaults, not
measurements: each is a shape `tools/measure_live.py` measured, with headroom, as the comment on
them says. **Views over their bound are shortened, never refused** (`fit`): the longest parts are left
out whole, `left_out` says which, and every number that stays is as it was. A figure over its bound is
refused whole (`httpd.py`). The wl-xgameover models a view embeds keep their own schemas, whose `x-max-bytes` are
their files' in wl-xgameover's report tree (`numbers.json`, a figure's file), not a live answer's.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Iterator, Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, Field
from wl_xgameover.report import BlockEntry, BlockNumbers, plain_json

from wl_xlivefeed.labels import Label

#: The views' own version: it rises when a model below changes shape.
VIEWS_SCHEMA = 1

#: The schema's file, in the folder `export_schema` writes to (`docs/schemas/`).
SCHEMA_FILE = "views.json"

#: The byte bounds: engineering defaults, each a large shape `tools/measure_live.py` measured with
#: headroom (`docs/measurements/<host>/<date>-live-runner.md` holds the shapes):
#: - `GET /views`: 14,209 bytes at most over a 5000-trial pop-out session (one task, both blocks), so
#:   128 KiB is about 9 times that: room for a session of several tasks, each about that size. Measured before a task's view
#:   held its last trials (`recent`, 2026-12-25), which add to each task's size.
#: - a figure's PNG: 65,731 bytes at most (`behavior_summary`'s `over_session`, at 5000 trials), so
#:   512 KiB is about 8 times that.
#: Measured on a development Mac (`docs/measurements/dev-machine/2026-12-06-live-runner.md`); sizes
#: do not depend on the machine, but they do on wl-xgameover's figures, so a pin bump re-measures them.
VIEWS_MAX_BYTES = 128 * 1024
FIGURE_MAX_BYTES = 512 * 1024


def _bounded(name: str, bound: int, what: str, over: str) -> dict:
    return {"x-max-bytes": bound, "description": (
        f"{what} At most {bound} bytes ({name}, an engineering default sized from measured shapes): {over}")}


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


#: How many of a task's last trials a view shows: an engineering default, as many as the lab's
#: declarations' "last n" (`behavior_summary`'s `last_n`, 50).
RECENT_TRIALS = 50


class RunnerInfo(_Model):
    """What ran the live blocks: this package's and wl-xgameover's versions, and the wl-xtasks commit
    whose declarations were read (None where it is not known)."""

    wl_xlivefeed_version: str
    wl_xgameover_version: str
    xtasks_commit: str | None = None


class StreamState(_Model):
    """The trial stream as the live PC sees it. `last_line_age_s` is the age of the last line on
    the live PC's own monotonic clock: a fact about this PC, not a latency."""

    endpoint: str
    receiving: bool
    publisher: str | None = None
    stream_schema: int | None = None
    lines: int
    last_line_age_s: float | None = None


class SessionInfo(_Model):
    """The session the views are of: its id as the rig names it, its animal (None where no line
    said), and whether the rig says it is a demo. When a session's lines name another animal, this is
    the last named, and the tasks are its own."""

    id: str
    subject: str | None = None
    demo: bool


class FigureRef(_Model):
    """A block's figure, fetched as PNG at `href` (`/views/<task>/<block>/<figure>.png`)."""

    model_config = ConfigDict(json_schema_extra=_bounded(
        "FIGURE_MAX_BYTES", FIGURE_MAX_BYTES, "A block's figure: its name, title, alt text and the path its PNG "
        "is fetched at, behind the same bearer token; the bound is the PNG's.",
        "the live PC refuses a larger one whole, never cutting it."))

    name: str
    title: str
    alt: str
    href: str


class FigureKey(NamedTuple):
    """Which drawing a figure is, so whose: the session and the animal as the views' `session.id` and
    `session.subject` name them, the task, the block, the figure, and how many of the task's rows the
    block had when it drew it. A figure's answer names its owner from this alone (`httpd.py`)."""

    session: str
    subject: str | None
    task: str
    block: str
    name: str
    taken: int


class PaneHint(_Model):
    """How the console's pane lays out a block's table: which `table`, its `rows` and `columns`
    keys, the `value` shown in a cell and its count `n`."""

    table: str
    rows: str
    columns: str
    value: str
    n: str


class LiveBlock(_Model):
    """One live block: wl-xgameover's entry and numbers for it, the labels on what it was run on
    (`inputs`, the session's as they stand now), its figures, and how the pane lays it out (None: its metrics alone)."""

    entry: BlockEntry
    numbers: BlockNumbers | None = None
    partial: bool = Field(description=(
        "Whether a trial of the session may not have been seen, as its task says: every count and total in its "
        "numbers is then shown as \"at least\", and every share is over the trials seen."))
    inputs: list[Label] = Field(default_factory=list)
    figures: list[FigureRef] = Field(default_factory=list)
    pane: PaneHint | None = None


class RecentTrial(_Model):
    """One trial as the rig's line gives it. Nothing here is computed: `rig_rt_s` is the rig's own."""

    trial_number: int
    condition: str = Field(description="The trial's condition; empty where it has none.")
    outcome: str | None = Field(None, description="The rig's own online scoring; null where the rig gave none.")
    rig_rt_s: float | None = Field(None, description=(
        "The rig's own online estimate of the reaction time, in seconds, counted in display frames; nobody has "
        "measured how good it is, and the session's reaction times are the offline ones. Show it as the rig's "
        "estimate. Null where the trial has none (no go, no response, a break before the answer, a catch trial), "
        "never 0. What it runs from and to is the task's own, so compare it within one task only."))


class TaskView(_Model):
    """One task of the session, for the animal `session.subject` names: its declaration's version
    (None with none read), the trials seen, what is said of the task itself (`no_declaration`,
    `declaration_refused`, `no_live_blocks`), its last trials, and its live blocks as last run."""

    task: str
    declaration_version: str | None = None
    trials_seen: int = Field(description=(
        "The task's own trials seen, of this animal. A block's numbers are of those seen when it last ran."))
    partial: bool = Field(description=(
        "Whether a trial of the session may not have been seen (joined late, lines lost or unreadable, a trial that "
        "wrote no line): every count here is then shown as \"at least\". The labels say why."))
    calibration_trials: int | None = Field(0, description=(
        "Dots of the eye calibration shown again partway through the task's runs: in no count of the task. Null, "
        "not known, while dots were seen of a run no trial has yet said the task of."))
    uncounted_trials: int = Field(0, description=(
        "Trials ended because another animal came to the screen: they count for neither animal, so in no other "
        "count here."))
    recent: list[RecentTrial] = Field(default_factory=list, description=(
        f"The last {RECENT_TRIALS} of the trials seen, oldest first."))
    labels: list[Label] = Field(default_factory=list)
    blocks: list[LiveBlock] = Field(default_factory=list)


class Views(_Model):
    """Everything the live PC serves at once."""

    model_config = ConfigDict(json_schema_extra=_bounded(
        "VIEWS_MAX_BYTES", VIEWS_MAX_BYTES, "What a live-analysis PC answers on GET /views: the trial stream as "
        "it sees it, the session it is receiving, what every number must be labeled with, and each task's live "
        "blocks, run by wl-xgameover's own code on the trials seen. A live view, never the session's report. The "
        "wl-xgameover models it embeds keep their own schemas, whose bounds are their files' in wl-xgameover's report "
        "tree, not this answer's.",
        "from a longer one the live PC leaves out the longest parts, and `left_out` says which."))

    schema_: Literal[1] = Field(VIEWS_SCHEMA, alias="schema")
    runner: RunnerInfo
    stream: StreamState
    session: SessionInfo | None = None
    labels: list[Label] = Field(default_factory=list)
    tasks: list[TaskView] = Field(default_factory=list)
    left_out: list[str] = Field(default_factory=list, description=(
        "What this answer leaves out to stay within its bound, a sentence each, to be shown; empty when nothing is. "
        "Every number still here is as it was."))


#: How the console's pane lays out a block's table, by block name. A block without a hint, or
#: whose table lacks a column its hint names (its settings chose others), shows its metrics only.
PANE_HINTS: Mapping[str, PaneHint] = MappingProxyType({
    "outcome_grid": PaneHint(table="cells", rows="condition", columns="target_place", value="percent_correct",
                             n="n"),
})


def pane_hint(name: str, numbers: BlockNumbers | None) -> PaneHint | None:
    """Block `name`'s hint from `PANE_HINTS`, when its numbers hold the hint's table with every
    column the hint names in each row; None otherwise, so the pane never guesses a layout."""
    hint = PANE_HINTS.get(name)
    if hint is None or numbers is None or hint.table not in numbers.tables:
        return None
    wanted = {hint.rows, hint.columns, hint.value, hint.n}
    if not all(wanted <= set(row) for row in numbers.tables[hint.table]):
        return None
    return hint


def dump(views: Views) -> bytes:
    """`views` as strict JSON bytes, as `GET /views` answers them: UTF-8, compact, a newline at the
    end. A missing number is null, never NaN or infinity; anything that is not plain JSON raises."""
    data = plain_json(views.model_dump(mode="json", by_alias=True))
    return (json.dumps(data, allow_nan=False, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def _size(part: object) -> int:
    return len(json.dumps(plain_json(part), ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _shorter(views: Views) -> Iterator[Views]:
    """`views` with more and more left out, each saying what: the longest of the blocks' tables, the last
    trials and the blocks' own copies of the labels, one at a time; then each task's blocks, the longest
    first; then every label; then the tasks."""
    tasks, left_out = list(views.tasks), []

    def shown(**kept) -> Views:
        return views.model_copy(update={"tasks": list(tasks), "left_out": list(left_out), **kept})

    parts = []
    for at, task in enumerate(tasks):
        parts.append((_size([trial.model_dump() for trial in task.recent]), at, None, None,
                      f"{task.task}: its last {len(task.recent)} trials"))
        for which, block in enumerate(task.blocks):
            where = f"{task.task}, {block.entry.name}"
            parts.append((_size([dataclasses.asdict(label) for label in block.inputs]), at, which, None,
                          f"{where}: its copy of the session's labels"))
            parts += [(_size(rows), at, which, name, f"{where}: its table {name} ({len(rows)} rows)")
                      for name, rows in (block.numbers.tables if block.numbers else {}).items()]
    for _, at, which, name, said in sorted(parts, key=lambda part: -part[0]):
        if which is None:
            tasks[at] = tasks[at].model_copy(update={"recent": []})
        else:
            blocks = list(tasks[at].blocks)
            block = blocks[which]
            if name is None:
                blocks[which] = block.model_copy(update={"inputs": []})
            else:
                numbers = block.numbers.model_copy(update={"tables": {
                    other: rows for other, rows in block.numbers.tables.items() if other != name}})
                blocks[which] = block.model_copy(update={"numbers": numbers,
                                                         "pane": pane_hint(block.entry.name, numbers)})
            tasks[at] = tasks[at].model_copy(update={"blocks": blocks})
        left_out.append(said)
        yield shown()
    left_out = ["every task's last trials, and every block's tables and copy of the labels"]
    sizes = [_size([block.model_dump(mode="json") for block in task.blocks]) for task in tasks]
    for at in sorted(range(len(tasks)), key=lambda at: -sizes[at]):
        left_out.append(f"{tasks[at].task}: its {len(tasks[at].blocks)} blocks")
        tasks[at] = tasks[at].model_copy(update={"blocks": []})
        yield shown()
    tasks = [task.model_copy(update={"labels": []}) for task in tasks]
    left_out = [f"every task's last trials and blocks, and every label ({len(views.labels)} of the session's)"]
    yield shown(labels=[])
    left_out = [f"the {len(tasks)} tasks, and every label ({len(views.labels)} of the session's)"]
    yield shown(labels=[], tasks=[])


def fit(views: Views) -> Views:
    """`views` as `GET /views` answers them: themselves when their dump is within `VIEWS_MAX_BYTES`, else
    with as little left out as brings it there, the longest parts first, and `left_out` saying what."""
    if len(dump(views)) <= VIEWS_MAX_BYTES:
        return views
    for short in _shorter(views):
        if len(dump(short)) <= VIEWS_MAX_BYTES:
            break
    return short


def schema() -> dict:
    """The views' JSON Schema, as exported."""
    return Views.model_json_schema(by_alias=True)


def schema_text() -> str:
    """The views' JSON Schema as the exported file's text: sorted, indented, a newline at the end."""
    return json.dumps(schema(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def export_schema(directory: Path | str) -> Path:
    """Write the views' JSON Schema to `directory`/`SCHEMA_FILE`, making the folder; its path."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory.joinpath(SCHEMA_FILE)
    path.write_text(schema_text(), encoding="utf-8")
    return path
