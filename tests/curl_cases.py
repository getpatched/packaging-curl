import os
from pathlib import Path
import re
import sys

report, log, diagnostics = map(Path, sys.argv[1:])
expected = {int(line.split("\t")[1]) for line in report.read_text().splitlines()}
text = log.read_text(errors="replace")
seen = {}
# No diagnostic stream may supply a success or cancel a failure.
failure = re.compile(r"\bFAILED\b|\*\* MEMORY FAILURE|^\s*FAIL(?:\s+\d+)?[: ]|FAIL-IGNORED|FAIL-RETRIED|(?:IGNORED|RETRIED): failed tests:")
diagnostic_error = re.compile(
    r"(?im)^\s*(?:\d+:\s*)?(?:error:|(?:SKIP|XFAIL|XPASS|FAIL)\s*:|not ok\b)")
stderr = diagnostics.read_text(errors="replace")
if any(diagnostic_error.search(re.sub(r"\x1b\[[0-9;]*m", "", stream)) for stream in (text, stderr)):
    sys.exit("Curl harness error")
for line in stderr.splitlines():
    if failure.search(line) or re.search(r"RUN: failed to start|GnuTLS SRP client:|GP-CURL-PASS|TESTFAIL:|TESTDONE:|TESTINFO:|SKIPPED:|\*\* ALERT! memory tracking", line):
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
explicit_skips = {}
preflight = set()
runtime = set()


def stage(reason):
    # runtests.pl filters features before numbering. servers.pm can emit
    # similar diagnostics only after the test has received an ordinal.
    if (reason.startswith(("failed starting ", "failed stopping ", "no server for ")) or reason.endswith(" server support")
            or reason in ("no stunnel", "no gnutls-serv", "no server specified",
                          "no gnutls-serv (with SRP support)", "openssl engine not supported",
                          "CURLOPT_CAINFO_BLOB is not supported")):
        return "runtime"
    if reason in ("curl lacks TLS-SRP support", "curl lacks TLS-EXT support"):
        return "ambiguous"
    if reason.startswith(("curl lacks ", "curl has ", "disabled by ")):
        return "preflight"
    return "ambiguous"


def classify(key, when):
    if when == "preflight":
        preflight.add(key)
    elif when == "runtime":
        runtime.add(key)



if "RUN: failed to start" in text:
    sys.exit("Server startup failed")
probes = [line for line in text.splitlines() if "GnuTLS SRP client:" in line]
if probes and probes != ["GnuTLS SRP client: unimplemented"]:
    sys.exit("Unexpected SRP client evidence")
previous = ""
for line in text.splitlines():
    if re.fullmatch(flags + " *", previous) and line.startswith("OK ("):
        line = previous.rstrip() + " " + line
    previous = line
    if skipped_line := re.match(r"^\s*test (\d+) SKIPPED:", line):
        key = int(skipped_line[1])
        if key in explicit_skips or key not in expected:
            sys.exit("Unexpected or duplicate explicit skip")
        explicit_skips[key] = line.split("SKIPPED:", 1)[1].strip()
        classify(key, stage(explicit_skips[key]))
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
        if os.environ.get("GP_CURL_PROFILE") == "debug-memory" and line[8] != "m":
            # Pure Perl commands have no libcurl allocation log.
            definition = Path(f"tests/data/test{active}").read_text(errors="replace")
            if not re.search(r'^<command type="perl">$' , definition, re.M):
                sys.exit(f"Missing allocation check for {active}")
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
cutoffs = []
mixed = set()
group_names = set()
disabled = {int(x) for x in Path("tests/data/DISABLED").read_text().split("%if", 1)[0].splitlines()
            if x.strip().isdigit()}
if sum(int(group[1]) for group in groups) > len(expected):
    sys.exit("More skips than cases")
for why, count, listed, more in groups:
    ordered = [int(k) for k in listed.split(", ")]
    ids = set(ordered)
    if why in group_names or ordered != sorted(ids) or len(ids) != (min(9, int(count)) if more else int(count)):
        sys.exit("Unexpected skip list structure")
    group_names.add(why)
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
            if ordered != sorted(disabled)[:len(ordered)]:
                sys.exit("Disabled skip list does not match the pinned IDs")
            ids, rest = disabled, 0
    # Arrival order can differ from the numerically sorted summary.
    # An explicit ID after the cutoff consumes one of this group's slots.
    cutoff = max(ids)
    for key, reason in explicit_skips.items():
        if reason == why and key not in ids:
            if key <= cutoff or not rest:
                sys.exit("Explicit skip disagrees with reported group")
            ids.add(key)
            rest -= 1
    for key in ids:
        if key in explicit_skips and explicit_skips[key] != why:
            sys.exit("Inconsistent reported skip reason")
        classify(key, stage(why))
        record(key, value)
    if rest:
        deferred[why] = (rest, value)
        cutoffs.extend([(cutoff, stage(why))] * rest)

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
    stages = {stage(why) for why in deferred}
    # The first nine IDs per restraint are printed in ascending order.
    if len(stages) > 1:
        if "ambiguous" in stages:
            sys.exit("Unresolved skip stages")
        mixed = remaining
    for key, (cutoff, _) in zip(sorted(remaining), sorted(cutoffs)):
        if key <= cutoff:
            sys.exit("Omitted skip precedes an explicitly listed ID")
        if key in explicit_skips:
            sys.exit("Unrecognized deferred skip reason")
        if len(stages) == 1:
            classify(key, next(iter(stages)))
        record(key, reason)
if not disabled <= expected or any(key in seen and seen[key] != "disabled\tupstream" for key in disabled):
    sys.exit("Unconditional disabled cases disagree with results")
# Parallel workers may finish in any order. The harness assigns ordinals
# in ascending ID order after preflight, before any runtime skips.
if denominator is not None:
    available = sorted(expected - disabled - preflight)
    rank = {key: i for i, key in enumerate(available, 1)}
    required = runtime | {key for key, value in seen.items() if value == "pass" or value.startswith("fail")}
    if not required <= rank.keys():
        sys.exit("Disabled test reported as executed")
    # For mixed truncated lists, track feasible counts of runtime
    # omissions. Each printed cutoff must precede its omitted IDs.
    from bisect import bisect_left
    starts = {kind: sorted(limit for limit, tag in cutoffs if tag == kind)
              for kind in ("runtime", "preflight")}
    possible = {0}
    consumed = 0
    prior = 0
    assigned = 0
    for current, key in [*sorted(positions.items()), (denominator + 1, None)]:
        limit = rank[key] if key is not None else len(available) + 1
        gap = current - assigned - 1
        if not 0 <= gap <= limit - prior - 1 or sum(
                k in required for k in available[prior:limit - 1]) > gap:
            sys.exit("Impossible case-to-counter assignment")
        if mixed:
            interval = available[prior:limit - 1]
            slots = [k for k in interval if k in mixed]
            known = sum(k in required for k in interval)
            flexible = len(interval) - known - len(slots)
            low = max(0, gap - known - flexible)
            high = min(len(slots), gap - known)
            if slots:
                candidates = {(r, r) for r in possible}
                for slot in slots:
                    consumed += 1
                    runtime_max = bisect_left(starts["runtime"], slot)
                    runtime_min = consumed - bisect_left(starts["preflight"], slot)
                    candidates = {(old, r + extra) for old, r in candidates for extra in (0, 1)
                                  if runtime_min <= r + extra <= runtime_max and r + extra - old <= high}
                    if not candidates:
                        sys.exit("Impossible truncated skip assignment")
                possible = {n for old, n in candidates if low <= n - old <= high}
                if not possible:
                    sys.exit("Inconsistent runtime skip count")
        prior, assigned = limit, current
    if mixed and len(starts["runtime"]) not in possible:
        sys.exit("Incomplete assignment of truncated skips")
if disabled - seen.keys():
    complete = False
if any(seen.get(key) != "fail\tharness" for key in failed_ids):
    sys.exit("Failure marker conflicts with passing outcomes")
if any(not seen.get(key, "").startswith(("skip\t", "disabled\t")) for key in explicit_skips):
    sys.exit("Reported skip conflicts with case outcomes")
markers = []
for line in text.splitlines():
    if "GP-CURL-PASS" in line:
        marker = re.fullmatch(r"GP-CURL-PASS ([0-9]+)", line)
        if not marker:
            sys.exit("Malformed curl pass marker")
        markers.append(int(marker[1]))
if len(set(markers)) != len(markers) or set(markers) != {k for k, v in seen.items() if v == "pass"}:
    sys.exit("Pass markers disagree with verified curl successes")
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
