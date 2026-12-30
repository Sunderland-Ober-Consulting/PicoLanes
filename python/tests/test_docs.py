"""The documents held to the code and to each other (the review of 0.17.2, SP-11, stage 3).

Read with markdown-it-py (mdread.py). `test_release` holds the release numbers in them, and
`test_drover.Run` holds result.json to spec/running.md.
"""

import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import lanebase  # noqa: E402
from drover import droverish, jobfile, supported  # noqa: E402
from mdread import ROOT, Document  # noqa: E402

# Folders with documents of ours; what runs leave and what is fetched is in others.
FOLDERS = ("spec", "topics", "python", "node", "services", "sim", "lookout")


def documents():
    """Every document, by its path from the root."""
    found = [n for n in os.listdir(ROOT) if n.endswith(".md")]
    for folder in FOLDERS:
        for at, inner, names in os.walk(os.path.join(ROOT, folder)):
            inner[:] = [d for d in inner if d not in ("node_modules", "build", "__pycache__")]
            found += [
                os.path.relpath(os.path.join(at, n), ROOT) for n in names if n.endswith(".md")
            ]
    return sorted(found)


class Links(unittest.TestCase):
    def test_every_link_leads_to_a_file_that_is_there(self):
        gone, seen = [], 0
        for path in documents():
            for line, to in Document(path).links():
                if "://" in to or to.startswith(("#", "mailto:")):
                    continue
                seen += 1
                if not os.path.exists(os.path.join(ROOT, os.path.dirname(path), to.split("#")[0])):
                    gone.append("%s:%d: %s" % (path, line, to))
        self.assertEqual(gone, [])
        self.assertGreater(seen, 100)  # the documents were found and read


class Platforms(unittest.TestCase):
    """The table "What works" says of each platform what Drover goes by (drover/supported.py)."""

    def test_each_part_s_row_names_the_places_it_is_done_in(self):
        rows = Document("spec/README.md").table("What works")
        for part in supported.PARTS:
            with self.subTest(part=part.row):
                said = [cell.text for name, cell in rows if name.text.startswith(part.row)]
                self.assertEqual(len(said), 1, "rows that begin %r" % part.row)
                # Its places are all of the cell's first words, up to a stop or a semicolon.
                self.assertEqual(re.split("[.;]", said[0])[0], part.places())

    def test_where_a_process_runs(self):
        for system, own in (("win32", "windows"), ("linux", "linux"), ("darwin", "other")):
            with mock.patch.object(supported.sys, "platform", system):
                self.assertEqual(supported.place(), own)
                self.assertEqual(supported.place("windows"), own)  # a job file's default host
                self.assertEqual(supported.place("wsl"), "wsl")
                self.assertEqual(supported.NINJA.on("windows"), system != "darwin")
                self.assertEqual(supported.CPU.on("windows"), system != "darwin")
                self.assertFalse(supported.NINJA.on("wsl"))
                self.assertEqual(supported.INSIDE_WSL.on(), system == "win32")
                self.assertTrue(supported.CPU.on("wsl"))


class Fields(unittest.TestCase):
    """Each table of fields names what the checker knows, once each, and nothing else."""

    def held(self, path, heading, known):
        named = Document(path).names(heading)
        self.assertEqual(sorted(named), sorted(known), "%s, %r" % (path, heading))

    def test_the_header(self):
        self.held("spec/job-file.md", "1. The header", jobfile.HEADER)

    def test_a_process(self):
        # `judge` and `cases` have a row that says they are reserved, and the checker refuses them.
        reserved = {"judge", "cases"}
        self.assertLessEqual(reserved, set(jobfile.DROPPED))
        self.held("spec/job-file.md", "2. A process", jobfile.PROCESS | reserved)

    def test_a_service(self):
        self.held("spec/job-file.md", "6b. Services", jobfile.SERVICE)

    def test_a_unit(self):
        self.held("spec/droverish.md", "3. What a unit says about itself", droverish.UNIT)

    def test_the_version_each_needs(self):
        rows = Document("spec/job-file.md").table("1. The header", 1)
        said = {what.text: version.text for what, version in rows}
        self.assertEqual(said, {named: "0.%d" % minor for minor, named in jobfile.SINCE.values()})


class Examples(unittest.TestCase):
    def test_every_whole_job_file_passes_the_checker(self):
        # A whole one names its project; a piece of one does not, and is not checked. Whether the
        # commands are on this machine is not the document's to answer for.
        seen = 0
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "example.job.json")
        for name in sorted(os.listdir(os.path.join(ROOT, "spec"))):
            if not name.endswith(".md"):
                continue
            for line, text in Document("spec/" + name).blocks("json"):
                if '"project"' not in text or '"processes"' not in text:
                    continue
                seen += 1
                with self.subTest("%s:%d" % (name, line)):
                    if sys.platform != "win32" and '"host": "wsl"' in text:
                        self.skipTest("an example of host wsl, which is of Windows for now")
                    with open(path, "w", encoding="utf-8") as f:
                        f.write(text)
                    with mock.patch.object(jobfile, "_find_command", lambda name, cwd: name):
                        _, problems = jobfile.check(path)
                    self.assertEqual([str(p) for p in problems if p.level == "error"], [])
        self.assertGreaterEqual(seen, 3)

    def test_the_readme_s_first_run_needs_no_python_on_the_path(self):
        # As on a stock Ubuntu, which has `python3` and no `python` (the review of 0.29.0, DE-7):
        # its commands say `{python}`, the Python Drover runs under.
        [text] = [t for _, t in Document("README.md").blocks("json") if '"job": "first"' in t]
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "first.job.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        with mock.patch.dict(os.environ, {"PATH": folder.name}):
            job, problems = jobfile.check(path)
        self.assertEqual([str(p) for p in problems if p.level == "error"], [])
        self.assertEqual({p.command()[0] for p in job.processes}, {sys.executable})

    def test_a_shared_service_is_declared_as_its_service_json_says(self):
        # All but the paths, which are from the project's checkout in the one and from the
        # service's own folder in the other.
        said = {}
        for _, text in Document("spec/shared-services.md").blocks("json"):
            for s in json.loads("{%s}" % text)["services"]:
                said[s["name"]] = s
        services = os.path.join(ROOT, "services")
        ours = [
            n
            for n in os.listdir(services)
            if os.path.exists(os.path.join(services, n, "service.json"))
        ]
        self.assertEqual(sorted(said), sorted(ours))

        def plain(s, name):
            run = [re.split(r"[\\/]", a)[-1] for a in s["run"]]
            return dict(s, cwd=None, run=run)

        for name in ours:
            with open(os.path.join(services, name, "service.json"), encoding="utf-8") as f:
                real = json.load(f)
            self.assertEqual(plain(said[name], name), plain(real, name))
            path = "{root}/../modules/PicoLanes/services/%s/hold.py" % name
            self.assertIn(path, said[name]["run"])

    @unittest.skipUnless(sys.platform == "win32", "Warden's services start only on Windows")
    def test_a_shared_service_works_in_no_checkout(self):
        # Asked for by a project, 2026-12-30: the checkout whose job started the service could not
        # be deleted while any project's job held it. The holder cannot leave the folder by itself:
        # where `python` is the install manager's, its launcher stays there too.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        top = os.path.realpath(folder.name)
        os.makedirs(os.path.join(top, "jobs"))
        path = os.path.join(top, "jobs", "a.job.json")
        process = {"name": "a", "plain": True, "run": [sys.executable, "-c", "pass"]}
        for _, text in Document("spec/shared-services.md").blocks("json"):
            job = {"project": "t", "job": "a", "version": "0.10", "processes": [process]}
            with open(path, "w", encoding="utf-8") as f:
                json.dump(dict(job, **json.loads("{%s}" % text)), f)
            job, problems = jobfile.check(path)
            self.assertEqual([str(p) for p in problems], [])
            for s in job.services:
                with self.subTest(service=s.name):
                    said = s.as_dict()
                    self.assertEqual(said["cwd"], os.path.splitdrive(top)[0] + os.sep)
                    self.assertEqual(
                        os.path.normpath(said["run"][1]),
                        os.path.join(top, "modules", "PicoLanes", "services", s.name, "hold.py"),
                    )


class Submodule(unittest.TestCase):
    """The READMEs of the modules reach the checkout where README.md puts it (SW-9)."""

    def where(self):
        adds = [
            line.split()[-1]
            for _, text in Document("README.md").blocks("")
            for line in text.splitlines()
            if line.startswith("git submodule add ")
        ]
        self.assertEqual(len(adds), 1, adds)
        return adds[0]

    def test_python_puts_that_checkout_s_python_folder_on_the_path(self):
        joined = [
            re.findall(r'"([^"]+)"', line)
            for _, text in Document("python/README.md").blocks("python")
            for line in text.splitlines()
            if "sys.path.insert" in line
        ]
        self.assertTrue(joined)
        for parts in joined:
            self.assertEqual("/".join(parts), "../%s/python" % self.where())

    def test_node_imports_that_checkout_s_module(self):
        froms = [
            m
            for _, text in Document("node/README.md").blocks("js")
            for m in re.findall(r"from '([^']*drover\.mjs)'", text)
        ]
        self.assertTrue(froms)
        for path in froms:
            self.assertEqual(path, "../%s/node/drover.mjs" % self.where())


class History(unittest.TestCase):
    def test_this_release_and_its_version_have_their_rows(self):
        doc = Document("spec/CHANGES.md")
        versions = [row[0].text for row in doc.table("Versions of the text")]
        major, minor = (int(n) for n in lanebase.SPEC.split("."))
        self.assertEqual(versions, ["%d.%d" % (major, n) for n in range(1, minor + 1)])
        if not lanebase.VERSION.endswith(".0"):  # a version's first release is in its row
            self.assertIn(lanebase.VERSION, [row[0].text for row in doc.table("Releases between")])


if __name__ == "__main__":
    unittest.main()
