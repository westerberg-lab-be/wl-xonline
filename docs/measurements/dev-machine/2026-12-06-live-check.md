# Check 10: what one check of a task's live blocks takes

> **Not the gate's time bound, and not the live PC's.** The elapsed time one `gate.check_live` took, once, on the
> machine below (a development Mac, not wl-xtasks' CI runner), under whatever else it was doing. The gate's time
> bound is the gate plan's to set; this is one measurement for it.

**Date:** 2026-12-06.
**Command:** `python tools/measure_live.py --xcon ../wl-xcon/.claude/worktrees/trial-stream --xtasks-library ../wl-xtasks --trials 1000 --host-label dev-machine --gate`.
**Code:** `tools/measure_live.py` and `wl_xonline/gate.py` as committed with this document; wl-xeval 0.0.1 at `ea73276b901cb4a50a7e3cb8717d2232d6dacca0`.
**Machine:** macOS-27.3-arm64-arm-64bit-Mach-O, arm64, 14 CPUs.
**Python:** 3.13.9 (CPython).
**Load:** one-minute load average 195.5 before and 195.6 after (`os.getloadavg`), not controlled.

## What was measured

A simulated session of the pop-out search (wl-xtasks `tasks/popout_search.py`, its plain run of 1000 trials,
seed 5; 1000 lines) on wl-xcon's simulators, run by `wlx run` headless and unpaced with the stream off;
then one `check_live("popout_search", ...)` on it, with the pop-out's test declaration (`outcome_grid` online,
`behavior_summary` both): the declaration loaded, the session replayed through the rig's framing and run, its rows
and numbers held to wl-xeval's rig-record reader and blocks, and the session streamed over a real
`ZmqTrialStream` on loopback and run again. Timed once with `time.perf_counter_ns` around the call.

| lines | check (s) | its line |
|---|---|---|
| 1000 | 3.11 | `check 10 (live analysis): passed: popout_search's live blocks (outcome_grid, behavior_summary) ran on 1 simulated session replayed and one streamed over loopback, and equal wl-xeval's where the inputs are the same` |
