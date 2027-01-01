# Lookout, the monitoring window

This file is the design as the owner decided it on 2026-12-09: by answers to single questions,
marked "decided", and for the rest by letting the session's proposals stand ("They stand"). All
of it is built (sections 9 to 11). What is open is in section 8. Its two companions are
`monitor-api.md` (what Warden says to a monitor) and `history-store.md` (what Warden keeps, and
the expected times).

It replaces the one view of `design-server.md` section 10 ("a line per job") with three.

## 1. What the owner asked for

- **Decided:** a monitoring application, "ideally low-level GDI GUI code, that can show the
  lanes, their occupancy and history, and the workload waiting to be executed, with timing
  estimates if we have those available."
- **Decided: the monitor tracks nothing itself.** "It should communicate with Warden and
  obtain the data when it needs and via push for the ongoing status changes (batched of
  course)."
- **Decided: three views, switched at run time** by the user's preference: "They all have
  their place I think."

## 2. What "tracks nothing" is read to mean

The session's reading, confirmed by the owner (2026-12-09):

- Lookout measures nothing and samples nothing. Every figure it shows was said by Warden.
- It keeps no file of its own but its window's settings (which view, where on the screen).
- In memory it holds what it draws: the stretch of history Warden sent for the time on
  screen, and the state as the pushes have brought it up to date. Closed and opened again, it
  shows the same picture, because it asks Warden for that stretch again.
- So the history is Warden's, and exists whether or not a window was open.

## 3. The three views

The colours are jobs. A job that has ended is drawn in grey, or keeps its colour; not chosen.

### 3a. Lane strips and queue

```
+--------------------------------------------------------------+---------------------------+
| #   12 of 12 lanes   3 jobs    22 waiting                most 13   Warden 0.11.7  _ [] X |
+--------------------------------------------------------------+---------------------------+
|  1 [J-8 diag-load.......][J-8 diag-load-laa-win64...........]| Waiting: 22 units         |
|  2 [old][old]      [J-11 ca-a][J-11 ca-crypt32-gcc..........]| # J-11 demo:all           |
|  3 [old..]         [J-11 ca-b...][J-11 ca-k32text-clang.....]|   20 waiting, 13 done     |
|  ...                                                         |   next: ca-afd-gcc  ~40 s |
|  7 [old]           [J-11 ca-c....][J-13 vitest..............]|   ends in ~4 min          |
|  ...                                                         | # J-13 web:test           |
| 12                 [J-11 ca-d][J-11][J-13 vitest, a token...]|   2 waiting, 0 done       |
|    -10 min                                               now | service tbbroker: ready   |
+--------------------------------------------------------------+---------------------------+
```

- A row for each lane, time across, a block for each unit from its start to its end.
- At the right, the work that waits, by job, in the order it is expected to start, with each
  unit's expected time and the job's expected end.
- Rows above the budget appear while lanes are in use above it (the overdraft, a service
  that says `start`, system load's 18).
- **Decided: a build is one block on each lane it holds.** A ninja build or a process that
  follows is one unit and a token for each further lane; the block carries the build's
  name, and rows come and go as tokens are granted and given back. No edge or test file is
  named and no count is shown: that needs `progress`, which is not built. The event's form
  leaves room for it.
- **Decided: a unit in WSL is drawn like any other.** Where CPU time is shown, it says "not
  measured" for it, never a zero.
- Lookout shows what Warden granted, not what the processors do, but for the machine's load and what
  kept it busy while the brake was on (section 9, "A right click on a braked lane"). Work that left its job
  (in WSL, or the install manager's `python` launcher and interpreter that a unit's own program
  starts) is not in the picture.
- It is the view for "what ran where, and what is next".

### 3b. Stacked occupancy and job table

```
+------------------------------------------------------------------------------------------+
| #   12 of 12 lanes   3 jobs    22 waiting                most 13   Warden 0.11.7  _ [] X |
| 16                                                                                       |
| 12 - - - - - - - - - - - - - - - -+----------------------------+------------ budget - - -|
|     +--------+                    |############################|%%%%%%%%%%%%             |
|     |::::::::|                    |############################|############             |
|  0 =+========+====================+============================+============             |
| job                          lanes  done / waiting          running   ends in            |
| # J-8  demo:compile-race         1  [====]        4 / 0     591 s     ?                  |
| # J-11 demo:all                  5  [==    ]     13 / 20    367 s     ~4 min             |
| # J-13 web:test                  6  [      ]      0 / 2      99 s     ?                  |
+------------------------------------------------------------------------------------------+
```

- The lanes in use over time, stacked by job, against the budget.
- A line for each job: lanes, done and waiting, time running, expected end, what it waits
  for and who holds it.
- It is the view for "who has how much".

### 3c. The compact strip

```
+----------------------------------------+
| # 12/12               22 waiting  _  X |
| [8][11][11][11][11][11][13][13][13]... |
| ._.-=##########                        |
| J-8 1   J-11 5 (+20)   J-13 6 (+2)     |
+----------------------------------------+
```

- The lanes now, a cell each; a short history of the count; a line of counts.
- **Its titlebar is Lookout's own** (the owner, 2026-12-18), and so is every view's: the
  icon, which opens Windows' window menu; the view's top line, which in the strip is the lanes
  in use of the budget, a note when there is one, the units waiting, each with its tip;
  minimise, maximise in the larger views (restore while maximised), and close, 36 dots wide
  each, with Windows' glyphs, grey under the mouse and close red. The larger views' line
  moved there whole (`plot_begin` in `plot.c`), and Windows' title text went. The rest of the
  frame is Windows': the edges resize, the empty titlebar moves the window, a double click
  on it maximises a larger view. In `window.c`: `WM_NCCALCSIZE` gives the client area the
  titlebar's room, `WM_NCHITTEST` says what each part of it is, and a line of one dot stands
  for the frame's above, which Windows 10 draws at the sides and below only. A larger view's
  size is still given under Windows' titlebar, so its window keeps the size it had.
- **The top edge resizes as the bottom one does** (the owner, 2026-12-20): over the whole thickness
  of Windows' frame, 8 dots at 96 an inch, above the icon and the buttons too, with corners that
  reach as far (`titlebar_at` in `titlebar.c`). Measured at 144 an inch: 11 dots at either edge, and
  corners of 27.
- **Screen readers and voice access find the buttons:** Windows names them from the window's
  style, and `WM_GETTITLEBARINFOEX` says where they are. It has to return 1, as Windows does:
  with 0, UI Automation goes by a guess. The texts in the window are not said to them.
- **Under a High Contrast theme** the titlebar has that theme's colours, and a button under the mouse
  its highlight's; the views below keep Lookout's own. Not tried: it is a setting of the whole desktop.
- **Maximised, two dots are left free on an edge where a taskbar hides itself,** which would not come up
  over a window that covers the whole screen.
- **A window's place is kept with the DPI of its screen** (`dpi` in `lookout.ini`), and scaled only if
  that screen's is another when it is taken again. Not tried on two screens of different DPI.
- **The titlebar has Windows 10's colours** (the owner, 2026-12-18), which Windows says
  nowhere and were measured on this machine: black while active and `#2B2B2B` while not in the
  dark, white in the light; the accent colour while active when "Show accent colour on title
  bars" is on (DWM's `ColorPrevalence` and `AccentColor` in the registry), the texts and glyphs
  then in the ink that reads on it, and the line along the top in the accent too, as Windows
  draws its frame then. The strip below keeps its ground, `#191919` in the dark. `window.c`
  (`caption_theme`) works them out and hands them to the view, which lays the titlebar's band
  and its figures in them. Windows' immersive colours
  (`uxtheme.dll`'s unnamed exports) hold none for a titlebar, and are not used.
- A cell shows the last two digits of its job's number, `56` for J-856 and `05` for J-805, so that
  it reads in a narrow window (the owner, 2026-12-18). The line of counts keeps the whole id.
- Small enough to stay on top of every other window.

### 3d. Time

- **Decided: a view scrolls back past the two hours Warden holds in memory, into the
  store.** It asks Warden for the stretch it now shows (`monitor-api.md` section 4), and
  Warden reads the store on a thread that is not the dispatcher's.
- A view opens on the last ten minutes; the wheel or keys change the scale, from
  about a minute to two hours on screen; a key goes back to now; a view that is not at now
  says so plainly and does not move with the pushes.

### 3e. Switching

- A key and a menu entry for each view; the choice and the window's place are kept between
  runs. Decided, as a starting setting: the compact strip is stay-on-top by default, the
  other two are not, and the setting can be changed for each.
- **Decided: one window, one view at a time,** switched in place. The strip beside a larger
  view is had by starting Lookout twice; each is a monitor of its own to Warden.

## 4. What each view needs from Warden

| Shown | Views | Today | Where it is designed |
|---|---|---|---|
| Lanes in use, budget, peak, system load's count | all | in the state | |
| Jobs: lanes, running units, done, what they hold, what they wait for | all | in the state | |
| Services, a build's tokens | 3a, 3b | in the state | |
| Each change as it happens | all | built: the open watch | `monitor-api.md` 3, `spec/monitor.md` |
| The lanes in use over the time on screen, by job | 3b, 3c | built: `history` | `monitor-api.md` 4, `spec/monitor.md` 8 |
| Each unit's start and end over that time | 3a | the same | the same |
| The row a unit is drawn on | 3a | built: `rows` | `monitor-api.md` 5 |
| The units that wait, by name | 3a | built: a job's `units` | `monitor-api.md` 6 |
| A job's total of units | 3a, 3b | built | `monitor-api.md` 6 |
| A unit's expected time | 3a | built: `times` in a job's `units` | `history-store.md` 4, `spec/monitor.md` 4d |
| A job's expected end | 3a, 3b | the same: a job's `expected` | `history-store.md` 5, `spec/monitor.md` 4d |

## 5. The program

- **Decided:** C against the Win32 API and GDI, in this repository; built with CMake and
  ninja and MSVC 2026 (Visual Studio 18, whose ninja is 1.13.2). The name Lookout stands.
- No library but the system's; the source in `lookout/`; drawn into a memory
  bitmap and copied to the window, so that it does not flicker.
- It speaks to Warden over the named pipe, with overlapped reads, from its message loop or
  a thread. Warden's messages are JSON, so it needs a small JSON reader of its own.
- It starts no Warden (the owner, 2026-12-02: Warden is started "without a monitor"). With
  none listening it says so and tries again every few seconds.
- It runs at normal priority.
- **Decided: the executable is built on each machine and is not checked in.** The
  way: `bin\lookout.cmd` configures with CMake, builds with ninja into a folder that
  git ignores, builds again when the source is newer, and starts the result. It needs
  Visual Studio 18 on the machine. A project's submodule carries the source and never
  builds it.
- **Decided: its build is a job of PicoLanes,** a ninja build under Drover (`"tool": "ninja"`),
  which the script runs with `drover run`. It is the first build in this repository, and
  the first real ninja build inside a job that this repository can try things on
  (`mspdbsrv.md`, `ninja-build-flake.md`). With no Warden listening, the run starts one, as
  any run does.
- **Decided: the tests cover the reader and the layout; the painting is checked by eye.**
  Everything up to "which rectangle goes where, in what colour, with what text" is C with
  no window: reading Warden's messages, applying batches to the state, laying out the three
  views. A test executable runs that against recorded messages and compares the layout as
  text; it is built and run as units of the same job as the build. The GDI calls that
  paint a layout are kept thin. Warden's side, that a monitor's connection gets its
  batches, is tested in `python/tests` with a Warden of the test's own.
- **Not chosen:**
  - whether it is a notification-area program that starts at logon beside Warden.

## 6. Controls

`design-server.md` section 10 gives the window controls: pause and resume a job, change the
budget, drain, and end a Drover whose connection is gone. None is asked for now.

- **Decided: the first version has no controls.** It only shows.
- A control is an order to Warden from a window that anyone at the screen can click, and
  each needs its own rule (who may, and what a pause does to a job's wait limit). `pause`
  is not built in Warden at all.

## 7. The order of building

Built, all six steps: Drover's `units` and `drop`, Warden's numbered lanes, the open watch, the
past from memory with the expected times, Lookout, the store on disk. The account is in `git
log`.

- A Warden ignores a message it does not know. Drover sends `units` and `drop` only to a Warden
  whose `welcome` says it takes them, as it does for a build's first tokens.

## 8. Open

1. Whether the window also shows the machine's measured load beside the lanes. Warden would
   have to measure it, since Lookout measures nothing. Not proposed.
2. Whether Lookout is a notification-area program that starts at logon beside Warden (section 5).
3. Not tried: more jobs than have room; a raised budget (system load) outside the tests.

## 9. The window, as built

The three views are built. All three stand (the owner, 2026-12-10).

| In `lookout/` | What it is | Window |
|---|---|---|
| `json.c` | Reads JSON into a tree, and changes the tree | no |
| `state.c` | Applies an event to the state, as `monitor.py`, `apply`, does; the clocks | no |
| `session.c` | What is asked of Warden and what is done with each message, as `monitor.py`, `Monitor` | no |
| `trace.c` | The lanes in use over ten minutes: Warden's `history` answer, then its `lanes` events | no |
| `day.c` | The lanes in use over more than two hours, by project: Warden's `history` answers with `lanes` (section 11) | no |
| `past.c` | What held lanes: Warden's `history` answers with `units`, kept up by the events. Kept only while a larger view is shown, for two hours | no |
| `plot.c` | What the larger views share: the time on screen, its axis, the line above | no |
| `chart.c`, `lanes.c` | The stacked chart with the table of jobs; the lane strips with the queue | no |
| `causes.c` | What kept the machine busy while the brake was on: Warden's snapshot nearest to a moment, in lines | no |
| `picture.c`, `strip.c` | Rectangles and texts; the compact strip laid out as those | no |
| `titlebar.c` | Where the titlebar's parts are and what a point in it does | no |
| `pipe.c` | Warden's pipe, on a thread of its own | posts to it |
| `window.c` | The window: painting, tips, the menu, where it stands | yes |
| `tests/tests.c` | The tests of all that has no window, against `tests/messages.jsonl` | no |
| `tests/record.py` | Writes `tests/recorded.jsonl`: what a Warden of its own says while four toy jobs run | |
| `tests/expected.py` | Writes `tests/state.json`, what the Python monitor holds after those messages | |
| `tests/generate.py` | Writes `build/generated.jsonl`, a step of the job: 40 random watches made by `warden.watch.diff`, and the Python monitor's state after each of their 1,600 batches, which `tests.c` holds Lookout to | |
| `tests/pipes.c` | The tests of `pipe.c`, with a window only for messages and a pipe of their own: sizes about the reader's steps and of 5 MB, sending, a lost connection and the next, a stop | posts to it |
| `lookout_tests_asan` | `tests.c` again, built with the address sanitizer (`build.cmd test-asan`, a step of the job) | no |
| `lookout.job.json`, `build.cmd`, `CMakeLists.txt` | The build and the tests, a job of PicoLanes | |
| `icon.py`, `lookout.ico`, `lookout.rc` | The icon, the twelve lanes with seven taken: `icon.py` writes the `.ico`, a bitmap for each size to 64 px and a PNG of 256 px, each laid out to whole pixels; run it again after a change, since the build does not. `lookout.rc` also holds the version information: "Lookout", of "Lanes", at the release that `CMakeLists.txt` reads from `python/lanebase/__init__.py` | |
| `trial.py` | Starts a trial Lookout on a private desktop and takes its picture | |
| `start.py`, with `bin\lookout.cmd` | Builds if the source, or the release's home, is newer, and starts a copy of the result | |

**Cost and checks.** In 30 s on the machine's Warden with two jobs the compact strip used 0.05 s
of CPU time and 3 MB; the lane strips, with four jobs and 3,000 units waiting, used 0.6 to 0.9 s
in 20 s and 5 MB. The job builds it and passes the tests in 4 to 11 s. The tests' comparison with
the Python monitor's state fails when one name or one figure in `state.json` is changed. The
tests hold Lookout's record to Warden's own count, step by step, on the recording. A block's and
a service's lanes are said in the batch and not when they change, so their ends may be drawn up
to a quarter of a second late; an answer to a later question has them right. Incremental links
are off, after one LNK1235 ("corrupt or invalid COFF symbol table") that passed on a second
try.

**A trial Lookout never stands on the owner's desktop** (the owner, 2026-12-20: it "obscures my desktop and
stalls my work"). `python lookout\trial.py PICTURE.png --view 0`, `1` or `2` starts the built one on a private
desktop, as a job of Drover's that says `"desktop": true`, which the script starts itself, with settings of its own, takes its picture and ends it; `--pipe` names a
trial Warden. A script that asks more of the window imports `Trial` from there. What needs the owner's own
desktop, such as UI Automation from another desktop or a taskbar, is asked for first.

**A right click on a braked lane** (the owner, 2026-12-29) opens the menu with what kept the
machine busy at that moment on top: how many processors were, and each program with the job, the
service or the Claude session it was started from and the processors it used (`brake.md` section 9).
It works on what is dotted in the strip and the lanes view, and in any column of the chart where lanes
were held back, a past one too. Lookout asks Warden for the snapshot then (`spec/monitor.md` section
8e), and the menu waits for it a second at most; without one it says so.

**The keys:** 1, 2, 3 for the views; + and - (or the wheel, or up and down) for less and more
time; left and right (or Shift and the wheel, or drawing the plot along) to go back and
forth; Home for now; T for staying on top. All but the time keys are in the menu too.
`--light` and `--dark` choose the look whatever Windows says.

**Known limits:**

- The line for the budget is as it was, by the `levels` of the answers (section 10); under a
  Warden older than version 0.21 of the text, the one of now.
- With more than eight jobs at once, some share a colour; their numbers tell them apart.
- Two windows opened at different times may give a job different colours, since each goes by
  the jobs it has seen.

**The session's choices.** 8 to 10 do not show in the window. All stand (the owner,
2026-12-11):

1. An ordinary window with a title bar, in the taskbar, which can be made wider; not a bare
   strip without a frame.
2. **Replaced at the owner's word** (2026-12-10): jobs that run have colours of their own,
   eight of them. A new job has its number's colour, or the next that no job there has, and
   keeps it for good (`picture.c`, `colours_settle`). Those that ended before the window was open,
   or under an earlier Warden, cycle through all eight when the past is asked for (`choose_ended`),
   those that no running job has first: in the past colours come again, a running job's too. The
   number stands beside every colour.
3. A service's lanes and the past are grey. A lane of a block that nothing uses is a frame in
   the job's colour.
4. Light or dark as Windows' own setting for apps says.
5. The past on the strip is ten minutes in steps of five seconds, with a line at the budget.
6. The mouse over a lane, a job, the count or the past says more: the unit, how long it has
   run and is expected to, what the job waits for.
7. The keys, above, and a menu on the right button.
8. The settings are in `%LOCALAPPDATA%\Lanes\lookout.ini`.
9. What is started is a copy of the executable, so that an open Lookout does not stop a
   build. If a build or its tests do not pass, nothing is started.
10. The C state is held to the Python monitor's, by one set of messages written by hand; and the
    record to Warden's count, by messages recorded from a real Warden.

The strip's choices, 1 to 7, stand with it ("The strip stands and it looks great"), and those
of the larger views with them ("Excellent work, approved"):

11. A job that has ended keeps its colour (section 3): in grey, the past would not say whose
    it was.
12. The jobs are stacked by number, the oldest at the bottom, and services' lanes in grey on
    top; the table has the jobs there are now, and the mouse over the chart names them all.
13. A block is named as far as there is room: the job and the unit, then the unit, then the
    job's number. One whose unit failed begins with "fail:".
14. In the queue, the units that could start now are in the text's colour and those held back
    are fainter. Every job has its two lines, and the names share the room that is left.
15. At now the axis says how long ago; scrolled back it says the time of day.
16. Each view keeps its own place, and whether it stays on top and fills the screen.
17. The larger views ask Warden for the past only when they are shown, a quarter more than is
    on screen.

## 10. Going back into the history, Lookout's half

The larger views go back as far as Warden's history on disk does (`history-store.md`
section 8).

- **Page Up and Page Down** go to the same time a day before or after, and are in the menu.
  Drawing along, the wheel with Shift and the arrow keys go on past the two hours by
  themselves. The line above says the day, if it is not today.
- **A view that reaches further back than two hours has a stretch of its own**
  (`session_view`): what is on screen and a quarter more on each side. The next is asked for
  when the view leaves it, one question at a time, and the old one is shown until the new one
  has come whole. "asking Warden for this time" stands there meanwhile.
- **The last two hours are asked for with `earlier` too,** so a view shows what ran before
  Warden was started again.
- **A job is known by its Warden and its id together,** and an earlier Warden's job has a
  colour of its own, which it keeps while the window is connected. **One that ran on across a swap
  has one colour on both sides** (the owner, 2026-12-29): it is known by having the same number and
  name (`colours_earlier`). So may two unrelated jobs, if a new Warden numbers from J-1 again and
  both agree; they then share a colour. **A window that is open keeps the colours through the swap**
  (`colours_lost`; the review of 0.33.0, LK-1): a job that comes back has its own again unless a job
  that runs has it, and a new job leaves the colours of those not back yet to them.
- **A whole new state from the same Warden does not cost what is known** (`past_again`): only the
  time since the last batch is asked for. Warden sends a whole state to a monitor that fell
  behind, or when it is replaced by a newer one whose memory is empty.
- **A view opened later asks up to the last batch** (`past_begin`): the strip keeps no past, and
  the lanes view or the chart opened from it begins one. What is known is whole up to the last
  batch, not up to the state the watch began with, which can be hours old: before, everything
  between the two was never asked for, and showed only once a view went back far enough to have a
  stretch of its own (2026-12-17).
- What ran when a Warden was ended is marked "lost:", and where no Warden ran there is nothing.
- **Cost,** on a history made of two real hours (8,722 records) set down on nine days: ten minutes
  of the past came in 0.15 s, the two hours in 0.6 s, and Lookout held 6 MB.
- **A backstop** (`backstop.md`): lanes that a unit claims and leave idle are a crossed frame on
  the strip and hatched in the larger views, in the job's colour, as the owner asked. They bear
  no number, the tips say "kept idle", and in the chart they lie on top of the job's working
  lanes (the owner, 2026-12-11: they stand).
- **Views true to their time** (the owner, 2026-12-18: "1a", "2a as recommended", "3a
  please"; version 0.21 of the text, `spec/monitor.md` section 8a). The first part of a `units`
  answer has the budget's `levels` over its stretch and the `jobs`' own rows (`past.c`,
  `take_levels`, `take_rows`):
  - the budget's line in the lane strips and the chart follows the levels, with gaps where no
    Warden ran, and the lane strips have rows up to the highest budget on screen; the day
    view's scale goes by the day's own budget;
  - a chart whose right edge is before now has, in place of today's table, the jobs of the time
    on screen added up (`add_jobs`, `lay_past_jobs`): lane-time, its share of the lanes there
    were, the most lanes, units ended and failed, came, went, label;
  - the queue is the one of now: before now it is headed "Waiting now" and drawn fainter.
- **Known limits:** under an older Warden the budget's line is the one of now. The queue is
  always the one of now, since the history keeps no queue. A unit that ran at the end of such a
  stretch is drawn as running until the stretch is asked for anew.

**The session's choices.** They stand as they are here (the owner, 2026-12-11: "They stand").

18. Page Up and Page Down go a day back and on, to the same time.
19. A far stretch is asked for with a quarter of a view more on each side, and the old one is
    shown until the new one has come.
20. What ran when its Warden was ended is marked "lost:" in the block and said in the tip.
21. **Changed by the owner (2026-12-11).** At most two hours were on screen at once. The stacked chart
    now goes on to a whole day (section 11).

## 11. A whole day, by project

The owner's, 2026-12-11 ("Add a day view"), against the recommendation to wait. Since release
0.17.3.

- **The stacked chart goes past two hours, up to a day** (`day.c`; `chart.c`, its second part). More
  time by the wheel or the keys stops at two hours once, and then goes on. **D** shows the whole
  day at once from any view, and again ten minutes; it is in the menu. Page Up and Page Down go a
  day back and on, as before. The lane strips stay at two hours.
- **Past two hours it shows projects and not jobs:** a day holds hundreds of jobs, most of them
  less than a pixel wide. A project is what stands before the colon in a job's name. Under the
  plot stands a table in place of the jobs': each project's lane-hours, what part that is of the
  lanes there were to share, its jobs; and a last line for all, which says how full the time was.
- **Warden adds it up:** Lookout asks for `lanes` in about a thousand steps, with a quarter more on
  each side, and at now again when there is a step more. Warden reads the records one after
  another (`store.py`, `held`; `server.py`, `_earlier_lanes`), so that a day with more than 50,000
  is no longer refused: 30,000 took 0.2 s, 300,000 took 1.5 s, on a thread of its own.
- **The line for the lanes is as it was then,** with system load's 18 and with gaps where no Warden
  ran, as in the views up to two hours; its scale goes by the day's budget too.
- **Cost,** on a trial Warden with 78 hours made of the real history (357,516 records): under
  0.1 s of CPU time and 5 MB.

**The session's choices stand** (the owner, 2026-12-11, having seen it: "It stands"):

22. By project past two hours, and the table of projects in place of the jobs'.
23. D, and the stop at two hours on the way.
24. The axis says the time of day there, at now too.
25. A project keeps the colour it first had for as long as the window is open; with more than eight
    they come again. The colours are the jobs' eight, and have nothing to do with a job's.
26. A backstop's lanes count as the project's and are not hatched: a `lanes` answer does not tell
    them apart.
27. No thin line between two projects, which the jobs' chart has: at this scale it was specks.
