"""What a push's mutation check sweeps from: the last commit whose own check passed
(`tools/judged_base.py`, the workflow's jobs around it, and the gate's reading of the diff).

The Actions API is played by a dictionary of runs, git by a repository made here, and the
workflow's own shell is run as it stands in `.github/workflows/ci.yml`."""

from __future__ import annotations

import importlib.util
import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
REPO = "a-lab/a-package"


def _tool(name: str):
    spec = importlib.util.spec_from_file_location(f"{name}_under_test", ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


judged_base = _tool("judged_base")


def _git(repo: Path, *args: str) -> str:
    names = {f"GIT_{who}_{what}": "a" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")}
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
                          env=os.environ | names).stdout.strip()


def _commit(repo: Path, path: str, text: str) -> str:
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / path).write_text(text)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", path)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path) -> Path:
    _git(tmp_path, "init", "-q", "-b", "main")
    return tmp_path


def _api(*runs: tuple):
    """The two listings the tool reads, of `(head sha, event, the marker's conclusion or None[, its name])`."""
    def fetch(path: str) -> dict:
        page = int(path.rpartition("page=")[2])
        if "/workflows/ci.yml/runs?" in path:
            assert "status=completed" in path
            rows = [{"id": n, "event": run[1], "head_sha": run[0]} for n, run in enumerate(runs)]
            return {"workflow_runs": rows[(page - 1) * 100:page * 100]}
        run = runs[int(path.partition("/actions/runs/")[2].partition("/")[0])]
        jobs = [{"name": "test (3.13)", "conclusion": "success"}, {"name": "mutation (1)", "conclusion": "success"}]
        if run[2] is not None:
            jobs.append({"name": run[3] if len(run) > 3 else judged_base.JOB + run[0], "conclusion": run[2]})
        return {"jobs": jobs[(page - 1) * 100:page * 100]}
    return fetch


def _found(repo: Path, *runs: tuple) -> str | None:
    return judged_base.judged(_api(*runs), REPO, "2027-01-01", judged_base.history(repo))


def test_a_failed_push_s_changes_are_swept_with_the_next_one(repo, monkeypatch):
    """The gap itself (XO-012): the second push failed, so the third sweeps from the first."""
    first = _commit(repo, "wl_xlivefeed/tracker.py", "a = 1\n")
    second = _commit(repo, "wl_xlivefeed/stream.py", "a = 1\n")
    _commit(repo, "wl_xlivefeed/live.py", "a = 1\n")
    base = _found(repo, (second, "push", None), (first, "push", "success"))
    assert base == first
    gate = _tool("mutation_gate")
    monkeypatch.setattr(gate, "ROOT", repo)
    assert gate.select(gate.changed_files(base), changed_only=True)[0] == ["live", "stream"]


def test_the_nearest_judged_commit_is_the_base_whatever_order_the_runs_come_in(repo):
    first, second = (_commit(repo, "a.py", f"{n}\n") for n in range(2))
    _commit(repo, "a.py", "last\n")
    runs = (first, "push", "success"), (second, "workflow_dispatch", "success")
    assert _found(repo, *runs) == _found(repo, *reversed(runs)) == second


def test_a_commit_judged_already_is_its_own_base(repo):
    only = _commit(repo, "a.py", "1\n")
    assert _found(repo, (only, "push", "success")) == only


def test_only_a_marker_that_passed_for_that_very_commit_of_this_history_counts(repo):
    first = _commit(repo, "a.py", "1\n")
    _git(repo, "checkout", "-qb", "aside")
    aside = _commit(repo, "a.py", "aside\n")
    _git(repo, "checkout", "-q", "main")
    second = _commit(repo, "a.py", "2\n")
    for run in ((second, "push", "failure"), (second, "push", "skipped"), (second, "push", "cancelled"),
                (second, "push", None),
                # Another commit's marker, and a pull request's run, whose workflow anyone may write.
                (second, "push", "success", judged_base.JOB + first), (second, "pull_request", "success"),
                # A scheduled run sweeps nothing on most nights.
                (second, "schedule", "success"),
                (aside, "push", "success")):
        assert _found(repo, run) is None, run
        assert _found(repo, run, (first, "push", "success")) == first, run


def test_a_judged_branch_merged_leaves_only_what_main_had_besides(repo, monkeypatch):
    _commit(repo, "wl_xlivefeed/tracker.py", "a = 1\n")
    _git(repo, "checkout", "-qb", "branch")
    tip = _commit(repo, "wl_xlivefeed/stream.py", "a = 1\n")
    _git(repo, "checkout", "-q", "main")
    _commit(repo, "wl_xlivefeed/live.py", "a = 1\n")
    _git(repo, "merge", "-q", "--no-ff", "-m", "merge", "branch")
    assert _found(repo, (tip, "push", "success")) == tip
    gate = _tool("mutation_gate")
    monkeypatch.setattr(gate, "ROOT", repo)
    assert gate.changed_files(tip) == ["wl_xlivefeed/live.py"]


def test_every_page_of_runs_is_read(repo):
    first = _commit(repo, "a.py", "1\n")
    _commit(repo, "a.py", "2\n")
    assert _found(repo, *[("0" * 40, "push", None)] * 150, (first, "push", "success")) == first


def test_an_error_prints_no_commit_and_is_no_success(repo, monkeypatch, capsys):
    def down(path):
        raise RuntimeError("HTTP 403")

    _commit(repo, "a.py", "1\n")
    monkeypatch.chdir(repo)
    monkeypatch.setattr(judged_base, "gh_api", down)
    with pytest.raises(RuntimeError):
        judged_base.main([REPO])
    assert judged_base.main([]) == 2
    monkeypatch.setattr(judged_base, "gh_api", _api())
    assert judged_base.main([REPO]) == 0  # no commit found is no error, and prints none either
    assert capsys.readouterr().out == ""


def test_a_moved_file_is_named_by_both_its_paths(repo, monkeypatch):
    """git's rename detection lists the new path alone, so a test file moved away from its module
    left the module unswept."""
    base = _commit(repo, "tests/test_tracker.py", "".join(f"line_{n} = {n}\n" for n in range(20)))
    (repo / "tests" / "test_tracker.py").rename(repo / "tests" / "test_other.py")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "move")
    gate = _tool("mutation_gate")
    monkeypatch.setattr(gate, "ROOT", repo)
    changed = gate.changed_files(base)
    assert sorted(changed) == ["tests/test_other.py", "tests/test_tracker.py"]
    assert gate.select(changed, changed_only=True)[0] == ["tracker"]


# ---- the workflow ----------------------------------------------------------------------------------

JOBS = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))["jobs"]


def _select(tmp_path: Path, tool: str, base_ref: str = "") -> str:
    """What the workflow's own step hands every part, with `tool` as `tools/judged_base.py`."""
    (step,) = [step for step in JOBS["mutation-base"]["steps"] if step.get("id") == "base"]
    (tmp_path / "tools").mkdir(exist_ok=True)
    (tmp_path / "tools" / "judged_base.py").write_text(tool)
    out = tmp_path / "out"
    out.write_text("")
    subprocess.run(["bash", "-e", "-c", step["run"]], cwd=tmp_path, check=True, capture_output=True,
                   env=os.environ | {"GITHUB_OUTPUT": str(out), "BASE_REF": base_ref, "REPOSITORY": REPO})
    (line,) = out.read_text().splitlines()
    return line.removeprefix("select=")


def test_the_step_sweeps_everything_wherever_it_cannot_tell(tmp_path):
    sha = "ab" * 20
    assert _select(tmp_path, f"print('{sha}')") == f"--changed-only --base {sha}"
    for tool in ("", "raise SystemExit(1)", "print('main')", f"print('{sha}'); raise SystemExit(1)",
                 f"print('{sha}'); print('{sha}')"):
        assert _select(tmp_path, tool) == "--all", tool
    # A pull request is judged whole, against the branch it would join.
    assert _select(tmp_path, "raise SystemExit(1)", "main") == "--changed-only --base origin/main"


def test_every_part_sweeps_from_one_base_and_the_marker_needs_every_part():
    base, parts, marker = JOBS["mutation-base"], JOBS["mutation"], JOBS["mutation-judged"]
    assert base["outputs"] == {"select": "${{ steps.base.outputs.select }}"}
    assert base["permissions"] == {"actions": "read", "contents": "read"}
    assert [step["with"]["fetch-depth"] for step in base["steps"] if "with" in step] == [0]
    assert parts["needs"] == "mutation-base"
    (gate,) = [step for step in parts["steps"] if "mutation_gate.py" in step.get("run", "")]
    assert gate["env"]["SELECT"] == "${{ needs.mutation-base.outputs.select }}"
    assert gate["run"] == ('python tools/mutation_gate.py ${SELECT:?} --shard "${{ matrix.part }}/'
                           f'{len(parts["strategy"]["matrix"]["part"])}"')
    assert marker["name"] == judged_base.JOB + "${{ github.sha }}"
    assert marker["needs"] == ["mutation", "mutation-full"]
    assert " ".join(marker["if"].split()) == (
        "!cancelled() && ((github.event_name == 'push' && needs.mutation.result == 'success') || "
        "(github.event_name == 'workflow_dispatch' && needs.mutation-full.result == 'success'))")
    assert not any("continue-on-error" in job or any("continue-on-error" in step for step in job["steps"])
                   for job in JOBS.values())
