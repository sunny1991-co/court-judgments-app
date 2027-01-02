#!/usr/bin/env bash
# Upload files to a release one at a time: unchanged files (same SHA-256 digest) are skipped, and a
# failed upload is retried with a pause. `gh release upload --clobber` of 256 files at once stopped on
# GitHub HTTP 500 errors (02-01-2027) and left the PDF lookup with missing files.
# Usage: bash pipeline/release_upload.sh <tag> <file>...
set -uo pipefail
TAG=$1; shift
declare -A have
while IFS=$'\t' read -r name digest; do
  [ -n "$name" ] && have["$name"]=$digest
done < <(gh api "repos/$GITHUB_REPOSITORY/releases/tags/$TAG" --jq '.assets[] | [.name, (.digest // "-")] | @tsv')
fail=0; sent=0
for f in "$@"; do
  n=$(basename "$f")
  [ "${have[$n]:-}" = "sha256:$(sha256sum "$f" | cut -d' ' -f1)" ] && continue
  tries=0
  until gh release upload "$TAG" "$f" --clobber >/dev/null 2>err.txt; do
    tries=$((tries + 1))
    if [ $tries -ge 6 ]; then echo "upload failed: $n: $(head -c 200 err.txt)"; fail=1; break; fi
    echo "retry $n ($tries): $(head -c 120 err.txt)"; sleep $((20 * tries))
  done
  sent=$((sent + 1)); sleep 1
done
echo "uploaded $sent of $# files to $TAG"
exit $fail
