# CHECKPOINT — wl-xonline

Rewritten in place at the end of every session; what moved is in `git log`.

## Where the build is (2026-12-06)

**T0 of the plan is done: the repository exists and holds its skeleton.** The package `wl_xonline`
imports and holds only `__version__ = "0.0.1"`. Created public under westerberg-lab-be on the PI's
"Approve and create the repo" (2026-12-06) and registered in wl-orchestrator as `wl-xonline`,
`scaffolded`.

- **The design** (approved by the PI, 2026-12-06):
  `docs/superpowers/specs/2026-12-06-wl-xonline-design.md`.
- **The plan**: `docs/superpowers/plans/2026-12-06-wl-xonline.md`, executed subagent-driven, one
  builder a task and one review for the whole build. Both moved here from wl-xcon's
  `base-analyses` branch at T0.
- **The tests**: `tests/test_skeleton.py` (the package imports, the license is wl-xcon's, no
  retired navy or color word, the manifest names this package, and the mutation tools differ from
  wl-xcon's only in the constants that name the package) and `tests/test_backlog.py` (wl-xcon's,
  with `XO-` IDs). `tests/conftest.py` finds the wl-xcon, wl-xtasks and wl-preproc checkouts, puts
  wl-xcon and wl-preproc on `sys.path`, and gives every later task `xcon_root`, `xtasks_root` and
  `preproc_root`.
- **CI** (`.github/workflows/ci.yml`): pytest on 3.11 and 3.13 with all three checkouts required,
  the mutation gate on changed modules each push, the full sweep nightly.
  `.github/workflows/manifest.yml` runs `wl-check` at wl-manifest's pinned commit.
- **`wl.yaml` has no `runs_on`**: the live-analysis PC has no machine class in wl-stack yet
  (XO-001). It consumes `trial-stream`, which no package publishes until wl-xcon's T3 lands, so
  `wlo validate` warns V014 until then.

## What is next

**T1 is written (2026-12-06, branch `build-1`): the asks, as documents.**
`docs/pending-wl-xeval-amendments.md` (XE1 to XE6), `docs/pending-wl-works-amendments.md` (W1 to W4) and
`docs/pending-wl-xcon-amendments.md` (N1, N2), each marked drafted, not yet sent; the controller relays them.
`tests/test_docs.py` holds their shape, and `docs/backlog.md` (XO-003 to XO-005) holds what each waits on.
XE1 to XE6 are built on wl-xeval's `build-1`.

**T4 is built (2026-12-06, `build-1`): the stream and its labels.** `wl_xonline/labels.py` (the design's
kinds, one sentence builder each), `wl_xonline/stream.py` (`parse`, the reader's key read here as
wl-xcon's `read_reader_key` reads it, and `Subscriber`, a SUB thread that never blocks on the analysis) and
`wl_xonline/tracker.py` (late joins, lines lost on the network, trials with no line, restarts, lines
dropped on this PC, unreadable messages, demo). The live PC reads the reader's key file itself, so wl-xcon
is never a runtime dependency; `tests/test_stream_contract.py` pins the two readers together and streams
a 60-trial simulated pop-out session through wl-xcon's real `ZmqTrialStream`. Those tests and
`tests/test_tracker.py` need wl-xcon's `trialstream`, which is on its `trial-stream` branch: point
`WLXO_XCON` at a checkout of it to run them. Against wl-xcon `main` they skip, until CI sets
`WLXO_REQUIRE_TRIAL_STREAM=1` after the merge (XO-006).

**T5 is built (2026-12-06, `build-1`): the live blocks.** `wl_xonline/lines.py` makes each trial line the row
wl-xeval's rig-record reader makes of it (`tests/test_lines.py` holds them equal, column by column, on the six
sessions wl-xeval's tests copied) and the rows seen a `SessionView` of source `live_stream`;
`wl_xonline/live.py` (`LiveRunner`) reads each task's declaration once per session, runs its `online` and
`both` blocks with wl-xeval's own `runner.run_block` every `every_trials` lines, and says on the task's view
when there is no declaration, a refused one or no live block. `wl_xonline/views.py` holds the views' models
(T6 adds their dump, schema and `PANE_HINTS`). wl-xeval is a dependency pinned to its `build-1` at
`ea73276b`; its checkout at the pin (`../wl-xeval`, or `WLXO_XEVAL`) gives the tests its session records.
**`build-1` stays unpushed** until that pin is on wl-xeval's `main` (XO-007): CI cannot install it before.

Next: T6 (serving the views, `wlxo run`). `main` moves only on the PI's merge, by name, after the
whole-build review and clean CI.

## Open with the PI

Nothing from T0 or T1. W4 (where the live PC's address and token live) is wl.works' to answer. The plan's "STOP points for the PI" section lists where the build stops for him.
