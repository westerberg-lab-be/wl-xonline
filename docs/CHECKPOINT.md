# CHECKPOINT — wl-xlivefeed

Rewritten in place at the end of every session; what moved is in `git log`.

## Where the build is (2026-12-25)

**Build 1 is done and merged (2026-12-25): T0 to T6 of the plan and T7's check 10.** The package was wl-xonline until
2026-12-25: `wl_xlivefeed`, `wlxlf` and `WLXLF_` are the names now, the dated plan, spec, asks and measurements keep the
old ones, and the backlog's IDs stay XO. The live PC is not bought (XO-001).

- **The design** (approved by the PI 2026-12-06): `docs/superpowers/specs/2026-12-06-wl-xonline-design.md`. **The
  plan**: `docs/superpowers/plans/2026-12-06-wl-xonline.md`. Each module's docstring says what it does and why.
- **What runs**: `wlxlf run` (`cli.py`: receive, analyze and serve, three threads), `wlxlf check` (`gate.py`, check 10
  of the integration gate, which passes on wl-xtasks' own pop-out declaration), `wlxlf schemas export`.
- **What it reads**: wl-xcon's trial stream (`stream.py`), each line through `tracker.py` (what was missed, repeated or
  restarted, as labels) into `live.py`, which keeps each animal's tasks as rows wl-xgameover's `run_block` reads
  (`lines.py`). wl-xgameover is pinned at `bdf35eb5`; the suite runs against wl-xcon's `main`, and was run against its
  `after-calibration` branch (1c7f7111) too.
- **What it serves**: `httpd.py`, read-only behind a bearer token: `GET /views` (`views.py`,
  `docs/schemas/views.json`), each figure, `GET /health`. What wl.works must know of the fields is in
  `docs/pending-wl-works-amendments.md`. Samples: `docs/fixtures/`, made by `tools/sample_views.py`.
- **What is unknown is said**: a view is `partial` when a trial may not have been seen; a trial the rig gave no outcome
  has none; `rig_rt_s` is the rig's estimate or null; the eye calibration's dots, and a trial another animal ended, are
  apart from the task's trials; another animal's trials are never counted under the first's name (`docs/pitfalls.md`
  P8, P9).
- **What is long is shortened, never refused**: a label names 50 trials and counts all; views over their bound leave out
  the longest parts and say which (`views.fit`, `left_out`). A line received twice counts once (`tracker.py`).
- **What it cannot see**: lines lost after the last one received; rewards given from the console and changes made there,
  which the stream does not carry (so a live total of fluid is unknown); a trial number the rig wrote twice counts
  twice, as it does offline.
- **Measured** on a development Mac on 2026-12-06 only (`docs/measurements/dev-machine/`), before the views held
  `recent`.
- **CI's mutation check sweeps from the last commit whose own check passed** (`tools/judged_base.py`, `docs/pitfalls.md`
  P10), and every module where there is none, so the first push after 2026-12-25 sweeps all.

**Running the suite.** The neighbors' working checkouts move. Point `WLXLF_XGAMEOVER` at a checkout of the pin, installed
or first on `PYTHONPATH`.

## What is next

1. The branch `layout-7`: its review and CI, after wl-xgameover's branch of that name is on GitHub, then the merge.
2. wl-orchestrator's registry follows the rename with the new slug and remote and `active` (XO-010).
3. wl.works is told of the fields and of a figure's two headers (`docs/pending-wl-works-amendments.md`), and wl-xcon of
   the names: its documents and its integration gate said `wl-xonline` and `wlxo` on 2026-12-25.
4. T8, the console's live pane (wl-xcon), and T9.

## Open with the PI

Nothing.
