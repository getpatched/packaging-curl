from pathlib import Path
import re
import sys

report, log = map(Path, sys.argv[1:])
expected = {int(line.split("\t")[1]) for line in report.read_text().splitlines()}
text = log.read_text(errors="replace")
seen = {}


def record(key, value):
    if key not in expected or key in seen:
        sys.exit(f"Unexpected or duplicate result for test {key}")
    seen[key] = value


# Detailed mode prints a name and a separate verification result. A test
# announcement alone is never a pass. Reconcile all failures at the end.
active = None
announced = set()
alerts = set()
for line in text.splitlines():
    if match := re.match(r"^\s*test (\d+)\.\.\.", line):
        active = int(match[1])
        if active in announced or active not in expected:
            sys.exit(f"Unexpected or duplicate announcement for {active}")
        announced.add(active)
    elif "** ALERT! memory tracking" in line:
        if active is None:
            sys.exit("Unattributed memory tracking alert")
        alerts.add(active)
    elif re.search(r" OK \(\d+ +out of \d+, remaining: ", line):
        record(active, "pass")
        active = None
for failures in re.findall(r"^(?:TESTFAIL: These test cases failed:|IGNORED: failed tests:) ([0-9 ]+)$", text, re.M):
    for key in failures.split():
        record(int(key), "fail\tharness")

# curl prints at most nine IDs per restraint. Expand only an unambiguous
# remainder. Never infer a pass or turn an incomplete run into a full one.
totals = re.findall(r"^TESTDONE: (\d+) tests were considered during ", text, re.M)
skips = re.findall(r"^TESTINFO: (\d+) tests were skipped due to these restraints:", text, re.M)
success = re.findall(r"^TESTDONE: (\d+) tests out of (\d+) reported OK:", text, re.M)
groups = re.findall(r'^TESTINFO: "(.+)" (\d+) times? \(([0-9, ]+?)(?: and (\d+) more)?\)$', text, re.M)
deferred = {}
disabled = {int(x) for x in Path("tests/data/DISABLED").read_text().split("%if", 1)[0].splitlines()
            if x.strip().isdigit()}
for why, count, listed, more in groups:
    ids = {int(k) for k in listed.split(", ")}
    rest = int(more or 0)
    if len(ids) + rest != int(count):
        sys.exit("Inconsistent upstream skip group")
    slug = re.sub("[^a-z0-9]+", "-", why.lower()).strip("-")[:32]
    value = "skip\t" + slug
    if why == "configured as DISABLED":
        value = "disabled\tupstream"
        if ids <= disabled and len(disabled) == int(count):
            ids, rest = disabled, 0
    for key in ids:
        record(key, value)
    if rest:
        deferred[why] = (rest, value)

passed = sum(v == "pass" for v in seen.values())
ran = passed + sum(v.startswith("fail") for v in seen.values())
skipped = sum(int(group[1]) for group in groups)
complete = (totals == [str(len(expected))] and ran + skipped == len(expected)
            and skips == ([str(skipped)] if skipped else [])
            and success == [(str(passed), str(ran))])
if complete and deferred:
    remaining = expected - seen.keys()
    if len(remaining) != sum(n for n, _ in deferred.values()):
        sys.exit("Unreconciled skip IDs")
    reason = next(iter(deferred.values()))[1] if len(deferred) == 1 else "skip\ttruncated-reasons"
    for key in remaining:
        record(key, reason)
for key in alerts:
    if seen.get(key) == "pass":
        seen[key] = "unavailable\tmemory-output-missing"
with report.open("a") as out:
    for key, verdict in sorted(seen.items()):
        status, sep, reason = verdict.partition("\t")
        out.write(f"{status}\t{key}{sep}{reason}\n")
if not complete or len(seen) != len(expected) or passed != ran or announced != {
        k for k, v in seen.items() if v == "pass" or v.startswith("fail")}:
    sys.exit("Incomplete or failed curl harness")
if any(s in text for s in ("FAIL-IGNORED", "FAIL-RETRIED", "TESTFAIL:", "** ALERT! memory tracking")):
    sys.exit("Incomplete or failed curl harness")
