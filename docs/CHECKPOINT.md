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
`tests/test_docs.py` holds their shape, and `docs/backlog.md` (XO-002 to XO-005) holds what each waits on.
Next: T2 and T3 on wl-xcon's `trial-stream` branch, and T4 here. T5 waits on XE1 to XE6 being built on wl-xeval.
`main` moves only on the PI's merge, by name, after the whole-build review and clean CI.

## Open with the PI

Nothing from T0 or T1. W4 (where the live PC's address and token live) is wl.works' to answer. The plan's "STOP points for the PI" section lists where the build stops for him.
