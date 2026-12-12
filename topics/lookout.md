# Lookout, the monitoring window

**All six steps of section 7 are built, in releases 0.11.8 to 0.15.0; the window is step 5
(section 9), and its going back into the history on disk is step 6 (section 10).** This file is the design as the owner
decided it on 2026-12-09: by answers to single questions, marked "decided", and for the
rest by letting the session's proposals stand ("They stand"). What is open is in section 8. Its two companions are `monitor-api.md` (what Warden
says to a monitor) and `history-store.md` (what Warden keeps, and the expected times).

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
| Lookout   12 of 12 lanes   3 jobs   peak 13   Warden 0.11.7                              |
+--------------------------------------------------------------+---------------------------+
|  1 [J-8 diag-load.......][J-8 diag-load-laa-win64...........]| Waiting: 22 units         |
|  2 [old][old]      [J-11 ca-a][J-11 ca-crypt32-gcc..........]| # J-11 wsl-project:all    |
|  3 [old..]         [J-11 ca-b...][J-11 ca-k32text-clang.....]|   20 waiting, 13 done     |
|  ...                                                         |   next: ca-afd-gcc  ~40 s |
|  7 [old]           [J-11 ca-c....][J-13 vitest..............]|   ends in ~4 min          |
|  ...                                                         | # J-13 vitest-project:test         |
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
- Lookout shows what Warden granted, not what the processors do. Work that left its job
  (in WSL, or through the `python` launcher's breakaway) is not in the picture.
- It is the view for "what ran where, and what is next".

### 3b. Stacked occupancy and job table

```
+------------------------------------------------------------------------------------------+
| Lookout   12 of 12 lanes   22 waiting                                                    |
| 16                                                                                       |
| 12 - - - - - - - - - - - - - - - -+----------------------------+------------ budget - - -|
|     +--------+                    |############################|%%%%%%%%%%%%             |
|     |::::::::|                    |############################|############             |
|  0 =+========+====================+============================+============             |
| job                          lanes  done / waiting          running   ends in            |
| # J-8  wsl-project:compile-race  1  [====]        4 / 0     591 s     ?                  |
| # J-11 wsl-project:all           5  [==    ]     13 / 20    367 s     ~4 min             |
| # J-13 vitest-project:test                6  [      ]      0 / 2      99 s     ?                  |
+------------------------------------------------------------------------------------------+
```

- The lanes in use over time, stacked by job, against the budget.
- A line for each job: lanes, done and waiting, time running, expected end, what it waits
  for and who holds it.
- It is the view for "who has how much".

### 3c. The compact strip

```
+----------------------------------------+
| 12/12                       22 waiting |
| [8][11][11][11][11][11][13][13][13]... |
| ._.-=##########                        |
| J-8 1   J-11 5 (+20)   J-13 6 (+2)     |
+----------------------------------------+
```

- The lanes now, a cell each; a short history of the count; a line of counts.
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
| Each change as it happens | all | built, release 0.12.0: the open watch | `monitor-api.md` 3, `spec/monitor.md` |
| The lanes in use over the time on screen, by job | 3b, 3c | built, release 0.13.0: `history`, for two hours back | `monitor-api.md` 4, `spec/monitor.md` 8 |
| Each unit's start and end over that time | 3a | the same | the same |
| The row a unit is drawn on | 3a | built, release 0.11.9: `rows` | `monitor-api.md` 5 |
| The units that wait, by name | 3a | built, release 0.11.8: a job's `units` | `monitor-api.md` 6 |
| A job's total of units | 3a, 3b | built, release 0.11.8 | `monitor-api.md` 6 |
| A unit's expected time | 3a | built, release 0.14.0: `times` in a job's `units` | `history-store.md` 4, `spec/monitor.md` 4d |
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
- It runs at normal priority (`cdr-platform.md`).
- **Decided: the executable is built on each machine and is not checked in.** The
  way: `bin\lookout.cmd` configures with CMake, builds with ninja into a folder that
  git ignores, builds again when the source is newer, and starts the result. It needs
  Visual Studio 18 on the machine. A project's submodule carries the source and never
  builds it.
- **Decided: its build is a job of Lanes,** a ninja build under Drover (`"tool": "ninja"`),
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

Decided by the owner (2026-12-09, "The order stands"). No step is begun without the
owner's word, and each is a release the owner names.

1. **Drover says more, and Warden holds it.** `processes` in `hello`, `units`, `drop`, CPU
   time in `done`; Warden works out a job's total and its waiting units, and `drover
   status` shows them. The size of a big job's list is measured here. Release 0.11.x.
   **Built, release 0.11.8** (`monitor-api.md` section 6e).
2. **Warden numbers the lanes.** Rows at each `go`, in the state; in `server.py`, outside
   `dispatch.py`. Release 0.11.x. **Built, release 0.11.9** (`monitor-api.md` section 5).
3. **The open watch.** Batched events; `drover status --watch` is the first monitor;
   `spec/monitor.md` is written, version 0.12. A monitor's cost to dispatch is measured
   here. **Built, release 0.12.0** (`monitor-api.md` section 3).
4. **The past, from memory.** Warden's two hours and the `history` request; a unit's
   expected time and a job's expected end, from what ran since Warden started. In two
   releases (the owner, 2026-12-09): **the two hours and the request are built, release 0.13.0** (`monitor-api.md` section 4a); **the expected times are built, release 0.14.0** (`monitor-api.md` section 9).
5. **Lookout.** Its build as a job of Lanes; the reader, the state and the layout with
   their tests; then the compact strip, the stacked chart, the lane strips. **Built, release
   0.14.2** (section 9).
6. **The store on disk.** SQLite, its writer, 30 days, `history` past the two hours, and
   Lookout's scrolling back. **Built, release 0.15.0** (section 10; `history-store.md` section
   8).

- Steps 1, 2, 3, 4 and 6 change Warden, so each reaches the machine by a restart at the
  owner's word. The work is done on Wardens with pipes of their own.
- A Warden ignores a message it does not know (checked before step 1). Drover still sends
  `units` and `drop` only to a Warden whose `welcome` says it takes them, as it does for a
  build's first tokens.
- Step 5 is C written against a spec that exists by then, and may be another session's.

## 8. Open

1. Whether a job that has ended is drawn in grey or keeps its colour (section 3). Built: it
   keeps it (section 9, choice 11).
2. Whether the window also shows the machine's measured load beside the lanes. Warden
   would have to measure it, since Lookout measures nothing. Not proposed.

## 9. Step 5, as built

Begun at the owner's word (2026-12-10); release 0.14.2. The three views are built. All three stand
(the owner, the same day).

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
| `picture.c`, `strip.c` | Rectangles and texts; the compact strip laid out as those | no |
| `pipe.c` | Warden's pipe, on a thread of its own | posts to it |
| `window.c` | The window: painting, tips, the menu, where it stands | yes |
| `tests/tests.c` | The tests of all that has no window, against `tests/messages.jsonl` | no |
| `tests/record.py` | Writes `tests/recorded.jsonl`: what a Warden of its own says while four toy jobs run | |
| `tests/expected.py` | Writes `tests/state.json`, what the Python monitor holds after those messages | |
| `tests/generate.py` | Writes `build/generated.jsonl`, a step of the job: 40 random watches made by `warden.watch.diff`, and the Python monitor's state after each of their 1,600 batches, which `tests.c` holds Lookout to | |
| `tests/pipes.c` | The tests of `pipe.c`, with a window only for messages and a pipe of their own: sizes about the reader's steps and of 5 MB, sending, a lost connection and the next, a stop | posts to it |
| `lookout_tests_asan` | `tests.c` again, built with the address sanitizer (`build.cmd test-asan`, a step of the job) | no |
| `lookout.job.json`, `build.cmd`, `CMakeLists.txt` | The build and the tests, a job of Lanes | |
| `start.py`, with `bin\lookout.cmd` | Builds if the source is newer, and starts a copy of the result | |

**Seen (2026-12-10).** The job builds it and passes the tests in 4 to 11 s. The tests' comparison
with the Python monitor's state fails when one name or one figure in `state.json` is changed.

- On a trial Warden of four lanes with two toy jobs, and on the machine's with two jobs of
  wsl-project (1,782 units waiting), the strip had the lanes, the jobs and the counts that
  `drover status` gave at about that moment.
- A window opened late had its past from Warden at once. One open before its Warden, and
  while it stopped and another came, said "No Warden is listening" and found the new one.
- At its least width, and drawn out to twice its width, all fitted (at 144 dots an inch).
- In 30 s on the machine's Warden with those jobs it used 0.05 s of CPU time and 3 MB.
- **The larger views** were seen on the machine's Warden with four jobs of two projects and
  3,000 units waiting: ten minutes and two hours on screen, scrolled back, light and dark.
  In 20 s the lane strips used 0.6 to 0.9 s of CPU time (a thirtieth of one processor or
  so), and 5 MB.
- **The tests hold Lookout's record to Warden's own count,** step by step, on the recording.
  A block's and a service's lanes are said in the batch and not when they change, so their
  ends may be drawn up to a quarter of a second late; an answer to a later question has them
  right.
- One link failed once with "corrupt or invalid COFF symbol table" (LNK1235), and passed on
  the same library when tried again. It was an incremental link; those are now off. That
  this was the cause is a guess.
- The owner tried the wheel, the drawing along and a change of the screen's scale, and they
  stand.

**To see a view without the owner's window and settings:** copy `lookout.exe` elsewhere, start it
with `--pipe` of a trial Warden and with `LOCALAPPDATA` set to a folder whose `Lanes\lookout.ini` says
`[window]` and `view=0`, `1` or `2`; take its picture with `PrintWindow` (flag 2), and end it by its
pid.

**Not tried:** more jobs than have room; a raised budget (system load) outside the tests.

**The keys:** 1, 2, 3 for the views; + and - (or the wheel, or up and down) for less and more
time; left and right (or Shift and the wheel, or drawing the plot along) to go back and
forth; Home for now; T for staying on top. All but the time keys are in the menu too.
`--light` and `--dark` choose the look whatever Windows says.

**Known limits:**

- The line for the budget is the one of now, over the whole of the time on screen.
- With more than eight jobs at once, some share a colour; their numbers tell them apart.
- Two windows opened at different times may give a job different colours, since each goes by
  the jobs it has seen.

**The session's choices.** 8 to 10 do not show in the window; they stand too (the owner,
2026-12-11):

1. An ordinary window with a title bar, in the taskbar, which can be made wider; not a bare
   strip without a frame.
2. **Replaced at the owner's word** (2026-12-10): jobs that run have colours of their own,
   eight of them. A new job has its number's colour, or the next that no job there has, and
   keeps it for good (`picture.c`, `colours_settle`). One that ended before the window was open
   is given one in the same way when the past is asked for (`colours_give`), but may share it
   with others that have ended: in the past colours come again. The number stands beside every colour.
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

11. A job that has ended keeps its colour (section 8, 1): in grey, the past would not say whose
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

## 10. Step 6, Lookout's half, as built

Begun at the owner's word (2026-12-10, "Let's begin step 6, the history store"); release
0.15.0. The larger views go back as far as Warden's history on disk does (`history-store.md`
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
  colour of its own, which it keeps while the window is connected.
- **A whole new state from the same Warden does not cost what is known** (`past_again`): only the
  time since the last batch is asked for. Until then, and in release 0.14.2, the larger views
  were empty for a moment whenever Warden sent one, as it does to a monitor that fell behind.
  Tried on a Warden made to send 70 of them, one for each batch: nothing was lost. How often it
  happens on the machine is not known.
  Seen by the owner ("the running lookout seems to periodically lose the data"); that time the
  Warden had also been replaced by a newer one, whose memory was empty.
- What ran when a Warden was ended is marked "lost:", and where no Warden ran there is nothing.
- **Seen,** on a history made of two real hours (8,722 records) set down on nine days: ten
  minutes of the past came in 0.15 s, the two hours in 0.6 s, and Lookout held 6 MB.
- **A backstop** (release 0.16.0; `backstop.md`): lanes that a unit claims and
  leaves idle are a crossed frame on the strip and hatched in the larger views, in the job's
  colour, as the owner asked. The session's own, which stand (the owner, 2026-12-11): they bear no number, the tips say "kept idle",
  and in the chart they lie on top of the job's working lanes.
- **Known limits:** the budget's line is the one of now, also days back. The table of jobs and
  the queue are always those of now. A unit that ran at the end of such a stretch is drawn as
  running until the stretch is asked for anew.

**The session's choices.** They stand as they are here (the owner, 2026-12-11: "They stand").

18. Page Up and Page Down go a day back and on, to the same time.
19. A far stretch is asked for with a quarter of a view more on each side, and the old one is
    shown until the new one has come.
20. What ran when its Warden was ended is marked "lost:" in the block and said in the tip.
21. **Changed by the owner (2026-12-11).** At most two hours were on screen at once. The stacked chart
    now goes on to a whole day (section 11).

## 11. A whole day, by project

The owner's, 2026-12-11 ("Add a day view"), against the recommendation to wait. Release 0.17.3.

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
  ran. (In the views up to two hours it is still the one of now.)
- **Seen** on a trial Warden with 78 hours made of the real history (357,516 records): a day, a day
  further back, seven hours, the least size, light and dark. It used under 0.1 s of CPU time and
  5 MB.

**The session's choices stand** (the owner, 2026-12-11, having seen it: "It stands"):

22. By project past two hours, and the table of projects in place of the jobs'.
23. D, and the stop at two hours on the way.
24. The axis says the time of day there, at now too.
25. A project keeps the colour it first had for as long as the window is open; with more than eight
    they come again. The colours are the jobs' eight, and have nothing to do with a job's.
26. A backstop's lanes count as the project's and are not hatched: a `lanes` answer does not tell
    them apart.
27. No thin line between two projects, which the jobs' chart has: at this scale it was specks.
