#!/usr/bin/env python3
"""Compare lib/dimacs.eigs with an independent DIMACS reader.

    python3 tests/fuzz_dimacs.py [SEED [COUNT]] [--jobs N] [--selftest]

Each case is a random formula written with random formatting, then damaged in
random places. Both readers must agree on whether the file is well-formed, on
the formula if it is, and on the line of the first problem if it is not. The
EigenScript reader takes the text in pieces; every case runs with several
piece sizes, so that every kind of text meets a piece boundary.

--selftest plants faults in a copy of the reader, which this must find.
"""
import json
import random
import re
import subprocess
import sys

from support import EIGS, ROOT, fuzz, random_clause

PIECES = [1, 7, 40, 65536]
INTEGER = re.compile(rb"[+-]?[0-9]+\Z")

DRIVER = f"""
load_file of "{ROOT / "lib/dimacs.eigs"}"
for size in {PIECES}:
    _DIMACS_STEP is size
    local cnf is parse_dimacs_file of (args of null)[0]
    if cnf.ok:
        cnf.clauses is clause_lists of cnf.clauses
    print of (json_encode of cnf)
"""


def words(line):
    return [w for w in re.split(rb"[ \t\v\f\r]+", line) if w]


def reference(data):
    """(True, nvars, clauses) or (False, line of the first problem)."""
    if b"\0" in data:
        return False, 1
    lines = data.split(b"\n")
    if lines[-1] == b"":
        lines.pop()
    at = 0
    while at < len(lines) and (not words(lines[at]) or words(lines[at])[0].startswith(b"c")):
        at += 1
    if at == len(lines):
        return False, max(1, len(lines))
    head = words(lines[at])
    if len(head) != 4 or head[:2] != [b"p", b"cnf"] or not all(INTEGER.match(w) for w in head[2:]):
        return False, at + 1
    nvars, declared = int(head[2]), int(head[3])
    if nvars < 0 or declared < 0 or nvars >= 2**63 or declared >= 2**63:
        return False, at + 1
    literals = []
    for number, line in enumerate(lines[at + 1:], at + 2):
        w = words(line)
        if not w or w[0].startswith(b"c"):
            continue
        if w == [b"%"]:
            rest = [words(line) for line in lines[number:]]
            if [word for w in rest if not (w and w[0].startswith(b"c")) for word in w] not in ([], [b"0"]):
                return False, number
            break
        if w[0] == b"p":
            return False, number
        for word in w:
            if not INTEGER.match(word) or not -2**63 <= int(word) < 2**63:
                return False, number
            literals.append((int(word), number))
    # the order in which the other reader looks for these problems
    for value, number in literals:
        if abs(value) > nvars:
            return False, number
    if literals and literals[-1][0] != 0:
        return False, literals[-1][1]
    clauses, clause = [], []
    for value, _ in literals:
        if value:
            clause.append(value)
        else:
            clauses.append(clause)
            clause = []
    if len(clauses) != declared:
        return False, at + 1
    return True, nvars, clauses


def random_text(rng):
    nvars = rng.randint(1, 12)
    clauses = [random_clause(rng, nvars, rng.randint(1, 4)) for _ in range(rng.randint(0, 12))]
    end = rng.choice(["\n", "\n", "\n", "\r\n"])
    blank = rng.choice([" ", " ", "  ", "\t", " \t "])
    out = []
    comment = rng.choice([0, 0.1, 0.3])
    # longer than the pieces it is read in, and its numbers would be literals
    long = blank.join(["c"] + [str(rng.randint(-9, 99)) for _ in range(rng.randint(10, 40))])
    for _ in range(rng.choice([0, 0, 1, 3])):
        out.append(rng.choice(["c", "c a comment 1 2 0", "  c indented", "", "cnf 1 2", long]))
    # sometimes one clause more than there are
    out.append(blank.join(["p", "cnf", str(nvars), str(len(clauses) + (rng.random() < 0.05))]))
    for clause in clauses:
        if rng.random() < comment:
            out.append(rng.choice(["c 5 0", "c", " c 1 0", "", long, "  " + long]))
        text = blank.join(map(str, clause + [0]))
        if rng.random() < 0.1:
            text = text.replace(blank, end)
        if rng.random() < 0.1:
            text = rng.choice([" ", "\t"]) + text + rng.choice([" ", ""])
        if rng.random() < 0.1 and not out[-1].lstrip().startswith(("c", "p")):
            out[-1] += blank + text
        else:
            out.append(text)
    if rng.random() < 0.15:
        out += rng.choice([["%", "0", ""], ["%", "0"], ["%"], ["%", "0 0"], ["%", "0", "1 0"],
                           ["%", "c", "0"], ["%", "0", "  c 1 0"], ["%", "0", "1 c"], ["% 0"], ["%\t0", ""]])
    return (end.join(out) + rng.choice([end, end, ""])).encode()


def damaged(rng, data):
    for _ in range(rng.choice([0, 0, 1, 1, 2, 4])):
        # 6 and 7 make what a reader of long lines in pieces can get wrong
        kind = rng.choice([0, 1, 2, 3, 4, 5, 5, 6, 6, 7, 7])
        at = rng.randrange(len(data) + 1)
        lines = data.split(b"\n")
        if kind <= 1:
            data = data[:at] + rng.choice([
                b"-", b"+", b"0", b"7", b" ", b"\n", b"%", b"\n%\n", b"c", b"p", b"x", b".", b"\f", b"\v", b"\r",
                b"\0", b"\xff", b"\n0\n", b" 0 ", b"99999999999999999999", b"-9223372036854775808 ",
                b"\np cnf 3 3\n", b"\nc", b"1e3", b"00", b"-0", b" c1 ", b"% ", b"\n% 0\n"]) + data[at:]
        elif kind == 2:
            data = data[:at] + data[at + rng.choice([1, 1, 2, 5]):]
        elif kind == 3:
            data = data[:at]
        elif kind == 4:
            lines.insert(rng.randrange(len(lines) + 1), rng.choice(lines))
            data = b"\n".join(lines)
        elif kind == 5:
            lines.pop(rng.randrange(len(lines)))
            data = b"\n".join(lines)
        elif kind == 6:
            # a word that begins with c, after a blank within a line of literals
            blanks, start = [], 0
            for line in lines:
                if line.strip()[:1] not in (b"", b"c", b"p", b"%"):
                    blanks += [start + i + 1 for i in range(len(line) - 1) if line[i] in b" \t" and line[i + 1] not in b" \t\r"]
                start += len(line) + 1
            if blanks:
                at = rng.choice(blanks)
                data = data[:at] + rng.choice([b"c", b"c1", b"cx", b"c-2", b"cnf"]) + rng.choice([b" ", b"\t"]) + data[at:]
        else:
            # a last line that begins with % but goes on
            data = data.rstrip(b"\r\n") + rng.choice([b"\n", b"\r\n"]) + rng.choice([
                b"% 0", b"%\t0", b"% 0 0", b"%  1", b"% x", b"%  c 1"]) + rng.choice([b"", b"\n", b"  \n", b"\n0\n"])
    return data


def check(seed, directory, seen):
    rng = random.Random(seed)
    data = damaged(rng, random_text(rng))
    (directory / "formula.cnf").write_bytes(data)
    (directory / "read.eigs").write_text(DRIVER)
    done = subprocess.run([EIGS, str(directory / "read.eigs"), str(directory / "formula.cnf")],
                          capture_output=True, text=True, timeout=60)
    answers = done.stdout.splitlines()
    if done.returncode or len(answers) != len(PIECES):
        return [f"the reader failed: {done.stderr[:300]}"]
    expected = reference(data)
    seen["well_formed" if expected[0] else "damaged"] += 1
    problems = []
    for size, line in zip(PIECES, answers):
        cnf = json.loads(line)
        if cnf["ok"]:
            got = True, cnf["nvars"], cnf["clauses"]
            same = got == expected and cnf["nclauses"] == len(cnf["clauses"]) and cnf["errors"] == []
        else:
            got = False, int(re.match(r"line (\d+): ", cnf["errors"][0])[1])
            same = got == expected and cnf["clauses"] is None
        if not same:
            problems.append(f"in pieces of {size}: want {expected}, got {got} {cnf['errors']}")
    return problems


# (what it breaks, file, text in it, its replacement)
PLANTS = [
    ("negative literals lose their sign", "lib/dimacs.eigs",
     "buf_from_list of found", "buf_from_list of [abs of x for x in found]"),
    ("a file with too few clauses is accepted", "lib/dimacs.eigs",
     "    elif nclauses != header.nclauses:\n", "    elif nclauses > header.nclauses:\n"),
    ("the line numbers of errors are one too high", "lib/dimacs.eigs",
     "    local line is 1\n", "    local line is 2\n"),
    ("a piece of the text can end within a line", "lib/dimacs.eigs",
     'stop is index_of of [text, "\\n", stop]', "stop is stop + 1"),
    ("a long line is cut within a word", "lib/dimacs.eigs",
     "stop is _dimacs_blank_after of [text, from + _DIMACS_STEP, line_end]", "stop is from + _DIMACS_STEP"),
    ("the rest of a long comment is read", "lib/dimacs.eigs",
     "                from is line_end + 1\n                line_end is -1\n", "                line_end is line_end\n"),
    ("a line that goes on is read for comments", "lib/dimacs.eigs",
     "                words is scan_int_tokens of line\n", '                words is scan_int_tokens of [line, "c"]\n'),
    ("a long line that begins with % is taken for the end", "lib/dimacs.eigs",
     'whole is (trim of (_dimacs_blanks of text[(offset - 1):cut_end])) == ""', "whole is true"),
]

if __name__ == "__main__":
    sys.exit(fuzz(check, 400, ["well_formed", "damaged"], PLANTS))
