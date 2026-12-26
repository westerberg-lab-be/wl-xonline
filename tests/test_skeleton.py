"""The skeleton holds: the package imports, the license is the lab's, no retired navy is written
anywhere, the manifest names this package as the registry knows it, and the mutation tools are
wl-xcon's own, changed only in the constants that name the package."""

from __future__ import annotations

import ast
import configparser
import difflib
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

#: The navies retired by the lab's style (wl-style's BRAND.md §2), in each spelling they were
#: written in. Matched case-insensitively.
RETIRED_NAVIES = ("#050c19", "#0d1b33", "rgb(5, 12, 25)", "rgb(13, 27, 51)")

#: The folders whose text is checked. `.venv` and the neighboring checkouts are not ours.
CHECKED = ("wl_xlivefeed", "tests", "docs", "tools")

#: Files that name the retired values only to forbid them: this test, and the plan, whose Global
#: Constraints spell them out. Each by its path, so a new file is never exempt.
_FORBIDDERS = {
    Path(__file__).resolve(),
    (ROOT / "docs" / "superpowers" / "plans" / "2026-12-06-wl-xonline.md").resolve(),
}

#: Each file copied from wl-xcon's `tools/`, and the top-level names whose assignments are the
#: only lines allowed to differ from wl-xcon's at the commit its provenance lines name. The
#: plugin is copied unchanged: `tools/mutate.py` loads it by its wl-xcon name.
COPIED = {
    "tools/mutate.py": {"PACKAGE_DIR", "MAP_DIRS"},
    "tools/mutation_gate.py": {"PACKAGE", "RETURNS", "EXEMPT"},
    "tools/suite_progress/wlx_suite_progress.py": set(),
    "tools/suite_progress/coverage.ini": {"source"},
}

#: The functions of a copy taken from a later wl-xcon than the rest of it: their code is wl-xcon's at
#: the commit `wl.yaml`'s `forked_from` names, the one the copy was last reconciled with.
CARRIED = {"tools/mutation_gate.py": ("select", "changed_files")}

#: Every line of a copy's provenance block starts with this; nothing else in a copy may.
PROVENANCE = "# [wl-xlivefeed] "
COMMIT = re.compile(r"\b[0-9a-f]{40}\b")


def _text_files():
    for folder in CHECKED:
        for path in sorted((ROOT / folder).rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts and path.resolve() not in _FORBIDDERS:
                try:
                    yield path, path.read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    continue


def test_the_package_imports():
    import wl_xlivefeed

    assert wl_xlivefeed.__version__ == "0.0.1"


def test_the_license_is_wl_xcons(xcon_root):
    """The same Apache-2.0 text as wl-xcon's, wl-xtasks' and wl-xgameover's, byte for byte."""
    assert (ROOT / "LICENSE").read_bytes() == (xcon_root / "LICENSE").read_bytes()


def test_no_retired_navy_and_no_color_words():
    """`#050C19` and `#0D1B33` are retired, and the word "navy" is `#000080` to every library that
    reads it: the lab's navy is written `#030711`, by hex, always."""
    found = [
        (str(path.relative_to(ROOT)), value)
        for path, text in _text_files()
        for value in RETIRED_NAVIES
        if value in text.lower()
    ]
    assert found == [], f"retired navies written: {found}"

    words = []
    for path in sorted((ROOT / "wl_xlivefeed").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if node.value.strip().lower() == "navy":
                    words.append((str(path.relative_to(ROOT)), node.lineno))
    assert words == [], f'"navy" passed as a color (it is #000080; write #030711): {words}'


def test_the_manifest_names_this_package():
    import yaml

    manifest = yaml.safe_load((ROOT / "wl.yaml").read_text(encoding="utf-8"))
    assert manifest["slug"] == "wl-xlivefeed"
    assert manifest["lifecycle"] == "active"
    assert manifest["remote"] == "https://github.com/westerberg-lab-be/wl-xlivefeed.git"
    assert manifest["visibility"] == "public"
    assert manifest["class"] == "application"


def _provenance(rel: str, lines: list[str]) -> tuple[str, list[str]]:
    """The commit the copy's provenance block names, and the copy without that block. The block
    is one run of lines, names the file it was copied from, and names exactly one commit."""
    marked = [n for n, line in enumerate(lines) if line.startswith(PROVENANCE)]
    assert marked, f"{rel}: no provenance lines (each starts {PROVENANCE!r})"
    assert marked == list(range(marked[0], marked[-1] + 1)), (
        f"{rel}: the provenance lines are not one block: lines {[n + 1 for n in marked]}"
    )
    block = " ".join(lines[n][len(PROVENANCE) :].strip() for n in marked)
    assert f"wl-xcon's `{rel}`" in block, f"{rel}: the provenance does not name wl-xcon's `{rel}`"
    commits = set(COMMIT.findall(block))
    assert len(commits) == 1, f"{rel}: the provenance names {len(commits)} commits, not one"
    return commits.pop(), [line for n, line in enumerate(lines) if n not in set(marked)]


def _spans(rel: str, text: str, names: set[str]) -> tuple[set[int], set[str]]:
    """The 0-based line numbers of the allowed assignments in `text`, and the names found."""
    lines, found = set(), set()
    if rel.endswith(".py"):
        for node in ast.parse(text, filename=rel).body:
            targets = (
                node.targets if isinstance(node, ast.Assign)
                else [node.target] if isinstance(node, ast.AnnAssign)
                else []
            )
            for target in targets:
                if isinstance(target, ast.Name) and target.id in names:
                    found.add(target.id)
                    lines.update(range(node.lineno - 1, node.end_lineno))
    else:
        for n, line in enumerate(text.splitlines()):
            key = line.partition("=")[0].strip()
            if "=" in line and not line.lstrip().startswith(("#", ";")) and key in names:
                found.add(key)
                lines.add(n)
    return lines, found


def _show(xcon_root: Path, commit: str, rel: str) -> str:
    """wl-xcon's `rel` at `commit`."""
    shown = subprocess.run(["git", "-C", str(xcon_root), "show", f"{commit}:{rel}"], capture_output=True, text=True)
    assert shown.returncode == 0, (
        f"{rel}: wl-xcon's checkout at {xcon_root} cannot show {commit}:{rel} "
        f"(a shallow clone? CI checks wl-xcon out with its history): {shown.stderr.strip()}"
    )
    return shown.stdout


def _function(text: str, name: str) -> tuple[set[int], str]:
    """The 0-based line numbers of the module's function `name`, and its code as the parser reads it,
    its docstring aside."""
    (node,) = [node for node in ast.parse(text).body if isinstance(node, ast.FunctionDef) and node.name == name]
    lines = set(range(node.lineno - 1, node.end_lineno))
    if ast.get_docstring(node) is not None:
        node.body = node.body[1:]
    return lines, ast.dump(node)


def test_the_carried_functions_are_wl_xcons_at_the_commit_reconciled_with(xcon_root):
    import yaml

    tools = yaml.safe_load((ROOT / "wl.yaml").read_text(encoding="utf-8"))["tools"]
    reconciled = {tool["at"]: tool["forked_from"]["commit"] for tool in tools
                  if tool.get("forked_from", {}).get("package") == "wl-xcon"}
    assert {rel.removesuffix("/") for rel in reconciled} == {
        "tools/mutate.py", "tools/mutation_gate.py", "tools/suite_progress"}
    for rel, names in CARRIED.items():
        ours, theirs = (ROOT / rel).read_text(encoding="utf-8"), _show(xcon_root, reconciled[rel], rel)
        for name in names:
            assert _function(ours, name)[1] == _function(theirs, name)[1], f"{rel}: {name}"


def test_the_mutation_tools_differ_from_wl_xcons_only_in_their_constants(xcon_root):
    """Each copy, with its provenance lines set aside, is wl-xcon's file at the commit they name,
    except the assignments that name the package and the functions `CARRIED` names. Any other edit
    made here shows as a line outside them."""
    stray = []
    for rel, names in COPIED.items():
        lines = (ROOT / rel).read_text(encoding="utf-8").splitlines()
        commit, copy = _provenance(rel, lines)
        shown = _show(xcon_root, commit, rel)
        original = shown.splitlines()
        copy_allowed, copy_names = _spans(rel, "\n".join(copy) + "\n", names)
        original_allowed, original_names = _spans(rel, shown, names)
        assert copy_names == names and original_names == names, (
            f"{rel}: the allowed assignments {sorted(names)} are not all in both files "
            f"(copy {sorted(copy_names)}, wl-xcon {sorted(original_names)})"
        )
        for name in CARRIED.get(rel, ()):
            copy_allowed |= _function("\n".join(copy), name)[0]
            original_allowed |= _function(shown, name)[0]
        matcher = difflib.SequenceMatcher(None, original, copy, autojunk=False)
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "equal":
                continue
            stray += [(rel, "wl-xcon", n + 1, original[n]) for n in range(i1, i2) if n not in original_allowed]
            stray += [(rel, "copy", n + 1, copy[n]) for n in range(j1, j2) if n not in copy_allowed]
    assert stray == [], f"lines that differ outside the package's constants: {stray}"


def test_the_copied_constants_name_this_package():
    """What the diff above allows to differ, it allows only so these can say `wl_xlivefeed`."""
    values = {}
    for rel in ("tools/mutate.py", "tools/mutation_gate.py"):
        for node in ast.parse((ROOT / rel).read_text(encoding="utf-8")).body:
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                if node.targets[0].id in {"PACKAGE_DIR", "PACKAGE", "MAP_DIRS"}:
                    values[node.targets[0].id] = ast.literal_eval(node.value)
    assert values == {
        "PACKAGE_DIR": "wl_xlivefeed",
        "MAP_DIRS": ("wl_xlivefeed", "tests"),
        "PACKAGE": "wl_xlivefeed",
    }
    coverage = configparser.ConfigParser(interpolation=None)
    coverage.read(ROOT / "tools" / "suite_progress" / "coverage.ini", encoding="utf-8")
    assert coverage["run"]["source"] == "wl_xlivefeed"


def test_wl_xgameover_is_pinned_at_one_commit_everywhere(xgameover_root):
    """`pyproject.toml` installs wl-xgameover at a commit, `wl.yaml` records it as `pinned_at`, and CI
    checks the same commit out for its session fixtures in every job: the tests read the fixtures of
    the code they run. The checkout found here is at that commit too."""
    import tomllib

    import yaml

    dependencies = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    pins = [match[1] for dependency in dependencies
            if (match := re.fullmatch(r"wl-xgameover @ git\+https://github\.com/westerberg-lab-be/wl-xgameover\.git@"
                                      r"([0-9a-f]{40})", dependency))]
    assert len(pins) == 1, dependencies
    (pin,) = pins
    manifest = yaml.safe_load((ROOT / "wl.yaml").read_text(encoding="utf-8"))
    assert [item.get("pinned_at") for item in manifest["requires"] if item["name"] == "wl-xgameover"] == [pin]
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    assert workflow["env"]["WL_XGAMEOVER_PIN"] == pin
    theirs = yaml.safe_load((xgameover_root / "wl.yaml").read_text(encoding="utf-8"))
    assert [workflow["env"]["WL_XSAVEFILE_PIN"]] == [
        item["pinned_at"] for item in theirs["requires"] if item["name"] == "wl-xsavefile"]
    # The two that run no test of ours: what the mutation check sweeps from, and what it passed on.
    aside = {"mutation-base", "mutation-judged"}
    assert aside < set(workflow["jobs"])
    for name, job in ((name, job) for name, job in workflow["jobs"].items() if name not in aside):
        checkouts = {step["with"]["repository"].partition("/")[2]: step["with"]["ref"] for step in job["steps"]
                     if "repository" in step.get("with", {})}
        assert checkouts == {"wl-xgameover": "${{ env.WL_XGAMEOVER_PIN }}", "wl-xsavefile": "${{ env.WL_XSAVEFILE_PIN }}",
                             "wl-xcon": "main", "wl-xtasks": "main"}, name
        required = [{key: value for key, value in step["env"].items() if key.startswith("WLXLF_")}
                    for step in job["steps"] if "WLXLF_REQUIRE_XCON" in step.get("env", {})]
        assert required == [dict.fromkeys((f"WLXLF_REQUIRE_{which}" for which in (
            "XSAVEFILE", "XTASKS", "XCON", "XGAMEOVER")), "1")], name
    head = subprocess.run(["git", "-C", str(xgameover_root), "rev-parse", "HEAD"], capture_output=True, text=True)
    assert head.stdout.strip() == pin, f"the wl-xgameover checkout at {xgameover_root} is at {head.stdout.strip()}, not {pin}"
