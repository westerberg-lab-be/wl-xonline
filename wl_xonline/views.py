"""What the live PC publishes for wl.works and the rig's console: the models of the plan's "The
views", and nothing else yet (the plan's Task 5). Task 6 adds their dump to strict JSON, their
exported schema (`docs/schemas/views.json`) and `PANE_HINTS`.

Every model forbids a key it does not name (`extra="forbid"`) and is frozen: the analysis thread
builds a new `Views` and swaps it in whole, and the HTTP threads only read it. A block's entry and
numbers are wl-xeval's own models (`wl_xeval.report.BlockEntry`, `BlockNumbers`), so a live block
reads as the report's block does. A label is `labels.Label`, its sentence shown as given.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from wl_xeval.report import BlockEntry, BlockNumbers

from wl_xonline.labels import Label

#: The views' own version: it rises when a model below changes shape.
VIEWS_SCHEMA = 1


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


class RunnerInfo(_Model):
    """What ran the live blocks: this package's and wl-xeval's versions, and the wl-xtasks commit
    whose declarations were read (None where it is not known)."""

    wl_xonline_version: str
    wl_xeval_version: str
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
    said), and whether the rig says it is a demo."""

    id: str
    subject: str | None = None
    demo: bool


class FigureRef(_Model):
    """A block's figure, fetched as PNG at `href` (`/views/<task>/<block>/<figure>.png`)."""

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
    """One live block: wl-xeval's entry and numbers for it, the labels on what it was run on
    (`inputs`), its figures, and how the pane lays it out (None: its metrics alone)."""

    entry: BlockEntry
    numbers: BlockNumbers | None = None
    inputs: list[Label] = Field(default_factory=list)
    figures: list[FigureRef] = Field(default_factory=list)
    pane: PaneHint | None = None


class TaskView(_Model):
    """One task of the session: its declaration's version (None with none read), the trials seen,
    what is said of the task itself (`no_declaration`, `declaration_refused`, `no_live_blocks`),
    and its live blocks as last run."""

    task: str
    declaration_version: str | None = None
    trials_seen: int
    labels: list[Label] = Field(default_factory=list)
    blocks: list[LiveBlock] = Field(default_factory=list)


class Views(_Model):
    """Everything the live PC serves at once."""

    schema_: Literal[1] = Field(VIEWS_SCHEMA, alias="schema")
    runner: RunnerInfo
    stream: StreamState
    session: SessionInfo | None = None
    labels: list[Label] = Field(default_factory=list)
    tasks: list[TaskView] = Field(default_factory=list)
