# wl-xonline

Each wl-xtasks task's live analyses during a session. On its own PC on the rig network it reads
the trial stream the rig publishes, runs the blocks the task's analysis declaration marks online
with wl-xgameover's own code, so live and later numbers cannot quietly disagree, and shows the results
read-only on a pane of the rig's console and on wl.works. It only shows: it raises no alerts, and
it never stops, changes or steers a session. Behavior first; neural blocks follow once a live
neural source exists.

**Status: being built.** Where the build is lives in `docs/CHECKPOINT.md`; the design is
`docs/superpowers/specs/2026-12-06-wl-xonline-design.md` and the plan
`docs/superpowers/plans/2026-12-06-wl-xonline.md`. The package's stage is what wl-orchestrator's
registry says.

## Running the live PC

```sh
wlxo run --stream tcp://RIG:PORT --stream-key READER.key --xtasks ../wl-xtasks \
         --http 0.0.0.0:PORT --token-file TOKEN
```

`--stream-key` is this reader's key file, made on the rig by `wlx trial-stream-key reader`;
`--token-file` holds the bearer token every request must carry. Both stay outside any git checkout.
It serves `GET /health`, `GET /views` and the views' figures, read-only (`wlxo run --help` lists the
settings, each default labeled). `wlxo schemas export DIR` writes `views.json`, the contract wl.works
and the console read; `docs/fixtures/` holds samples.

## Working on it

```sh
python3.13 -m venv .venv
.venv/bin/pip install -e ".[dev,test]"
.venv/bin/python -m pytest -q
```

The tests read three neighboring checkouts: `wl-xcon`, `wl-xtasks` and `wl-xsavefile`, beside this
repository or inside it, or wherever `WLXO_XCON`, `WLXO_XTASKS` and `WLXO_XSAVEFILE` point. A missing
one skips the tests that need it, unless `WLXO_REQUIRE_XCON`, `WLXO_REQUIRE_XTASKS` or
`WLXO_REQUIRE_XSAVEFILE` is `1`, as CI sets them.

Conventions for working here, human or AI, are in `CLAUDE.md`.

## License

Apache-2.0 (`LICENSE`), the same text as wl-xcon's.
