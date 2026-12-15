"""The repository's documents, read by markdown-it-py (requirements.txt beside this file).

What is Markdown is the package's to say: this picks links, table rows and fenced blocks out of
the tokens it gives, and reads no Markdown itself. For the tests only: nothing that a project
runs imports it.
"""

import os

try:
    from markdown_it import MarkdownIt
except ImportError as e:
    raise ImportError(
        "the tests of the documents need markdown-it-py: python -m pip install -r "
        "python/tests/requirements.txt"
    ) from e

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class Cell:
    """A table's cell: its `text` as written, and `code`, what stands in it as code."""

    def __init__(self, inline):
        self.text = inline.content
        self.code = [t.content for t in inline.children if t.type == "code_inline"]


class Document:
    def __init__(self, path):
        """`path` is from the repository's root."""
        self.path = os.path.join(ROOT, path)
        with open(self.path, encoding="utf-8") as f:
            self.tokens = MarkdownIt("commonmark").enable("table").parse(f.read())

    def links(self):
        """(line of the paragraph or table row, where it leads) for each link and picture."""
        for t in self.tokens:
            for c in t.children or ():
                to = c.attrs.get("href") or c.attrs.get("src")
                if to:
                    yield t.map[0] + 1, to

    def blocks(self, language):
        """(line, text) for each fenced block of `language`."""
        for t in self.tokens:
            if t.type == "fence" and t.info.strip() == language:
                yield t.map[0] + 1, t.content

    def table(self, heading, n=0):
        """The rows of table `n` under `heading`, up to the next heading of any level: a list of
        Cell for each row, the table's own head left out."""
        tables, under, row = [], False, None
        for i, t in enumerate(self.tokens):
            if t.type == "heading_open":
                under = self.tokens[i + 1].content == heading
            elif under and t.type == "table_open":
                tables.append([])
            elif under and t.type == "tr_open":
                row = []
            elif t.type == "inline" and row is not None:
                row.append(Cell(t))
            elif t.type == "tr_close" and row is not None:
                tables[-1].append(row)
                row = None
        if len(tables) <= n:
            raise LookupError("%s has no table %d under %r" % (self.path, n, heading))
        return tables[n][1:]

    def names(self, heading, n=0):
        """What the first cells of that table name as code, in order."""
        return [c for row in self.table(heading, n) for c in row[0].code]
