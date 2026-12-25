"""`wlxlf run` end to end, against the rig's own trial stream (the plan's Task 6).

`wlxlf run` in a process of its own reads a simulated pop-out session that `wlx run
--trial-stream` runs in another, from a wl-xcon checkout, on its simulators: the pop-out search of
wl-xtasks on the simulated eye, 40 trials, seed 5, with the pop-out's test declaration
(`tests/fixtures/declarations/popout_live.toml`: `outcome_grid` online, `behavior_summary` both).
The keys are wl-xcon's own (`make_rig_key`, `make_reader_key`). Then, after the session's last
trial:

- `GET /views`: the task's `trials_seen` is the record's line count less the trials labeled
  `late_join` (a reader that joins after the first lines were sent is said to, never hidden);
- `outcome_grid`'s cells sum to `trials_seen`, and its inputs hold `rig_scored`;
- `GET /health` names the session as the rig names it, its subject and that it is no demo;
- a figure fetched is the one wl-xgameover's code draws from the same lines, and it passes
  `polish_problems`: the bytes fetched are `render_png` of a figure rebuilt here from the record,
  which renders to the same bytes each time;
- **the rig has no command socket to see a connection on**: `wlx run` runs without `--link`, so it
  opens none, and the live PC reads all it needs from the stream alone.

**Needs wl-xcon's trial stream** (the `trialstream` fixture) and wl-xtasks' pop-out task.
"""

from __future__ import annotations

import http.client
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from wl_xlivefeed.live import LiveRunner
from wl_xlivefeed.stream import Envelope, Frame
from wl_xlivefeed.tracker import Tracker

DECLARATION = Path(__file__).resolve().parent / "fixtures" / "declarations" / "popout_live.toml"
SESSION = "2027-01-14_01"
TRIALS = 40
TOKEN = "Tk-end-to-end-0123456789"

#: The session's bounded config, as wl-xcon's tests' `_FAR_BOUNDS` (its `tests/test_cli.py`): a real
#: eight-hour out-of-cage ceiling. A test fixture; it never leaves the test.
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


def _free_port() -> int:
    with socket.socket() as held:
        held.bind(("127.0.0.1", 0))
        return held.getsockname()[1]


def _get(base: tuple[str, int], path: str):
    connection = http.client.HTTPConnection(*base, timeout=10)
    try:
        connection.request("GET", path, headers={"Authorization": f"Bearer {TOKEN}"})
        response = connection.getresponse()
        return response.status, response.getheader("Content-Type"), response.read()
    finally:
        connection.close()


class _Lines:
    """A process's output, read on a thread of its own so it never fills its pipe."""

    def __init__(self, stream) -> None:
        self.lines: list[str] = []
        self._thread = threading.Thread(target=self._read, args=(stream,), daemon=True)
        self._thread.start()

    def _read(self, stream) -> None:
        for line in stream:
            self.lines.append(line)

    def wait_for(self, prefix: str, deadline: float, process: subprocess.Popen) -> str:
        """The first line starting `prefix`; a failure at the deadline, or once `process` has ended without it."""
        while time.monotonic() < deadline:
            ended = process.poll() is not None
            if ended:
                self._thread.join(timeout=10)
            for line in self.lines:
                if line.startswith(prefix):
                    return line
            if ended:
                break
            time.sleep(0.05)
        raise AssertionError(f"no line starting {prefix!r} in {self.lines}")

    def text(self) -> str:
        self._thread.join(timeout=10)
        return "".join(self.lines)


def _rebuilt(xtasks: Path, lines: list[bytes], first: int):
    """The live runner of this test's own, fed the record's lines from trial `first` on, as the
    live PC saw them: what wl-xgameover's code draws from the same rows."""
    tracker = Tracker()
    runner = LiveRunner(xtasks, every_trials=1, tracker=tracker)
    for seq, line in enumerate(lines):
        decoded = json.loads(line)
        if decoded["trial_number"] < first:
            continue
        runner.add(tracker.see(Frame(Envelope(1, "0" * 16, seq, SESSION, "popout_search", decoded.get("run", 0),
                                              False), line, 0.0)))
    runner.finish()
    return runner


def test_wlxlf_run_reads_a_simulated_popout_session_end_to_end(trialstream, xcon_root, xtasks_root, tmp_path):
    from wl_xgameover.figures import polish_problems, render_png

    task_file = xtasks_root / "tasks" / "popout_search.py"
    assert task_file.is_file(), f"wl-xtasks at {xtasks_root} holds no pop-out task"
    keys = tmp_path / "keys"
    keys.mkdir()
    trialstream.make_rig_key(keys / "rig.key")
    trialstream.make_reader_key(keys / "live-pc.key", rig=keys / "rig.key", name="live-pc")
    token = tmp_path / "token"
    token.write_text(TOKEN + "\n", encoding="ascii")
    xtasks = tmp_path / "xtasks"
    (xtasks / "tasks" / "popout_search").mkdir(parents=True)
    (xtasks / "tasks" / "popout_search" / "analysis.toml").write_text(DECLARATION.read_text(encoding="utf-8"),
                                                                       encoding="utf-8")
    bounds = tmp_path / "bounds.py"
    bounds.write_text(BOUNDS, encoding="utf-8")
    endpoint = f"tcp://127.0.0.1:{_free_port()}"

    live = subprocess.Popen(
        [sys.executable, "-m", "wl_xlivefeed.cli", "run", "--stream", endpoint, "--stream-key", str(keys / "live-pc.key"),
         "--xtasks", str(xtasks), "--http", "127.0.0.1:0", "--token-file", str(token)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    out, err = _Lines(live.stdout), _Lines(live.stderr)
    try:
        started = out.wait_for("wlxlf run: serving", time.monotonic() + 30, live)
        url = started.split(" at http://", 1)[1].split(" ", 1)[0]
        host, port = url.rsplit(":", 1)
        base = (host, int(port))
        status, _, body = _get(base, "/health")
        assert status == 200 and json.loads(body)["verdict"] == "degraded"

        # The rig: `wlx run` with the stream and **without --link**, so it has no command socket.
        argv = [sys.executable, "-m", "wl_xcon.cli", "run", str(task_file), "--rig", "tests/_rig.py",
                "--view", "direct", "--kind", "training", "--accept-warnings", "--allocation", "tasks/allocation.py",
                "--bounds", str(bounds), "--root", str(tmp_path / "record"), "--session-id", SESSION,
                "--subject", "REFERENCE", "--delivered-today", "0", "--trials", str(TRIALS),
                "--out-of-cage-at", time.strftime("%H:%M"), "--seed", "5",
                "--trial-stream", endpoint, "--trial-stream-key", str(keys / "rig.key")]
        assert "--link" not in argv
        rig = subprocess.run(argv, cwd=xcon_root, capture_output=True, text=True, check=False, timeout=120,
                             env=dict(os.environ, PYTHONPATH=str(xcon_root), WLX_HOST_CLOCK="unread"))
        assert rig.returncode == 0, rig.stdout[-3000:] + rig.stderr[-3000:]
        assert f"trial stream: closed; {TRIALS} lines sent, 0 dropped, 0 failed; admitted live-pc" in rig.stdout

        lines = (tmp_path / "record" / SESSION / "xcon" / "trials.jsonl").read_bytes().splitlines()
        assert len(lines) == TRIALS
        deadline = time.monotonic() + 60
        while True:
            status, kind, body = _get(base, "/views")
            assert status == 200 and kind == "application/json; charset=utf-8"
            current = json.loads(body)
            late = [label for label in current["labels"] if label["kind"] == "late_join"]
            unseen = late[0]["count"] if late else 0
            tasks = current["tasks"]
            # every line seen, and the blocks run on them all: the refresh after the last line is
            # due within --refresh of the one before it (XO-009)
            ran = [block["numbers"]["metrics"]["n_trials"] for task in tasks for block in task["blocks"]
                   if block["entry"]["name"] == "outcome_grid" and block["numbers"]]
            if tasks and tasks[0]["trials_seen"] + unseen == TRIALS and ran == [tasks[0]["trials_seen"]] or \
                    time.monotonic() > deadline:
                break
            time.sleep(0.2)
        health = json.loads(_get(base, "/health")[2])
        hrefs = [ref["href"] for task in tasks for block in task["blocks"] for ref in block["figures"]]
        assert "/views/popout_search/outcome_grid/grid.png" in hrefs, hrefs
        fetched = _get(base, "/views/popout_search/outcome_grid/grid.png")
    finally:
        live.send_signal(signal.SIGTERM)
        try:
            live.wait(timeout=30)
        except subprocess.TimeoutExpired:
            live.kill()
            raise

    assert live.returncode == 0, err.text()
    said = out.text() + err.text()
    assert "wlxlf run: stopped" in said and TOKEN not in said

    (task,) = tasks
    assert task["task"] == "popout_search" and task["trials_seen"] == len(lines) - unseen > 0, current
    assert current["session"] == {"id": SESSION, "subject": "REFERENCE", "demo": False}
    assert current["stream"]["receiving"] is True and current["stream"]["lines"] == task["trials_seen"]
    assert {label["kind"] for label in current["labels"]} <= {"rig_scored", "late_join"}, current["labels"]
    blocks = {block["entry"]["name"]: block for block in task["blocks"]}
    assert sorted(blocks) == ["behavior_summary", "outcome_grid"]
    grid = blocks["outcome_grid"]
    assert grid["entry"]["status"] == "ran"
    assert sum(row["n"] for row in grid["numbers"]["tables"]["cells"]) == task["trials_seen"]
    assert grid["numbers"]["metrics"]["n_trials"] == task["trials_seen"]
    assert "rig_scored" in {label["kind"] for label in grid["inputs"]}
    assert grid["pane"] == {"table": "cells", "rows": "condition", "columns": "target_place",
                            "value": "percent_correct", "n": "n"}
    assert blocks["behavior_summary"]["entry"]["status"] == "ran"

    assert health == {"verdict": "ok", "actions": [], "readings": [
        {"key": "session", "label": "Session", "value": SESSION, "featured": True},
        {"key": "subject", "label": "Subject", "value": "REFERENCE", "featured": False},
        {"key": "demo", "label": "Demo", "value": "false", "featured": False}]}

    status, kind, png = fetched
    assert status == 200 and kind == "image/png" and png.startswith(b"\x89PNG\r\n\x1a\n")
    # A figure's first rendering is its bytes (a second, after its layout ran once, may differ by a
    # pixel), so the bytes are compared on one rebuilt figure and the polish read on another.
    first = unseen + 1
    rebuilt = _rebuilt(xtasks, lines, first)
    (view,) = rebuilt.snapshot()[1]
    assert view.trials_seen == task["trials_seen"]
    assert render_png(rebuilt.figure("popout_search", "outcome_grid", "grid")[1].figure) == png
    again = _rebuilt(xtasks, lines, first)
    assert polish_problems(again.figure("popout_search", "outcome_grid", "grid")[1].figure) == []
