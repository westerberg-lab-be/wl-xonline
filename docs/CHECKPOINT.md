# CHECKPOINT — wl-xonline

Rewritten in place at the end of every session; what moved is in `git log`.

## Where the build is (2026-12-06)

**T0 to T6 of the plan, and T7's wl-xonline part, are built, on `build-1` (unpushed: XO-007).** The design
(`docs/superpowers/specs/2026-12-06-wl-xonline-design.md`, approved by the PI 2026-12-06) and the plan
(`docs/superpowers/plans/2026-12-06-wl-xonline.md`) are executed subagent-driven, one builder a task and one review
for the whole build.

- **T0**: the repository, registered in wl-orchestrator as `wl-xonline`, `scaffolded`. `tests/conftest.py` finds the
  wl-xcon, wl-xtasks, wl-xsavefile and wl-xgameover checkouts (`WLXO_XCON` and the rest override).
- **T1**: the asks, as documents: `docs/pending-wl-xgameover-amendments.md` (XE1 to XE6, built on wl-xgameover's `build-1`),
  `docs/pending-wl-works-amendments.md` (W1 to W4, **all answered by wl.works on 2026-12-06** and built here in T6) and
  `docs/pending-wl-xcon-amendments.md` (N1, N2; XO-004, XO-005).
- **T4**: `labels.py`, `stream.py` (the reader's key read here; `Subscriber`) and `tracker.py`. The tests that need
  wl-xcon's `trialstream` skip against wl-xcon `main` until its trial-stream branch merges (XO-006); point `WLXO_XCON`
  at a checkout of that branch to run them.
- **T5**: `lines.py` (a line as wl-xgameover's rig-record row) and `live.py` (`LiveRunner`: each task's `online`/`both`
  blocks with wl-xgameover's `runner.run_block`). wl-xgameover is pinned to its `build-1` at `ea73276b`.
- **T6**: the views served, and `wlxo run`.
  - `views.py`: `dump` (strict JSON), `export_schema` (`docs/schemas/views.json`, diffed in CI), `PANE_HINTS`, and the
    byte bounds stated as `x-max-bytes` (`VIEWS_MAX_BYTES`, `FIGURE_MAX_BYTES`), sized from
    `docs/measurements/dev-machine/2026-12-06-live-runner.md`.
  - `httpd.py`: `GET`/`HEAD` only (every other method a JSON 405), the bearer token on every path (one 401), the
    protocol's Part 1 `GET /health` for wl.works' new `live` lab-host kind, `GET /views`, and each figure rendered once
    for each time its block drew it. No log line holds a header, a query or a path but a route's.
  - `cli.py`: `wlxo run` (three threads; every number a flag labeled "(default, a choice, unmeasured)") and
    `wlxo schemas export`. `--quiet-after` decides "receiving", so `/health` names no session once the stream is quiet.
  - The tracker and the runner keep the `--sessions` most recent sessions (8 by default), and figures for the current
    session alone.
  - `docs/fixtures/views/` (five pop-out samples) and `docs/fixtures/health/` (two answers), made by
    `tools/sample_views.py`; `tools/measure_live.py` measured the runner on this dev Mac.
  - **XO-009, closed:** a line only appends its row; the blocks run on a refresh, at most once every `--refresh`
    seconds (5 by default) and at a session's end (`LiveRunner.refresh` and `finish`). The re-measurement is
    `docs/measurements/dev-machine/2026-12-06-live-runner.md`.
  - `tests/test_end_to_end.py`: `wlxo run` reads `wlx run --trial-stream` (no `--link`) end to end; it needs wl-xcon's
    trial stream, so it skips against wl-xcon `main` (XO-006).

- **T7 (wl-xonline's part)**: `gate.py` (`check_live`, check 10 of the integration gate) and `wlxo check TASK
    --xtasks DIR --xcon DIR --sessions DIR...`, one line, exit 0 or 1. It needs wl-xcon's trial stream (the rig's
    `frames` and a real `ZmqTrialStream` on loopback), so against wl-xcon `main` it fails naming XO-006 and its tests
    skip. `tools/measure_live.py --gate` timed one check (`docs/measurements/dev-machine/2026-12-06-live-check.md`).
    Its tests use the test declaration (`tests/fixtures/declarations/popout_live.toml`), not a wl-xtasks one.

**Running the suite here.** `../wl-xgameover` is another builder's working checkout and moves; the suite must read
wl-xgameover at the pin. A clone at the pin, put first on `PYTHONPATH` and named by `WLXO_XGAMEOVER`, does it (the editable
install's finder comes after `PYTHONPATH`).

## What is next

The rest of T7: STOP S3 (the pop-out's live blocks, asked of the PI in plain words), then his answer written into
`tasks/popout_search/analysis.toml` on a wl-xtasks branch cut from the one holding wl-xgameover's T13 declaration
(`popout-analysis`, not made yet: wl-xgameover's T13 is not built), `wlxe check`, `wlx describe --check`, and `wlxo check
popout_search`. Combine S3 with wl-xgameover's T13 STOP if both are due together. Then T8
(the console's pane, wl-xcon `live-pane`, after S1) and T9. `main` moves only on the PI's merge, by name, after the
whole-build review and clean CI.

## Open with the PI

S3 (T7) is due: which pop-out blocks run live, and what a cell of the outcome grid shows. Not yet asked.
