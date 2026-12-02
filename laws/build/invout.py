# Write INVENTORY.json and INVENTORY.md
import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '../..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import json, os, sys, collections, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from match import repo_for, AMEND, TREATY
os.chdir(_tcs_expand('~/laws'))
inv = json.load(open('inv_repos.json'))
ta = json.load(open('inv_taxacts.json'))
ns = json.load(open('inv_nonstd.json')) if os.path.exists('inv_nonstd.json') else {}
codes = json.load(open('repo_codes.json'))
ents = (json.load(open('entries.json')) if os.path.exists('entries.json') else [])
cc_of_repo = {}
for e in ents:
    r = repo_for(e['cc'], codes)
    if r: cc_of_repo[r] = e['cc']
HEADS = {'EXC': 'excise', 'PROP': 'property', 'TRANS': 'transfer/stamp', 'VEH': 'vehicles', 'SSC': 'social security', 'PAY': 'payroll/work permits',
         'INH': 'inheritance/gift', 'WEALTH': 'wealth', 'CUST': 'customs', 'VAT': 'VAT/GST', 'SALES': 'sales/services', 'INC': 'income/profits', 'GEN': 'general tax/finance'}

def core(acts):
    # base acts first (not amending, not treaties), larger first
    def k(a):
        t = (a.get('title') or '') + ' ' + (a.get('path') or '')
        return (bool(TREATY.search(t)), bool(AMEND.search(t)), -(a.get('units_2025') or a.get('units') or 0))
    return sorted(acts, key=k)

out = []
for repo in sorted(set(list(inv) + list(ns))):
    r = inv.get(repo, {'repo': repo})
    rec = {'repo': repo, 'url': f'https://github.com/lexifina/{repo}', 'code': r.get('code'), 'level': r.get('level'),
           'country_cc_in_tax_model': cc_of_repo.get(repo), 'layout': r.get('layout')}
    if repo in ta or r.get('layout') == 'versions.json':
        acts = ta.get(repo, [])
        rec.update({'acts': r.get('acts'), 'earliest_version': r.get('earliest'), 'latest_version': r.get('latest'), 'date_basis': 'data/versions.json in-force dates'})
    else:
        n = ns.get(repo, {})
        acts = n.get('tax_acts', [])
        rec.update({'acts': n.get('act_dirs'), 'files': n.get('files'), 'date_basis': 'commit dates (treeless clone)'})
        p = f'dates/{repo}.txt'
        if os.path.exists(p):
            t = open(p).read().split()
            if len(t) >= 2: rec['earliest_commit'], rec['latest_commit'] = t[0], t[1]
            if len(t) >= 3: rec['commits'] = int(t[2])
    tags = collections.Counter(t for a in acts for t in a['tags'] if t != 'GEN')
    base = [a for a in acts if not AMEND.search((a.get('title') or '') + ' ' + a['path']) and not TREATY.search((a.get('title') or ''))]
    rec['tax_acts'] = len(acts)
    rec['tax_base_acts'] = len(base)
    rec['by_heading'] = {HEADS[k]: v for k, v in tags.most_common()}
    rec['tax_acts_list'] = [{'path': a['path'], 'title': (a.get('title') or '')[:200], 'tags': a['tags'],
                             'in_force_2025_01_01': a.get('in_force_2025_01_01'), 'changes_2025': a.get('changes_2025'),
                             'first': a.get('first'), 'last': a.get('last'), 'url': a.get('url')} for a in core(acts)]
    out.append(rec)
json.dump(out, open('INVENTORY.json', 'w'), ensure_ascii=False, indent=1)

def short(t):
    t = re.sub(r'\s+', ' ', t or '').strip()
    return (t[:70] + '…') if len(t) > 70 else t
L = ['# Inventory: tax-relevant laws in the lexifina `<country>-law` repositories', '',
     f'Built {__import__("datetime").date.today()} from each repository\'s `data/versions.json` (or, for the {sum(1 for r in out if r["layout"] != "versions.json")} repositories with another layout, the HEAD tree plus the repository\'s own manifest). '
     'Tax relevance is a multilingual keyword match on act titles and folder names; "base" excludes amending acts and treaties. Full lists: `INVENTORY.json`.', '',
     f'- Repositories: {len(out)} ({sum(1 for r in out if r["level"] in (None, "country"))} national or unlabelled); with at least one tax-relevant act: {sum(1 for r in out if r["tax_acts"])}; with a tax-relevant base act: {sum(1 for r in out if r["tax_base_acts"])}.',
     f'- Repositories of countries covered by the reference tax calculator: {sum(1 for r in out if r["country_cc_in_tax_model"])}.', '',
     '| cc | repo | layout | acts | tax acts (base) | headings | main tax laws held | earliest | latest |', '|---|---|---|---|---|---|---|---|---|']
for r in sorted(out, key=lambda r: (r['country_cc_in_tax_model'] is None, r['country_cc_in_tax_model'] or '', r['repo'])):
    if not r['tax_acts'] and not r['country_cc_in_tax_model']: continue
    heads = ', '.join(f'{k} {v}' for k, v in list(r['by_heading'].items())[:5])
    main = '; '.join(short(a['title'] or a['path']) for a in r['tax_acts_list'][:4])
    e = r.get('earliest_version') or r.get('earliest_commit') or ''
    l = r.get('latest_version') or r.get('latest_commit') or ''
    L.append(f"| {r['country_cc_in_tax_model'] or ''} | {r['repo']} | {'v' if r['layout'] == 'versions.json' else 'other'} | {r.get('acts') or ''} | {r['tax_acts']} ({r['tax_base_acts']}) | {heads} | {main.replace('|', '/')} | {e} | {l} |")
open('INVENTORY.md', 'w').write('\n'.join(L) + '\n')
print(len(out), sum(1 for r in out if r['tax_acts']), sum(1 for r in out if r['tax_base_acts']))
