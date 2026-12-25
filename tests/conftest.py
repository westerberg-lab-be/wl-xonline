"""Find the four neighboring checkouts the tests read, and put wl-xcon and wl-xsavefile on the path.

wl-xlivefeed reads the trial stream wl-xcon's rig publishes, and runs its tests on wl-xcon's own
simulated sessions; it reads each task's analysis declaration from wl-xtasks; wl-xgameover's
readers, which the tests hold the live rows to, import wl-xsavefile's; and those tests read the
session records wl-xgameover's own tests copied, from its checkout. None of the four is installed by
`pip install -e .` here: each is a checkout, found

1. beside this repository (`../wl-xcon`), the natural layout on a laptop;
2. inside it (`./wl-xcon`), where CI checks it out -- `actions/checkout` resolves its `path`
   against `$GITHUB_WORKSPACE` and refuses anything that escapes it, so `path: ../wl-xcon` fails
   the step (wl-xcon's `tests/conftest.py` records how that was found);
3. or at the path named by `WLXLF_XCON`, `WLXLF_XTASKS`, `WLXLF_XSAVEFILE` or `WLXLF_XGAMEOVER`, which wins
   when set.

wl-xcon and wl-xsavefile go on `sys.path`, as wl-xgameover's tests put wl-xsavefile there: their modules
are imported from the checkout, and `pip install -e` of either would pull its whole stack.
**wl-xgameover is not put on the path**: it is this package's dependency, installed from the commit
`pyproject.toml` pins, and its checkout, at that commit, is read for its session fixtures alone.

**A missing checkout skips the tests that need it, locally. Under `WLXLF_REQUIRE_XCON=1`,
`WLXLF_REQUIRE_XTASKS=1`, `WLXLF_REQUIRE_XSAVEFILE=1` or `WLXLF_REQUIRE_XGAMEOVER=1` it fails them
instead**, as CI sets all four: a contract test that is allowed to not run is not a contract test.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

#: Each neighbor: (the variable naming its path, the variable that makes its absence a failure,
#: a file whose presence says this is the right checkout).
_NEIGHBORS = {
    "wl-xcon": ("WLXLF_XCON", "WLXLF_REQUIRE_XCON", Path("wl_xcon") / "__init__.py"),
    "wl-xtasks": ("WLXLF_XTASKS", "WLXLF_REQUIRE_XTASKS", Path("tasks")),
    "wl-xsavefile": ("WLXLF_XSAVEFILE", "WLXLF_REQUIRE_XSAVEFILE", Path("wl_xsavefile") / "__init__.py"),
    "wl-xgameover": ("WLXLF_XGAMEOVER", "WLXLF_REQUIRE_XGAMEOVER", Path("tests") / "fixtures" / "sessions" / "PROVENANCE.md"),
}

#: The neighbors whose modules the tests import from the checkout.
_ON_THE_PATH = ("wl-xcon", "wl-xsavefile")


def find_checkout(name: str) -> Path | None:
    """The first candidate for `name` holding its marker file: the variable's path, beside this
    repository, then inside it. None when no candidate does."""
    variable, _, marker = _NEIGHBORS[name]
    candidates = []
    if os.environ.get(variable):
        candidates.append(Path(os.environ[variable]).expanduser())
    candidates += [ROOT.parent / name, ROOT / name]
    return next((c.resolve() for c in candidates if (c / marker).exists()), None)


for _name in _ON_THE_PATH:
    _found = find_checkout(_name)
    if _found is not None and str(_found) not in sys.path:
        sys.path.insert(0, str(_found))


def _required(name: str) -> Path:
    """The checkout, or a skip -- a failure instead when its `WLXLF_REQUIRE_*` variable is `1`."""
    variable, require, marker = _NEIGHBORS[name]
    found = find_checkout(name)
    if found is not None:
        return found
    where = f"${variable}, {ROOT.parent / name} or {ROOT / name}"
    if os.environ.get(require) == "1":
        pytest.fail(
            f"{require}=1 but no {name} checkout holding {marker} was found at {where}; "
            f"a test that needs it would report a check nobody ran"
        )
    pytest.skip(f"no {name} checkout holding {marker} at {where}")


@pytest.fixture(scope="session")
def xcon_root() -> Path:
    """The wl-xcon checkout, already on `sys.path`: the rig's trial stream and its simulated
    sessions."""
    return _required("wl-xcon")


@pytest.fixture(scope="session")
def trialstream(xcon_root: Path):
    """wl-xcon's `wl_xcon.trialstream`, imported from the checkout: the rig's own framing
    (`frames`), its stream (`ZmqTrialStream`) and its key files, which the tests read this
    package against rather than a copy of them."""
    where = xcon_root / "wl_xcon" / "trialstream.py"
    assert where.is_file(), f"the wl-xcon checkout has no {where}: it is older than its trial stream (2026-12-07)"
    import importlib

    module = importlib.import_module("wl_xcon.trialstream")
    assert Path(module.__file__).resolve().is_relative_to(xcon_root), (
        f"wl_xcon.trialstream was imported from {module.__file__}, not from {xcon_root}")
    return module


@pytest.fixture(scope="session")
def xtasks_root() -> Path:
    """The wl-xtasks checkout, whose `tasks/<task name>/` hold the analysis declarations."""
    return _required("wl-xtasks")


@pytest.fixture(scope="session")
def xsavefile_root() -> Path:
    """The wl-xsavefile checkout, already on `sys.path`: wl-xgameover's readers import it."""
    return _required("wl-xsavefile")


@pytest.fixture(scope="session")
def xgameover_root() -> Path:
    """The wl-xgameover checkout, at the commit `pyproject.toml` pins, whose `tests/fixtures/sessions/`
    hold the session records its own tests copied from wl-xcon (its `PROVENANCE.md` says how)."""
    return _required("wl-xgameover")


@pytest.fixture(scope="session")
def xgameover_sessions(xgameover_root: Path) -> dict[str, Path]:
    """Each session folder wl-xgameover's tests copied, by its path under their `sessions/`: the
    pop-out's (`popout-standard`), the two reference sessions and the three fuzzed ones, each the
    folder holding `xcon/trials.jsonl`."""
    sessions = xgameover_root / "tests" / "fixtures" / "sessions"
    found = {path.parent.parent.relative_to(sessions).as_posix(): path.parent.parent
             for path in sorted(sessions.rglob("xcon/trials.jsonl"))}
    assert len(found) == 6, f"wl-xgameover's copied sessions are six; found {sorted(found)}"
    return found
