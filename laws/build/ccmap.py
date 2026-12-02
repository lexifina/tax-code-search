import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '../..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import json,glob,os,collections
os.chdir(_tcs_expand('~/laws'))
codes={}
for d in sorted(os.listdir('raw')):
    code=None;level=None
    for fn in ('jurisdiction.json','repo.json'):
        p=f'raw/{d}/{fn}'
        if os.path.exists(p):
            try:
                j=json.load(open(p))
                code=code or j.get('code') or j.get('country'); level=level or j.get('level')
            except Exception as e: pass
    if os.path.exists(f'raw/{d}/versions.json') and not code:
        try: code=json.load(open(f'raw/{d}/versions.json')).get('country')
        except: pass
    codes[d]=(code,level)
json.dump(codes,open('repo_codes.json','w'),indent=0)
ents=(json.load(open('entries.json')) if os.path.exists('entries.json') else [])
ccs=sorted(set((e['cc'],e['country']) for e in ents))
by=collections.defaultdict(list)
for r,(c,l) in codes.items():
    if c: by[str(c).upper()].append(r)
miss=[]
for cc,country in ccs:
    rs=by.get(str(country).upper(),[]) or by.get(cc.upper(),[])
    nat=[r for r in rs if codes[r][1] in (None,'country')]
    print(cc,country,nat if nat else rs)
nocode=[r for r,(c,l) in codes.items() if not c]; print('NOCODE',nocode)
