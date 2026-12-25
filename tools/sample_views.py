#!/usr/bin/env python3
"""Write the sample views (`docs/fixtures/views/`) and `/health` answers (`docs/fixtures/health/`)
that wl.works' and the console's contract tests read (the plan's Task 6).

Each sample is what `wlxlf run` serves, built by this package's own code (`Tracker`, `LiveRunner`,
`views.dump`, `httpd.health`) from a simulated session of the pop-out search: wl-xtasks
`tasks/popout_search.py`, its plain run of 60 trials, seed 5, run by `wlx run` from a wl-xcon
checkout on its simulators (`tools/measure_live.py`'s `simulate`), with the pop-out's test
declaration (`tests/fixtures/declarations/popout_live.toml`). The stream's facts (its endpoint, a
documentation address of RFC 5737, and the age of its last line) are set here, as a sample's are.

- `popout-running`: every line seen, the last 2 s ago;
- `popout-late-join`: the live PC joined at trial 21, and one line after it was lost on the network;
- `popout-demo`: a demo (`demo-...`, under `REFERENCE`), every line seen;
- `popout-no-declaration`: the task declares nothing, so nothing runs live;
- `popout-not-receiving`: as running, the last line 412 s ago, past `--quiet-after`.

`live-ok` is `popout-running`'s `/health`, and `live-degraded` is `popout-not-receiving`'s.
`tests/test_views.py` validates each and holds the `/health` samples to `httpd.health`.

    python tools/sample_views.py --xcon ../wl-xcon --xtasks-library ../wl-xtasks
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _path in (ROOT, ROOT / "tools"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import wl_xgameover  # noqa: E402
from measure_live import DECLARATION, simulate  # noqa: E402

from wl_xlivefeed import __version__, httpd, views  # noqa: E402
from wl_xlivefeed.live import LiveRunner  # noqa: E402
from wl_xlivefeed.stream import Envelope, Frame  # noqa: E402
from wl_xlivefeed.tracker import Tracker  # noqa: E402
from wl_xlivefeed.views import RunnerInfo, StreamState, Views  # noqa: E402

TRIALS = 60
PUBLISHER = "5e1f0c2a9b7d4e63"
ENDPOINT = "tcp://192.0.2.10:5600"


def _built(lines: list[bytes], xtasks: Path, *, session: str, demo: bool = False, first: int = 1,
           lost: tuple[int, ...] = (), age: float = 2.0, receiving: bool = True) -> Views:
    """The views after `lines` from trial `first` on, the trials in `lost` sent but never received."""
    tracker = Tracker()
    runner = LiveRunner(xtasks, every_trials=1, tracker=tracker)
    for seq, line in enumerate(lines):
        decoded = json.loads(line)
        if decoded["trial_number"] < first or decoded["trial_number"] in lost:
            continue
        accepted = tracker.see(Frame(Envelope(1, PUBLISHER, seq, session, "popout_search", decoded.get("run", 0),
                                              demo), line, 0.0))
        runner.add(accepted)
    runner.finish()
    info, tasks = runner.snapshot()
    return Views(runner=RunnerInfo(wl_xlivefeed_version=__version__, wl_xgameover_version=wl_xgameover.__version__),
                 stream=StreamState(endpoint=ENDPOINT, receiving=receiving, publisher=PUBLISHER, stream_schema=1,
                                    lines=tracker.lines, last_line_age_s=age),
                 session=info, labels=list(tracker.labels(session)), tasks=tasks)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--xcon", type=Path, required=True)
    parser.add_argument("--xtasks-library", type=Path, required=True)
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        record = simulate(args.xcon.resolve(), args.xtasks_library.resolve(), folder, TRIALS)
        lines = [line for line in record.read_bytes().splitlines() if line.strip()]
        declared = folder / "declared"
        (declared / "tasks" / "popout_search").mkdir(parents=True)
        (declared / "tasks" / "popout_search" / "analysis.toml").write_text(
            DECLARATION.read_text(encoding="utf-8"), encoding="utf-8")
        bare = folder / "bare"
        (bare / "tasks").mkdir(parents=True)
        samples = {
            "popout-running": _built(lines, declared, session="2027-01-14_01"),
            "popout-late-join": _built(lines, declared, session="2027-01-14_01", first=21, lost=(33,)),
            "popout-demo": _built(lines, declared, session="demo-20270114-101500", demo=True),
            "popout-no-declaration": _built(lines, bare, session="2027-01-14_01"),
            "popout-not-receiving": _built(lines, declared, session="2027-01-14_01", age=412.0, receiving=False),
        }
    out = ROOT / "docs" / "fixtures" / "views"
    out.mkdir(parents=True, exist_ok=True)
    for name, sample in samples.items():
        out.joinpath(f"{name}.json").write_bytes(views.dump(sample))
    health = ROOT / "docs" / "fixtures" / "health"
    health.mkdir(parents=True, exist_ok=True)
    for name, view in (("live-ok", "popout-running"), ("live-degraded", "popout-not-receiving")):
        answer = httpd.health(samples[view], views_bytes=len(views.dump(samples[view])))
        health.joinpath(f"{name}.json").write_text(json.dumps(answer, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(samples)} views to {out} and 2 answers to {health}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
