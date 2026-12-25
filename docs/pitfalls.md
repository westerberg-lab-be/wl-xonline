# Pitfalls

The failure modes this package is designed against, each with where it was learned. A lesson that
would cost the next session something to rediscover goes here, in the commit that learns it.
Inherited from wl-xcon and wl-xgameover at T0 (2026-12-06), where each cost something first.

## P1. A neighbor's checkout that is not there reads green

The tests read wl-xcon, wl-xtasks and wl-xsavefile from checkouts (`tests/conftest.py`). A missing
checkout skips the tests that need it, and a skipped contract test passes a build that checked
nothing: wl-xcon's codec round-trip skipped for five days with three encoder mutations surviving
(its `tests/conftest.py`, 2026-09-05). CI sets `WLXO_REQUIRE_XCON`, `WLXO_REQUIRE_XTASKS` and
`WLXO_REQUIRE_XSAVEFILE` to `1`, which turns each skip into a failure. Keep them set in every job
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
arrive here by itself. `tests/test_skeleton.py` diffs each copy against wl-xcon's file at that
commit, so the first fails the suite; a refresh is a new copy, with its provenance moved to the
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
