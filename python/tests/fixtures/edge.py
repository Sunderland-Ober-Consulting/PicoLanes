"""One edge of a toy ninja build: note the start (in the folder DROVER_TEST_TIMES names), sleep, note the end, write the output.

    edge.py OUTPUT SECONDS
"""

import os
import sys
import time


def note(what):
    # A file for each note: two writers that append to one file lose lines on Windows.
    open(os.path.join(os.environ["DROVER_TEST_TIMES"], "%s %s %.3f" % (what, sys.argv[1], time.time())), "w").close()


note("+edge")
time.sleep(float(sys.argv[2]))
note("-edge")
open(sys.argv[1], "w").close()
