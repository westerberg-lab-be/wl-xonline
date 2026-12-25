"""`wlxlf` (`wl_xlivefeed/cli.py`): `wlxlf run`'s refusals, each naming the file by its path and never
its contents; every default labeled; `wlxlf schemas export`; and the views it serves, with the last
line's age read at request time and `--quiet-after` deciding what is receiving.

These run in-process and never reach a stream: the end-to-end run, with the rig's own stream, is
`tests/test_end_to_end.py`.
"""

from __future__ import annotations

import argparse
import json
import socket
import subprocess
import sys
from pathlib import Path

import pytest
import zmq

from wl_xlivefeed import cli
from wl_xlivefeed.cli import DEFAULTS, TokenRefused, main, read_token
from wl_xlivefeed.stream import Envelope, Frame

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "Tk-cli-0123456789"


def _reader_key(path: Path) -> Path:
    """A reader's key file in the shape wl-xcon's `wlx trial-stream-key reader` writes (ZPL: the
    reader's keypair, the rig's public key), made here so these tests need no wl-xcon."""
    public, secret = zmq.curve_keypair()
    rig, _ = zmq.curve_keypair()
    path.write_text(f'metadata\ncurve\n    public-key = "{public.decode()}"\n    secret-key = "{secret.decode()}"\n'
                    f'stream\n    rig-public-key = "{rig.decode()}"\n', encoding="ascii")
    return path


@pytest.fixture(autouse=True)
def nothing_runs(monkeypatch):
    """No test here means `wlxlf run` to go on running: one that a broken check lets that far fails
    at once, where it would serve for ever (`test_end_to_end.py` runs it for real)."""
    def start(self) -> None:
        pytest.fail("wlxlf run went on to read the stream")

    monkeypatch.setattr(cli.stream.Subscriber, "start", start)


@pytest.fixture
def setup(tmp_path):
    """A token file, a reader's key, and a wl-xtasks tree with nothing declared, each outside any
    checkout; and `argv(**changes)`, `wlxlf run`'s arguments with any of them changed."""
    token = tmp_path / "token"
    token.write_text(f"{TOKEN}\n", encoding="ascii")
    key = _reader_key(tmp_path / "live-pc.key")
    xtasks = tmp_path / "xtasks"
    (xtasks / "tasks").mkdir(parents=True)

    def argv(**changes) -> list[str]:
        given = {"--stream": "tcp://127.0.0.1:9", "--stream-key": str(key), "--xtasks": str(xtasks),
                 "--http": "127.0.0.1:0", "--token-file": str(token)}
        given.update({f"--{name.replace('_', '-')}": value for name, value in changes.items()})
        return ["run", *[part for flag, value in given.items() if value is not None for part in (flag, value)]]

    return argv


def test_run_refuses_a_missing_token_file_naming_the_path(setup, tmp_path, capsys):
    """Exit 1, one sentence naming the file by its path, nothing started. The same for a token
    file that is a folder, empty, not ASCII, holding a space, or inside a git checkout; and for a
    reader's key or a wl-xtasks that will not read."""
    missing = tmp_path / "nowhere" / "token"
    assert main(setup(token_file=str(missing))) == 1
    said = capsys.readouterr().err
    assert said == f"wlxlf run: refused: the views' token file {missing} does not exist\n"

    (tmp_path / "empty").write_text("  \n", encoding="ascii")
    (tmp_path / "spaced").write_text("two words\n", encoding="ascii")
    (tmp_path / "accented").write_bytes("tokén".encode())
    checkout = tmp_path / "checkout"
    (checkout / ".git").mkdir(parents=True)
    (checkout / "token").write_text(TOKEN, encoding="ascii")
    for path, why in ((tmp_path, "is a folder, not a file"), (tmp_path / "empty", "is empty"),
                      (tmp_path / "spaced", "holds a space or a control character"),
                      (tmp_path / "accented", "is not ASCII text"),
                      (checkout / "token", "is inside a git checkout")):
        # Asked of the reader first: a file it took would leave `main` serving, not refusing.
        with pytest.raises(TokenRefused, match=why):
            read_token(path)
        assert main(setup(token_file=str(path))) == 1, path
        said = capsys.readouterr().err
        assert str(path) in said and why in said, said
        assert TOKEN not in said and "two words" not in said and "\u00e9" not in said

    assert main(setup(stream_key=str(tmp_path / "absent.key"))) == 1
    assert "the trial stream's reader key file" in capsys.readouterr().err
    assert main(setup(xtasks=str(tmp_path / "nowhere"))) == 1
    assert "holds no tasks folder" in capsys.readouterr().err
    assert main(setup(stream="ipc:///tmp/x")) == 1
    assert "tcp://" in capsys.readouterr().err


def test_a_token_is_read_without_its_surrounding_whitespace(tmp_path):
    path = tmp_path / "token"
    path.write_text(f"\n  {TOKEN}\t\n", encoding="ascii")
    assert read_token(path) == TOKEN


def test_an_address_that_cannot_be_bound_exits_1_naming_it(setup, capsys):
    with socket.socket() as held:
        held.bind(("127.0.0.1", 0))
        held.listen()
        port = held.getsockname()[1]
        assert main(setup(http=f"127.0.0.1:{port}")) == 1
    said = capsys.readouterr().err
    assert said.startswith(f"wlxlf run: refused: --http 127.0.0.1:{port} cannot be bound")


def test_a_usage_error_exits_2(setup, capsys, monkeypatch):
    monkeypatch.setattr(cli, "_run", lambda args: pytest.fail(f"wlxlf run took {args}"))
    for changes in ({"http": "nowhere"}, {"http": "127.0.0.1:70000"}, {"queue": "0"}, {"rcvhwm": "-1"},
                    {"every_trials": "0"}, {"sessions": "0"}, {"quiet_after": "0"}, {"quiet_after": "inf"},
                    {"refresh": "0"}, {"refresh": "-1"}, {"refresh": "nan"},
                    {"token_file": None}, {"stream_key": None}):
        with pytest.raises(SystemExit) as stopped:
            main(setup(**changes))
        assert stopped.value.code == 2, changes
    with pytest.raises(SystemExit) as stopped:
        main([])
    assert stopped.value.code == 2
    capsys.readouterr()


def test_what_a_number_and_an_address_may_be():
    """Each argument's own check, asked directly: what it takes, as what, and what it refuses."""
    for check, taken, refused in (
            (cli._seconds, {"0.001": 0.001, "5": 5.0, "1e3": 1000.0}, ("0", "-1", "nan", "inf", "-inf", "x", "")),
            (cli._whole(0), {"0": 0, "7": 7}, ("-1", "1.5", "x", "")),
            (cli._whole(1), {"1": 1, "10000": 10000}, ("0", "-1", "nan")),
            (cli._address, {"127.0.0.1:0": ("127.0.0.1", 0), "[::1]:65535": ("::1", 65535)},
             ("nowhere", ":80", "host:", "host:x", "host:65536", "host:-1"))):
        for text, value in taken.items():
            got = check(text)
            assert got == value and type(got) is type(value), text
        for text in refused:
            with pytest.raises(argparse.ArgumentTypeError):
                check(text)


def test_every_default_is_labeled_in_help(capsys):
    """Every process number is a flag, its default in its help with "(default, a choice,
    unmeasured)"; the plan's three are 10000, 10000 and 1."""
    assert (DEFAULTS["queue"], DEFAULTS["rcvhwm"], DEFAULTS["every_trials"]) == (10000, 10000, 1)
    with pytest.raises(SystemExit):
        main(["run", "--help"])
    shown = " ".join(capsys.readouterr().out.split())
    for flag, default in (("--queue", "10000"), ("--rcvhwm", "10000"), ("--every-trials", "1"), ("--refresh", "5"),
                          ("--sessions", str(DEFAULTS["sessions"])), ("--quiet-after", "300")):
        start = shown.index(f"{flag} ", shown.index("options:"))
        following = shown[start:start + 400]
        assert f"{default} (default, a choice, unmeasured)" in following, flag
    parser = cli._parser()
    run = parser._subparsers._group_actions[0].choices["run"]
    numbers = [action for action in run._actions if action.default is not None and action.dest != "help"]
    assert sorted(action.dest for action in numbers) == sorted(DEFAULTS)
    for action in numbers:
        assert "(default, a choice, unmeasured)" in action.help, action.dest
        assert action.default == DEFAULTS[action.dest]


def test_every_number_reaches_the_analysis(setup, monkeypatch):
    """`wlxlf run`'s numbers are the ones the analysis is built with, flag by flag."""
    built = {}

    class Built(Exception):
        pass

    def live(**given):
        built.update(given)
        raise Built

    monkeypatch.setattr(cli, "_Live", live)
    with pytest.raises(Built):
        main(setup(every_trials="3", refresh="2.5", sessions="4", quiet_after="9"))
    assert {name: built[name] for name in ("every_trials", "refresh", "sessions", "quiet_after")} == {
        "every_trials": 3, "refresh": 2.5, "sessions": 4, "quiet_after": 9.0}
    built.clear()
    with pytest.raises(Built):
        main(setup())
    assert {name: built[name] for name in ("every_trials", "refresh", "sessions", "quiet_after")} == {
        name: DEFAULTS[name] for name in ("every_trials", "refresh", "sessions", "quiet_after")}


def test_schemas_export_writes_the_schema(tmp_path, capsys):
    assert main(["schemas", "export", str(tmp_path / "out")]) == 0
    assert capsys.readouterr().out.strip() == str(tmp_path / "out" / "views.json")
    assert (tmp_path / "out" / "views.json").read_bytes() == (ROOT / "docs" / "schemas" / "views.json").read_bytes()


def test_the_command_is_installed():
    done = subprocess.run([sys.executable, "-m", "wl_xlivefeed.cli", "schemas", "--help"], capture_output=True,
                          text=True, check=False)
    assert done.returncode == 0 and "export" in done.stdout


def test_the_views_age_is_read_when_asked_and_quiet_after_decides_receiving(tmp_path, xgameover_sessions):
    """The views carry the last line's age on this PC's clock as it is when they are asked for,
    not when they were built; past `quiet_after` the PC is not receiving."""
    (tmp_path / "tasks").mkdir()
    now = [100.0]
    live = cli._Live(endpoint="tcp://rig:5600", xtasks=tmp_path, every_trials=1, sessions=2, quiet_after=30.0,
                     clock=lambda: now[0])
    first = live.views()
    assert (first.stream.receiving, first.stream.last_line_age_s, first.session, first.stream.lines) == (
        False, None, None, 0)
    folder = xgameover_sessions["popout-standard/sessions/2027-01-14_01"]
    line = (folder / "xcon" / "trials.jsonl").read_bytes().splitlines()[0]
    assert json.loads(line)["trial_number"] == 1
    live.take(Frame(Envelope(1, "a1b2c3d4e5f60718", 0, "2027-01-14_01", "popout_search", 0, False), line, 90.0), 0)
    for at, age, receiving in ((100.0, 10.0, True), (120.0, 30.0, True), (120.5, 30.5, False)):
        now[0] = at
        current = live.views()
        assert (current.stream.last_line_age_s, current.stream.receiving) == (age, receiving), at
    assert current.session.id == "2027-01-14_01" and current.session.subject == "REFERENCE"
    assert current.stream.publisher == "a1b2c3d4e5f60718" and current.stream.stream_schema == 1
    assert current.stream.lines == 1 and current.stream.endpoint == "tcp://rig:5600"
    assert [label.kind for label in current.labels] == ["rig_scored"]
    (task,) = current.tasks
    assert task.trials_seen == 1 and [label.kind for label in task.labels] == ["no_declaration"]
    # A line dropped on this PC alone is said, though nothing new arrived with it.
    live.take(None, 3)
    assert [label.kind for label in live.views().labels] == ["rig_scored", "fell_behind"]
    assert live.render("popout_search", "outcome_grid", "grid") is None


def test_the_views_name_the_xtasks_commit_read_at_the_start(tmp_path):
    """`RunnerInfo.xtasks_commit` is the commit checked out where wl-xtasks was given, and None
    where git cannot say."""
    head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True,
                          check=True).stdout.strip()
    assert cli._commit(ROOT) == head
    assert cli._commit(tmp_path) is None
    (tmp_path / "tasks").mkdir()
    live = cli._Live(endpoint="tcp://rig:5600", xtasks=ROOT, every_trials=1, sessions=1, quiet_after=1.0)
    assert live.views().runner.xtasks_commit == head
    assert cli._Live(endpoint="tcp://rig:5600", xtasks=tmp_path, every_trials=1, sessions=1,
                     quiet_after=1.0).views().runner.xtasks_commit is None


def test_a_figure_is_rendered_by_wl_xgameovers_own_renderer(tmp_path, xgameover_sessions, monkeypatch):
    """`render` gives the figure the runner holds, with its key, and makes its PNG with wl-xgameover's
    `render_png`, on that figure, only when asked."""
    from wl_xgameover import figures

    rendered = []

    def render_png(figure):
        rendered.append(figure)
        return b"\x89PNG\r\n\x1a\n" + b"drawn"

    declaration = tmp_path / "tasks" / "popout_search" / "analysis.toml"
    declaration.parent.mkdir(parents=True)
    declaration.write_text((ROOT / "tests" / "fixtures" / "declarations" / "popout_live.toml").read_text(
        encoding="utf-8"), encoding="utf-8")
    live = cli._Live(endpoint="tcp://rig:5600", xtasks=tmp_path, every_trials=1, sessions=2, quiet_after=30.0)
    folder = xgameover_sessions["popout-standard/sessions/2027-01-14_01"]
    for seq, line in enumerate((folder / "xcon" / "trials.jsonl").read_bytes().splitlines()):
        live.take(Frame(Envelope(1, "a1b2c3d4e5f60718", seq, "2027-01-14_01", "popout_search", 0, False), line,
                        1.0), 0)
    monkeypatch.setattr(figures, "render_png", render_png)
    key, make = live.render("popout_search", "outcome_grid", "grid")
    assert key == ("2027-01-14_01", "REFERENCE", "popout_search", "outcome_grid", "grid", 3)
    assert rendered == []
    assert make() == b"\x89PNG\r\n\x1a\ndrawn"
    _, figure = live.runner.figure("popout_search", "outcome_grid", "grid")
    assert rendered == [figure.figure]
    assert live.render("popout_search", "outcome_grid", "nothing") is None


def test_the_analysis_runs_blocks_on_a_refresh_and_once_more_when_the_stream_goes_quiet(tmp_path, xgameover_sessions,
                                                                                     monkeypatch):
    """`take` appends a line and runs no block until a refresh is due and enough lines are new; when
    no line has come for `quiet_after`, the session is run to its last line, once."""
    from wl_xgameover import runner as xgameover_runner

    handed = []
    real = xgameover_runner.run_block

    def run_block(block, task, settings, past):
        handed.append(len(task.trials))
        return real(block, task, settings, past)

    monkeypatch.setattr(xgameover_runner, "run_block", run_block)
    declaration = tmp_path / "tasks" / "popout_search" / "analysis.toml"
    declaration.parent.mkdir(parents=True)
    declaration.write_text((ROOT / "tests" / "fixtures" / "declarations" / "popout_live.toml").read_text(
        encoding="utf-8"), encoding="utf-8")
    now = [100.0]
    live = cli._Live(endpoint="tcp://rig:5600", xtasks=tmp_path, every_trials=2, sessions=2, quiet_after=30.0,
                     refresh=5.0, clock=lambda: now[0])
    folder = xgameover_sessions["popout-standard/sessions/2027-01-14_01"]
    lines = (folder / "xcon" / "trials.jsonl").read_bytes().splitlines()
    for seq, line in enumerate(lines):
        live.take(Frame(Envelope(1, "a1b2c3d4e5f60718", seq, "2027-01-14_01", "popout_search", 0, False), line,
                        now[0]), 0)
        now[0] += 1.0
    assert handed == [2, 2]  # the first refresh, at once, on two lines; the third not yet run
    (task,) = live.views().tasks
    grid = [block for block in task.blocks if block.entry.name == "outcome_grid"][0]
    assert task.trials_seen == 3 and grid.numbers.metrics["n_trials"] == 2
    for at in (110.0, 120.0, 132.0):  # due, but one new line is fewer than every_trials; not yet quiet
        now[0] = at
        live.take(None, 0)
    assert handed == [2, 2]
    now[0] = 132.5  # the last line came at 102.0: quiet
    live.take(None, 0)
    assert handed == [2, 2, 3, 3]
    (task,) = live.views().tasks
    grid = [block for block in task.blocks if block.entry.name == "outcome_grid"][0]
    assert grid.numbers.metrics["n_trials"] == 3 and live.views().stream.receiving is False
    now[0] = 200.0
    live.take(None, 0)
    assert handed == [2, 2, 3, 3]

    # every_trials 1: the refresh that comes due while the queue is empty runs the lines since.
    handed.clear()
    now[0] = 300.0
    live = cli._Live(endpoint="tcp://rig:5600", xtasks=tmp_path, every_trials=1, sessions=2, quiet_after=30.0,
                     refresh=5.0, clock=lambda: now[0])
    for seq, line in enumerate(lines):
        live.take(Frame(Envelope(1, "a1b2c3d4e5f60718", seq, "2027-01-14_01", "popout_search", 0, False), line,
                        now[0]), 0)
        now[0] += 1.0
    assert handed == [1, 1]
    now[0] = 304.9
    live.take(None, 0)
    assert handed == [1, 1]
    now[0] = 305.0
    live.take(None, 0)
    assert handed == [1, 1, 3, 3]
    grid = [block for block in live.views().tasks[0].blocks if block.entry.name == "outcome_grid"][0]
    assert grid.numbers.metrics["n_trials"] == 3 and live.views().stream.receiving is True
