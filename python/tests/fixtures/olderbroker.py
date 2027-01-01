"""The broker as if of another release.

olderbroker.py RELEASE [the options of `python -m broker --serve`]"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from broker import __main__ as command
from broker import answers

answers.BROKER = answers.OURS + sys.argv[1]
sys.exit(command.main(["--serve", *sys.argv[2:]]))
