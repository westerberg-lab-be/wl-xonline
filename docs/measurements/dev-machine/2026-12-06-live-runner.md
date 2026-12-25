# The live runner: what a line costs it, and how large its views and figures are

> **Not the live PC's measurement, and not a latency.** The elapsed time the live runner takes for a line, and for a
> refresh, on
> the machine below (a development Mac, not the live-analysis PC, which is not bought: XO-001), under whatever else
> it was doing: a call the operating system set aside counts the time it waited. Nothing here says when a line
> reaches the live PC, or when a view reaches wl.works.
>
> Before XO-009 (2026-12-06) every line rebuilt the task's table and ran its blocks; what that cost on this machine
> is this file as committed at `a679907`.

**Date:** 2026-12-06.
**Command:** `python tools/measure_live.py --xcon ../wl-xcon/.claude/worktrees/trial-stream --xtasks-library ../wl-xtasks --trials 5000 --every-trials 1 --host-label dev-machine`.
**Code:** `tools/measure_live.py`, `wl_xonline/live.py` and `wl_xonline/views.py` as committed with this document;
wl-xeval 0.0.1 at `ea73276b901cb4a50a7e3cb8717d2232d6dacca0`.
**Machine:** macOS-27.3-arm64-arm-64bit-Mach-O, arm64, 14 CPUs.
**Python:** 3.13.9 (CPython); **matplotlib:** 3.11.2;
**numpy:** 2.5.5; **pydantic:** 2.14.4.
**Load:** one-minute load average 99.3 before and 197.2 after (`os.getloadavg`), not controlled.

## What was measured

A simulated session of the pop-out search (wl-xtasks `tasks/popout_search.py`, its plain run of 5000 trials,
seed 5) on wl-xcon's simulators, run by `wlx run` headless and unpaced with the stream off; its `trials.jsonl`
(5000 lines) framed as the rig frames them and handed, one line at a time, to `Tracker.see` and
`LiveRunner.add` and `LiveRunner.refresh`, as `wlxo run`'s analysis thread hands them, with the pop-out's test
declaration (`outcome_grid` online, `behavior_summary` both) and `every_trials` 1.

**A line** (XO-009): `add`, which appends the line's row to its task's rows, then `refresh`, not due; the two
timed together with `time.perf_counter_ns`. No block runs. The 4992 lines at which no refresh was made due:

| lines | count | min (us) | median (us) | p90 (us) | p99 (us) | max (us) |
|---|---|---|---|---|---|---|
| every such line | 4992 | 4 | 9 | 14 | 38 | 17013 |
| the first 100 | 100 | 7 | 14 | 23 | 37 | 37 |
| the last 100 | 100 | 5 | 9 | 10 | 11 | 11 |

**A refresh**: the runner's clock moved on by the refresh interval (5 s, `wlxo run`'s default) at these
line counts alone, so `refresh` was due there, and timed on its own. Each builds the task's table from its rows
and runs both blocks on every line seen (Call 4), drawing their figures (not rendering them). One timing each:

| lines seen | refresh (ms) | blocks ran |
|---|---|---|
| 1 | 88.9 | yes |
| 100 | 157.6 | yes |
| 500 | 331.5 | yes |
| 1000 | 624.5 | yes |
| 2000 | 1193.5 | yes |
| 3000 | 1629.0 | yes |
| 4000 | 1907.9 | yes |
| 5000 | 2813.1 | yes |

## Sizes, for the byte bounds in `views.json`

After the last line (5000 trials seen): `GET /views`'s answer (`views.dump`), one task,
**14,116 bytes**; the largest read along the way, **14,116 bytes**. Each
figure's PNG (wl-xeval's `render_png`, its own size and resolution):

| figure | bytes |
|---|---|
| `/views/popout_search/behavior_summary/outcomes.png` | 43,478 |
| `/views/popout_search/behavior_summary/over_session.png` | 65,731 |
| `/views/popout_search/outcome_grid/grid.png` | 47,906 |
