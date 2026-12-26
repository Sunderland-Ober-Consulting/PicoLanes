# tbbroker.exe: a copy

`tbbroker.exe` here is a copy of the docs repository's built broker,
`scripts\broker\Build\tbbroker_win32.exe` there. Its sources are that repository's
`scripts/broker/`, and its contract is that repository's `WIP.Broker.md`.

| | |
|---|---|
| Copied | 2026-12-07, with the docs repository's branch `staging` at `0e1a1d56` |
| Size | 231,424 bytes, built 2026-11-17 23:06 |
| SHA-256 | `f955c7f61b253641d4840e5582d006817b3668a260a871ae02c6dfe93ec338d3` |

- **The owner keeps this copy current** ("It is my job to keep the broker up-to-date here",
  2026-12-07). A change to the broker is made in the docs repository and copied here, never
  made in this copy.
- **A new copy is a new `version`** in `service.json`, and a new line in
  `../hashes.json`: the test `test_shared_services.Definitions` fails until both are there.
- The same file, by its hash, is what other projects carry and what the docs repository's
  `node scripts/tbbroker.mjs install` puts into `%LOCALAPPDATA%\tbbroker`
  (`topics/tbbroker.md`).
- `hold.py` never runs this file where it lies: it runs a copy in
  `%LOCALAPPDATA%\Lanes\tbbroker`, named with its hash, so that a running broker locks no
  file inside a checkout.
