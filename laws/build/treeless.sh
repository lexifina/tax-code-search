#!/bin/bash
TCS_ROOT="${TCS_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"; TCS_TMP="${TCS_TMP:-$TCS_ROOT/.work/tmp}"; mkdir -p "$TCS_TMP"; export TCS_ROOT TCS_TMP
cd "$TCS_ROOT/laws"; mkdir -p git dates
cat nonstd.txt | xargs -P 6 -I{} bash -c '[ -d git/{}.git ] || timeout 3000 git clone -q --bare --filter=tree:0 --single-branch https://github.com/lexifina/{} git/{}.git >/dev/null 2>&1; git -C git/{}.git log --format=%ad --date=short 2>/dev/null | sort | sed -n "1p;\$p" | tr "\n" " " > dates/{}.txt; git -C git/{}.git rev-list --count HEAD >> dates/{}.txt 2>/dev/null'
echo done
