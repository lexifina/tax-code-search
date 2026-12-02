# Candidate acts per entry: heading tags + overlap with the law named in the entry's note.
import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '../..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import json, os, sys, re, collections, unicodedata
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from taxkw import HEAD_TAGS, norm, classify
os.chdir(_tcs_expand('~/laws'))

FIX = {'ad': 'andorra', 'am': 'armenia', 'at': 'austria', 'au': 'australia', 'az': 'azerbaijan', 'bd': 'bangladesh', 'by': 'belarus',
       'bz': 'belize', 'ca': 'canada', 'ch': 'switzerland', 'cn': 'china', 'cn-hk': 'hong-kong', 'cn-mo': 'macau', 'cz': 'czechia',
       'de': 'germany', 'dk': 'denmark', 'do': 'dominican-republic', 'ee': 'estonia', 'es': 'spain', 'fi': 'finland', 'fj': 'fiji',
       'fr': 'france', 'ge': 'georgia', 'hr': 'croatia', 'ie': 'ireland', 'it': 'italy', 'jp': 'japan', 'lu': 'luxembourg', 'mc': 'monaco',
       'mn': 'mongolia', 'mt': 'malta', 'ni': 'nicaragua', 'nr': 'nauru', 'pk': 'pakistan', 'pl': 'poland', 'pt': 'portugal', 'sa': 'saudi-arabia',
       'se': 'sweden', 'sg': 'singapore', 'si': 'slovenia', 'sk': 'slovakia', 'sm': 'san-marino', 'th': 'thailand', 'tr': 'turkey',
       'tt': 'trinidad-and-tobago', 'tw': 'taiwan', 'uk': 'united-kingdom', 'us': 'united-states', 'xk': 'kosovo', 'tv': 'tuvalu', 'uz': 'uzbekistan',
       'hu': 'hungary', 'cr': 'costa-rica', 'rw': 'rwanda', 'li': 'liechtenstein'}

def repo_for(cc, codes):
    if cc in FIX: return FIX[cc] + '-law'
    for r, (c, l) in codes.items():
        if c and str(c).upper() == cc.upper() and l in (None, 'country') and r.count('-') <= 3:
            return r
    return None

STOP = set('''the and of for on in to by a an act law code tax taxes duty duties no not read was were with from as at or is be this that are its rate rates
          de la le les des du et en el los las del y por para con al una un que se sur au aux il di da do dos das em na no ou e o a
          ley loi lei legge gesetz decreto decret decree art article articles section sections s ss amended amendment 2025 2024 2023 pass grade
          read text texts found official source sources page pages pdf ocr cap chapter part schedule'''.split())

def toks(s):
    return set(w for w in re.findall(r'[\w]{4,}', norm(s)) if w not in STOP and not w.isdigit())

def ids(s):
    # law identifiers: numbers like 25/2022, 1395/2025, 52:01, "No. 25 of 2022"
    n = norm(s)
    out = set(re.findall(r'\b\d{1,5}[/:.-]\d{2,4}\b', n))
    for a, b in re.findall(r'\bno\.?\s*(\d{1,5})\s+of\s+(\d{4})', n): out.add(f'{a}/{b}')
    for a, b in re.findall(r'\b(\d{1,5})\s+of\s+(\d{4})\b', n): out.add(f'{a}/{b}')
    return out

GENERAL = re.compile(r'tax code|code general des impots|code des impots|codigo tributario|código tributário|codigo fiscal|code fiscal|'
                     r'налоговый кодекс|податковий кодекс|tax administration|tax procedure|loi de finances|finance act|finance law|ley de presupuesto|'
                     r'presupuesto general|orcamento do estado|loi des finances|budget|ley de ingresos|appropriation|ley de hacienda|codigo de hacienda|'
                     r'cgi\b|code general|impots|tributar|fiscal|revenue', re.I)

AMEND = re.compile(r'amend|modif|izmjen|изменени|изменува|допълн|дополн|wijzig|zmen|změn|zmien|nowelizac|reforma|altera |ändern|anderung|änderung|aufheb|repeal|derog|abroga|'
                   r'ndryshim|shtes|o izmen|o dopun|изменен|внесени|змін|değişiklik|ergänz|prorroga|prórroga|suspension|suspensión|exonera|exención|exencion|exemption|waiver|condona|'
                   r'concede|concédese|autoriza|declárase|deducible|faljen|falje|mesures exceptionnelles|transitor|interpreta', re.I)
TREATY = re.compile(r'convenio|convention|conven[cç]|agreement|acuerdo|accord|treaty|tratado|marrëveshj|sporazum|споразум|ugovor|verdrag|abkommen|protocol|protocolo|'
                    r'double tax|doble imposici|doble tributaci|evitar la doble|кон?венци|اتفاقي', re.I)
CODE = re.compile(r'\bcode\b|codigo|código|codice|codul|kodeks|kodex|kodiks|кодекс|kanunu|\bkod\b|tax act\b|tax law\b|consolidat|texto unico|texto único|tuo\b|refundido|'
                  r'ley del impuesto|ley de impuesto|loi relative|zakon o porezu|zakon o akciz|закон за акциз|закон за данъц|закон за данок|закон за акцизи|zakon o doprinos|legea nr\. 227/2015|codul fiscal', re.I)

def main():
    codes = json.load(open('repo_codes.json'))
    taxacts = json.load(open('inv_taxacts.json'))
    nonstd = json.load(open('inv_nonstd.json')) if os.path.exists('inv_nonstd.json') else {}
    ents = (json.load(open('entries.json')) if os.path.exists('entries.json') else [])
    out = []
    for e in ents:
        repo = repo_for(e['cc'], codes)
        T = ' '.join([e.get('tax') or '', str(e.get('statute') or ''), ' '.join(map(str, e.get('unsupported') or [])), str(e.get('tried') or ''), str(e.get('triage_note') or '')])
        tt = toks(T); ti = ids(T)
        want = [t for t in HEAD_TAGS.get(e['oecd'], []) if t != 'GEN']
        if e['oecd'] == '6000':
            want = [t for t in classify(e.get('tax') or '') if t not in ('GEN', 'INC')] or ['SALES', 'TRANS']
        acts = []
        layout = None
        if repo and repo in taxacts:
            acts = taxacts[repo]; layout = 'versions.json'
        elif repo and repo in nonstd and 'tax_acts' in nonstd[repo]:
            acts = [dict(a, slug=a['path'].split('/')[-1]) for a in nonstd[repo]['tax_acts']]; layout = 'nonstandard'
        cands = []
        for a in acts:
            label = ' '.join([a.get('title') or '', a.get('short') or '', a.get('slug') or '', a.get('path') or ''])
            at = toks(label); ai = ids(label)
            head = len(set(a['tags']) & set(want))
            gen = 1 if GENERAL.search(norm(label)) else 0
            ov = len(at & tt)
            idm = len(ai & ti)
            nl = norm(label)
            amend = 1 if AMEND.search(nl) else 0
            treaty = 1 if TREATY.search(nl) else 0
            code = 1 if CODE.search(nl) else 0
            import math
            units = a.get('units_2025') or a.get('units') or 0
            score = 3 * head + gen + min(ov, 6) + 4 * idm - 3 * amend - 8 * treaty + 2 * code + min(math.log10(units + 1), 3)
            if head == 0 and idm == 0 and ov < 2 and not gen: continue
            if head == 0 and idm == 0 and ov < 3: continue
            cands.append((score, head, gen, ov, idm, a))
        cands.sort(key=lambda x: -x[0])
        out.append({'key': f"{e['dir']}/{e['cc']}#{e['idx']}", 'region': e['region'], 'cc': e['cc'], 'oecd': e['oecd'], 'kind': e['kind'],
                    'tax': e['tax'], 'repo': repo, 'layout': layout,
                    'cands': [{'score': round(s, 2), 'head': h, 'gen': g, 'ov': o, 'idm': i, 'path': a['path'], 'title': a.get('title') or a.get('short'),
                               'tags': a['tags'], 'units': a.get('units_2025') or a.get('units')} for s, h, g, o, i, a in cands[:12]]})
    json.dump(out, open('cands.json', 'w'), ensure_ascii=False, indent=0)
    c = collections.Counter((x['region'], bool(x['cands'])) for x in out)
    print(c)
    print('no repo', collections.Counter(x['cc'] for x in out if not x['repo']))
    print('no acts', collections.Counter(x['cc'] for x in out if x['repo'] and not x['layout']))

if __name__ == '__main__':
    main()
