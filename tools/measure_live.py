#!/usr/bin/env python3
"""What the live runner costs a line, and how large its views and figures are (the plan's Task 6).

CLAUDE.md: no timing claim without a measurement, and the views' byte bounds are "sized from
measured shapes" (wl.works' ask (b)). This script:

1. runs a simulated session of the pop-out search (wl-xtasks `tasks/popout_search.py`, its plain
   run of `--trials` trials, seed 5) on wl-xcon's simulators, with `wlx run` from a wl-xcon
   checkout, headless and unpaced, the stream off: its `trials.jsonl` is what the rig would
   stream;
2. frames each line as the rig frames it (the envelope's seven keys, one publisher, `seq` from 0),
   and hands it to `Tracker.see` and then `LiveRunner.add` and `LiveRunner.refresh`, as the
   analysis thread of `wlxlf run` does, with the pop-out's test declaration
   (`tests/fixtures/declarations/popout_live.toml`: `outcome_grid` online, `behavior_summary`
   both) and `every_trials` from `--every-trials`. **Each line's `add` and `refresh` are timed**
   together with `time.perf_counter_ns`. The runner's clock is the script's: it stands still but
   at the line counts in `CHECKPOINTS` (and the last line), where it moves on by the refresh
   interval, so a refresh is due there and nowhere else; **each such refresh is timed on its
   own** (XO-009: the blocks run on a refresh, never on a line);
3. after the last line, measures the bytes of `GET /views`'s answer (`views.dump`) and of each
   figure's PNG (wl-xgameover's `render_png`), as `wlxlf run` would serve them; the views' bytes are
   also read after each refresh, and the largest kept.

It writes `docs/measurements/<host-label>/<date>-live-runner.md`. **That file is the only place a
number about the live runner's cost may appear.**

**`--gate`** times check 10 instead (`gate.check_live`, the plan's Task 7): the same simulated
session, the same declaration placed as `popout_search`'s in a wl-xtasks tree of its own, and the
wl-xcon checkout given (it needs the trial stream), one check timed with `time.perf_counter_ns`
around the call. It writes `<date>-live-check.md` beside the runner's, the only place the check's
time may appear. wl-xgameover's rig-record reader imports wl-xsavefile: put its checkout on `PYTHONPATH`.

**What this is not.** Not the live PC's measurement (the live PC is not bought; XO-001), and not a
latency: the elapsed time the analysis thread spends in `add`, on the machine it ran on, under
whatever else that machine was doing. The garbage collector runs as the process leaves it. It
says nothing about when a line reaches the live PC, or how long a view takes to reach wl.works.

    python tools/measure_live.py --xcon ../wl-xcon --xtasks-library ../wl-xtasks --trials 1000 \\
        --host-label dev-machine [--gate]
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from wl_xlivefeed import views as views_module  # noqa: E402
from wl_xlivefeed.live import REFRESH_S, LiveRunner  # noqa: E402
from wl_xlivefeed.stream import Envelope, Frame  # noqa: E402
from wl_xlivefeed.tracker import Tracker  # noqa: E402
from wl_xlivefeed.views import RunnerInfo, StreamState, Views  # noqa: E402

DECLARATION = ROOT / "tests" / "fixtures" / "declarations" / "popout_live.toml"
#: The line counts at which a refresh is made due, besides the last line.
CHECKPOINTS = (1, 100, 500, 1000, 2000, 3000, 4000, 5000)
SESSION = "2027-01-14_01"
PUBLISHER = "a1b2c3d4e5f60718"

#: The session's bounded config: a real eight-hour out-of-cage ceiling, as wl-xcon's tests'
#: `_FAR_BOUNDS` (its `tests/test_cli.py`), so a long simulated session is not refused by the
#: reference config's ten minutes. A measurement fixture; it never leaves this script.
BOUNDS = '''\
from wl_xcon.bounds import Bounds, Ceiling, Floor

BOUNDS = Bounds(
    subject="REFERENCE",
    ceilings={
        "reward_correct": Ceiling(value=0.05, maximum=10.0, unit="mL"),
        "out_of_cage": Ceiling(value=28_800.0, maximum=28_800.0, unit="s"),
    },
    minima={"daily_fluid": Floor(value=20.0, unit="mL")},
)
'''


def simulate(xcon: Path, library: Path, folder: Path, trials: int) -> Path:
    """`wlx run` of the pop-out search, `trials` trials, seed 5; its `trials.jsonl`."""
    bounds = folder / "bounds.py"
    bounds.write_text(BOUNDS, encoding="utf-8")
    env = dict(os.environ, PYTHONPATH=str(xcon), WLX_HOST_CLOCK="unread")
    command = [sys.executable, "-m", "wl_xcon.cli", "run", str(library / "tasks" / "popout_search.py"),
               "--rig", "tests/_rig.py", "--view", "direct", "--kind", "training", "--accept-warnings",
               "--allocation", "tasks/allocation.py", "--bounds", str(bounds), "--root", str(folder / "record"),
               "--session-id", SESSION, "--subject", "REFERENCE", "--delivered-today", "0",
               "--trials", str(trials), "--out-of-cage-at", time.strftime("%H:%M"), "--seed", "5"]
    done = subprocess.run(command, cwd=xcon, env=env, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        sys.exit(f"wlx run failed ({done.returncode}):\n{done.stdout[-2000:]}\n{done.stderr[-2000:]}")
    return folder / "record" / SESSION / "xcon" / "trials.jsonl"


def _views(tracker: Tracker, runner: LiveRunner) -> Views:
    info, tasks = runner.snapshot()
    return Views(runner=RunnerInfo(wl_xlivefeed_version="measure", wl_xgameover_version="measure"),
                 stream=StreamState(endpoint="tcp://127.0.0.1:0", receiving=True, publisher=PUBLISHER,
                                    stream_schema=1, lines=tracker.lines, last_line_age_s=0.0),
                 session=info, labels=list(tracker.labels(SESSION)), tasks=tasks)


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(fraction * len(ordered)))]


def _row(name: str, values_ns: list[int]) -> str:
    us = [value / 1000 for value in values_ns]
    return (f"| {name} | {len(us)} | {min(us):.0f} | {statistics.median(us):.0f} | {_percentile(us, 0.9):.0f} | "
            f"{_percentile(us, 0.99):.0f} | {max(us):.0f} |")


def measure(lines_path: Path, every: int) -> dict:
    from wl_xgameover.figures import render_png

    raw = [line for line in lines_path.read_bytes().splitlines() if line.strip()]
    due = {count for count in CHECKPOINTS if count <= len(raw)} | {len(raw)}
    with tempfile.TemporaryDirectory() as xtasks:
        declaration = Path(xtasks) / "tasks" / "popout_search" / "analysis.toml"
        declaration.parent.mkdir(parents=True)
        declaration.write_text(DECLARATION.read_text(encoding="utf-8"), encoding="utf-8")
        tracker = Tracker()
        now = [0.0]
        runner = LiveRunner(Path(xtasks), every_trials=every, tracker=tracker, refresh_s=REFRESH_S,
                            clock=lambda: now[0])
        timings, refreshes, largest = [], [], 0
        for seq, line in enumerate(raw):
            run = json.loads(line).get("run", 0)
            frame = Frame(Envelope(1, PUBLISHER, seq, SESSION, "popout_search", run, False), line, 0.0)
            accepted = tracker.see(frame)
            if seq + 1 in due:
                now[0] += REFRESH_S
                runner.add(accepted)
                start = time.perf_counter_ns()
                ran = runner.refresh()
                refreshes.append((seq + 1, time.perf_counter_ns() - start, ran))
                largest = max(largest, len(views_module.dump(_views(tracker, runner))))
                continue
            start = time.perf_counter_ns()
            runner.add(accepted)
            runner.refresh()
            timings.append(time.perf_counter_ns() - start)
        final = _views(tracker, runner)
        figures = {}
        for task in final.tasks:
            for block in task.blocks:
                for ref in block.figures:
                    _, figure = runner.figure(task.task, block.entry.name, ref.name)
                    figures[ref.href] = len(render_png(figure.figure))
        return {"lines": len(raw), "timings": timings, "refreshes": refreshes,
                "views_final": len(views_module.dump(final)),
                "views_largest": max(largest, len(views_module.dump(final))), "figures": figures,
                "trials_seen": [task.trials_seen for task in final.tasks]}


def _package(name: str) -> str:
    from importlib import metadata

    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return "not installed"


def _xgameover() -> str:
    """wl-xgameover as imported: its version, and the commit of the checkout it came from, said dirty
    when that checkout has changes, or where it was installed from when it is no checkout."""
    import wl_xgameover

    where = Path(wl_xgameover.__file__).resolve().parent.parent
    head = subprocess.run(["git", "-C", str(where), "rev-parse", "HEAD"], capture_output=True, text=True,
                          check=False)
    if head.returncode != 0:
        return f"{wl_xgameover.__version__}, installed at `{where}`"
    dirty = subprocess.run(["git", "-C", str(where), "status", "--porcelain", "--", "wl_xgameover"],
                           capture_output=True, text=True, check=False).stdout.strip()
    return f"{wl_xgameover.__version__} at `{head.stdout.strip()}`{' with uncommitted changes' if dirty else ''}"


def write(result: dict, *, label: str, trials: int, every: int, command: str, loads: tuple, out: Path) -> Path:

    timings = result["timings"]
    n = len(timings)
    windows = [("every such line", timings), ("the first 100", timings[:100]), ("the last 100", timings[-100:])]
    refreshes = "\n".join(f"| {count} | {spent / 1e6:.1f} | {'yes' if ran else 'no'} |"
                           for count, spent, ran in result["refreshes"])
    date = subprocess.run(["date", "+%F"], env=dict(os.environ, TZ="America/New_York"), capture_output=True,
                          text=True, check=True).stdout.strip()
    path = out / label / f"{date}-live-runner.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    figures = "\n".join(f"| `{href}` | {size:,} |" for href, size in sorted(result["figures"].items()))
    path.write_text(f"""# The live runner: what a line costs it, and how large its views and figures are

> **Not the live PC's measurement, and not a latency.** The elapsed time the live runner takes for a line, and for a
> refresh, on
> the machine below (a development Mac, not the live-analysis PC, which is not bought: XO-001), under whatever else
> it was doing: a call the operating system set aside counts the time it waited. Nothing here says when a line
> reaches the live PC, or when a view reaches wl.works.
>
> Before XO-009 (2026-12-06) every line rebuilt the task's table and ran its blocks; what that cost on this machine
> is this file as committed at `a679907`.

**Date:** {date}.
**Command:** `{command}`.
**Code:** `tools/measure_live.py`, `wl_xlivefeed/live.py` and `wl_xlivefeed/views.py` as committed with this document;
wl-xgameover {_xgameover()}.
**Machine:** {platform.platform()}, {platform.machine()}, {os.cpu_count()} CPUs.
**Python:** {platform.python_version()} ({platform.python_implementation()}); **matplotlib:** {_package("matplotlib")};
**numpy:** {_package("numpy")}; **pydantic:** {_package("pydantic")}.
**Load:** one-minute load average {loads[0]:.1f} before and {loads[1]:.1f} after (`os.getloadavg`), not controlled.

## What was measured

A simulated session of the pop-out search (wl-xtasks `tasks/popout_search.py`, its plain run of {trials} trials,
seed 5) on wl-xcon's simulators, run by `wlx run` headless and unpaced with the stream off; its `trials.jsonl`
({result["lines"]} lines) framed as the rig frames them and handed, one line at a time, to `Tracker.see` and
`LiveRunner.add` and `LiveRunner.refresh`, as `wlxlf run`'s analysis thread hands them, with the pop-out's test
declaration (`outcome_grid` online, `behavior_summary` both) and `every_trials` {every}.

**A line** (XO-009): `add`, which appends the line's row to its task's rows, then `refresh`, not due; the two
timed together with `time.perf_counter_ns`. No block runs. The {n} lines at which no refresh was made due:

| lines | count | min (us) | median (us) | p90 (us) | p99 (us) | max (us) |
|---|---|---|---|---|---|---|
{chr(10).join(_row(name, values) for name, values in windows)}

**A refresh**: the runner's clock moved on by the refresh interval ({REFRESH_S:g} s, `wlxlf run`'s default) at these
line counts alone, so `refresh` was due there, and timed on its own. Each builds the task's table from its rows
and runs both blocks on every line seen (Call 4), drawing their figures (not rendering them). One timing each:

| lines seen | refresh (ms) | blocks ran |
|---|---|---|
{refreshes}

## Sizes, for the byte bounds in `views.json`

After the last line ({", ".join(str(seen) for seen in result["trials_seen"])} trials seen): `GET /views`'s answer (`views.dump`), one task,
**{result["views_final"]:,} bytes**; the largest read along the way, **{result["views_largest"]:,} bytes**. Each
figure's PNG (wl-xgameover's `render_png`, its own size and resolution):

| figure | bytes |
|---|---|
{figures}
""", encoding="utf-8")
    return path


def measure_gate(lines_path: Path, xcon: Path) -> dict:
    """One check 10 on the simulated session, timed."""
    from wl_xlivefeed.gate import check_live

    folder = lines_path.parent.parent
    with tempfile.TemporaryDirectory() as xtasks:
        declaration = Path(xtasks) / "tasks" / "popout_search" / "analysis.toml"
        declaration.parent.mkdir(parents=True)
        declaration.write_text(DECLARATION.read_text(encoding="utf-8"), encoding="utf-8")
        start = time.perf_counter_ns()
        line = check_live("popout_search", xtasks_root=Path(xtasks), xcon_root=xcon, sessions=[folder])
        spent = time.perf_counter_ns() - start
    lines = len([line for line in lines_path.read_bytes().splitlines() if line.strip()])
    return {"lines": lines, "spent_ns": spent, "line": str(line), "passed": line.passed}


def write_gate(result: dict, *, label: str, trials: int, command: str, loads: tuple, out: Path) -> Path:
    date = subprocess.run(["date", "+%F"], env=dict(os.environ, TZ="America/New_York"), capture_output=True,
                          text=True, check=True).stdout.strip()
    path = out / label / f"{date}-live-check.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"""# Check 10: what one check of a task's live blocks takes

> **Not the gate's time bound, and not the live PC's.** The elapsed time one `gate.check_live` took, once, on the
> machine below (a development Mac, not wl-xtasks' CI runner), under whatever else it was doing. The gate's time
> bound is the gate plan's to set; this is one measurement for it.

**Date:** {date}.
**Command:** `{command}`.
**Code:** `tools/measure_live.py` and `wl_xlivefeed/gate.py` as committed with this document; wl-xgameover {_xgameover()}.
**Machine:** {platform.platform()}, {platform.machine()}, {os.cpu_count()} CPUs.
**Python:** {platform.python_version()} ({platform.python_implementation()}).
**Load:** one-minute load average {loads[0]:.1f} before and {loads[1]:.1f} after (`os.getloadavg`), not controlled.

## What was measured

A simulated session of the pop-out search (wl-xtasks `tasks/popout_search.py`, its plain run of {trials} trials,
seed 5; {result["lines"]} lines) on wl-xcon's simulators, run by `wlx run` headless and unpaced with the stream off;
then one `check_live("popout_search", ...)` on it, with the pop-out's test declaration (`outcome_grid` online,
`behavior_summary` both): the declaration loaded, the session replayed through the rig's framing and run, its rows
and numbers held to wl-xgameover's rig-record reader and blocks, and the session streamed over a real
`ZmqTrialStream` on loopback and run again. Timed once with `time.perf_counter_ns` around the call.

| lines | check (s) | its line |
|---|---|---|
| {result["lines"]} | {result["spent_ns"] / 1e9:.2f} | `{result["line"]}` |
""", encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--xcon", type=Path, required=True, help="a wl-xcon checkout (its `wlx run`)")
    parser.add_argument("--xtasks-library", type=Path, required=True, help="a wl-xtasks checkout (the task)")
    parser.add_argument("--trials", type=int, default=1000)
    parser.add_argument("--every-trials", type=int, default=1)
    parser.add_argument("--host-label", required=True, help="the measurement folder's name, e.g. dev-machine")
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "measurements")
    parser.add_argument("--gate", action="store_true", help="time one check 10 instead (gate.check_live)")
    args = parser.parse_args(argv)
    before = os.getloadavg()[0]
    with tempfile.TemporaryDirectory() as folder:
        lines = simulate(args.xcon.resolve(), args.xtasks_library.resolve(), Path(folder), args.trials)
        if args.gate:
            result = measure_gate(lines, args.xcon.resolve())
        else:
            result = measure(lines, args.every_trials)
    after = os.getloadavg()[0]
    if args.gate:
        command = " ".join(["python", "tools/measure_live.py", "--xcon", str(args.xcon), "--xtasks-library",
                            str(args.xtasks_library), "--trials", str(args.trials), "--host-label", args.host_label,
                            "--gate"])
        print(write_gate(result, label=args.host_label, trials=args.trials, command=command, loads=(before, after),
                         out=args.out))
        return 0 if result["passed"] else 1
    command = " ".join(["python", "tools/measure_live.py", "--xcon", str(args.xcon), "--xtasks-library",
                        str(args.xtasks_library), "--trials", str(args.trials), "--every-trials",
                        str(args.every_trials), "--host-label", args.host_label])
    print(write(result, label=args.host_label, trials=args.trials, every=args.every_trials, command=command,
                loads=(before, after), out=args.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
