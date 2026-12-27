#!/usr/bin/env python3
"""The process runner and the report readers of common.py. The processes are real, but
small: no solver runs here."""
import http.server
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import common

CANCELLING = (signal.SIGALRM, signal.SIGINT, signal.SIGTERM, signal.SIGHUP)

# Makes one run in a process that a test can send signals to.
DRIVER = """
import os, signal, subprocess, sys
from pathlib import Path
sys.path.insert(0, {benchmarks!r})
import common
{plant}
try:
    common.run_process({command!r}, Path({directory!r}), 120, dict(os.environ))
except common.Failure as error:
    sys.exit(str(error))
"""
# Sends the driver a signal at the two moments when it has to wait: while there is a child
# that Popen has not returned yet, and while its session is being killed.
EARLY_AND_LATE = """
popen, kill_session = subprocess.Popen, common.kill_session
def start(*args, **options):
    child = popen(*args, **options)
    print(child.pid, flush=True)
    os.kill(os.getpid(), {number})
    return child
def kill(session):
    os.kill(os.getpid(), {number})
    return kill_session(session)
subprocess.Popen, common.kill_session = start, kill
"""


class RunProcess(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="eigenminisat-common-")
        self.addCleanup(directory.cleanup)
        self.dir = Path(directory.name)

    def run_process(self, name, command, timeout=60, **options):
        return common.run_process(command, self.dir / name, timeout, dict(os.environ, MARK="mark"), **options)

    def record(self, name):
        return json.loads((self.dir / name / "process.json").read_text())

    def driver(self, name, command, plant=""):
        code = DRIVER.format(benchmarks=str(Path(common.__file__).parent), plant=plant, command=command,
                             directory=str(self.dir / name))
        return subprocess.Popen([sys.executable, "-B", "-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, start_new_session=True)

    def check_cancelled(self, name, number, driver, error):
        """What every cancelled run leaves: its message, its record, and no process."""
        record, expired = self.record(name), number == signal.SIGALRM
        self.assertEqual(driver.returncode, 1, error)
        self.assertIn("process timeout" if expired else f"process interrupted by {number.name}", error)
        self.assertEqual((record["timed_out"], record["interrupted_signal"]),
                         (expired, None if expired else number))
        self.assertEqual((record["returncode"], record["cleanup"]["remaining_live"]), (-signal.SIGKILL, []))
        self.assertEqual(common.session_members(record["cleanup"]["session_id"]), [])

    def test_a_run_and_its_record(self):
        handlers = [signal.getsignal(number) for number in CANCELLING]
        record = self.run_process("run", ["sh", "-c", 'echo "$MARK"; pwd; echo err >&2; sleep 0.01; exit 7'])
        self.assertEqual((self.dir / "run/stdout").read_text(), f"mark\n{common.ROOT}\n")
        self.assertEqual((self.dir / "run/stderr").read_text(), "err\n")
        self.assertEqual(record, self.record("run"))
        self.assertEqual((record["returncode"], record["timed_out"], record["interrupted_signal"],
                          record["cleanup"], record["leftover"]), (7, False, None, None, None))
        self.assertGreaterEqual(record["wall_ns"], 10_000_000)
        self.assertEqual([signal.getsignal(number) for number in CANCELLING], handlers)
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL), (0, 0))
        with self.assertRaises(FileExistsError):  # no run overwrites another
            self.run_process("run", ["true"])

    def test_the_time_limit(self):
        with self.assertRaisesRegex(common.Failure, "process timeout"):
            self.run_process("failed", ["sleep", "120"], 0.05)
        record = self.run_process("allowed", ["sleep", "120"], 0.05, allow_timeout=True)
        self.assertEqual(record, self.record("allowed"))
        for name in ("failed", "allowed"):
            with self.subTest(name):
                record = self.record(name)
                self.assertEqual((record["timed_out"], record["interrupted_signal"], record["returncode"],
                                  record["cleanup"]["remaining_live"]), (True, None, -signal.SIGKILL, []))
                self.assertGreaterEqual(record["wall_ns"], 50_000_000)
        self.assertEqual(signal.getsignal(signal.SIGALRM), signal.SIG_DFL)

    def test_cancelling_kills_the_whole_session(self):
        # A shell, GNU timeout, which moves to a process group of its own, and what that
        # runs: killing the group of the first one would let the other two go on.
        child = "import os, time; print(os.getpid(), flush=True); time.sleep(120)"
        command = ["bash", "-c", 'timeout 120 "$@"; true', "bash", sys.executable, "-S", "-c", child]
        for number in CANCELLING:
            with self.subTest(signal=number.name):
                driver, session = self.driver(number.name, command), None
                try:
                    # The child says when it runs, however long that takes on this host (#116).
                    started = self.dir / number.name / "stdout"
                    deadline = time.monotonic() + 60
                    while not (started.is_file() and started.read_bytes().endswith(b"\n")):
                        self.assertTrue(driver.poll() is None and time.monotonic() < deadline,
                                        "the child never ran")
                        time.sleep(0.005)
                    session = os.getsid(int(started.read_text()))
                    self.assertEqual(len(common.session_members(session)), 3)
                    driver.send_signal(number)
                    self.check_cancelled(number.name, number, driver, driver.communicate(timeout=60)[1])
                finally:
                    driver.kill()
                    driver.communicate()
                    if session is not None:
                        common.kill_session(session)

    def test_a_signal_while_a_run_starts_or_is_being_killed(self):
        for number in CANCELLING:
            with self.subTest(signal=number.name):
                driver = self.driver(number.name, ["sleep", "120"], EARLY_AND_LATE.format(number=int(number)))
                try:
                    self.check_cancelled(number.name, number, driver, driver.communicate(timeout=60)[1])
                finally:
                    driver.kill()
                    child, _ = driver.communicate()
                    if child:
                        common.kill_session(int(child))

    def test_what_a_command_leaves_behind(self):
        kill_session, times = common.kill_session, [time.perf_counter_ns()]

        def kill(session):
            times.append(time.perf_counter_ns())
            return kill_session(session)

        with patch.object(common, "kill_session", kill):
            record = self.run_process("run", ["sh", "-c", "sleep 120 & echo $!"])
        child = int((self.dir / "run/stdout").read_text())
        self.assertEqual((record["returncode"], record["leftover"]["signaled_pids"]), (0, [child]))
        self.assertNotIn(child, common.session_members(record["leftover"]["session_id"]))
        self.assertLess(record["wall_ns"], times[1] - times[0])  # over before the child is killed

    def test_a_process_that_survives_is_a_failure(self):
        kill_session = common.kill_session
        with patch.object(common, "kill_session", lambda session: dict(kill_session(session), remaining_live=[1])):
            with self.assertRaisesRegex(common.Failure, "cleanup left live session members"):
                self.run_process("cancelled", ["sleep", "120"], 0.05, allow_timeout=True)
            with self.assertRaisesRegex(common.Failure, "outlived their run and survived"):
                self.run_process("ended", ["sh", "-c", "sleep 120 &"])

    def test_an_alarm_that_is_already_set(self):
        signal.setitimer(signal.ITIMER_REAL, 60)
        try:
            with self.assertRaisesRegex(common.Failure, "existing process alarm"):
                self.run_process("run", ["true"])
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)

    def test_the_remaining_budget(self):
        now = time.monotonic()
        with self.assertRaisesRegex(common.Failure, "total run budget exhausted"):
            common.remaining(now - 1, 10)
        self.assertEqual(common.remaining(now + 1000, 10), 10)
        self.assertLessEqual(common.remaining(now + 5, 10), 5)


class Reports(unittest.TestCase):
    def test_native_report(self):
        good = b"conflicts             : 3 (99 /sec)\nCPU time              : 1e-06 s\nUNSATISFIABLE\n"
        with tempfile.TemporaryDirectory() as directory:
            result = Path(directory) / "result"
            result.write_bytes(b"UNSAT\n")
            self.assertEqual(common.native_report(good, result, 20), ("UNSATISFIABLE", 3))
            count = "exactly one verdict, integer conflicts and CPU time"
            for output, answer, code, message in (
                    (good + b"CPU time              : 0.5 s\n", b"UNSAT\n", 20, count),
                    (good + b"SATISFIABLE\n", b"UNSAT\n", 20, count),
                    (good.replace(b"UNSATISFIABLE\n", b""), b"UNSAT\n", 20, count),
                    (good.replace(b": 3 ", b": 3.5 "), b"UNSAT\n", 20, count),
                    (good.replace(b"conflicts ", b"restarts "), b"UNSAT\n", 20, count),
                    (good.replace(b"1e-06", b"nan"), b"UNSAT\n", 20, count),
                    (good.replace(b"1e-06", b"1e999"), b"UNSAT\n", 20, count),
                    (good, None, 20, "result file missing"),
                    (good, b"SAT\n1 0\n", 20, "disagree"),
                    (good, b"UNSAT", 20, "disagree"),
                    (good, b"UNSAT\n", 0, "disagree")):
                with self.subTest(output=output, answer=answer, code=code):
                    result.unlink(missing_ok=True)
                    if answer is not None:
                        result.write_bytes(answer)
                    with self.assertRaisesRegex(common.Failure, message):
                        common.native_report(output, result, code)

    def test_ems_report(self):
        good = b"c vars=1 clauses=2 read_seconds=0.0\nc cdcl: conflicts=3 seconds=1e-05\ns UNSATISFIABLE\n"
        self.assertEqual(common.ems_report(good, 20), ("UNSATISFIABLE", {"conflicts": "3", "seconds": "1e-05"}))
        self.assertEqual(common.ems_report(b"s UNKNOWN\n", 0), ("UNKNOWN", {}))
        for output, code, message in (
                (good, 0, "exit 0 with status lines"),
                (good, 10, "exit 10 with status lines"),
                (b"c nothing\n", 0, "status lines \\[\\]"),
                (good + b"s UNSATISFIABLE\n", 20, "status lines"),
                (good + b"s \xff\n", 20, "status lines"),
                (good + b"c cdcl: conflicts=4\n", 20, "more than one line of counters")):
            with self.subTest(output=output, code=code), self.assertRaisesRegex(common.Failure, message):
                common.ems_report(output, code)

    def test_only_the_times_are_hidden(self):
        lines = b"c vars=1 clauses=2 read_seconds=%b\nc cdcl: conflicts=3 fixed=0 seconds=%b\ns UNSATISFIABLE\n"
        expected = lines % (b"*", b"*")
        self.assertEqual(common.without_times(lines % (b"0.25", b"1.5e-05")), expected)
        for other in (lines % (b"0.25", b"abc"), expected.replace(b"conflicts=3", b"conflicts=4"),
                      expected + b"c more\n", expected.replace(b"s UN", b"s ")):
            with self.subTest(output=other):
                self.assertNotEqual(common.without_times(other), expected)


class Server(http.server.BaseHTTPRequestHandler):
    """Sends DATA with its length or in chunks, and for /broken/... stops in the middle."""
    DATA = b"0123456789"
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        body = self.DATA
        self.send_response(200)
        if self.path.endswith("chunked"):
            self.send_header("Transfer-Encoding", "chunked")
            body = b"%x\r\n%s\r\n0\r\n\r\n" % (len(body), body)
        else:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body[:6] if self.path.startswith("/broken") else body)
        self.close_connection = True

    def log_message(self, *args):
        pass


class Files(unittest.TestCase):
    def test_fetch(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, no_proxy="127.0.0.1"):
            path, site = Path(directory) / "file", f"http://127.0.0.1:{server.server_port}"
            for way, message in (("counted", "^6 of 10 bytes arrived$"), ("chunked", "^IncompleteRead: ")):
                with self.subTest(way):
                    self.assertIn("Date", common.fetch(f"{site}/{way}", path, 10))
                    self.assertEqual(path.read_bytes(), Server.DATA)
                    with self.assertRaisesRegex(OSError, message):
                        common.fetch(f"{site}/broken/{way}", path, 10)

    def test_executable(self):
        with tempfile.TemporaryDirectory() as directory:
            tool = Path(directory).resolve() / "tool"
            for problem in ("missing", "not executable", "a directory"):
                with self.subTest(problem), self.assertRaisesRegex(common.Failure, "not executable"):
                    if problem == "not executable":
                        tool.touch(0o600)
                    common.executable(directory if problem == "a directory" else tool)
            tool.chmod(0o700)
            (tool.parent / "link").symlink_to(tool)
            self.assertEqual(common.executable(tool.parent / "link"), tool)

    def test_sha256(self):
        with tempfile.NamedTemporaryFile() as file:
            file.write(b"abc")
            file.flush()
            self.assertEqual(common.sha256(file.name),
                             "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")


if __name__ == "__main__":
    unittest.main()
