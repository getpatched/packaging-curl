#!/usr/bin/env bash
set -euo pipefail

# Require positive results from both builds, including the normally flaky case
# and upstream advisory test 1876. That case is not in the Debian 8.14.1
# inventory, so copy the pinned fixture into each build tree before the run.
# The harness may warn that 1876 is absent from tests/data/Makefile.am.
# The case still runs. A missing PASS fails this script.
cases=(204 205 231 1016 1017 1018 1019 1020 1510 1876)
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
    if (passed != Counter(cases) or len(re.findall(r"^PASS:", output, re.MULTILINE)) != count
            or len(totals) != 2
            or not re.fullmatch(rf"TESTDONE: {count} tests were considered during \d+ seconds\.", totals[0])
            or totals[1] != f"TESTDONE: {count} tests out of {count} reported OK: 100%"):
        sys.exit(f"Missing, extra or malformed results in {backend}")
    for number in cases:
        case = ET.SubElement(suite, "testcase", classname=f"curl.{backend}", name=f"test{number}")
        if passed[number] != 1:
            ET.SubElement(case, "failure", message=f"Expected one pass, saw {passed[number]}")
            failures += 1
    if status != "0":
        case = ET.SubElement(suite, "testcase", classname=f"curl.{backend}", name="harness")
        ET.SubElement(case, "failure", message=f"The upstream harness exited with {status}")
        failures += 1

suite.set("tests", str(len(suite)))
suite.set("failures", str(failures))
ET.ElementTree(suite).write("/reports/upstream-junit.xml", encoding="utf-8", xml_declaration=True)
sys.exit(bool(failures))
PY
