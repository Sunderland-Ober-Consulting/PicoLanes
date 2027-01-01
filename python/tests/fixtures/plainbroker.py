"""A broker that has only the protocol as it first was, as `tblaunch` and `tbbroker.exe` have it: no
`can`, and `keeper`, `for` and `ports` are passed over like any member it does not know.

    plainbroker.py --pipe NAME [the other options of `python -m broker --serve`]"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from broker import __main__ as command
from broker import answers


class Request(answers.Request):
    def __init__(self, text):
        super().__init__(text)
        for name in ("keeper", "for", "ports"):
            self.members.pop(name, None)


def reply(request_id, ok, members):
    members = {k: v for k, v in members.items() if k not in ("can", "ports")}
    for part in (members, members.get("broker")):
        if part and "version" in part:
            part["version"] = "1.0 plain"
    return answered(request_id, ok, members)


answered, answers.reply, answers.Request = answers.reply, reply, Request
sys.exit(command.main(["--serve", *sys.argv[1:]]))
