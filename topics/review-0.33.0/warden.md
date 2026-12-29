# Review of the changes to Warden, lanebase and the simulator, `spec-0.29.0` to `e09f020`

Reviewer WK. Read: the whole diff of `python/warden`, `python/lanebase` and `sim`, with the code around
it. Nothing was run but one probe of pure functions, `<checkout>/topics/review-0.33.0/probes/WK/probe.py`.

## 1. Verdict

The changes are sound where it matters most. I found nothing that gives a wrong grant, loses a job,
deadlocks, or ends Warden. The snapshots are kept off the loop, their thread cannot end Warden, and the
rules for a reused pid hold. The mends of the swap (WK-1, WK-2 and WK-6 of the last review) are right as built.

The weak part is `goodbye.py`. Its reading of the log says nothing in the cases most likely on this
machine: a Warden up for more than about two days is outside the part of the log it reads (WK-1), and an
end that was only announced or tried counts as an end (WK-2). Its window also takes messages that are no
logoff (WK-3). All of that costs a record, never a job.

The rest is small: one request that can fail just after a reload (WK-4), a `since` that claims more than the
`causes` answer has (WK-5), two faults on Linux (WK-6, WK-7), and two matters of design (WK-8, WK-9).

No finding is critical. One is major, by the brief's "a wrong result in a plausible case"; six are minor;
two are design.

## 2. Findings

### WK-1. A Warden up for a few days dies silently, and the next one does not say so

- **Severity:** major (a wrong result in the one case the function is for; no job is touched)
- **Where:** `python/warden/goodbye.py:17` (`TAIL`), `:133-148`; called at `python/warden/server.py:2841`
- **Scenario:** `before` reads the last 1 MiB of the log and looks there for the line with which the last Warden
  began. With no such line in it, `pid` stays None and it returns None, the same as "it said how it
  ended". The two lines of one brake cycle are 198 bytes, and `topics/brake.md` section 8 counted 17,270
  cycles in a week: 3.4 MB a week from the brake alone. So the line is out of reach after 5,295 cycles, about
  2.1 days, sooner with the jobs' lines. A power cut on the third day leaves no word.
- **Confidence:** confirmed by the probe (A): with 100 cycles after the start the silent end is said, with 6,000 it is not.
  The two days are arithmetic from the figures in `brake.md`.
- **Mend:** read the whole file, which is set aside at a start once it is above 4 MiB, but grows without limit while
  one Warden runs; or read backwards until the line is found. At the least, tell "no start
  found in a log that was cut" from "it said how it ended".
- **Test:** `Goodbye.before` with more than 1 MiB of lines after the start.

### WK-2. Words that end nothing count as the Warden's end

- **Severity:** minor
- **Where:** `python/warden/goodbye.py:24-27` (the second row of `SAID`), `:145`
- **Scenario, a:** `--stop` under a long job. Warden logs `asked to stop: 1 job(s) under it finish first` and goes on
  for hours. A power cut then is not noted, since `ended` was set by that line and is never unset.
- **Scenario, b:** a `--replace` in which W2 meets an exception before it has taken over. `succeed`
  logs `CRASHED in the swap` (`server.py:501-508`) in the log both share, and W1 goes on. When W1 later ends
  without a word, W2's line speaks for it. The second row names no process, so any process's line counts.
- **Confidence:** confirmed by the probe (B), both.
- **Mend:** the second row is for releases before `ENDS`. Use it only where the start's line names a release before
  0.33.0. For later ones, accept `ends:` with the pid, a crash (which should then name its process too) and `--abort`.
- **Test:** the two sequences above. The existing test expects None for `asked to stop` after a 0.33.0 start,
  so it changes.

### WK-3. The window answers the Restart Manager as if Windows were shutting down

- **Severity:** minor
- **Where:** `python/warden/goodbye.py:87-97`, `:30-32`
- **Scenario:** an installer that replaces a file Warden has open, an update of Python for instance, may ask
  through Windows' Restart Manager. It sends windows `WM_QUERYENDSESSION` and `WM_ENDSESSION` with
  `ENDSESSION_CLOSEAPP` (1) in `lParam`, and may send `WM_CLOSE`. Warden, which had no window before 0.33.0, then:
  1. agrees to end, and does not;
  2. logs `process N ends: Windows shuts down or starts again`, which is untrue;
  3. on `WM_CLOSE` has its window destroyed by `DefWindowProcW`, while the thread waits on in `GetMessageW`. No
     later logoff is heard, and by the line of step 2 the next Warden takes this one to have said how it ended.
- **Confidence:** the code's part is confirmed by reading, and by the probe for the words (`words(1)`). That an installer
  reaches this hidden window is suspected: a trial Warden and a small Restart Manager client would settle
  it. `taskkill` without `/F` may send the same `WM_CLOSE`; not tried either.
- **Mend:** answer 0 to a query with `CLOSEAPP` and log nothing for it; return 0 for `WM_CLOSE`.
- **Test:** beside `test_windows_word_is_passed_on`: send `END` with `lParam` 1 and expect no word; send `WM_CLOSE`,
  then `END` with `LOGOFF`, and expect the word.

### WK-4. After a reload that takes the brake away, a `status` in the same pass is a fault

- **Severity:** minor
- **Where:** `python/warden/server.py:2164-2171` (`_waits`), with `:860` and `:923`
- **Scenario:** the brake is on, and a welcomed job has units on offer and none running. The owner sets `"brake": null` and
  gives `--reload`. `_reload` sets `brake.setting` to None at once; `d.braked` stays True until `_brake` in the
  next `_tick`. A `watch` handled before that tick builds the state: `d.held` is above 0, and
  `self.brake.setting["below"]` raises TypeError. `_serve` takes it for a fault in that connection's message, logs a
  traceback and closes the connection: a `status` or Lookout loses its link. No job ends.
- **Confidence:** confirmed by tracing. The window is one drain of the queue, 50 ms at most (`DRAIN`); it is longer only while
  another Warden is taking over, when `_tick` returns early.
- **Mend:** set `self.d.braked = False` in `_reload` beside `brake.reset()` when the setting is None; or have `_waits` ask
  `self.brake.setting and self.d.held`.
- **Test:** on the set clock: brake on, a job waiting for lanes, then `reload` and `watch` with no tick between.

### WK-5. After a swap or a restart, a `causes` answer claims a time it has nothing of

- **Severity:** minor
- **Where:** `python/warden/answers.py:86-99`, `:211-226`; `python/warden/past.py:110-121`
- **Scenario, a:** W2 loads the last two hours of earlier Wardens into memory (`Past.load`): records and levels, and
  `since` goes back by them. The snapshots are not loaded. A monitor that asks for `causes` without `earlier`, 10 minutes after
  a `--replace`, for a moment 30 minutes ago, gets an empty list with a `since` that says the record is whole there.
  `spec/monitor.md` 8c and 8d say that an earlier Warden's last two hours go to every monitor, and 8e names no exception.
- **Scenario, b:** with `earlier`, the snapshots from disk are there, but `since` is still the memory's. By section 8, "a
  stretch before `since` is answered with nothing in it", so a monitor that goes by it discards what it was given. The
  `units` and `lanes` answers lower it.
- **Confidence:** confirmed by tracing. Lookout is not touched: it says `earlier` whenever there is a store (`lookout/session.c:271`).
- **Mend:** load the snapshots with the rest (`store.recent`), each with its `warden`, and leave those out where the file is read as
  well; lower `since` in `_earlier_causes`. Or say in 8e that `causes` needs `earlier` for another Warden's time.
- **Test:** `Stored`: a Warden's snapshot, a second Warden on the same file, `causes` without `earlier`, and `since` with it.

### WK-6. On Linux a container's CPU quota under cgroup version 1 is not found

- **Severity:** minor
- **Where:** `python/lanebase/posix.py:73-80` (`quota_count`)
- **Scenario:** a container with `--cpus 2` on a 16-processor host with cgroup v1. `/proc/self/cgroup` there commonly shows the
  host's path, `/docker/<id>`, while the container's own group is mounted at the root of `/sys/fs/cgroup/cpu,cpuacct`.
  The code reads only `<root>/cpu,cpuacct/docker/<id>/cpu.cfs_quota_us`, which is not there, and takes the quota for
  none: a run alone is 12 wide on 2 processors. Version 2's branch walks up to the root and so finds it. The
  owner's decision of 2026-12-26 ("Usable everywhere") names a container's CPU quota.
- **Confidence:** the code's part is confirmed by the probe (E): the same quota is 2 with the path `/` and None with `/docker/abc`.
  What a v1 container shows is from general knowledge, not tried here.
- **Mend:** walk up to the root in version 1 as in version 2, taking the least.
- **Test:** the probe's two cases, with `root` and `own` given.

### WK-7. On Linux a reading of `/proc` that fails forgets every session

- **Severity:** minor
- **Where:** `python/lanebase/posix.py:383-389`, `:195-202`, and `Reader`, which gives `prune` what `reading` found
- **Scenario:** Drover is out of file descriptors for a moment. `os.listdir("/proc")` raises OSError and the reading is
  empty, or single `stat` files cannot be opened and those sessions are missing. `prune` takes "not seen"
  for "empty" and forgets sessions that run, so `end_all_groups` at Drover's exit no longer ends them. The meters
  suffer too: `take({})` books all live CPU time as gone, and the next good reading counts it again as live, so a
  unit may meet its CPU limit early.
- **Confidence:** `prune` is confirmed by the probe (F), the meter by tracing. That descriptors run out in practice is suspected.
- **Mend:** have `reading` say that it failed (None for the sessions), and have the Reader skip `take`, `prune` and `reap` then. An
  `open` that fails with anything but ENOENT or ESRCH makes the reading a failed one.
- **Test:** `reading` with `os.listdir` raising: `_groups` and a meter's `seconds` unchanged.

### WK-8. Under an affinity mask the brake compares two different scales (against a decision)

- **Severity:** design
- **Where:** `python/warden/brake.py:21-33`, `:17-18`
- **The decision:** 2026-12-26, "Usable everywhere", with the session's choice under "Approve and commit": "the meter
  keeps the machine's scale, so `at` is checked against the machine's processors".
- **Scenario:** Warden runs under a mask of 8 of 16 processors. The default brake is then at 7, let go below 6, while
  the meter counts all 16. Seven processors of other work on the other eight keep it on, and no unit starts for as
  long as that lasts, though Warden's own eight are idle. The mask that was to make Warden modest stops it.
- **Confidence:** the figures are confirmed by the probe (C); the rest is by tracing. This machine's Warden is not touched
  if it has no mask, as its brake of 14 and 13 indicates.
- **Mend:** with a mask, add the processors outside it to the default `at` and `below` (15 and 14 here), or measure only the
  processors in the mask. The first is one line.
- **Test:** `brake.default` with fewer usable processors than the machine has.

### WK-9. The snapshots may outgrow the rest of the history

- **Severity:** design
- **Where:** `python/warden/store.py:512`, `:477`; `python/warden/causes.py:25-30`
- **Scenario:** a full snapshot is 2.8 KB as JSON (probe D, made-up names). `topics/brake.md` section 10, which was being written in the
  working copy as I read, counts 1,437 snapshots in 2.5 h with the brake on. At the 25 h a week of
  section 8 that is about 14,000 a week: up to 40 MB, and 170 MB over the 30 days kept. The whole history was 61 MB on
  2026-12-19 (`topics/replace-under-jobs.md` section 4). Start-up is not slowed, since nothing reads the table then.
- **Confidence:** the size of one is confirmed; the total is an estimate from one evening, and an upper one. `select count(*),
  sum(length(what)) from cause` on a copy of the file settles it.
- **Mend:** if the figure holds, a shorter time for `cause` than for the records (a week), or fewer entries on disk.
- **Test:** a snapshot older than its own limit goes in `_prune`, and a record of that age stays.

## 3. Looked at and found sound

- **`causes.py`, the loop's side:** `look` never waits, asks for nothing while the thread is two behind, and runs under
  `_shown`. The jobs' and services' pids are copied on the loop's thread. The thread's exceptions end nothing.
- **Whose a process is:** a parent made after its child ends the walk, as does a circle; the depth is bounded. Warden holds
  a handle on each Drover and service, so their pids are not given out again while they are listed. A stale file of
  the session register is told by the process's start.
- **Growth in memory:** the tables cover about 3 s, `_kin` and `_names` are bounded, and the snapshots go with the two hours.
- **`win.process_table`:** the offsets are right for 64-bit Windows, the buffer grows and is tried again, no handle is
  opened, and a refusal gives `{}`.
- **The clock** read from the snapshots' thread: `lanebase.awake` has a lock. A sleep is left out of a snapshot's seconds.
- **`swap.py`:** the handle on W1 is opened before anything is taken and closed on every way out. A W1 that lives is still
  refused as before. `COME` holds for W2 and for a W1 that goes back; the users are trimmed on both.
- **The default wall limit, Warden's side:** checked in the settings, changed by a reload for jobs yet to begin, handed over by
  `options`, read with `.get` from an older W1, and said again in the `welcome` after a swap. An older Drover
  ignores it, as the comment says.
- **`store.py`:** the table and its index are added to an older file, an older release does not touch them, one bad entry does not fail
  a batch, and what is read from disk and from memory meets at `since` with none twice.
- **`answers.py`:** an older monitor never asks for `causes`; the limit of 200 holds with and without the disk.
- **`goodbye.Listener`:** its callback and class live as long as its thread; it logs under the log's lock; a refused shutdown logs
  nothing. **Not known:** whether a Warden started through WMI hears a real logoff. `STATUS.md` has that as open.
- **`waits.py`** with the brake's levels, **`dispatch.py`'s `held`**, `services.pids`, and **`sim/world.py`** (comments only).
- **`posix.reap`:** a Popen's own child is left to it, and a leader is collected only at its second reading as a zombie.
