#!/usr/bin/env bash
set -euo pipefail

python3 -I /recipe/tests/test_curl_cases.py
profile=$1
report=$2
export GP_CURL_PROFILE="$profile"
case "$profile" in
  openssl) flags=(--with-openssl --with-openssl-quic --with-nghttp3 --enable-threaded-resolver) ;;
  gnutls) flags=(--with-gnutls --with-ngtcp2 --with-nghttp3 --enable-threaded-resolver) ;;
  debug-memory) flags=(--with-openssl --with-openssl-quic --with-nghttp3 --enable-debug --enable-curldebug --disable-threaded-resolver --disable-ares) ;;
  direct-ipv4) flags=(--with-openssl --disable-proxy --disable-ipv6 --without-libidn2) ;;
  *) exit 2 ;;
esac
python3 - "$report" <<'PY'
import hashlib
from pathlib import Path
import re
import sys

ids = sorted(int(p.name[4:]) for p in Path("tests/data").iterdir()
             if p.is_file() and re.fullmatch("test[0-9]+", p.name))
Path(sys.argv[1]).write_text("".join(f"case\t{i}\n" for i in ids))
# Numeric IDs from the pinned upstream tarball plus Debian's quilt series.
digest = hashlib.sha256("".join(f"{i}\n" for i in ids).encode()).hexdigest()
if digest != "442e20f5eef3f229814b28b66ba8372d3cdf0621799d2715c404aa4cffac3a1c":
    sys.exit(f"Review changed curl test inventory ({len(ids)} cases, {digest})")
PY

autoreconf -fi
./configure --disable-dependency-tracking --with-nghttp2 --with-gssapi=/usr \
  --without-libssh --with-libssh2 "${flags[@]}"
make -j2
version=$(src/curl --version)
printf '%s\n' "$version"
case "$profile" in
  openssl) grep -F 'OpenSSL/' <<<"$version"; grep -w HTTP3 <<<"$version" ;;
  gnutls) grep -F 'GnuTLS/' <<<"$version"; grep -w HTTP3 <<<"$version" ;;
  direct-ipv4)
    grep -F 'OpenSSL/' <<<"$version"
    grep -Fx '#define CURL_DISABLE_PROXY 1' lib/curl_config.h
    grep -Fx '/* #undef USE_IPV6 */' lib/curl_config.h
    grep -Fx '/* #undef HAVE_LIBIDN2 */' lib/curl_config.h
    if grep -E '^Features:.* (IPv6|IDN)( |$)' <<<"$version"; then exit 1; fi ;;
  debug-memory)
    grep -F 'OpenSSL/' <<<"$version"
    grep -w HTTP3 <<<"$version"
    grep -w Debug <<<"$version"
    grep -w TrackMemory <<<"$version"
    if grep -w AsynchDNS <<<"$version"; then exit 1; fi ;;
esac

log=$(mktemp)
trap 'rm -f "$log" "$log.err"' EXIT
status=0
timeout --kill-after=30s 30m make -C tests test "PERLFLAGS=-I/recipe/tests -MFlushHarness" \
  "TFLAGS=-a -n -c ../src/curl -j4" >"$log" 2>"$log.err" || status=$?
if grep -E '^TESTINFO: .* and [0-9]+ more\)' "$log"; then exit 1; fi
grep -E '^(GnuTLS SRP client:|RUN: failed to start|GP-CURL-PASS |TESTDONE:|TESTINFO:|TESTFAIL:|FAIL-IGNORED |IGNORED: failed tests:|FAIL-RETRIED |\*\* ALERT! memory tracking)' "$log" || status=1
python3 -I /recipe/tests/curl_cases.py "$report" "$log" "$log.err"
exit "$status"
