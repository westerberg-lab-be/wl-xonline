# Working conventions — wl-xlivefeed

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
- **Math lives in wl-xgameover.** A live block is a wl-xgameover block run on the live session. No module
  here computes a statistic of its own: where online and offline compute the same thing, the
  function lives once, in wl-xgameover, so live and later numbers cannot quietly disagree. `test_no_math_here`
  holds every module here to it with the parser.
- **What is unknown stays unknown.** Null, never 0 or a guess. A count that may lack a trial says so
  (`partial`), and what is not the task's or the animal's own trial is in none of its counts.
- **No timing claim without a measurement.** Never state a latency, a lag, "how live" a view is,
  or a cost for this package unless a script in `tools/` measured it and the result is committed
  under `docs/measurements/`. The views carry facts, not claims: the age of the last line on this
  PC's own monotonic clock, and the number of lines seen. A default setting is labeled a default,
  never a performance claim. Literature numbers are cited with source and date.
- **Sim first.** New functionality ships with a test on wl-xcon's simulated sessions, streamed as
  the rig streams them. Nothing merges with a red suite.
- **Prove a test can fail.** `python3 tools/mutate.py --all wl_xlivefeed/<module>.py` before
  trusting a new check; CI gates on `tools/mutation_gate.py`. Every module in `wl_xlivefeed/` is in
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
  its manifest. wl-xcon's trial stream and record, wl-xgameover's blocks and wl-xtasks' declarations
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

Update `wl.yaml` in this repository, then run:

    pip install git+https://github.com/westerberg-lab-be/wl-manifest.git && wl-check

`wl-check` reads only this repository's manifest and fails only on this
repository's faults. It never reads another package, and once installed it
never touches the network — the install is the only step that does.

`wl-manifest` is public, so it needs no credential. It is not on PyPI, and that
name is unclaimed, so `pip install wl-manifest` installs something else.

The moments that require an edit:

| You changed | Update |
|---|---|
| a dependency on software the lab does not write | `third_party` |
| a dependency on another `wl-*` package | `requires` |
| where this software is deployed | `runs_on` |
| what a developer needs in order to work on it | `builds_on` |
| the package's stage, or what it is doing now | `lifecycle`, `status` |

`requires` is the only place an edge between two lab packages is written down
where the other package can see it. The dependency itself lives in
`pyproject.toml`, which nothing outside your repository reads.

A pinned version needs a `why`. The constraint is recoverable from the code;
the reason it exists is not, and it is the only part a future reader cannot
reconstruct.

`wlo stack <machine-class>` builds a real workstation from `runs_on`,
`builds_on` and `third_party` across every package, so a wrong line here puts
wrong software on a real machine. One of the eight original manifests declared
tools its own specs said the repository does not use.

## Before you write a claim about another repository

Open that repository's own documents and read the passage you are relying on.

Every falsehood found while building the registry came from not doing this: a
status copied from a checkpoint that had gone stale, three tool dependencies
read out of a paragraph describing the manual process a tool replaces, a
quotation that appears in no source. A green test suite caught none of them.

## What the lab already learned

Other sessions have paid for lessons and built tools you may be about to rebuild.
**Before starting work in a domain**, run `wlo learn <topic>` (`wlo learn` alone
lists the topics) and read what it points to. How to get `wlo` is in the
paragraph below.

**When you pay for a lesson**, write it in this repository's learnings file, in
the same commit, and declare the file under `learnings:` in `wl.yaml`.
**When you copy a tool from another repository**, declare it under `tools:` with
`forked_from`, at the full sha you copied. **When you carry a fix into a fork, or
decide not to**, move `forked_from.commit` to the commit you reconciled with.
**When you fix a tool here**, `wlo forks` compares against `origin/main`, so it
shows nothing until the fix is there. Once the fix is on `origin/main`, run
`wlo forks --of <this slug>`; every fork listed under the tool you fixed needs
the fix carried, or a decision recorded by moving its `forked_from.commit`.

For anything beyond this repository — what a package is called elsewhere, what
a machine class needs, which `wl-*` names resolve to nothing — use a
`wl-orchestrator` checkout (`pip install -e ".[dev]"`, editable matters):

    wlo show <slug>     what a package is, and what it is called elsewhere
    wlo stack dws       what a workstation needs, and why
    wlo host <name>     what one machine needs, from wl-stack's hosts.yaml
    wlo reconcile       wl-* names in the lab's docs that resolve to nothing
    wlo check .         this repository's manifest, from an orchestrator checkout
    wlo dependents <s>  who breaks if <s> changes what it publishes
    wlo learn [topic]   what the lab already learned about a topic
    wlo forks [--of s]  copies of a tool that are behind their original

Its `docs/known-gaps.md` records what is known broken; `docs/superpowers/specs/`
holds the design and the reasoning.

## Branches
T0 committed the skeleton to `main` on the PI's "Approve and create the repo" (2026-12-06). Later
work builds on a branch, and goes to `main` once it is finished, reviewed and its CI is clean.

## Commit style
Imperative subject line; the body explains why when it is not obvious. The history is part of the
lab record.
