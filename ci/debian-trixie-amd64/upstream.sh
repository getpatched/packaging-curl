#!/usr/bin/env bash
set -euo pipefail

# Require positive results from both builds, including the normally flaky case
# and upstream advisory test 1876. That case is not in the Debian 8.14.1
# inventory, so copy the pinned fixture into each build tree before the run.
# The shared applicability parser accepts only the original nine-case
# TESTDONE summaries. Run 1876 separately and print its PASS line without
# that summary. A missing PASS fails this script.
cases=(204 205 231 1016 1017 1018 1019 1020 1510)
advisory=1876
fixture=$(dirname "$0")/../../tests/fixtures/test1876
test -s "$fixture"
for build in build build-gnutls; do
  dest="debian/$build/tests/data/test1876"
  test -d "debian/$build/tests/data"
  cp "$fixture" "$dest"
  cmp -s "$fixture" "$dest"
done
logs=$(mktemp -d)
trap 'rm -rf "$logs"' EXIT

for build in build build-gnutls; do
  version=$("debian/$build/src/curl" --version)
  case "$build" in
    build) grep -F 'OpenSSL/' <<<"${version%%$'\n'*}" ;;
    build-gnutls) grep -F 'GnuTLS/' <<<"${version%%$'\n'*}" ;;
  esac
  status=0
  timeout --kill-after=10s 180s make -C "debian/$build/tests" am-test \
    "TFLAGS=-n -c ../src/curl ${cases[*]}" >"$logs/$build.log" 2>&1 || status=$?
  cat "$logs/$build.log"
  printf '%s\n' "$status" >"$logs/$build.status"
  advisory_status=0
  timeout --kill-after=10s 60s make -C "debian/$build/tests" am-test \
    "TFLAGS=-n -c ../src/curl ${advisory}" >"$logs/$build-1876.log" 2>&1 || advisory_status=$?
  printf '%s\n' "$advisory_status" >"$logs/$build-1876.status"
  if ! grep -E '^PASS: 1876 - ' "$logs/$build-1876.log"; then
    cat "$logs/$build-1876.log"
    exit 1
  fi
done

python3 - "$logs" "${cases[@]}" <<'PY'
from collections import Counter
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

logs = Path(sys.argv[1])
cases = sys.argv[2:]
suite = ET.Element("testsuite", name="curl upstream transfers and connection cache")
failures = 0
for build, backend in (("build", "openssl"), ("build-gnutls", "gnutls")):
    output = (logs / f"{build}.log").read_text(errors="replace")
    status = (logs / f"{build}.status").read_text().strip()
    passed = Counter(re.findall(r"^PASS: (\d+) - ", output, re.MULTILINE))
    totals = re.findall(r"^TESTDONE:.*$", output, re.MULTILINE)
    count = len(cases)
    advisory = (logs / f"{build}-1876.log").read_text(errors="replace")
    advisory_status = (logs / f"{build}-1876.status").read_text().strip()
    advisory_passed = re.findall(r"^PASS: (1876) - ", advisory, re.MULTILINE)
    advisory_totals = re.findall(r"^TESTDONE:.*$", advisory, re.MULTILINE)
    if (passed != Counter(cases) or len(re.findall(r"^PASS:", output, re.MULTILINE)) != count
            or len(totals) != 2
            or not re.fullmatch(rf"TESTDONE: {count} tests were considered during \d+ seconds\.", totals[0])
            or totals[1] != f"TESTDONE: {count} tests out of {count} reported OK: 100%"
            or advisory_passed != ["1876"] or len(re.findall(r"^PASS:", advisory, re.MULTILINE)) != 1
            or len(advisory_totals) != 2
            or not re.fullmatch(r"TESTDONE: 1 tests were considered during \d+ seconds\.", advisory_totals[0])
            or advisory_totals[1] != "TESTDONE: 1 tests out of 1 reported OK: 100%"):
        sys.exit(f"Missing, extra or malformed results in {backend}")
    for number in [*cases, "1876"]:
        case = ET.SubElement(suite, "testcase", classname=f"curl.{backend}", name=f"test{number}")
        seen = passed[number] if number != "1876" else len(advisory_passed)
        if seen != 1:
            ET.SubElement(case, "failure", message=f"Expected one pass, saw {seen}")
            failures += 1
    if status != "0" or advisory_status != "0":
        case = ET.SubElement(suite, "testcase", classname=f"curl.{backend}", name="harness")
        ET.SubElement(case, "failure", message=f"The upstream harness exited with {status}/{advisory_status}")
        failures += 1

suite.set("tests", str(len(suite)))
suite.set("failures", str(failures))
ET.ElementTree(suite).write("/reports/upstream-junit.xml", encoding="utf-8", xml_declaration=True)
sys.exit(bool(failures))
PY
