# Lookout, the monitoring window

**Of this, steps 1 to 3 of section 7 are built, in releases 0.11.8, 0.11.9 and 0.12.0; no window exists.** This file is the design as the owner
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
| The row a unit is drawn on | 3a | no: Warden counts lanes and does not number them | `monitor-api.md` 5 |
| The units that wait, by name | 3a | no: a count, and only of the units on offer | `monitor-api.md` 6 |
| A job's total of units | 3a, 3b | no: `total` is always `null` | `monitor-api.md` 6 |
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
   their tests; then the compact strip, the stacked chart, the lane strips.
6. **The store on disk.** SQLite, its writer, 30 days, `history` past the two hours, and
   Lookout's scrolling back.

- Steps 1, 2, 3, 4 and 6 change Warden, so each reaches the machine by a restart at the
  owner's word. The work is done on Wardens with pipes of their own.
- A Warden ignores a message it does not know (checked before step 1). Drover still sends
  `units` and `drop` only to a Warden whose `welcome` says it takes them, as it does for a
  build's first tokens.
- Step 5 is C written against a spec that exists by then, and may be another session's.

## 8. Open

1. Whether a job that has ended is drawn in grey or keeps its colour (section 3).
2. Whether the window also shows the machine's measured load beside the lanes. Warden
   would have to measure it, since Lookout measures nothing. Not proposed.
