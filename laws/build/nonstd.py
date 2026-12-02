# Inventory of repos without data/versions.json: act folders from the HEAD tree (shallow blobless clone),
# titles from whatever manifest the repo carries (rows / objects that name the folder).
import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '../..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import json, os, sys, subprocess, collections, csv, io, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from taxkw import classify, taxlike
os.chdir(_tcs_expand('~/laws'))
SKIP_TOP = {'data', 'tools', 'visualisations', 'vulnerabilities', 'build', 'registry'}
MANIFESTS = ['laws.csv', 'data/laws.csv', 'acts.csv', 'data/acts.csv', 'data/akty.csv', 'data/atti.csv', 'data/ustawy.csv', 'data/titles.csv',
             'data/zakoni.json', 'data/versioni.json', 'data/versoes.json', 'data/verzie.json', 'data/razlicice.json', 'data/versioner.json',
             'data/versioonid.json', 'data/versionen.json', 'data/fassungen.json', 'data/verzije.json', 'data/history.json', 'data/laws.json',
             'data/paths.json', 'data/acts.json', 'normas.tsv', 'instruments.csv', 'love.csv', 'erlasse.csv', 'akti.csv', 'predpisy.csv', 'atos.csv',
             'data/erlasse.csv', 'data/akti.csv']
MAXM = 60_000_000

def git(g, *a):
    return subprocess.run(['git', '-C', g] + list(a), capture_output=True, text=True).stdout

ALIAS = {}

def walk(o, acc):
    if isinstance(o, dict):
        if len(o) > 50 and sum(isinstance(v, str) for v in o.values()) > 0.8 * len(o):
            for k, v in o.items():
                if isinstance(v, str):
                    ALIAS.setdefault(v.strip('/'), str(k)); acc.append([str(k), v])
            return
        strs = [str(v) for v in o.values() if isinstance(v, (str, int))]
        if strs: acc.append(strs + [str(k) for k in o.keys() if len(str(k)) > 3])
        for v in o.values(): walk(v, acc)
    elif isinstance(o, list):
        for v in o: walk(v, acc)

out = {}
repos = [l.strip() for l in open('nonstd.txt') if l.strip()]
only = sys.argv[1:]
for repo in repos:
    if only and repo not in only: continue
    g = f'shallow/{repo}.git'
    if not os.path.isdir(g): out[repo] = {'error': 'no clone'}; continue
    files = [x for x in git(g, 'ls-tree', '-r', '-z', '--name-only', 'HEAD').split('\0') if x]
    acts = collections.Counter()
    for f in files:
        if not f.endswith('.md'): continue
        parts = f.split('/')
        if len(parts) < 2 or parts[0] in SKIP_TOP or parts[0].startswith('.'): continue
        acts['/'.join(parts[:-1])] += 1
    # titles from manifests: rows that mention the folder's last segment
    rows = []
    ALIAS.clear()
    for m in MANIFESTS:
        s = git(g, 'cat-file', '-s', f'HEAD:{m}').strip()
        if not s or int(s) > MAXM: continue
        txt = git(g, 'cat-file', '-p', f'HEAD:{m}')
        if m.endswith('.json'):
            try: walk(json.loads(txt), rows)
            except Exception: pass
        else:
            delim = '\t' if m.endswith('.tsv') else ','
            try:
                for r in csv.reader(io.StringIO(txt), delimiter=delim): rows.append(r)
            except Exception: pass
    index = collections.defaultdict(list)
    for r in rows:
        joined = ' | '.join(x for x in r if x)[:600]
        for x in r:
            x = str(x).strip().strip('/')
            if 0 < len(x) < 200 and ' ' not in x:
                index[x].append(joined)
                index[x.split('/')[-1]].append(joined)
    res = []
    for path, n in acts.items():
        base = path.split('/')[-1]
        keys = [path, base]
        al = ALIAS.get(path)
        if al:
            keys += [al, al.split('/')[-1]] + [f'{pre}/{al.split("/")[-1]}' for pre in ('law', 'act', 'acts', 'code')]
        cand = []
        for k in keys:
            # prefer rows that are not bare [key, folder] alias pairs
            rows_k = [r for r in index.get(k, []) if r.count(' | ') >= 2]
            if rows_k: cand = rows_k; break
        title = cand[0] if cand else ''
        tags = classify(path, title)
        if tags and taxlike(path.replace('-', ' '), title):
            res.append({'path': path, 'units': n, 'title': title[:400], 'tags': tags})
    out[repo] = {'files': len(files), 'act_dirs': len(acts), 'tax_acts': res, 'manifest_rows': len(rows)}
    print(repo, len(files), len(acts), len(res), flush=True)
json.dump(out, open('inv_nonstd.json' if not only else 'inv_nonstd_part.json', 'w'), ensure_ascii=False, indent=0)
