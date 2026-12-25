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
them says. The server refuses an answer over its bound whole, naming it, and never cuts it
(`httpd.py`). The wl-xgameover models a view embeds keep their own schemas, whose `x-max-bytes` are
their files' in wl-xgameover's report tree (`numbers.json`, a figure's file), not a live answer's.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Literal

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


def _bounded(name: str, bound: int, what: str) -> dict:
    return {"x-max-bytes": bound, "description": (
        f"{what} At most {bound} bytes ({name}, an engineering default sized from measured shapes): the "
        "live PC refuses a larger answer whole, never cutting it.")}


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
        "is fetched at, behind the same bearer token; the bound is the PNG's."))

    name: str
    title: str
    alt: str
    href: str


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
    (`inputs`), its figures, and how the pane lays it out (None: its metrics alone)."""

    entry: BlockEntry
    numbers: BlockNumbers | None = None
    partial: bool = Field(description=(
        "Whether a trial of the session may not have been seen when the block ran: every count and total in its "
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
    calibration_trials: int = Field(0, description=(
        "Dots of the eye calibration shown again partway through the task's runs: in no count of the task."))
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
        "tree, not this answer's."))

    schema_: Literal[1] = Field(VIEWS_SCHEMA, alias="schema")
    runner: RunnerInfo
    stream: StreamState
    session: SessionInfo | None = None
    labels: list[Label] = Field(default_factory=list)
    tasks: list[TaskView] = Field(default_factory=list)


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
