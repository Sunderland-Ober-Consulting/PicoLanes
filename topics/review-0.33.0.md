# Critical review of what changed, at e09f020 (after release 0.33.0)

**2026-12-30.** Three reviewers, all on Opus, read the changes independently: Lookout since 0.21.2 (LK), Warden
with `lanebase` since 0.29.0 (WK), and Drover with the tests' own tools since 0.29.0 (DV). A small review, as the owner
asked ("Let's run the smaller review"): of the changes alone, with no lens for factoring. Nothing was edited or run against
Warden, a project or WSL; the probes are pure scripts. The brief, the reports and the probes are in
[review-0.33.0/](review-0.33.0/), and line numbers are those of `e09f020`. The ids are this review's: earlier ones
have a WK-1 of their own.

**Verdict:** nothing critical: no wrong grant, lost job, deadlock, crash, or run that passes wrongly by the usual
command. One finding is `major` by the reviewer, WK-1, and it touches a line of the log, not a job. The split of
`run.py` lost no behaviour that the reviewer found.

**Left:** nothing. Not tried: a container under cgroup version 1 (WK-6), and a real mask with WSL (DV-8).

The grouping and the order are the session's proposal. **Mended** (the owner, 2026-12-30: "Fix Lookout first"),
each with a test that fails on the code before, but LK-3, which is in `window.c` and has none:

- **LK-1:** the colours are kept through a lost connection, by number and name
  (`test_the_colours_through_a_swap`).
- **LK-2:** the chart draws the dots with no frame (`SHAPE_GRID`; `test_the_brake_in_the_larger_views`). A moment held back
  that is narrower than the dots' spacing now shows few dots or none.
- **LK-3:** a change of view forgets where the old plot was.

Then Warden's log (the owner, the same day: "Fix Warden's log"), in `goodbye.py`, tests in `test_warden.Goodbye`:

- **WK-1:** the log is read back to the line with which the last Warden began, however far.
- **WK-2:** of a Warden since 0.33, only its own `ends`, its `--abort` and a crash in its loop or a thread
  count as its end. The older rule stands for one from before.
- **WK-3:** an installer's request is refused and not logged, and `WM_CLOSE` leaves the window. That one reaches it is still not tried.

"Checked" is what the session did itself: `code`, it read the code cited; `probe`, it ran the reviewer's probe again;
`seen`, there is more. A dash: the reviewer's word alone.

| Order | Finding | What goes wrong | Checked |
|---|---|---|---|
| 1 | LK-1 | A swap gives the running jobs new colours in an open Lookout: both sides of the swap agree, but not with what was there before it | code |
| 1 | LK-2 | The lanes the brake held back are solid grey in the chart, not dotted, wherever the height changes from column to column | code; seen in the owner's picture of 2026-12-29 |
| 1 | LK-3 | The tip can start the past again in the strip, which then keeps records it never shows | code in part |
| 2 | WK-1 | A Warden that ends without a word after some days is not reported: its first line is past the 1 MiB that is read | code; one Warden wrote 345 KB in 19 h, so two to three days |
| 2 | WK-2 | `asked to stop`, or a fault of the other Warden in a swap, counts as the Warden's end though it goes on | code |
| 2 | WK-3 | An installer's request to close is logged as a shutdown, and `WM_CLOSE` ends the listening | code; that one reaches the window is not known |
| 3 | WK-4 | After a reload that takes the brake away while it is on, a `status` within 50 ms loses its connection | code |
| 3 | WK-5 | `causes` without `earlier` lacks an earlier Warden's snapshots, and `since` says otherwise; Lookout is not touched | - |
| 4 | DV-1 | Under `--repeat`, a unit running as a stop comes is `pass` after fewer tries than asked | code, probe |
| 4 | DV-6 | A unit that failed a try and is then cut short is in no count, and its failure is not said; the exit code is right | - |
| 4 | DV-5 | A job whose last units end during a swap leaves them out of the history | - |
| 5 | DV-4 | A second whole run on a commit counts the tree as changed, for `runs.csv` alone, and keeps no map | code, probe |
| 5 | DV-2 | `--changed` picks no test where a comment gives way to code | probe |
| 5 | DV-3, DV-7 | `--changed` does not say that a changed line has no test, nor that a test it chose never ran | - |
| later | LK-4, LK-5 | The load line can lose 10 s as a view is made longer; zoomed in, it breaks at each sample | code |
| later | LK-6 | The dots are painted one by one, while the machine is busiest | - (suspected) |
| later | WK-6, WK-7, DV-8 | Linux and WSL: a quota under cgroup v1, a reading of `/proc` that fails, a mask with WSL | - (in part suspected) |

Mended next (the owner, the same day: "Fix those"): **WK-4,** a reload that takes the brake away lets go of the lanes at once
(`test_a_state_right_after_a_reload_that_takes_the_brake_away`), and **WK-5,** an earlier Warden's snapshots of the last two hours
are loaded as its records are, and `since` is right with `earlier`
(`test_the_brake_s_snapshots_are_kept_on_disk`). The session read the code of WK-5 first: it is as reported.

Then Drover's results in rare cases (the owner, the same day: "Fix those"), in release 0.34.1:

- **DV-1:** a repeated unit whose last try ends after a stop, before its Nth, is cut short like one that waited
  (`tries.settle`; `Repeat.test_a_unit_in_flight_at_a_stop_is_not_a_pass`).
- **DV-6:** every unit is made final before the counts, and one that failed a try and is not run again is named, with
  that try's word and output (`Runner.drop`, `tries.failed_once`;
  `Ending.test_a_unit_cut_short_after_a_try_that_failed_is_counted_and_said`).
- **DV-5:** a job that has ended waits 5 s at most (`session.LAST_WORD`) for the welcome of the Warden that takes over, once its
  processes are over, if a `done` waits to be said
  (`Swaps.test_the_last_unit_of_a_job_that_ends_in_a_swap_is_in_the_history`, with real Wardens, and two on the set clock).

Then the tests' own tools (the owner, the same day: "Mend the test tools"), in no release, since they are this repository's alone:

- **DV-4:** `runs.csv` alone changed leaves the tree clean, whatever git's first column says; the test stands in for git
  itself (`test_suite.RunsCsv.test_its_own_change_leaves_the_tree_clean`).
- **DV-2:** lines put in the place of a comment, or of another function's line, pick as lines put in do
  (`test_impact.Choosing.test_a_statement_in_a_comment_s_place_picks_the_tests_either_side`).
- **DV-3:** a changed line that no test ran is named in what `--changed` says. Where no test ran its function, the statements
  outside functions that use it count as changed, so that a constant made at import picks its users
  (`test_a_changed_line_that_no_test_ran_is_named`, `test_a_function_run_only_at_import_picks_what_uses_its_result`).
  A function reached at import only through another function is named and picks nothing.
- **DV-7:** a chosen test that left no note fails the run
  (`test_suite.Verdict.test_a_chosen_test_that_left_no_note_is_missed`).

Then the rows "later" (the owner, 2026-12-31: "Let's tackle other work that we could start now"), in release
0.34.3, but for Lookout's, which no release carries:

- **LK-4** was mended with LK-5: a sample is put after the one before it by time, not after the newest. A test of
  two samples 9.999 s apart among newer ones holds it (`tests.c`), and fails on `past.c` before LK-5.
- **WK-6:** version 1's groups are walked up to the root as version 2's are
  (`test_a_container_s_cpu_quota_is_read_from_its_cgroups`). What a version 1 container shows is still not tried.
- **WK-7:** a reading of `/proc` that fails says so, and the meters, `prune` and `reap` pass it over
  (`test_posix.Meters.test_a_reading_that_fails_forgets_nothing`). **Not as the reviewer advised:** only a lack of descriptors
  or memory fails it, not every error but "no such process", or under `hidepid`, which refuses other users'
  processes, no reading would ever be whole.
- **DV-8:** a limit inside WSL is looked at by the machine's processors
  (`CpuTimeInsideWsl.test_a_mask_of_drover_s_does_not_put_off_the_next_look`). Not tried with a real mask.
- **LK-6** was so: 1,600 by 900 dots took some 200 ms a paint, and half of them 100, on this machine under load, by a
  program of `paint_dots` alone. A pattern brush in two passes takes 5 to 13 ms (`window.c`, `dots_brush`), and gave the same
  pixels in 300 random rectangles at seven DPIs. It has no test, as nothing in `window.c` has.

**For the owner to decide** (each is decided since):

- **LK-5** stretches a sample over a little more than the 10 s that `spec/monitor.md` 8a names.
  **Decided and mended** (the owner, 2026-12-30, "Join small gaps"): a sample runs on from the one before if that ended
  up to 1 s earlier, in Lookout and in Warden's `lanes` answer. Of 45,148 samples 99% came later than 10 s, 3.3% by more
  than 0.25 s and 0.25% by more than 1 s.
- **WK-8** argues against a choice under "Usable everywhere" (2026-12-26): with Warden under a mask, the brake's default goes by its
  own processors and the meter by the machine's, so outside work alone can hold back every start. This machine has no such mask.
  **Decided and mended** (the owner, 2026-12-30, "Raise the marks"): the default's marks are higher by the processors outside
  the mask (`test_the_default_brake_under_a_mask_leaves_room_for_the_other_processors`).
- **WK-9:** the snapshots may outgrow the rest of the history. Measured by the session: 3.1 MB in the first 3.9 h, 2.5 h of them
  with the brake on; at the 25 h a week of `brake.md` section 8 that is about 130 MB in 30 days. The whole file has 161 MB now.
  **Decided and mended** (the owner, 2026-12-30, "Build it"): over 27 h it was 8 MB a day, 250 MB in 30 days; they are
  compressed to a quarter and stay for the 30 days (`history-store.md` section 8, item 11; three tests in `test_warden.Stored`).
