# Third-party notices

## `services/tbbroker/tbbroker.exe`

A built copy of the twinBASIC documentation repository's desktop broker
(https://github.com/fafalone/documentation, `scripts/broker/`); what was copied, and when, is in
[services/tbbroker/VENDORED.md](services/tbbroker/VENDORED.md). It is under that repository's
licence:

```
MIT License

Copyright (c) 2022 twinbasic

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

`spec/broker.md` and `python/tests/test_broker.py` are made from the same repository's
`WIP.Broker.md` and `test/broker.test.mjs`, and `python/broker/` from its `scripts/broker/`, under the
same licence.

The notice is kept here, outside `services/tbbroker/`, because every file of a service's folder
counts in the hash that holds it to its `version` (`services/hashes.json`).
