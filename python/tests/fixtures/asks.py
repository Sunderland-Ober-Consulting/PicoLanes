"""A process that asks Warden: each line of its standard input is sent as a message on one
connection, and each answer printed. `close` ends the connection and not the process.

    asks.py PIPE"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from lanebase import connect

conn = connect(sys.argv[1])
for line in sys.stdin:
    if line.strip() == "close":
        conn.close()
        print("closed", flush=True)
        continue
    conn.send_bytes(line.strip().encode("utf-8"))
    print(conn.recv_bytes().decode("utf-8"), flush=True)
