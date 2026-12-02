#!/usr/bin/env python3
"""lang: amounts, rates and dates that differ between two official language versions of the same act (lang2, 30 Nov 2026).

Input is a manifest (default DETDIR/lang_pairs.tsv, plus lang_pairs_li.tsv and lang_pairs_lang2.tsv when present), tab separated, # comments:
    cc  act_label  lang_a  path_a  lang_b  path_b  [version_date]
The pair is read in one of four ways, by its paths:
  * path_a == path_b, .json   a LexWork cantonal text (lex.vs.ch, bdlf.fr.ch, belex ...): its `xhtml_cac_tol` holds the two languages row by row; rows are compared.
  * path_a == path_b, .pdf    a Moniteur belge issue printed in two columns (nl | fr): pages in two columns are split and the
                              article blocks of the columns are paired in order.
  * .txt/.md/.html/.pdf       two texts split into articles at 'Art./Artikel/Article/Articolo/Section/§ N' at a line start.
  * both .html, Canada        (act label starts with 'CA') split at section numbers of the Justice Laws full text.
For each aligned unit the multiset of significant numbers (amounts, rates, thresholds, years; separators, ‰/% and currency words normalised) of the
two versions is compared; a number left over on both sides (up to 4 each) is a candidate, and a pair that looks like a slip (digits transposed,
one digit added or dropped, a decimal moved) is marked `near`. A number found on one side only (a word or an omission) is not flagged.
`--discover` lists the pairs the held corpora offer.  Writes candidates/lang.jsonl (or --out PATH).

usage: lang.py [--manifest PATH ...] [--out PATH] [--only LABELSUBSTR]      lang.py --discover      lang.py --selftest
"""
import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '../..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import os, sys, re, json, gzip, subprocess, html as htmlmod, tempfile, collections, difflib
from html.parser import HTMLParser
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from draftlib import *

ART = re.compile(r'^[ \t]*(?:Art\.?|Article|Artikel|Articolo|Artikkel|Artikel|§|Section|Sec\.)[ \t]*(\d{1,4})((?:[ \t]?(?:bis|ter|quater|quinquies|sexies|septies|octies|novies|decies)\b)|(?-i:[ \t]?[a-z]\b)|(?-i:[a-z]{2}\b)|)', re.I | re.M)
MONTHS = r'(?:janv|févr|fevr|mars|avr|mai|juin|juil|août|aout|sept|oct|nov|déc|dec|jan|feb|mär|mar|apr|jun|jul|aug|sep|okt|dez|gen|mag|giu|lug|ago|set|ott|dic|jan|maa|mrt|mei|juni|juli)'
# a number: grouped (5.680, 1'601'000, 15 200, 12 372.00) or plain (2.85, 0,5, 123)
NUMRX = re.compile(r"(?<![\w.,'’])(\d{1,3}(?:(?:[^\S\n]|['’.,])\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)(?![\w]*\d)")
DATERX = re.compile(r'(?<!\d)(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})(?!\d)')
PCT = re.compile(r'^\s{0,2}(?:%|‰|pour\s*cent|pour\s*mille|per\s*cent|per\s*mille|prozent|promille|procent|pro\s*mille|pro\s*cento|percent|percento)', re.I)
UNITNEAR = re.compile(r'^\s{0,2}(?:€|eur\b|euro|chf|fr\.|francs?|franken|franchi|\$|usd)', re.I)


def cand_values(tok):
    """the values a printed number can stand for: {thousands reading, decimal reading} when ambiguous."""
    t = tok.replace('’', "'")
    if re.search(r"[^\S\n]|'", t):                    # space / apostrophe groups: the rest is a decimal part
        g = re.sub(r"[^\S\n]|'", '', t)
        g = g.replace(',', '.')
        try:
            return {round(float(g), 6)}
        except ValueError:
            return set()
    seps = re.findall(r'[.,]', t)
    if not seps:
        return {float(t)}
    if len(seps) > 1:
        if len(set(seps)) == 1:                                        # 1.234.567
            return {float(t.replace(seps[0], ''))}
        last = max(t.rfind('.'), t.rfind(','))                         # 1.234,56 / 1,234.56
        return {round(float(re.sub(r'[.,]', '', t[:last]) + '.' + t[last + 1:]), 6)}
    i = t.find(seps[0])
    head, tail = t[:i], t[i + 1:]
    dec = round(float(head + '.' + tail), 6)
    if len(tail) == 3 and head not in ('0', '00') and len(head) <= 3:
        return {dec, float(head + tail)}
    return {dec}


class Num:
    __slots__ = ('c', 'disp', 'pos')

    def __init__(self, c, disp, pos):
        self.c, self.disp, self.pos = c, disp, pos


# official-gazette references whose page numbers differ by language edition (BBl/FF, AS/RO/RU)
REFSTRIP = re.compile(r'\b(?:BBl|FF|AS|RO|RU|BO|AO)[^\S\n]*(?:\d{4}[^\S\n]*)?(?:[IVX]{1,4}[^\S\n]+)?\d{1,5}(?:[^\S\n]+\d{1,5})*')


def numbers_in(t, cell=False):
    """significant numbers of a text, as Num(candidate values, printed form, position)."""
    out = []
    taken = []
    t = REFSTRIP.sub(lambda m: ' ' * len(m.group(0)), t)
    t = re.sub(r"(?<=[^\W\d_])['’](?=\d)", ' ', t)          # elision: dell'11,5 / l'1.5
    t = re.sub(r'(?<=[a-zà-ÿ])-[^\S\n]*\n?[^\S\n]*(?=[a-zà-ÿ])', '', t)    # words broken at a line end: mil- joen
    t = re.sub(r'(\d+(?:[.,]\d+)?)\s*(milliarden?|milliards?|billions?|millionen|millions?|milione|milioni|miljoen|miljard|mio|mrd)\b', lambda m: '%d' % round(float(m.group(1).replace(',', '.')) * (1e9 if m.group(2).lower().startswith(('milliard', 'billion', 'miljard', 'mrd')) else 1e6)), t, flags=re.I)
    t = re.sub(r'\[\d{1,3}\]', lambda m: ' ' * len(m.group(0)), t)             # cantonal footnote markers: Pflanzensorten[34]
    t = re.sub(r'\bT\d+(?:[-–]\d+)*\b', lambda m: ' ' * len(m.group(0)), t)   # transitional article labels T2-1 / T1-2
    for m in DATERX.finditer(t):
        y = int(m.group(3)); y = y + 2000 if y < 100 else y
        out.append(Num({'D%04d%02d%02d' % (y, int(m.group(2)), int(m.group(1)))}, m.group(0), m.start()))
        taken.append((m.start(), m.end()))
    for m in NUMRX.finditer(t):
        if any(a <= m.start() < b for a, b in taken):
            continue
        tok = m.group(1)
        digits = re.sub(r'\D', '', tok)
        after = t[m.end():m.end() + 24]
        if re.match(r'-[A-Za-z]', after):                          # 1,3-Butadien: a chemical locant, not an amount
            continue
        if len(digits) < 2 and not (cell or PCT.match(after) or UNITNEAR.match(after)):
            continue
        if len(digits) >= 2 and re.fullmatch(r'0+[.,]?0*', tok):
            continue
        if re.match(r'0\d', tok):                                   # 016, 0458.425: a number with a leading zero is an identifier
            continue
        c = cand_values(tok)
        if c:
            out.append(Num(c, tok, m.start()))
    return out


def multiset_diff(na, nb):
    """greedy match of equal candidate sets; the left-overs of each side."""
    rest = list(nb)
    left = []
    for x in na:
        hit = None
        for j, y in enumerate(rest):
            if x.c & y.c:
                hit = j
                break
        if hit is None:
            left.append(x)
        else:
            rest.pop(hit)
    return left, rest


def near(a, b):
    """True when two printed numbers differ like a slip: transposed digits, one digit more/less, one digit changed, a moved decimal point."""
    da = ''.join(ch for ch in a if ch.isdigit()); db = ''.join(ch for ch in b if ch.isdigit())
    if da == db or not da or not db:
        return False
    if min(len(da), len(db)) < 2:
        return False
    if len(da) == len(db):
        diff = [i for i in range(len(da)) if da[i] != db[i]]
        if len(diff) == 1:
            return True
        if len(diff) == 2 and diff[1] == diff[0] + 1 and da[diff[0]] == db[diff[1]] and da[diff[1]] == db[diff[0]]:
            return True
        return False
    if abs(len(da) - len(db)) == 1:
        s, l = (da, db) if len(da) < len(db) else (db, da)
        for i in range(len(l)):
            if l[:i] + l[i + 1:] == s:
                return True
    sa, sb = da.rstrip('0'), db.rstrip('0')
    return bool(sa) and sa == sb


def near2(x, y, allow_len=True):
    """near() on two Num: slip-like digits, or two values within 3 % of each other (110 against 109, 2011 against 2001)."""
    da, db = re.sub(r'\D', '', x.disp), re.sub(r'\D', '', y.disp)
    if len(da) != len(db) and not allow_len:
        return False
    if near(x.disp, y.disp):
        return True
    for a in x.c:
        for b in y.c:
            if isinstance(a, float) and isinstance(b, float) and min(a, b) >= 100 and abs(a - b) <= 0.03 * max(a, b) and len(da) == len(db):
                return True
    return False


def window(t, pos, w=130):
    s = max(0, pos - w)
    return re.sub(r'\s+', ' ', t[s:pos + w]).strip()


def compare_units(units, minratio=0.6):
    """units: iterable of (key, text_a, text_b, cell_mode). yields (key, left_a, left_b, near_flag, text_a, text_b)."""
    for key, ta, tb, cell in units:
        na, nb = numbers_in(ta, cell), numbers_in(tb, cell)
        if len(na) + len(nb) < 2:
            continue
        la, lb = multiset_diff(na, nb)
        if not la or not lb or len(la) > 4 or len(lb) > 4 or abs(len(la) - len(lb)) >= 3:
            continue
        # 1,73 against "1 fr. 73": the same digits split differently
        if ''.join(re.sub(r'\D', '', x.disp) for x in la) == ''.join(re.sub(r'\D', '', y.disp) for y in lb):
            continue
        sbs = str(key).startswith('run ')            # Moniteur columns: a digit added or lost at the end is a footnote mark or a text-layer slip
        nr = any(near2(x, y, not sbs) for x in la for y in lb)
        if not nr:                                   # only slips are reported: a transposed, changed or dropped digit, or a close value (110 / 109)
            continue
        # two blocks that are really the same text agree on most of their numbers (a misaligned pair, a different act or decision, does not)
        m = len(na) - len(la)
        if not cell and len(la) == len(lb) == 1 and minratio <= 0.6 and not str(key).startswith('run '):
            if m < 1 or m < 0.5 * max(len(na), len(nb)):         # one number differs in a short unit: one more match is enough
                continue
        elif not cell and (m < 2 or m < minratio * max(len(na), len(nb))):
            continue
        # footnote lists and tables may differ in how many tokens they carry; require that most of the unit matched
        matched = min(len(na), len(nb)) - max(len(la), len(lb))
        if matched < 1 and not (len(la) == len(lb) == 1):
            continue
        yield key, la, lb, nr, ta, tb


# ---------------------------------------------------------------- readers
def read_text(path):
    path = _tcs_expand(path)
    if path.endswith('.pdf'):
        return subprocess.run(['pdftotext', '-layout', path, '-'], capture_output=True, text=True, timeout=300).stdout
    raw = gzip.open(path, 'rb').read() if path.endswith('.gz') else open(path, 'rb').read()
    t = raw.decode('utf-8', 'replace')
    if re.match(r'\s*SOURCE: ', t[:20]) or t[:7] == 'SOURCE:':                    # a lawget output: header lines, blank line, text
        i = t.find('\n\n')
        t = t[i + 2:] if 0 <= i < 1500 else t
    if '<html' in t[:2000].lower() or '</p>' in t[:5000].lower():
        t = re.sub(r'<(script|style).*?</\1>', ' ', t, flags=re.S | re.I)
        t = re.sub(r'<(br|/p|/div|/li|/tr|/h\d)[^>]*>', '\n', t, flags=re.I)
        t = htmlmod.unescape(re.sub(r'<[^>]+>', ' ', t))
    return t


def split_articles(t):
    ms = list(ART.finditer(t))
    out = {}
    for i, m in enumerate(ms):
        end = ms[i + 1].start() if i + 1 < len(ms) else len(t)
        k = '%s%s' % (int(m.group(1)), m.group(2).lower().replace(' ', ''))
        out.setdefault(k, t[m.end():end])
    return out


FNOTE = re.compile(r'^[ \t]*(\d{1,4})[ \t](?![ \t])(?:(?:Fassung|Eingef|Aufgeh|Berichtig|Nouvelle teneur|Introduit|Abrog|Rectifi|Correction|Nuova|Introdott|Abrogat|Rettific|Originally|Corrected|Siehe|Voir|Vedi|Betrifft|Concerne)|.*\b(?:AS|RO|RU|BBl|FF|SR|RS)[ \t]*\d).*$', re.M)


def strip_footnotes(t):
    """fedlex-style texts: drop the footnote lines (`33 Eingefügt durch ... (AS 2008 2893; BBl 2005 4733)`; the BBl/FF page differs by language)
    and the one in-text marker of each footnote number found in the same article (a bare `33` after a heading or a word)."""
    nums = [m.group(1) for m in FNOTE.finditer(t)]
    t = FNOTE.sub('', t)
    for n in nums:
        t = re.sub(r"(?<![\d.,'’/-])%s(?![\d.,'’%%‰])(?![ \t]*(?:%%|‰|pour|per|Prozent|Promille|francs?|Franken|franchi|euro|CHF|Fr\.))" % n, ' ', t, count=1)
    return t


def fedlex_articles(raw):
    """fedlex filestore HTML: <article id="art_18_a">; footnote markers (<sup><a href="#fn-..">) and the footnote lists are dropped
    (their numbering and the BBl/FF pages differ by language), paragraph numbers stay."""
    raw = re.sub(r'<div class="footnotes">.*?</div>', ' ', raw, flags=re.S)
    raw = re.sub(r'<sup><a href="#fn[^>]*>[^<]*</a></sup>', ' ', raw)
    parts = re.split(r'<article id="art_([^"]+)"', raw)
    out = {}
    for i in range(1, len(parts) - 1, 2):
        k = re.sub(r'_', '', parts[i]).lower()
        body = re.sub(r'(?s)<(script|style).*?</\1>', ' ', parts[i + 1])
        body = re.sub(r'(?s)<h6 .*?</h6>', ' ', body, count=1)       # the article heading (its number and footnote marker)
        body = re.sub(r'</?(?:span|b|i|u|a|em|strong|font|sub)\b[^>]*>', '', body)           # inline tags must not split a number
        body = re.sub(r'</(p|div|li|tr|h\d)>|<br\s*/?>', '\n', body)
        body = re.sub(r'</t[dh]>', ' | ', body)
        body = htmlmod.unescape(re.sub(r'<[^>]+>', ' ', body))
        out.setdefault(k, body)
    return out


def fedlex_units(pa, pb):
    A = fedlex_articles(open(pa, encoding='utf-8', errors='replace').read())
    B = fedlex_articles(open(pb, encoding='utf-8', errors='replace').read())
    for k in sorted(set(A) & set(B), key=lambda x: (len(x), x)):
        yield 'Art. ' + k, A[k], B[k], False


def article_units(ta, tb):
    A, B = split_articles(ta), split_articles(tb)
    for k in sorted(set(A) & set(B), key=lambda x: (len(x), x)):
        yield 'Art. ' + k, strip_footnotes(A[k]), strip_footnotes(B[k]), False


class _Cac(HTMLParser):
    """rows of a LexWork `cac` table: [(article label, text of lang 1 cell, text of lang 2 cell, ...)]."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.rows = []
        self.cell = None
        self.cells = {}
        self.cur = None
        self.langs = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'table':
            self.depth += 1
            if self.depth > 1 and self.cur:
                self.cells[self.cur].append(' ¶ ')
        elif tag == 'tr' and self.depth == 1:
            self.cells = {}
            self.cur = None
        elif tag in ('td', 'th') and self.depth == 1:
            m = re.match(r'(\w\w) lang', a.get('class', ''))
            self.cur = m.group(1) if m else None
            if self.cur:
                self.cells[self.cur] = []
                if self.cur not in self.langs:
                    self.langs.append(self.cur)
        elif tag in ('td', 'th') and self.depth > 1 and self.cur:
            self.cells[self.cur].append(' | ')
        elif tag in ('p', 'br', 'div', 'tr') and self.cur:
            self.cells[self.cur].append('\n')

    def handle_endtag(self, tag):
        if tag == 'table':
            self.depth -= 1
        elif tag == 'tr' and self.depth == 1:
            if self.cells and any(''.join(v).strip() for v in self.cells.values()):
                self.rows.append({k: re.sub(r'[ \t]+', ' ', ''.join(v)).strip() for k, v in self.cells.items()})
            self.cells = {}
        elif tag in ('td', 'th') and self.depth == 1:
            self.cur = None

    def handle_data(self, d):
        if self.cur and self.depth >= 1:
            self.cells[self.cur].append(d)


def cac_units(path, la, lb):
    t = open(_tcs_expand(path), encoding='utf-8', errors='replace').read()
    i = t.find('{"text_of_law"')
    i = t.find('{') if i < 0 else i
    d = json.loads(t[i:])['text_of_law']
    sv = d.get('selected_version') or d.get('current_version') or {}
    x = sv.get('xhtml_cac_tol') or ''
    p = _Cac()
    p.feed(x)
    art = ''
    n = 0
    for r in p.rows:
        ra, rb = r.get(la, ''), r.get(lb, '')
        m = re.match(r'\s*(?:Art\.?|Article|Artikel|Articolo)\s*(\d+[a-z]*)', ra, re.I)
        if m:
            art = 'Art. ' + m.group(1)
        if ra and rb:
            n += 1
            yield '%s row %d' % (art or 'preamble', n), ra, rb, True


# Moniteur belge: two languages side by side
BANNER = re.compile(r'(BELGISCH STAATSBLAD|MONITEUR BELGE|^\s*\d{5}\s*$)')
NLW = re.compile(r'\b(het|een|wordt|zijn|voor|worden|door|van|op|bij|niet|aan|artikel|wet)\b')
FRW = re.compile(r'\b(les|des|est|dans|qui|pour|aux|sont|une|par|article|loi)\b')


def _gutter(lines):
    cnt = collections.Counter()
    for l in lines:
        for m in re.finditer(r'\S( {3,})(\S)', l):
            c = m.end(1)
            if 55 <= c <= 115:
                cnt[c] += 1
    if not cnt:
        return None, 0
    c, n = cnt.most_common(1)[0]
    return c, n


def sbs_blocks(pdf):
    p = _tcs_expand(pdf)
    if p.endswith('.gz'):
        tmp = tempfile.mktemp(suffix='.pdf', dir=TCS_TMP + '/lang2')
        open(tmp, 'wb').write(gzip.open(p, 'rb').read())
        p = tmp
    txt = subprocess.run(['pdftotext', '-layout', p, '-'], capture_output=True, text=True, timeout=600).stdout
    segs = []
    cur = None
    for pg in txt.split('\f'):
        lines = [l for l in pg.split('\n') if l.strip() and not BANNER.search(l)]
        c, n = _gutter(lines)
        if c is None or n < 8:
            cur = None
            continue
        L = [l[:c - 1].rstrip() for l in lines]
        R = [l[c - 1:].strip() for l in lines]
        if cur is None:
            cur = {'L': [], 'R': []}
            segs.append(cur)
        cur['L'] += [x for x in L if x.strip()]
        cur['R'] += [x for x in R if x.strip()]
    out = []
    for s in segs:
        a, b = '\n'.join(s['L']), '\n'.join(s['R'])
        la = 'nl' if len(NLW.findall(a.lower())) > len(FRW.findall(a.lower())) else 'fr'
        out.append((a, b, la))
    return out


ACTEND = re.compile(r'\[C\s*\S\s*\d{4}/\d+\]|\[\d{4}/\d+\]|\bGegeven te\b|\bDonné à\b|\bFait à\b|\bFILIP\b|\bPHILIPPE\b')


def _cut_act(t):
    """a Moniteur block runs on into the next act's heading: cut at the gazette id or the royal signature."""
    m = ACTEND.search(t, 30)
    return t[:m.start()] if m else t


def sbs_units(pdf, la, lb):
    for si, (a, b, lang_a) in enumerate(sbs_blocks(pdf)):
        if lang_a != la:
            a, b = b, a
        A = [(m.start(), '%s%s' % (int(m.group(1)), m.group(2).lower())) for m in ART.finditer(a)]
        B = [(m.start(), '%s%s' % (int(m.group(1)), m.group(2).lower())) for m in ART.finditer(b)]
        if len(A) < 3 or len(B) < 3:
            continue
        sm = difflib.SequenceMatcher(None, [k for _, k in A], [k for _, k in B], autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag != 'equal':
                continue
            for d in range(i2 - i1):
                i, j = i1 + d, j1 + d
                ea = A[i + 1][0] if i + 1 < len(A) else len(a)
                eb = B[j + 1][0] if j + 1 < len(B) else len(b)
                yield 'run %d Art. %s' % (si, A[i][1]), _cut_act(a[A[i][0]:ea]), _cut_act(b[B[j][0]:eb]), False


# ---------------------------------------------------------------- Canada: full texts of Justice Laws
CASEC = re.compile(r'^[ \t]*(\d{1,4}(?:\.\d{1,2})?)[ \t]*(?:\(1\)|\s+[A-ZÀ-Ý(])', re.M)


def split_ca(t):
    ms = [m for m in CASEC.finditer(t)]
    out = {}
    last = 0
    for i, m in enumerate(ms):
        k = m.group(1)
        # keep the section numbers ascending (a table of contents or a numbered list restarts them)
        try:
            v = float(k)
        except ValueError:
            continue
        end = ms[i + 1].start() if i + 1 < len(ms) else len(t)
        if last <= v <= last + 30 or (v < 3 and last == 0):
            out.setdefault(k, t[m.end():end])
            last = v
    return out


CAHIST = re.compile(r'Previous Version|Version précédente|R\.S\.,? 1985|L\.R\.? \(1985\)|\[Note|\[Remarque|\d{4}, c\. \d+, s\.|\d{4}, ch\. \d+, art\.')


def ca_units(ta, tb):
    A, B = split_ca(ta), split_ca(tb)
    for k in sorted(set(A) & set(B), key=lambda x: float(x)):
        xa, xb = A[k], B[k]
        ma, mb = CAHIST.search(xa), CAHIST.search(xb)
        yield 's. ' + k, xa[:ma.start()] if ma else xa, xb[:mb.start()] if mb else xb, False


# ---------------------------------------------------------------- run
def units_for(c):
    cc, label, la, pa, lb, pb = c[:6]
    pa, pb = _tcs_expand(pa), _tcs_expand(pb)
    if pa == pb and not re.search(r'\.pdf(\.gz)?$', pa):
        return cac_units(pa, la, lb)
    if pa == pb and re.search(r'\.pdf(\.gz)?$', pa):
        return sbs_units(pa, la, lb)
    if pa.endswith('.html') and pb.endswith('.html') and '<article id="art_' in open(pa, encoding='utf-8', errors='replace').read(400000):
        return fedlex_units(pa, pb)
    ta, tb = read_text(pa), read_text(pb)
    if label.startswith('CA'):
        return ca_units(ta, tb)
    return article_units(ta, tb)


def selftest():
    a = 'Art. 5 Le taux est de 12.50 % et le plafond de 40 000 francs, en 2024 et 2025.\nArt. 6 Le delai est de 30 jours en 2024.\nArt. 7 Le taux est de 2,85 pour mille.'
    b = 'Art. 5 Der Satz betraegt 12.50 % und der Hoechstbetrag 41 000 Franken, 2024 und 2025.\nArt. 6 Die Frist betraegt 30 Tage im Jahr 2024.\nArt. 7 Der Satz betraegt 2.85 Promille.'
    got = [(k, [x.disp for x in la], [y.disp for y in lb], nr) for k, la, lb, nr, _, _ in compare_units(article_units(a, b))]
    ok = got == [('Art. 5', ['40 000'], ['41 000'], True)]
    # Belgian thousands point vs transposed digits, 2.8 vs 2.85 in a table cell, a date written two ways
    g2 = [(k, [x.disp for x in la], [y.disp for y in lb], nr) for k, la, lb, nr, _, _ in compare_units(
        [('x', 'le montant "5.680 euros" est remplacé; 5.860 euros; 1er janvier 2026', 'het bedrag "5.860 euro" wordt vervangen; 5.860 euro; 1 januari 2026', False),
         ('y', "Fr. 1'601'000 à 1'700'000 | 2.8 | Fr. 4'845", "1'601'000 bis 1'700'000 | 2,85 | 4'845", True),
         ('z', 'Le 15.03.2024 et 5 000 francs', 'Am 15.03.2024 und 5 000 Franken', False)])]
    ok2 = g2 == [('x', ['5.680'], ['5.860'], True), ('y', ['2.8'], ['2,85'], True)] or g2 == [('x', ['5.680'], ['5.860'], True), ('y', ['2.8'], ['2,85'], True)]
    print('lang selftest', 'ok' if ok and ok2 else 'FAIL', got, g2)
    return 0 if ok and ok2 else 1


def discover():
    n = 0
    base = HOME + '/unpublished'
    by = {}
    for root in ('exchange/law', 'global/europe'):
        for dp, dn, fn in os.walk('%s/%s' % (base, root)):
            for f in fn:
                if not re.search(r'\.(txt|html|pdf|gz|md)$', f) or f.startswith('pwc_') or f.startswith('INDEX'):
                    continue
                k = re.sub(r'(?<![a-z])(de|fr|it|en|nl|sv|fi|deu|fra|ita)(?![a-z])', 'L', f.lower())
                if k != f.lower():
                    by.setdefault((dp.split('/')[-2] if 'europe' in dp else dp.split('/')[-1], k), []).append(os.path.join(dp, f))
    for (cc, k), v in sorted(by.items()):
        if len(v) > 1:
            n += 1
            print('pair %s %s: %s' % (cc, k, ' | '.join(x.replace(HOME, '~') for x in v)))
    print('%d candidate pairs in the held corpora' % n)
    print('lang2: bilingual sources held as ONE file: LexWork json with a cac table (VS, FR, BE, GR ...), Moniteur belge issues (nl|fr columns); see lang_pairs_lang2.tsv')


def main():
    a = sys.argv[1:]
    if '--help' in a or '-h' in a:
        print(__doc__)
        return 0
    if '--selftest' in a:
        return selftest()
    if '--discover' in a:
        discover()
        return 0
    lower_priority()
    mans = [a[i + 1] for i, x in enumerate(a) if x == '--manifest']
    if not mans:
        mans = [DETDIR + '/lang_pairs.tsv', DETDIR + '/lang_pairs_li.tsv', DETDIR + '/lang_pairs_lang2.tsv']
    only = a[a.index('--only') + 1] if '--only' in a else ''
    f = open(a[a.index('--out') + 1], 'w') if '--out' in a else open_out('lang')
    npairs = nc = nu = 0
    for man in mans:
        if not os.path.exists(man):
            continue
        for l in open(man, encoding='utf-8'):
            if l.startswith('#') or not l.strip():
                continue
            c = l.rstrip('\n').split('\t')
            if len(c) < 6 or (only and only not in c[1]):
                continue
            cc, label, la, pa, lb, pb = c[:6]
            vd = c[6] if len(c) > 6 else ''
            if os.path.basename(man) == 'lang_pairs_li.tsv':
                continue                    # cov2's three Moniteur pairs paired runs of different acts (noise); the lang2 manifest re-pairs them
            try:
                units = list(units_for(c))
            except Exception as e:
                print('lang %s: cannot read (%s)' % (label, e))
                continue
            npairs += 1
            nu += len(units)
            for key, la_, lb_, nr, xa, xb in compare_units(units, 0.9 if cc == "CA" else 0.6):
                oa, ob = [x.disp for x in la_], [y.disp for y in lb_]
                pa_, pb_ = la_[0].pos, lb_[0].pos
                emit(f, detector='lang', jurisdiction=cc, act=label, provision=key, version_date=vd,
                     evidence_span='%s: %s | %s: %s' % (la, window(xa, pa_), lb, window(xb, pb_)),
                     why='numbers differ between %s and %s: %s vs %s%s' % (la, lb, oa, ob, ' (looks like a slip)' if nr else ''),
                     kind='number-differs', near=nr, file='%s ; %s' % (pa, pb), left_a=oa, left_b=ob,
                     pattern_key=('%s|%s|%s|%s>%s' % (cc, label.split(' (')[0].split(' ch_')[0], re.sub(r' row \d+', '', key), '/'.join(oa), '/'.join(ob))) if nr
                     else '%s|%s' % (cc, label.split(' (')[0]))
                nc += 1
    f.close()
    print('lang: %d pairs, %d aligned units, %d candidates' % (npairs, nu, nc))
    return 0


if __name__ == '__main__':
    sys.exit(main())
