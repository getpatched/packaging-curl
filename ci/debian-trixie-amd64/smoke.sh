#!/usr/bin/env bash
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp "$(dirname "$0")/../../tests/fixtures/file-transfer.txt" "$work/input"
curl --silent --show-error --fail --proto '=file' "file://$work/input" --output "$work/output"
cmp "$work/input" "$work/output"
python3 "$(dirname "$0")/netrc-effective-url.py"
