#!/bin/bash
TCS_ROOT="${TCS_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"; TCS_TMP="${TCS_TMP:-$TCS_ROOT/.work/tmp}"; mkdir -p "$TCS_TMP"; export TCS_ROOT TCS_TMP
# run_all.sh: every detector, then the clustering. One process at nice 15, under a lock, with a log.
# usage: run_all.sh [--only xref,defs] [--help]     (cron line in README.md; not installed)
cd "$(dirname "$0")" || exit 1
if [ "$1" = "--help" ] || [ "$1" = "-h" ]; then sed -n 2,4p "$0"; exit 0; fi
ONLY="${2:-xref,defs,collide,bands,marginal,lang,numbers}"
mkdir -p logs candidates
exec 9>"$TCS_TMP"/draft1.lock
flock -n 9 || { echo "$(date -u +%FT%TZ) another run holds the lock" >> logs/run_all.log; exit 0; }
if [ "$(df --output=avail -BG ~ | tail -1 | tr -dc 0-9)" -lt "${TCS_FLOOR_GB:-5}" ]; then echo "$(date -u +%FT%TZ) too little free disk: not running" >> logs/run_all.log; exit 0; fi
LOG=logs/run_$(date -u +%Y%m%dT%H%M%SZ).log
echo "$(date -u +%FT%TZ) start ($ONLY)" | tee -a logs/run_all.log > "$LOG"
for d in ${ONLY//,/ }; do
  t0=$(date +%s)
  nice -n 15 timeout 3000 python3 $d.py >> "$LOG" 2>&1
  echo "$(date -u +%FT%TZ) $d rc=$? $(( $(date +%s) - t0 ))s candidates=$(wc -l < candidates/$d.jsonl 2>/dev/null)" | tee -a logs/run_all.log >> "$LOG"
done
nice -n 15 python3 cluster.py >> "$LOG" 2>&1
echo "$(date -u +%FT%TZ) done: $(($(wc -l < queue.tsv)-1)) patterns" | tee -a logs/run_all.log >> "$LOG"
# cov1 (29 Nov 2026): the coverage inventory (coverage/jurisdictions.tsv, acts.tsv, coverage.json) is rebuilt after every clustering
nice -n 15 python3 coverage/build_coverage.py --quiet >> "$LOG" 2>&1
echo "$(date -u +%FT%TZ) coverage rebuilt" | tee -a logs/run_all.log >> "$LOG"
