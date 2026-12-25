"""The live views, served read-only over HTTP (the plan's Task 6; Call 6; wl.works' answers of
2026-12-06 to W1-W4, its spec `2026-12-06-wl-xonline-live-views-design.md` at `903090af`).

**Only show** (the PI, 2026-12-06). The server answers `GET` and `HEAD` and nothing else: every
other method, on every path, is one JSON `405` with `Allow: GET, HEAD`, its body never read. It
holds no handle on the runner but the two callables it is given, which only read: `views`, the
current `Views`, and `render`, a figure's PNG.

**The routes**, each behind `Authorization: Bearer <token>` (the protocol's Part 1, item 3): a
missing or wrong token, on any path, is one `401 {"error":"unauthorized"}`, never echoing what was
sent. The token is compared with `hmac.compare_digest`, and no log line holds a header, a query, or
a path but a route's (a client may put anything, the token too, in a path).

- `GET /health`: the protocol's Part 1 shape (item 4), as Appendix D asks of a `live` lab host:
  `verdict` `ok` while the PC receives the rig's stream and can serve its views, `degraded` with
  the reason otherwise; `readings` all plain strings, `session` (the rig's session id, unchanged),
  `subject` and `demo` (`"true"` or `"false"`) while it receives one, and absent when it receives
  none; `actions` empty, as a live PC publishes no jobs.
- `GET /views`: the views as strict JSON (`views.dump`), shortened where they are over their bound
  (`views.fit`), which they then say.
- `GET /views/<task>/<block>/<figure>.png`: a figure the current views name, as PNG. Only a path
  that is the `href` of a `FigureRef` in the current views is one; any other is a `404`.

**A figure says whose it is**, as its path does not: the animals, or the sessions, may change between a
reader's fetch of the views and of the figure. `X-Wlxlf-Session` and `X-Wlxlf-Subject` are the views'
`session.id` and `session.subject`, letter for letter, percent-encoded as UTF-8 (any id the stream
carries is then a safe header value). They are taken from the key the figure was found and made by
(`views.FigureKey`), never read again from the runner. No `X-Wlxlf-Subject` means that the animal is not
known, and matches only a null `subject`. No other answer carries either.

Every other path is one JSON `404`. A figure over `FIGURE_MAX_BYTES` or without PNG's signature is
refused whole with a JSON `500` naming why, never cut (wl.works' ask (b)); so would be views whose
stream and session alone were over `VIEWS_MAX_BYTES`.

**Plain HTTP, for the lab's own network only.** Nothing here encrypts: the token, and an animal's
session with it, can be read by whoever can listen on the way. The design puts this PC on the rig
network (its Goal 3), beside the rig; bind it there, never to an address the internet reaches.

**A figure is rendered on request, once for each time its block drew it.** `render(task, block,
figure)` gives the figure's key and a way to make its PNG, or None; the PNG is made under one
lock (matplotlib's Agg renderer, one figure at a time) and kept by its key, which names the
session, the animal, the task, the block, the figure and the rows its block had when it was drawn
(`live.LiveRunner.figure`). Only figures the current views name are kept, so what is held is
bounded by them.

**What is not a setting.** `REQUEST_TIMEOUT_S`, how long a connection may wait to send its
request before it is closed, is a protection against a host that opens connections and sends
nothing, not an experiment setting (the controller's ruling of 2026-12-06 on wl-xcon's trial
stream, for its own limits: protections stay module constants), and an engineering default, not
a measurement.
"""

from __future__ import annotations

import hmac
import json
import sys
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TextIO
from urllib.parse import quote, urlsplit

from wl_xlivefeed import views as _views
from wl_xlivefeed.views import FigureKey, Views

__all__ = ["PNG_SIGNATURE", "REQUEST_TIMEOUT_S", "Render", "Server", "health", "owner", "serve"]

#: The eight bytes every PNG begins with (the PNG specification, section 5.2).
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

#: Seconds a connection may take to send its request: a protection, not a setting (above).
REQUEST_TIMEOUT_S = 10.0

#: `render(task, block, figure)`: the figure's key and a callable making its PNG, or None.
Render = Callable[[str, str, str], "tuple[FigureKey, Callable[[], bytes]] | None"]

_JSON = "application/json; charset=utf-8"

#: The methods HTTP names (RFC 9110 section 9, and PATCH, RFC 5789), the only ones a log line names.
_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "DELETE", "CONNECT", "OPTIONS", "TRACE", "PATCH"})


def _body(data: object) -> bytes:
    return (json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def _reading(key: str, label: str, value: str, featured: bool = False) -> dict:
    return {"key": key, "label": label, "value": value, "featured": featured}


def health(views: Views, *, views_bytes: int | None = None) -> dict:
    """The protocol's Part 1 answer for this PC, from `views` (and the size of their dump, when
    known): `ok` while it receives a session and can serve its views, else `degraded` with the
    reason as the featured reading. Exactly one reading is featured."""
    readings, problems = [], []
    receiving = views.stream.receiving and views.session is not None
    if receiving:
        readings.append(_reading("session", "Session", views.session.id))
        if views.session.subject is not None:
            readings.append(_reading("subject", "Subject", views.session.subject))
        readings.append(_reading("demo", "Demo", "true" if views.session.demo else "false"))
    else:
        age = views.stream.last_line_age_s
        if age is None:
            why = "no: no line has arrived from the rig's trial stream since this PC started"
        elif views.stream.receiving:
            why = "no: no line of a session could be read"
        else:
            why = f"no: its last line arrived {age:.0f} s ago on this PC's clock"
        problems.append(_reading("receiving", "Receiving", why))
    if views_bytes is not None and views_bytes > _views.VIEWS_MAX_BYTES:
        problems.append(_reading(
            "views", "Views", f"refused: they are {views_bytes} bytes, over VIEWS_MAX_BYTES "
            f"({_views.VIEWS_MAX_BYTES})"))
    if problems:
        problems[0]["featured"] = True
        return {"verdict": "degraded", "readings": problems + readings, "actions": []}
    readings[0]["featured"] = True
    return {"verdict": "ok", "readings": readings, "actions": []}


def owner(key: FigureKey) -> dict[str, str]:
    """The headers saying whose the figure of `key` is, each value percent-encoded UTF-8 with only
    letters, digits and `-._~` as they are; no `X-Wlxlf-Subject` where the animal is not known."""
    named = {"X-Wlxlf-Session": key.session, "X-Wlxlf-Subject": key.subject}
    return {name: quote(value, safe="") for name, value in named.items() if value is not None}


class _Figures:
    """The PNGs made, by figure path, each with the key it was made for; only the current views'."""

    def __init__(self, render: Render) -> None:
        self._render = render
        self._held: dict[str, tuple[FigureKey, bytes]] = {}
        self._lock = threading.Lock()

    def png(self, path: str, task: str, block: str, figure: str, named: set[str]
            ) -> tuple[FigureKey, bytes] | None:
        """The PNG of the figure at `path`, with the key it was made for, made only when its key changed; None when the runner
        holds no such figure. Every held figure `named` does not hold is let go."""
        found = self._render(task, block, figure)
        if found is None:
            return None
        key, make = found
        with self._lock:
            held = self._held.get(path)
            if held is not None and held[0] == key:
                return held
            png = make()
            self._held[path] = (key, png)
            for gone in [other for other in self._held if other not in named]:
                del self._held[gone]
            return key, png


class _Handler(BaseHTTPRequestHandler):
    server_version = "wlxlf"
    sys_version = ""
    timeout = REQUEST_TIMEOUT_S
    #: The path as logged: a route's, once the request is known to name one; otherwise "-".
    _route = "-"

    # --- Methods ---------------------------------------------------------------------------

    def __getattr__(self, name: str):
        # Every method but GET and HEAD, named or not, is a 405 (`BaseHTTPRequestHandler` looks
        # for `do_<METHOD>` and answers 501 where there is none).
        if name.startswith("do_"):
            return self._not_allowed
        raise AttributeError(name)

    def do_GET(self) -> None:  # noqa: N802 - the stdlib's name
        self._answer(head=False)

    def do_HEAD(self) -> None:  # noqa: N802 - the stdlib's name
        self._answer(head=True)

    def _not_allowed(self) -> None:
        self.close_connection = True
        self._send(405, _body({"error": "method not allowed"}), _JSON, head=False,
                   extra={"Allow": "GET, HEAD"})

    # --- Answers ---------------------------------------------------------------------------

    def _authorized(self) -> bool:
        given = self.headers.get_all("Authorization") or []
        if len(given) != 1:
            return False
        return hmac.compare_digest(given[0].encode("utf-8", "replace"), self.server.expected)

    def _answer(self, *, head: bool) -> None:
        if not self._authorized():
            self._send(401, _body({"error": "unauthorized"}), _JSON, head=head,
                       extra={"WWW-Authenticate": "Bearer"})
            return
        path = urlsplit(self.path).path
        current = self.server.views()
        if path in ("/health", "/views"):
            self._route = path
        if path == "/health":
            self._send(200, _body(health(current, views_bytes=len(_views.dump(_views.fit(current))))), _JSON, head=head)
        elif path == "/views":
            data = _views.dump(_views.fit(current))
            if len(data) > _views.VIEWS_MAX_BYTES:
                self._refuse(f"the views are {len(data)} bytes, over VIEWS_MAX_BYTES ({_views.VIEWS_MAX_BYTES}); "
                             "refused whole", head)
            else:
                self._send(200, data, _JSON, head=head)
        else:
            self._figure(path, current, head)

    def _figure(self, path: str, current: Views, head: bool) -> None:
        named, found = set(), None
        for task in current.tasks:
            for block in task.blocks:
                for ref in block.figures:
                    named.add(ref.href)
                    if ref.href == path:
                        found = (task.task, block.entry.name, ref.name)
        if found is None:
            self._send(404, _body({"error": "not found"}), _JSON, head=head)
            return
        self._route = path
        try:
            made = self.server.figures.png(path, *found, named)
        except Exception as error:  # a block's figure that will not render fails alone
            self._refuse(f"the figure could not be rendered: {type(error).__name__}", head)
            return
        if made is None:
            self._send(404, _body({"error": "not found"}), _JSON, head=head)
            return
        key, png = made
        if not png.startswith(PNG_SIGNATURE):
            self._refuse("the figure is not a PNG", head)
        elif len(png) > _views.FIGURE_MAX_BYTES:
            self._refuse(f"the figure is {len(png)} bytes, over FIGURE_MAX_BYTES ({_views.FIGURE_MAX_BYTES}); "
                         "refused whole", head)
        else:
            self._send(200, png, "image/png", head=head, extra=owner(key))

    def _refuse(self, why: str, head: bool) -> None:
        self.server.log.write(f"wlxlf http: refused: {why}\n")
        self._send(500, _body({"error": why}), _JSON, head=head)

    def _send(self, code: int, body: bytes, kind: str, *, head: bool, extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in (extra or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if not head:
            self.wfile.write(body)

    # --- What the stdlib would otherwise answer or log -------------------------------------

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        """The stdlib's own refusals (a request it cannot parse, a line or headers too long, a
        version it does not speak) as JSON, never its HTML page."""
        self.close_connection = True
        try:
            self._send(code, _body({"error": self.responses.get(code, ("error",))[0].lower()}), _JSON,
                       head=self.command == "HEAD")
        except OSError:
            pass

    def log_request(self, code="-", size="-") -> None:
        """One line a request: the client, the method (one HTTP names, or "-"), the route (or "-"
        for any other path) and the status. Never a header, a query or another path, so never the
        token, wherever a client put it."""
        method = getattr(self, "command", None)
        method = method if method in _METHODS else "-"
        self.server.log.write(f"wlxlf http: {self.client_address[0]} {method} {self._route} {code}\n")

    def log_error(self, format: str, *args) -> None:  # noqa: A002 - the stdlib's name
        """Nothing of the stdlib's own message, which may quote a request line verbatim; the
        status is logged by `log_request`."""

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - the stdlib's name
        """Nothing: every line this server writes is `log_request`'s or a refusal's."""


class _HTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, *, views, figures, expected: bytes, log: TextIO) -> None:
        self.views, self.figures, self.expected, self.log = views, figures, expected, log
        super().__init__(address, _Handler)

    def handle_error(self, request, client_address) -> None:
        """Nothing for a client that went away or was too slow; the stdlib's traceback for the rest."""
        if not isinstance(sys.exception(), (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


class Server:
    """The running server: its `host` and `port` as bound (a port of 0 reads back the one
    chosen), its `url`, and `close`."""

    def __init__(self, httpd: _HTTPServer) -> None:
        self._httpd = httpd
        self.host, self.port = httpd.server_address[:2]
        self.url = f"http://{self.host}:{self.port}"
        self._thread = threading.Thread(target=httpd.serve_forever, name="wlxlf-http", daemon=True)
        self._thread.start()

    def close(self) -> None:
        """Stop serving, release the socket, and end the thread; a second call does nothing."""
        if self._thread.is_alive():
            self._httpd.shutdown()
            self._thread.join()
        self._httpd.server_close()


def serve(views: Callable[[], Views], *, host: str, port: int, token: str, render: Render,
          log: TextIO | None = None) -> Server:
    """Serve `views` read-only at `host`:`port` behind `token`, on threads of its own, with
    `render` making each figure's PNG; one line a request to `log` (stderr when None). Raises
    `OSError` when the address cannot be bound, and `ValueError` for an empty token."""
    if not isinstance(token, str) or not token:
        raise ValueError("the views' token is a non-empty string")
    expected = f"Bearer {token}".encode("utf-8")
    httpd = _HTTPServer((host, port), views=views, figures=_Figures(render), expected=expected,
                        log=sys.stderr if log is None else log)
    return Server(httpd)
