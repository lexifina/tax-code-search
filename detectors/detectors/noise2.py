#!/usr/bin/env python3
"""noise2: mechanical noise filters of the defs and xref detectors (fix2, 29 Nov 2026).

Each filter looks at ONE candidate and the act it came from, and returns a rule name when the candidate is an artefact class the judges
showed (judged/defs.jsonl, judged/xref.jsonl), or ''. The detectors call defs_noise / xref_noise before they emit a row, and
apply_noise2.py runs the same functions over the candidates already written (side table noise2.json, read by cluster.py).

defs (defined-unused unless noted)
  defs-inflection      the term occurs in an inflected form: -y/-ies, -ing/-ed, case endings (fi), a shorter stem for the rich-morphology languages
  defs-hyphen-join     the term occurs across a line-break or compounding hyphen ('over- head', 'skadestånds-försäkring')
  defs-ocr-letter      the term is an OCR misreading (Gncome, Elearance) of a word that is used
  defs-unread-tail     the term occurs in the part of a long file that load_act cut off (40,000 chars), or in a schedule/annex file it skipped
  defs-amending-text   the definition sits in an amending act, a session law or quoted inserted text: it belongs to another act
  defs-contents-page   the act is a contents page or a heading list (leaders, truncated headings), not the act's text
  defs-as-enacted      the corpus copy is the as-enacted text (/enacted/ source), superseded by a consolidation
  defs-truncated-file  the defining provision's file ends mid-sentence (a truncated copy): the use may lie in the missing part
  defs-quoted-noise    (quoted-undefined) a quoted 'x x x', an HTML attribute, a history footnote, an inline nickname, a citation, a scare quote
xref (absent, absent-gap)
  xref-range-file      the target lies inside a range-named file (art-108do-120, s-100-105)
  xref-toc-heading     the act's contents page or heading list, or a heading inside another provision file, names the target (a splitter loss)
"""
import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '../..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import os, re, json

CAP = 39000          # a cached provision text of at least this many characters was cut at load_act's 40,000
_extras_cache = {}


# ---- act text beyond what load_act holds --------------------------------------------------------------------------
def _read_git_blob(repo, oid, limit=400000):
    import subprocess
    env = dict(os.environ, GIT_ALLOW_PROTOCOL='none', GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0')
    gd = _tcs_expand('~/laws/git/%s.git' % repo)
    try:
        p = subprocess.run(['git', '--git-dir=' + gd, 'cat-file', 'blob', oid], capture_output=True, timeout=60, env=env)
        return p.stdout[:limit].decode('utf-8', 'replace')
    except Exception:
        return ''


def extras(repo, path, provs):
    """-> dict file -> text: (a) the tail of every provision file that load_act cut at 40,000 characters, (b) the files of the act directory
    that carry no provision id (schedules, annexes, contents pages) or that another file shadowed; up to 40 files / 600 KB. Cached per act."""
    key = (repo, path)
    if key in _extras_cache:
        return _extras_cache[key]
    out = {}
    try:
        from draftlib import corpus_root, prov_id, git
        ptext = {p.get('file'): p['text'] for p in provs.values()}
        if repo.startswith(('corpus:', 'corpus_li:')):
            root = corpus_root(repo)
            base = '%s/%s' % (root, path)
            if os.path.isdir(base) and not any(f.endswith('.md') for f in os.listdir(base)):
                cand = sorted(dp for dp, dn, fns in os.walk(base) if any(f.endswith('.md') for f in fns))
                if cand:
                    base = cand[-1]
            total = 0
            for fn in sorted(os.listdir(base)) if os.path.isdir(base) else []:
                if not fn.endswith('.md') or fn.lower() == 'readme.md':
                    continue
                if fn in ptext and len(ptext[fn]) < CAP:
                    continue
                try:
                    t = open(os.path.join(base, fn), encoding='utf-8', errors='replace').read(300000)
                except OSError:
                    continue
                if fn in ptext:
                    t = t[40000:]
                if t.strip():
                    out[fn] = t
                    total += len(t)
                if len(out) >= 40 or total > 600000:
                    break
        elif not repo.startswith('held-'):
            ls = git(repo, 'ls-tree', '-r', 'HEAD', '--', path).decode('utf-8', 'replace').splitlines()
            total = 0
            for l in ls:
                meta, _, fn = l.partition('\t')
                m = meta.split()
                if len(m) != 3 or m[1] != 'blob' or not fn.endswith('.md') or os.path.basename(fn).lower() == 'readme.md':
                    continue
                if fn in ptext and len(ptext[fn]) < CAP:
                    continue
                t = _read_git_blob(repo, m[2])
                if fn in ptext:
                    t = t[40000:]
                if t.strip():
                    out[fn] = t
                    total += len(t)
                if len(out) >= 40 or total > 600000:
                    break
    except Exception:
        pass
    _extras_cache[key] = out
    return out


# ---- defs ------------------------------------------------------------------------------------------------------------
RICH = {'fi', 'hr', 'cs', 'sk', 'pl', 'ru', 'bg', 'tr', 'hu', 'et', 'lt', 'lv', 'sl', 'sr', 'mk', 'ro', 'el', 'sq', 'hy', 'uk', 'kk'}
_FI_CASE = re.compile(r'(lla|llä|lta|ltä|lle|ssa|ssä|sta|stä|ksi|na|nä|ta|tä|n|a|ä|t)$')
_EN_SUF = re.compile(r'(ations|ation|ances|ance|ences|ence|ments|ment|nesses|ness|ings|ing|ers|ed|es|ies|er|ions|ion|s|y|e)$')
_STOPW = {'act', 'this', 'that', 'the', 'and', 'for', 'part', 'section', 'schedule', 'form', 'lain', 'lag', 'zakon', 'code', 'of', 'any'}


def _words(term):
    return [w for w in re.findall(r'\w+', term.lower()) if w not in _STOPW]


def _det_stem(w, lang):
    """the stem defs.py uses (its own stem(), restated so the two stay comparable)"""
    return w[:max(4, len(w) - 3)] if lang != 'en' else w.rstrip('s')


def _variants(w, lang):
    """regex alternation of the regular inflected forms of a word (conservative: plural, -ed, -ing; y -> ies); for the rich-morphology
    languages the word minus its last four letters as a prefix"""
    if lang == 'en':
        v = {w, w + 's', w + 'es', w + 'ed', w + 'ing', w + 'd'}
        if w.endswith('y'):
            v |= {w[:-1] + 'ies', w[:-1] + 'ied'}
        if w.endswith('e'):
            v |= {w[:-1] + 'ing'}
        if w.endswith('s'):
            v |= {w[:-1], w + 'es'}
        return r'(?:' + '|'.join(sorted(map(re.escape, v), key=len, reverse=True)) + r')'
    if lang == 'fi':
        b = re.sub(r'[aeiouyäö]+$', '', _FI_CASE.sub('', w))
        return re.escape(b if len(b) >= 5 else w)
    cut = 4 if lang in RICH else 3
    return re.escape(w[:max(5, len(w) - cut)] if len(w) >= 7 else w) + (r'' if len(w) >= 7 else r'')


def _phrase_rx(term, lang):
    """the term as a regex of its content words in order, each in its regular inflected forms, with up to two words between"""
    ws = [w for w in _words(term) if len(w) >= 3]
    if not ws:
        return None
    return re.compile(r'(?<!\w)' + r'\W+(?:\w+\W+){0,2}'.join(_variants(w, lang) for w in ws), re.I)


def _roots(term, lang):
    return [term] if _phrase_rx(term, lang) else []


def _word_prefix(text, root):
    return re.search(r'(?<!\w)' + re.escape(root), text) is not None


_OCR = [('g', 'i'), ('i', 'g'), ('e', 'c'), ('c', 'e'), ('l', 'i'), ('i', 'l'), ('o', 'c'), ('c', 'o'), ('0', 'o'), ('1', 'l'), ('5', 's'),
        ('h', 'b'), ('u', 'n'), ('n', 'u'), ('t', 'l'), ('f', 't'), ('e', 'o'), ('o', 'e'), ('a', 'o'), ('o', 'a'), ('r', 'n')]


def _ocr_variants(w):
    out = set()
    for i, ch in enumerate(w):
        for a, b in _OCR:
            if ch == a:
                out.add(w[:i] + b + w[i + 1:])
    return out


_AMEND_CTX = re.compile(r'principal\s+(act|ordinance|enactment|law|code|regulations?)\b|is\s+(hereby\s+)?amended\s+(to read|as follows|by)|are\s+(hereby\s+)?amended|'
                        r'hereby\s+(amended|repealed)|\b(be|is|are)\s+(hereby\s+)?(inserted|substituted|replaced)\b|\b(insert|inserting|substituting|replacing)\s+(in|after|for|the\s+following|a\s+new)\b|'
                        r'an act to amend|loi modifiant|Gesetz zur [ÄäA]nderung|ley por la que se modifica|'
                        r'\bsession\s+law|\bCh\.\s*\d+,\s*(H|S)\.?B\.?|\blaws\s+of\s+\d{4}|be it enacted', re.I)
_AMEND_TITLE = re.compile(r'\(amendment\)|amendment\s+(act|ordinance|bill)|\bamending\b|\bsession\s+laws?\b|\bch\.?\s*\d+\s*,?\s*(h|s)\.?b', re.I)


def _is_amending(title, provs, pid, span):
    if _AMEND_TITLE.search(title or ''):
        return True
    t = (provs.get(pid) or {}).get('text', '')
    pos = t.find(span[40:100]) if span and len(span) > 100 else -1
    pre = t[max(0, pos - 300):pos + 120] if pos >= 0 else t[:600]
    if _AMEND_CTX.search(pre):
        return True
    return bool(re.search(r'\b(is|are) amended|amends? (the|section)|shall be amended', t[:300], re.I))


def _is_contents(provs, path):
    if re.search(r'contents|table[-_ ]of', (path or '').rsplit('/', 1)[-1], re.I):
        return True
    n = len(provs)
    if n < 8:
        return False
    dots = sum(1 for p in provs.values() if re.search(r'\.{4,}|\.\.\.\s*$|…\s*$', p['text'][:400]))
    short = sum(1 for p in provs.values() if len(p['text']) < 140)
    return dots >= 0.35 * n or (short >= 0.7 * n and dots >= 0.15 * n)


def _source_enacted(repo, path):
    try:
        from draftlib import corpus_root
        if not repo.startswith(('corpus:', 'corpus_li:')):
            return False
        fn = corpus_root(repo) + '/PROVENANCE.tsv'
        if not os.path.exists(fn):
            return False
        top = path.split('/')[0]
        for l in open(fn, encoding='utf-8', errors='replace'):
            p = l.rstrip('\n').split('\t')
            if len(p) > 4 and p[0].split('/')[0] == top:
                return bool(re.search(r'/enacted/|as enacted', p[2] + ' ' + p[4], re.I))
    except Exception:
        pass
    return False


_END = re.compile(r'[.;:!?)\]”"’\'»}>\d]\s*$')


def _truncated(provs, pid):
    """the defining provision's text stops mid-sentence after a few hundred characters: a truncated copy"""
    t = (provs.get(pid) or {}).get('text', '').rstrip()
    return bool(t) and 60 < len(t) < 900 and not _END.search(t[-3:]) and re.search(r'\w$', t) is not None


def _hyphen_free(s):
    s = re.sub(r'(\w)[-­]\s*\n\s*(\w)', r'\1\2', s)
    s = re.sub(r'(\w)-\s+(\w)', r'\1\2', s)
    return re.sub(r'(?<=\w)[-­](?=\w)', '', s)


def defs_noise(c, provs, ex, lang):
    """rule name or '' for a defs candidate c (kind, term, provision, evidence_span, act, act_title, repo)"""
    kind, term, pid = c.get('kind'), c.get('term') or '', c.get('provision')
    span = c.get('evidence_span') or ''
    path = c.get('act') or ''
    title = c.get('act_title') or ''
    pr = provs.get(pid)
    if pr is None:
        for q in provs.values():
            if q.get('file') == c.get('file'):
                pr = q
                break
    pr = pr or {}
    own = pr.get('text', '')
    if kind == 'defined-unused':
        if _is_contents(provs, path):
            return 'defs-contents-page'
        if _source_enacted(c.get('repo', ''), path):
            return 'defs-as-enacted'
        if _is_amending(title, provs, pid, span):
            return 'defs-amending-text'
        ws = _words(term)
        if not ws:
            return ''
        w = max(ws, key=len)
        st = _det_stem(w, lang)
        exlow = ' '.join(ex.values()).lower()
        rx = _phrase_rx(term, lang)
        if rx is None:
            return ''
        if exlow and rx.search(exlow):
            return 'defs-unread-tail'
        others = ' '.join(p['text'] for q, p in provs.items() if q != pid and p is not pr).lower()
        ownl = own.lower()
        if rx.search(others) or len(rx.findall(ownl)) >= 2:
            return 'defs-inflection'
        low = others + ' ' + ownl.replace(term.lower(), ' ', 1) + ' ' + exlow      # without the defining words themselves
        hf = _hyphen_free(others) + ' ' + _hyphen_free(ownl.replace(term.lower(), ' ', 1))
        if rx.search(hf) and not rx.search(low):
            return 'defs-hyphen-join'
        if len(w) >= 6:
            vocab = set(re.findall(r'\w{6,}', low))
            if any(v in vocab for v in _ocr_variants(w)):
                return 'defs-ocr-letter'
        if _truncated(provs, pid) if pid in provs else False:
            return 'defs-truncated-file'
    elif kind == 'quoted-undefined':
        q = term
        pos = own.lower().find(q.lower())
        ctx = own[max(0, pos - 130):pos + len(q) + 90] if pos >= 0 else span
        if re.fullmatch(r'(x\s*){2,}[.,]?', q.strip(), re.I) or re.search(r'x x x', ctx):
            return 'defs-quoted-noise'
        if q.lower() in ('right', 'left', 'center', 'top', 'bottom') and re.search(r'<\s*/?\s*(td|th|tr|table|span|div)\b|align\s*=', ctx, re.I):
            return 'defs-quoted-noise'
        if re.search(r'\[\^\d+\]\s*:|\bSubs\.\s*by\b|\bSubstituted\s+(for|by)\b', ctx, re.I):
            return 'defs-quoted-noise'
        if re.search(r'hereinafter|hereafter|en adelante|ci-apr[eè]s|jäljempänä|nedan|herefter|im Folgenden|doravante', ctx, re.I):
            return 'defs-quoted-noise'
        if re.search(r'for the definition of|\bas used in\b|\bsections? of the\b|\bof the [A-Z]\w+( [A-Z]\w+)* Act\b|referred to as|known as|so-called', ctx):
            return 'defs-quoted-noise'
        if pos >= 0 and pos < 80 and re.match(r'[^\n]{0,80}[“"]\s*:\s', own[max(0, pos - 3):pos + len(q) + 8]):
            return 'defs-quoted-noise'      # '"X": text' at the head of a section defines X (Illinois Pension Code form)
        if re.fullmatch(r'[a-zà-ÿ]{4,25}', q) and pos > 3 and re.search(r'[a-zà-ÿ,]\s[“"«]$', own[max(0, pos - 3):pos]) and \
                not re.match(r'.{0,12}(means|mean\b|se entiende|significa|signifie|bedeutet|oznacza|tarkoitetaan)', own[pos + len(q):pos + len(q) + 70], re.I | re.S):
            return 'defs-quoted-noise'      # a scare quote: one lower-case word in running text, no defining cue
    return ''


# ---- xref ------------------------------------------------------------------------------------------------------------
_REP_STRICT = re.compile(r'repeal|rescind|abrog|revoked|aufgehoben|poistettu|ukinut|zrušen|supprim|suprimid|derogad|derogat|hors\s+vigueur', re.I)


def range_cover(provs):
    """integers covered by range-named files: ids like '108do-120', '100-105', '7a-9', '3to5'. A plain hyphen id counts as a range only when
    its second number is larger and the span is at most 60 (a compound number such as 3-114 has no readable span)."""
    cov = set()
    for pid in provs:
        m = re.fullmatch(r'(\d+)[a-z]{0,2}(?:to|do|bis|through|thru|al|till)?-?(\d+)[a-z]{0,2}', pid)
        if not m or pid.isdigit():
            continue
        if _REP_STRICT.search((provs[pid].get('text') or '')[:400]):
            continue      # a range of REPEALED provisions is a repeal stub: a reference to it is a finding, not a splitter loss
        a, b = int(m.group(1)), int(m.group(2))
        if 0 < b - a <= 60:
            cov.update(range(a, b + 1))
    return cov


def _num_re(tgt):
    """regex of the written form of a target id: '12a' -> 0*12[\\s-]?[aA], '3-114' -> 0*3[-.]0*114"""
    m = re.fullmatch(r'(\d+)(?:-(\d+))?([a-z]*)', tgt)
    if not m:
        return None
    n, sub, suf = m.groups()
    s = r'0*%d' % int(n)
    if sub:
        s += r'[-.]0*%d' % int(sub)
    if suf:
        s += r'[\s\-]?[' + suf.lower() + suf.upper() + ']'
    return s


_PRE = r'(?:art(?:icle|icolo|ículo|igo|ikel|iculo)?\.?|section|sec\.?|s\.|§|član|clanak|članak|madde|pykälä|paragraf|reg(?:ulation)?\.?|rule|cl(?:ause)?\.?|čl\.?|հոդված|статья|стаття)'
_REP = re.compile(r'repeal|rescind|abrog|omitted|omissis|revoked|deleted|hors\s+vigueur|aufgehoben|poistettu|ukinut|opozvan|zrušen|suprimid|derogad|derogat', re.I)


def heading_names(tgt, text):
    """does a line of text read as a heading or contents entry of provision tgt, and is not marked repealed?"""
    nr = _num_re(tgt)
    if not nr:
        return False
    has_suf = bool(re.search(r'[a-z]$', tgt)) or '-' in tgt
    pats = [
        r'^[ \t>*_]*#{1,6}\s*(?:%s\s*)?[*_]*%s(?![\w])[^\n]*' % (_PRE, nr),                    # a markdown heading
        r'^[ \t>*_]*(?:%s)\s*[*_]*%s(?![\w])(?:[ \t]*[.:\-–—º°*)][^\n]*|[ \t]*$|[ \t]+[^\n]{0,100}$)' % (_PRE, nr),   # 'Article 12.' 'Section 12 Title'
    ]
    pats.append(r'^[ \t>*_]*%s\s*[.\-–—:*)]+[^\n]*' % nr if has_suf else
                r'^[ \t>*_]*%s\s*\.?\s*[A-ZÀ-Ý][^\n]{3,80}\.{3,}\s*\d*\s*$' % nr)               # '12A.*(1)', '112A-(1)'; a contents line with leaders
    for p in pats:
        for m in re.finditer(p, text, re.M | re.I):
            if not _REP.search(m.group(0)[:160]):
                return True
    m = re.search(r'(?:^|[\s.;])%s\s*%s\s*[º°]?\s*:[^\n]{0,60}' % (_PRE, nr), text, re.I)      # an inline heading after a rubric: 'Término Art. 61º:'
    return bool(m and not _REP.search(m.group(0)))


def xref_noise(c, provs, ex):
    kind, tgt = c.get('kind'), c.get('target') or ''
    if kind not in ('absent', 'absent-gap') or not tgt:
        return ''
    m = re.match(r'(\d+)', tgt)
    if m and re.fullmatch(r'\d+[a-z]*', tgt) and int(m.group(1)) in range_cover(provs):
        return 'xref-range-file'
    pid = c.get('provision')
    for q, p in provs.items():
        if q != pid and heading_names(tgt, p['text']):
            return 'xref-toc-heading'
    for t in ex.values():
        if heading_names(tgt, t):
            return 'xref-toc-heading'
    return ''


# ---- entry points used by draftlib.emit and apply_noise2.py ---------------------------------------------------------
_LANG_HELD = {'held-KZ': 'ru', 'held-MC': 'fr'}
_acts = {}
_juris_ready = False


def _lang_of(repo):
    global _juris_ready
    from draftlib import JURIS, add_corpus_juris
    if repo in _LANG_HELD:
        return _LANG_HELD[repo]
    if repo not in JURIS and not _juris_ready:
        try:
            add_corpus_juris(verbose=False)
        except Exception:
            pass
        _juris_ready = True
    return JURIS.get(repo, ('', 'en'))[1]


def _act(repo, path):
    k = (repo, path)
    if k not in _acts:
        if len(_acts) >= 2:
            _acts.clear()
            _extras_cache.clear()
        from draftlib import load_act
        try:
            _acts[k] = load_act(repo, path)[0]
        except Exception:
            _acts[k] = None
    return _acts[k]


def check(rec):
    """rule name or '' for any defs / xref candidate record (loads the act from the cache; the last two acts stay in memory)"""
    det = rec.get('detector')
    if det not in ('defs', 'xref') or not rec.get('repo') or not rec.get('act'):
        return ''
    provs = _act(rec['repo'], rec['act'])
    if not provs:
        return ''
    if det == 'xref' and rec.get('kind') not in ('absent', 'absent-gap'):
        return ''
    if det == 'defs' and rec.get('kind') not in ('defined-unused', 'quoted-undefined'):
        return ''
    ex = extras(rec['repo'], rec['act'], provs)
    if det == 'defs':
        return defs_noise(rec, provs, ex, _lang_of(rec['repo']))
    return xref_noise(rec, provs, ex)


def log_drop(rec, rule):
    try:
        D = os.environ.get('DRAFT_DIR') or _tcs_expand('~/detectors')
        with open(D + '/noise2_dropped.jsonl', 'a', encoding='utf-8') as f:
            f.write(json.dumps({'id': rec.get('id'), 'rule': rule, 'detector': rec.get('detector'), 'repo': rec.get('repo'), 'act': rec.get('act'),
                                'why': rec.get('why')}, ensure_ascii=False) + '\n')
    except Exception:
        pass
