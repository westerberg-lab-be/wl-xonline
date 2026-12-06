# wl-xonline

Each wl-xtasks task's live analyses during a session. On its own PC on the rig network it reads
the trial stream the rig publishes, runs the blocks the task's analysis declaration marks online
with wl-xeval's own code, so live and later numbers cannot quietly disagree, and shows the results
read-only on a pane of the rig's console and on wl.works. It only shows: it raises no alerts, and
it never stops, changes or steers a session. Behavior first; neural blocks follow once a live
neural source exists.

**Status: scaffolded.** The package imports and holds nothing else yet. Where the build is lives in
`docs/CHECKPOINT.md`; the design is `docs/superpowers/specs/2026-12-06-wl-xonline-design.md` and
the plan `docs/superpowers/plans/2026-12-06-wl-xonline.md`. The package's stage is what
wl-orchestrator's registry says.

## Working on it

```sh
python3.13 -m venv .venv
.venv/bin/pip install -e ".[dev,test]"
.venv/bin/python -m pytest -q
```

The tests read three neighboring checkouts: `wl-xcon`, `wl-xtasks` and `wl-preproc`, beside this
repository or inside it, or wherever `WLXO_XCON`, `WLXO_XTASKS` and `WLXO_PREPROC` point. A missing
one skips the tests that need it, unless `WLXO_REQUIRE_XCON`, `WLXO_REQUIRE_XTASKS` or
`WLXO_REQUIRE_PREPROC` is `1`, as CI sets them.

Conventions for working here, human or AI, are in `CLAUDE.md`.

## License

Apache-2.0 (`LICENSE`), the same text as wl-xcon's.
