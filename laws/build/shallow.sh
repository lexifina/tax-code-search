#!/bin/bash
TCS_ROOT="${TCS_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"; TCS_TMP="${TCS_TMP:-$TCS_ROOT/.work/tmp}"; mkdir -p "$TCS_TMP"; export TCS_ROOT TCS_TMP
cd "$TCS_ROOT/laws"
mkdir -p shallow
for d in raw/*/; do n=$(basename $d); [ -f raw/$n/versions.json ] || echo $n; done > nonstd.txt
cat nonstd.txt | xargs -P 12 -I{} bash -c 'cd shallow; [ -d {}.git ] || timeout 1200 git clone -q --bare --depth 1 --filter=blob:none https://github.com/lexifina/{} {}.git 2>&1 | tail -1'
du -sh shallow
for g in shallow/*.git; do n=$(basename $g .git); echo "== $n $(git -C $g log -1 --format=%ad --date=short) files=$(git -C $g ls-tree -r --name-only HEAD | wc -l)"; git -C $g ls-tree --name-only HEAD | tr '\n' ' '; echo; git -C $g ls-tree --name-only HEAD:data 2>/dev/null | tr '\n' ' '; echo; done > nonstd_layout.txt
wc -l nonstd_layout.txt
