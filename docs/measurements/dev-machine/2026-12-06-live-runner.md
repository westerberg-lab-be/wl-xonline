# The live runner: what a line costs it, and how large its views and figures are

> **Not the live PC's measurement, and not a latency.** The elapsed time `LiveRunner.add` takes for one line, on
> the machine below (a development Mac, not the live-analysis PC, which is not bought: XO-001), under whatever else
> it was doing: a call the operating system set aside counts the time it waited. Nothing here says when a line
> reaches the live PC, or when a view reaches wl.works.

**Date:** 2026-12-06.
**Command:** `python tools/measure_live.py --xcon ../wl-xcon/.claude/worktrees/trial-stream --xtasks-library ../wl-xtasks --trials 5000 --every-trials 1 --host-label dev-machine`.
**Code:** `tools/measure_live.py`, `wl_xonline/live.py` and `wl_xonline/views.py` as committed with this document;
wl-xeval 0.0.1 at `ea73276b901cb4a50a7e3cb8717d2232d6dacca0`.
**Machine:** macOS-27.3-arm64-arm-64bit-Mach-O, arm64, 14 CPUs.
**Python:** 3.13.9 (CPython); **matplotlib:** 3.11.2;
**numpy:** 2.5.5; **pydantic:** 2.14.4.
**Load:** one-minute load average 27.4 before and 11.9 after (`os.getloadavg`), not controlled.

## What was measured

A simulated session of the pop-out search (wl-xtasks `tasks/popout_search.py`, its plain run of 5000 trials,
seed 5) on wl-xcon's simulators, run by `wlx run` headless and unpaced with the stream off; its `trials.jsonl`
(5000 lines) framed as the rig frames them and handed, one line at a time, to `Tracker.see` and
`LiveRunner.add`, with the pop-out's test declaration (`outcome_grid` online, `behavior_summary` both) and
`every_trials` 1. Each `add` timed with `time.perf_counter_ns` around the call: with `every_trials` 1 each
call rebuilds the task's rows and runs both blocks on every line seen (Call 4), drawing their figures (not
rendering them).

| lines | count | min (us) | median (us) | p90 (us) | p99 (us) | max (us) |
|---|---|---|---|---|---|---|
| every line | 5000 | 37218 | 692903 | 1032182 | 1774451 | 2702728 |
| lines 1-100 | 100 | 37218 | 51412 | 84205 | 374414 | 374414 |
| lines 4901-5000 | 100 | 994913 | 1277778 | 1392537 | 1742736 | 1742736 |

## Sizes, for the byte bounds in `views.json`

After the last line (5000 trials seen): `GET /views`'s answer (`views.dump`), one task,
**14,116 bytes**; the largest read along the way, **14,209 bytes**. Each
figure's PNG (wl-xeval's `render_png`, its own size and resolution):

| figure | bytes |
|---|---|
| `/views/popout_search/behavior_summary/outcomes.png` | 43,478 |
| `/views/popout_search/behavior_summary/over_session.png` | 65,731 |
| `/views/popout_search/outcome_grid/grid.png` | 47,906 |
