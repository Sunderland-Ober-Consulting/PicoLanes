# `--width N` under Warden: at most N lanes

The owner, 2026-12-19, on DS-7 of the review of 0.21.2: "At most N lanes", and "Build it" on the
rules and the wording. In release 0.22.0, version 0.22 of the text. Before it, `--width N` was a block of
exactly N lanes.

## 1. Why

A block that waited stopped every other job's starts, without limit; one that was granted held its
lanes idle; and it could wait for a job that waited for it (DI-8b). Warden's log has one run at a
fixed width since 2026-12-02 (J-17, width 10, 2026-12-04), and the history no block in 2,820 jobs
since 2026-12-11. Two projects name the option: a vitest suite of thousands of short tests for
`--width 1` as a deadlock probe, and a project of long Python units under WSL in its hunt script,
which says that a hunt needs no exact width.

## 2. The rules

1. **The job never holds more than N lanes:** its units' lanes, a backstop's among them, and its
   builds' further lanes, added up. Nothing is set aside for it.
2. **In everything else it is a job like any other:** the order, the allowance, its turn for a
   named resource, the overdraft, lanes kept for a wide unit, the default wait limit, the budget
   messages.
3. **A unit that the job's own width holds back** (`over_width` in `dispatch.py`) waits for the
   job's other units, and holds up nobody meanwhile: no lanes are kept for it, it stops no
   resource, and it keeps no system load out. With nothing of the job running, the width holds
   back no unit, so it is never what a waiting job waits for. That is why DI-8b went, and nothing
   like it comes.
4. **The even share** counts the job for N lanes at most, and the rest goes to the others.
5. **Builds** (ninja, and a process that `follows`): the job's builds may have between them what
   its share or N allows, whichever is less, beside its units. When a unit of the job waits for the
   width, this job's builds, and no other's, are asked for lanes back.
6. **A unit with a `width`** of least to most starts with no more than N leaves. A unit whose weight
   or least width is above N is refused at its offer.
7. **A service's lanes are not among the N.** They count against the budget, and `busy` means what
   it means in any job. The service may be another job's too, so counted in N they would make the
   width depend on what others run. With `--alone` they come off the width.
8. **N above the budget** is taken: the budget bounds the job as it does any other. A budget
   lowered under the job refuses nothing.

Not promised: that N run at once. For that there is `--alone --width N`, outside Warden's count.

A unit the width holds back may wait until the job's narrower units have all run, since nothing is
kept for it inside the job. It was so inside a block too.

## 3. Older and newer together

- **An older Drover under a Warden of 0.22** sends the same `width`, and Warden keeps it to N. Its
  first line still says that the job starts when that many lanes are free and that they are its
  own, which is then not so. The `block` message never comes.
- **A Drover of 0.22 under an older Warden** gets a block, as before. `welcome` has no `width` then,
  and Drover words its line by that; `WaitClock.block` is for this case alone.
- **A block in the history,** or from an older Warden, is still read: by Warden's store, by
  `drover status` and by Lookout, whose recorded messages (`lookout/tests/recorded.jsonl`) have one.
