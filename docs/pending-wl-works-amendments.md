# Asks of wl.works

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
`GET /views` and the figures under it. It sends nothing to the rig and raises no alert. Its schema is
`docs/schemas/views.json` and sample views are `docs/fixtures/views/`, both written by the plan's T6; until then the
shape is the plan's ("The views"). Every route needs `Authorization: Bearer <token>`, read from a token file on the
live PC (the PI's ruling of 2026-12-06: the trial stream and the views each require a key).

---

## W1. Pull the live views

**Status:** drafted 2026-12-06, not yet sent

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

**Status:** drafted 2026-12-06, not yet sent

**What is asked.** Fetch each figure at its `FigureRef.href` (`/views/<task>/<block>/<figure>.png`) on the same base
URL and with the same bearer token, and show it with its `title` and `alt`.

**Why:** wl-xonline's own pane renders numbers only and never loads an image from the live PC (plan, call 5), so
figures are for wl.works. They are PNG, rendered on request by wl-xeval's own code.

**What wl-xonline does with it:** serves the PNG with a `Content-Type` of `image/png` and the same `401` rule.

**Until it arrives:** the views carry each figure's reference, and nothing fetches it.

## W3. A live view is labeled live

**Status:** drafted 2026-12-06, not yet sent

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

**Status:** drafted 2026-12-06, not yet sent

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

**Until it arrives:** W1 and W2 wait on this answer.
