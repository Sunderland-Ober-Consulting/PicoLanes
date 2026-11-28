"""Drover: the shared runner of Lanes. See ../../spec/ for the contract.

What exists so far:

- drover.process  the process side of Droverish, for a test program's --drover flag
- drover.jobfile  reading and checking a job file
- drover.drive    driving one process over the pipe, checking every line it prints
- python -m drover check | try

Standard library only. Python 3.8 or later.
"""

SPEC = "unreleased"
