from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class Reporting(unittest.TestCase):
    def run_log(self, log, success, count=2, disabled=(), stderr=""):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "tests/data").mkdir(parents=True)
            (root / "tests/data/DISABLED").write_text("".join(f"{n}\n" for n in disabled))
            report = root / "report"
            report.write_text("".join(f"case\t{n}\n" for n in range(1, count + 1)))
            (root / "log").write_text(log)
            (root / "log.err").write_text(stderr)
            result = subprocess.run([sys.executable, "-I", Path(__file__).resolve().with_name("curl_cases.py"),
                                     report, "log", "log.err"], cwd=root, capture_output=True)
            self.assertEqual(result.returncode == 0, success, result.stderr)
            return report.read_text().splitlines()[count:]

    def test_truncated_groups(self):
        log = ("test 0001...[first]\n--p----e--- OK (1   out of 1, remaining: 00:01, took 0.1s, duration: 00:01)\n"
               "TESTDONE: 35 tests were considered during 1 seconds.\n"
               "TESTINFO: 34 tests were skipped due to these restraints:\n"
               'TESTINFO: "configured as DISABLED" 14 times (2, 3, 4, 5, 6, 7, 8, 9, 10 and 5 more)\n'
               'TESTINFO: "no debug" 10 times (16, 17, 18, 19, 20, 21, 22, 23, 24 and 1 more)\n'
               'TESTINFO: "no proxy" 10 times (26, 27, 28, 29, 30, 31, 32, 33, 34 and 1 more)\n'
               "TESTDONE: 1 tests out of 1 reported OK: 100%\n")
        rows = self.run_log(log, True, 35, range(2, 16))
        self.assertEqual([x for x in rows if x.startswith("pass")], ["pass\t1"])
        self.assertEqual(sum(x.startswith("disabled") for x in rows), 14)
        for key in (25, 35):
            self.assertIn(f"skip\t{key}\ttruncated-reasons", rows)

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
        for marker in ("1: protocol FAILED!", "1: data FAILED:", "1: exit FAILED", "** MEMORY FAILURE",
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
        self.assertEqual(self.run_log(alert, False), ["unavailable\t1\tmemory-output-missing", "pass\t2"])
        failure = passed.replace("2 tests out", "1 tests out").replace(" OK (", " bad (", 1)
        self.assertIn("fail\t1\tharness", self.run_log(failure + "TESTFAIL: These test cases failed: 1\n", False))
        self.run_log(passed + first, False)
        self.run_log(passed.replace(first, ""), False)


if __name__ == "__main__":
    unittest.main()
