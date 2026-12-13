# The order within a job by chain length

A job's ready units started longest chain first, by expected times (design-server 4.6), with
the window of offers chosen the same way. The owner put it right after the review of 0.17.2
(2026-12-12, `owner-decisions.md`, "Sharing the lanes"). The owner decided its five choices
on 2026-12-13 (section 3). **Built, in no release, not committed;** the text says release
0.18.1. Warden's part reaches the machine only by a release and a restart.

## 1. Why: wsl-project's `webview-ide`

`jobs/webview-ide.job.json` in wsl-project has 153 plain processes, no `expect` and no widths
but the build's. 15 shipped-IDE units wait for `prepare`; about 59 tblaunch units wait for
`prepare` and `build`; about 64 comparisons wait for one of each. The longest chain is `build`,
then `ck-sw-tblaunch` (about 140 s), then its comparisons.

In run `20261212-030503-45340-9c21` (`lanes.log`, read by the session): `build` ended at 54 s,
and `ck-sw-tblaunch` started at 167 s. The shipped-IDE units, offered when `prepare` ended,
stood ahead of it. wsl-project's notes give a list schedule as listed and longest chain first:
3 lanes 609 s and 606 s, 6 lanes 348 s and 305 s, 12 lanes 229 s and 156 s. Reordering the job
file does not help: what decides is when a unit became ready, not where it is listed.

## 2. As built

- **A unit's expected time:** Warden's, the middle of its last ten passing runs, sent in
  `welcome` (`times`, by name, for every unit of the job's key with a run on record:
  `times.of_job`); else its listed `expect`; else the middle of the job's known times, and 0
  with none known (`drover/chains.py`, `lengths`).
- **A unit's chain:** its expected time and the longest chain of what waits for it, through a
  unit's `after` within its namespace and a process's `after` (a process, a `namespace/unit`,
  or `"all"`). `Runner._chains` builds the graph and works the chains out again when units are
  listed or times come (`chains_stale`), not at each pass. A cycle, which a checked file does
  not have, is cut where it closes.
- **One order:** `_candidates` sorts what is ready longest chain first, plain processes and
  units together; a stable sort keeps the order listed among equals (plain processes first,
  then units, as before). A run alone starts in that order too.
- **Each offer carries its chain** (`chain`, seconds; a build's tokens have its unit's). Warden
  keeps a job's offers longest chain first, then the oldest (`dispatch.offer`), so wherever it
  takes a job's first startable offer, a block's next unit or the first wide unit, it takes the
  longest chain; a freed resource goes by its turn, then the longest chain, then the oldest.
  Between jobs nothing changes. An older Warden passes the field over, and sends no `times`.
- **The window** (twice the budget of units that need no resource and are not `timing`): when
  it is full and a ready unit has a longer chain than the shortest standing in it, that one is
  withdrawn and the new one offered (`_offer_warden`, `pushed`); the withdrawn unit is offered
  again in its turn. A `go` that crosses the withdraw is answered `void`, as before.
- **Tests:** `test_drover.Chains` (the lengths, and a run alone) and `test_warden.ChainOrder`
  (`webview-ide` in small on one lane: the long chain starts as soon as the build ends, by
  `expect` and, on a second run, by Warden's history). Each behaviour test fails on the code
  before.

## 3. The owner's choices (2026-12-13)

1. **Where the order is kept:** in Warden, by a chain on each offer ("A: in Warden"), not by
   Drover alone withdrawing and offering again.
2. **A unit with no expected time:** reckoned as the job's typical unit ("As a typical unit"),
   not first (design-server 4.6) nor last (wsl-project).
3. **Which time first:** Warden's history, then `expect` ("Warden's history"). What `expect`
   does in dispatch is unchanged.
4. **The window:** the shortest standing offer is withdrawn for a longer one ("Yes, withdraw
   it").
5. **Plain processes:** in the one order with the units ("Yes, one order").

The session's, not yet read by the owner: the times sent in `welcome`, once; the chains worked
out again only when units are listed or times come; a run alone ordered by `expect` alone; the
sentence in `spec/job-file.md` section 4 that a job may not rely on the order.

## 4. Limits

- A unit offered before the process of what waits for it has listed has a chain that leaves
  that out; Warden keeps the chain it was offered with.
- A first run with no `expect` knows no time: every chain is 0, and the order is the order
  listed.
- Warden's times are by project, job and parameters: a run with other parameters has none.
- Only the units' order changes: Warden's charge to the allowance and its stops still go by
  `expect` alone.
