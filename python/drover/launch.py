"""The old name of `lanebase.command`, which Drover's processes and Warden's services are both
started through (the review of 0.17.2, section 5, what stage 1 left). Kept so that what imports
`drover.launch` goes on working."""

from lanebase.command import *  # noqa: F403
from lanebase.command import (  # noqa: F401
    _PLAIN,
    _PYTHONS,
    _REFUSED,
    BATCH,
    _alias,
    _quote,
    _resolved,
)
