# The `drover` package

Python, standard library only, 3.8 or later. Tested on Windows under 3.13, 3.14 and free-threaded
3.14. Not yet run inside WSL.

It holds the first pieces of Drover: what a project needs to write a job file and to make a test
program speak Droverish, before Drover and Warden themselves exist. The contract is in
[../spec/](../spec/README.md).

| Module | What it is |
|---|---|
| `drover.process` | The process side of Droverish: `serve(units, run)` for a program's `--drover` flag |
| `drover.jobfile` | Reads a job file and checks it |
| `drover.drive` | Starts one process, reads its list, runs its units one at a time, checks every line |
| `python -m drover` | The checker: `check` and `try` |

## Using it from a project

Take this repository as a submodule and put its `python` folder on the path:

```python
sys.path.insert(0, os.path.join(HERE, "..", "vendor", "lanes", "python"))
```

## Giving a test program the flag

A program with its own table of tests keeps working as before, and under a flag calls `serve`:

```python
from drover.process import serve, Skip

if args.drover:
    table = dict(TESTS)
    sys.exit(serve([name for name, _ in TESTS], lambda name, unit: table[name]()))
```

- A unit in the list is a name, or a dict with `name` and attributes such as `needs` or `wall`.
- `run(name, unit)` returns nothing or `True` to pass and `False` to fail. It may return a result
  (`"skip"`) or a result and a message, raise `Skip`, or raise anything else: an `AssertionError`
  is a failure, any other exception an error, both with the message and the place.
- `unit.temp` is the unit's temporary directory; `unit.case(name, result, wall=...)` reports a test
  case inside the unit.
- While it serves, the program's standard input is replaced by an empty one, so children cannot
  read the protocol. Anything the program or its children print is the unit's log.

## The checker

```
python -m drover check all.job.json --param cc=gcc --show
python -m drover try -- python petest.py --drover
python -m drover try --job all.job.json --process petest --order shuffle
```

- **`check`** reports every mistake in a job file and starts nothing. `--show` prints each
  process's command with placeholders filled in. `--known NAME` stands for a resource in Warden's
  own list.
- **`try`** runs one process over the pipe. It reports each failing unit, then one summary line and
  whether the process conforms. `--list` stops after the list; `--only PATTERN` and `--limit N`
  run part of it; `--verbose` prints a line per unit and `--output` the process's own output.
- **`--order reverse` and `--order shuffle`** name the units in another order. Drover's order is
  its own and changes from run to run, so a program whose tests lean on the order they are listed
  in should fail here first.
- **Exit codes:** 0 all good; 1 a unit failed; 2 the job file or the process broke the
  specification.

What `try` is not: it asks no Warden, runs one unit at a time on one copy, enforces no CPU limit,
and does not start WSL. A process whose host is `wsl` is tried by giving `wsl.exe ...` as the
command.

## Its own tests

```
cd python
python -m unittest discover tests
```
