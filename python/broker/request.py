"""One request: a line of the protocol, read (spec/broker.md section 3)."""

import json
from json.decoder import scanstring

SPACE = " \t\r\n"


def _no(name):
    raise ValueError("%s is no JSON" % name)


# A raw tab or the like inside a string is let pass, as tbbroker.exe does. NaN is not.
_decoder = json.JSONDecoder(strict=False, parse_constant=_no)


class Request:
    """`problem` says why it cannot be read, None if it can. `id` is the text the `id` was written
    in, which the reply gives back as it is: "" if there was none before the problem."""

    def __init__(self, text):
        self.members, self.id, self.problem = {}, "", None
        try:
            self._read(text)
        except (ValueError, RecursionError) as e:  # too deep is a mistake too, and no crash
            self.problem = str(e) or "not JSON"

    def _read(self, text):
        at = self._skip(text, 0)
        if text[at : at + 1] != "{":
            raise ValueError("not a JSON object")
        at = self._skip(text, at + 1)
        more = text[at : at + 1] != "}"
        while more:
            at = self._skip(text, at)
            if text[at : at + 1] != '"':
                raise ValueError("a member's name was expected at character %d" % (at + 1))
            name, at = scanstring(text, at + 1, False)
            at = self._skip(text, at)
            if text[at : at + 1] != ":":
                raise ValueError("':' was expected at character %d" % (at + 1))
            start = self._skip(text, at + 1)
            self.members[name], at = _decoder.raw_decode(text, start)
            if name == "id":
                self.id = text[start:at]
            at = self._skip(text, at)
            more = text[at : at + 1] == ","
            if more:
                at += 1
            elif text[at : at + 1] != "}":
                raise ValueError("',' or '}' was expected at character %d" % (at + 1))
        if self._skip(text, at + 1) != len(text):
            raise ValueError("text after the object")

    @staticmethod
    def _skip(text, at):
        while text[at : at + 1] in SPACE and at < len(text):
            at += 1
        return at

    # A member of another type than is asked for is as one that is not there.

    def text(self, name):
        value = self.members.get(name)
        return value if isinstance(value, str) else ""

    def flag(self, name):
        return self.members.get(name) is True

    def number(self, name):
        """A whole number, or None."""
        value = self.members.get(name)
        if isinstance(value, float) and value.is_integer():
            return int(value)
        return value if isinstance(value, int) and not isinstance(value, bool) else None
