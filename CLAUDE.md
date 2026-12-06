# Working conventions — wl-xonline

These conventions bind every session (human- or AI-driven) working in this repository. They are
wl-xcon's (its `CLAUDE.md`), as they apply to a package that reads the rig's trial stream and only
shows what it computes.

## Read order before touching code
1. `docs/CHECKPOINT.md` — where the build is, what is next, and what to read. Believe it.
2. `docs/backlog.md` — what is open, one line each.
3. The design and the plan it names: `docs/superpowers/specs/2026-12-06-wl-xonline-design.md` and
   `docs/superpowers/plans/2026-12-06-wl-xonline.md` (read the plan's header, then your task).
4. `docs/pitfalls.md` — the failure modes this package is designed against.

## Rules
- **US English** everywhere (code, docs, comments).
- **Only show** (the PI, 2026-12-06). The HTTP server answers no route but `GET` and `HEAD`.
  Nothing here sends anything to the rig, connects to its command (REP) or mark socket, or raises
  an alert. It never stops, changes or steers a session. A change that would make it do any of
  these is out of scope.
- **Math lives in wl-xeval.** A live block is a wl-xeval block run on the live session. No module
  here computes a statistic of its own: where online and offline compute the same thing, the
  function lives once, in wl-xeval, so live and later numbers cannot quietly disagree. The plan's
  T5 adds `test_no_math_here`, which holds every module here to it with the parser.
- **No timing claim without a measurement.** Never state a latency, a lag, "how live" a view is,
  or a cost for this package unless a script in `tools/` measured it and the result is committed
  under `docs/measurements/`. The views carry facts, not claims: the age of the last line on this
  PC's own monotonic clock, and the number of lines seen. A default setting is labeled a default,
  never a performance claim. Literature numbers are cited with source and date.
- **Sim first.** New functionality ships with a test on wl-xcon's simulated sessions, streamed as
  the rig streams them. Nothing merges with a red suite.
- **Prove a test can fail.** `python3 tools/mutate.py --all wl_xonline/<module>.py` before
  trusting a new check; CI gates on `tools/mutation_gate.py`. Every module in `wl_xonline/` is in
  the gate's `RETURNS`, or in `EXEMPT` with a reason, or the gate refuses to run. **Read the
  harness's output, not its exit code**: `N failed` is a test noticing; `N errors in 0.8s` is not.
  **A tool that reasons about code asks the parser** (`ast`), never a pattern. Never run the
  suite, edit a test or `git add` while a sweep is in flight: the module on disk is neutered.
  The tools are wl-xcon's, copied at the commit their provenance lines name and changed only in
  the constants that name the package; `tests/test_skeleton.py` holds them to it.
- **Dependency policy.** A new dependency needs a one-line reason in `pyproject.toml`, a
  `third_party` entry in `wl.yaml`, and a line in `docs/dependencies.md` with its license read from
  the project's own files and the date read (otherwise UNVERIFIED). Prefer boring, maintained
  libraries.
- **Read the neighboring repository's source before specifying against it.** Not its README, not
  its manifest. wl-xcon's trial stream and record, wl-xeval's blocks and wl-xtasks' declarations
  are what this package is written against. pyzmq's and libzmq's behavior is cited from their own
  documentation with an as-of date, or marked UNVERIFIED.
- **Registry over README for lifecycle.** A package's stage is what `wl-orchestrator/registry/`
  says.
- **Ask, do not file.** A decision that is science-facing, animal-facing, or expensive to get wrong
  goes to the PI as a question at the moment it arises.
- **What is open lives in `docs/backlog.md`, one line per item** (`XO-NNN`). An item goes in the
  moment it is deferred, by whoever defers it; closing one removes its line in the commit that does
  the work ("closes XO-007"). A PI decision is asked, never filed there.
- **Leave the repository resumable.** A session ends by rewriting `docs/CHECKPOINT.md` in place, one
  page: where the build is, what is next, what is open with the PI. A lesson that would cost the
  next session something to rediscover goes in `docs/pitfalls.md` or the document it concerns.
- **A "not yet" comment is a dated claim about the rest of the lab.** Name what it waits for, so
  the next reader can grep it instead of believing it (`wl.yaml`'s missing `runs_on` names XO-001).
- **The lab's colors, by hex, never by word.** `"navy"` is `#000080` to every library. Navy
  `#030711`, magenta `#C9187B` (one accent per surface), teal `#12A5A1` (`#0A6E6B` on paper), paper
  `#FAF8F3`, ink `#16202E`, quiet gray `#55606F` (captions), hairline `#8894A6` (rules only, never
  text). Figure series in order: `#030711, #C9187B, #12A5A1, #452D81, #67B2EA, #6F809A`. Never write
  `#050C19` or `#0D1B33` (retired). The source is wl-style's BRAND.md §2. The console pane uses the
  console's existing CSS variables.
- **Polished visuals only** (the PI, 2026-11-20): no overlapping or clipped text in the pane, a
  figure or a mock-up. UTF-8 is declared first in any HTML, and a response carries its `charset`
  where it applies (the PI uses Safari).

## When you change what this package needs, or where it runs

`wl.yaml` is this package's own declaration to wl-orchestrator. Update it, then run:

    pip install "wl-manifest @ git+https://github.com/westerberg-lab-be/wl-manifest.git@fe624111bbba385c418ece46aecb7aa726f7f8a4" && wl-check .

| You changed | Update |
|---|---|
| a dependency on software the lab does not write | `third_party` |
| a dependency on another `wl-*` package | `requires` |
| where this software is deployed | `runs_on` |
| what a developer needs in order to work on it | `builds_on` |
| the package's stage, or what it is doing now | `lifecycle`, `status` |

`requires` is the only place an edge between two lab packages is written down where the other
package can see it. A pinned version needs a `why`.

## Branches
T0 committed the skeleton to `main` on the PI's "Approve and create the repo" (2026-12-06). Later
work builds on `build-1`, and `main` moves only on the PI's merge, by name, after review and clean
CI.

## Commit style
Imperative subject line; the body explains why when it is not obvious. The history is part of the
lab record.
