"""The live views served read-only (`wl_xlivefeed/httpd.py`): the bearer token on every path, `GET`
and `HEAD` only, the figures rendered once for each time they were drawn, the protocol's Part 1
`/health`, and no log line holding the token.

The server is started on loopback with a port of its own choosing, with a view and a renderer of
the test's (or the live runner's own, where what the runner holds is the point).
"""

from __future__ import annotations

import http.client
import io
import json
import socket
from pathlib import Path
from urllib.parse import unquote

import pytest
from wl_xgameover.report import BlockEntry

from wl_xlivefeed import cli, httpd, views
from wl_xlivefeed.httpd import PNG_SIGNATURE
from wl_xlivefeed.labels import rig_scored
from wl_xlivefeed.live import LiveRunner
from wl_xlivefeed.stream import Envelope, Frame, parse
from wl_xlivefeed.tracker import Tracker
from wl_xlivefeed.views import FigureKey, FigureRef, LiveBlock, RunnerInfo, SessionInfo, StreamState, TaskView, Views

TOKEN = "Tk-0123456789abcdef-ZZ"
GOOD = {"Authorization": f"Bearer {TOKEN}"}
GRID = "/views/popout_search/outcome_grid/grid.png"
ROUTES = ("/health", "/views", GRID, "/nowhere", "/views/popout_search/outcome_grid/other.png")
DECLARATIONS = Path(__file__).resolve().parent / "fixtures" / "declarations"


def _views(*, receiving: bool = True, session: bool = True, age: float | None = 1.0, figures=("grid",),
           seen: int = 3) -> Views:
    refs = [FigureRef(name=name, title=name, alt=name, href=f"/views/popout_search/outcome_grid/{name}.png")
            for name in figures]
    block = LiveBlock(entry=BlockEntry(name="outcome_grid", version=1, status="ran"), partial=False, inputs=[rig_scored()],
                      figures=refs)
    return Views(runner=RunnerInfo(wl_xlivefeed_version="0.0.1", wl_xgameover_version="0.0.1"),
                 stream=StreamState(endpoint="tcp://rig:5600", receiving=receiving, lines=seen,
                                    last_line_age_s=age),
                 session=SessionInfo(id="2027-01-14_01", subject="REFERENCE", demo=False) if session else None,
                 labels=[rig_scored()], tasks=[TaskView(task="popout_search", trials_seen=seen, partial=False, blocks=[block])])


def _key(session: str = "2027-01-14_01", subject: str | None = "REFERENCE", taken: int = 3) -> FigureKey:
    return FigureKey(session, subject, "popout_search", "outcome_grid", "grid", taken)


class _Render:
    """A renderer of the test's: the key it is told, a PNG-signed body, and how often it made one."""

    def __init__(self, key=_key()) -> None:
        self.key, self.made, self.asked, self.drawn = key, 0, [], {"grid"}

    def __call__(self, task, block, figure):
        self.asked.append((task, block, figure))
        if figure not in self.drawn:
            return None

        def make() -> bytes:
            self.made += 1
            return PNG_SIGNATURE + f"png {self.key}".encode()

        return self.key, make


@pytest.fixture
def served():
    """Start a server; every one started is closed after the test."""
    started = []

    def start(current=None, render=None, *, log=None):
        state = {"views": current or _views()}
        render = render or _Render()
        server = httpd.serve(lambda: state["views"], host="127.0.0.1", port=0, token=TOKEN, render=render,
                             log=log or io.StringIO())
        started.append(server)
        return server, state, render

    yield start
    for server in started:
        server.close()


def _ask(server, method: str, path: str, headers=None, body: bytes | None = None):
    connection = http.client.HTTPConnection(server.host, server.port, timeout=10)
    try:
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()


def test_no_token_or_a_wrong_one_is_401_and_the_token_is_never_echoed(served):
    server, _, render = served()
    wrong = [{}, {"Authorization": TOKEN}, {"Authorization": f"Bearer {TOKEN}x"},
             {"Authorization": f"bearer {TOKEN}"}, {"Authorization": f"Bearer {TOKEN[:-1]}"},
             {"Authorization": "Basic dXNlcjpwYXNz"}]
    for path in ROUTES + (f"/views?token={TOKEN}",):
        for headers in wrong:
            for method in ("GET", "HEAD"):
                status, sent, body = _ask(server, method, path, headers)
                assert status == 401, (method, path, headers)
                assert body == (b"" if method == "HEAD" else b'{"error":"unauthorized"}\n')
                assert sent["Content-Type"] == "application/json; charset=utf-8"
                assert TOKEN not in json.dumps(sent) and TOKEN.encode() not in body
    # Two Authorization headers, one of them right, are no token.
    connection = http.client.HTTPConnection(server.host, server.port, timeout=10)
    connection.putrequest("GET", "/views")
    connection.putheader("Authorization", f"Bearer {TOKEN}")
    connection.putheader("Authorization", "Bearer other")
    connection.endheaders()
    assert connection.getresponse().status == 401
    connection.close()
    assert render.asked == []
    assert _ask(server, "GET", "/views", GOOD)[0] == 200


def _runner(tmp_path, xgameover_sessions):
    root = tmp_path / "xtasks"
    declaration = root / "tasks" / "popout_search" / "analysis.toml"
    declaration.parent.mkdir(parents=True)
    declaration.write_text((DECLARATIONS / "popout_live.toml").read_text(encoding="utf-8"), encoding="utf-8")
    tracker = Tracker()
    runner = LiveRunner(root, every_trials=1, tracker=tracker)
    folder = xgameover_sessions["popout-standard/sessions/2027-01-14_01"]
    lines = (folder / "xcon" / "trials.jsonl").read_bytes().splitlines()
    for seq, line in enumerate(lines):
        runner.add(tracker.see(Frame(Envelope(1, "a1b2c3d4e5f60718", seq, "2027-01-14_01", "popout_search",
                                              json.loads(line).get("run", 0), False), line, 1.0)))
    runner.finish()
    return runner


def test_only_get_and_head(served, tmp_path, xgameover_sessions):
    """Every other method, named or not, on every route, with the right token and a body, is one
    JSON 405 naming GET and HEAD; nothing the runner holds changes, and no figure is made."""
    runner = _runner(tmp_path, xgameover_sessions)
    before = runner.snapshot()
    asked = []

    def render(task, block, figure):
        asked.append((task, block, figure))
        return runner.figure(task, block, figure)

    info, tasks = before
    current = Views(runner=RunnerInfo(wl_xlivefeed_version="0.0.1", wl_xgameover_version="0.0.1"),
                    stream=StreamState(endpoint="tcp://rig:5600", receiving=True, lines=3), session=info,
                    tasks=tasks)
    server, _, _ = served(current, render)
    for path in ROUTES:
        for method in ("POST", "PUT", "DELETE", "PATCH", "OPTIONS", "TRACE", "CONNECT", "PROPFIND", "BREW"):
            status, sent, body = _ask(server, method, path, GOOD, body=b'{"domain":"stop"}')
            assert status == 405, (method, path)
            assert sent["Allow"] == "GET, HEAD"
            assert json.loads(body) == {"error": "method not allowed"}
            # Without the token too: a method is refused before anything is read.
            assert _ask(server, method, path)[0] == 405
    assert asked == []
    assert runner.snapshot() == before


def test_a_figure_is_png_and_cached_by_trials_seen(served):
    """A figure is made on its first fetch and served from what was made while its key (the
    session, task, block, figure and the trials seen when drawn) stands; a new key makes it again.
    HEAD answers its headers, no body, and makes nothing new."""
    server, state, render = served()
    status, sent, body = _ask(server, "GET", GRID, GOOD)
    assert status == 200 and sent["Content-Type"] == "image/png" and body.startswith(PNG_SIGNATURE)
    assert sent["Cache-Control"] == "no-store" and sent["X-Content-Type-Options"] == "nosniff"
    assert int(sent["Content-Length"]) == len(body)
    assert _ask(server, "GET", GRID, GOOD)[2] == body
    status, sent, empty = _ask(server, "HEAD", GRID, GOOD)
    assert status == 200 and empty == b"" and int(sent["Content-Length"]) == len(body)
    assert render.made == 1
    render.key = _key(taken=4)
    state["views"] = _views(seen=4)
    again = _ask(server, "GET", GRID, GOOD)[2]
    assert render.made == 2 and again != body and b"4" in again
    assert _ask(server, "GET", GRID, GOOD)[2] == again and render.made == 2


def test_only_the_current_views_figures_are_kept(served):
    server, state, render = served(_views(figures=("grid",)))
    assert _ask(server, "GET", GRID, GOOD)[0] == 200
    held = server._httpd.figures._held
    assert list(held) == [GRID]
    other = GRID.replace("grid.png", "other.png")
    state["views"] = _views(figures=("grid", "other"))
    render.drawn = {"grid", "other"}
    assert _ask(server, "GET", other, GOOD)[0] == 200
    assert sorted(held) == sorted([GRID, other])
    state["views"] = _views(figures=("grid",))
    render.key = _key("2027-01-15_01", taken=1)
    assert _ask(server, "GET", GRID, GOOD)[0] == 200
    assert list(held) == [GRID]
    state["views"] = _views(figures=())
    assert _ask(server, "GET", GRID, GOOD)[0] == 404


def test_an_unknown_block_or_figure_is_404(served):
    """A path no current `FigureRef` names, and one the runner holds no figure for, are each one
    JSON 404; so is every other path, and a figure path that only looks like one."""
    server, _, render = served(_views(figures=("grid", "other")))
    for path in ("/", "/views/", "/views/popout_search", "/views/popout_search/outcome_grid",
                 "/views/other_task/outcome_grid/grid.png", "/views/popout_search/behavior_summary/grid.png",
                 "/views/popout_search/outcome_grid/missing.png", "/views/popout_search/outcome_grid/grid.svg",
                 "/views/popout_search/outcome_grid/../outcome_grid/grid.png", "/health/", "/jobs", "/sessions",
                 "/views/popout_search/outcome_grid/other.png"):
        status, sent, body = _ask(server, "GET", path, GOOD)
        assert status == 404, path
        assert json.loads(body) == {"error": "not found"} and sent["Content-Type"].startswith("application/json")
    assert render.asked == [("popout_search", "outcome_grid", "other")]


def test_the_token_is_in_no_log_line(served, capfd):
    """One line a request, naming the method, the path without its query and the status: never a
    header, a query or the request line as sent, so never the token, even where a client puts it."""
    log = io.StringIO()
    server, _, _ = served(log=log)
    asked = [("GET", "/views", GOOD), ("GET", f"/views?token={TOKEN}", GOOD), ("GET", GRID, GOOD),
             ("POST", f"/views?{TOKEN}", GOOD), ("GET", "/health", {"Authorization": f"Bearer {TOKEN}0"}),
             ("GET", f"/{TOKEN}", {})]
    for method, path, headers in asked:
        _ask(server, method, path, headers)
    with socket.create_connection((server.host, server.port), timeout=10) as raw:
        # A request line of four words, the token among them: the stdlib's 400, quoting it.
        raw.sendall(f"GET /views {TOKEN} HTTP/1.1\r\n\r\n".encode())
        answer = b""
        while chunk := raw.recv(4096):  # to the close: the head and the body may come apart
            answer += chunk
    assert answer.startswith(b"HTTP/1.0 400") and b'{"error":"bad request"}' in answer
    written = log.getvalue() + "".join(capfd.readouterr())
    assert TOKEN not in written
    lines = log.getvalue().splitlines()
    assert lines[:5] == ["wlxlf http: 127.0.0.1 GET /views 200", "wlxlf http: 127.0.0.1 GET /views 200",
                         f"wlxlf http: 127.0.0.1 GET {GRID} 200", "wlxlf http: 127.0.0.1 POST - 405",
                         "wlxlf http: 127.0.0.1 GET - 401"]
    assert lines[5:] == ["wlxlf http: 127.0.0.1 GET - 401", "wlxlf http: 127.0.0.1 - - 400"]


def test_health_is_the_protocols_part_1_shape(served, monkeypatch):
    """`ok` while it receives a session: `session` (the rig's id, unchanged), `subject` and
    `demo`, all plain strings, the session featured. Not receiving: `degraded`, saying why, and no
    session named. Views over their bound: `degraded`. Exactly one reading featured, no action."""
    server, state, _ = served()
    status, sent, body = _ask(server, "GET", "/health", GOOD)
    answer = json.loads(body)
    assert status == 200 and sent["Content-Type"] == "application/json; charset=utf-8"
    assert answer == {"verdict": "ok", "actions": [], "readings": [
        {"key": "session", "label": "Session", "value": "2027-01-14_01", "featured": True},
        {"key": "subject", "label": "Subject", "value": "REFERENCE", "featured": False},
        {"key": "demo", "label": "Demo", "value": "false", "featured": False}]}

    for current, said in ((_views(receiving=False, age=412.4), "no: its last line arrived 412 s ago on this PC's clock"),
                          (_views(receiving=False, session=False, age=None),
                           "no: no line has arrived from the rig's trial stream since this PC started"),
                          (_views(receiving=True, session=False, age=0.5), "no: no line of a session could be read")):
        state["views"] = current
        answer = json.loads(_ask(server, "GET", "/health", GOOD)[2])
        assert answer == {"verdict": "degraded", "actions": [], "readings": [
            {"key": "receiving", "label": "Receiving", "value": said, "featured": True}]}

    state["views"] = _views()
    monkeypatch.setattr(views, "VIEWS_MAX_BYTES", 10)
    answer = json.loads(_ask(server, "GET", "/health", GOOD)[2])
    assert answer["verdict"] == "degraded"
    assert [reading["key"] for reading in answer["readings"]] == ["views", "session", "subject", "demo"]
    assert [reading["featured"] for reading in answer["readings"]] == [True, False, False, False]
    assert answer["readings"][0]["value"].startswith("refused: they are ")
    for reading in answer["readings"]:
        assert all(isinstance(reading[key], str) for key in ("key", "label", "value"))
    demo = Views.model_validate({**_views().model_dump(by_alias=True),
                                 "session": {"id": "demo-20270114-101500", "subject": "REFERENCE", "demo": True}})
    assert httpd.health(demo)["readings"][2] == {"key": "demo", "label": "Demo", "value": "true", "featured": False}


def test_what_is_over_its_bound_or_not_a_png_is_refused_whole(served, monkeypatch):
    log = io.StringIO()
    server, _, _ = served(log=log)
    monkeypatch.setattr(views, "VIEWS_MAX_BYTES", 10)
    status, _, body = _ask(server, "GET", "/views", GOOD)
    assert status == 500 and json.loads(body)["error"].endswith("over VIEWS_MAX_BYTES (10); refused whole")
    monkeypatch.setattr(views, "FIGURE_MAX_BYTES", 10)
    status, _, body = _ask(server, "GET", GRID, GOOD)
    assert status == 500 and "over FIGURE_MAX_BYTES (10)" in json.loads(body)["error"]
    monkeypatch.setattr(views, "FIGURE_MAX_BYTES", 10_000)

    class _Unsigned(_Render):
        def __call__(self, task, block, figure):
            return "unsigned", lambda: b"GIF89a"

    server2, _, _ = served(render=_Unsigned(), log=log)
    status, _, body = _ask(server2, "GET", GRID, GOOD)
    assert status == 500 and json.loads(body) == {"error": "the figure is not a PNG"}

    class _Broken(_Render):
        def __call__(self, task, block, figure):
            def make():
                raise RuntimeError(f"drawing failed {TOKEN}")

            return "broken", make

    server3, _, _ = served(render=_Broken(), log=log)
    status, _, body = _ask(server3, "GET", GRID, GOOD)
    assert status == 500 and json.loads(body) == {"error": "the figure could not be rendered: RuntimeError"}
    assert "refused: the views are" in log.getvalue() and TOKEN not in log.getvalue()


def test_a_token_must_be_given():
    for token in ("", None):
        with pytest.raises(ValueError):
            httpd.serve(lambda: _views(), host="127.0.0.1", port=0, token=token, render=_Render())


def test_close_releases_the_port(served):
    server, _, _ = served()
    port = server.port
    server.close()
    server.close()
    with pytest.raises(OSError):
        _ask(server, "GET", "/views", GOOD)
    again = httpd.serve(lambda: _views(), host="127.0.0.1", port=port, token=TOKEN, render=_Render(),
                        log=io.StringIO())
    again.close()


def test_a_client_that_goes_away_leaves_no_traceback_and_anything_else_does(served, capfd):
    """A page closed while it was answered is no fault of the server's: its log stays a line a request."""
    server, _, _ = served()
    for error, said in ((BrokenPipeError(), False), (ConnectionResetError(), False), (TimeoutError(), False),
                        (RuntimeError("a fault"), True)):
        try:
            raise error
        except Exception:
            server._httpd.handle_error(None, ("127.0.0.1", 1))
        assert ("Traceback" in capfd.readouterr().err) is said, error


def test_twenty_thousand_trials_of_several_tasks_are_always_served(served, xgameover_sessions, tmp_path):
    """A live PC that joins at trial 9,001 of 20,000, over a network that loses every seventh line, with four tasks:
    `/views` answers within its bound, with every count right and what it does not name said."""
    folder = xgameover_sessions["popout-standard/sessions/2027-01-14_01"]
    lines = [json.loads(line) for line in (folder / "xcon" / "trials.jsonl").read_bytes().splitlines()]
    declaration = (Path(__file__).parent / "fixtures" / "declarations" / "popout_live.toml").read_text("utf-8")
    tasks = [f"popout_{letter}" for letter in "abcd"]
    for task in tasks:
        path = tmp_path / "tasks" / task / "analysis.toml"
        path.parent.mkdir(parents=True)
        path.write_text(declaration.replace('"popout_search"', f'"{task}"'), encoding="utf-8")
    live = cli._Live(endpoint="tcp://rig:5600", xtasks=tmp_path, every_trials=1, sessions=2, quiet_after=30.0,
                     refresh=1e9, clock=lambda: 1.0)
    sent = dict.fromkeys(tasks, 0)
    for trial in range(9_001, 29_001):
        if trial % 7 == 0:
            continue
        run = (trial - 9_001) // 5_000
        sent[tasks[run]] += 1
        line = {**lines[trial % 3], "trial_number": trial, "run": run, "run_in_session": run + 1}
        accepted = live.tracker.see(Frame(Envelope(1, "a1b2c3d4e5f60718", trial, "2027-01-14_01", tasks[run], run,
                                                   False), json.dumps(line).encode("utf-8"), 1.0))
        live.runner.add(accepted)
    live.runner.finish()
    live._published = (live._build(), 1.0)
    server, _, _ = served(live.views())
    status, _, body = _ask(server, "GET", "/views", GOOD)
    assert status == 200 and len(body) <= views.VIEWS_MAX_BYTES
    answer = json.loads(body)
    assert {task["task"]: task["trials_seen"] for task in answer["tasks"]} == sent
    assert answer["left_out"] == [] and all(task["partial"] for task in answer["tasks"])
    (late,) = [label for label in answer["labels"] if label["kind"] == "late_join"]
    assert (late["count"], len(late["trials"]), late["trials_left_out"]) == (9_000, 50, 8_950)
    assert json.loads(_ask(server, "GET", "/health", GOOD)[2])["verdict"] == "ok"
    print(f"\n/views over {sum(sent.values())} trials: {len(body)} bytes")


def test_views_over_their_bound_are_served_shortened_and_health_stays_ok(served, monkeypatch):
    server, state, _ = served()
    size = len(views.dump(state["views"]))
    monkeypatch.setattr(views, "VIEWS_MAX_BYTES", size - 1)
    status, _, body = _ask(server, "GET", "/views", GOOD)
    answer = json.loads(body)
    assert status == 200 and len(body) < size
    assert answer["left_out"] and answer["session"]["id"] == state["views"].session.id
    assert json.loads(_ask(server, "GET", "/health", GOOD)[2])["verdict"] == "ok"


# --- Whose figure it is ---------------------------------------------------------------------


def _owner(headers: dict) -> tuple[str | None, str | None]:
    """The session and the animal a figure's answer names, read as a reader reads them."""
    return tuple(None if held is None else unquote(held, errors="strict")
                 for held in (headers.get("X-Wlxlf-Session"), headers.get("X-Wlxlf-Subject")))


def _fed(root: Path, xgameover_sessions):
    """A live PC with the pop-out's declaration, and `feed(subject, session=...)`: the pop-out's
    three trials, that animal's, its blocks run on them."""
    folder = xgameover_sessions["popout-standard/sessions/2027-01-14_01"]
    lines = [json.loads(line) for line in (folder / "xcon" / "trials.jsonl").read_bytes().splitlines()]
    path = root / "tasks" / "popout_search" / "analysis.toml"
    path.parent.mkdir(parents=True)
    path.write_text((DECLARATIONS / "popout_live.toml").read_text(encoding="utf-8"), encoding="utf-8")
    live = cli._Live(endpoint="tcp://rig:5600", xtasks=root, every_trials=1, sessions=4, quiet_after=1e9, refresh=1e9)
    sent = []

    def feed(subject: str | None, session: str = "2027-01-14_01", run: bool = True) -> None:
        for line in lines:
            line = {**line, "trial_number": len(sent) + 1, "subject": subject}
            head = {"schema": 1, "publisher": "aa", "seq": len(sent), "session": session, "task": "popout_search",
                    "run": 0, "demo": False}
            sent.append(line)
            live.take(parse([json.dumps(head).encode(), json.dumps(line).encode()], 1.0), 0)
        if run:
            live.runner.finish()
            live._published = (live._build(), 1.0)

    return live, feed


def test_a_figure_says_whose_it_is_when_the_animals_change_between(served, tmp_path, xgameover_sessions):
    """The views are read, another animal comes, the figure is read: it is the second's, and says so,
    in the text the views name it by, letter for letter."""
    live, feed = _fed(tmp_path, xgameover_sessions)
    server = httpd.serve(live.views, host="127.0.0.1", port=0, token=TOKEN, render=live.render, log=io.StringIO())
    try:
        def read() -> tuple[tuple, tuple, bytes]:
            session = json.loads(_ask(server, "GET", "/views", GOOD)[2])["session"]
            status, sent, body = _ask(server, "GET", GRID, GOOD)
            assert status == 200
            return (session["id"], session["subject"]), _owner(sent), body

        feed("Ziggy")
        held, owner, first = read()
        assert held == owner == ("2027-01-14_01", "Ziggy")
        feed("bowie")
        status, sent, _ = _ask(server, "GET", GRID, GOOD)
        assert status == 200 and _owner(sent) == ("2027-01-14_01", "bowie") != held
        assert _owner(_ask(server, "HEAD", GRID, GOOD)[1]) == ("2027-01-14_01", "bowie")
        # The first is back, spelled otherwise (one animal, wl-xcon's rule), before its blocks run again.
        feed("ZIGGY", run=False)
        held, owner, _ = read()
        assert held == owner == ("2027-01-14_01", "ZIGGY")
        feed("bowie", session="2027-01-14_02")
        held, owner, _ = read()
        assert held == owner == ("2027-01-14_02", "bowie")
        feed(None, session="2027-01-14_03")
        held, owner, _ = read()
        assert held == owner == ("2027-01-14_03", None)
        for strange in ("a\r\nX-Evil: 1", "Zoë 100%41 ☃", "a b/c?d,\t\x00"):
            feed(strange, session=strange)
            held, owner, _ = read()
            assert held == owner == (strange, strange)
            assert "X-Evil" not in _ask(server, "GET", GRID, GOOD)[1]
    finally:
        server.close()


def test_a_held_figure_is_sent_under_its_own_name_alone(served):
    """Two animals, two sessions, as many trials each: the PNG and the names in its answer are of one
    key, whichever was made last."""
    server, _, render = served()
    keys = [_key(subject="two"), _key(subject="one"), _key("2027-01-15_01", "one"), _key(subject=None)]
    for key in [*keys, *reversed(keys)]:
        render.key = key
        for _ in range(2):
            _, sent, body = _ask(server, "GET", GRID, GOOD)
            assert body == PNG_SIGNATURE + f"png {key}".encode()
            assert _owner(sent) == (key.session, key.subject)


def test_the_names_sent_are_the_ones_the_figure_was_found_by(served):
    """The animal changes while the figure is drawn: the answer still names the one drawn."""
    server, _, render = served()

    class _Changing(_Render):
        def __call__(self, task, block, figure):
            key, make = super().__call__(task, block, figure)

            def slow() -> bytes:
                self.key = _key(subject="two")
                return make()

            return key, slow

    server, state, _ = served(render=_Changing(_key(subject="one")))
    state["views"] = state["views"].model_copy(update={
        "session": SessionInfo(id="2027-01-14_01", subject="two", demo=False)})
    _, sent, _ = _ask(server, "GET", GRID, GOOD)
    assert _owner(sent) == ("2027-01-14_01", "one")


def test_no_answer_but_a_figures_names_an_animal_in_its_headers(served, monkeypatch):
    server, _, render = served(_views(figures=("grid", "other")))
    monkeypatch.setattr(views, "FIGURE_MAX_BYTES", 10)
    for path, headers, code in ((GRID, {}, 401), (GRID.replace("grid.png", "other.png"), GOOD, 404),
                                (GRID.replace("grid.png", "none.png"), GOOD, 404), (GRID, GOOD, 500),
                                ("/views", GOOD, 200), ("/health", GOOD, 200)):
        status, sent, _ = _ask(server, "GET", path, headers)
        assert status == code and not [name for name in sent if name.lower().startswith("x-wlxlf")], path


def test_an_owners_name_is_encoded_but_for_its_plain_characters():
    assert httpd.owner(_key("2027-01-14_01", "a/b c%~.Z")) == {
        "X-Wlxlf-Session": "2027-01-14_01", "X-Wlxlf-Subject": "a%2Fb%20c%25~.Z"}
    assert httpd.owner(_key("s/1", None)) == {"X-Wlxlf-Session": "s%2F1"}
