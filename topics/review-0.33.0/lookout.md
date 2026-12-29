# Lookout: review of the changes from spec-0.21.2 to e09f020 (prefix LK)

Read only: nothing in C was built or run, no pipe was opened. Every finding is from tracing the code at
e09f020; two were also shown by probes, in `<checkout>\topics\review-0.33.0\probes\LK`, which are ports of the C
to Python and not the C itself.

## 1. Verdict

The changes are sound where it matters most. I found no memory error, no leaked GDI handle and no way for a
malformed message to crash the window. The titlebar, the causes snapshots and the right click hold up.

What I found is six smaller things, five of them wrong or poorer pictures:

- **The two newest commits do what their tests say, but not all of what the owner asked.** After a swap the two
  sides of a job agree, yet the job does not keep the colour it had. All colours are thrown away with the
  connection and given anew in the order in which jobs come back, so several change in front of the owner (LK-1).
- **The brake's dots turn into a solid grey mass** wherever the chart's outline changes from column to column,
  which over a whole day is nearly everywhere (LK-2).
- The load line can lose a sample when a view is made longer (LK-4) and breaks at each sample when zoomed in (LK-5).

Nothing is critical or major. The biggest risk is that LK-1 is taken for finished: its test never loses a connection.

## 2. Findings

### LK-1 minor: at a swap of Warden the running jobs change colour, some of them twice
- **Where:** `lookout/session.c:56` (`colours_clear` in `session_lost`), `lookout/picture.c:168-188`
  (`colours_settle`), `lookout/picture.c:201-216` (`colours_earlier`).
- **Decision it touches:** "A job that runs on across a swap of Warden keeps its colour on both sides"
  (`topics/owner-decisions.md`, 2026-12-29).
- **Scenario:** seven jobs run, and Warden is swapped with the chart open.
  1. The connection goes, and `session_lost` clears every colour. Its reason, "another Warden numbers its jobs
     anew", no longer holds for a Warden with a history: it carries the numbers on (`spec/monitor.md` 8d).
  2. If Lookout reads the past before a job has come back, `colours_earlier` gives the job a colour as one that
     had ended.
  3. When it comes back, `colours_settle` gives it one by its number and by who came back before it, without
     looking at the one it has in `earlier`. `place_earlier` then repaints its past in the new one.
- **Shown by a probe** (`swap_colours.py`): with seven jobs that come back in another order than they first came,
  six of seven end in another colour than before the swap. The six also change between step 2 and step 3.
  Ended jobs get new colours too, since the whole past is coloured afresh.
- **Confidence:** confirmed (traced, and the probe). How often a job comes back after the past was read depends on
  timing I did not measure; the change against before the swap needs only another order.
- **Mend:** keep `given` and `name` over a lost connection, and drop only `earlier`, whose Warden numbers are
  relative to the one that answers. The match by number and name then finds each job by itself. Two things go with it:
  - `colours_settle` must choose anew for a number whose name is another now, for a Warden that begins at J-1;
  - a job that is new to `given` should take the colour of its match in `earlier` if no running job has it.
- **Test:** the present one (`test_a_job_across_a_swap`) has one connection throughout. One that hears a state with
  J-1 and J-9 (which has the second colour, as the first is taken), calls `session_lost` and `session_opened`,
  and hears them come back as J-9, then J-1, fails on this code: they exchange colours.

### LK-2 minor: the lanes held back are drawn solid, not dotted, where the chart changes from column to column
- **Where:** `lookout/chart.c:86-114` (`lay_band`) with `SHAPE_DOTS` at `chart.c:193` and `:358`;
  `lookout/window.c:380-391` (`paint_dots`).
- **Scenario:** a whole day (D) in which the brake was on for some hours. `lay_band` makes one rectangle of
  neighbouring columns only if both the lower and the upper edge are the same. The band stands on the lanes in
  use, whose height "changes at nearly every column" (the comment at `chart.c:351`). So it becomes rectangles one or
  two columns wide. `paint_dots` draws a frame around each, and a frame one or two pixels wide is all frame: the
  area is filled with `soft`. It reads as another grey band, close to the services' `plain`, where the owner asked for
  dots. In views up to two hours the same happens under short units.
- The lanes view is not affected: it joins a row's columns (`lanes.c:136-158`).
- **Confidence:** confirmed by tracing; the picture itself was not looked at.
- **Mend:** paint the dots of a band without a frame around each piece (the grid is the window's already, so they
  line up), and draw the outline along the band's upper edge only, or not at all.
- **Test:** `lay_band`'s shapes for a band whose lower edge changes in each column: no `SHAPE_DOTS` that asks for a
  frame may be under, say, four pixels wide. It needs the frame to be a shape, or a flag, of its own.

### LK-3 minor: the tip starts the past in the strip's view (LO-7's mend is incomplete)
- **Where:** `lookout/window.c:686-694` (`say_tip`); `window.c:794-812` (`show_view`).
- **Scenario:** the lanes view is open with the mouse over its plot, and the owner presses 1. `show_view` calls
  `session_want_none`, but `our.plot` keeps the old view's box until the next paint. The window shrinks under the
  mouse, so a `WM_MOUSEMOVE` comes, and Windows gives `WM_PAINT` only when no other message waits. `say_tip` finds
  the point inside the old plot and calls `plot_wanted`, which calls `session_view` and `session_want`. That sets
  `past.on` and asks Warden for the units.
- **Then:** the strip keeps up to two hours of records and applies every event to them for as long as it is shown,
  which may be days. Nothing is drawn wrong. LO-7 was this same fault by the wheel; `scale_time`, `move_time` and
  `braked_at` look at the view first, `say_tip` does not. This path is older than the diff.
- **Confidence:** the path is confirmed by tracing; that the mouse message comes before the paint is suspected. A
  trace of `history` requests while switching with the mouse over the plot would settle it.
- **Mend:** set `our.plot` to nothing in `show_view`, beside `session_want_none`.
- **Test:** none reaches `window.c`; a trial that counts `history` requests after the switch would.

### LK-4 minor: a view made longer can lose samples of the load
- **Where:** `lookout/past.c:192-200` (`put_sample`), called by `take_brakes` (`past.c:239-246`).
- **Scenario:** ten minutes are on screen, and the view is made an hour long. The answer about the older stretch is
  put into a series that has the newer samples already. `put_sample` shortens a sample that begins before the one
  before it has ended, but it takes `s->level[s->levels - 1]` for "the one before", which is now the newest of all. The
  shortening does not happen. If two samples are said to be less than 10 s apart, the later one begins just before
  the earlier one's end, whose "nothing known" then overrides it: the line is missing for 10 s, and the tip says no load.
- **Shown by a probe** (`load_series.py`): at 9.999 s apart, 60 of 60 s are known in an empty series, and 0.01 of 60
  in one that has newer samples.
- **How often:** rarely. Warden's sampler waits 10 s by a clock that does not jump, but the samples are stamped by the
  machine's clock, cut to a millisecond. They come out closer than 10 s when that clock is set back or slowed.
  Warden's own `_busy` (`python/warden/past.py`) shortens by the sample before, as is right.
- **Confidence:** confirmed (the probe) for the code; how often samples come so close was not measured.
- **Mend:** find the level before `when` in the series, not the last one.
- **Test:** `past_answer` with samples at 930 and 939.999 into a past that has one at 1000; the mean from 931 to 939
  is to be the second's.

### LK-5 minor: zoomed in, the load line breaks at each sample
- **Where:** `lookout/past.c:192-200`, `lookout/chart.c:118-137` (`lay_load`).
- **Scenario:** Warden samples at the first look after 10 s, and looks at least each 0.25 s (`TICK`), so samples are 10
  to 10.25 s apart. Lookout draws each over exactly 10 s. With one minute over 900 columns, up to three or
  four columns in every 10 s have no value. `lay_load` then forgets the height before, so the line has a gap and no
  upright where it steps. The figure itself was measured over the whole time since the sample before
  (`Sampler.look`), so the gap is not real. A view of ten minutes hides it.
- **Confidence:** confirmed by tracing; the probe's gaps are up to 0.21 s.
- **Mend:** let a sample begin at the end of the one before if that is less than, say, a second more than 10 s back.
  `spec/monitor.md` 8a says "over the 10 s before `when`", so this is a choice for the owner.
- **Test:** samples at 1000 and 1010.2: the mean from 1000.05 to 1000.15 is to be known.

### LK-6 minor: dots are painted one `FillRect` each, at the time the machine is busiest
- **Where:** `lookout/window.c:386-390`.
- **Scenario:** the lanes view maximised, about 1,600 by 900 dots at 96 an inch, the brake on over most of the time
  shown and half the lanes free. The grid's step is 4, so that is some 45,000 `FillRect` calls a paint. While the
  brake is on, `held` changes with each unit that ends, so there may be four batches, and so four paints, a second, on a
  machine that has 14 of 16 processors busy already.
- **Confidence:** suspected. The count follows from the code, the cost of a call does not: timing `paint` in a trial
  Lookout would settle it.
- **Mend:** paint one row of dots and copy it down, or fill with a small pattern brush made once for each colour and DPI.

## 3. Looked at and found sound

- **Job colours** (`picture.c`, `session.c`), beyond LK-1:
  - names are copied, freed once in `colours_clear`, and never held across a `json_room`;
  - `given` and `name` grow together, and a number above `MOST_GIVEN` reaches neither;
  - `choose_ended` cycles as described, and the free colours come first;
  - all three pasts are placed anew when a job is learnt of, and a `place` of -1 falls back to `job_colour`;
  - cost: `place_earlier` is jobs times earlier jobs, for each part of an answer and each new job. With some
    hundreds of jobs in two hours, and 10,000 seen by paging back, it stays in the milliseconds;
  - two unrelated jobs match only if a Warden began at J-1 again, which `topics/lookout.md` says.
- **Causes** (`causes.c`, `session.c`, `window.c`):
  - at most 28 lines, and both last lines have room; each text is cut to its buffer, and doubling `&` fits;
  - the answer is owned once: kept, or freed on a new question, a refusal and a lost connection;
  - a late answer has another key and is dropped; a second right click while one waits is ignored;
  - a refusal, a lost connection and silence all lead to the menu, which says that Warden did not say;
  - `lanes_braked` uses the columns that `lay_held` draws, and the strip goes by the shapes drawn.
- **The brake and load series** (`past.c`, `day.c`, `chart.c`):
  - every member's type and count is looked at; a missing `held` or `busy` is "not known", not 0;
  - `series_cut` reaches 10 s further back, and the answer has the sample that lies across the edge, so an
    answer joins what is there;
  - a view opened late has the brake from the last batch on, and asks for what was before it;
  - all buffers of `lay_stack` and `lay_day` are freed; the scale rises to the load, so the line stays inside.
- **The titlebar** (`titlebar.c`, `window.c`):
  - the places of buttons agree between painting, hit test, hover and `WM_GETTITLEBARINFOEX`, with and without maximise;
  - `WM_NCCALCSIZE` takes both forms of its argument; the auto-hide edges and the zoomed offset are right;
  - a lost capture lets a pressed button go; the hover ends as the mouse moves on to the caption;
  - LK-1 to LK-4 and LK-6 of the review of 0.21.2 are mended as its head says.
- **GDI:** pens, bitmap and memory DC are deleted on every path; `RestoreDC` comes before `DeleteObject`; fonts and
  icon are replaced without a leak at a change of DPI; menus are destroyed, and Windows' own is not.
- **Reconnects:** `session_lost` clears past, day, causes and trace; no answer of an old connection is taken for a new one's.
- **`state.c`:** the overdue unit's name is there before it is printed, and the count of further ones is right.
- **`json.c`:** a number too large for a double refuses the message, which is then said to be unread and asked for again.
- **`start.py`:** the trial's pipe reaches the build (LK-5 of the review of 0.21.2). `trial.py` was read, not run.
