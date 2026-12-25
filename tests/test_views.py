"""The views as published (`wl_xlivefeed/views.py`): strict JSON, the schema `docs/schemas/views.json`
exported from the models, its byte bounds, the pane's hints, and the sample views in
`docs/fixtures/views/` that wl.works' and the console's contract tests read (with the `/health`
samples beside them in `docs/fixtures/health/`).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from wl_xgameover.report import BlockEntry, BlockNumbers

from wl_xlivefeed import httpd, views
from wl_xlivefeed.labels import Label, rig_scored
from wl_xlivefeed.views import (FigureRef, LiveBlock, PaneHint, RunnerInfo, SessionInfo, StreamState, TaskView,
                              Views)

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "docs" / "schemas"
SAMPLES = ROOT / "docs" / "fixtures" / "views"
HEALTH = ROOT / "docs" / "fixtures" / "health"
#: The sample views, by name, and the `/health` sample each gives, where one is published.
SAMPLE_NAMES = {"popout-running": "live-ok", "popout-late-join": None, "popout-demo": None,
                "popout-no-declaration": None, "popout-not-receiving": "live-degraded"}


def _refuse(constant: str):
    raise AssertionError(f"{constant} in what should be strict JSON")


def _views(*, age: float | None = 1.5, tables=None, metrics=None) -> Views:
    numbers = BlockNumbers.model_construct(
        schema_="wl-xgameover/block_numbers/1", block="outcome_grid", block_version=1, settings={},
        metrics=metrics if metrics is not None else {"n_trials": 3.0, "n_cells": 2.0},
        units={"n_trials": "trials", "n_cells": "cells"}, tables=tables or {}, notes=[])
    block = LiveBlock(entry=BlockEntry(name="outcome_grid", version=1, status="ran"), partial=False, numbers=numbers,
                      inputs=[rig_scored()],
                      figures=[FigureRef(name="grid", title="Outcomes", alt="A grid.",
                                         href="/views/popout_search/outcome_grid/grid.png")])
    return Views(runner=RunnerInfo(wl_xlivefeed_version="0.0.1", wl_xgameover_version="0.0.1"),
                 stream=StreamState(endpoint="tcp://rig:5600", receiving=True, lines=3, last_line_age_s=age),
                 session=SessionInfo(id="2027-01-14_01", subject="REFERENCE", demo=False),
                 labels=[rig_scored()], tasks=[TaskView(task="popout_search", trials_seen=3, partial=False, blocks=[block])])


def test_views_are_strict_json():
    """NaN and infinity, wherever they sit (a fact, a metric, a table's cell), are written null;
    the bytes parse with every non-JSON constant refused, and end in one newline."""
    for odd in (float("nan"), float("inf"), float("-inf")):
        data = views.dump(_views(age=odd, metrics={"n_trials": odd, "n_cells": 2.0},
                                 tables={"cells": [{"condition": "alone", "percent_correct": odd, "n": 3}]}))
        assert data.endswith(b"\n") and not data.endswith(b"\n\n")
        parsed = json.loads(data, parse_constant=_refuse)
        assert parsed["stream"]["last_line_age_s"] is None
        (task,) = parsed["tasks"]
        (block,) = task["blocks"]
        assert block["numbers"]["metrics"]["n_trials"] is None
        assert block["numbers"]["tables"]["cells"][0]["percent_correct"] is None
        assert parsed["schema"] == 1 and "schema_" not in parsed
        for word in (b"NaN", b"Infinity"):
            assert word not in data
    assert json.loads(views.dump(_views(age=2.5)))["stream"]["last_line_age_s"] == 2.5


def test_what_is_not_plain_json_is_refused():
    odd = _views(tables={"cells": [{"condition": object()}]})
    with pytest.raises((TypeError, ValueError)):
        views.dump(odd)


def test_the_exported_schema_matches_the_models(tmp_path):
    """`docs/schemas/views.json` is what the models export, byte for byte (CI runs `wlxlf schemas
    export docs/schemas` and diffs it too), and it states both byte bounds."""
    written = views.export_schema(tmp_path / "out")
    assert written == tmp_path / "out" / "views.json"
    assert written.read_bytes() == (SCHEMAS / "views.json").read_bytes(), (
        "docs/schemas/views.json is stale: run `wlxlf schemas export docs/schemas`")
    schema = json.loads(written.read_text(encoding="utf-8"))
    assert schema["x-max-bytes"] == views.VIEWS_MAX_BYTES > 0
    assert schema["$defs"]["FigureRef"]["x-max-bytes"] == views.FIGURE_MAX_BYTES > 0
    assert "VIEWS_MAX_BYTES" in schema["description"] and "engineering default" in schema["description"]
    assert schema["additionalProperties"] is False


def test_the_bounds_are_the_measured_shapes_with_headroom():
    """Each bound sits above the largest shape the measurement committed with it: a bound under a
    measured answer would refuse a pop-out session's own views."""
    (measured,) = sorted((ROOT / "docs" / "measurements").glob("*/*-live-runner.md"))
    text = measured.read_text(encoding="utf-8")
    largest_views = max(int(found.replace(",", "")) for found in re.findall(r"\*\*([\d,]+) bytes\*\*", text))
    figures = [int(line.split("|")[2].strip().replace(",", "")) for line in text.splitlines()
               if line.startswith("| `/views/")]
    assert figures, "the measurement lists no figure"
    assert views.VIEWS_MAX_BYTES >= 4 * largest_views
    assert views.FIGURE_MAX_BYTES >= 4 * max(figures)


def test_the_sample_views_validate():
    """Each sample is a `Views` the models read, written as `dump` writes it, within its bound;
    together they show what the console's look and wl.works' words are drawn from."""
    found = sorted(path.stem for path in SAMPLES.glob("*.json"))
    assert found == sorted(SAMPLE_NAMES), found
    read = {}
    for name in SAMPLE_NAMES:
        data = (SAMPLES / f"{name}.json").read_bytes()
        read[name] = sample = Views.model_validate_json(data)
        assert views.dump(sample) == data, name
        assert len(data) <= views.VIEWS_MAX_BYTES, name
    running = read["popout-running"]
    assert running.stream.receiving and running.session.id == "2027-01-14_01"
    (task,) = running.tasks
    grid = next(block for block in task.blocks if block.entry.name == "outcome_grid")
    assert grid.entry.status == "ran" and grid.pane == views.PANE_HINTS["outcome_grid"]
    assert sum(row["n"] for row in grid.numbers.tables["cells"]) == task.trials_seen
    assert [label.kind for label in grid.inputs] == ["rig_scored"]
    assert not task.partial and not grid.partial
    times = {trial.outcome: trial.rig_rt_s for trial in task.recent}
    assert len(task.recent) == views.RECENT_TRIALS < task.trials_seen == 60
    assert times["correct"] > 0 and times["no_fixation"] is None
    late = read["popout-late-join"]
    assert all(one.partial for one in (*late.tasks, *late.tasks[0].blocks))
    assert {"late_join", "dropped"} <= {label.kind for label in late.labels}
    demo = read["popout-demo"]
    assert demo.session.demo and demo.session.subject == "REFERENCE" and demo.session.id.startswith("demo-")
    assert "demo" in {label.kind for label in demo.labels}
    (bare,) = read["popout-no-declaration"].tasks
    assert bare.blocks == [] and [label.kind for label in bare.labels] == ["no_declaration"]
    assert not read["popout-not-receiving"].stream.receiving


def test_the_health_samples_are_what_the_server_answers_for_their_views():
    found = sorted(path.stem for path in HEALTH.glob("*.json"))
    assert found == sorted(name for name in SAMPLE_NAMES.values() if name), found
    for view, name in SAMPLE_NAMES.items():
        if name is None:
            continue
        sample = Views.model_validate_json((SAMPLES / f"{view}.json").read_bytes())
        data = (SAMPLES / f"{view}.json").read_bytes()
        assert json.loads((HEALTH / f"{name}.json").read_text(encoding="utf-8")) == httpd.health(
            sample, views_bytes=len(data)), name


def test_the_pane_hint_is_given_only_where_the_table_holds_its_columns():
    hint = views.PANE_HINTS["outcome_grid"]
    assert hint == PaneHint(table="cells", rows="condition", columns="target_place", value="percent_correct", n="n")
    cells = [{"condition": "alone", "target_place": 0, "percent_correct": 0.5, "n": 2}]
    numbers = _views(tables={"cells": cells}).tasks[0].blocks[0].numbers
    assert views.pane_hint("outcome_grid", numbers) == hint
    assert views.pane_hint("behavior_summary", numbers) is None
    assert views.pane_hint("outcome_grid", None) is None
    assert views.pane_hint("outcome_grid", _views(tables={}).tasks[0].blocks[0].numbers) is None
    by_set_size = [{"condition": "alone", "set_size": 4, "percent_correct": 0.5, "n": 2}]
    assert views.pane_hint("outcome_grid", _views(tables={"cells": by_set_size}).tasks[0].blocks[0].numbers) is None


# --- An answer that would be too long -------------------------------------------------------


def _long(tasks: int = 3, rows: int = 3000) -> Views:
    base = _views(tables={"cells": [{"condition": "alone", "n": 3}],
                          "over_session": [{"bin": n, "percent_correct": 0.5, "n": 50} for n in range(rows)]})
    (task,) = base.tasks
    return base.model_copy(update={"tasks": [task.model_copy(update={
        "task": f"task_{n}", "recent": [views.RecentTrial(trial_number=t, condition="c" * 40) for t in range(50)]})
        for n in range(tasks)]})


def test_what_fits_is_answered_whole():
    whole = _views()
    assert views.fit(whole) is whole and whole.left_out == []


def test_a_long_answer_leaves_out_its_longest_tables_and_says_so():
    """Over the bound the longest tables go first, whole; every count stays, and the answer says
    what is not in it."""
    long = _long()
    assert len(views.dump(long)) > views.VIEWS_MAX_BYTES
    short = views.fit(long)
    assert len(views.dump(short)) <= views.VIEWS_MAX_BYTES
    assert short.left_out == ["task_0, outcome_grid: its table over_session (3000 rows)"] + [
        f"task_{n}, outcome_grid: its table over_session (3000 rows)" for n in range(1, len(short.left_out))]
    assert 1 <= len(short.left_out) <= 3
    for had, has in zip(long.tasks, short.tasks, strict=True):
        assert has.trials_seen == had.trials_seen and has.recent == had.recent
        assert has.blocks[0].numbers.metrics == had.blocks[0].numbers.metrics
        assert has.blocks[0].numbers.tables["cells"] == had.blocks[0].numbers.tables["cells"]
    assert len(long.tasks[0].blocks[0].numbers.tables["over_session"]) == 3000  # the runner's own, untouched


def test_the_smaller_the_bound_the_more_is_left_out_and_something_is_always_answered(monkeypatch):
    """At every bound the answer is within it and says what went, down to the stream and the
    session alone; what is still there is unchanged."""
    long = _long(tasks=8, rows=100)
    long = long.model_copy(update={"labels": [Label("unreadable", "x" * 3000, count=n) for n in range(1, 9)]})
    whole, before = len(views.dump(long)), 0
    for bound in [whole - 1, *range(whole // 1000 * 1000, 2000, -1000), 1500]:
        monkeypatch.setattr(views, "VIEWS_MAX_BYTES", bound)
        short = views.fit(long)
        assert len(views.dump(short)) <= bound, bound
        assert short.left_out and short.session == long.session and short.stream == long.stream
        for has in short.tasks:
            had = next(task for task in long.tasks if task.task == has.task)
            assert (has.trials_seen, has.partial) == (had.trials_seen, had.partial)
    assert short.tasks == [] and any("8 tasks" in line for line in short.left_out)


def test_a_block_whose_table_went_is_not_laid_out_by_it(monkeypatch):
    whole = _views(tables={"cells": [{"condition": "alone", "target_place": n, "percent_correct": 0.5, "n": 3}
                                     for n in range(400)]})
    (task,) = whole.tasks
    block = task.blocks[0].model_copy(update={"pane": views.PANE_HINTS["outcome_grid"]})
    whole = whole.model_copy(update={"tasks": [task.model_copy(update={"blocks": [block]})]})
    monkeypatch.setattr(views, "VIEWS_MAX_BYTES", 5000)
    (task,) = views.fit(whole).tasks
    assert task.blocks[0].numbers.tables == {} and task.blocks[0].pane is None
