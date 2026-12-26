# Inventory synthesis: what the projects do

What is left of a comparison of the projects in scope, as read on 2026-11-27: the points the
design rests on. It proposes no design. The figures were read from the projects' code and logs by
agents that ran nothing; **[checked]** means the orchestrating session read the cited source itself.

## 5. Sensitivity to load

Every project but one records failures caused by a busy machine: watchdogs, per-test timeouts and
cross-process waits of 0.5 to 120 s, timing margins, and retries for them.

So a core budget is also a correctness matter here, and time a unit spends waiting for a grant must not count
against its timeout. A vitest suite of thousands of short tests already excludes its broker waits from its
test timers.

## 7. What the projects already built that a common design can reuse

- **A lease that ends with its holder:** tbbroker. Connection plus held process handles, a FIFO wait,
  used by projects that are not twinBASIC ones too. It knows nothing of cores or named locks, its
  parser cannot take a list field, and building it needs the twinBASIC IDE.

## 8. Traps in this machine's environment

- **`%LOCALAPPDATA%` is redirected inside the Claude desktop app** to
  `%LOCALAPPDATA%\Packages\Claude_pzs8sxrjxfjjc\LocalCache\Local`. The listing a session sees at
  `%LOCALAPPDATA%\tbbroker` is that package folder **[checked]**. The agent reports the real folder holds
  only logs. Any server, pipe or settings file must be found the same way from inside and outside the app.
- **A process started from inside the app may die with it.** The notes of a native C IDE's Python test
  runner say app processes sit in a job that forbids breakaway, and it starts tbbroker through WMI for
  that reason.
- **WSL.** tbbroker cannot be reached from WSL (inferred). A project of long Python units under WSL
  already uses 127.0.0.1 forwarding between WSL and Windows for the compiler handshake.
- **Hyper-threading.** Sixteen logical processors are eight cores; a vitest suite of thousands of short
  tests budgets eight for that reason.
- **Process starts are not free.** A native C IDE's Python test runner records an AMD display driver
  leaking kernel pool on every process start, which matters to any suite that starts thousands of
  processes.
- **Disk is a shared resource too:** a drive filled up on 2026-11-27. The build tools folder of a Win32 C
  project built with CMake and ninja held about 39 GB, and a full run there writes about 3.2 GB.
