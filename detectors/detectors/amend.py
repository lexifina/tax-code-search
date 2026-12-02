#!/usr/bin/env python3
"""amend: faults in how an amending act (Finance Act, Budget Act, Taxation Laws Amendment, session law) meets the principal act it amends.

Pairs each held amending act with the held text of its principal act (same jurisdiction, named in the amending act's instructions), parses the
instructions (omit / delete / repeal, substitute, insert after|before, renumber) and checks them against the principal text. No model call.
  omitted-still-cited   a section or definition the act omits is still cited / the term still used in the principal text (latest held version)
  target-missing        a substitution's quoted words, or the anchor words after/before which they sit, are not in the target provision
                        (row confidence 'uncertain' when the principal text post-dates the amendment: the words may be gone because it was applied)
  label-clash           an insertion's label belongs after another number (inserted after (1) but labelled (2A)), a malformed label ((35)(1A)),
                        a label the principal provision already has (principal pre-dates the act), or a delete of paragraph (b) that substitutes a (c)
  dead-ref-new          a section named inside the amending act's new text that the principal act does not hold
Rules that need no principal (label-clash, in part) run on every amending act, paired or not.
Noise: a pair whose principal is more than 2 years away from the amending act is skipped for the pre-dated checks (an intervening act that is not
held could explain the gap); a pair where over 50 % of the instruction sentences do not parse is skipped; contents pages, OCR-garbled provisions
and as-enacted copies are not read as principals.
English only for now (French and Spanish verbs are not read).

usage: amend.py [--ccs PK,KE] [--out PATH] [--pairs-out PATH] [--limit N]      amend.py --selftest      amend.py --help
"""
import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '../..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import os, sys, re, json, html, gzip, subprocess, collections
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from draftlib import *

TXT = os.environ.get('AMEND_TXT', TCS_TMP + '/amend1/txt')
NOUN = r'(?:expressions?|words?|figures?|numbers?|amounts?|phrases?|sums?|percentages?|references?|letters?|symbols?|terms?|numerals?|dates?|years?|punctuation)'
KIND = r'(?:sub-?\s*sections?|paragraphs?|clauses?|sub-?\s*paragraphs?|sub-?\s*clauses?|items?|provisos?|sections?)'


# ---------------------------------------------------------------------------------------------------------- text
def norm(t):
    t = t.replace('\r', '')
    t = re.sub(r'[“”„‟″«»]', '"', t)
    t = re.sub(r"''", '"', t)
    t = re.sub(r"(?<![A-Za-z])[‘’`']|[‘’`'](?![A-Za-z])", '"', t)
    t = re.sub(r'\(\s*l\s*([A-Z])\s*\)', r'(1\1)', t)        # OCR (lA) -> (1A)
    t = re.sub(r'[ \t\xa0\f]+', ' ', t)
    t = re.sub(r' ?\n ?', '\n', t)
    return t


def clean_margin(s):
    """drops the right-margin notes a two-column gazette page leaves inside a quotation (Cap. 470., 476., 469C.)"""
    return re.sub(r'\s*\b(?:Cap\.?\s*)?4\d\d[A-C]?\.(?=\s|$)|\s*\bCap\.?\s*\d+[A-Z]*\.?', '', s)


def canon(s):
    s = norm(s).lower()
    s = re.sub(r'\s+', ' ', s)
    s = re.sub(r'\s*\(\s*', '(', s)
    s = re.sub(r'\s*\)', ')', s)
    s = re.sub(r'sub-\s*section', 'subsection', s)
    return s.strip()


def natkey(s):
    return [int(x) if x.isdigit() else x for x in re.split(r'(\d+)', s)]


def read_dir(d):
    base = d
    if os.path.isdir(base) and not any(f.endswith('.md') for f in os.listdir(base)):
        cand = sorted(dp for dp, dn, fns in os.walk(base) if any(f.endswith('.md') for f in fns))
        if cand:
            base = cand[-1]
    out = []
    for fn in sorted(os.listdir(base), key=natkey):
        p = os.path.join(base, fn)
        if fn.endswith('.md') and fn.lower() != 'readme.md':
            out.append(re.sub(r'^# [^\n]*\n', '', open(p, encoding='utf-8', errors='replace').read(), count=1))
        elif os.path.isdir(p):
            for f2 in sorted(os.listdir(p), key=natkey):
                if f2.endswith('.md'):
                    out.append(open(os.path.join(p, f2), encoding='utf-8', errors='replace').read())
    return '\n'.join(out)


def read_any(path):
    path = _tcs_expand(path)
    if os.path.isdir(path):
        return read_dir(path)
    low = path.lower()
    if low.endswith('.pdf'):
        os.makedirs(TXT, exist_ok=True)
        c = os.path.join(TXT, os.path.basename(path) + '.txt')
        if not os.path.exists(c):
            subprocess.run(['timeout', '150', 'nice', '-n', '15', 'pdftotext', '-layout', path, c], capture_output=True)
        return open(c, encoding='utf-8', errors='replace').read() if os.path.exists(c) else ''
    raw = (gzip.open(path, 'rt', encoding='utf-8', errors='replace') if low.endswith('.gz') else open(path, encoding='utf-8', errors='replace')).read()
    if low.endswith(('.html', '.htm', '.html.gz')) or raw.lstrip()[:200].lower().find('<html') >= 0:
        raw = re.sub(r'(?is)<(script|style).*?</\1>', '', raw)
        raw = re.sub(r'(?i)</(p|div|tr|li|h\d|br)>|<br\s*/?>', '\n', raw)
        raw = html.unescape(re.sub(r'<[^>]+>', '', raw))
    return raw


def date_of(*names):
    """(year, month, day) from the first name that carries a date (path names 20260630, 2025_07_01, 2025-07-01), zeros for unknown; None"""
    for n in names:
        m = re.search(r'(?<!\d)(20[12]\d)[-_]?(0[1-9]|1[0-2])[-_]?([0-3]\d)(?!\d)', n or '')
        if m:
            return tuple(int(x) for x in m.groups())
    for n in names:
        m = re.search(r'(?<!\d)(?:of|act|fa|_|-|\s)(20[12]\d)(?!\d)', (n or '') + ' ', re.I)
        if m:
            return (int(m.group(1)), 0, 0)
    return None


# ------------------------------------------------------------------------------------------- the principal's provisions
HEAD = re.compile(r'(?m)^[ \t]{0,14}"?(\d+[A-Z]{0,3})\.[ \t]+(?=["A-Z(\[])')


class Principal:
    def __init__(self, ident, text, date, title=''):
        self.ident, self.text, self.date, self.title = ident, norm(text), date, title
        self.canon_text = None
        self.heads = [(m.start(), m.group(1)) for m in HEAD.finditer(self.text)]
        self.ids = {i for _, i in self.heads}
        self._reg = {}
        self.contents_like = len(self.text) < 20000 or (len(self.heads) > 30 and sum(1 for m in re.finditer(r'\.{5,}|\s\d{1,4}\s*$', self.text, re.M)) > 0.6 * len(self.heads) and len(self.text) < 60000)

    @staticmethod
    def key(i):
        m = re.match(r'(\d+)([A-Z]*)', i)
        return (int(m.group(1)), m.group(2))

    def region(self, sec):
        """text of section `sec`: the longest of its heading occurrences (the contents page also names it), up to the next heading of a higher id"""
        if sec in self._reg:
            return self._reg[sec]
        best = ''
        ks = self.key(sec)
        for n, (p, i) in enumerate(self.heads):
            if i != sec:
                continue
            end = len(self.text)
            for q, j in self.heads[n + 1:]:
                if self.key(j) > ks and self.key(j)[0] <= ks[0] + 2:
                    end = q
                    break
            if end - p >= 150 and len(best) < 150:
                best = self.text[p:min(end, p + 120000)]      # the first body occurrence: the contents page is short, a schedule row of the same number comes later
            elif not best or (len(best) < 150 and end - p > len(best)):
                best = self.text[p:min(end, p + 120000)]
        self._reg[sec] = best
        return best

    def sub(self, reg, label):
        """text of the (sub)provision `label` inside a section region, or None"""
        m = re.search(r'(?:^|\n|[.;:\]\[–—-]\s*)\s*"?\(' + re.escape(label) + r'\)', reg)
        if not m:
            return None
        s = m.start()
        nxt = re.compile(r'\n\s*"?\((\d+[A-Z]{0,3})\)' if label[:1].isdigit() else r'\n\s*"?\(([a-z]{1,2})\)\s')
        for m2 in nxt.finditer(reg, m.end()):
            if m2.group(1) != label:
                return reg[s:m2.start()]
        return reg[s:s + 8000]

    def cites(self, tid):
        """(host section, snippet) of each citation of section `tid` that names no other act"""
        out = []
        rx = re.compile(r'\bsections?\s+(?:\(?[0-9A-Za-z]+\)?(?:\s*,\s*|\s+(?:and|or|to)\s+))*' + re.escape(tid) + r'(?![0-9A-Za-z])')
        for m in rx.finditer(self.text):
            ctx = self.text[max(0, m.start() - 100):m.end() + 100]
            if re.search(r'omitted|repealed|substituted|inserted by|amended by|read as follows|Omitted|\.{5,}', ctx) or re.search(r'omitted[^\n]{0,80}\n?[^\n]{0,80}read as follows', self.text[max(0, m.start() - 600):m.start()]):
                continue
            post = self.text[m.end():m.end() + 80]
            if re.match(r'(?:\s*\(\w+\))*(?:\s*,?\s*(?:and|or)\s+[\w()]+)*\s*(?:,\s*)?of\s+(?:the|that)\s+(?!said\b)[A-Z][\w\s,\'"-]{3,70}?(?:Act|Ordinance|Code|Law|Rules|Regulations|Treaty|Convention)\b', post):
                continue
            host = None
            for p, i in self.heads:
                if p > m.start():
                    break
                host = i
            if host == tid:
                continue
            out.append((host, re.sub(r'\s+', ' ', self.text[max(0, m.start() - 100):m.end() + 100]), self.text[max(0, m.start() - 500):m.start()]))
        return out


# ------------------------------------------------------------------------------------------------ instruction parsing
Q = r'"([^"]{1,200})"'
SEC_CTX = re.compile(r'(?:\b[Ii]n|\b[Aa]mendment of|\b[Rr]epeal of|\b[Aa]mend|\b[Ii]nsertion of new|\b[Ii]nsert)\s+(?:the\s+)?(?:said\s+)?[Ss]ection\s+\(?(\d+[A-Z]{0,3})\)?(?![\d(]\w)'
                     r'|\b[Ss]ection\s+(\d+[A-Z]{0,3})\s+of\s+(?:the\s+)?(?:principal\s+\w+|[A-Z][\w\s,\'"-]{2,60}?)\s*(?:\([^)]{0,40}\)\s*)?,?\s*(?:is|are|shall be)\s+(?:hereby\s+)?amended'
                     r'|\b(?:[Tt]he\s+)?[Ss]ection\s+(\d+[A-Z]{0,3})\s*(?:\(\s*\w+\s*\)\s*)*(?:of\s+the\s+(?:principal\s+\w+|Ordinance|Act)\s+)?(?:is|are)\s+(?:hereby\s+)?amended'
                     r'|\b(?:[Aa]mendment\s+of|[Ii]n|[Ii]nsertion\s+in|[Aa]mend)\s+(?:the\s+)?((?:First|Second|Third|Fourth|Fifth|Sixth|Seventh|Eighth|Ninth|Tenth|Eleventh|Twelfth|Thirteenth|Fourteenth|Fifteenth|[A-Z][a-z]+)\s+Schedule)')
SUB_CTX = re.compile(r'\b(?:[Ii]n|[Ii]nto|of)\s+(?:the\s+)?(?:said\s+)?(?:sub-?\s*sections?|paragraphs?|clauses?|sub-?\s*paragraphs?|proviso to (?:sub-?\s*section|paragraph|clause))\s*\(?([0-9A-Za-z]{1,6})\)?', re.I)
OMIT = r'(?:omitted|repealed|deleted|omit|repeal|delete)'


class Instr(dict):
    pass


def ctx_at(T, marks, pos):
    c = None
    for p, s in marks:
        if p > pos:
            break
        c = (p, s)
    return c if c and pos - c[0] < 8000 else None


def first_label(w):
    """the label that opens the new text: after a colon or opening quote on the same line, or at the start of a line"""
    m = re.search(r'(?:[:\-—]|"|^|\n)[ \t]*"?\(([0-9A-Za-z]{1,6})\)', w)
    return [m.group(1)] if m else []


def lastq(w, sm, old):
    """the last quoted words of a substitution sentence that are not the old words: the new words"""
    qs = re.findall(Q, w[:(sm.end() if sm else 0) + 200])
    qs = [q for q in qs if q != old]
    return qs[-1] if qs else None


def parse_instructions(T):
    """-> list of instruction dicts (kind in omit-section, omit-part, omit-def, subst, delete-words, insert, insert-words, delete-subst), the number of sentences
    that carry an amending verb, and the number of those a parser took"""
    marks = []
    for m in SEC_CTX.finditer(T):
        g = next(g for g in m.groups() if g)
        marks.append((m.start(), 'SCH' if 'Schedule' in g else g))
    marks.sort()
    out = []

    def add(kind, m, **kw):
        c = ctx_at(T, marks, m.start())
        sec = c[1] if c else None
        sub = None
        base = c[0] if c else max(0, m.start() - 400)
        w = T[max(base, m.start() - 260):m.start()]
        if ';' in w:
            w = w[w.rfind(';') + 1:]      # an earlier sentence's 'appearing in paragraph (a)' is not this one's target
        sm = list(SUB_CTX.finditer(w))
        if sm:
            sub = sm[-1].group(1)
        i = Instr(kind=kind, pos=m.start(), end=m.end(), sec=sec, sub=sub, text=re.split(r'\s\d{1,3}\.\s+[A-Z]', re.sub(r'\s+', ' ', T[m.start():m.end() + 200]))[0])
        i.update(kw)
        out.append(i)

    # whole sections omitted
    for m in re.finditer(r'\b(?:[Tt]he\s+)?[Ss]ections?\s+(\d+[A-Z]{0,3})(?:\s*,\s*(?:\d+[A-Z]{0,3}))*\s*(?:of\s+the\s+(?:principal\s+\w+|[A-Z][\w\s,\'"-]{2,60}?)\s*)?,?\s*(?:shall\s+be|is|are|stand|stands)\s+(?:hereby\s+)?' + OMIT + r'\b', T):
        pre = T[max(0, m.start() - 70):m.start()]
        if re.search(KIND + r'\s*\(?\w+\)?(?:\s*(?:,|and|or)\s*\(?\w+\)?)*\s*(?:of\s+)?(?:the\s+)?$', pre, re.I) or re.search(r'\bof\s+$', pre):
            continue
        add('omit-section', m, target=m.group(1))
    for m in re.finditer(r'\b[Rr]epeal(?:ing)?\s+of\s+[Ss]ection\s+(\d+[A-Z]{0,3})\b|\b(?:by\s+)?(?:repealing|deleting|omitting)\s+(?:the\s+)?[Ss]ection\s+(\d+[A-Z]{0,3})\b(?!\s*\()', T):
        add('omit-section', m, target=m.group(1) or m.group(2))
    # parts of a section omitted
    for m in re.finditer(r'\b(?:by\s+)?(?:(?:the\s+)?(?:deleti(?:on|ng)|omi(?:ssion|tting)|repeal(?:ing)?)\s+of\s+)?(?:the\s+)?(' + KIND + r')\s*\(\s*([0-9A-Za-z]{1,6})\s*\)(?:\s*(?:,|and|or)\s*\(\s*[0-9A-Za-z]{1,6}\s*\))*(?:\s*of\s+(?:the\s+)?section\s+(\d+[A-Z]{0,3}))?\s*,?\s*(?:shall\s+be|is|are)\s+(?:hereby\s+)?' + OMIT + r'\b', T, re.I):
        pre = T[max(0, m.start() - 30):m.start()]
        add('omit-part', m, part=re.sub(r'\W', '', m.group(1).lower())[:6], label=m.group(2), sec_override=m.group(3))
    for m in re.finditer(r'\b(?:deleti(?:ng|on\s+of)|omi(?:tting|ssion\s+of)|repeal(?:ing)?(?:\s+of)?)\s+(?:the\s+)?(?:definitions?\s+of\s+(?:the\s+)?(?:expression\s+|term\s+|word\s+)?' + Q + r'|(' + KIND + r')\s*\(\s*([0-9A-Za-z]{1,6})\s*\)\s*(?!\s*and\s+(?:the\s+)?substitut)(?=[,;.]|\s*$|\s+(?:and|of)\b))', T, re.I):
        if m.group(1):
            add('omit-def', m, term=m.group(1))
        else:
            add('omit-part', m, part=re.sub(r'\W', '', m.group(2).lower())[:6], label=m.group(3), sec_override=None)
    # delete words / substitute words
    for m in re.finditer(r'\bfor\s+(?:the\s+)?' + NOUN + r'\s*' + Q, T, re.I):
        w = T[m.end():m.end() + 420]
        sm = re.search(r'substitut|replac', w, re.I)
        if not sm:
            continue
        w0 = w[:sm.start()]
        if re.search(r'\bfor\s+(?:the\s+)?' + NOUN + r'\s*"', w0, re.I):
            continue
        a = re.search(r'\b(after|before)\s+the\s+' + NOUN + r'\s*' + Q, w0, re.I)
        add('subst', m, old=m.group(1), anchor=a.group(2) if a else None, where=a.group(1).lower() if a else None, new=lastq(w, sm, m.group(1)))
    for m in re.finditer(r'\b(?:deleti(?:ng|on\s+of)|omi(?:tting|ssion\s+of)|repeal(?:ing)?)\s+(?:the\s+)?(?:' + NOUN + r'\s*)?' + Q, T, re.I):
        w = T[m.end():m.end() + 420]
        if re.match(r'\s*(?:of\s+)?\)?\s*(?:means|has)\b', w):
            continue
        sm = re.search(r'substitut|replac', w, re.I)
        w0 = w[:sm.start()] if sm else w[:200]
        if re.search(r'\b(?:deleti|omitt|omissi)', w0, re.I) and sm:
            continue
        a = re.search(r'\b(after|before)\s+the\s+' + NOUN + r'\s*' + Q, w0, re.I)
        add('subst' if sm else 'delete-words', m, old=m.group(1), anchor=a.group(2) if a else None, where=a.group(1).lower() if a else None, new=lastq(w, sm, m.group(1)) if sm else None)
    for m in re.finditer(r'\bsubstitut(?:ing|ion)\s+for\s+(?:the\s+)?' + NOUN + r'\s*' + Q, T, re.I):
        add('subst', m, old=m.group(1), anchor=None, where=None)
    # insert words after/before words
    for m in re.finditer(r'\binsert(?:ing|ion\s+of)?\s+(?:the\s+)?(?:' + NOUN + r'\s*)?' + Q + r'\s*,?\s*(?:immediately\s+)?(after|before)\s+the\s+' + NOUN + r'\s*' + Q, T, re.I):
        add('insert-words', m, new=m.group(1), where=m.group(2).lower(), anchor=m.group(3))
    # delete a part and substitute another label
    for m in re.finditer(r'\b(?:deleti(?:on|ng)|omi(?:ssion|tting)|repeal(?:ing)?)\s+(?:of\s+)?(?:the\s+)?(' + KIND + r')\s*\(\s*([0-9A-Za-z]{1,6})\s*\)\s*,?\s*and\s+(?:the\s+)?substitut\w+\s+(?:therefor|in\s+(?:its|their)\s+place|in\s+place\s+thereof)?\s*(?:of\s+)?(?:the\s+following)?\s*[:\-—]*\s*', T, re.I):
        nl = first_label(T[m.end():m.end() + 300])
        add('delete-subst', m, part=m.group(1).lower(), label=m.group(2), new_labels=nl[:4])
    for m in re.finditer(r'\bfor\s+(?:the\s+)?(' + KIND + r')\s*\(\s*([0-9A-Za-z]{1,6})\s*\)\s*,?\s*(?:there\s+shall\s+be\s+)?substitut\w+\s*(?:the\s+following)?\s*[:\-—,]*\s*(?:namely)?[:\-—,]*\s*', T, re.I):
        nl = first_label(T[m.end():m.end() + 300])
        add('delete-subst', m, part=m.group(1).lower(), label=m.group(2), new_labels=nl[:4])
    # insertions after a labelled part
    ins = []
    for m in re.finditer(r'\binsert(?:ing|ion|ed)?\b[^."]{0,120}?\b(after|before)\s+(?:the\s+)?(?:existing\s+)?(' + KIND + r')\s*(?:\(\s*([0-9A-Za-z]{1,6})\s*\)|(\d+[A-Z]{0,3}))', T, re.I):
        ins.append(m)
    for m in re.finditer(r'\b(after|before)\s+(?:the\s+)?(' + KIND + r')\s*\(\s*([0-9A-Za-z]{1,6})\s*\)\s*(?:thereof\s*)?,?\s*(?:the\s+following\b[^;:"]{0,60}?(?:shall\s+be\s+|is\s+|are\s+)?inserted|insert\b)', T, re.I):
        ins.append(m)
    seen = set()
    for m in sorted(ins, key=lambda m: m.start()):
        key = (m.group(2), m.group(3), m.start() // 150)
        if key in seen:
            continue
        seen.add(key)
        anchor = m.group(3) if m.re.pattern.startswith('\\binsert') and m.lastindex >= 3 and m.group(3) else None
        if m.re.pattern.startswith('\\binsert'):
            anchor = m.group(3) or m.group(4)
            where, part = m.group(1).lower(), m.group(2).lower()
        else:
            anchor = m.group(3)
            where, part = m.group(1).lower(), m.group(2).lower()
        # the new text: up to the next instruction sentence, at most 2500 chars
        blk = T[m.end():m.end() + 2500]
        e = re.search(r'\n\s*\d{1,3}\.\s+[A-Z][^\n]{0,80}(?:amend|repeal|insert|substitut)|\n\s*(?:\(\w{1,3}\)\s+)?in\s+(?:the\s+)?(?:sub-?section|paragraph|clause|section)\b|\binsert|\bsubstitut', blk[40:], re.I)
        if e:
            blk = blk[:40 + e.start()]
        e2 = re.search(r'\n\s*\(\w{1,3}\)\s+(?:in|by|insertion|inserting|insert|after|for|deleting|substituting|the following|a new)\b', blk[30:])
        if e2:
            blk = blk[:30 + e2.start()]
        labs = re.findall(r'(?m)(?:^|(?<=[;.:"]\s))[ \t]*"?(\([0-9A-Za-z]{1,6}\)(?:\([0-9A-Za-z]{1,6}\))?)', blk)
        add('insert', m, where=where, part=part, anchor=anchor, new_labels=[l for l in labs][:6], block=blk)
    out.sort(key=lambda i: i['pos'])
    # coverage: sentences with an amending verb vs those a parser took
    cand = [m.start() for m in re.finditer(r'\b(?:shall\s+be\s+(?:omitted|substituted|inserted|deleted|repealed)|(?:is|are)\s+(?:hereby\s+)?(?:omitted|repealed)|by\s+(?:the\s+)?(?:deleti|omi|substitut|inserti|repeal)\w*|(?:substitut|insert)(?:ing|ion)\b)', T, re.I)]
    pos = [i['pos'] for i in out]
    ends = [i['end'] for i in out]
    took = 0
    import bisect
    for c in cand:
        j = bisect.bisect_right(pos, c + 250) - 1
        while j >= 0 and pos[j] > c - 300:
            if pos[j] - 300 <= c <= ends[j] + 700:
                took += 1
                break
            j -= 1
    return out, len(cand), took


# ------------------------------------------------------------------------------------------------------------ checks
def label_base(l):
    m = re.match(r'(\d+)', l)
    return int(m.group(1)) if m else None


def check_pair(am, P, instrs, rows):
    """am: dict(act, cc, title, text, date, repo); P: Principal or None. Appends row dicts"""
    T = am['text']
    stale_pre = stale_post = False
    post = None
    if P is not None and P.date and am['date']:
        post = P.date >= am['date']
        dy = P.date[0] - am['date'][0]
        stale_pre = (not post) and dy <= -2
        stale_post = post and dy >= 2
    if P is not None and am['date'] and post is not True and len(re.findall(r'\b(?:Finance\s+Act|FA)[ ,]*(?:No\.?\s*\d+\s+of\s+)?%d\b' % am['date'][0], P.text)) >= 3:
        post = True      # the principal text annotates this year's act: it is a consolidation that includes the amendment
        stale_pre = stale_post = False
    newids = set(re.findall(r'(?m)^[ \t]*"?(\d+[A-Z]{0,3})\.\s+[A-Z]', '\n'.join(i.get('block', '') for i in instrs if i['kind'] == 'insert')))

    def row(i, kind, why, ev, conf='high', **kw):
        rows.append(dict(kind=kind, provision=('s. %s' % i['sec']) if i.get('sec') else '', why=re.sub(r'\s+', ' ', why), evidence_span=ev, confidence=conf, instr=i['text'], **kw))

    for i in instrs:
        k = i['kind']
        # ---- label rules without a principal
        if k == 'delete-subst' and i['new_labels'] and i['label'] not in i['new_labels'] and re.match(r'^[a-z]{1,2}$|^\d+[A-Z]{0,3}$', i['label']):
            nl = i['new_labels'][0].strip('()')
            if nl != i['label'] and label_base(nl) == label_base(i['label']) and (nl[:1].isdigit() or (len(nl) == 1 and len(i['label']) == 1 and ord(nl) - ord(i['label']) == 1)):
                row(i, 'label-clash', 'delete-and-replace under another label: %s (%s) is deleted and the substitute is labelled (%s)' % (i['part'], i['label'], nl), i['text'], 'high', label=i['label'], new_label=nl)
        if k == 'insert':
            plural = bool(re.search(r'(?:sub-?\s*sections|paragraphs|clauses|sub-?\s*paragraphs)\b', i['text'][:260], re.I)) or bool(re.search(r'new\s+(?:sub-?\s*sections|paragraphs|clauses)', T[i['pos']:i['end'] + 60], re.I))
            labs_chk = i['new_labels'] if plural else i['new_labels'][:1]
            for l in labs_chk:
                if re.match(r'\(\d+[A-Z]{0,3}\)\(\d+[A-Z]{0,3}\)$', l):
                    row(i, 'label-clash', 'malformed label %s inserted %s %s (%s): a sub-clause form, not a free number' % (l, i['where'], i['part'], i['anchor']), i['text'] + ' || ' + re.sub(r'\s+', ' ', i['block'][:200]), 'high', label=l, anchor=i['anchor'])
            an = i['anchor'] or ''
            if an and re.match(r'^\d+[A-Z]{0,3}$', an) and i['part'].startswith('sub'):
                for l in labs_chk:
                    lb = l.strip('()')
                    if re.match(r'^\d+[A-Z]{1,3}$', lb) and label_base(lb) != label_base(an) and i['where'] == 'after':
                        row(i, 'label-clash', 'new %s (%s) is inserted after %s (%s) but numbered as following (%d)' % (i['part'], lb, i['part'], an, label_base(lb)), i['text'] + ' || ' + re.sub(r'\s+', ' ', i['block'][:200]), 'medium', label=lb, anchor=an)
        # ---- checks against the principal
        if P is None or P.contents_like:
            continue
        sec = i.get('sec_override') or i.get('sec')
        if sec == 'SCH':
            continue
        if k == 'omit-section' and not stale_post:
            tid = i['target']
            cs = [c for c in P.cites(tid) if not (post is False and c[0] and re.search(r'\bsection\s+%s\b' % re.escape(c[0]), T))]
            kept = []
            for c in cs:      # a citation inside a Division / Part / Schedule that the same act omits is no fault (Division XA cites section 236CA; both go)
                u = re.findall(r'\b(Division|Part|Chapter)\s+([IVXLA-Z0-9]{1,6})\b', c[2])
                if u and re.search(r'\b%s\s+%s\b[^.;]{0,60}(?:shall\s+be|is|are)\s+(?:hereby\s+)?(?:omitted|repealed|deleted)' % (u[-1][0], re.escape(u[-1][1])), T):
                    continue
                kept.append(c)
            cs = kept
            if post is False and stale_pre:
                continue
            if cs and tid not in newids:
                hosts = sorted({c[0] or '?' for c in cs})
                row(i, 'omitted-still-cited', 'section %s is omitted by the act but section(s) %s of the principal text still cite it' % (tid, ', '.join(hosts[:4])), cs[0][1], 'high' if post else 'uncertain', target=tid, hosts=hosts[:6])
        if k == 'omit-part' and i.get('part') == 'clause' and sec != '2' and re.search(r'\(\d+[A-Z]*\)\s*"[^"]{3,70}"\s+(?:means|includes)', T[max(0, i['pos'] - 1800):i['pos']]):
            sec = '2'      # the clauses around it insert definitions: the leading 'in section 2' heading is lost
        if (k == 'omit-part' and i.get('part') == 'clause' and sec in ('2', None)) or k == 'omit-def':
            term = i.get('term')
            if k == 'omit-part' and not term and i.get('label'):
                term = P.def_term('2', i['label'])
            if term and len(term) >= 5 and not stale_post:
                use = P.uses(term)
                if len(use) >= (1 if post else 2) and not re.search(r'"%s"' % re.escape(term), T, re.I) and not re.search(r'(?i)\b%s\b[^.]{0,40}\bsubstitut' % re.escape(term), T[i['pos']:i['pos'] + 400]):
                    row(i, 'omitted-still-cited', 'the definition of "%s" is omitted but the term is still used %d times in the principal text with no definition' % (term, len(use)), use[0], 'high' if post else 'uncertain', target=term)
        if k in ('subst', 'delete-words', 'insert-words') and sec and not stale_pre and not stale_post:
            reg = P.region(sec)
            if len(reg) < 60:
                continue
            sub = None
            part_reg = reg
            if i.get('sub'):
                sub = P.sub(reg, i['sub'])
                if sub:
                    part_reg = sub
            cr = canon(part_reg)
            old = canon(clean_margin(i.get('old') or i.get('anchor') or ''))
            if old in ('and', 'or', 'the', 'of', 'a', 'an', 'to', 'in', 'for', 'is', 'be', ','):
                continue      # a function word: too common in the provision to say it is missing, and OCR drops it
            if not old:
                continue
            anchor = canon(clean_margin(i['anchor'])) if i.get('anchor') else None
            fault = None
            if k == 'insert-words':
                if anchor and anchor not in cr:
                    fault = 'anchor "%s" not in s. %s%s' % (i['anchor'], sec, '(%s)' % i['sub'] if sub else '')
            else:
                if old not in canon(reg):
                    fault = 'words "%s" not in s. %s' % (i['old'], sec)
                elif old not in cr:
                    fault = 'words "%s" not in s. %s(%s)' % (i['old'], sec, i['sub'])
                elif anchor and anchor not in cr:
                    fault = 'anchor "%s" (the words "%s" appear %s) not in s. %s%s' % (i['anchor'], i['old'], i['where'], sec, '(%s)' % i['sub'] if sub else '')
                elif anchor:
                    a, o = cr.find(anchor), None
                    if i['where'] == 'after':
                        o = [m.start() for m in re.finditer(re.escape(old), cr) if m.start() >= a + len(anchor) and m.start() - (a + len(anchor)) <= 400]
                    else:
                        o = [m.start() for m in re.finditer(re.escape(old), cr) if m.start() < a and a - m.end() <= 400]
                    if not o:
                        fault = 'words "%s" do not occur %s the words "%s" in s. %s' % (i['old'], i['where'], i['anchor'], sec)
            newc = canon(clean_margin(i['new'])) if i.get('new') else None
            if P.canon_text is None:
                P.canon_text = canon(P.text)
            if fault and newc and len(newc) >= 6 and ((newc in cr) if post is False else (newc in P.canon_text)):
                fault = None      # the replacing words are already there: the principal text has the amendment applied
            if fault:
                if post is not False and not newc:
                    continue      # a text that may post-date the act, and no replacing words to look for: the old words are gone because it was applied, or are not; no evidence
                conf = 'high' if post is False else 'uncertain'
                row(i, 'target-missing', fault, i['text'], conf, old=i.get('old'), anchor=i.get('anchor'))
        if k == 'insert' and sec and post is False and not stale_pre and i['anchor']:
            reg = P.region(sec)
            for l in i['new_labels'][:1]:
                lb = l.strip('()')
                if re.match(r'^\d+[A-Z]*$', lb) != re.match(r'^\d+[A-Z]*$', i['anchor'] or '') or not re.match(r'^\d+[A-Z]+$|^[a-z]{2}$|^[ivx]+$', lb):
                    continue
                if len(reg) > 60 and re.search(r'(?:^|\n)\s*"?\(' + re.escape(lb) + r'\)\s*[A-Z"]', reg):
                    row(i, 'label-clash', 'new label (%s) already exists in s. %s of the principal text' % (lb, sec), i['text'], 'high', label=lb)
    # ---- dead references in the new text
    if P is not None and not P.contents_like and len(P.ids) >= 25:
        mx = max(Principal.key(x) for x in P.ids)
        for i in instrs:
            if i['kind'] not in ('insert', 'subst', 'delete-subst', 'insert-words') or not i.get('block'):
                continue
            if i.get('sec') == 'SCH' or post is not False or stale_pre:
                continue      # a pre-dated principal is the only base on which a missing section is a finding
            for m in re.finditer(r'\bsections?\s+(\d+[A-Z]{0,3})\b', i['block']):
                tid = m.group(1)
                if i['block'][:m.start()].count('"') % 2 == 0:
                    continue      # not inside the quoted new text: part of the next instruction
                post_ = i['block'][m.end():m.end() + 70]
                if re.match(r'(?:\s*\(\w+\))*(?:\s*,?\s*(?:and|or|to)\s+[\w()]+)*\s*(?:,\s*)?of\s+(?!this\s)(?:the|that|a|an)\b', post_) or re.match(r'\s*(?:\(\w+\)\s*)*of\s+this\s+(?:Act|Ordinance|Law)\b', post_) and not re.search(r'(Act|Ordinance|Law)\s*$', (P.title or '')):
                    continue
                if tid in P.ids or tid in newids or Principal.key(tid) > mx:
                    continue      # beyond the last section: another act's section far more often than a dead reference
                if re.search(r'\b(?:insert|inserting)\w*\s+(?:a\s+)?(?:new\s+)?section\s+%s\b' % re.escape(tid), T, re.I):
                    continue
                rows.append(dict(kind='dead-ref-new', provision=('s. %s' % i['sec']) if i.get('sec') else '', why='new text names section %s, which the principal text does not hold (its sections run past %s)' % (tid, tid),
                                 evidence_span=re.sub(r'\s+', ' ', i['block'][max(0, m.start() - 100):m.end() + 100]), confidence='medium', instr=i['text'], target=tid))
                break


def _def_term(self, sec, label):
    """the defined term at (label) of section `sec`: a quoted term followed by means/includes, from the section or a footnote that quotes the omitted clause"""
    terms = collections.Counter()
    pat = re.compile(r'\(\s*' + re.escape(label) + r'\s*\)\s*"([^"]{3,70})"\s*(?:means|includes|has|shall|refers)')
    reg = self.region(sec) if sec else ''
    for m in pat.finditer(reg):
        terms[m.group(1).strip()] += 2
    for m in pat.finditer(self.text):
        terms[m.group(1).strip()] += 1
    if not terms:
        return None
    t, n = terms.most_common(1)[0]
    if len({x.lower() for x in terms}) > 1 and not reg:
        return None
    return t


def _uses(self, term):
    out = []
    rx = re.compile(r'(?<![A-Za-z])' + re.escape(term).replace(r'\ ', r'\s+') + r's?(?![A-Za-z])', re.I)
    for m in rx.finditer(self.text):
        ctx = self.text[max(0, m.start() - 110):m.end() + 110]
        pre = self.text[max(0, m.start() - 8):m.start()]
        if re.search(r'omitted|Omitted|substituted by|inserted by|read as follows|\.{5,}', ctx) or re.search(r'"\s*$|\(\d+[A-Z]*\)\s*"?\s*$', pre):
            continue
        if re.match(r'"?\s*(?:means|includes)', self.text[m.end():m.end() + 14]):
            continue
        out.append(re.sub(r'\s+', ' ', self.text[max(0, m.start() - 110):m.end() + 110]))
    return out


Principal.def_term = _def_term
Principal.uses = _uses


# ----------------------------------------------------------------------------------------------------- acts and pairs
AMEND_NAME = re.compile(r'amend|finance|budget|taxation\s+laws|tax\s+laws|revenue\s+laws|appropriation|miscellaneous|omnibus|\bbill\b|\bfa\d{2}|fa20|_fa_|economic|measures\s+implementation|\bact_\w+_20\d\d', re.I)
STRICT = re.compile(r'\b(?:shall\s+be\s+(?:omitted|substituted|inserted|deleted|repealed)|(?:is|are)\s+(?:hereby\s+)?(?:amended|omitted|repealed)|by\s+(?:the\s+)?(?:deleti|omi|substitut|inserti|repeal)\w+)', re.I)


def collect():
    acts = []
    for root in ('corpus_li', 'corpus', 'corpus_found'):
        base = '%s/%s' % (DETDIR, root)
        if not os.path.isdir(base):
            continue
        for cc in sorted(os.listdir(base)):
            mf = '%s/%s/META.json' % (base, cc)
            if not os.path.exists(mf):
                continue
            try:
                meta = json.load(open(mf))
                lang = open('%s/%s/LANG' % (base, cc)).read().strip()
            except Exception:
                continue
            if lang != 'en':
                continue
            for a in meta.get('acts', []):
                p = '%s/%s/%s' % (base, cc, a['path'])
                acts.append(dict(root=root, cc=(meta.get('code') or cc).upper() if root == 'corpus_li' else cc, repo=cc, path=a['path'], title=a.get('title') or '', files=a.get('files') or 0, fs=p,
                                 date=date_of(a['path'], a.get('title') or '', a.get('url') or '')))
    return acts


COUNTRY = {'pakistan': 'PK', 'kenya': 'KE', 'sri-lanka': 'LK', 'uganda': 'UG', 'ghana': 'GH', 'malta': 'MT', 'zimbabwe': 'ZW', 'tanzania': 'TZ', 'namibia': 'NA', 'nigeria': 'NG', 'ireland': 'IE',
           'india': 'IN', 'bangladesh': 'BD', 'fiji': 'FJ', 'belize': 'BZ', 'cook-islands': 'CK', 'trinidad-and-tobago': 'TT', 'barbados': 'BB', 'gibraltar': 'GI', 'kosovo': 'XK', 'australia': 'AU',
           'canada': 'CA', 'south-africa': 'ZA', 'new-zealand': 'NZ', 'philippines': 'PH', 'united-states': 'US', 'bermuda': 'BM', 'singapore': 'SG', 'rwanda': 'RW', 'zambia': 'ZM', 'botswana': 'BW'}


def cc_of(a):
    if a['root'] == 'corpus_li':
        return a['cc']
    if a['root'] == 'corpus':
        r = a['repo'].replace('-law', '')
        for k in sorted(COUNTRY, key=len, reverse=True):
            if r.startswith(k):
                return COUNTRY[k] + (r[len(k):] and '-' + r[len(k) + 1:].upper()[:6] or '')
        return r[:2].upper()
    return a['cc']


def names_in(T):
    c = collections.Counter()
    for m in re.finditer(r'\b(?:the\s+)?((?:[A-Z][A-Za-z&\'-]+\s+(?:(?:and|of|on|the)\s+)?){1,6}(?:Act|Ordinance|Code|Law))\b(?:,?\s*\(?(?:No\.?\s*\w+\s+of\s+)?(\d{4})\)?)?', T):
        n = re.sub(r'\s+', ' ', m.group(1))
        if re.search(r'Finance|Amendment|Budget|Appropriation|Bill|Gazette|Constitution|Interpretation|Companies|Penal|Evidence', n):
            continue
        c[n] += 1
    return c


def tokens(s):
    return {w for w in re.findall(r'[a-z]{3,}', s.lower()) if w not in ('act', 'the', 'and', 'for', 'ordinance', 'code', 'law', 'amendment', 'laws', 'revised', 'cap')}


def pair_acts(acts):
    """-> list of (amending act, [principal acts]) by the act named most in the amending text"""
    by_cc = collections.defaultdict(list)
    for a in acts:
        by_cc[cc_of(a)].append(a)
    pairs = []
    return by_cc


def get_text(a):
    if 'text' not in a:
        a['text'] = norm(read_any(a['fs']))
    return a['text']


def run(args):
    ccs = set(args[args.index('--ccs') + 1].split(',')) if '--ccs' in args else None
    out = args[args.index('--out') + 1] if '--out' in args else None
    pairs_out = args[args.index('--pairs-out') + 1] if '--pairs-out' in args else TCS_TMP + '/amend1/pairs.tsv'
    limit = int(args[args.index('--limit') + 1]) if '--limit' in args else 10 ** 9
    f = open(out, 'w', encoding='utf-8') if out else open_out('amend')
    pf = open(pairs_out, 'w', encoding='utf-8')
    pf.write('cc\tamending\tamend_date\tprincipal\tprincipal_date\tinstr\tparse_rate\tstatus\trows\n')
    acts = collect()
    stems = {(cc_of(x), x['path'].lower()) for x in acts}
    for x in extra_acts():
        st_ = re.sub(r'\.(pdf|html?)$', '', x['path'], flags=re.I).lower()
        if x['role'] == 'amending' and any(c_ == x['cc'] and p_.startswith(st_) for c_, p_ in stems):
            continue      # the same act is already held in a corpus
        acts.append(x)
    by_cc = collections.defaultdict(list)
    for a in acts:
        a['cc2'] = a.get('cc2') or cc_of(a)
        by_cc[a['cc2']].append(a)
    nrows = collections.Counter()
    done = 0
    for cc in sorted(by_cc):
        if ccs and cc.split('-')[0] not in ccs and cc not in ccs:
            continue
        L = by_cc[cc]
        for a in L:
            if done >= limit:
                break
            if (a['files'] and a['files'] < 2 and not a.get('extra')) or a.get('role') == 'principal':
                continue
            ident = '%s %s %s' % (a['path'], a['title'], '')
            if not (AMEND_NAME.search(ident) or a.get('extra')):
                continue
            try:
                T = get_text(a)
            except Exception:
                continue
            if len(T) < 3000 or len(STRICT.findall(T)) < 5:
                continue
            head = T[:3000]
            if not (AMEND_NAME.search(ident + ' ' + head) or a.get('extra')):
                continue
            if len(STRICT.findall(T)) / (len(T) / 10000.0) < 1.2 and not a.get('extra'):
                continue      # a consolidated act with a few inserted-by footnotes, not an amending act
            instrs, ncand, took = parse_instructions(T)
            rate = took / ncand if ncand else 1.0
            a['n_instr'] = len(instrs)
            done += 1
            if rate < 0.5 and not a.get('force'):
                pf.write('%s\t%s\t%s\t\t\t%d\t%.2f\tskipped: under 50%% of %d instruction sentences parse\t0\n' % (cc, a['path'], a['date'], len(instrs), rate, ncand))
                continue
            segs = segments(T)
            groups = collections.OrderedDict()
            for ins_ in instrs:
                nm = seg_name(segs, ins_['pos'], LEAD_NAME.get(a['path']))
                groups.setdefault(nm, []).append(ins_)
            pend = {}
            for nm, gi in groups.items():
                principals = principals_named(nm, L, a) if nm else []
                targets = principals or [None]
                for pr in targets:
                    P = Principal(pr['path'], get_text(pr), pr['date'], pr['title']) if pr else None
                    if P is not None and P.contents_like:
                        pf.write('%s\t%s\t%s\t%s\t%s\t%d\t%.2f\tprincipal is a contents page\t0\n' % (cc, a['path'], a['date'], pr['path'], pr['date'], len(gi), rate))
                        continue
                    rows = []
                    check_pair(dict(a, text=T), P, gi, rows)
                    seen = set()
                    n = 0
                    for r in rows:
                        sig = (r['kind'], r.get('target'), r.get('old'), r.get('label'), r.get('anchor'), r['provision'], r['why'])
                        if sig in seen:
                            continue
                        seen.add(sig)
                        if P is None and r['kind'] != 'label-clash':
                            continue
                        if P is not None and pr is not targets[0] and r['kind'] == 'label-clash' and 'already exists' not in r['why']:
                            continue
                        key_ = (nm, r['kind'], r.get('target'), r.get('old'), r.get('label'), r.get('anchor'), r['provision'])
                        rank_ = ({'high': 0, 'medium': 1}.get(r['confidence'], 2), 0 if (pr and pr['date'] and pr['date'][1]) else 1)
                        if key_ in pend and pend[key_][0] <= rank_:
                            continue
                        pend[key_] = (rank_, dict(detector='amend', jurisdiction=cc.split('-')[0], repo=('corpus:' + a['repo']) if a['root'] == 'corpus' else a['root'] + ':' + a['repo'], act=a['path'],
                             act_title=(a['title'] or '')[:90], provision=(('[%s] ' % nm) if nm else '') + r['provision'],
                             version_date=fmt_date((pr or a)['date']),
                             evidence_span=r['evidence_span'], why='%s: %s' % (r['kind'], r['why']), kind=r['kind'], confidence=r['confidence'],
                             principal=pr['path'] if pr else '', principal_fs=pr['fs'] if pr else '', principal_date=fmt_date(pr['date']) if pr else '', amending_date=fmt_date(a['date']), instruction=r['instr'],
                             target_act=nm or '', pattern_key='%s|%s|%s' % (a['repo'], a['path'], r['kind']), file=a['path']))
                        n += 1
                    pf.write('%s\t%s\t%s\t%s\t%s\t%d\t%.2f\tok [%s]\t%d\n' % (cc, a['path'], fmt_date(a['date']), pr['path'] if pr else '(none held)', fmt_date(pr['date']) if pr else '', len(gi), rate, nm or '-', n))
            for rank_, kw in pend.values():
                emit(f, **kw)
                nrows[kw['kind']] += 1
    f.close()
    pf.close()
    print('amend: %d amending acts read; rows by kind: %s' % (done, dict(nrows)))
    return 0



def fmt_date(d):
    return ('%04d-%02d-%02d' % d) if d else ''


NAME_LINE = re.compile(r"(?m)^[ \t]*(?:\(?\w{1,3}\)\s*)?(?:\d{1,3}\.\s*)?(?:In\s+(?:the\s+)?|The\s+|Sections?\s+\S+(?:\s*\([^)]{1,8}\))*\s+of\s+(?:the\s+)?|Sub-?sections?\s+\S+\s+of\s+(?:the\s+)?|Amendments?\s+of\s+(?:the\s+)?)((?:[A-Z][\w&'-]*\s+(?:(?:and|of|on|the|in)\s+)?){1,7}(?:Act|Ordinance|Code|Law))\b")


def segments(T):
    out = []
    for m in NAME_LINE.finditer(T):
        nm = re.sub(r'\s+', ' ', m.group(1))
        if re.search(r'Finance|Budget|Appropriation|Amendment|Gazette|Bill\b', nm):
            continue
        out.append((m.start(), nm))
    return out


LEAD_NAME = {      # manual hints: the OCR copy lost the heading that names the act the leading instructions amend
    'p3_pk_fa2026_raw_ocr_162e36': 'Income Tax Ordinance',
}


def seg_name(segs, pos, lead=None):
    if lead and (not segs or pos < segs[0][0]):
        return lead
    c = None
    for p, n in segs:
        if p > pos:
            break
        c = (p, n)
    return c[1] if c and pos - c[0] < 60000 else None


def principals_named(name, L, a):
    toks = tokens(name)
    if not toks:
        return []
    cand = []
    for b in L:
        if b is a or b.get('role') == 'amending':
            continue
        ident = b['title'] + ' ' + b['path']
        if re.search(r'regulation|rules|order|notice|guidance|treaty|convention|_gn\d|gn\d+of', ident, re.I):
            continue
        tb = tokens(ident + ' ' + (get_text(b)[:300] if (b['files'] >= 3 and len(b['title']) < 6) else ''))
        if not toks <= tb:
            continue
        if AMEND_NAME.search(ident) and not re.search(r'consolidat|revised', ident, re.I):
            continue
        if b['files'] < 8 and not b.get('extra'):
            continue
        cand.append((len(tb - toks), b))
    if not cand:
        return []
    mn = min(c[0] for c in cand)
    best = [b for n, b in cand if n <= mn + 1]
    best.sort(key=lambda b: b['date'] or (0, 0, 0))
    return best[-3:]


def principals_for(a, T, L):
    """held principal acts of the same jurisdiction that the instructions name (most-named act first; every held version of it)"""
    inst = '\n'.join(i for i in re.findall(r'[^\n]*(?:amended|omitted|substituted|inserted|repealed)[^\n]*', T[:400000])) or T
    c = names_in(inst)
    own = tokens(a['title'] + ' ' + a['path'])
    best = []
    for nm, cnt in c.most_common(4):
        toks = tokens(nm)
        if not toks:
            continue
        cand = []
        for b in L:
            if b is a:
                continue
            tb = tokens(b['title'] + ' ' + b['path'] + ' ' + (get_text(b)[:300] if b['files'] >= 3 and len(b['title']) < 6 else ''))
            if not toks <= tb:
                continue
            if AMEND_NAME.search(b['path'] + ' ' + b['title']) and not re.search(r'consolidat|revised', b['title'] + b['path'], re.I):
                continue
            if b['files'] < 8 and not b.get('extra'):
                continue
            cand.append(b)
        if cand:
            best = cand
            break
    # same pair is also asked for by an explicit table
    best.sort(key=lambda b: b['date'] or (0, 0, 0))
    return best[-3:]


def extra_acts():
    """held law files outside the corpora (LAW_INDEX local copies): an explicit table, EXTRA, of (cc, role, path, date, title)"""
    out = []
    fn = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'amend_extra.tsv')
    if not os.path.exists(fn):
        return out
    for l in open(fn, encoding='utf-8'):
        if l.startswith('#') or not l.strip():
            continue
        cc, role, path, date, title = (l.rstrip('\n').split('\t') + [''] * 5)[:5]
        path = _tcs_expand(path)
        if not os.path.exists(path):
            continue
        d = tuple(int(x) for x in date.split('-')) + (0,) * (3 - len(date.split('-'))) if date else None
        if any(o_['path'] == os.path.basename(path) for o_ in out):
            continue      # the same file listed under two folders
        out.append(dict(root='extra', cc=cc, cc2=cc, repo=cc, path=os.path.basename(path), title=title, files=0 if role == 'amending' else 99, fs=path, date=d, extra=True, role=role, force=False))
    return out


def selftest():
    T = norm('''In section 2 of the Income Tax Ordinance, 2001, in sub-section (1), --
(a) for the expression "Board through approved device", the expression "Board's system" shall be substituted;
(b) clause (60) shall be omitted; and
(c) after clause (35A) the following new clause shall be inserted, namely:-
"(35)(1A) "National faceless center" means a centre;"
13. Section 18D of the Income Tax Act is amended-
(b) in subsection (2), by deleting the expression "subsection (1)" appearing after the words "accordance with" and substituting therefor the expression "subsections (1) and (1A)";
(4) section 7E shall be omitted;
11. Section 81C (1A) of the principal Act is amended by the deletion of paragraph (b) and the substitution therefor of the following:
(c) remitting a transaction.
''')
    ins, n, took = parse_instructions(T)
    k = collections.Counter(i['kind'] for i in ins)
    P = Principal('t', '''2. Definitions
(1) In this Ordinance, "x" means y; "Special Purpose Vehicle" means a vehicle
(60) "Special Purpose Vehicle" means a vehicle
7E. Tax on deemed income
(1) tax.
18D. Filing
(1) Each entity shall file in accordance with subsection (3). (2) A report referred to under subsection (1) is filed.
236C. Advance tax
(2A) no transfer unless tax liability under section 7E discharged.
''' + 'filler text. ' * 1800, (2026, 6, 30), 'Income Tax Ordinance')
    rows = []
    check_pair(dict(act='a', text=T, date=(2026, 6, 26), title='Finance Act'), P, ins, rows)
    got = sorted({r['kind'] for r in rows})
    ok = k['omit-section'] >= 1 and k['omit-part'] >= 1 and k['subst'] >= 1 and k['insert'] >= 1 and 'label-clash' in got and 'omitted-still-cited' in got
    print('amend selftest', 'ok' if ok else 'FAIL', dict(k), got)
    return 0 if ok else 1


if __name__ == '__main__':
    a = sys.argv[1:]
    if '--help' in a or '-h' in a:
        print(__doc__)
        sys.exit(0)
    if '--selftest' in a:
        sys.exit(selftest())
    lower_priority()
    sys.exit(run(a))
