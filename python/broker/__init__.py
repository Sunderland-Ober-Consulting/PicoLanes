"""The broker of private desktops, slots and ports, for the programs of one user (spec/broker.md).

It is for a machine on which no other program is the broker: one that answers on the pipe, such as
`tblaunch`'s, is used as it is (topics/broker.md).

- broker.pool  the slots, the leases, the held processes and the queue: what is decided, and no
  call of Windows
- broker.request, broker.answers  a line of the protocol, and what it is answered
- broker.pipe  the pipe and the loop
- broker.log  the log
- broker.machine  Windows' desktops and processes, and the ports, as the pool asks for them

- broker.start, broker.client  a broker started in the background, and a question to one
- python -m broker  the command

Derived from the twinBASIC documentation repository's `scripts/broker/` (THIRD-PARTY-NOTICES.md).
Standard library only, and `lanebase` beside it. Python 3.12 or later.
"""
