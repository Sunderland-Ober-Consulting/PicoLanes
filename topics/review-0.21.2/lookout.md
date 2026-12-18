# Lookout: critical review at ae3e500 (lens Lookout, prefix LK)

Read only. Nothing was built or run, and no pipe was opened. Every finding is from reading the code at ae3e500.
`git log -p -5 -- lookout` (the titlebar, icon and version commits) was read diff by diff, and the rest of
`lookout/*.c` whole.

## 1. Verdict

The C is still sound. Since the 0.17.2 review the reader, the pipe, the state, the past, the trace and the day
have gained no memory fault that I could find. Every length is bounded, the nesting is capped, and pointers are
not held across a state replacement. The pipe thread has bounded queues and handles that are closed on every
path. LO-2, LO-3, LO-7 and LO-9 are mended as described. The new titlebar follows the established pattern
(Windows Terminal's): `WM_NCCALCSIZE` takes the caption, `WM_NCHITTEST` maps it, and the buttons are client
area painted by Lookout. That pattern brings the usual edge cases of a custom frame, and none of them is handled:

- a maximised view with an auto-hide taskbar;
- a top resize band half as thick as the other edges;
- buttons that UI Automation and High Contrast do not see.

Restoring the window onto a monitor whose DPI differs from the primary one may grow the window at each launch.
`bin\lookout.cmd --pipe` builds on the machine's Warden, not on the trial one. The tests cover the reader's
grammar but not truncation, the number limit, overflow to infinity or invalid UTF-8. The titlebar logic lives in
`window.c`, where nothing tests it. None of this is critical. The biggest real risks are the two DPI and taskbar
items, and only on setups this machine may not have.

## 2. Findings

### LK-1 minor: a maximised larger view with an auto-hidden taskbar covers the monitor, and the taskbar may not come up
- **Where:** `lookout/window.c:864-875` (`WM_NCCALCSIZE`).
- **Scenario:** Taskbar set to "automatically hide". Open view 2 or 3 and maximise it (button, double click or
  snap). With an auto-hidden taskbar the work area is the whole monitor. `DefWindowProc` gives the maximised
  client the work area less the caption, and the code then moves `top` back up by frame plus padded border. The
  client area is therefore exactly the monitor rectangle. The shell takes a window whose client fills the monitor
  for a full-screen one, and does not reveal the hidden taskbar when the mouse touches the edge. A standard
  window always keeps its caption outside the client area. Windows Terminal handles this
  (`NonClientIslandWindow::_OnNcCalcSize`): with `SHAppBarMessage(ABM_GETSTATE)` reporting `ABS_AUTOHIDE`, it
  leaves 2 px free on the taskbar's edge (`ABM_GETAUTOHIDEBAREX` per edge).
- **Confidence:** suspected. The pattern is known, and I traced the code to it.
  - **To settle:** turn on auto-hide, maximise view 2, move the mouse to the taskbar's edge.
- **Mend:** in the zoomed branch, when an auto-hide bar sits on an edge of this monitor, take 1 to 2 px off the
  client area on that edge.
- **Test:** none possible in `tests.c`. A manual check, or move the arithmetic into a pure function in the core
  (see LK-6).

### LK-2 minor: a placement restored onto a monitor of another DPI may be scaled again at each launch
- **Where:**
  - `lookout/window.c:1020-1025`: created at `CW_USEDEFAULT` at `GetDpiForSystem()`, then `take_place`;
  - `:187-208`: `SetWindowPlacement` with the saved physical rectangle;
  - `:906-915`: `WM_DPICHANGED` applies the suggested rectangle;
  - `:141-154`: `keep_place` saves it.
- **Scenario:** Primary monitor at 100 %, the strip kept on a second one at 150 %. `lookout.ini` holds the
  physical rectangle measured at 144 dpi, say 600 × 160.
  1. At start the window is created on the primary monitor at 96 dpi.
  2. `SetWindowPlacement` moves it to the second monitor, which sends `WM_DPICHANGED` (96 → 144) with a
     suggested rectangle scaled by 1.5, 900 × 240.
  3. The handler applies it unconditionally, and at exit `keep_place` saves 900 × 240.
  4. The next launch makes it 1350 × 360, and so on. Each view keeps its own section, so each view grows on its
     own.

  Whether a hidden window gets `WM_DPICHANGED` from `SetWindowPlacement` (the window is created without
  `WS_VISIBLE`) is the open point. Several applications have had this bug.
- **Confidence:** suspected.
  - **To settle:** with mixed DPI, put a view on the non-primary monitor, close and reopen Lookout three times,
    and compare `right-left` in `lookout.ini`.
- **Status:** this code predates the titlebar. The 0.17.2 review lists "DPI change live" as not looked at.
- **Mend:** create the window at the saved rectangle, so that it is born on its monitor. Or set a flag around
  `SetWindowPlacement` and, while it is set, keep the size from the placement rather than the suggested one in
  `WM_DPICHANGED`. Save `GetDpiForWindow` beside the rectangle and scale by it once.

### LK-3 minor: the top resize band is half as thick as Windows' other edges
- **Where:** `lookout/window.c:487-491` (`caption_hit`).
- **Scenario:** The top band uses `SM_CYSIZEFRAME` only: 4 px at 96 dpi. The sides and bottom that
  `DefWindowProc` hit-tests use frame plus `SM_CXPADDEDBORDER`: 8 px on Windows 10. Resizing the strip, or a
  larger view, from the top edge is therefore noticeably harder than from the bottom.
  - The corner test `at.x < edge` is in client coordinates, so it lies inside the side frame's own corner and
    adds only a few pixels.
  - Windows Terminal uses frame plus padded border for the top.
- **Confidence:** confirmed by reading.
- **Mend:** `edge = GetSystemMetricsForDpi(SM_CYSIZEFRAME) + GetSystemMetricsForDpi(SM_CXPADDEDBORDER)`.
- **Test:** with the hit-test made pure (LK-6), a test that the top band's height equals the side frame's
  thickness.

### LK-4 design: the titlebar's buttons are invisible to UI Automation, and the titlebar ignores High Contrast
- **Where:** `lookout/window.c:447-498`, `252-264`.
- **Scenario:**
  - **UI Automation:** the buttons are painted client pixels and the hit-test returns `HTCLIENT` for them.
    Narrator, Inspect and voice access find no Minimise, Maximise or Close in the window. Before dc4de57,
    Windows' own caption exposed them. Alt+Space and Alt+F4 still work, so keyboard users are not locked out.
  - **High Contrast:** with a High Contrast theme the caption keeps the measured Windows 10 colours, black, white
    or the accent, rather than `GetSysColor(COLOR_ACTIVECAPTION / COLOR_CAPTIONTEXT)`.
- **Decision:** the owner decided the look ("Windows' look, narrower", "Theme plus accent"). This is not an
  argument against the look, only a gap beside it.
- **Confidence:** confirmed by reading. That UIA sees nothing follows from there being no provider and no
  `HTMINBUTTON`/`HTMAXBUTTON`/`HTCLOSE`.
- **Mend:**
  - Cheapest: under `SPI_GETHIGHCONTRAST`, take the system colours.
  - For UIA, a small `IRawElementProviderFragment` for the three buttons, or say in `topics/lookout.md` that the
    titlebar is not accessible.

### LK-5 minor: `bin\lookout.cmd --pipe NAME` builds Lookout on the machine's Warden, with this checkout's Drover
- **Where:** `lookout/start.py:37-40`. `--pipe` goes only to the executable (`:60`), and `WARDEN_PIPE` is not
  set.
- **Scenario:** a session works on Lookout and, following `topics/lookout.md` section 9, points it at a trial
  Warden: `bin\lookout.cmd --pipe \\.\pipe\trial`. The Lookout source is newer than `build\passed`, which is
  always the case while work is in hand. `start.py` then runs `python -m drover run lookout.job.json` with the
  checkout's `PYTHONPATH` and no `WARDEN_PIPE`. Drover goes to the usual pipe:
  - `drover/run.py:2234` sets `replace = warden is None and not WARDEN_PIPE`, so it may replace an idle older
    Warden;
  - the checkout's uncommitted Drover runs a job under the machine's Warden.

  With a release installed, the Warden it starts or replaces with is the newest installed one, not the
  checkout's, which takes the sting out. It still goes against the spirit of CLAUDE.md's "never `drover run`
  from this checkout on the usual pipe with work in hand", and the flag reads as if it covered the build. A
  lanebase version bump also counts as newer source (`newest_source`), so the first Lookout start after each
  release triggers the build too.
- **Confidence:** confirmed by reading. I traced `start.py`, `bin\lookout.cmd` and `lanebase.pipe_name`.
- **Mend:** when `--pipe` is given, pass it to the build as `WARDEN_PIPE` in the child's environment. Or refuse
  to build with `--pipe` and ask for a build first.
- **Test:** a test of `start.py` that mocks `subprocess.run` and checks the environment.

### LK-6 minor: the tests do not reach the reader's limits, nor any of the titlebar
- **Where:** `lookout/tests/tests.c:52-90` and `416-444` / `736-745` (the head and caption tests). All of
  `window.c`.
- **What is covered:** the grammar (19 bad forms), escapes, half pairs, `\u0000`, a 200-deep nesting, and the
  head/caption layout as boxes and colours. ASan runs over the recorded and generated watches.
- **What is not:**
  - (a) Truncation: no test feeds every prefix of a recorded message. This is the cheapest fuzz there is, and
    the riskiest input shape for a pipe reader.
  - (b) The 63-character number limit at 63, 64 and 65.
  - (c) `1e999`, which `strtod` reads as +inf and the reader accepts (`json.c:257`). LO-1's mend keeps non-finite
    numbers off the wire, but the reader would take one, and downstream `(int)` casts of it, such as
    `past.c:145,459` and `trace.c` `step_of`, are undefined behaviour.
  - (d) Nesting at exactly `DEEPEST` and one past it.
  - (e) Invalid UTF-8 bytes, which pass through to `MultiByteToWideChar`.
  - (f) Duplicate keys, where the first is found and `json_put` replaces only the first.
- **The titlebar:** `caption_hit`, `button_at`, `button_rect` and `head_box`, and the `WM_NCCALCSIZE`
  arithmetic, are pure given width, dpi and zoomed. They sit in `window.c`, which no test links. The 0.17.2
  reviewer's mutation fuzz (`topics/review-0.17.2/probe.c`) was not adopted into the job.
- **Confidence:** confirmed by reading.
- **Mend:**
  - a prefix loop over `messages.jsonl` under ASan, about 10 lines;
  - the cases (b) to (f);
  - optionally, refuse non-finite numbers in `number()` (`isfinite`);
  - move the hit-test and the caption geometry into a `caption.c` of the core, with tests: the buttons at 96 and
    144 dpi, the strip's two buttons and the views' three, the top band when zoomed or not.

### LK-7 minor: a large job number makes Lookout allocate up to 2 GB, or abort
- **Where:** `lookout/picture.c:117-126` (`give`) and `83-87` (`job_number`, `atoi`).
- **Scenario:** the `given` table is indexed by job number and grows to `n + 64` bytes.
  - An id `J-2000000000` asks for a 2 GB `realloc`.
  - `J-99999999999` makes `atoi` give `INT_MAX` on MSVC. `n + 64` then overflows `int`, `(size_t)(room - c->room)`
    is huge, and `memset` follows a failed or huge allocation. In practice `json_room` aborts first, with
    "Lookout has run out of memory".

  Warden numbers from J-1 per run and is the only legitimate writer, so this needs a hostile pipe server or a
  future id scheme. It is noted because the window treats the pipe as its only input and otherwise survives any
  input.
- **Confidence:** confirmed by reading.
- **Mend:** keep colours in a small map keyed by number, or cap `n` (for example, above 1e6 use
  `(n - 1) % SERIES` without storing).
- **Test:** `colours_settle` on a state with `J-2147483647`.

### Nits, no finding
- `window.c:302`: `measure` widens into 128 wide characters, but `lanes.c:44-61` measures texts of up to 159
  bytes. `MultiByteToWideChar` then fails, and the width is that of a cut or unspecified buffer. It is
  NUL-ended at `[127]`, so this is memory-safe. Its only effect is which label form is chosen.
- `json.c:328`: a backslash as the last byte moves `close` to `end + 1`. That forms a pointer past
  one-past-the-end, never dereferenced.
- `window.c:964`: a right click on the titlebar gives Lookout's own menu, not Windows' window menu. This was
  already so for the larger views before the titlebar. Only the icon gives the window menu, as decided.

## 3. Looked at and found sound
- **`json.c`:**
  - every read is bounds-checked against `end`;
  - the string buffer bound holds (an escape never outputs more than its input);
  - surrogate pairing and the U+FFFD substitutions are right;
  - control characters are refused;
  - nesting is capped at 64, so the recursion in `json_free` and `json_same` is bounded;
  - trailing garbage is refused;
  - failure paths free all they made.
- **`pipe.c`:**
  - message-mode reassembly via `ERROR_MORE_DATA`, synchronous and pending;
  - buffer growth capped at 512 MB, after which the connection drops;
  - writes only on the current connection, at most 8 queued, with a 5 s write limit, and the cancel is always
    followed by `GetOverlappedResult(TRUE)`;
  - stop is observed in every wait;
  - handles and events closed on all paths;
  - queued messages carry the connection number, so the order OPENED, MESSAGE, LOST is kept per connection;
  - a failed `PostMessage` drops the connection rather than leaking.

  No hang of the UI thread on `pipe_stop`: the thread never blocks without `stop` in its wait set.
- **`session.c`:**
  - LO-2: re-ask after `SESSION_ANSWER`, and "could not be read" is shown.
  - LO-3: refusals held with a span and retried after 30 s or in a view under 3/4 of the span.
  - LO-4: ping every 5 s and the "no word for N s" note.
  - LO-9: no refusal loop under `once`.
  - Version fallback through `speaks` works for a newer Warden: it asks 0.21, and on a refusal walks down the
    list.
  - Seq gaps re-ask the whole state.
  - Batches from before a re-ask are ignored while `!live`.
- **`state.c`:** every list and member is type-checked before use, and non-objects in events are skipped. Its
  rules match `monitor.py` (`gone` on a job is presence, on a service truth, as in Python). The `say` buffer
  stays inside `room`.
- **`past.c`:**
  - the hash table stays at most half full, and is rebuilt after drops;
  - no `held *` is kept across an `add`;
  - `past_move` hands over ownership cleanly;
  - `past_drop_old` limits the near past to 2 h 1 min.
- **`trace.c`:** the steps loop is bounded at 120. **`day.c`:** steps are capped at 100,000, and the series fit
  the room allocated.
- **GDI per paint:** bitmap, DC, pens and the hatch pen are all deleted. `RestoreDC` deselects the fonts and
  glyphs. `make_fonts` selects the stock font into the measuring DC before deleting, and reloads the icon at
  the new DPI.
- **The titlebar's basics:**
  - `WM_NCCALCSIZE` keeps the side and bottom frames, and the zoomed offset is frame plus padded border at the
    window's DPI;
  - `SWP_FRAMECHANGED` is sent after a style change;
  - minimum sizes are consistent with the client area that takes in the caption;
  - a button acts on release over itself, and capture loss resets it;
  - `WM_MOUSELEAVE` clears the hover state when the mouse moves into `HTCAPTION`;
  - `HTSYSMENU` gives Windows' menu with the right items greyed, and double click on the icon does not close;
  - Alt+Space and Alt+F4 still work;
  - `WM_DPICHANGED` updates the DPI before the `SetWindowPos` that triggers `WM_NCCALCSIZE`;
  - the theme and accent are re-read on `WM_SETTINGCHANGE` and `WM_DWMCOLORIZATIONCOLORCHANGED`, and
    `WM_ACTIVATE` repaints for active and inactive.
- **Threads:** the session, picture and settings are touched only on the UI thread. `pipe_send` takes the lock.
- **Warden absent, restarting or hung:** a retry every 2 s; `session_lost` clears every derived store, including
  colours, past and day; a hung writer is cut after 5 s.
- **`start.py`:** the copy-then-run scheme, and pruning old copies that are in use.
