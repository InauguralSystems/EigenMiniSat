#!/usr/bin/env python3
"""The ways other programs use the solver: `import eigenminisat` from an
installed package, and lib/solver.eigs pasted into a larger source text. The
README's examples run here too.

    python3 tests/test_package.py
"""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from support import EIGS, ROOT

PUBLIC = {
    "cdcl_add_clause", "cdcl_assume", "cdcl_begin", "cdcl_default_options", "cdcl_result", "cdcl_step",
    "cdcl_take_proof", "clause_lists", "dimacs_text", "model_satisfies", "parse_dimacs_file", "parse_dimacs_text",
    "solve_cnf_cdcl"}
LOAD = re.compile(r'(?m)^\s*load_file of "([^"]+)"')


def run(program, cwd):
    return subprocess.run([EIGS, str(program)], cwd=cwd, capture_output=True, text=True, timeout=60)


def loaded_by(entry):
    """The file and those it loads, by path from the root of the repository."""
    files = [entry]
    for name in LOAD.findall((ROOT / entry).read_text()):
        files += loaded_by(name)
    return files


def assigned(line):
    """The variables that a line gives a value without declaring them."""
    names = re.match(r"\s+(?:\[([\w, ]+)\]|(\w+)) (?:is|[-+*/%&|^<>]+=) ", line)
    return re.findall(r"\w+", names[1] or names[2]) if names else []


class Package(unittest.TestCase):
    """An application with the package installed, but only the files that
    eigenminisat.eigs loads: a file it needs without saying so is missing."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="eigenminisat-package-")
        self.addCleanup(directory.cleanup)
        self.app = Path(directory.name)
        self.installed = self.app / "eigs_modules" / "eigenminisat"
        for name in ["eigs.json", *loaded_by("eigenminisat.eigs")]:
            (self.installed / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, self.installed / name)

    def run_app(self, source, cwd="/"):
        (self.app / "app.eigs").write_text(source)
        # from elsewhere: nothing may depend on the working directory
        return run(self.app / "app.eigs", cwd)

    def output(self, source, **options):
        done = self.run_app(source, **options)
        self.assertEqual((done.returncode, done.stderr), (0, ""), source)
        return done.stdout

    def test_import(self):
        """The package neither sees nor changes the names of the application."""
        out = self.output("""
solve_cnf_cdcl is "mine"
val is "mine"
define _cdcl_search(a, b) as:
    throw of "the package called a function of the application"
import eigenminisat
local cnf is eigenminisat.parse_dimacs_text of "p cnf 2 2\\n1 2 0\\n-1 2 0\\n"
local result is eigenminisat.solve_cnf_cdcl of [cnf.nvars, cnf.clauses]
print of [result.status, eigenminisat.model_satisfies of [2, cnf.clauses, result.model]]
print of [solve_cnf_cdcl, val]
print of (json_encode of (keys of eigenminisat))
""").splitlines()
        self.assertEqual(out[:2], ['["SAT", true]', '["mine", "mine"]'])
        self.assertEqual({name for name in json.loads(out[2]) if not name.startswith("_")}, PUBLIC)

    def test_a_missing_file_is_noticed(self):
        for name in loaded_by("eigenminisat.eigs")[1:]:
            (self.installed / name).rename(self.app / "moved")
            done = self.run_app("import eigenminisat\nprint of 1\n")
            (self.app / "moved").rename(self.installed / name)
            self.assertNotEqual(done.returncode, 0, name)
            self.assertIn(name, done.stderr)

    def test_an_older_runtime_is_refused(self):
        manifest = json.loads((ROOT / "eigs.json").read_text())
        oldest = re.fullmatch(r">=([\d.]+),<1\.0\.0", manifest["requires"]["eigenscript"])[1]
        tested = re.findall(r"--branch v([\d.]+) ", (ROOT / ".github/workflows/ci.yml").read_text())
        self.assertEqual([oldest], tested, "eigs.json asks for another EigenScript than CI tests")
        manifest["requires"]["eigenscript"] = ">=0.999.0"
        (self.installed / "eigs.json").write_text(json.dumps(manifest))
        done = self.run_app("import eigenminisat\nprint of 1\n")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("requires eigenscript >=0.999.0", done.stderr)

    def test_readme_programs(self):
        readme = (ROOT / "README.md").read_text()
        programs = re.findall(r"```eigenscript\n(.*?)```\n(?:```output\n(.*?)```)?", readme, re.S)
        self.assertEqual(len(programs), 3)
        (self.app / "formula.cnf").write_text("p cnf 2 1\n1 2 0\n")
        for source, expected in programs:
            self.assertEqual(self.output(source, cwd=self.app), expected)
        (self.app / "formula.cnf").write_text("p cnf 2 1\n1 2\n")
        damaged = [self.output(source, cwd=self.app) for source, _ in programs if "formula.cnf" in source]
        self.assertEqual(damaged, ['["line 2: the last clause does not end with 0"]\n'])

    def test_readme_options(self):
        """The README's table has every option, with its default."""
        rows = re.findall(r"(?m)^\| `(\w+)` \| `([^`]+)` \|", (ROOT / "README.md").read_text())
        defaults = json.loads(self.output(
            "import eigenminisat\nprint of (json_encode of (eigenminisat.cdcl_default_options of null))\n"))
        self.assertEqual({name: json.loads(value) for name, value in rows}, defaults)

    def test_readme_functions(self):
        readme = (ROOT / "README.md").read_text()
        table = set(re.findall(r"`(\w+) of ", "\n".join(re.findall(r"(?m)^\| `\w+ of .*", readme))))
        self.assertEqual(table, PUBLIC)


class CommandLineExample(unittest.TestCase):
    def test_readme_command(self):
        readme = (ROOT / "README.md").read_text()
        command = re.search(r"(?m)^eigenscript (minisat\.eigs --model \S+)$", readme)[1].split()
        expected = re.search(r"This prints:\n\n```\n(.*?)```", readme, re.S)[1]
        done = subprocess.run([EIGS, *command], cwd=ROOT, capture_output=True, text=True, timeout=60)
        without_times = [re.sub(r"seconds=\S+", "seconds=", text) for text in (done.stdout, expected)]
        self.assertEqual(*without_times)


class OneText(unittest.TestCase):
    """EigenOS builds int_vector.eigs + lib/solver.eigs + a window into one
    file for a runtime without a file system."""

    def sandboxed(self, source):
        """Run a source text where files and other host functions are refused."""
        with tempfile.TemporaryDirectory(prefix="eigenminisat-embed-") as directory:
            directory = Path(directory)
            (directory / "source.txt").write_text(source)
            (directory / "host.eigs").write_text(
                f'local source is read_text of "{directory / "source.txt"}"\n'
                "print of (json_encode of (sandbox_run of [source, 1000000, 200000000]))\n")
            done = run(directory / "host.eigs", directory)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return json.loads(done.stdout)

    def test_runs_without_files(self):
        solver = (ROOT / "lib/solver.eigs").read_text()
        host = """
define php(pigeons, holes) as:
    local clauses is [[p * holes + h + 1 for h in range of holes] for p in range of pigeons]
    for h in range of holes:
        for b in range of pigeons:
            for a in range of b:
                append of [clauses, [-(a * holes + h + 1), -(b * holes + h + 1)]]
    return clauses
local steps is 0
local session is cdcl_begin of [20, php of [5, 4], null]
loop while (cdcl_step of [session, 6]) == "RUNNING":
    steps += 1
local proved is solve_cnf_cdcl of [2, [[1, 2], [-1, 2], [1, -2], [-1, -2]], {"proof": true}]
return [session.status, steps > 0, session.stats.conflicts > 0, session.stats.decisions > 0, session.stats.learnts > 0, proved.proof]
"""
        done = self.sandboxed(solver + host)
        self.assertEqual(done, {"ok": True, "result": ["UNSAT", True, True, True, True, "-1 0\n0\n"]})
        planted = self.sandboxed('load_file of "lib/dimacs.eigs"\n' + solver + host)
        self.assertEqual((planted["ok"], planted["error"]["kind"]), (False, "sandbox"))

    def test_defines_only_its_own_names(self):
        """At the top level there are functions and constants, all public or
        marked as internal, and nothing that runs."""
        for file, prefixes in (("lib/solver.eigs", ("_cdcl_", "_CDCL_")), ("lib/dimacs.eigs", ("_dimacs_", "_DIMACS_"))):
            for line in (ROOT / file).read_text().splitlines():
                if not line or line[0] in " #]":
                    continue
                name = re.match(r"define (\w+)\(|(\w+) is (?:[\w.]+|\[)$", line)
                self.assertTrue(name, f"{file}: {line}")
                name = name[1] or name[2]
                self.assertTrue(name in PUBLIC or name.startswith(prefixes), f"{file}: {line}")

    def test_functions_declare_their_variables(self):
        """Without `local` an assignment changes a variable of that name at the
        top level of the file, here that of the program around it."""
        for path in sorted([*(ROOT / "lib").glob("*.eigs"), ROOT / "minisat.eigs", ROOT / "eigenminisat.eigs"]):
            declared = set()
            for number, line in enumerate(path.read_text().splitlines(), 1):
                if line.startswith("define "):
                    declared = set(re.findall(r"(\w+)(?: is [^,)]+)?[,)]", line[line.index("("):]))
                elif line.startswith(" ") and not line.lstrip().startswith("#"):
                    declared.update(re.findall(r"\b(?:local|for|catch) (\w+)", line))
                    for name in assigned(line):
                        self.assertIn(name, declared, f"{path.name}:{number}: {line.strip()}")
        for line in ("x is 1", "x += 1", "x //= 2", "x <<= 1", "x ^= y", "[x, y] is pair"):
            self.assertEqual(assigned("    " + line), ["x", "y"] if "," in line else ["x"], line)
        for line in ("x.y is 1", "x[0] is 1", "if x <= 1:", "print of x", "local x is 1"):
            self.assertEqual(assigned("    " + line), [], line)


if __name__ == "__main__":
    unittest.main()
