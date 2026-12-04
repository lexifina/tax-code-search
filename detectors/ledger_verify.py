#!/usr/bin/env python3
"""Mechanically verify the quotes of second-checked and senior-audited tax-code records (no model).
For each record in ~/unpublished/results/tax_code_mistakes.jsonl with status "second-checked" or "audited by a senior" (and every DR-* record),
and each evidence item with a quote and an official URL or a held file: fetch the URL with KIT/lawget.sh (our corpora, then the rendered
page), or read the held corpus file, normalise, and check the quote is in the text.
Writes ~/detectors/ledger_verify.jsonl, one line per record:
{"id","status","evidence_checked","quote_found","unreachable","sources","checked_utc"}.
Read only on the registry. Polite: lawget.sh keeps one request every 2 s per host.

conf1 (29 Nov 2026): (1) tolerant matching of exactly the listed folds (see find_quote), (2) a recorded url with a trailing note is cut to
its first token, (3) an evidence `file` is resolved the way it is written in the records: absolute, ~, DETDIR/..., relative to DETDIR, relative
to a corpus repo, 'repo.git HEAD:path' (the held copy under corpus/<repo>/), or a held folder; (4) the country fallback maps a record's
country code to repos with gitlaw/repo_codes.json and to corpus_li/<code>; (5) --ids a,b,c re-checks just those records.

conf2 (30 Nov 2026): (1) a held .pdf is read with pdftotext (-layout and plain, both tried) and a .gz is decompressed, instead of read as bytes;
(2) find_quote adds one more strict fold: the quote and the text compared with every whitespace character removed (a column join, a line
end, a word split across two lines), still a contiguous substring, marked matched=tolerant; (3) when the url cannot be fetched, or the
fetched page lacks the quote, a held copy under ~/unpublished/exchange/law/ counts only if ~/unpublished/exchange/LAW_INDEX.tsv lists that file for the
same official url (scheme, case, trailing slash and fragment ignored): source via "law_index"; (4) a file under $TCS_TMP/opNN is never a
confirming source: it only locates the passage (locate() still returns only DETDIR/corpus files), so confirmation needs the url or law_index.
conf3: a quote also matches by its quoted parts (see parts()): a citation label before the quote
is dropped, and the quote is split at omission marks ("...", "(...)", "[...]"), " | " and " vs "; every part of 25+ non-space
characters must then be verbatim in the text (the same folds, whitespace removed), marked matched=parts.
conf2b: a fetch times out after 25 s; a host that times out or yields nothing once is skipped for the rest of the run (its urls count as unreachable), as is any host in unpublished/calculator/quality/skip_hosts.tsv."""
import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import gzip, hashlib, json, os, re, subprocess, time, unicodedata

LEDGER = _tcs_expand('~/unpublished/results/tax_code_mistakes.jsonl')
D = _tcs_expand('~/detectors')
OUT = os.path.join(D, 'ledger_verify.jsonl'); CACHE = os.path.join(D, 'corpus', 'ledger')
LAWGET = _tcs_expand('~/unpublished/calculator/search/KIT/lawget.sh')
REPO_CODES = _tcs_expand('~/laws/repo_codes.json')
os.makedirs(CACHE, exist_ok=True)


def norm(s):
    s = unicodedata.normalize('NFKC', s).replace('­', '')
    return re.sub(r'\s+', ' ', s).strip().lower()


# Tolerant matching: exactly these differences between a quote and a source text are forgiven, nothing else: curly/straight quotes,
# dash variants, zero-width characters, spacing after the section sign, a hyphen broken at a line end (tried both joined and kept),
# and the NFKC forms (NBSP, OCR ligatures, full-width letters) that norm() already folds. No fuzzy matching: after these folds the
# quote must still be a contiguous substring of the text.
_TR = str.maketrans({'‘': "'", '’': "'", '‚': "'", '‛': "'", '′': "'",
                     '“': '"', '”': '"', '„': '"', '‟': '"', '″': '"',
                     '‐': '-', '‑': '-', '‒': '-', '–': '-', '—': '-', '―': '-', '−': '-',
                     '​': None, '‌': None, '‍': None, '﻿': None})


def fold(s):
    s = unicodedata.normalize('NFKC', s).replace('­', '').translate(_TR)
    s = re.sub('§\\s*', '§ ', s)
    return re.sub(r'\s+', ' ', s).strip().lower()


def dehyph(s, keep=False):
    """join a word broken at a line end: 'employ-<newline>ment' -> 'employment'; keep=True keeps the hyphen ('self-employed')."""
    return re.sub(r'(?<=[^\W\d_])-[ \t]*\r?\n\s*(?=[^\W\d_])', '-' if keep else '', s)


def find_quote(q, t):
    """'strict' (the old rule), 'tolerant' (only after the folds above) or None. Last fold (conf2): every whitespace character removed
    on both sides, so a column join, a line end or a word split over two lines cannot hide a quote; still a contiguous substring."""
    if norm(q) in norm(t):
        return 'strict'
    qs = (fold(q), fold(dehyph(q)), fold(dehyph(q, True))); ts = (fold(t), fold(dehyph(t)), fold(dehyph(t, True)))
    if any(a in b for a in qs for b in ts):
        return 'tolerant'
    sq = re.compile(r'\s+')
    qq = {sq.sub('', a) for a in qs}
    sts = [sq.sub('', b) for b in ts]
    if any(len(a) >= 12 and any(a in b for b in sts) for a in qq):
        return 'tolerant'
    ps = parts(q)                                    # conf3: every quoted part verbatim (label dropped, split at omissions)
    if ps and all(any(sq.sub('', fold(p)) in b for b in sts) for p in ps):
        return 'parts'
    return None


_QCH = '"\'\u201c\u201d\u2018\u2019\u00ab\u00bb\u201e\u201a'
PART_MIN = 25


def parts(q):
    """conf3: the quoted parts of an evidence quote: a leading citation label ("Section 3(a): '...") dropped; split at omission
    marks, ' | ' and ' vs '; outer quote marks stripped; parts under PART_MIN non-space characters ignored. [] when none is long enough."""
    out = []
    for p in re.split(r'\s+\|\s+|\s+vs\.?\s+', (q or '').strip()):
        p = re.sub(r'^[^' + _QCH + r']{2,140}?:\s*(?=[' + _QCH + r'])', '', p.strip())
        for x in re.split(r'\s*(?:[\(\[]\s*(?:\.\.\.|\u2026)\s*[\)\]]|\.\.\.+|\u2026)\s*', p):
            x = x.strip().strip(_QCH + ' ;,').strip()
            if len(re.sub(r'\s', '', x)) >= PART_MIN:
                out.append(x)
    return out


def clean_url(u):
    """a recorded url may carry a trailing note, e.g. 'https://x.gov/ (Chap. 75:02; ...)': keep the first token only."""
    u = (u or '').strip()
    if not re.match(r'https?://', u):
        return ''
    return re.split(r'\s', u)[0]


BULK = re.compile(r'(OPENDATA|Freemium|\.(tar|tgz|gz|zip|7z|bz2)(\?|$))', re.I)


def disk_ok():
    st = os.statvfs('/'); return st.f_bavail * st.f_frsize / 1e9 >= 40    # conf3b (4 Dec 2026): 40 GB floor for a NEW fetch (was 112;
    # the server has had ~50 GB since 1 Dec, so nothing was fetched or even read from the cache); pages are small (BULK guard above)


BLOCKED = _tcs_expand('~/unpublished/calculator/quality/skip_hosts.tsv')
FETCH_TIMEOUT = 25            # conf2b: seconds per fetch (was 120)
_bad_hosts = set(); _blocked = None


def host_of(u):
    m = re.match(r'https?://([^/:?#]+)', u or '', re.I)
    return (m.group(1).lower().split('@')[-1]) if m else ''


def blocked_hosts():
    """hosts of the url column of unpublished/calculator/quality/skip_hosts.tsv: never fetched."""
    global _blocked
    if _blocked is None:
        _blocked = set()
        try:
            for l in open(BLOCKED, encoding='utf-8', errors='replace'):
                c = l.rstrip('\n').split('\t')
                if len(c) >= 3 and host_of(c[2]):
                    _blocked.add(host_of(c[2]))
        except Exception:
            pass
    return _blocked


def fetch(url):
    if BULK.search(url):
        return None
    h = hashlib.sha1(url.encode()).hexdigest()[:16]; out = os.path.join(CACHE, h)
    host = host_of(url)
    cached = any(os.path.exists(q) and os.path.getsize(q) > 200 for q in (out, out + '.txt'))
    if not cached and not disk_ok():                 # conf3b: the disk guard gates only a new fetch, never reading the cache
        return None
    if not cached:
        if host in _bad_hosts or host in blocked_hosts():
            return None                                  # timed out / refused earlier in this run, or listed as blocked: unreachable
        try:
            subprocess.run(['timeout', str(FETCH_TIMEOUT), 'bash', LAWGET, url, out], capture_output=True, text=True, timeout=FETCH_TIMEOUT + 10)
        except Exception:
            pass
        if not any(os.path.exists(q) and os.path.getsize(q) > 200 for q in (out, out + '.txt')):
            _bad_hosts.add(host)                         # one miss makes the host unreachable for the rest of this run
    for p in (out, out + '.txt'):
        if os.path.exists(p) and os.path.getsize(p) > 200:
            try:
                return open(p, encoding='utf-8', errors='replace').read()
            except Exception:
                return None
    return None


CORPUS = os.path.join(D, 'corpus')
CORPUS_LI = os.path.join(D, 'corpus_li')
_ctext = {}
_idx = None
_codes = None
EXTS = ('.md', '.txt', '.xml', '.html')


_htext = {}


def read(p):
    """text of a held file. A .pdf is two texts joined by a form feed (pdftotext -layout, then plain), a .gz its decompressed
    text; anything else as before."""
    if p in _htext:
        return _htext[p]
    t = None
    try:
        lp = p.lower()
        if lp.endswith('.pdf'):
            parts = []
            for args in (['-layout'], []):
                r = subprocess.run(['timeout', '90', 'pdftotext'] + args + [p, '-'], capture_output=True)
                if r.returncode == 0 and r.stdout.strip():
                    parts.append(r.stdout.decode('utf-8', errors='replace'))
            t = '\n\f\n'.join(parts) if parts else None
        elif lp.endswith('.gz'):
            with gzip.open(p, 'rb') as g:
                t = g.read(200 * 1024 * 1024).decode('utf-8', errors='replace')
        else:
            t = open(p, encoding='utf-8', errors='replace').read()
    except Exception:
        t = None
    if t is not None and len(_htext) < 40:
        _htext[p] = t
    return t


def repo_codes():
    global _codes
    if _codes is None:
        try:
            _codes = json.load(open(REPO_CODES))
        except Exception:
            _codes = {}
    return _codes


def corpus_dirs(countries):
    """held corpus folders for a record's country codes/names: corpus/<repo> (repo_codes.json code match, or the old slug rule)
    and corpus_li/<code>."""
    out = []
    if not os.path.isdir(CORPUS):
        return out
    repos = [r for r in os.listdir(CORPUS) if r != 'ledger']
    codes = repo_codes()
    for c in countries or []:
        code = str(c).strip().upper()
        slug = re.sub(r'[^a-z]+', '-', str(c).lower()).strip('-')
        for r in repos:
            v = codes.get(r)
            vc = str(v[0]).upper() if v and v[0] else None
            if (vc and (vc == code or (v[1] == 'state' and 'US-' + vc == code))) or r == slug + '-law' or r.startswith(slug + '-'):
                out.append(os.path.join(CORPUS, r))
        if os.path.isdir(os.path.join(CORPUS_LI, code)):
            out.append(os.path.join(CORPUS_LI, code))
    return list(dict.fromkeys(out))


def corpus_files(countries):
    """(path, fold()ed text) of every held tax-act file for a record's countries."""
    out = []
    for base in corpus_dirs(countries):
        if base not in _ctext:
            files = []
            for root, _, fns in os.walk(base):
                if '/.git' in root:
                    continue
                for fn in fns:
                    if fn.endswith(EXTS):
                        p = os.path.join(root, fn)
                        t = read(p)
                        if t is not None:
                            files.append((p, fold(t)))
            _ctext[base] = files
        out.extend(_ctext[base])
    return out


def index():
    """basename -> held paths under corpus/ and corpus_li/ (built once, lazily)."""
    global _idx
    if _idx is None:
        _idx = {}
        for base in (CORPUS, CORPUS_LI):
            for root, _, fns in os.walk(base):
                if '/.git' in root or root.startswith(os.path.join(CORPUS, 'ledger')):
                    continue
                for fn in fns:
                    _idx.setdefault(fn, []).append(os.path.join(root, fn))
    return _idx


def held_files(p):
    """p itself when a held file, or the held files under it when a folder."""
    if os.path.isfile(p):
        return [p]
    if os.path.isdir(p):
        return sorted(os.path.join(r, f) for r, _, fs in os.walk(p) for f in fs if f.endswith(EXTS))[:3000]
    return []


def locate(f):
    """held corpus files an evidence `file` names, as written in the records. Only paths under DETDIR/corpus* are returned."""
    f = (f or '').strip()
    if not f:
        return []
    home = TCS_ROOT
    m = re.match(r'(?:.*/)?([^/\s]+?)(?:\.git)?\s+HEAD:(\S+)', f)       # '~/laws/git/france-law.git HEAD:codes/x/224.md (note)'
    if m:
        f = os.path.join('corpus', m.group(1), m.group(2))
    f = re.split(r'\s+\(', f)[0].strip()
    f = re.sub(r':\d+$', '', f)
    if f.startswith('~'):
        f = home + f[1:]
    cands = []
    if f.startswith('/'):
        cands = held_files(f)
    else:
        if f.startswith('DETDIR/'):
            cands = held_files(os.path.join(os.path.dirname(D), f))
        if not cands:
            cands = held_files(os.path.join(D, f))
        if not cands and not f.endswith('/'):
            suf = '/' + f
            cands = [p for p in index().get(os.path.basename(f), []) if p.endswith(suf)]
    return [p for p in cands if p.startswith(CORPUS)]


_prov = {}


def prov_url(p):
    """official URL of a corpus/<repo> file from PROVENANCE.tsv ('' when none): the registry's rule for counting a corpus-route quote."""
    x = p.replace(CORPUS + '/', '', 1) if p.startswith(CORPUS + '/') else ''
    repo, _, path = x.partition('/')
    if not repo:
        return ''
    if repo not in _prov:
        _prov[repo] = {}
        pp = os.path.join(CORPUS, repo, 'PROVENANCE.tsv')
        if os.path.exists(pp):
            import csv
            csv.field_size_limit(10 ** 8)
            for row in csv.reader(open(pp, encoding='utf-8', errors='replace'), delimiter='\t', quoting=csv.QUOTE_NONE):
                if len(row) >= 3 and row[0].strip() and row[0].strip().lower() != 'path':
                    _prov[repo][row[0].strip()] = row[2].strip()
    m = _prov[repo]
    u = m.get(path) or next((v for k, v in m.items() if k.endswith('/' + path) or path.endswith('/' + k)), '')
    return u if re.match(r'https?://', u or '') else ''


LAW_INDEX = _tcs_expand('~/unpublished/exchange/LAW_INDEX.tsv')
LAW_ROOT = _tcs_expand('~/unpublished/exchange/law') + '/'
_li = None


def url_key(u):
    u = re.sub(r'^https?://', '', (u or '').strip(), flags=re.I).split('#')[0]
    return u.lower().rstrip('/')


def law_index_files(url):
    """held copies under ~/unpublished/exchange/law/ that LAW_INDEX.tsv lists for exactly this official url (no other route to a copy)."""
    global _li
    if _li is None:
        _li = {}
        try:
            for l in open(LAW_INDEX, encoding='utf-8', errors='replace'):
                if l.startswith('#') or '\t' not in l:
                    continue
                a, b = l.rstrip('\n').split('\t')[:2]
                b = _tcs_expand(b.strip())
                if b.startswith(LAW_ROOT) and os.path.isfile(b):
                    _li.setdefault(url_key(a), []).append(b)
        except Exception:
            pass
    return _li.get(url_key(url), [])


def check_evidence(e, countries, fetch_ok=True):
    """-> (found, via, corpus_file, how_matched, reachable). via is 'url' or 'corpus'."""
    q = e['quote']
    url = clean_url(e.get('url'))
    t = fetch(url) if (url and fetch_ok) else None
    if t is not None:
        k = find_quote(q, t)
        if k:
            return True, 'url', None, k, True
    if url:                                          # conf2: the official url's held copy listed in LAW_INDEX (url unreachable or extracted differently)
        for lf in law_index_files(url):
            tx = read(lf)
            k = find_quote(q, tx) if tx is not None else None
            if k:
                return True, 'law_index', lf.replace(TCS_ROOT, '~'), k, True
    cands = locate(e.get('file'))
    cands.sort(key=lambda p: not prov_url(p))            # a file whose PROVENANCE row names an official URL first
    read_any = False
    for lf in cands:
        tx = read(lf)
        read_any = read_any or tx is not None
        k = find_quote(q, tx) if tx is not None else None
        if k:
            return True, 'corpus', lf.replace(TCS_ROOT, '~'), k, True
    fq = fold(q)
    hits = [p for p, t2 in corpus_files(countries) if fq in t2]
    if hits:
        hits.sort(key=lambda p: not prov_url(p))
        return True, 'corpus', hits[0].replace(TCS_ROOT, '~'), 'tolerant' if norm(q) not in norm(read(hits[0]) or '') else 'strict', True
    return False, 'url', None, None, t is not None or read_any


def main():
    import sys
    redo = '--redo-misses' in sys.argv
    ids = None
    if '--ids' in sys.argv:
        ids = set(sys.argv[sys.argv.index('--ids') + 1].split(','))
    done = set(); last = {}
    if os.path.exists(OUT):
        for l in open(OUT):
            try:
                d = json.loads(l); last[d['id']] = d
            except Exception: pass
    for i, d in last.items():
        full = d.get('evidence_checked') and d.get('quote_found') == d.get('evidence_checked') and not d.get('unreachable')
        if full or not redo:
            done.add(i)
    recs = []
    for l in open(LEDGER, encoding='utf-8'):
        try: recs.append(json.loads(l))
        except Exception: continue
    recs.sort(key=lambda r: (last.get(r.get('id')) or {}).get('checked_utc') or '')   # conf3c: never checked first, then oldest check
    for r in recs:
        if ids is not None:
            if r.get('id') not in ids:
                continue
        elif (r.get('status') not in ('second-checked', 'audited by a senior') and not str(r.get('id', '')).startswith('DR-')) or r.get('id') in done:
            continue
        ev = [e for e in (r.get('evidence') or []) if isinstance(e, dict) and e.get('quote') and (e.get('url') or e.get('file'))]
        found = unreach = 0; src = []
        for e in ev:
            ok, how, cf, kind, reach = check_evidence(e, r.get('countries'))
            if not ok and not reach:
                unreach += 1; continue
            found += ok
            s = {'url': clean_url(e.get('url'))[:200], 'found': ok, 'via': how, 'corpus_file': cf}
            if ok and kind in ('tolerant', 'parts'):
                s['matched'] = kind
            src.append(s)
        rec = {'id': r.get('id'), 'status': r.get('status'), 'evidence_checked': len(ev), 'quote_found': found,
               'unreachable': unreach, 'sources': src, 'checked_utc': time.strftime('%Y-%m-%dT%H:%MZ', time.gmtime())}
        with open(OUT, 'a', encoding='utf-8') as f:
            f.write(json.dumps(rec, ensure_ascii=False) + '\n')


if __name__ == '__main__':
    main()
