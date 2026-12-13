import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


class Reporting(unittest.TestCase):
    def run_log(self, log, success, count=2, disabled=(), stderr="", add_markers=True, profile="openssl"):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "tests/data").mkdir(parents=True)
            (root / "tests/data/DISABLED").write_text("".join(f"{n}\n" for n in disabled))
            (root / "tests/data/test1").write_text("<command>\n")
            report = root / "report"
            report.write_text("".join(f"case\t{n}\n" for n in range(1, count + 1)))
            if add_markers:
                for key in re.findall(r"^test (\d+)\.\.\.[^\n]*\n--p----e---\s+OK \(", log, re.M):
                    log += f"GP-CURL-PASS {int(key)}\n"
            (root / "log").write_text(log)
            (root / "log.err").write_text(stderr)
            result = subprocess.run([sys.executable, "-I", Path(__file__).resolve().with_name("curl_cases.py"),
                                     report, "log", "log.err"], cwd=root, capture_output=True,
                                    env=dict(os.environ, GP_CURL_PROFILE=profile))
            self.assertEqual(result.returncode == 0, success, result.stderr)
            return report.read_text().splitlines()[count:]

    def test_serial_replay(self):
        with tempfile.TemporaryDirectory() as work:
            stdout = Path(work) / "out"
            stderr = Path(work) / "err"
            # Straddle a common pipe boundary and omit trailing newlines.
            data = b"x" * 4093 + b"\nGP-CURL-PASS 3000"
            stdout.write_bytes(data)
            for message in (b"Certificate request self-signature ok", b"SKIP: unexpected", b"FAIL: 1"):
                stderr.write_bytes(message)
                result = subprocess.run(["bash", Path(__file__).with_name("replay.sh"), stdout, stderr],
                                        capture_output=True, check=True)
                self.assertEqual(result.stdout, data + b"\n" + message + b"\n")
                self.assertEqual(result.stderr, b"")
            with self.assertRaises(subprocess.CalledProcessError):
                subprocess.run(["bash", Path(__file__).with_name("replay.sh"), stdout, Path(work) / "missing"],
                               capture_output=True, check=True)

    def test_marker_identity(self):
        log = ("test 0001...[first]\n--p----e--- OK (1   out of 1, remaining: 00:01, took 0.1s, duration: 00:01)\n"
               "TESTDONE: 1 tests were considered during 1 seconds.\n"
               "TESTDONE: 1 tests out of 1 reported OK: 100%\n")
        self.run_log(log, False, 1, profile="debug-memory")
        self.run_log(log.replace("e--- OK", "em-- OK") + "GP-CURL-PASS 1\n", True, 1,
                     add_markers=False, profile="debug-memory")
        marker = "GP-CURL-PASS 1\n"
        self.run_log(log + marker, True, 1, add_markers=False)
        for extra in ("", "GP-CURL-PASS 2\n", marker + marker, "GP-CURL-PASS junk\n", marker + "GP-CURL-PASS 2\n"):
            self.run_log(log + extra, False, 1, add_markers=False)

    def test_complete_reasons(self):
        log = ("test 0001...[first]\n--p----e--- OK (1   out of 1, remaining: 00:01, took 0.1s, duration: 00:01)\n"
               "TESTDONE: 11 tests were considered during 1 seconds.\n"
               "TESTINFO: 10 tests were skipped due to these restraints:\n"
               'TESTINFO: "curl lacks Debug support" 10 times (2, 3, 4, 5, 6, 7, 8, 9, 10, 11)\n'
               "TESTDONE: 1 tests out of 1 reported OK: 100%\n")
        rows = self.run_log(log, True, 11)
        self.assertIn("skip\t11\tcurl-lacks-debug-support", rows)
        self.run_log(log.replace("10, 11)", "10, 10)"), False, 11)
        self.run_log(log.replace("10, 11)", "10)"), False, 11)

    def test_truncated_groups(self):
        log = ("test 0001...[first]\n--p----e--- OK (1   out of 1, remaining: 00:01, took 0.1s, duration: 00:01)\n"
               "TESTDONE: 35 tests were considered during 1 seconds.\n"
               "TESTINFO: 34 tests were skipped due to these restraints:\n"
               'TESTINFO: "configured as DISABLED" 14 times (2, 3, 4, 5, 6, 7, 8, 9, 10 and 5 more)\n'
               'TESTINFO: "no debug" 10 times (16, 17, 18, 19, 20, 21, 22, 23, 24 and 1 more)\n'
               'TESTINFO: "no proxy" 10 times (26, 27, 28, 29, 30, 31, 32, 33, 34 and 1 more)\n'
               "TESTDONE: 1 tests out of 1 reported OK: 100%\n")
        features = log.replace("no debug", "curl lacks Debug support").replace("no proxy", "curl has proxy support")
        self.run_log(features.replace("out of 1,", "out of 2,"), False, 35, range(2, 16))
        mixed = features.replace("curl has proxy support", "failed starting SSH server")
        for total in (10, 11, 12):
            self.run_log(mixed.replace("out of 1,", f"out of {total},"), total == 11, 35, range(2, 16))
        ambiguous = mixed.replace("35 tests were considered", "36 tests were considered")
        ambiguous = ambiguous.replace("34 tests were skipped", "35 tests were skipped")
        ambiguous = ambiguous.replace("TESTDONE: 1 tests out", 'TESTINFO: "curl lacks TLS-SRP support" 1 time (36)\nTESTDONE: 1 tests out')
        for total in (10, 11, 12, 13):
            self.run_log(ambiguous.replace("out of 1,", f"out of {total},"), total in (11, 12), 36, range(2, 16))
        split = mixed.replace("0001...", "0025...").replace("out of 1,", "out of 11,")
        split = split.replace("16, 17, 18, 19, 20, 21, 22, 23, 24",
                                                             "1, 16, 17, 18, 19, 20, 21, 22, 23")
        self.run_log(split, True, 35, range(2, 16))
        self.run_log(split.replace("(1   out", "(2   out"), False, 35, range(2, 16))
        self.run_log(log.replace("33, 34 and", "33, 35 and").replace("23, 24 and", "23, 34 and"),
                     False, 35, range(2, 16))
        rows = self.run_log(log, True, 35, range(2, 16))
        self.assertEqual([x for x in rows if x.startswith("pass")], ["pass\t1"])
        self.assertEqual(sum(x.startswith("disabled") for x in rows), 14)
        for key in (25, 35):
            self.assertIn(f"skip\t{key}\ttruncated-reasons", rows)

    def test_preflight_and_runtime_skips(self):
        log = ("test 0001 SKIPPED: curl lacks Schannel support\n"
               "test 0002...[second]\n--p----e--- OK (1   out of 2, remaining: 00:01, took 0.1s, duration: 00:01)\n"
               "test 0003 SKIPPED: failed starting HTTP/3 server\n"
               "TESTDONE: 3 tests were considered during 1 seconds.\n"
               "TESTINFO: 2 tests were skipped due to these restraints:\n"
               'TESTINFO: "curl lacks Schannel support" 1 time (1)\n'
               'TESTINFO: "failed starting HTTP/3 server" 1 time (3)\n'
               "TESTDONE: 1 tests out of 1 reported OK: 100%\n")
        self.assertIn("pass\t2", self.run_log(log, True, 3))
        for why in ("curl lacks ftp server support", "curl lacks TLS-SRP support"):
            runtime = log.replace("failed starting HTTP/3 server", why)
            self.assertIn("pass\t2", self.run_log(runtime, True, 3))
        self.assertEqual(self.run_log(log.replace("(1   out", "(2   out"), False, 3), [])
        self.run_log(log.replace("out of 2,", "out of 1,"), False, 3)
        swapped = log.replace("0001", "0004").replace("0003", "0001").replace("0004", "0003")
        swapped = swapped.replace("(1)","(4)").replace("(3)", "(1)").replace("(4)", "(3)")
        self.run_log(swapped, False, 3)
        self.assertIn("pass\t2", self.run_log(swapped.replace("(1   out", "(2   out"), True, 3))

    def test_out_of_order_explicit_skip(self):
        log = ("test 0010 SKIPPED: no stunnel\n"
               "test 0011...[last]\n--p----e--- OK (11 out of 11, remaining: 00:01, took 0.1s, duration: 00:01)\n"
               "TESTDONE: 11 tests were considered during 1 seconds.\n"
               "TESTINFO: 10 tests were skipped due to these restraints:\n"
               'TESTINFO: "no stunnel" 10 times (1, 2, 3, 4, 5, 6, 7, 8, 9 and 1 more)\n'
               "TESTDONE: 1 tests out of 1 reported OK: 100%\n")
        for reason in ("no stunnel", "no gnutls-serv", "failed stopping FTP", "no server for FTP", "no server specified"):
            example = log.replace("no stunnel", reason)
            self.assertIn("skip\t10\t" + reason.lower().replace(" ", "-"), self.run_log(example, True, 11))
            self.run_log(example.replace("(11 out of 11", "(10 out of 10"), False, 11)
        partial = log.replace("0010", "0011").replace("0011...", "0012...").replace("11 out of 11", "12 out of 12")
        partial = partial.replace("11 tests were considered", "12 tests were considered")
        partial = partial.replace("10 tests were skipped", "11 tests were skipped").replace("10 times", "11 times")
        self.assertIn("skip\t10\tno-stunnel", self.run_log(partial.replace("1 more", "2 more"), True, 12))
        self.run_log(log.replace("10 times", "10000000 times"), False, 11)
        self.run_log(log.replace("no stunnel", "no server specified", 1), False, 11)

    def test_outcomes(self):
        first = "test 0001...[first]\n--p----e--- OK (1   out of 2, remaining: 00:01, took 0.1s, duration: 00:01)\n"
        both = first + first.replace("0001", "0002").replace("(1 ", "(2 ")
        totals = "TESTDONE: 2 tests were considered during 1 seconds.\n"
        passed = both + totals + "TESTDONE: 2 tests out of 2 reported OK: 100%\n"
        self.assertEqual(self.run_log(passed, True), ["pass\t1", "pass\t2"])
        self.assertEqual(self.run_log(first, False, 3, (3,)), ["pass\t1"])
        self.assertEqual(self.run_log(first.replace("(1 ", "(2 "), False), [])
        reversed_log = both[len(first):] + first + passed[len(both):]
        self.assertEqual(self.run_log(reversed_log, True), ["pass\t1", "pass\t2"])
        split = passed.replace("--p----e--- OK", "--p----e--- \nOK")
        self.assertEqual(self.run_log(split, True), ["pass\t1", "pass\t2"])
        self.run_log(passed.replace(" OK (", " NOTOK ("), False)
        for broken in ("NOT OK (", "FAILED OK (", "--p----e--- NOT OK ("):
            self.run_log(passed.replace("--p----e--- OK (", broken), False)
        self.run_log(passed.replace("(2 ", "(1 "), False)
        self.run_log(passed.replace("out of 2", "out of 1", 1), False)
        self.run_log(passed.replace("took 0.1s", "took ..s"), False)
        for broken in ("NOT\nOK (", "1: exit FAILED\nOK (", "OK ("):
            self.run_log(passed.replace("--p----e--- OK (", broken), False)
        self.run_log("test 0001 SKIPPED: unsupported\n" + passed, False)
        for marker in ("SKIP: unexpected", "XFAIL: 1", "not ok 1", "1: FAIL: 1",
                       "ERROR: cannot write file", "error: test1:42: %endif had no %if",
                       "RUN: failed to start the HTTP/3 server", "GnuTLS SRP client: supported",
                       "1: protocol FAILED!", "1: data FAILED:", "1: exit FAILED", "** MEMORY FAILURE",
                       "FAIL 1: 'first' HTTP", "RETRIED: failed tests: 1"):
            self.assertEqual(self.run_log(marker + "\n" + passed, False), [])
            self.assertEqual(self.run_log(passed, False, stderr=marker), [])
        disabled = (first.replace("out of 2", "out of 1") + totals + 'TESTINFO: 1 tests were skipped due to these restraints:\n'
                    'TESTINFO: "configured as DISABLED" 1 time (2)\nTESTDONE: 1 tests out of 1 reported OK: 100%\n')
        self.assertIn("disabled\t2\tupstream", self.run_log(disabled, True, disabled=(2,)))
        self.run_log(disabled.replace("out of 1, remaining", "out of 2, remaining"), False)
        self.assertEqual(self.run_log(passed, False, disabled=(2,)), [])
        conflict = first + "1: exit FAILED\ntest 0002...[second]\n" + totals
        conflict += "TESTDONE: 1 tests out of 2 reported OK: 50%\nTESTFAIL: These test cases failed: 2\n"
        self.assertEqual(self.run_log(conflict, False), [])
        alert = passed.replace("--p", "** ALERT! memory tracking with no output file?\n--p", 1)
        self.assertEqual(self.run_log(alert + "GP-CURL-PASS 1\n", False), ["unavailable\t1\tmemory-output-missing", "pass\t2"])
        failure = passed.replace("2 tests out", "1 tests out").replace(" OK (", " bad (", 1)
        self.assertIn("fail\t1\tharness", self.run_log(failure + "TESTFAIL: These test cases failed: 1\n", False))
        self.run_log(passed + first, False)
        self.run_log(passed.replace(first, ""), False)


if __name__ == "__main__":
    unittest.main()
