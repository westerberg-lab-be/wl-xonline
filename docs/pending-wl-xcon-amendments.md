# Asks of wl-xcon

Dated records: wl-xonline below is wl-xlivefeed since 2026-12-25, wl-xeval is wl-xgameover, and wl-preproc is
wl-xsavefile.

wl-xonline's asks of wl-xcon beyond the trial stream itself, which wl-xcon's own plan builds (its `trial-stream` branch,
plan T2 and T3). Written here in the requesting repository, following the lab's `pending-wl-*-amendments.md`
convention. They come from wl-xonline's design
([`superpowers/specs/2026-12-06-wl-xonline-design.md`](superpowers/specs/2026-12-06-wl-xonline-design.md), approved by
the PI 2026-12-06) and its plan ([`superpowers/plans/2026-12-06-wl-xonline.md`](superpowers/plans/2026-12-06-wl-xonline.md)).
**They are asks, not builds.** Each has a backlog line in wl-xcon (`docs/backlog.md`, in T3's commit) naming this file.

**Read against** wl-xcon's `origin/main` at `7b70ab8e` (2026-12-06): `docs/design/architecture.md` ("Message
contracts (draft v0)", "Data outputs and lab integration") and `wl_xcon/record.py` (`SessionRecord.trial`, `_stimuli`).

---

## N1. A neural live format, for whoever builds `neurofeatd` and `rhxfeatd`

**Status:** drafted 2026-12-06, not yet sent

**What is asked.**
- A second, trial-aligned output from the neural feature daemons, beside their closed-loop one: per trial, per channel
  or unit, spike counts in windows aligned to the trial's events, with the channel-map hash and the source sample
  indices.
- It is published on its own PUB socket with its own schema, and the closed-loop output is untouched.
- **It is designed only after a measurement of the recording PCs' headroom** with that output running (wl-xonline's
  design, "Decided after the builder check", call 4). No load on a recording PC is accepted unmeasured, and no
  number for that load is stated here: there is none.

**Why:** the closed-loop feature contract is "ZMQ PUB/SUB, msgpack, schema-versioned; feature vector, channel-map hash,
source sample index, publisher monotonic time, sequence number. Latest-wins" (architecture.md, "Message contracts
(draft v0)"). Latest-wins keeps only the newest value, so no consumer can rebuild a trial-by-trial map from it: the
values between two reads are gone. A live neural block (a raster, a tuning map by target place) needs every trial's
counts.

**What wl-xonline does with it:** nothing in this plan. Neural live blocks are its phase 2, gated on this output, on
wl-xeval's neural blocks and on the measurement (plan, "Phase 2").

**Until it arrives:** the live PC runs behavior blocks only.

## N2. The chosen object

**Status:** drafted 2026-12-06, not yet sent

**What is asked.** A later record addition: which object of an array the eye chose (its index in `objects`), written in
the trial line, routed through wl-preproc's amendments (`docs/pending-wl-preproc-amendments.md`) as every record key
is.

**Why:** the line records the array's `target` (the declared target's index, `_stimuli` in `record.py`) and the trial's
outcome, and no key says which object the eye landed on. `SessionRecord.trial` writes `outcome`, `condition`,
`stimuli` and the rest, and none names a choice. So "target versus distractor at each location", the PI's pop-out
example, can be read by target place but not by the distractor chosen.

**What wl-xonline does with it:** until it exists, live blocks give outcomes by target place and condition only, and
the plan says so (plan, "What the spec asks that cannot be built as written").

**Until it arrives:** no live block reads the chosen object.
