#!/usr/bin/env bash
# Upload out/* to release data-latest, gently (GitHub limits fast uploads).
# Files already there with the same SHA-256 digest are skipped; manifest.json goes LAST
# so the app never sees a manifest that points to files not uploaded yet.
set -euo pipefail
TAG=data-latest
gh release view "$TAG" >/dev/null 2>&1 || gh release create "$TAG" --title "Judgment data" \
  --notes "Search data for the app (auto-built weekly)." --latest=false
# Query digests from GitHub, not sizes; a same-size correction must publish.
assets=$(gh api "repos/$GITHUB_REPOSITORY/releases/tags/$TAG" --jq '.assets[] | [.name, (.digest // "-")] | @tsv')
declare -A have
while IFS=$'\t' read -r name digest; do
  [ -n "$name" ] && have["$name"]=$digest
done <<< "$assets"
# Refuse to replace a complete index with a smaller source snapshot.
if [ -n "${have[manifest.json]:-}" ]; then
  old=$(mktemp -d)
  gh release download "$TAG" -p manifest.json -D "$old"
  python pipeline/keep_dropped.py "$old/manifest.json" out
  python pipeline/check_snapshot.py "$old/manifest.json" out/manifest.json
  rm -rf "$old"
fi
upload() {
  local f=$1 n tries=0 digest
  n=$(basename "$f")
  digest="sha256:$(sha256sum "$f" | cut -d' ' -f1)"
  [ "${have[$n]:-}" = "$digest" ] && return 0
  until gh release upload "$TAG" "$f" --clobber >/dev/null 2>err.txt; do
    tries=$((tries + 1))
    if [ $tries -ge 8 ]; then cat err.txt; return 1; fi
    echo "retry $n ($tries): $(head -c 120 err.txt)"; sleep $((30 * tries))
  done
  sleep 2
}
fail=0
for f in out/*; do [ "$(basename "$f")" = manifest.json ] || upload "$f" || fail=1; done
[ $fail -eq 0 ] || { echo "some uploads failed; manifest NOT updated"; exit 1; }
upload out/manifest.json || exit 1
# remove assets that are no longer produced - but never if this build looks
# much smaller than what is published (a source hiccup must not wipe data)
old_n=${#have[@]}; new_n=$(ls out | wc -l)
if [ "$old_n" -gt 0 ] && [ $((new_n * 100)) -lt $((old_n * 90)) ]; then
  echo "new build has $new_n files vs $old_n published: keeping old files"; exit 0
fi
gh release view "$TAG" --json assets --jq '.assets[].name' | while read -r a; do
  # Only this build's own court files (hc_<court>_<bench>_*.json.gz, sc.json.gz). Other workflows keep
  # files here too: the old pattern hc_*.json.gz also matched hc_pdf_archive.json.gz (the PDF backup
  # index) and deleted it on 23-12 and 24-12-2026.
  case "$a" in hc_[0-9]*_[0-9]*_*.json.gz|sc.json.gz) [ -f "out/$a" ] || { gh release delete-asset "$TAG" "$a" -y; sleep 2; } ;; esac
done
echo "published $(ls out | wc -l) files"
