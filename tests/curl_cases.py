from pathlib import Path
import re
import sys

report, log, diagnostics = map(Path, sys.argv[1:])
expected = {int(line.split("\t")[1]) for line in report.read_text().splitlines()}
text = log.read_text(errors="replace")
seen = {}
# No diagnostic stream may supply a success or cancel a failure.
failure = re.compile(r"\bFAILED\b|\*\* MEMORY FAILURE|^\s*FAIL(?:\s+\d+)?[: ]|FAIL-IGNORED|FAIL-RETRIED|(?:IGNORED|RETRIED): failed tests:")
for line in diagnostics.read_text(errors="replace").splitlines():
    if failure.search(line) or re.search(r"TESTFAIL:|TESTDONE:|TESTINFO:|SKIPPED:|\*\* ALERT! memory tracking", line):
        sys.exit("Unexpected harness outcome on stderr")


def record(key, value):
    if key not in expected or key in seen:
        sys.exit(f"Unexpected or duplicate result for test {key}")
    seen[key] = value


# Detailed mode prints a name and a separate verification result. A test
# announcement alone is never a pass. Reconcile all failures at the end.
active = None
announced = set()
alerts = set()
flags = r"[s-][r-][p-][d-][u-][P-][o-]e[m-][v-][E-]"
verified = re.compile(
    "^" + flags + " OK "
    r"\((\d+) +out of (\d+) *, remaining: \d+:\d+, took \d+\.\d+s, duration: \d+:\d+\)$")
positions = {}
denominator = None
failed_ids = set()
explicit_skips = set()
previous = ""
for line in text.splitlines():
    if re.fullmatch(flags + " *", previous) and line.startswith("OK ("):
        line = previous.rstrip() + " " + line
    previous = line
    if skipped_line := re.match(r"^\s*test (\d+) SKIPPED:", line):
        key = int(skipped_line[1])
        if key in explicit_skips or key not in expected:
            sys.exit("Unexpected or duplicate explicit skip")
        explicit_skips.add(key)
    elif failure.search(line):
        # A failed run must still retain the final list of failing IDs.
        if "RETRIED" in line:
            sys.exit("Unexpected retried result")
        if "IGNORED: failed tests:" in line:
            sys.exit("Unexpected ignored failure")
        failure_id = re.match(r"^\s*(?:FAIL(?:-IGNORED)?[ :]+)?(\d+)[: ]", line)
        key = int(failure_id[1]) if failure_id else active
        if key not in expected:
            sys.exit("Unattributed failure marker")
        failed_ids.add(key)
    elif match := re.match(r"^\s*test (\d+)\.\.\.", line):
        active = int(match[1])
        if active in announced or active not in expected:
            sys.exit(f"Unexpected or duplicate announcement for {active}")
        announced.add(active)
    elif "** ALERT! memory tracking" in line:
        if active is None:
            sys.exit("Unattributed memory tracking alert")
        alerts.add(active)
    elif success_line := verified.fullmatch(line):
        index, total = map(int, success_line.groups())
        if (index in positions or not 1 <= index <= total <= len(expected)
                or denominator is not None and total != denominator):
            sys.exit("Inconsistent curl test counters")
        positions[index] = active
        denominator = total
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
        if denominator is not None and denominator > len(expected) - int(count):
            sys.exit("Progress denominator includes disabled cases")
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
unreported = announced - seen.keys()
if unreported:
    print("Announcements without verified outcomes:", sorted(unreported))
    for line in text.splitlines():
        # Report only lengths, never test payloads.
        if "OK (" in line and not verified.fullmatch(line):
            print("Unrecognized OK line length", len(line))
if complete and deferred:
    remaining = expected - seen.keys()
    if len(remaining) != sum(n for n, _ in deferred.values()):
        sys.exit("Unreconciled skip IDs")
    reason = next(iter(deferred.values()))[1] if len(deferred) == 1 else "skip\ttruncated-reasons"
    for key in remaining:
        record(key, reason)
if not disabled <= expected or any(key in seen and seen[key] != "disabled\tupstream" for key in disabled):
    sys.exit("Unconditional disabled cases disagree with results")
# Parallel workers may finish in any order. The harness assigns ordinals
# in ascending ID order after preflight, before any runtime skips.
if denominator is not None:
    available = sorted(expected - disabled)
    rank = {key: i for i, key in enumerate(available, 1)}
    required = {key for key, value in seen.items() if value == "pass" or value.startswith("fail")}
    if not required <= rank.keys():
        sys.exit("Disabled test reported as executed")
    prior = 0
    assigned = 0
    for current, key in [*sorted(positions.items()), (denominator + 1, None)]:
        limit = rank[key] if key is not None else len(available) + 1
        gap = current - assigned - 1
        if not 0 <= gap <= limit - prior - 1 or sum(
                k in required for k in available[prior:limit - 1]) > gap:
            sys.exit("Impossible case-to-counter assignment")
        prior, assigned = limit, current
if disabled - seen.keys():
    complete = False
if any(seen.get(key) != "fail\tharness" for key in failed_ids):
    sys.exit("Failure marker conflicts with passing outcomes")
if any(not seen.get(key, "").startswith(("skip\t", "disabled\t")) for key in explicit_skips):
    sys.exit("Reported skip conflicts with case outcomes")
for key in alerts:
    if seen.get(key) == "pass":
        seen[key] = "unavailable\tmemory-output-missing"
with report.open("a") as out:
    for key, verdict in sorted(seen.items()):
        status, sep, reason = verdict.partition("\t")
        out.write(f"{status}\t{key}{sep}{reason}\n")
if failed_ids or not complete or len(seen) != len(expected) or passed != ran or announced != {
        k for k, v in seen.items() if v == "pass" or v.startswith("fail")}:
    sys.exit("Incomplete or failed curl harness")
if any(s in text for s in ("FAIL-IGNORED", "FAIL-RETRIED", "TESTFAIL:", "** ALERT! memory tracking")):
    sys.exit("Incomplete or failed curl harness")
