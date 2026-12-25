"""The three ask files name their asks, each with its reason, its status and what holds until it arrives.

They are documents sent to other repositories by whoever relays them, so what is checked is that each
ask is whole: a heading per ask ID in order, and under it a `Status`, a `Why` and an `Until it arrives`
line. A fourth part, `What wl-xonline does with it`, is held for the wl-xgameover and wl.works files, whose
readers asked what the ask costs them. Hand-broken in a scratch copy (a heading removed, a `Why` removed,
an ID renamed) to see each check fail (2026-12-06).
"""

from __future__ import annotations

import re
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"

ASKS = {
    "pending-wl-xgameover-amendments.md": ["XE1", "XE2", "XE3", "XE4", "XE5", "XE6"],
    "pending-wl-works-amendments.md": ["W1", "W2", "W3", "W4"],
    "pending-wl-xcon-amendments.md": ["N1", "N2"],
}
# The asks are dated records, so they keep the names of their dates (wl-xonline).
HEADING = re.compile(r"^## ([A-Z]+\d+)\. ", re.MULTILINE)
STATUS = re.compile(r"^\*\*Status:\*\* (drafted|sent) \d{4}-\d{2}-\d{2}", re.MULTILINE)


def _sections(name: str) -> dict[str, str]:
    text = (DOCS / name).read_text()
    marks = list(HEADING.finditer(text))
    return {
        m[1]: text[m.start() : (marks[i + 1].start() if i + 1 < len(marks) else len(text))]
        for i, m in enumerate(marks)
    }


def test_each_file_holds_its_asks_in_order():
    for name, ids in ASKS.items():
        assert list(_sections(name)) == ids, name


def test_each_ask_has_a_status_a_reason_and_what_holds_until_it_arrives():
    bad = []
    for name in ASKS:
        for ask, body in _sections(name).items():
            if not STATUS.search(body):
                bad.append((ask, "no `**Status:** drafted|sent YYYY-MM-DD`"))
            for part in ("**Why:**", "**Until it arrives:**"):
                if part not in body:
                    bad.append((ask, f"no {part}"))
    assert bad == [], bad


def test_the_xgameover_and_works_asks_say_what_wl_xlivefeed_does_with_them():
    bad = [
        ask
        for name in ("pending-wl-xgameover-amendments.md", "pending-wl-works-amendments.md")
        for ask, body in _sections(name).items()
        if ask != "W4" and "**What wl-xonline does with it:**" not in body
    ]
    assert bad == [], bad


def test_the_xgameover_asks_name_the_test_that_reads_them():
    bad = [
        ask
        for ask, body in _sections("pending-wl-xgameover-amendments.md").items()
        if "**The test that reads it:**" not in body
    ]
    assert bad == [], bad
