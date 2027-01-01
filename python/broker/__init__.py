"""The broker of private desktops, slots and ports, for the programs of one user (spec/broker.md).

Being built (topics/broker.md): until it is whole, `services/tbbroker/tbbroker.exe` is the broker.

- broker.pool  the slots, the leases, the held processes and the queue: what is decided, and no
  call of Windows

Derived from the twinBASIC documentation repository's `scripts/broker/` (THIRD-PARTY-NOTICES.md).
Standard library only, and `lanebase` beside it. Python 3.12 or later.
"""
