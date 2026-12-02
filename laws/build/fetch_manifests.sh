#!/bin/bash
TCS_ROOT="${TCS_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"; TCS_TMP="${TCS_TMP:-$TCS_ROOT/.work/tmp}"; mkdir -p "$TCS_TMP"; export TCS_ROOT TCS_TMP
# fetch data files for each repo via raw.githubusercontent
mkdir -p "$TCS_ROOT/laws/raw"; cd "$TCS_ROOT/laws/raw"
while IFS=$'\t' read name br; do
  mkdir -p "$name"
  for f in data/versions.json data/laws.csv data/repo.json jurisdiction.json data/commits.csv data/paths.json tools/SCHEMA.md; do
    out="$name/$(basename $f)"
    [ -s "$out" ] && continue
    echo "curl -sS -f -o '$out' 'https://raw.githubusercontent.com/lexifina/$name/$br/$f' || rm -f '$out'"
  done
done < ../repos_branch.tsv | xargs -P 16 -I{} bash -c "{}"
