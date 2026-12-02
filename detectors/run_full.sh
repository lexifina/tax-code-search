#!/bin/bash
TCS_ROOT="${TCS_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"; TCS_TMP="${TCS_TMP:-$TCS_ROOT/.work/tmp}"; mkdir -p "$TCS_TMP"; export TCS_ROOT TCS_TMP
# Full tax-law text fetch, then the text detectors over EVERY fetched act (not the 10 largest per repo), clustering and coverage.
# 2 Dec 2026, tax code search. Log: logs/run_full.log. Detached; safe to re-run (finished repos are skipped).
cd "$TCS_ROOT/detectors" || exit 1; mkdir -p logs candidates
exec 8>"$TCS_TMP"/run_full.lock; flock -n 8 || exit 0
L=logs/run_full.log; echo "$(date -u +%FT%TZ) start fetch" >> $L
for i in 0 1 2 3; do nice -n 15 python3 fetch_corpus_full.py --per-repo 1000000 --cap-mb 4000 --shard $i/4 > logs/fetch_full_$i.log 2>&1 & done; wait
echo "$(date -u +%FT%TZ) fetch done: $(grep -h -c '^OK ' logs/fetch_full_*.log | paste -sd+ | bc) repos OK, $(grep -h '^STOP' logs/fetch_full_*.log | head -1)" >> $L
exec 9>"$TCS_TMP"/draft1.lock; flock 9
for d in xref defs; do
  t0=$(date +%s); nice -n 15 python3 $d.py --maxacts 1000000 > logs/full_$d.log 2>&1
  echo "$(date -u +%FT%TZ) $d rc=$? $(( $(date +%s) - t0 ))s candidates=$(wc -l < candidates/$d.jsonl)" >> $L
done
nice -n 15 python3 cluster.py >> logs/full_cluster.log 2>&1; echo "$(date -u +%FT%TZ) clustered: $(($(wc -l < queue.tsv)-1)) patterns" >> $L
nice -n 15 python3 coverage/build_coverage.py --quiet >> logs/full_cluster.log 2>&1; echo "$(date -u +%FT%TZ) coverage rebuilt; DONE" >> $L
