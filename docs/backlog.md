# Backlog

Every open idea and to-do for wl-xonline (the Python package `wl_xonline`), one line each. It holds only what is open: git history is the record of what closed. **The reasoning stays where it arose** (a spec, a plan, a review) and is linked, never restated here.

**Rules.**
1. **An item goes in at the moment it is deferred**, by whoever defers it: a session, a review ruling, a PI request to discuss something later.
2. **When a plan finishes, its ledger's open deferred findings move here before the ledger is deleted** (`.superpowers/sdd/<plan>/progress.md` is git-ignored and dies with the plan).
3. **Closing an item removes its line**, in the commit that does the work, whose message names the ID ("closes XO-007"). IDs are never reused.
4. **Not for decisions.** A question that is the PI's to decide is asked when it arises (CLAUDE.md, "Ask, do not file"), never queued here.
5. **Session start reads it**, after `docs/CHECKPOINT.md`, which points here.

**Adding one.** Take the next free ID below and raise it by one in the same commit. Write one line in the section of its kind:
`- **XO-NNN** <title, one sentence> — <date it arose, YYYY-MM-DD>, <link to where> — waits on: <what must happen first, or nothing>`
No ` — ` inside a field. Link a section, not a file, where one exists. `tests/test_backlog.py` enforces the shape.

**Finding one.** Grep the ID, a block, a repository (`wl-xcon`) or a file. The sections: brainstorms the PI asked to have later; features no plan covers yet; defects and review findings deliberately not fixed; debt; anything that needs the rig or other hardware; and asks of, or waits on, other repositories.

**Next free ID: XO-010.**

## Brainstorms queued for the PI

## Features not yet planned

## Deferred defects

## Debt

## Needs the rig

## Waiting on another repository

- **XO-001** Declare `runs_on` in `wl.yaml` once the live-analysis PC has a machine class in wl-stack. — 2026-12-06, [the design's Goal 3](superpowers/specs/2026-12-06-wl-xonline-design.md#goals) — waits on: the PI's procurement of the live-analysis PC, and its machine class in wl-stack
- **XO-004** Design the trial-aligned neural live output for neurofeatd and rhxfeatd. — 2026-12-06, [N1](pending-wl-xcon-amendments.md#n1-a-neural-live-format-for-whoever-builds-neurofeatd-and-rhxfeatd) — waits on: a measurement of the recording PCs' headroom with that output running
- **XO-005** Get the chosen array object written in the trial line. — 2026-12-06, [N2](pending-wl-xcon-amendments.md#n2-the-chosen-object) — waits on: wl-xcon and wl-preproc accepting a record addition
- **XO-006** Set `WLXO_REQUIRE_TRIAL_STREAM=1` in CI's test and mutation jobs, so the trial stream's tests can no longer skip. — 2026-12-06, [the trialstream fixture](../tests/conftest.py) — waits on: the PI's merge of wl-xcon's trial-stream branch into its main
- **XO-007** Repin wl-xeval to a commit on its main in `pyproject.toml`, `wl.yaml` and CI, then push build-1 for CI. — 2026-12-06, [the pin's test](../tests/test_skeleton.py) — waits on: the PI's merge of wl-xeval's build-1 into its main
- **XO-008** Tell wl-xeval that `render_png`'s same-bytes promise holds for a figure's first rendering only. — 2026-12-06, [P6](pitfalls.md#p6-a-figures-png-is-its-first-rendering) — waits on: the controller relaying it to wl-xeval
- **XO-009** Stop a line's cost growing with the trials seen: each `LiveRunner.add` rebuilds the task's rows and reruns its blocks (a median 1.28 s a line over lines 4901 to 5000 at `every_trials` 1, on the dev Mac under load). Choose between rebuilding rows incrementally and a larger default `every_trials`. — 2026-12-06, [the measurement](measurements/dev-machine/2026-12-06-live-runner.md) — waits on: the controller placing it in the plan
