# Asks of wl.works

Dated records: wl-xonline below is wl-xlivefeed since 2026-12-25 (its command `wlxo` now `wlxlf`), wl-xeval is
wl-xgameover, and wl-preproc is wl-xsavefile.

## Told, not asked: what `GET /views` holds since 2026-12-25

Nobody read the views yet, so the schema's number stays 1. `docs/schemas/views.json` says each field; the samples in
`docs/fixtures/` are written again.

- **`runner`**: `wl_xlivefeed_version` and `wl_xgameover_version` (were `wl_xonline_version`, `wl_xeval_version`).
  A block's numbers say `"schema": "wl-xgameover/block_numbers/1"`; its counts are whole numbers; a name in its
  `lower_bounds` is shown as "at least".
- **`partial`**, on each task and each block: true when a trial of the session may not have been seen. Every count and
  total there is then shown as "at least", and every share is over the trials seen. The labels say why.
- **`left_out`**, on the view: a sentence for each part this answer leaves out to stay under its bound; empty as a
  rule. Show them. The views are never refused for their length now; what is still there is as it was.
- **A label names at most 50 trials** (`trials`), and `trials_left_out` says how many more it is about; its `count` is
  of all.
- **Plain HTTP**: the token crosses the network unencrypted, so the live PC is read on the lab's own network only.
- **`trials_seen`** counts the task's own trials of this animal. `calibration_trials` (the eye calibration's dots shown
  again partway; null while it is not known whose they are) and `uncounted_trials` (ended because another animal came
  to the screen) are apart from it.
- **`recent`**: the task's last 50 trials, oldest first, each `trial_number`, `condition`, `outcome` (null where the
  rig gave none) and `rig_rt_s`. **`rig_rt_s` is the rig's own estimate of the reaction time, in seconds**: call it
  that, never the reaction time; null, never 0, where a trial has none; compare it within one task only.
- **`session.subject` is the animal last named.** A session whose lines name another shows that one's trials alone,
  with a label of a new kind, `another_animal`; a page tied to one animal must read it again with each answer.
- **A figure's answer says whose it is**, as its path names no session and no animal, and either may have changed since
  the views were read. `X-Wlxlf-Session` and `X-Wlxlf-Subject` hold the view's `session.id` and `session.subject`,
  letter for letter, percent-encoded as UTF-8 (`decodeURIComponent` reads them). **The reader decodes both, compares
  them as text with the view it holds, and drops a figure where either differs.** No `X-Wlxlf-Subject` means that the
  animal is not known, and matches only a null `subject`. A copy kept in memory (W2) is kept by the subject too.
  A figure may be a few trials behind the counts beside it, as blocks run on a refresh; that is no reason to drop it.
- A block may be `skipped` with "the live PC holds none of the animal's earlier sessions" (`history`).

wl-xonline's asks of wl.works, written here in the requesting repository for wl.works to accept, amend or refuse,
following the lab's `pending-wl-*-amendments.md` convention. They come from wl-xonline's design
([`superpowers/specs/2026-12-06-wl-xonline-design.md`](superpowers/specs/2026-12-06-wl-xonline-design.md), approved by
the PI 2026-12-06) and its plan ([`superpowers/plans/2026-12-06-wl-xonline.md`](superpowers/plans/2026-12-06-wl-xonline.md)).
**They are asks, not builds:** each names a shape and a need, and wl.works designs its half. Nothing is built in
wl.works by this plan.

**Read against** wl.works' `main` at `5f2fff93` (2026-12-06): `docs/ops/lab-host-protocol.md` (the protocol, "Part 1"
and "Part 2"), `src/db/schema/lab-hosts.ts`, `src/features/lab-hosts/` and `docs/ops/lab-host-protocol.md`'s section
"What wl.works does with Part 1 today".

**What wl-xonline is.** A live-analysis PC beside the rig. It reads each trial's record line as the rig publishes it,
runs the task's declared live blocks with wl-xeval's code, and serves the results read-only over HTTP, on
`GET /health`, `GET /views` and the figures under it. It sends nothing to the rig and raises no alert. Its schema is
`docs/schemas/views.json`, its sample views `docs/fixtures/views/` and its sample `/health` answers
`docs/fixtures/health/`, written by the plan's T6. Every route needs `Authorization: Bearer <token>`, read from a token
file on the live PC (the PI's ruling of 2026-12-06: the trial stream and the views each require a key).

**All four answered (2026-12-06).** wl.works answered W1 to W4 in its spec
`docs/superpowers/specs/2026-12-06-wl-xonline-live-views-design.md` (written at `903090af`; its record, with the
protocol's Appendix D, at `7c3386cb`), approved by the PI ("Approved as written") and placed by him as Plan 10's stage
10d, right after 18c. Its section 10 asked three things more of wl-xonline, (a) to (c), answered under W1, W2 and W4
below and recorded there as taken (`c1483607`). wl-xonline's T6 built its half. **10d's plan reads these at merged
commits**: wl-xcon's trial stream first, then this build, then its `main`.

---

## W1. Pull the live views

**Status:** sent 2026-12-06; answered 2026-12-06, accepted as pulled while a member watches (wl.works' spec, section 6)

**The answer.** wl.works pulls `GET /views` only while a member has the session's page (or the live PC's machine page)
open and visible: the page asks every 10 s, and a 5-second hold in each wl.works process makes any number of watchers
**at most one `GET /views` per 5 s per wl.works process**, with a 10 s timeout and a cap set from this file's bound. It
validates each answer with a reader checked against a vendored copy of `views.json`, and shows a view only on the
open visit whose `rig_session_name` equals `session.id` and whose animal's rig name equals `session.subject`.
**wl.works stores nothing of a view.**

**Asked of wl-xonline, (a): `session.id` is the rig's session id, unchanged.** Done: it is the envelope's `session`,
which is wl-xcon's `session.spec.session_id` unchanged: for a real session the sync box's bare `YYYY-MM-DD_NN`, the
same string as the rig's `/health` `session` reading; a demo's is `demo-...` with `demo` true. Nothing here rewrites
it (`live.LiveRunner.snapshot`, `tests/test_end_to_end.py`).

**What is asked.** Poll `GET http://<live PC>:<port>/views` with `Authorization: Bearer <token>`, as wl.works polls a
lab host's `GET /health`. Show what it answers, live, on the page of the session while one is open (the same session
that `rigSessionHost` attaches to a rig). `docs/schemas/views.json` and `docs/fixtures/views/` are the contract.

**Why:** the PI picked two places to see live results: the rig's console, and wl.works (spec, Goals 4). Lab hosts
never push: wl-xcon's architecture.md, "Data outputs and lab integration", says the rig cannot push to the ELN and
that application integration "is otherwise still pull-based", and the lab-host protocol's Part 1, item 1, has wl.works
open every connection. So the live PC answers and wl.works asks. Two facts about wl.works today bear on the shape of
this ask:
- it calls `GET /health` only ("What wl.works does with Part 1 today": "`GET /health` only ... No listing is read"),
  so `/views` is a new read, not an existing one;
- it calls a machine only when an admin listed it with a base URL in `LAB_HOST_HEALTH_CHECK_ALLOWLIST` (exact base
  URLs) and a sealed token, and the base URL's paths are fixed (`src/db/schema/lab-hosts.ts`, `labHost.baseUrl`).

**What wl-xonline does with it:** serves `GET` and `HEAD` only, answers a wrong or missing token with one `401`, and
states in each view the age of its last line on its own monotonic clock and the number of lines seen: facts, never a
claim about delay (the plan's Global Constraints).

**Until it arrives:** the rig's console shows the live pane (wl-xcon's `live-pane`, plan T8), and wl.works shows
nothing live.

## W2. Figures under the same token

**Status:** sent 2026-12-06; answered 2026-12-06, accepted, fetched on request (wl.works' spec, section 6)

**The answer.** wl.works fetches a figure only for an `href` that was in the view it last validated for that live PC,
matching `/views/<task>/<block>/<figure>.png` with each part of a restricted character set, through its PNG path (PNG
checked by its signature, 10 s timeout, capped from this file's bound), and holds it in memory by `(live PC, session,
task, block, figure, trials_seen)`. It requests no other path. Nothing is stored.

**Asked of wl-xonline, (b): byte bounds, stated in `views.json`.** Done: `x-max-bytes` at the schema's top bounds the
answer to `GET /views` (`VIEWS_MAX_BYTES`, 131,072 bytes, 128 KiB), and on `FigureRef` each figure's PNG
(`FIGURE_MAX_BYTES`, 524,288 bytes, 512 KiB). Both are engineering defaults sized from the shapes `tools/measure_live.py`
measured (`docs/measurements/dev-machine/`), with headroom; `wl_xonline/views.py` says which. The live PC refuses an
answer over its bound whole with a JSON `500` naming it, never cutting it. The wl-xeval models a view embeds keep their
own schemas, whose `x-max-bytes` are their files' in wl-xeval's report tree, not a live answer's.

**What is asked.** Fetch each figure at its `FigureRef.href` (`/views/<task>/<block>/<figure>.png`) on the same base
URL and with the same bearer token, and show it with its `title` and `alt`.

**Why:** wl-xonline's own pane renders numbers only and never loads an image from the live PC (plan, call 5), so
figures are for wl.works. They are PNG, rendered on request by wl-xeval's own code.

**What wl-xonline does with it:** serves the PNG with a `Content-Type` of `image/png` and the same `401` rule.

**Until it arrives:** the views carry each figure's reference, and nothing fetches it.

## W3. A live view is labeled live

**Status:** sent 2026-12-06; answered 2026-12-06, accepted (wl.works' spec, section 4)

**The answer.** The section always opens with the banner *"Live view, not the session's report"*, which cannot be
hidden; the labels are shown word for word (the view's, then each task's, then each block's `inputs`); and the section
goes once the visit is marked back, leaving one line pointing to the analysis.

**What is asked.** Label what it shows from `/views` as a live view of a session under way, with the labels the view
carries (`rig_scored`, `late_join`, `dropped`, `restarted`, `demo` and the rest, each a plain sentence to be shown as
given), and never as the session's report. The session's report is wl-xeval's, written once wl-preproc has the file
(wl-xeval's ask W2 of wl.works, the session report page).

**Why:** a live number is wl-xeval's block run on the trials the live PC has seen so far. It can miss trials it did
not see, and its outcomes are the rig's online scoring, not the offline detection. A page that showed it beside, or in
place of, the report would let a reader take it for the finished analysis.

**What wl-xonline does with it:** every view and every block carries its labels, and `rig_scored` is on every task.

**Until it arrives:** nothing shows it.

## W4. Where the live PC's address and token live (a question)

**Status:** sent 2026-12-06; answered 2026-12-06: a lab host of its own, of a new kind `live` (wl.works' spec, section 2;
the protocol's Appendix D)

**The answer.** The live PC is a `lab_host` of a new kind, **`live`**, listed by an admin like any machine (its name,
base URL in the allowlist, its token sealed), its `/health` polled every 60 s. It attaches nothing (only a `rig`
does) and is paired with no rig: a view is tied to a session only by the `session.id` and `session.subject` it names.
wl.works asked for **`GET /health`** in the protocol's Part 1 shape, and wl-xonline's T6 serves it
(`wl_xonline/httpd.py`, samples in `docs/fixtures/health/`): readings all plain strings, `session` (the session it
is receiving, the rig's id unchanged; absent when it receives none), `subject` (that session's), and `demo` (`"true"`
when the stream says so, else `"false"`); `verdict` `ok` while it receives a session and can serve its views,
`degraded` otherwise, the reason the featured reading (`receiving`: no line yet, or none for longer than `wlxo run
--quiet-after`; `views`: over their bound); `actions` empty. "Receiving" is a line within `--quiet-after` seconds
(300 by default, a choice, unmeasured) on the live PC's own clock, so *Live now* goes when the rig's stream goes quiet.

**Asked of wl-xonline, (c): a demo's subject is `REFERENCE`.** Confirmed: wl-xcon runs a demo only under the subject
`REFERENCE`, and `session.subject` is the subject the record's own line names (`docs/fixtures/views/popout-demo.json`).

**What is asked.** Where do the live PC's address and token live in wl.works' rig configuration? Two readings of what
exists today, for wl.works to choose between or replace:
1. **A `lab_host` row of its own** (kind `other`; the kinds are `preproc`, `rig`, `kiosk`, `other`), with its own base
   URL, allowlist entry and sealed token. The live PC then also answers `GET /health` as Part 1, item 4, asks of every
   machine, which wl-xonline does not serve today (its routes are `GET /views` and the figures, and every other path is
   a JSON `404`). wl-xonline will add a `/health` with a `verdict` and readings if wl.works wants this reading, and
   asks to be told.
2. **Fields on the rig's own row**, naming the live PC beside the rig. `labHost` has one `baseUrl` and one
   `tokenSealed` per row today, so this is a schema change on wl.works' side.

Also asked: how wl.works knows which live PC belongs to which rig's session, since `rigSessionHost` finds a session's
rig from the rig's own `session` reading.

**Why:** the plan names the address and token as "where in wl.works' rig configuration" without knowing; the source
shows the choice is a schema one. The live PC is not a rig and holds nothing of the rig's, but it is read for a rig's
session.

**Until it arrives:** W1 and W2 waited on this answer, which has arrived.
