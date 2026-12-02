import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '../..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import json, os, csv, sys, re, collections, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from taxkw import classify, taxlike
os.chdir(_tcs_expand('~/laws'))
csv.field_size_limit(10**9)
D25 = '2025-01-01'

def unarchive(u):
    if not u: return u
    m = re.match(r'https?://web\.archive\.org/web/\d+[a-z_]*/(.*)', u)
    return m.group(1) if m else u

codes = json.load(open('repo_codes.json'))
inv = {}
acts_out = {}
for repo in sorted(os.listdir('raw')):
    p = f'raw/{repo}/versions.json'
    rec = {'repo': repo, 'code': (codes.get(repo) or [None])[0], 'level': (codes.get(repo) or [None, None])[1]}
    if not os.path.exists(p):
        rec['layout'] = 'nonstandard'
        inv[repo] = rec; continue
    try:
        d = json.load(open(p))
    except Exception as e:
        rec['layout'] = f'bad versions.json: {e}'; inv[repo] = rec; continue
    acts = d.get('acts', [])
    rec['layout'] = 'versions.json'
    rec['acts'] = len(acts)
    lawsurl = {}
    if os.path.exists(f'raw/{repo}/laws.csv'):
        try:
            for r in csv.DictReader(open(f'raw/{repo}/laws.csv', encoding='utf-8')):
                lawsurl[r.get('key')] = r
        except Exception: pass
    alld = []
    tax = []
    for a in acts:
        vs = [v for v in a.get('versions', []) if v.get('from')]
        fr = sorted(v['from'] for v in vs)
        if fr: alld += [fr[0], fr[-1]]
        title = a.get('title') or ''; short = a.get('short') or ''; slug = a.get('slug') or ''
        tags = classify(title, short, slug)
        if not tags or not taxlike(title, short, slug):
            continue
        path = a.get('path') or slug
        if a.get('unit') and not a.get('path'):
            path = f"{a['unit']}/{slug}"
        inforce = [v for v in vs if v['from'] <= D25]
        v25 = sorted(inforce, key=lambda v: v['from'])[-1] if inforce else None
        ch25 = sorted(v['from'] for v in vs if '2025-01-01' < v['from'] <= '2025-12-31')
        tax.append({'slug': slug, 'path': path, 'title': title[:300], 'short': short[:120], 'tags': tags,
                    'url': a.get('url'), 'first': fr[0] if fr else None, 'last': fr[-1] if fr else None, 'nver': len(vs),
                    'in_force_2025_01_01': v25['from'] if v25 else None,
                    'source_2025': unarchive(v25.get('source_url')) if v25 else None,
                    'source_2025_raw': v25.get('source_url') if v25 else None,
                    'units_2025': v25.get('units') if v25 else None,
                    'changes_2025': ch25, 'status_2025': v25.get('status') if v25 else None,
                    'to_2025': v25.get('to') if v25 else None})
    rec['earliest'] = min(alld) if alld else None
    rec['latest'] = max(alld) if alld else None
    rec['tax_acts'] = len(tax)
    tc = collections.Counter(t for x in tax for t in x['tags'])
    rec['tax_tags'] = dict(tc)
    inv[repo] = rec
    acts_out[repo] = tax
json.dump(inv, open('inv_repos.json', 'w'), ensure_ascii=False, indent=1)
json.dump(acts_out, open('inv_taxacts.json', 'w'), ensure_ascii=False)
print(len(inv), sum(1 for r in inv.values() if r.get('tax_acts')), sum(len(v) for v in acts_out.values()))
