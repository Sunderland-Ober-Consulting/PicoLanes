"""Write `state.json`: what the Python monitor holds after the messages of `messages.jsonl`.

    python lookout/tests/expected.py

The C reader's test holds Lookout's state to it, so that the two monitors read one
specification in one way. Run it after a change of `messages.jsonl`."""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "python"))

from drover.monitor import apply  # noqa: E402


def main():
    state = None
    with open(os.path.join(HERE, "messages.jsonl"), encoding="utf-8") as f:
        for line in f:
            m = json.loads(line)
            if m["t"] == "state":
                state = m
            else:
                for ev in m["events"]:
                    apply(state, ev)
    with open(os.path.join(HERE, "state.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(state, f, indent=1, sort_keys=True)
        f.write("\n")


main()
