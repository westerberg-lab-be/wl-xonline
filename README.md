# wl-xlivefeed

Each wl-xtasks task's live analyses during a session. On its own PC on the rig network it reads
the trial stream the rig publishes, runs the blocks the task's analysis declaration marks online
with wl-xgameover's own code, so live and later numbers cannot quietly disagree, and shows the results
read-only on a pane of the rig's console and on wl.works. It only shows: it raises no alerts, and
it never stops, changes or steers a session. Behavior first; neural blocks follow once a live
neural source exists.

**Status: active.** Build 1, the behavior blocks, is done; the live PC is not bought yet. The package
was wl-xonline until 2026-12-25. Where the build is lives in `docs/CHECKPOINT.md`; the design is
`docs/superpowers/specs/2026-12-06-wl-xonline-design.md` and the plan
`docs/superpowers/plans/2026-12-06-wl-xonline.md`. The package's stage is what wl-orchestrator's
registry says.

## Running the live PC

```sh
wlxlf run --stream tcp://RIG:PORT --stream-key READER.key --xtasks ../wl-xtasks \
         --http 0.0.0.0:PORT --token-file TOKEN
```

`--stream-key` is this reader's key file, made on the rig by `wlx trial-stream-key reader`;
`--token-file` holds the bearer token every request must carry. Both stay outside any git checkout.
The views are plain HTTP, the token too, so serve them on the lab's own network only.
It serves `GET /health`, `GET /views` and the views' figures, read-only (`wlxlf run --help` lists the
settings, each default labeled). `wlxlf schemas export DIR` writes `views.json`, the contract wl.works
and the console read; `docs/fixtures/` holds samples.

## Working on it

```sh
python3.13 -m venv .venv
.venv/bin/pip install -e ".[dev,test]"
.venv/bin/python -m pytest -q
```

The tests read four neighboring checkouts: `wl-xcon`, `wl-xtasks`, `wl-xsavefile`, and `wl-xgameover` at
the commit `pyproject.toml` pins, beside this repository or inside it, or wherever `WLXLF_XCON`,
`WLXLF_XTASKS`, `WLXLF_XSAVEFILE` and `WLXLF_XGAMEOVER` point. A missing one skips the tests that need it,
unless `WLXLF_REQUIRE_XCON`, `WLXLF_REQUIRE_XTASKS`, `WLXLF_REQUIRE_XSAVEFILE` or
`WLXLF_REQUIRE_XGAMEOVER` is `1`, as CI sets them.

Conventions for working here, human or AI, are in `CLAUDE.md`.

## License

Apache-2.0 (`LICENSE`), the same text as wl-xcon's.
