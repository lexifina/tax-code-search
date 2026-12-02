#!/usr/bin/env python3
"""Effect assessment helpers for the tax-code fault registry (tax code search session, 1 Dec 2026).
  python3 eff_tools.py next <job> <shard 1-4> [n]   print the next n (default 25) records of queue_<shard>.jsonl not yet in <job>.jsonl
  python3 eff_tools.py write <job>                  read JSON lines on stdin, validate, append to effects/<job>.jsonl
  python3 eff_tools.py count <job> <shard>          done / total for the shard
Each assessment line: {"id", "effect", "money_usd_year", "per_taxpayer_usd_year", "who", "confidence", "basis"}."""
import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '../..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import json, os, sys, time
D = _tcs_expand('~/detectors/effects')
EFFECTS = ('over_10k', 'under_10k', 'tax_owed_unsized', 'procedure', 'no_figure_change')
def done(job):
    p = os.path.join(D, job + '.jsonl'); s = set()
    if os.path.exists(p):
        for l in open(p, encoding='utf-8'):
            try: s.add(json.loads(l)['id'])
            except Exception: pass
    return s
def shard(k):
    return [json.loads(l) for l in open(os.path.join(D, 'queue_%s.jsonl' % k), encoding='utf-8') if l.strip()]
cmd = sys.argv[1]
if cmd == 'next':
    job, k = sys.argv[2], sys.argv[3]; n = int(sys.argv[4]) if len(sys.argv) > 4 else 25
    seen = done(job); rows = [r for r in shard(k) if r['id'] not in seen][:n]
    for r in rows:
        print(json.dumps({x: v for x, v in r.items() if v}, ensure_ascii=False))
    print('# %d shown; %d of %d in shard %s still to assess' % (len(rows), len([r for r in shard(k) if r['id'] not in seen]), len(shard(k)), k))
elif cmd == 'write':
    job = sys.argv[2]; ok = bad = 0; now = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    with open(os.path.join(D, job + '.jsonl'), 'a', encoding='utf-8') as f:
        for l in sys.stdin:
            l = l.strip()
            if not l: continue
            try:
                e = json.loads(l); assert e.get('id') and e.get('effect') in EFFECTS and e.get('basis')
                m = e.get('money_usd_year')
                assert m is None or isinstance(m, (int, float))
                if e['effect'] in ('over_10k', 'under_10k'): assert isinstance(m, (int, float)) and m > 0
                e['job'] = job; e['utc'] = now
                f.write(json.dumps(e, ensure_ascii=False) + '\n'); ok += 1
            except Exception as x:
                bad += 1; print('REJECTED:', l[:160], '|', type(x).__name__)
    print('written', ok, 'rejected', bad)
elif cmd == 'count':
    job, k = sys.argv[2], sys.argv[3]; seen = done(job); rows = shard(k)
    print('done %d of %d' % (sum(1 for r in rows if r['id'] in seen), len(rows)))
