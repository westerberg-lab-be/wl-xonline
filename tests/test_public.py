"""No file of this repository names a person's home folder or a computer, because it is public.

After wl-xgameover's `tests/test_fixtures.py` (its `main` at bdf35eb5), whose shapes these are: its
module says why each is what it is. **What it cannot see**: a computer's code name, or any name that
is a plain word; an ID with no number whose word is not one of `KINDS`; a public host's name; and what
a picture shows. A pass says that no name of these shapes is here, not that no computer is named.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

#: The heads of a home folder on macOS and on Linux.
HOME_HEADS = ("/Users/", "/home/")
#: The heads of a host's private temporary folders: macOS's `/private/` (behind its `/tmp` and
#: `/var`), its per-user `/var/folders/`, and a session's scratchpad under `/tmp/claude-`. A plain
#: `/tmp/` path written as an example (`--root /tmp/dry-run`) names no machine, and passes.
TEMP_HEADS = ("/private/", "/var/folders/", "/tmp/claude-")
#: Addresses that name no machine: this one, every interface, and RFC 5737's block for documentation.
EXAMPLES = re.compile(r"127\.0\.0\.1|0\.0\.0\.0|192\.0\.2\.\d{1,3}")
#: Two letters that begin an English compound or a name in code ("re-run2", "is_server"), so no ID.
WORDS_OF_TWO = ("ad", "am", "an", "as", "at", "be", "by", "co", "de", "do", "en", "ex", "go", "he", "if", "in",
                "is", "it", "me", "my", "no", "of", "on", "or", "re", "so", "to", "un", "up", "us", "vs", "we")
#: Common words for a kind of computer, which make an ID of two letters and a word without a number.
KINDS = ("box", "camera", "cluster", "computer", "desktop", "gpu", "host", "kiosk", "laptop", "linux", "mac", "nas",
         "node", "pc", "rig", "server", "station", "storage", "windows", "workstation")
_TWO = rf"(?<![^\W_])(?!(?:{'|'.join(WORDS_OF_TWO)})[-_])[a-z]{{2}}"
#: What names a computer, by its shape. An ID's number has at most two digits.
MACHINES = {
    "a computer's ID": re.compile(rf"{_TWO}[-_](?:[a-z]{{2,12}}\d{{1,2}}|{'|'.join(KINDS)})(?![^\W_])",
                                  re.IGNORECASE),
    "an account at a host": re.compile(r"\bssh\b[^\n]*?[\w.-]+@[\w.-]+|\b[\w.-]+@[\w-]+:[~/]"),
    "a name on a private network": re.compile(r"\b[\w-]+\.(?:local|lan|internal|ts\.net)\b(?!\()"),
    "a numeric address": re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])"),
}


def folders(text: str) -> list[str]:
    """One line per head of a home folder or a host's temporary folder in `text`."""
    return ([f"a home folder ({head})" for head in HOME_HEADS if head in text]
            + [f"a host's temporary folder ({head})" for head in TEMP_HEADS if head in text])


def machines(text: str) -> list[str]:
    """One line per computer's name or address in `text`."""
    return [f"{what} ({name!r})" for what, shape in MACHINES.items()
            for name in dict.fromkeys(match.group(0) for match in shape.finditer(text))
            if not EXAMPLES.fullmatch(name)]


def tree_files() -> list[Path]:
    """Every file of the repository, as git lists it: those committed and those about to be, and neither
    what it ignores nor a neighbor's checkout inside this one, as CI makes them."""
    listed = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT,
                            check=True, capture_output=True).stdout.decode("utf-8")
    return sorted(path for name in listed.split("\0") if name and (path := ROOT / name).is_file())


def test_no_file_of_the_repository_names_a_home_folder_or_a_computer():
    """Its tests and fixtures too, paths as well as text; this file alone holds made-up ones."""
    paths = [path for path in tree_files() if path != Path(__file__).resolve()]
    assert len(paths) > 40
    assert set(paths) >= {ROOT / name for name in (
        ".github/workflows/ci.yml", ".gitignore", "wl.yaml", "tests/conftest.py", "docs/fixtures/health/live-ok.json",
        "docs/superpowers/plans/2026-12-06-wl-xonline.md")}
    found = []
    for path in paths:
        text = str(path.relative_to(ROOT)) + "\n" + path.read_text("utf-8")
        found += [f"{path.relative_to(ROOT)}: {line}" for line in folders(text) + machines(text)]
    assert not found, "\n".join(found)


@pytest.mark.parametrize("text, why", [
    ("reference-zz-box7/x.jsonl", "a computer's ID ('zz-box7')"),
    ("copied from ZZ-Camera12.", "a computer's ID ('ZZ-Camera12')"),
    ("sessions/zz_rig/x", "a computer's ID ('zz_rig')"),
    ("ssh -p 22 someone@somewhere", "an account at a host"),
    ("rsync a someone@somewhere:~/x", "an account at a host"),
    ("at somewhere.local", "a name on a private network ('somewhere.local')"),
    ("at 198.51.100.7 today", "a numeric address ('198.51.100.7')"),
    ("cd /Users/someone/x", "a home folder (/Users/)"),
    ("cd /home/someone/x", "a home folder (/home/)"),
    ("in /private/tmp/x", "a host's temporary folder (/private/)"),
])
def test_each_way_to_name_one_is_found(text, why):
    found = folders(text) + machines(text)
    assert len(found) == 1 and why in found[0], found


def test_what_only_looks_like_one_passes():
    text = "127.0.0.1 0.0.0.0 192.0.2.10 build-1 python-313 re-run2 on-rig in_box is_server wl-xlivefeed --root /tmp/x"
    assert folders(text) + machines(text) == []
