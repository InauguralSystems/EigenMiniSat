"""What the benchmark harnesses share: running a solver as an outside process,
and reading what it reports.

Linux only: a deadline arrives as a signal and leaves waitpid blocking, so the
wall time of a millisecond run is not rounded to a polling interval.
"""
import hashlib
import http.client
import json
import math
import os
import re
import shutil
import signal
import subprocess
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXIT_CODE = {"SATISFIABLE": 10, "UNSATISFIABLE": 20, "UNKNOWN": 0}


class Failure(RuntimeError):
    pass


class ProcessCancelled(Exception):
    pass


def require(condition, message):
    if not condition:
        raise Failure(message)


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def fetch(url, path, timeout):
    """Download a file and return its headers. OSError unless all of it arrives."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response, open(path, "wb") as out:
            shutil.copyfileobj(response, out, 1 << 20)
            headers = response.headers
    except http.client.HTTPException as error:
        raise OSError(f"{type(error).__name__}: {error}") from error
    # A connection that breaks off looks like the end of the file.
    size, declared = os.path.getsize(path), headers.get("Content-Length")
    if declared is not None and size != int(declared):
        raise OSError(f"{size} of {declared} bytes arrived")
    return headers


def executable(value):
    path = Path(value).resolve()
    require(path.is_file() and os.access(path, os.X_OK), f"not executable: {path}")
    return path


def native_package(path):
    """What the package manager says about a binary. It does not prove which source the
    bytes were built from; the SHA-256 that callers record identifies them."""
    if not shutil.which("dpkg-query"):
        return {"status": "unavailable; binary SHA256 is recorded"}
    owner = subprocess.run(["dpkg-query", "-S", str(path)], capture_output=True, text=True)
    if owner.returncode != 0:
        return {"status": "no package owner found; binary SHA256 is recorded"}
    package = owner.stdout.split(": ", 1)[0]
    fields = "${binary:Package}\t${Version}\t${source:Package}\t${source:Version}\n"
    detail = subprocess.run(["dpkg-query", "-W", f"-f={fields}", package], capture_output=True, text=True)
    return {"owner_query": owner.stdout, "package_version_source_package_source_version": detail.stdout,
            "status": "installed package metadata; does not certify that executable bytes are unmodified"}


def ems_report(data, returncode):
    """(verdict, counters) of a run of minisat.eigs: exactly one status line,
    the exit status that belongs to it, and the solver's line of counters."""
    text = data.decode(errors="replace")
    verdicts = re.findall(r"^s (.*)$", text, re.M)
    require(len(verdicts) == 1 and EXIT_CODE.get(verdicts[0]) == returncode,
            f"EMS: exit {returncode} with status lines {verdicts}")
    lines = re.findall(r"^c (?:cdcl|scan|watched|persistent): (.*)$", text, re.M)
    require(len(lines) <= 1, "EMS: more than one line of counters")
    return verdicts[0], dict(re.findall(r"(\w+)=(\S+)", "".join(lines)))


def without_times(data):
    """The output of minisat.eigs without what differs between equal runs."""
    return re.sub(rb"(?m)^(c .*\b(?:read_)?seconds=)[0-9.e+-]+$", rb"\1*", data)


def native_report(data, result, returncode):
    """(verdict, conflicts) of a MiniSat 2.2 run, from its statistics, its result file
    and its exit status, which must all agree."""
    verdicts = re.findall(rb"^(SATISFIABLE|UNSATISFIABLE)$", data, re.M)
    counts = [line.split() for line in data.split(b"\n") if re.match(rb"^conflicts[ \t]*:", line)]
    cpu = [line.split() for line in data.split(b"\n") if re.match(rb"^CPU time[ \t]*:", line)]
    require(len(verdicts) == len(counts) == len(cpu) == 1 and len(counts[0]) >= 3
            and re.fullmatch(rb"[0-9]+", counts[0][2]) is not None
            and len(cpu[0]) == 5 and cpu[0][4] == b"s"
            and re.fullmatch(rb"[0-9]+(?:[.][0-9]+)?(?:[eE][-+]?[0-9]+)?", cpu[0][3]) is not None
            and math.isfinite(float(cpu[0][3])),
            "native report needs exactly one verdict, integer conflicts and CPU time")
    require(result.is_file(), "native result file missing")
    status, separator, _ = result.read_bytes().partition(b"\n")
    expected_status = b"SAT" if verdicts[0] == b"SATISFIABLE" else b"UNSAT"
    expected_code = 10 if expected_status == b"SAT" else 20
    require(separator and status == expected_status and returncode == expected_code,
            "native stdout/result/exit disagree")
    return verdicts[0].decode(), int(counts[0][2])


def session_members(session_id):
    """The live processes of a session, whatever process group they are in: GNU timeout
    gives the command it runs a group of its own."""
    members = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            # comm is parenthesized and may itself contain spaces or ')'.
            fields = (entry / "stat").read_text().rsplit(")", 1)[1].split()
        except (FileNotFoundError, ProcessLookupError):
            continue
        if int(fields[3]) == session_id and fields[0] not in ("Z", "X"):
            members.append(int(entry.name))
    return members


def kill_session(session_id):
    """Kill every process of a session, and look until none is left.

    A process started with start_new_session gives the session its PID. This is
    not a sandbox: a child that calls setsid itself is out of reach.
    """
    deadline = time.monotonic() + 5
    signaled = set()
    while True:
        members = session_members(session_id)
        if not members:
            return {"session_id": session_id, "signaled_pids": sorted(signaled), "remaining_live": []}
        # Stop them all before killing any, so that few can still fork; the
        # next round finds the children of those that did.
        for pid in members:
            try:
                os.kill(pid, signal.SIGSTOP)
            except ProcessLookupError:
                pass
        for pid in session_members(session_id):
            try:
                os.kill(pid, signal.SIGKILL)
                signaled.add(pid)
            except ProcessLookupError:
                pass
        if time.monotonic() >= deadline:
            return {"session_id": session_id, "signaled_pids": sorted(signaled),
                    "remaining_live": session_members(session_id)}
        time.sleep(0.005)


def run_process(command, directory, timeout, environment, cwd=ROOT, allow_timeout=False):
    """Run a command in a session of its own. Its output and a record of the run go to
    a new directory, whatever happens.

    At the timeout the whole session is killed. That is a Failure, or with
    allow_timeout a record like any other: in a competition it means "unsolved".
    SIGINT, SIGTERM and SIGHUP also kill the session, and are always a Failure.

    The wall time ends when the command exits. Processes that it leaves in its
    session are then killed and listed under "leftover", so that they cannot slow
    down the next run.
    """
    directory.mkdir(parents=True, exist_ok=False)
    process = None
    received_signal = None
    can_raise = False
    cleanup = None
    handled_signals = (signal.SIGALRM, signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    previous_handlers = {number: signal.getsignal(number) for number in handled_signals}
    require(signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0), "an existing process alarm is active")

    def cancelled(number, _frame):
        nonlocal received_signal
        if received_signal is None:
            received_signal = number
        # Only note a signal that arrives while Popen has not yet said which
        # child to kill, or while the session is being killed. Blocking the
        # signals instead would pass the mask on to the child.
        if can_raise:
            raise ProcessCancelled()

    try:
        for number in handled_signals:
            signal.signal(number, cancelled)
        with (directory / "stdout").open("wb") as stdout, (directory / "stderr").open("wb") as stderr:
            signal.setitimer(signal.ITIMER_REAL, timeout)
            start = time.perf_counter_ns()
            try:
                if received_signal is not None:
                    raise ProcessCancelled()
                process = subprocess.Popen(command, stdout=stdout, stderr=stderr, cwd=cwd,
                                           env=environment, start_new_session=True)
                can_raise = True
                if received_signal is not None:
                    raise ProcessCancelled()
                returncode = process.wait()
                elapsed_ns = time.perf_counter_ns() - start
                can_raise = False
            except ProcessCancelled:
                can_raise = False
                signal.setitimer(signal.ITIMER_REAL, 0)
                if process is not None:
                    cleanup = kill_session(process.pid)
                    # Not forever: a process can be stuck in the kernel.
                    try:
                        process.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        pass
                elapsed_ns = time.perf_counter_ns() - start
                returncode = process.returncode if process is not None else None
            finally:
                can_raise = False
                signal.setitimer(signal.ITIMER_REAL, 0)
        interrupted_signal = received_signal if received_signal != signal.SIGALRM else None
        leftover = None
        if process is not None and cleanup is None and session_members(process.pid):
            leftover = kill_session(process.pid)
        record = {"command": [str(arg) for arg in command], "cwd": str(cwd),
                  "wall_ns": elapsed_ns, "returncode": returncode, "timeout_seconds": timeout,
                  "timed_out": received_signal == signal.SIGALRM, "interrupted_signal": interrupted_signal,
                  "directory": str(directory), "cleanup": cleanup, "leftover": leftover}
        write_json(directory / "process.json", record)
        require(cleanup is None or not cleanup["remaining_live"],
                f"cancellation cleanup left live session members: {directory}")
        require(leftover is None or not leftover["remaining_live"],
                f"processes outlived their run and survived cleanup: {directory}")
        require(received_signal != signal.SIGALRM or allow_timeout, f"process timeout/interruption: {directory}")
        if interrupted_signal is not None:
            raise Failure(f"process interrupted by {signal.Signals(interrupted_signal).name}: {directory}")
        return record
    finally:
        for number, handler in previous_handlers.items():
            signal.signal(number, handler)


def remaining(deadline, cap):
    budget = deadline - time.monotonic()
    require(budget > 0, "total run budget exhausted")
    return min(cap, budget)
