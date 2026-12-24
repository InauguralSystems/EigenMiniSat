#!/usr/bin/env python3
"""The rules the workflows must keep (#147, #148), and the scripts that ci.yml
calls: a test that no longer runs, or can no longer fail, must not go unnoticed.

Every rule is a function from the text of a workflow, or from {name: text} of
all of them, to a list of problems. The files must give none, and each rule has
planted faults that must give one: a rule that no longer matches anything fails.
"""
import ast
import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from fnmatch import fnmatch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = {path.name: path.read_text() for path in sorted((ROOT / ".github/workflows").iterdir())}
# These build and run other people's programs; scorecard.yml only reports.
BUILD = {name: text for name, text in WORKFLOWS.items() if name != "scorecard.yml"}
SHA = r"[0-9a-f]{40}"


def drat_trim_pins(text):
    """Commits a workflow checks drat-trim out at, one entry per clone."""
    clones = len(re.findall(r"git clone [^\n]*marijnheule/drat-trim", text))
    pins = re.findall(rf"git -C /tmp/drat-trim checkout --detach ({SHA})$", text, re.M)
    return pins + ["unpinned"] * (clones - len(pins))


def drat_trim_problems(workflows):
    """The same commit of drat-trim must judge every refutation."""
    pins = {name: drat_trim_pins(text) for name, text in workflows.items()}
    problems = [f"{name}: need exactly one pinned drat-trim checkout, got {found}" for name, found in pins.items()
                if len(found) > 1 or "unpinned" in found]
    if not problems and len({found[0] for found in pins.values() if found}) != 1:
        problems.append(f"need one drat-trim commit, got {pins}")
    return problems


def eigenscript_problems(workflows):
    """ci.yml names the version of EigenScript, and the others read it there."""
    problems = []
    for name, text in workflows.items():
        clones = re.findall(r"git clone --branch (\S+) --depth 1 https://github.com/InauguralSystems/EigenScript.git", text)
        literal = [version for version in clones if re.fullmatch(r"v\d+\.\d+\.\d+", version)]
        if name == "ci.yml" and (len(clones), len(literal)) != (1, 1):
            problems.append(f"{name}: need exactly one clone of an EigenScript release, got {clones}")
        elif name != "ci.yml" and (literal or clones and ".github/workflows/ci.yml" not in text):
            problems.append(f"{name}: does not take the EigenScript version from ci.yml, got {clones}")
    return problems


def uses_problems(text):
    """Every action is named by commit, with the version beside it for a reader."""
    return [line.strip() for line in text.splitlines()
            if re.match(r"\s*(- )?uses:", line)
            and not re.match(rf"\s*(- )?uses: [\w./-]+@{SHA}  # v\d+(\.\d+)*$", line)]


def checkout_problems(text):
    """No checkout may leave the job's token in .git/config for later steps."""
    steps = re.split(r"\n(?=      - )", text)
    return [step.strip().splitlines()[0] for step in steps
            if "uses: actions/checkout@" in step and "persist-credentials: false" not in step]


def permission_problems(text):
    """The workflow token reads the repository and nothing else."""
    block = re.search(r"^permissions:\n((?:  \S.*\n)+)", text, re.M)
    problems = [] if block and block.group(1) == "  contents: read\n" else ["top-level permissions are not contents: read"]
    return problems + [line.strip() for line in text.splitlines() if re.search(r":\s*write(-all)?\s*$", line)]


def jobs(text):
    """{name: its lines} for every job of a workflow."""
    parts = re.split(r"^  ([\w-]+):\n", text[text.index("\njobs:\n") + 7:], flags=re.M)
    return dict(zip(parts[1::2], parts[2::2]))


def steps(job):
    """The steps of a job, each as {key: value}."""
    found = []
    for step in re.split(r"^      - ", re.sub(r"(?m)^ *#.*\n", "", job), flags=re.M)[1:]:
        found.append(dict(part.split(":", 1) for part in re.split(r"^ {8}(?=\w)", step, flags=re.M)))
    return found


def script(step):
    """What a step runs, without the indentation."""
    return textwrap.dedent(step.get("run", "").removeprefix(" |\n")).strip()


# What has to pass before a merge, each as a step of its own.
GATE = {
    "harness": ["python3 -m unittest discover -s benchmarks -p 'test_*.py' -v"],
    "solver": [
        """rc=0
for f in *.eigs lib/*.eigs tests/*.eigs benchmarks/*.eigs; do
  eigenscript --lint "$f" || rc=1
done
exit "$rc\"""",
        "tests/run_smoke.sh",
        "tests/run_proof_check.sh",
        "eigenscript minisat.eigs --proof-bench --size 1"],
    "test": ['test "$RESULTS" = "success success"'],
}


def missing_tests(ci):
    """Every command of the gate runs for every pull request, whatever happens."""
    problems = []
    if not re.search(r"^  pull_request:\n    branches: \[main\]\n(?!    )", ci, re.M):
        problems.append("ci.yml does not run for every pull request")
    for job, commands in GATE.items():
        always = [script(step) for step in steps(jobs(ci).get(job, "")) if "if" not in step]
        problems += [f"{job} does not always run: {command}" for command in commands if command not in always]
    return problems


def missing_fuzzers(text):
    """fuzz.yml runs every fuzzer and every check of tests/ each week, and first
    shows that the fuzzers can fail."""
    problems = [] if re.search(r"^  schedule:\n    - cron: ", text, re.M) else ["fuzz.yml has no schedule"]
    lines = [line for job in jobs(text).values() for step in steps(job)
             if step.get("if", "").strip() in ("", "success() || failure()") for line in script(step).splitlines()]
    for path in sorted((ROOT / "tests").glob("fuzz_*.*")) + sorted((ROOT / "tests").glob("check_*.*")):
        # nothing after the command that would hide its exit status
        runs = [line for line in lines if re.match(rf"\w+ tests/{path.name}(?: [^|;&]*)?$", line)]
        if all("--selftest" in line for line in runs):
            problems.append(f"{path.name} does not run")
        if path.name.startswith("fuzz_") and path.suffix == ".py" and not any("--selftest" in line for line in runs):
            problems.append(f"{path.name} does not look for planted faults")
    return problems


def script_problems(text):
    """Nothing that someone else writes, such as the title of a pull request, may
    become part of a script, and no job may see a secret."""
    problems = [word for word in ("pull_request_target", "workflow_run", "secrets.", "secrets:") if word in text]
    return problems + [f"${{{{ in: {step['name'].strip()}" for job in jobs(text).values() for step in steps(job)
                       if "${{" in script(step)]


def loaded_by(name):
    """The repository's files that one of its Python or EigenScript files loads."""
    path = ROOT / name
    files = []
    if path.suffix == ".py":
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                modules = [node.module] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names]
                files += [place / f"{module}.py" for module in modules for place in (path.parent, ROOT / "benchmarks")]
    elif path.suffix == ".eigs":
        for file, module in re.findall(r'^\s*(?:load_file of "([^"]+)"|import (\w+))', path.read_text(), re.M):
            # EigenScript looks beside the file that loads, then in the project's root, and
            # for a module also in lib/. A module that is in neither is its own.
            found = [place / wanted for wanted in ([file] if file else [f"{module}.eigs", f"lib/{module}.eigs"])
                     for place in (path.parent, ROOT) if (place / wanted).is_file()]
            if file and not found:
                raise AssertionError(f"{name} loads {file}, which is not there")
            files += found[:1]
    return {file.resolve().relative_to(ROOT).as_posix() for file in files if file.is_file()}


def named_in(name):
    """The repository's files that a Python file names, each in a string of its
    own, or that a list names."""
    path = ROOT / name
    words = []
    if path.suffix == ".py":
        words = [node.value for node in ast.walk(ast.parse(path.read_text()))
                 if isinstance(node, ast.Constant) and isinstance(node.value, str) and "\n" not in node.value]
    elif path.suffix == ".txt":
        words = re.findall(r"[\w./-]+", path.read_text())
    return {word for word in words if word and len(word) < 200 and (ROOT / word).is_file()}


def path_problems(text):
    """fuzz.yml runs for every file that its jobs read, and for no others."""
    read = {".github/workflows/fuzz.yml"}
    for job in jobs(text).values():
        read |= {word for step in steps(job) for word in re.findall(r"[\w.][\w./-]*", script(step))
                 if (ROOT / word).is_file()}
    pending = list(read)
    while pending:
        name = pending.pop()
        new = (loaded_by(name) | named_in(name)) - read
        read |= new
        pending += new
    listed = re.search(r"\n  pull_request:\n    branches: \[main\]\n    paths:\n((?:      - .+\n)+)", text)
    listed = re.findall(r"- (.+)", listed[1])
    return ([f"does not run for {name}" for name in sorted(read) if not any(fnmatch(name, path) for path in listed)]
            + [f"does not read {path}" for path in listed if not any(fnmatch(name, path) for name in read)])


def gate_problems(ci):
    """main requires only the check "test", so that job stands for all others."""
    found = jobs(ci)
    needs = re.search(r"^    needs: \[(.*)\]$", found.get("test", ""), re.M)
    needs = needs[1].split(", ") if needs else []
    problems = [f"test does not wait for {name}" for name in found if name != "test" and name not in needs]
    if "    if: always()\n" not in found.get("test", ""):
        problems.append("test is skipped, which counts as passed, when another job fails")
    if f'test "$RESULTS" = "{" ".join(["success"] * len(needs))}"' not in found.get("test", ""):
        problems.append("test does not check that every job succeeded")
    return problems


def solver_cache_problems(text):
    """Kissat and CaDiCaL are cached by commit, and a restored build is still checked."""
    problems = []
    for name in ("kissat", "cadical"):
        variable = f"{name.upper()}_SHA"
        if len(re.findall(rf"^      {variable}: {SHA}$", text, re.M)) != 1:
            problems.append(f"{variable} is not one commit in the job's env")
        step = re.search(rf"path: /tmp/{name}\n\s+key: (.+)\n", text)
        if not step or f"${{{{ env.{variable} }}}}" not in step.group(1):
            problems.append(f"the {name} cache key does not name {variable}")
        if "restore-keys" in text:
            problems.append("restore-keys would accept a build of another commit")
        head = f'test "$(git -C /tmp/{name} rev-parse HEAD)" = "${variable}"'
        version = f'test "$(/tmp/{name}/build/{name} --version)" = '
        build = re.search(rf"\n      - name: Build {name}\b.*?(?=\n      - name:|\Z)", text, re.S | re.I)
        lines = build.group(0).splitlines() if build else []
        # Outside the `if` that skips a cached build, so a hit runs them too.
        for check in (head, version):
            if not any(line.startswith("          " + check) for line in lines):
                problems.append(f"{name}: a restored build is not checked with {check}")
    return problems


class WorkflowTests(unittest.TestCase):
    ci = WORKFLOWS["ci.yml"]
    competition = WORKFLOWS["competition.yml"]
    fuzz = WORKFLOWS["fuzz.yml"]

    def replace(self, text, old, new):
        self.assertIn(old, text, "the plant no longer applies")
        return text.replace(old, new, 1)

    def test_one_drat_trim_commit(self):
        self.assertEqual(drat_trim_problems(BUILD), [])
        pin = drat_trim_pins(self.ci)[0]
        other = {**BUILD, "ci.yml": self.replace(self.ci, pin, pin[::-1])}
        self.assertRegex(drat_trim_problems(other)[0], "^need one drat-trim commit")
        unpinned = {**BUILD, "ci.yml": self.replace(self.ci, f"git -C /tmp/drat-trim checkout --detach {pin}", "true")}
        self.assertRegex(drat_trim_problems(unpinned)[0], "^ci.yml: .*unpinned")
        branch = {**BUILD, "competition.yml": self.replace(self.competition, pin, "master")}
        self.assertRegex(drat_trim_problems(branch)[0], "^competition.yml: .*unpinned")
        gone = {name: text.replace("drat-trim", "gone") for name, text in BUILD.items()}
        self.assertRegex(drat_trim_problems(gone)[0], "^need one drat-trim commit")

    def test_one_eigenscript_version(self):
        self.assertEqual(eigenscript_problems(BUILD), [])
        clone = "git clone --branch v1.2.3 --depth 1 https://github.com/InauguralSystems/EigenScript.git /tmp/e"
        for name in BUILD:
            with self.subTest(workflow=name):
                self.assertEqual(len(eigenscript_problems({**BUILD, name: BUILD[name] + clone})), 1)
        branch = re.sub(r"--branch v[0-9.]+ --depth", "--branch main --depth", self.ci)
        self.assertEqual(len(eigenscript_problems({**BUILD, "ci.yml": branch})), 1)

    def test_every_action_is_pinned_by_commit(self):
        for name, text in WORKFLOWS.items():
            with self.subTest(workflow=name):
                self.assertIn("uses:", text)
                self.assertEqual(uses_problems(text), [])
        for plant in ("actions/checkout@v7.0.1", "actions/checkout@main", f"actions/checkout@{'a' * 40}"):
            with self.subTest(plant=plant):
                line = f"      - uses: {plant}"
                self.assertEqual(uses_problems(self.ci + line + "\n"), [line.strip()])

    def test_no_checkout_keeps_the_token(self):
        for name, text in WORKFLOWS.items():
            with self.subTest(workflow=name):
                self.assertIn("uses: actions/checkout@", text)
                self.assertEqual(checkout_problems(text), [])
        plant = self.replace(self.ci, "          persist-credentials: false\n", "          fetch-depth: 1\n")
        self.assertEqual(len(checkout_problems(plant)), 1)

    def test_the_token_can_only_read(self):
        for name, text in BUILD.items():
            with self.subTest(workflow=name):
                self.assertEqual(permission_problems(text), [])
        self.assertTrue(permission_problems(self.replace(self.ci, "permissions:\n  contents: read\n", "")))
        self.assertTrue(permission_problems(self.replace(self.ci, "  contents: read\n", "  contents: write\n")))
        self.assertTrue(permission_problems(self.replace(self.ci, "  contents: read\n",
                                                         "  contents: read\n  issues: write\n")))
        job = self.replace(self.ci, "  test:\n", "  test:\n    permissions:\n      contents: write\n")
        self.assertEqual(permission_problems(job), ["contents: write"])

    def test_a_failed_job_blocks_a_merge(self):
        self.assertEqual(gate_problems(self.ci), [])
        added = self.replace(self.ci, "\n  solver:\n", "\n  extra:\n    runs-on: x\n\n  solver:\n")
        self.assertEqual(gate_problems(added), ["test does not wait for extra"])
        skipped = self.replace(self.ci, "    if: always()\n", "")
        self.assertRegex(gate_problems(skipped)[0], "^test is skipped")
        fewer = self.replace(self.ci, '"success success"', '"success"')
        self.assertEqual(gate_problems(fewer), ["test does not check that every job succeeded"])

    def test_every_test_runs_before_a_merge(self):
        self.assertEqual(missing_tests(self.ci), [])
        for old, new, problem in (
            ("run: tests/run_smoke.sh", "run: tests/run_smoke.sh || true", "solver does not always run: tests/run_smoke.sh"),
            ("run: tests/run_proof_check.sh", "if: github.event_name == 'push'\n        run: tests/run_proof_check.sh",
             "solver does not always run: tests/run_proof_check.sh"),
            ("run: tests/run_proof_check.sh", "run: tests/run_proof_check.sh\n        if: false",
             "solver does not always run: tests/run_proof_check.sh"),
            ("run: eigenscript", "run: \"true\" # eigenscript",
             "solver does not always run: eigenscript minisat.eigs --proof-bench --size 1"),
            ('exit "$rc"', "exit 0", "solver does not always run: rc=0"),
            ("lib/*.eigs ", "", "solver does not always run: rc=0"),
            ("-s benchmarks", "-s tests", "harness does not always run: python3"),
            ('run: test "$RESULTS" = "success success"', 'run: test "$RESULTS" = "success success" || true',
             'test does not always run: test "$RESULTS"'),
            ("  pull_request:\n    branches: [main]\n", "  pull_request:\n    branches: [main]\n    paths: [lib/**]\n",
             "ci.yml does not run for every pull request"),
        ):
            with self.subTest(plant=new):
                problems = missing_tests(self.replace(self.ci, old, new))
                self.assertEqual(len(problems), 1, problems)
                self.assertTrue(problems[0].startswith(problem), problems)

    def test_every_fuzzer_runs_and_can_fail(self):
        self.assertEqual(missing_fuzzers(self.fuzz), [])
        for old, new, problem in (
            ("          python3 tests/fuzz_dimacs.py 0 200 --selftest\n", "",
             "fuzz_dimacs.py does not look for planted faults"),
            ('run: python3 tests/fuzz_policy.py "$SEED" $((40 * ROUNDS))', "run: echo", "fuzz_policy.py does not run"),
            ("run: python3 tests/check_speed.py", "run: python3 tests/check_speed.py || true",
             "check_speed.py does not run"),
            ("run: python3 tests/check_speed.py", "if: false\n        run: python3 tests/check_speed.py",
             "check_speed.py does not run"),
            ("  schedule:\n    - cron: '41 6 * * 1'\n", "", "fuzz.yml has no schedule"),
        ):
            with self.subTest(plant=new):
                self.assertEqual(missing_fuzzers(self.replace(self.fuzz, old, new)), [problem])

    def test_fuzz_yml_runs_for_what_its_jobs_read(self):
        self.assertEqual(path_problems(self.fuzz), [])
        without = self.replace(self.fuzz, "      - lib/**\n", "")
        self.assertIn("does not run for lib/solver.eigs", path_problems(without))
        more = self.replace(self.fuzz, "      - lib/**\n", "      - lib/**\n      - docs/**\n")
        self.assertEqual(path_problems(more), ["does not read docs/**"])

    def test_scripts_hold_no_foreign_text_and_no_secret(self):
        for name, text in BUILD.items():
            with self.subTest(workflow=name):
                self.assertEqual(script_problems(text), [])
        for old, new, problem in (
            ("  pull_request:\n", "  pull_request_target:\n", "pull_request_target"),
            ("run: tests/run_smoke.sh", 'run: echo "${{ github.event.pull_request.title }}"',
             "${{ in: Run the tests and one round of the benchmarks"),
            ("PYTHONDONTWRITEBYTECODE: '1'", "KEY: ${{ secrets.KEY }}", "secrets."),
        ):
            with self.subTest(plant=new):
                self.assertEqual(script_problems(self.replace(self.ci, old, new)), [problem])

    def test_scorecard_writes_only_its_report(self):
        text = WORKFLOWS["scorecard.yml"]
        self.assertIn("\npermissions: read-all\n", text)
        self.assertEqual(re.findall(r"([\w-]+): write", text), ["security-events", "id-token"])

    def test_no_step_may_fail_unnoticed_or_hang(self):
        for name, text in BUILD.items():
            self.assertNotIn("continue-on-error", text, name)
            for job, lines in jobs(text).items():
                self.assertRegex(lines, r"(?m)^    timeout-minutes: \d+$", f"{name}: {job}")

    def test_cached_solvers_are_keyed_and_checked_by_commit(self):
        self.assertEqual(solver_cache_problems(self.competition), [])
        for name in ("kissat", "cadical"):
            variable = f"{name.upper()}_SHA"
            with self.subTest(solver=name):
                key = self.replace(self.competition, f"${{{{ env.{variable} }}}}", "v1")
                self.assertEqual(solver_cache_problems(key), [f"the {name} cache key does not name {variable}"])
                head = f'          test "$(git -C /tmp/{name} rev-parse HEAD)" = "${variable}"\n'
                unchecked = self.replace(self.competition, head, "")
                self.assertEqual(len(solver_cache_problems(unchecked)), 1)
                inside = self.replace(self.competition, head, "  " + head)
                self.assertEqual(len(solver_cache_problems(inside)), 1)
        fallback = self.replace(self.competition, "          key: kissat-", "          restore-keys: kissat-\n          key: kissat-")
        self.assertIn("restore-keys would accept a build of another commit", solver_cache_problems(fallback))


class ScriptTests(unittest.TestCase):
    """tests/run_*.sh with stand-ins for the programs that they call."""

    def calls(self, name, fail_at=0, how="exit 1", **variables):
        """(exit status, calls) of a script when call number `fail_at` ends with `how`."""
        with tempfile.TemporaryDirectory(prefix="eigenminisat-scripts-") as directory:
            log = Path(directory, "log")
            for program in ("eigenscript", "python3", "drat-trim"):
                Path(directory, program).write_text(
                    f'#!/bin/bash\necho "${{0##*/}} $*${{EIGENSCRIPT_BIN:+ with $EIGENSCRIPT_BIN}}" >> "{log}"\n'
                    f'[ $(wc -l < "{log}") != {fail_at} ] || {how}\necho X_ALL_PASS\n')
                Path(directory, program).chmod(0o755)
            Path(directory, "other").mkdir()
            for program in ("eigenscript", "drat-trim"):
                Path(directory, "other", f"my-{program}").symlink_to(Path(directory, program))
            env = {**os.environ, "PATH": f"{directory}:{os.environ['PATH']}"}
            for variable in ("EIGENSCRIPT_BIN", "DRAT_TRIM"):
                env.pop(variable, None)
            done = subprocess.run([ROOT / "tests" / name], cwd=directory, env={**env, **variables},
                                  capture_output=True, text=True)
            return done.returncode, log.read_text().splitlines() if log.exists() else done.stderr

    def test_every_step_runs_and_counts(self):
        smoke, proofs = self.calls("run_smoke.sh"), self.calls("run_proof_check.sh")
        self.assertEqual((smoke[0], proofs[0]), (0, 0))
        words = " ".join(smoke[1] + proofs[1]).replace("tests/", "").split()
        names = [path.name for pattern in ("test_*", "fuzz_*") for path in (ROOT / "tests").glob(pattern)]
        names += re.findall(r'"(--[\w-]*bench)": run_', (ROOT / "minisat.eigs").read_text())
        # these two take longer: fuzz.yml runs the one, and ci.yml the other
        for name in set(names) ^ {"fuzz_policy.py", "--proof-bench"}:
            self.assertEqual(words.count(name), 1, name)
        for name, (_, calls) in (("run_smoke.sh", smoke), ("run_proof_check.sh", proofs)):
            for number, call in enumerate(calls, 1):
                with self.subTest(script=name, fails=call):
                    status, seen = self.calls(name, number)
                    self.assertNotEqual(status, 0)
                    self.assertEqual(seen, calls[:number])

    def test_programs_named_in_variables(self):
        """A path counts from where the script was called."""
        status, calls = self.calls("run_smoke.sh", EIGENSCRIPT_BIN="other/my-eigenscript")
        self.assertEqual(status, 0)
        self.assertRegex(calls[0], "^my-eigenscript tests/")
        self.assertEqual(self.calls("run_smoke.sh", EIGENSCRIPT_BIN=shutil.which("false"))[0], 1)
        status, calls = self.calls("run_smoke.sh", EIGENSCRIPT_BIN="other/none")
        self.assertEqual(status, 3)
        self.assertRegex(calls, "other/none not found. ")
        status, calls = self.calls("run_proof_check.sh", DRAT_TRIM="other/my-drat-trim", EIGENSCRIPT_BIN="other/some")
        self.assertEqual(status, 0)
        self.assertRegex(calls[0], "^python3 .* with /.*/other/some$")
        status, calls = self.calls("run_proof_check.sh", DRAT_TRIM="other/none")
        self.assertEqual(status, 3)
        self.assertRegex(calls, "^drat-trim not found. ")

    def test_a_test_that_stops_early_fails(self):
        first = self.calls("run_smoke.sh")[1][0]
        self.assertRegex(first, r"^eigenscript tests/test_\w+\.eigs$")
        self.assertEqual(self.calls("run_smoke.sh", 1, "exit 0"), (1, [first]))


if __name__ == "__main__":
    unittest.main()
