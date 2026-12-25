# Asks of wl-xeval

Dated records: wl-xonline below is wl-xlivefeed since 2026-12-25, wl-xeval is wl-xgameover, and wl-preproc is
wl-xsavefile.

wl-xonline's asks of wl-xeval, written here in the requesting repository for wl-xeval to accept, amend or refuse,
following the lab's `pending-wl-*-amendments.md` convention. They come from wl-xonline's design
([`superpowers/specs/2026-12-06-wl-xonline-design.md`](superpowers/specs/2026-12-06-wl-xonline-design.md), approved by
the PI 2026-12-06) and its plan ([`superpowers/plans/2026-12-06-wl-xonline.md`](superpowers/plans/2026-12-06-wl-xonline.md),
"Cross-references to settle with wl-xeval"). **They are asks, not builds:** each names a shape and a need, and wl-xeval
designs its half.

**Read against** wl-xeval's `build-1` at `f32ff4f` (2026-12-06): its plan,
`docs/superpowers/plans/2026-12-06-wl-xeval.md`, and the code it has so far (`wl_xeval/library.py` only). "T3" and
"T4" are that plan's tasks. wl-preproc's names are read at `df87f9c`, wl-xcon's record at `7b70ab8e`.

**What wl-xonline is.** A live-analysis PC that reads each trial's record line as the rig publishes it, builds a
wl-xeval `SessionView` from the lines seen so far, and runs the task's declared `online`/`both` blocks with
wl-xeval's own code. It defines no analysis of its own (the plan's Global Constraints, "Math lives once"), so what
follows is everything it needs from wl-xeval and nothing else.

**The gate.** wl-xonline's T5 starts only when XE1 to XE6 are built on wl-xeval at a commit wl-xonline can pin
(its plan, T5), together with wl-xeval's T2, T3, T4 and T7.

---

## XE1. The marker

**Status:** drafted 2026-12-06, not yet sent

**What is asked.**
- `BlockUse.when: Literal["online", "offline", "both"] = "offline"`.
- It is part of `version_of`'s hashed content (the `blocks` entry), so changing it moves the declaration's version.
- wl-xeval's runner runs `offline` and `both` blocks only.
- `check` refuses any other value, and refuses `online` or `both` on a block whose `needs` include anything but
  `"trials"`, with the line "no live source carries <need> (wl-xonline phase 2)".
- Every block name, live or not, stays in `BLOCKS`, so the math lives once.

**Why:** the spec asks for blocks marked online, offline or both, "shared in shape with wl-xeval's" declaration.
wl-xeval's plan has no such field: `BlockUse(name, settings, flags)` is `extra="forbid"` (its design, "The
declaration"), so a `when` key is refused today. The live line carries no strobed words and no eye data: it is the
record's line (wl-xcon `record.py`, `SessionRecord.trial`), so only `trials` can be met. **A correction to wl-xonline's
own plan:** its text of this ask also names `"conditions"` as an allowed need. wl-xeval's `Need` is
`Literal["trials", "events", "eye_events", "pupil", "units", "rf"]`, with no `"conditions"`, since a session's
conditions are always on `SessionView`. The refusal reads `needs` against `{"trials"}` alone. Of the blocks the plan
lists, `behavior_summary`, `staircase`, `session_stats` and `history` need `{"trials"}`; `reaction_times` and
`eye_dynamics` need `events` and `eye_events`, and are refused as `online`.

**What wl-xonline does with it:** `live.LiveRunner` runs the blocks whose `when` is `online` or `both`, and nothing
else. A `both` block that needs `events` cannot pass `check`, so a declaration that asks for one live is refused with
that line, which wl-xonline labels `declaration_refused`.

**The test that reads it:** wl-xonline's `tests/test_live.py`, `test_only_online_and_both_blocks_run_live` (a
declaration with one block of each `when`; a spy on `run_block` sees two names), and
`test_a_task_without_live_blocks_says_so`.

**Until it arrives:** wl-xonline's T5 does not start.

## XE2. The array columns

**Status:** drafted 2026-12-06, not yet sent

**What is asked.** These columns in `TaskSlice.trials`:
- `trial_number`: the line's own, counted from 1 across the session, for joining live and offline rows;
- `target_place`: the index into the array's `objects` that the line's `target` names, null when the trial has no
  array or no target;
- `target_direction_deg` and `target_eccentricity_deg`: that object's true angles, as written;
- `set_size`: the count of the array's `objects`.

On the rig-record path they come from `stimuli[]`: the `show` entry that has `objects`. On the NWB path they come
from wl-preproc's `stimulus_objects` (wl-xeval's ask P1).

**Why:** the PI asked for outcomes by target position and condition (2026-12-06), and wl-xeval's trials table
(`trial_id, run_number, block_id, ... condition, fluid_ml, shaping`) has no target or array column. The rig writes
them: `_stimuli` in wl-xcon's `record.py` gives each array entry `objects` (each with `eccentricity`, `direction`, `x`,
`y`, `drawn`) and `target`, "the index of the object it declares the target", with `found_by` and `odd_place`, and
wl-preproc already reads them (`rigtrials.Stimulus.target`, `.objects`, each `Place(x, y, eccentricity, polar)`). Three
details a builder meets:
- the line's direction key is `direction`, and wl-preproc's `Place` calls it `polar`; the column is
  `target_direction_deg` either way;
- `objects` is null where a position could not be resolved (`unresolved` says why), and a catch trial writes `target`
  null with `odd_place` set. Both give null columns, never a guess;
- `objects` holds each place of the circle, including places left empty (`drawn` false, a `Blank`). wl-xonline asks
  that `set_size` count the places in `objects`, and that wl-xeval say in the column's description whether empty
  places are counted, since a task whose `set_size` is a setting also writes `setting_set_size`. If wl-xeval would
  rather count drawn objects only, that is fine, so long as both paths agree and a test says which.

**What wl-xonline does with it:** `lines.trial_row` writes the same columns from a live line, and its test asserts
they equal wl-xeval's own `read_rig_session` rows on the shared fixture sessions.

**The test that reads it:** `tests/test_lines.py`, `test_the_live_rows_equal_wl_xevals_rig_record_rows` and
`test_target_place_follows_the_array_target` (a line with `target: 2` gives `target_place == 2`, that object's angles,
and `set_size == len(objects)`; a fixation-only task gives nulls).

**Until it arrives:** no live block can group by target place.

## XE3. The pop-out's first block

**Status:** drafted 2026-12-06, not yet sent

**What is asked.** A block `outcome_grid`, `needs = {"trials"}`:
- setting `by: tuple[str, ...] = ("condition", "target_place")`;
- table `cells`: the `by` columns, `n`, one `n_<outcome>` column per outcome seen, and `percent_correct` under
  `behavior_summary`'s `correct` and `answered` defaults;
- metrics `n_trials` and `n_cells`;
- a figure `grid`.

**Why:** "outcomes by target position and condition" is the PI's pop-out example (2026-12-06). wl-xeval's
`behavior_summary` has a `by` setting (default `("block_type",)`) and a `by_group` table, but no table crossing a
group with each outcome, and its `by` keys are trial columns, which until XE2 hold no target place. The defaults for
`correct` and `answered` are `behavior_summary`'s (its T7 Settings), so the two blocks never disagree on what correct
means.

**What wl-xonline does with it:** it is the first live block and the first entry of `PANE_HINTS`
(`outcome_grid` to `cells`, `condition`, `target_place`, `percent_correct`, `n`). wl-xonline writes no block of its
own.

**The test that reads it:** `tests/test_live.py`, `test_numbers_build_up_trial_by_trial` (`n_trials` after line k
equals k for k from 1 to 30) and `test_the_live_numbers_equal_the_offline_numbers_on_the_same_rows`.

**Until it arrives:** the pane has no block to show, and the pop-out's declaration has none to mark `online`.

## XE4. A live identity

**Status:** drafted 2026-12-06, not yet sent

**What is asked.**
- `Identity.source` gains `"live_stream"` (today `"nwb" | "rig_record"`), and `ReportManifest.source` follows it.
- `Past.empty()` exists, a `Past` holding no sessions, so a block's `history` argument is a real object live.
- `SessionView`, `Table.from_rows` and `SessionView.for_task` are public, and importing them, and
  `wl_xeval.blocks`, `wl_xeval.runner` and `wl_xeval.declaration`, needs no wl-preproc import.
- The `Identity` fields a live stream cannot know (`montage_id`, `activation_id`, `supersedes_activation_id`,
  `session_datetime` if the line carries no date) are nullable, or have a documented empty value. wl-xonline fills
  `identifier`, `subject`, `session_id` and `demo`.

**Why:** the plan has `Table.from_rows` and `SessionView.for_task` already (T2) and keeps wl-preproc behind one
module, `preproc.py`, with a test that no other module names `wl_preproc` (T2, `test_only_preproc_imports_wl_preproc`).
What it does not say is that the other modules import without it: wl-preproc is not in wl-xeval's dependencies, and
the live PC holds no checkout. `Past.empty()` is not in the plan: `read_past(reports_root, subject, task)` is its only
constructor, and it needs a reports tree. The live PC has no past.

**What wl-xonline does with it:** `lines.session_view` builds a `SessionView` with `source="live_stream"`, empty
`events` and no `eye`, and passes `Past.empty()` to every block.

**The test that reads it:** `tests/test_lines.py` and `tests/test_live.py`, which run with wl-preproc off `sys.path`.

**Until it arrives:** wl-xonline's T5 does not start.

## XE5. One block, isolated as the runner isolates it

**Status:** drafted 2026-12-06, not yet sent

**What is asked.**
`runner.run_block(block: type[Block], task: TaskSlice, settings: Mapping, past: Past) -> tuple[BlockEntry,
BlockNumbers | None, tuple[Figure, ...]]`. Unmet `needs`, `Skip` and exceptions are handled as `runner.run` handles
them (`skipped` with a reason, `failed` with the exception's type and message, never raised), and `runner.run` is
rebuilt on top of it, so there is one place a block's failure is isolated.

**Why:** the plan's `runner.run(view, *, xtasks_root, reports_root, library, runs=None, provenance) -> Path` runs
every block of a file and writes a tree. A live runner runs one block on a growing slice after every few lines, and
writes nothing. Calling the block's `run` directly would copy the runner's isolation, and the two would drift.

**What wl-xonline does with it:** at each refresh (at most once every `--refresh` seconds, and at a session's end;
XO-009) it calls `run_block` for each live block on the `TaskSlice` of every row seen, and keeps the `BlockEntry`
and `BlockNumbers` in its view.

**The test that reads it:** `tests/test_live.py`, `test_a_failing_block_fails_alone` and
`test_a_block_needing_events_is_said_not_run`.

**Until it arrives:** wl-xonline's T5 does not start.

## XE6. The declaration, read without the library

**Status:** drafted 2026-12-06, not yet sent

**What is asked.**
- `declaration.declaration_path(xtasks_root, task) -> Path`, as the plan has it (T3).
- `declaration.load(path, *, library_keys=None, ...) -> Loaded` with **`library_keys=None` meaning the citation check
  is skipped**, every other check still run, and a test that says so.

**Why:** the plan already types `load(path, *, library_keys: frozenset[str] | None, registry=...)`, but nothing says
what `None` does, and its `check` refuses "a citation key absent from the library". The live PC holds no
`library.bib`; wl-xtasks' CI runs the full check, so the live PC needs only the declaration's blocks and settings.
Without a stated meaning, `None` is either a crash or an empty library that refuses every citation.

**What wl-xonline does with it:** it reads each task's declaration once per session and task, keeps its `version`,
and labels a refusal `declaration_refused`, with the lines.

**The test that reads it:** `tests/test_live.py`, `test_a_task_without_live_blocks_says_so`.

**Until it arrives:** wl-xonline's T5 does not start.
