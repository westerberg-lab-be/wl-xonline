#!/usr/bin/env python3
"""The commit a push's mutation check sweeps from: the last one whose own check passed.

    python3 tools/judged_base.py OWNER/REPO [DAYS]

Prints the nearest commit in `HEAD`'s history, `HEAD` itself included, that a run of `ci.yml`
judged, or nothing when there is none among the runs of the last DAYS days (default 90). A run
judged its commit when it holds a successful job named `mutation-judged-<that commit>`: that job
runs only after every part of the run's sweep succeeded.

**Why not the push before** (`github.event.before`, until 2026-12-25). A push swept what changed
since the previous push. When that push's check had failed, or was canceled, nothing swept its
changes again, and the next push could pass over them.

**A judged commit has every module changed before it judged**, but for what the gate never sweeps on
a push: when only shared files changed (the gate itself, `mutate.py`, `pyproject.toml`), it sweeps no
module and the marker is still set. The monthly full sweep covers those. A push's sweep runs from the last judged commit to
its own, and the first from nothing: with no commit printed, the workflow sweeps every module. So
one commit is enough to start from, and a run from before the marker existed, which may have
passed over an earlier failure, counts for nothing.

**What counts**: a push's run, and a hand dispatch's (its full sweep). Not a pull request's, whose
workflow file is the proposer's own, nor a scheduled one's, which sweeps nothing on most nights.

It fails closed: any error (the API, a bad argument, a rate limit) exits non-zero, and the workflow
then sweeps every module. The idea is wl-xcon's `tools/sweep_passed.py`, which asks whether a sweep
judged one tree; the code is this repository's.
"""

from __future__ import annotations

import datetime
import json
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path

#: The marker job's name, before the commit it judged (`.github/workflows/ci.yml`, `mutation-judged`).
JOB = "mutation-judged-"
EVENTS = ("push", "workflow_dispatch")
DAYS = 90
TRIES = 3


def gh_api(path: str) -> dict:
    """One `gh api` GET, tried again when it fails; the last failure raises."""
    for attempt in range(1, TRIES + 1):
        done = subprocess.run(["gh", "api", path], capture_output=True, text=True)
        if done.returncode == 0:
            return json.loads(done.stdout)
        if attempt < TRIES:
            time.sleep(5 * attempt)
    raise RuntimeError(f"gh api {path} failed: {done.stderr.strip()}")


def _pages(fetch: Callable[[str], dict], path: str, key: str) -> list[dict]:
    """Every item under `key` across the pages of `path`."""
    items: list[dict] = []
    page = 1
    while True:
        batch = fetch(f"{path}&per_page=100&page={page}")[key]
        items += batch
        if len(batch) < 100:
            return items
        page += 1


def history(repo: Path) -> list[str]:
    """`HEAD` and every commit before it, the nearest first."""
    return subprocess.run(["git", "-C", str(repo), "rev-list", "HEAD"], check=True, capture_output=True,
                          text=True).stdout.split()


def judged(fetch: Callable[[str], dict], repo: str, since: str, commits: Sequence[str]) -> str | None:
    """The first of `commits` that a completed run since `since` (a date) judged, or None."""
    place = {commit: n for n, commit in enumerate(commits)}
    runs = _pages(fetch, f"repos/{repo}/actions/workflows/ci.yml/runs?status=completed&created=>={since}",
                  "workflow_runs")
    mine = [run for run in runs if run["event"] in EVENTS and run["head_sha"] in place]
    for run in sorted(mine, key=lambda run: place[run["head_sha"]]):
        jobs = _pages(fetch, f"repos/{repo}/actions/runs/{run['id']}/jobs?filter=latest", "jobs")
        if any(job["name"] == JOB + run["head_sha"] and job["conclusion"] == "success" for job in jobs):
            return run["head_sha"]
    return None


def main(argv: list[str]) -> int:
    if len(argv) not in (1, 2):
        print(__doc__, file=sys.stderr)
        return 2
    days = int(argv[1]) if len(argv) > 1 else DAYS
    since = (datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=days)).isoformat()
    found = judged(gh_api, argv[0], since, history(Path.cwd()))
    if found:
        print(found)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
