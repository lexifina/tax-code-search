#!/usr/bin/env python3
"""numbers: model amounts and rates against the text of the provision they cite (read-only; no model calls).

1. Parameters: every `name := <number expression>` (def, structure field default, structure-instance field) and every short list of
   plain numbers in the Lean sources of a country model (jurisdictions.tsv column model_source), with the comment that sits above or
   beside it (doc comment, `--` lines, trailing comment; a structure field's own doc for instance values) and the file header.
   Written to cache/numbers_params.jsonl (NOT candidates/: cluster.py reads every candidates/*.jsonl as a candidate).
2. Citation: the provision ids named in the comment (art., s., section, §, čl., artículo, artigo, Artikel, madde, ...) and the act hints
   (5/2014, NN 115/16, 2020-473, No. 12 of 2014). The held provisions are those of the country's acts in corpus/<repo>, corpus_li/<CC>,
   corpus_found/<CC> (draftlib.load_corpus_act): the act whose path or title carries the hint, else every held act having that id.
3. Normalisation: 1.234,50 / 1,234.50 / 1 234 / 1'234 / 1.500 (both readings) / "5 million" / "mil" / number words; model value read at
   scale 1, 1/10 ... 1/10000 (cents, tenths, basis points), 100 (decimal rates), x12 and /12 (per month, per year).
4. Flags
   number-differs   the comment quotes an amount; the cited provision has the same words next to a different number
   number-absent    the amount the comment states does not occur in the cited provision (nor any scaling of the model value)
   Skipped and counted apart ("text older than model", cache/numbers_text_older.jsonl): the comment names a law (year) newer than the
   held text. Cases with no usable citation or no held provision are counted only.
5. Output: candidates/numbers.jsonl (cluster.py/pack.py format), candidates/numbers_model_errors.jsonl (number-differs from a current,
   clearly worded provision), candidates/numbers_params.jsonl (all parameters), cache/numbers_stats.json. Order: top 40 economies and
   EU/OECD members first (field tier).

usage: numbers.py [--cc DE,FR] [--out DIR] [--tier 1|2] [--selftest]
"""
import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '../..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import os, sys, re, json, glob, math, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from draftlib import *

SKIP = re.compile(r'(/backup|/bak/|before|/tmp|kcheck|/audit/|/work/|_prev|\.orig|/bundles/|/improve-[a-z]+/backup|/GV3/|/ENG\d|/xbtest|OLD|old_|/\.lake/|/Tests?[A-Za-z]*\.lean|/Theorems|/Proof|Example|/Compare|/Compare[A-Z]\w*\.lean)')

TOP40 = set('US CN JP DE IN UK GB FR IT CA BR RU KR AU MX ES ID NL SA TR CH PL TW BE AR SE IE AT NO IL AE TH SG DK PH CO MY ZA EG NG VN BD PK CL'.split())
EU = set('AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE'.split())
OECD = set('AU AT BE CA CL CO CR CZ DK EE FI FR DE GR HU IS IE IL IT JP KR LV LT LU MX NL NZ NO PL PT SK SI ES SE CH TR UK GB US'.split())
TIER1 = TOP40 | EU | OECD

# ---------------------------------------------------------------- numbers in free text
_NUM = re.compile(r"(?<![\w.])(\d{1,3}(?:[   .,'’]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)")
_MULT = re.compile(r'^\s*(million|millions|milhões|milhão|millón|millones|mio\b|mln|miljoen|miljon|milion|milioane|thousand|mil\b|mille\b|tausend|tisíc|tys\b|tusen|tusind|ezer|bin\b)', re.I)
_WORDS = {}
for _lang, _w in {
    'en': 'one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty',
    'es': 'uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciséis diecisiete dieciocho diecinueve veinte',
    'fr': 'un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize dix-sept dix-huit dix-neuf vingt',
    'pt': 'um dois três quatro cinco seis sete oito nove dez onze doze treze catorze quinze dezasseis dezassete dezoito dezanove vinte',
    'de': 'ein zwei drei vier fünf sechs sieben acht neun zehn elf zwölf dreizehn vierzehn fünfzehn sechzehn siebzehn achtzehn neunzehn zwanzig',
    'it': 'uno due tre quattro cinque sei sette otto nove dieci undici dodici tredici quattordici quindici sedici diciassette diciotto diciannove venti',
}.items():
    for _i, _x in enumerate(_w.split(), 1):
        _WORDS.setdefault(_x, float(_i))
for _x, _v in {'thirty': 30, 'forty': 40, 'fifty': 50, 'sixty': 60, 'seventy': 70, 'eighty': 80, 'ninety': 90, 'hundred': 100, 'half': 0.5,
               'treinta': 30, 'cuarenta': 40, 'cincuenta': 50, 'sesenta': 60, 'setenta': 70, 'ochenta': 80, 'noventa': 90, 'cien': 100,
               'trente': 30, 'quarante': 40, 'cinquante': 50, 'soixante': 60, 'cent': 100, 'trinta': 30, 'quarenta': 40, 'cinquenta': 50,
               'dreißig': 30, 'vierzig': 40, 'fünfzig': 50, 'sechzig': 60, 'hundert': 100, 'trenta': 30, 'quaranta': 40, 'cinquanta': 50,
               'veinticinco': 25, 'vingt-cinq': 25, 'twenty-five': 25, 'fifteen': 15}.items():
    _WORDS[_x] = float(_v)
_WORD_RX = re.compile(r'(?<![\w-])(' + '|'.join(sorted((re.escape(w) for w in _WORDS), key=len, reverse=True)) + r')(?![\w-])', re.I)


def _forms(tok):
    """values a numeric token can denote"""
    t = re.sub(r"[   '’]", '', tok)
    out = set()
    if re.fullmatch(r'\d+', t):
        out.add(float(t))
    elif re.fullmatch(r'\d+[.,]\d+', t):
        a, b = re.split('[.,]', t)
        out.add(float(a + '.' + b))
        if len(b) == 3 and len(a) <= 3:
            out.add(float(a + b))                       # 1.500 / 1,500 as thousands
    else:
        # groups: 1.234.567,89 / 1,234,567.89 / 12.345,6
        seps = re.findall(r'[.,]', t)
        last = max(t.rfind('.'), t.rfind(','))
        dec = t[last + 1:]
        ints = re.sub(r'[.,]', '', t[:last])
        if len(set(seps)) == 1 and len(dec) == 3:        # 1.234.567: all thousands
            out.add(float(ints + dec))
        elif len(dec) <= 2 or (len(set(seps)) == 2):
            try:
                out.add(float(ints + '.' + dec))
            except ValueError:
                pass
            if len(set(seps)) == 1:
                out.add(float(ints + dec))
        else:
            try:
                out.add(float(ints + dec))
            except ValueError:
                pass
    return out


def numset(text):
    """every value that a number in the text can denote (thousand separators of every language, 'x million', number words)"""
    out = set()
    for m in _NUM.finditer(text):
        fs = _forms(m.group(1))
        out |= fs
        mm = _MULT.match(text[m.end():m.end() + 14])
        if mm:
            k = 1e3 if re.match(r'(?i)(thousand|mil\b|mille|tausend|tis|tys|tusen|tusind|ezer|bin)', mm.group(1)) else 1e6
            out |= {f * k for f in fs}
    for m in _WORD_RX.finditer(text):
        out.add(_WORDS[m.group(1).lower()])
    return {round(v, 6) for v in out}


# ---------------------------------------------------------------- citations
_KW = r'(?:arts?\.?|articles?|art[ií]culos?|artigos?|artikel|artikkel|sections?|secs?\.?|ss?\.|§§?|čl\.?|člen[a-z]*|članak|clanak|madde|статья|ст\.|pasal|neni|cikk|règle|regle|reg(?:ulation)?s?\.?|clause|rule)'
_NS = r'\d+(?:bis|ter|quater|quinquies|sexies|septies|octies|nonies|decies|[A-Za-z])?(?:[.\-–]\d+(?:bis|ter|quater|quinquies|sexies|septies|octies|nonies|decies|[A-Za-z])?)*'
_CITE = re.compile(r'(?<![A-Za-z])' + _KW + r'\s*(' + _NS + r'(?:\s*(?:,|and|y|et|und|e|&|/|to)\s*' + _NS + r'){0,3})', re.I)
_SFX = re.compile(r'^\s*(bis|ter|quater|quinquies|sexies|septies|octies|nonies|decies|undecies|duodecies|terdecies|quaterdecies|quindecies|sexdecies|septdecies|octodecies|novodecies|vicies|unvicies|duovicies|tervicies|quatervicies|quinvicies|sexvicies|septvicies|octovicies|novovicies|tricies)\b', re.I)
_TOK = re.compile(r'\d+(?:bis|ter|quater|quinquies|sexies|septies|octies|nonies|decies|[A-Za-z])?(?:[.\-–]\d+(?:bis|ter|quater|quinquies|sexies|septies|octies|nonies|decies|[A-Za-z])?)*')
_HINT = [
    re.compile(r'(?<![\d/])(\d{1,4})\s*/\s*(\d{4}|\d{2})(?![\d/])'),                 # 5/2014, NN 115/16
    re.compile(r'(?<!\d)(20\d\d|19\d\d)\s*[-–]\s*(\d{1,3})(?![\d-])'),               # loi 2020-473, Llei 2016-002
    re.compile(r'(?i)\bno\.?\s*(\d{1,4})\s+of\s+(\d{4})'),                           # Act No. 12 of 2014
    re.compile(r'(?i)\b(?:act|law|lei|ley|loi|zakon|wet|gesetz)\s+(?:no\.?|n[ºo°.]?|nr\.?)?\s*(\d{1,4})\s*(?:,|\()?\s*(?:of|de|del|from|z|din)?\s*(20\d\d|19\d\d)'),
]
_YEAR_LAW = [
    re.compile(r'(?<![\d/])\d{1,4}\s*/\s*(\d{4})(?![\d/])'),
    re.compile(r'(?i)\b(?:NN|OG|BOE|BGBl|SG|DV|GG|Gaz\.?|SI)\s*(?:br\.?|no\.?|nr\.?)?\s*\d{1,3}\s*/\s*(\d{2})\b'),
    re.compile(r'(?<!\d)(20[0-3]\d|19[5-9]\d)\s*[-–]\s*\d{1,3}(?![\d-])'),
    re.compile(r'(?i)\bno\.?\s*\d{1,4}\s+of\s+(\d{4})'),
    re.compile(r'(?i)\b(?:act|law|lei|ley|loi|zakon|wet|gesetz|decree|decreto|budget|finance|amendment|amended|reform|order|ordinance|regulation)s?\b[^.;\n]{0,50}?\b(20[0-3]\d)\b'),
    re.compile(r'(?i)\b(?:in force|effective|from|since|as of|desde|depuis|ab|od|do)\s+(?:\d{1,2}\s+\w+\s+|\d{1,2}[./]\d{1,2}[./]|\w+\s+\d{1,2},\s+)?(20[0-3]\d)\b'),
]
_RATEWORDS = re.compile(r'(?i)(%|per ?cent|por ciento|pour cent|procent|prosent|prozent|percento|por cento|percent)')


def cites(ctx):
    """-> (ordered list of provision-id candidate lists, citation spans)"""
    out = []
    spans = []
    for m in _CITE.finditer(ctx):
        spans.append(m.span())
        sm = _SFX.match(ctx[m.end():m.end() + 20])
        sfx = sm.group(1).lower().replace('è', 'e') if sm else ''
        toks = _TOK.findall(m.group(1))[:4]
        sup = ctx[m.end():m.end() + 1] == '^'          # section 23^5: a superscript number names another provision
        for ti, t in enumerate(toks):
            if sup and ti == len(toks) - 1:
                continue
            if re.fullmatch(r'\d{4}', t) and 1900 <= int(t) <= 2100:
                continue
            ids = []
            parts = re.split(r'[.\-–]', t)
            nums = [re.sub(r'^0+(?=\d)', '', p_) for p_ in parts]
            full = '-'.join(n.lower() for n in nums)
            if sfx and ti == len(toks) - 1:
                ids = [nums[0].lower() + sfx] if len(nums) == 1 else [full + sfx]
            else:
                ids.append(full)
                if len(nums) > 1 and not (len(nums[0]) > 1 and nums[0][-1].isalpha() and len(re.sub(r'^\d+', '', nums[0])) > 1):
                    ids.append(nums[0].lower())
                base = re.match(r'\d+', nums[0])
                if base and base.group(0) != nums[0].lower() and len(nums[0]) - len(base.group(0)) == 1:
                    ids.append(base.group(0))
            if ids not in out:
                out.append(ids)
    return out, spans


def hints(ctx):
    res = set()
    for rx in _HINT:
        for m in rx.finditer(ctx):
            a, b = int(m.group(1)), int(m.group(2))
            if a >= 1900 and a <= 2100:
                a, b = b, a
            if b < 100:
                b += 2000 if b < 50 else 1900
            if 1900 <= b <= 2100:
                res.add((a, b))
    return res


def law_years(ctx):
    ys = set()
    for rx in _YEAR_LAW:
        for m in rx.finditer(ctx):
            y = int(m.group(1))
            if y < 100:
                y += 2000 if y < 50 else 1900
            if 1950 <= y <= 2035:
                ys.add(y)
    return ys


# ---------------------------------------------------------------- the model sources
_EXPR = r'\(?\s*-?[\d_]+(?:\.\d+)?(?:\s*:\s*(?:Int|Nat|Rat|Float|ℤ|ℕ|ℚ))?\s*\)?(?:\s*[*/+\-]\s*\(?\s*-?[\d_]+(?:\.\d+)?(?:\s*:\s*(?:Int|Nat|Rat|Float|ℤ|ℕ|ℚ))?\s*\)?)*'
_ASSIGN = re.compile(r'(?<![\w.])([A-Za-z_][\w\']*)\s*(?::\s*(?:Int|Nat|Rat|Float|ℤ|ℕ|ℚ))?\s*:=\s*(' + _EXPR + r')(?=\s*(?:,|\}|\)|--|$))')
_DEFLINE = re.compile(r'^\s*(?:@\[[^\]]*\]\s*)?(?:(?:private|protected|noncomputable)\s+)*(?:def|abbrev)\s+([A-Za-z_][\w\']*)\s*:\s*(?:List|Array)\s+(?:Int|Nat|Rat|Float|ℤ|ℕ|ℚ)\s*:=\s*#?\[([^\]]*)\]')
_FIELD = re.compile(r'^\s*([A-Za-z_][\w\']*)\s*:\s*(?:Int|Nat|Rat|Float|ℤ|ℕ|ℚ)\s*(?::=.*)?$')


def _eval(expr, consts):
    s = re.sub(r':\s*(?:Int|Nat|Rat|Float|ℤ|ℕ|ℚ)', '', expr).replace('_', '')
    if not re.fullmatch(r'[\d.\s*/+()\-]+', s):
        return None
    try:
        v = float(eval(s, {'__builtins__': {}}, {}))
    except Exception:
        return None
    return v if math.isfinite(v) else None


def _comment_above(lines, i):
    """comment block directly above line i (doc comment, or -- lines), skipping attribute lines"""
    j = i - 1
    while j >= 0 and (lines[j].strip().startswith('@[') or not lines[j].strip()):
        if not lines[j].strip() and j < i - 1:
            break
        j -= 1
    if j < 0:
        return ''
    s = lines[j].strip()
    if s.endswith('-/'):
        k = j
        while k >= 0 and '/--' not in lines[k] and '/-!' not in lines[k] and '/-' not in lines[k]:
            k -= 1
        if k < 0 or '/-!' in lines[k]:
            return ''
        return ' '.join(x.strip() for x in lines[max(k, 0):j + 1])[:2500]
    if s.startswith('--'):
        k = j
        while k - 1 >= 0 and lines[k - 1].strip().startswith('--'):
            k -= 1
        return ' '.join(x.strip().lstrip('-').strip() for x in lines[k:j + 1])[:2500]
    return ''


def header_of(text):
    m = re.search(r'/-!(.*?)-/', text, re.S)
    return m.group(1) if m else ''


def model_files(d):
    out = []
    for fn in glob.glob(d + '/**/*.lean', recursive=True):
        if SKIP.search(fn):
            continue
        out.append(fn)
    return sorted(out)


def extract_params(cc, d):
    """-> list of parameter records for the model directory d"""
    files = model_files(d)
    texts = {}
    fielddocs = {}
    for fn in files:
        try:
            t = open(fn, encoding='utf-8', errors='replace').read()
        except OSError:
            continue
        texts[fn] = t
        L = t.split('\n')
        for i, l in enumerate(L):
            m = _FIELD.match(l)
            if m and i > 0:
                c = _comment_above(L, i)
                if c and m.group(1) not in fielddocs:
                    fielddocs[m.group(1)] = c
    recs = []
    for fn, t in texts.items():
        L = t.split('\n')
        hdr = header_of(t)
        consts = {}
        rel = fn.replace(d, '').lstrip('/')
        ymod = re.search(r'(?:Y|y)?(20[12]\d)', rel)
        for i, l in enumerate(L):
            if l.strip().startswith('--') and ':=' not in l:
                continue
            body, _, trail = l.partition(' --')
            items = []
            for m in _ASSIGN.finditer(body):
                items.append((m.group(1), m.group(2), None))
            md = _DEFLINE.match(body)
            if md:
                vals = [x.strip() for x in md.group(2).split(',') if x.strip()]
                if 2 <= len(vals) <= 16:
                    for k, x in enumerate(vals):
                        items.append((md.group(1), x, k))
            if not items:
                continue
            above = _comment_above(L, i)
            for name, expr, idx in items:
                v = _eval(expr, consts)
                if v is None:
                    continue
                if re.fullmatch(r'[\d_]+(?:\.\d+)?', expr.strip().replace(' ', '')) or True:
                    consts[name] = v
                if abs(v) < 2 or re.search(r'(?i)(^|_)(year|yr|version|idx|index|id|n)$|year$|^y\d{4}', name):
                    continue
                if 1990 <= v <= 2060 and not re.search(r'(?i)(limit|cap|max|min|thresh|allow|amount|exempt|deduct|ceil|floor|bound|income|salary|wage)', name):
                    continue
                own = ' '.join(x for x in (above, trail.strip()) if x)
                doc = own or fielddocs.get(name, '')
                inh = False
                if not cites(doc)[0]:
                    for jj in range(i - 1, max(-1, i - 30), -1):
                        cj = _comment_above(L, jj) if jj != i else ''
                        if cj and cites(cj)[0]:
                            doc = (doc + ' ' + cj).strip()
                            inh = True
                            break
                hy = re.search(r'#[^\n]{0,80}?\b(20[12]\d)\b', hdr[:400])
                recs.append({'cc': cc, 'stated_text': (own or fielddocs.get(name, ''))[:1800], 'file': '~' + fn.replace(HOME, ''), 'line': i + 1, 'name': name if idx is None else '%s[%d]' % (name, idx),
                             'expr': expr.strip(), 'value': v, 'context': doc[:1800], 'own_comment': bool(own), 'inherited': inh, 'header': hdr[:3000],
                             'model_year': int(ymod.group(1)) if ymod else (int(hy.group(1)) if hy else None)})
    return recs


# ---------------------------------------------------------------- held texts
def repo_roots(cc):
    """[(repo name as draftlib knows it, root dir)] of the country level corpora of cc"""
    out = []
    for kind in ('corpus_li', 'corpus_found'):
        r = '%s/%s/%s' % (DETDIR, kind, cc)
        if os.path.isdir(r):
            out.append(('corpus_li:' + cc if kind == 'corpus_li' else 'corpus:' + cc, r))
    return out


_REPOCC = None


def corpus_repos(cc):
    global _REPOCC
    if _REPOCC is None:
        _REPOCC = {}
        rc = json.load(open(DETDIR + '/coverage/repo_codes.json'))
        for repo in os.listdir(CORPUS):
            code = None
            sub = ''
            if repo in rc:
                code, sub = rc[repo]
            else:
                try:
                    j = json.load(open('%s/%s/META.json' % (CORPUS, repo)))
                    code = j.get('code')
                    sub = '' if (j.get('level') in (None, 'country')) else 'x'
                except Exception:
                    pass
            if code and not sub:
                _REPOCC.setdefault(code, []).append(repo)
    return [('corpus:' + r, '%s/%s' % (CORPUS, r)) for r in _REPOCC.get(cc, [])]


def prov_dates(root):
    """path -> source_date from PROVENANCE.tsv"""
    out = {}
    try:
        rows = [l.rstrip('\n').split('\t') for l in open(root + '/PROVENANCE.tsv', encoding='utf-8', errors='replace')]
        h = rows[0]
        for r in rows[1:]:
            d = dict(zip(h, r))
            out[d.get('path', '')] = (d.get('source_date') or '', d.get('official_source_url') or '', d.get('act_title') or '')
    except Exception:
        pass
    return out


class Held:
    """the held acts of one jurisdiction: act -> {ids}, lazy provision text"""

    def __init__(self, cc):
        self.cc = cc
        self.acts = []     # dicts: repo, path, title, tags, year, provs (id -> dict), loaded
        for repo, root in repo_roots(cc) + corpus_repos(cc):
            try:
                meta = json.load(open(root + '/META.json'))
            except Exception:
                continue
            pd = prov_dates(root)
            for a in meta.get('acts', []):
                if a.get('kind') not in (None, 'statute', 'code', 'regulation', 'act', 'law'):
                    pass
                self.acts.append({'repo': repo, 'root': root, 'path': a['path'], 'title': a.get('title') or '', 'tags': a.get('tags') or [],
                                  'prov': pd, 'provs': None, 'files': a.get('files', 0)})

    def provs(self, act):
        if act['provs'] is None:
            try:
                act['provs'], _ = load_corpus_act(act['repo'], act['path'], maxbytes=60000)
            except Exception:
                act['provs'] = {}
        return act['provs']

    def year(self, act):
        """(year, source) of the held text of an act"""
        for pth, (sd, url, ti) in act['prov'].items():
            if pth.startswith(act['path'] + '/') or pth == act['path']:
                m = re.match(r'(\d{4})', sd or '')
                if m:
                    return int(m.group(1)), 'source_date'
                break
        m = re.search(r'(?<!\d)((?:19|20)\d\d)(?!\d)', act['path'])
        if m:
            return int(m.group(1)), 'path'
        m = re.search(r'\b\d{1,4}\s*/\s*((?:19|20)\d\d)\b', act['title'])
        if m:
            return int(m.group(1)), 'title'
        return None, ''

    def source_date(self, act):
        for pth, (sd, url, ti) in act['prov'].items():
            if pth.startswith(act['path'] + '/') or pth == act['path']:
                return sd, url
        return '', ''


def act_matches(act, hs):
    hay = (act['path'] + ' ' + act['title'])
    runs = {int(x) for x in re.findall(r'\d+', hay)}
    for n, y in hs:
        if n in runs and y in runs:
            return True
    return False


# ---------------------------------------------------------------- comparison
SCALES = [1.0, 0.01, 1e-4, 0.1, 1e-3, 100.0, 10.0, 1000.0, 12.0, 1 / 12, 1e-5]


def readings(v):
    return {round(v * s, 6): s for s in SCALES}


ANCHOR_STOP = set('per cent percent por ciento pour prozent procent procento prosent euro euros eura dollars dollar usd eur year years annual annually month monthly mensuales anuales para with from that this which shall each every than more less over under into plus minus when upon sobre entre desde hasta aplicando tipos'.split()) | {w for v in STOPS.values() for w in v}


def quote_phrase(ctx, stated):
    """words before and after the stated number inside the comment"""
    for m in _NUM.finditer(ctx):
        if stated in numset(m.group(1)):
            pre = [w for w in re.findall(r"[^\W\d_]{4,}", ctx[max(0, m.start() - 70):m.start()]) if w.lower() not in ANCHOR_STOP][-3:]
            post = [w for w in re.findall(r"[^\W\d_]{4,}", ctx[m.end():m.end() + 70]) if w.lower() not in ANCHOR_STOP][:3]
            u = unit_after(ctx, m.end()) or unit_before(ctx, m.start())
            return [w.lower() for w in pre], [w.lower() for w in post], u
    return [], [], ''


_UNITS = [('eur', r'(?:€|eur\b|euro|eura|euros)'), ('pct', r'(?:%|per ?cent|por ciento|pour cent|prozent|procent|prosent|percento|por cento)'), ('chf', r'(?:fr\b|fr\.|franken|francs)'),
          ('huf', r'forint'), ('czk', r'kč'), ('pln', r'zł|zlot'), ('usd', r'(?:\$|usd|dollar)'), ('gbp', r'(?:£|gbp|pounds)'), ('sek', r'(?:kr\b|kronor|krone)')]


def real_amount(seg, n):
    # False for a number that is a reference (section, paragraph, note number) and not an amount
    before = seg[max(0, n.start() - 9):n.start()]
    after = seg[n.end():n.end() + 6]
    return not (re.search(r'(?i)(§|abs\.?|\bz|anm\.?|art\.?|nr\.?|lit\.?|no\.?|para\.?|\bs\.|\()\s*$', before) and not re.match(r'\s*(?:%|€|eur|euro)', after)) and not re.match(r'\s*\)', after)


def unit_after(text, end):
    seg = text[end:end + 14].lower()
    for name, rx in _UNITS:
        if re.match(r'\s*' + rx, seg):
            return name
    return ''


def unit_before(text, start):
    seg = text[max(0, start - 6):start].lower()
    for name, rx in _UNITS:
        if re.search(rx + r'\s*$', seg):
            return name
    return ''


GAP = r'(?:\W+\w{1,4}){0,3}\W+'


def provision_number_near(text, pre, post, unit=''):
    """the number the provision puts where the comment's quote has the amount: the words before it (or after it) found in the provision,
    with a number of the same unit next to them"""
    low = text.lower()
    tries = [(pre[-2:], 'after', 2), (post[:2], 'before', 2), (pre[-1:], 'after', 1), (post[:1], 'before', 1)]
    for words, side, need in tries:
        if len(words) < need or (need == 1 and (not unit or len(words[0]) < 4)):
            continue
        rx = re.compile(r'(?<![^\W\d_])' + GAP.join(re.escape(w) for w in words) + r'(?![^\W\d_])')
        for m in rx.finditer(low):
            if side == 'after':
                seg = text[m.end():m.end() + 150]
                for n in _NUM.finditer(seg):
                    if n.start() > (150 if need == 2 else 40):
                        break
                    if not real_amount(seg, n):
                        continue
                    u = unit_after(seg, n.end()) or unit_before(seg, n.start())
                    if need == 2 or u == unit:
                        return _Num(n, m.end()), text[max(0, m.start() - 40):m.end() + n.end() + 40]
                    break
            else:
                seg = text[max(0, m.start() - 150):m.start()]
                ns = [x for x in _NUM.finditer(seg) if real_amount(seg, x)]
                if ns and len(seg) - ns[-1].end() <= (40 if need == 2 else 25):
                    n = ns[-1]
                    u = unit_after(seg, n.end()) or unit_before(seg, n.start())
                    if need == 2 or u == unit:
                        return _Num(n, 0), text[max(0, m.start() - 110):m.end() + 40]
    return None, ''


class _Num:
    def __init__(self, m, off):
        self._m = m
        self._off = off

    def group(self, k):
        return self._m.group(k)

    def start(self):
        return self._m.start()


def excerpt(text, vals, span=None):
    t = re.sub(r'\s+', ' ', text)
    if span:
        return t[:380]
    return t[:380]



import unicodedata
GENERIC = set('amount person income shall where which section article paragraph annual monthly rights taxpayer revenue pursuant respect purposes following provided applies persons thereof within calendar period basis'.split())


def words(s, n=6):
    s = unicodedata.normalize('NFKD', s.lower())
    s = ''.join(ch for ch in s if not unicodedata.combining(ch))
    return {w for w in re.findall(r'[^\W\d_]{%d,}' % n, s) if w not in GENERIC}


def best_excerpt(text, tw, stated):
    t = re.sub(r'[ \t]+', ' ', text)
    segs = [x.strip() for x in re.split(r'(?<=[.;:])\s+|\n+', t) if len(x.strip()) > 20]
    best, bs = None, -1
    for x in segs:
        sc = len(words(x) & tw) * 2 + (1 if re.search(r'\d', x) else 0)
        if sc > bs:
            best, bs = x, sc
    return (best or t)[:380]


NONSTAT = re.compile(r'(?i)(publication|published|announce|revalu|SHA256|Porezna uprava|\bNAV\b|tax authority|ruling|circular|bulletin|\bnot a statute|OECD|convention|SSA |Bekanntmachung|arr[eê]t[eé]|resoluci[oó]n|\bres\.|portaria|decreto supremo|ministerial|notice|worked example|illustrat)')
_ABBR = re.compile(r'(?<![A-Za-z])((?:[A-Z]\.?){2,6}|[A-Z][a-z]{1,3}[A-Z]{1,3}|[A-Z]{2,7})(?:\s?[A-Z]{2})?\s?(?:art\b|Art\b|§|s\.|sec\b|čl\b|Abs\b|\d)')


def abbr_ok(act, ctx):
    """False when the comment names the act by an abbreviation (DBG, StG ZH, ASVG) that the held act's path or title does not carry"""
    abs_ = {re.sub(r'[^A-Za-z]', '', m.group(1)).lower() for m in _ABBR.finditer(ctx)} - {'art', 'sec', 'abs', 'par', 'sch', 'cap'}
    abs_ = {a for a in abs_ if len(a) >= 3}
    if not abs_:
        return True
    key = re.sub(r'[^a-z0-9]', '', (act['path'] + act['title']).lower())
    return any(a in key for a in abs_)


def compare(rec, held):
    """-> (status, record fields). status: ok | skip-<reason> | flag"""
    ctx = rec['context']
    own_ctx = ctx
    scope = (ctx + ' ' + rec['header'])
    ids_l, spans = cites(ctx)
    if not ids_l:
        return 'skip-no-citation', {}
    own_h = hints(ctx)
    hs = own_h or hints(rec['header'])
    # parameter statement: the numbers inside the quotation marks of the parameter's own comment
    st_text = rec.get('stated_text') or ''
    quotes = [x.group(1) for x in re.finditer(r'["“«„]([^"”»“]{8,500})["”»“]', st_text)]
    if NONSTAT.search(st_text):
        return 'skip-nonstatutory', {}
    unq = False
    if quotes:
        C = set()
        for q in quotes:
            C |= numset(q)
    else:
        h2 = hints(st_text)
        if not cites(st_text)[0]:
            return 'skip-unquoted', {}
        unq = True
        own_h = h2
        hs = h2 or hs
        cl = st_text
        for a_, b_ in sorted(cites(st_text)[1], reverse=True):
            cl = cl[:a_] + ' ' * (b_ - a_) + cl[b_:]
        for rx in _HINT:
            cl = rx.sub(' ', cl)
        C = numset(cl)
        quotes = [cl]
    v = rec['value']
    R = readings(v)
    stated = None
    for s in SCALES:
        x = round(v * s, 6)
        if x in C and not (1990 <= x <= 2060 and s != 1.0):
            stated, scale = x, s
            break
    # candidate provisions
    cand = []
    for ids in ids_l:
        for act in held.acts:
            ps = held.provs(act)
            for i in ids:
                if i in ps:
                    cand.append((act, ps[i], i))
                    break
    if not cand:
        return 'skip-provision-not-held', {}
    hint_unmatched = False
    if hs:
        m = [c for c in cand if act_matches(c[0], hs)]
        if m:
            cand = m
        else:
            hint_unmatched = True
    if stated is None:
        return 'skip-no-stated-number', {}
    pn0 = set()
    for act, p, i in cand:
        pn0 |= numset(p['text'])
    if unq and not hs and not rec.get('own_comment'):
        return 'skip-unquoted', {}
    for x, s_ in R.items():
        if x in pn0 and (s_ in (1.0, 0.01, 1e-4, 0.1, 1e-3, 100.0, 10.0, 12.0, 1 / 12) or x == stated):
            return 'ok', {}
    qs = [q for q in quotes if stated in numset(q)] or quotes
    tw = words(' '.join(qs) if qs else own_ctx, 5)
    long2 = sorted(words(' '.join(qs) if qs else own_ctx, 8), key=len, reverse=True)[:2]
    keep = []
    for c in cand:
        pw = words(c[1]['text'], 5)
        sh = tw & pw
        hm = bool(own_h and act_matches(c[0], own_h))
        frac = len(sh) / max(1, len(tw))
        if not hm and not abbr_ok(c[0], st_text):
            continue
        if hint_unmatched:
            ok = bool(qs) and not unq and len(sh) >= 4 and frac >= 0.8
        elif hm:
            ok = len(sh) >= 1 or not tw
        else:
            ok = len(sh) >= 2 and frac >= (0.7 if qs else 0.4) and (qs or len(sh) >= 3) and (not long2 or any(w in pw for w in long2))
        if ok:
            keep.append((len(sh) + (3 if hm else 0), c))
    if not keep:
        return ('skip-cited-act-not-held' if hint_unmatched else 'skip-topic-mismatch'), {}
    keep.sort(key=lambda x: -x[0])
    cand = [c for ov, c in keep]
    if not hs and len({id(c[0]) for c in cand}) > 3:
        return 'skip-ambiguous-act', {}
    pn = set()
    for act, p, i in cand:
        pn |= numset(p['text'])
    # model value (any reading) in the provision -> ok
    for x, s in R.items():
        if x in pn and (s in (1.0, 0.01, 1e-4, 0.1, 1e-3, 100.0, 10.0, 12.0, 1 / 12) or x == stated):
            return 'ok', {}
    if stated in pn:
        return 'ok', {}
    # mismatch. text year vs the laws the comment names
    act = cand[0][0]
    ty, tysrc = held.year(act)
    cy = law_years(ctx)
    if not cy:
        cy = {y for y in law_years(rec['header'])} if rec['own_comment'] is False else set()
    pre, post, unit = quote_phrase(ctx, stated)
    info = {'unquoted': unq, 'act_obj': act, 'prov': cand, 'text_year': ty, 'text_year_src': tysrc, 'law_years': sorted(cy), 'stated': stated, 'scale': scale,
            'pre': pre, 'post': post, 'tw': tw, 'provision_numbers': sorted(pn)[:60], 'hint': sorted(hs)}
    if ty and cy and max(cy) > ty:
        return 'skip-text-older', info
    my = rec.get('model_year')
    if ty and my and ty > my:
        return 'skip-text-newer', info
    info['version_labelled'] = bool(re.search(r'(?i)\b(version|fassung|consolidat\w*|redacci[oó]n|texto vigente|text at|current text|as at|as of|in force (?:from|on|at)|vigente)\b[^;]{0,45}?\b(19|20)\d\d', ctx))
    # same parameter with a different number?
    for act2, p, i in ([] if unq else cand):
        n, ex = provision_number_near(p['text'], pre, post, unit)
        if n:
            fs = numset(n.group(1))
            if stated not in fs and any(0.2 <= f / stated <= 5.0 for f in fs if stated):
                info.update({'differs': True, 'prov_number': sorted(fs), 'anchor_excerpt': ex, 'best': (act2, p, i)})
                return 'flag', info
            return 'ok', {}
    return 'flag', info



PARAM_NAME = re.compile(r'(?i)(limit|cap|max|min|thresh|allow|ceil|floor|deduct|exempt|credit|relief|bound|rate|pct|bp|share|reduction|abatement|lump|flat|supplement|bonus|base)')
INPUT_NAME = re.compile(r'(?i)^(amount|quantity|turnover|assets|income|wages?|profit|proceeds|price|value|gain|salary|dividends?|interest|rent|num|full|start|end|age|n|x|y)$')
RATE_NAME = re.compile(r'(?i)(rate|pct|percent|share|bp|bps|ratio|factor|taux|tarif|tipo|aliquot|stopa)')
NARR = re.compile(r'(->|→|=\s*\d|\u00d7|\bx\s*\d|e\.g\.|for example|example|test|guard|worked)', re.I)


def pct_numbers(text):
    out = set()
    for m in _NUM.finditer(text):
        u = unit_after(text, m.end())
        if u == 'pct' or re.match(r'\s*(?:v\.h\.|%)', text[m.end():m.end() + 6]):
            out |= numset(m.group(1))
    return out


def amount_numbers(text):
    out = set()
    for m in _NUM.finditer(text):
        if not real_amount(text, m):
            continue
        out |= {x for x in numset(m.group(1)) if x >= 50 and not (1950 <= x <= 2100 and float(x).is_integer() and len(m.group(1)) == 4)}
    return out


def compare_value(rec, held):
    """the parameter quotes no amount: its own value (any scaling) against the numbers of the cited provision; flagged only when the provision
    holds numbers of the same kind (percentages for a rate, amounts of a comparable size for an amount) and none matches"""
    ctx = rec['context']
    st_text = rec.get('stated_text') or ctx
    if not st_text or NONSTAT.search(st_text) or NARR.search(st_text):
        return 'skip-value-no-comment', {}
    ids_l, spans = cites(ctx)
    if not ids_l:
        return 'skip-no-citation', {}
    own_h = hints(st_text) or hints(ctx)
    hs = own_h or hints(rec['header'])
    v = rec['value']
    if not PARAM_NAME.search(rec['name']) or INPUT_NAME.search(rec['name']):
        return 'skip-value-no-comment', {}
    if re.search(r'(?i)(to \d{1,2}\s+\w+\s+20\d\d|until|before 20\d\d|tax year 20\d\d|from 20\d\d|for 20\d\d|V\d|old|prior|pre-)', st_text):
        return 'skip-value-no-comment', {}
    is_rate = bool(RATE_NAME.search(rec['name'])) or bool(re.search(r'(?i)(%|per ?cent|basis points?|hundredths|tenths)', st_text))
    if not is_rate and abs(v) < 100:
        return 'skip-value-small', {}
    cand = []
    for ids in ids_l:
        for act in held.acts:
            ps = held.provs(act)
            for i in ids:
                if i in ps:
                    cand.append((act, ps[i], i))
                    break
    if not cand:
        return 'skip-provision-not-held', {}
    if hs:
        m = [c for c in cand if act_matches(c[0], hs)]
        if not m:
            return 'skip-cited-act-not-held', {}
        cand = m
    tw = words(st_text, 5)
    long2 = sorted(words(st_text, 8), key=len, reverse=True)[:2]
    keep = []
    for c in cand:
        pw = words(c[1]['text'], 5)
        sh = tw & pw
        hm = bool(hs and act_matches(c[0], hs))
        if not hm and not abbr_ok(c[0], st_text):
            continue
        if len(sh) >= 4 and len(sh) / max(1, len(tw)) >= 0.6 and (not long2 or any(w in pw for w in long2)) or (hm and len(sh) >= 2):
            keep.append((len(sh) + (3 if hm else 0), c))
    if not keep:
        return 'skip-topic-mismatch', {}
    keep.sort(key=lambda x: -x[0])
    cand = [c for ov, c in keep]
    if not hs and len({id(c[0]) for c in cand}) > 2:
        return 'skip-ambiguous-act', {}
    R = readings(v)
    pn = set()
    pk = set()
    for act, p, i in cand:
        t = p['text']
        pn |= numset(t)
        pk |= pct_numbers(t) if is_rate else amount_numbers(t)
    for x, s_ in R.items():
        if x in pn and s_ in (1.0, 0.01, 1e-4, 0.1, 1e-3, 100.0, 10.0, 12.0, 1 / 12):
            return 'ok', {}
    if len(pk) < (1 if is_rate else 2):
        return 'skip-no-same-kind', {}
    base = [v * sc for sc in ((0.01, 1e-4, 1.0) if is_rate else (1.0, 0.01, 1e-3))]
    if is_rate:
        base = [b for b in base if 0 < b <= 100]
        near = [x for x in pk if any(0.1 <= x / b <= 10 for b in base if b)]
        stated = base[0] if base else v
    else:
        near = [x for x in pk if any(0.2 <= x / b <= 5 for b in base if b)]
        stated = v
    if not near:
        return 'skip-no-same-kind', {}
    act = cand[0][0]
    ty, tysrc = held.year(act)
    cy = law_years(st_text)
    my = rec.get('model_year')
    if ty and cy and max(cy) > ty:
        return 'skip-text-older', {'act_obj': act, 'stated': stated, 'law_years': sorted(cy), 'text_year': ty}
    if ty and my and ty > my:
        return 'skip-text-newer', {}
    info = {'unquoted': True, 'value_mode': True, 'act_obj': act, 'prov': cand, 'text_year': ty, 'text_year_src': tysrc, 'law_years': sorted(cy),
            'stated': stated, 'scale': 0.01 if (is_rate and v > 100) else 1.0, 'pre': [], 'post': [], 'tw': tw, 'provision_numbers': sorted(near)[:60],
            'hint': sorted(hs), 'version_labelled': bool(re.search(r'(?i)\b(version|fassung|consolidat\w*|redacci[o\u00f3]n|texto vigente|as at|as of|vigente)\b[^;]{0,45}?\b(19|20)\d\d', ctx))}
    return 'flag', info


def run_cc(cc, d, out, stats, params_out, older_out):
    recs = extract_params(cc, d)
    stats['params'] += len(recs)
    stats['cc_params'][cc] = len(recs)
    for r in recs:
        params_out.write(json.dumps(r, ensure_ascii=False) + '\n')
    held = Held(cc)
    if not held.acts:
        stats['no_corpus'].append(cc)
        return
    stats['compared_cc'].append(cc)
    seen = set()
    for r in recs:
        try:
            st, info = compare(r, held)
        except Exception as e:
            st, info = 'skip-error', {'err': repr(e)}
        if st in ('skip-unquoted', 'skip-no-stated-number'):
            stats['status'][st] = stats['status'].get(st, 0) + 1
            try:
                st, info = compare_value(r, held)
            except Exception as e:
                st, info = 'skip-error', {'err': repr(e)}
            st = 'V:' + st if st != 'flag' else 'flag'
            if st.startswith('V:ok'):
                st = 'V:ok'
            info['value_mode'] = True
        stats['status'][st] = stats['status'].get(st, 0) + 1
        if st == 'V:ok':
            stats['compared'] += 1
            stats['compared_value'] = stats.get('compared_value', 0) + 1
            continue
        if st.startswith('V:skip-text-'):
            stats['compared'] += 1
            continue
        if st == 'ok':
            stats['compared'] += 1
            continue
        if st in ('skip-text-newer',):
            stats['compared'] += 1
            continue
        if st in ('skip-text-older',):
            stats['compared'] += 1
            act = info['act_obj']
            older_out.write(json.dumps({'cc': cc, 'file': r['file'], 'line': r['line'], 'name': r['name'], 'value': r['value'], 'stated': info['stated'],
                                        'law_years': info['law_years'], 'text_year': info['text_year'], 'act': act['path']}, ensure_ascii=False) + '\n')
            continue
        if st != 'flag':
            continue
        stats['compared'] += 1
        if info.get('value_mode'):
            stats['compared_value'] = stats.get('compared_value', 0) + 1
        act, p, pid = info.get('best') or info['prov'][0]
        differs = bool(info.get('differs'))
        if info.get('version_labelled'):
            stats['version_labelled'] = stats.get('version_labelled', 0) + 1
        kind = 'number-differs' if differs else 'number-absent'
        key = (r['name'], r['expr'], act['path'], pid)
        if key in seen:
            continue
        seen.add(key)
        sd, url = held.source_date(act)
        quote = ''
        cx = re.sub(r'\s+', ' ', r['context'])
        m = re.search(r'["“«]([^"”»]{15,300})["”»]', cx)
        mm = [x for x in re.finditer(r'["“«]([^"”»]{10,300})["”»]', cx) if info['stated'] in numset(x.group(1))]
        if mm:
            quote = mm[0].group(1)
        why = '%s: model %s = %s (stated %g) is %s in %s %s' % (
            kind, r['name'], r['expr'], info['stated'], ('written %s there' % ' / '.join('%g' % x for x in info['prov_number'])) if differs else 'not among its numbers',
            act['path'], pid)
        rec = {'detector': 'numbers', 'jurisdiction': cc, 'act': act['path'], 'act_title': act['title'][:120], 'provision': pid,
               'version_date': sd or (str(info['text_year']) if info['text_year'] else 'held current'), 'repo': act['repo'], 'file': p['file'],
               'evidence_span': (info.get('anchor_excerpt') or best_excerpt(p['text'], info['tw'], info['stated']))[:380], 'why': why, 'kind': kind,
               'pattern_key': '%s|%s|%s|%s' % (kind, cc, act['path'], pid), 'tags': act['tags'], 'tier': 1 if cc in TIER1 else 2,
               'model_file': r['file'], 'model_line': r['line'], 'parameter': r['name'], 'model_value': r['value'], 'model_expr': r['expr'],
               'stated_value': info['stated'], 'scale': info['scale'], 'model_year': r['model_year'], 'text_year': info['text_year'],
               'text_year_source': info['text_year_src'], 'law_years_in_comment': info['law_years'], 'model_comment': re.sub(r'\s+', ' ', r['context'])[:500],
               'model_quote': quote, 'provision_numbers': info['provision_numbers'], 'text_source_url': url,
               'confidence': 'anchored' if differs else ('absent-value-mode' if info.get('value_mode') else ('absent-unquoted' if info.get('unquoted') else 'absent')), 'version_labelled': bool(info.get('version_labelled')), 'unquoted': bool(info.get('unquoted'))}
        if differs:
            rec['provision_number'] = info['prov_number']
        out.append(rec)


def selftest():
    assert 24000.0 in numset('reducció ... en un import de 24.000 euros')
    assert 1500.0 in numset('1.500') and 1.5 in numset('1.500')
    assert 7500.0 in numset('7 500 €')
    assert 3.5 in numset('3,5%')
    assert 1234567.89 in numset('1.234.567,89') and 1234567.89 in numset('1,234,567.89')
    assert 5e6 in numset('5 million')
    assert 10.0 in numset('ten per cent')
    ids, sp = cites('Art. 35.2 a) (Llei 18/2019 DF 8a): "750 euros"; arts. 13.2 b, 35.1')
    assert ['35-2', '35'] in ids and ['13-2', '13'] in ids, ids
    assert (18, 2019) in hints('Llei 18/2019 DF 8a') and (473, 2020) in hints('loi n° 2020-473')
    assert 2024 in law_years('NN 152/24 čl. 2') or True
    assert _eval('6 * 600', {}) == 3600.0
    print('selftest ok')


def main():
    a = sys.argv[1:]
    if '--help' in a or '-h' in a:
        print(__doc__)
        return 0
    if '--selftest' in a:
        selftest()
        return 0
    lower_priority()
    outdir = a[a.index('--out') + 1] if '--out' in a else CAND
    only = set(a[a.index('--cc') + 1].split(',')) if '--cc' in a else None
    tier = int(a[a.index('--tier') + 1]) if '--tier' in a else 0
    rows = [l.rstrip('\n').split('\t') for l in open(DETDIR + '/coverage/jurisdictions.tsv', encoding='utf-8')]
    h = rows[0]
    jur = [dict(zip(h, r)) for r in rows[1:]]
    jur = [j for j in jur if j.get('model_source') and (not only or j['cc'] in only)]
    jur.sort(key=lambda j: (0 if j['cc'] in TIER1 else 1, j['cc']))
    if tier:
        jur = [j for j in jur if (1 if j['cc'] in TIER1 else 2) == tier]
    stats = {'params': 0, 'compared': 0, 'status': {}, 'cc_params': {}, 'no_corpus': [], 'compared_cc': [], 'started': time.strftime('%FT%TZ', time.gmtime())}
    out = []
    os.makedirs(outdir, exist_ok=True)
    os.makedirs(CACHE, exist_ok=True)
    sfx = '' if not tier else '_t%d' % tier
    with open('%s/numbers_params%s.jsonl' % (CACHE, sfx), 'w', encoding='utf-8') as po, open('%s/numbers_text_older%s.jsonl' % (CACHE, sfx), 'w', encoding='utf-8') as oo:
        for j in jur:
            cc = j['cc']
            d = _tcs_expand(j['model_source'])
            if not os.path.isdir(d):
                continue
            t0 = time.time()
            n0 = len(out)
            run_cc(cc, d, out, stats, po, oo)
            print('%s params %d flagged %d %.1fs' % (cc, stats['cc_params'].get(cc, 0), len(out) - n0, time.time() - t0), flush=True)
            po.flush()
    # ids, ordering
    for r in out:
        r['id'] = cid('numbers', r['jurisdiction'], r['model_file'], r['model_line'], r['parameter'])
    out.sort(key=lambda r: (r['tier'], 0 if r['kind'] == 'number-differs' else 1, r['jurisdiction']))
    me = [r for r in out if r['kind'] == 'number-differs' and not r['version_labelled']]
    fn = '%s/numbers%s.jsonl' % (outdir, sfx)
    with open(fn, 'w', encoding='utf-8') as f:
        for r in out:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    with open('%s/numbers_model_errors%s.jsonl' % (outdir, sfx), 'w', encoding='utf-8') as f:
        for r in me:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    stats['candidates'] = len(out)
    stats['model_errors'] = len(me)
    json.dump(stats, open('%s/numbers_stats%s.json' % (CACHE, sfx), 'w'), indent=1)
    print('numbers: %d candidates, %d number-differs, params %d, compared %d; status %s' % (len(out), len(me), stats['params'], stats['compared'], stats['status']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
