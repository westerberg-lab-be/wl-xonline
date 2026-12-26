# Pitfalls

The failure modes this package is designed against, each with where it was learned. A lesson that
would cost the next session something to rediscover goes here, in the commit that learns it.
Inherited from wl-xcon and wl-xgameover at T0 (2026-12-06), where each cost something first.

## P1. A neighbor's checkout that is not there reads green

The tests read wl-xcon, wl-xtasks, wl-xsavefile and wl-xgameover from checkouts (`tests/conftest.py`). A missing
checkout skips the tests that need it, and a skipped contract test passes a build that checked
nothing: wl-xcon's codec round-trip skipped for five days with three encoder mutations surviving
(its `tests/conftest.py`, 2026-09-05). CI sets `WLXLF_REQUIRE_XCON`, `WLXLF_REQUIRE_XTASKS`,
`WLXLF_REQUIRE_XSAVEFILE` and `WLXLF_REQUIRE_XGAMEOVER` to `1`, which turns each skip into a failure. Keep them set in every job
that runs the suite, the mutation jobs included: a sweep's baseline with the contract tests skipped
proves less than it appears to.

## P2. The mutation harness's exit code is not its verdict

`tools/mutate.py` has been wrong seven times in wl-xcon, once reporting `caught` on a function for
as long as it existed because it had inserted the mutation into the parameter list and the
`SyntaxError` did the reporting. `N failed` is a test noticing; `N errors in 0.8s` is not. Read the
output. Never run the suite, edit a test or `git add` while a sweep is in flight: the module on
disk is neutered.

## P3. A copied tool drifts from the one it was copied from

`tools/mutate.py`, `tools/mutation_gate.py` and `tools/suite_progress/` are wl-xcon's, copied at
the commit their provenance lines name. A copy edited here beyond the constants that name the
package stops being the tool wl-xcon's history vouches for, and a fix made in wl-xcon does not
arrive here by itself. A function taken from a later wl-xcon alone is named in `CARRIED` in
`tests/test_skeleton.py`, and its code held to wl-xcon's at the commit `wl.yaml`'s `forked_from` names.
`tests/test_skeleton.py` diffs each copy against wl-xcon's file at the copy's own commit, so the first
fails the suite; a refresh is a new copy, with its provenance moved to the
new commit, in one commit. wl-xcon's CI checkout must keep its history (`fetch-depth: 0`), or the
test cannot read the commit.

## P4. "navy" is not the lab's navy

`"navy"` in matplotlib, CSS or SVG is `#000080`, a bright royal blue. The lab's navy is `#030711`,
written by hex, and the two navies before it are retired (CLAUDE.md names them; they are not
written here because `tests/test_skeleton.py` refuses them anywhere under `docs/`, as it refuses
the word "navy" passed as a color in the package).

## P5. A README is not a registry

A package's stage is what `wl-orchestrator/registry/` says. A neighbor's README or manifest has
been wrong about what it holds (wl-xcon's CLAUDE.md: the event codec was found frozen in
wl-xsavefile after a manifest said nothing was allocated). Read the neighbor's source before
specifying against it.

## P6. A figure's PNG is its first rendering

wl-xgameover's `render_png` says one figure renders to the same bytes each time; that holds for a fresh
figure's first rendering, not for a second rendering of the same figure object, which differed by
pixels here once its constrained layout had run (found 2026-12-06 by `tests/test_end_to_end.py`, on
wl-xeval `ea73276b`). It settles a figure's layout first since (`figures.settle`, read at `bdf35eb5`,
2026-12-25), so its promise holds; what is here stays right either way. So `httpd.py` renders each figure once for its key and serves those
bytes, and a test comparing bytes renders a figure rebuilt for that alone, never one already drawn
(by `polish_problems` or a first render).

## P7. The exported schema depends on pydantic's version

`docs/schemas/views.json` is written by pydantic, whose JSON Schema output can change between releases
with no change to a model. CI exports with one pinned pydantic (`SCHEMA_PYDANTIC` in
`.github/workflows/ci.yml`), in a venv of its own, as wl-xgameover's does. Export with that version; to
move it, export again with the new one and commit both in one commit.

## P8. A line of the stream is not always a trial of its task

Until 2026-12-25 every line was counted under the task its envelope names. Three kinds are not that
(wl-xcon's `docs/pending-wl-xlivefeed-amendments.md`): the eye calibration's dots shown again partway come
under the calibration's name, in the interrupted run, with their own places in the run all 0; a trial
that ended `animal_changed` is no animal's; and a session's lines may name another animal. Each gave
numbers that looked right. A new key or outcome in wl-xcon's record is read against `lines.counted`
and `LiveRunner.add` before it is let through.

## P9. A block that runs is not a block that means anything live

A block's `needs` say which data it reads, not that a live answer makes sense: `history` needs the
trials alone, ran live, and said every session was the animal's first. `live.not_live` is the list of
what cannot run here; read a new block's docstring against it when the pin moves.

## P10. A check of "what changed since the last push" forgets a push whose check failed

Until 2026-12-25 a push's mutation check swept what changed since the push before it
(`github.event.before`). When that push's check had failed or was canceled, the next push passed over
its changes and went green (XO-012; found in wl-xgameover as XE-022, its P11). It sweeps now from the
last commit whose own check passed, which the job `mutation-judged-<commit>` names
(`tools/judged_base.py`), and every module where there is none or it can't be told. The base is found
once a run, in a job of its own: parts that each looked it up could cut two different lists.
