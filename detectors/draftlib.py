"""draftlib: shared helpers for the DETDIR pipeline (read-only on corpora; writes only under DETDIR/).
Corpus = the lexifina <country>-law bare repos in ~/laws/git (blobless clones: GIT_NO_LAZY_FETCH=1, a missing blob
is counted, never fetched). Only read-only git plumbing (ls-tree, cat-file, log) is used."""
import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import os, sys, re, json, gzip, hashlib, subprocess
sys.dont_write_bytecode = True
HOME = TCS_ROOT
DETDIR = os.environ.get('DRAFT_DIR', HOME + '/detectors')
GITLAW = HOME + '/laws'
CAND = DETDIR + '/candidates'
CACHE = DETDIR + '/cache'
PATTERNS = DETDIR + '/patterns'


def lower_priority():
    try:
        os.nice(15)
    except Exception:
        pass


def cid(*parts):
    return hashlib.sha1('|'.join(str(p) for p in parts).encode()).hexdigest()[:12]


def git(repo, *args, inp=None, timeout=90):
    if repo.startswith(('corpus:', 'corpus_li:')):
        return b''      # the corpus holds the current text only (depth-1 clone): no history
    env = dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0', GIT_ALLOW_PROTOCOL='none')  # second guard: with no transport allowed, a missing blob can never be fetched
    try:
        p = subprocess.run(['git', '-c', 'gc.auto=0', '-c', 'maintenance.auto=false', '-c', 'fetch.negotiationAlgorithm=noop', '--git-dir=%s/git/%s.git' % (GITLAW, repo)] + list(args), input=inp, capture_output=True,
                           timeout=timeout, env=env)
    except subprocess.TimeoutExpired:      # 2 Dec 2026: one slow history query must not stop a whole detector run
        sys.stderr.write('GIT TIMEOUT %s %s\n' % (repo, ' '.join(str(a) for a in args)[:200])); return b''
    return p.stdout


def inventory():
    return json.load(open(GITLAW + '/INVENTORY.json'))


# --- provision ids -----------------------------------------------------------------------------------------
_PREFIX = re.compile(r'^(pykala|paragraf|madde|art[ií]culo|artigo|artikel|clanak|clanok|clan(?![a-z])|article|section|paragraph|par(?![a-z])|art(?![a-z])|sec(?![a-z])|zuil|schedule|sch(?![a-z])|a(?=\d)|s(?=[-_]?\d))[-_ ]?', re.I)


def norm_tokens(tokens):
    out = ''
    for t in tokens:
        if t.isdigit():
            out += ('-' if out else '') + str(int(t))
        else:
            out += t.lower()
    return out


def prov_id(filename):
    stem = os.path.basename(filename)
    stem = re.sub(r'\.(md|txt)$', '', stem)
    if stem.lower() in ('readme', 'index'):
        return None
    s = _PREFIX.sub('', stem, count=1)
    toks = re.findall(r'\d+|[a-zA-Z]+', s)
    if not toks or not any(t.isdigit() for t in toks):
        return None
    return norm_tokens(toks)


def norm_ref(num, suf=''):
    suf = (suf or '').lower().strip()
    if suf.isdigit():
        return '%d-%d' % (int(num), int(suf))
    return str(int(num)) + re.sub(r'[^a-z]', '', suf)


# --- acts and their provisions -------------------------------------------------------------------------------
def slug(s):
    return re.sub(r'[^a-zA-Z0-9]+', '_', s).strip('_')[:80]


TAGS = ('INC', 'VAT', 'GEN', 'WEALTH', 'SALES', 'EXC', 'CUST', 'INH', 'PAY', 'TRANS', 'PROP')


def tax_acts(repo, tags=TAGS):
    for r in inventory():
        if r['repo'] == repo:
            return [a for a in r['tax_acts_list'] if set(a.get('tags') or []) & set(tags)]
    return []


def load_act(repo, path, maxbytes=1000000, use_cache=True):
    """-> (dict prov_id -> {id,file,text,blob}, stats{n_files,n_missing,head_date}). Absent blobs are counted, not fetched."""
    cf0 = '%s/%s__%s.jsonl.gz' % (CACHE, repo, slug(path))
    cf = '%s/%s__%s.m1M.jsonl.gz' % (CACHE, repo, slug(path))     # trunc1 (29 Nov 2026): caches written at the old 40,000 cap hold cut text; new caches (1,000,000 cap) go to *.m1M.jsonl.gz
    for cfx, old_cap in ((cf, False), (cf0, True)):
        if use_cache and os.path.exists(cfx):
            provs = {}
            st = {}
            for l in gzip.open(cfx, 'rt', encoding='utf-8'):
                o = json.loads(l)
                if o.get('_stats'):
                    st = o['_stats']
                else:
                    provs[o['id']] = o
            if old_cap and any(len(o.get('text', '').encode('utf-8', 'replace')) >= 39000 for o in provs.values()):
                continue      # an old cache with a provision cut at 40,000: read the act again
            return provs, st
    if repo.startswith(('corpus:', 'corpus_li:')):
        return load_corpus_act(repo, path)
    out = git(repo, 'ls-tree', '-r', 'HEAD', '--', path).decode('utf-8', 'replace').splitlines()
    files = []
    for l in out:
        meta, _, fn = l.partition('\t')
        m = meta.split()
        if len(m) == 3 and m[1] == 'blob' and fn.endswith('.md') and prov_id(fn):
            files.append((m[2], fn))
    inp = ''.join(b + '\n' for b, _ in files).encode()
    chk = git(repo, 'cat-file', '--batch-check', inp=inp, timeout=170).decode().splitlines() if files else []
    have = [(b, fn) for (b, fn), l in zip(files, chk) if ' blob ' in l]
    miss = len(files) - len(have)
    nall = len(files)
    files = have
    inp = ''.join(b + '\n' for b, _ in files).encode()
    raw = git(repo, 'cat-file', '--batch', inp=inp, timeout=170) if files else b''
    provs = {}
    pos = 0
    for b, fn in files:
        nl = raw.index(b'\n', pos)
        hdr = raw[pos:nl].decode()
        pos = nl + 1
        size = int(hdr.split()[2])
        body = raw[pos:pos + size]
        pos += size + 1
        pid = prov_id(fn)
        provs[pid] = {'id': pid, 'file': fn, 'blob': b, 'text': body[:maxbytes].decode('utf-8', 'replace')}
    d = git(repo, 'log', '-1', '--format=%ad', '--date=short', '--', path).decode().strip()
    st = {'n_files': nall, 'n_missing': miss, 'head_date': d, 'repo': repo, 'path': path}
    if use_cache:
        os.makedirs(CACHE, exist_ok=True)
        with gzip.open(cf, 'wt', encoding='utf-8') as f:
            f.write(json.dumps({'_stats': st}) + '\n')
            for o in provs.values():
                f.write(json.dumps(o, ensure_ascii=False) + '\n')
    return provs, st


def find_prov(provs, key, file=None):
    """the provision dict of a candidate whose provision id was made by an older prov_id (TT 's-142' for '142'): by id, by file name, by normalised id (fix1)"""
    if file:
        for p in provs.values():
            if p.get('file') == file:
                return p      # cov3: ids of some acts are re-read from headings; the file is the stable handle
    if key in provs:
        return provs[key]
    k = prov_id(key) or ''
    if k in provs:
        return provs[k]
    raise KeyError(key)


def deleted_files(repo, path):
    """{prov_id: (date, subject, hash)} for files deleted under path (latest deletion first)."""
    out = git(repo, 'log', '--diff-filter=D', '--name-only', '--format=@@%h|%ad|%s', '--date=short', '--', path,
              timeout=120).decode('utf-8', 'replace')
    res = {}
    cur = None
    for l in out.splitlines():
        if l.startswith('@@'):
            cur = l[2:].split('|', 2)
        elif l.strip() and cur:
            pid = prov_id(l.strip())
            if pid and pid not in res:
                res[pid] = (cur[1], cur[2][:160], cur[0])
    return res


# --- candidates ---------------------------------------------------------------------------------------------
def open_out(detector):
    os.makedirs(CAND, exist_ok=True)
    return open('%s/%s.jsonl' % (CAND, detector), 'w', encoding='utf-8')


def emit(f, **rec):
    rec.setdefault('id', cid(rec.get('detector'), rec.get('jurisdiction'), rec.get('act'), rec.get('provision'),
                             rec.get('why'), rec.get('evidence_span', '')[:80]))
    if rec.get('detector') in ('defs', 'xref') and os.environ.get('DRAFT_NOISE2', '1') != '0':
        # fix2 (29 Nov 2026): the mechanical noise filters of detectors/noise2.py run on every defs / xref row before it is written
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import noise2
            rule = noise2.check(rec)
        except Exception:
            rule = ''
        if rule:
            noise2.log_drop(rec, rule)
            return
    f.write(json.dumps(rec, ensure_ascii=False) + '\n')


def load_patterns(lang):
    return json.load(open('%s/%s.json' % (PATTERNS, lang)))


def read_cands(detector=None):
    import glob
    fs = ([CAND + '/%s.jsonl' % detector] + sorted(glob.glob(CAND + '/%s_*.jsonl' % detector))) if detector else sorted(glob.glob(CAND + '/*.jsonl'))
    for fn in fs:
        if os.path.exists(fn):
            for l in open(fn, encoding='utf-8'):
                if l.strip():
                    o = json.loads(l)
                    o.setdefault('id', cid(o.get('detector'), o.get('jurisdiction'), o.get('act'), o.get('provision'), o.get('why')))
                    yield o


# repo -> (jurisdiction code, language pattern file)
JURIS = {
    'finland-law': ('FI', 'fi'), 'croatia-law': ('HR', 'hr'), 'denmark-law': ('DK', 'da'), 'france-law': ('FR', 'fr'),
    'argentina-law': ('AR', 'es'), 'chile-law': ('CL', 'es'), 'spain-law': ('ES', 'es'), 'portugal-law': ('PT', 'pt'),
    'montenegro-law': ('ME', 'hr'), 'north-macedonia-law': ('MK', 'mk'), 'belize-law': ('BZ', 'en'),
    'fiji-law': ('FJ', 'en'), 'malta-law': ('MT', 'en'), 'nauru-law': ('NR', 'en'), 'new-zealand-law': ('NZ', 'en'),
    'india-law': ('IN', 'en'), 'philippines-law': ('PH', 'en'), 'south-africa-law': ('ZA', 'en'), 'tuvalu-law': ('TV', 'en'),
    'singapore-law': ('SG', 'en'), 'rwanda-law': ('RW', 'en'), 'trinidad-and-tobago-law': ('TT', 'en'), 'bermuda-law': ('BM', 'en'),
    'cook-islands-law': ('CK', 'en'), 'united-states-law': ('US', 'en'), 'united-states-california-law': ('US-CA', 'en'),
    'united-states-utah-law': ('US-UT', 'en'), 'costa-rica-law': ('CR', 'es'), 'peru-law': ('PE', 'es'), 'ecuador-law': ('EC', 'es'),
    'mexico-law': ('MX', 'es'), 'nicaragua-law': ('NI', 'es'), 'dominican-republic-law': ('DO', 'es'),
}


def acts_for(repo, maxacts=10, minprov=15, budget_s=240):
    if repo.startswith('corpus:'):
        m = json.load(open('%s/corpus/%s/META.json' % (DETDIR, repo[7:])))
        own = set()      # 2 Dec 2026: acts the history clone of the same repository already reads
        cf = '%s/_acts_%s.json' % (CACHE, repo[7:])
        if repo[7:] in JURIS and os.path.exists(cf):
            try: own = {x[0] for x in json.load(open(cf))}
            except Exception: own = set()
        return [(a['path'], a['title'], a['files']) for a in sorted(m['acts'], key=lambda a: -a['files']) if a['files'] >= int(rule('min_files')) and a['path'] not in own and not re.search(r'(^|/)(jurisprudencia|jurisprudence|case-law|caselaw|judgments|court-decisions)/', a['path'], re.I)][:maxacts]
    return _acts_for(repo, maxacts, minprov, budget_s)


def _acts_for(repo, maxacts=10, minprov=15, budget_s=240):
    """tax acts of a repo whose blobs the repo actually holds (>= 95 % readable), largest first: (path, title, n_files).
    The list is cached in cache/_acts_<repo>.json (delete it to rebuild)."""
    import time
    cf = '%s/_acts_%s.json' % (CACHE, repo)
    if os.path.exists(cf):
        res = [tuple(x) for x in json.load(open(cf))]
        return res[:maxacts]
    t0 = time.time()
    res = []
    for a in tax_acts(repo):
        if time.time() - t0 > budget_s:
            break
        out = git(repo, 'ls-tree', '-r', 'HEAD', '--', a['path']).decode('utf-8', 'replace').splitlines()
        blobs = []
        for l in out:
            meta, _, fn = l.partition('\t')
            m = meta.split()
            if len(m) == 3 and m[1] == 'blob' and fn.endswith('.md') and prov_id(fn):
                blobs.append(m[2])
        if len(blobs) < minprov:
            continue
        inp_ = ''.join(b + '\n' for b in blobs[:60]).encode()
        chk = min(60, len(blobs)) - git(repo, 'cat-file', '--batch-check', inp=inp_).decode().count(' blob ')
        if chk > 0.05 * min(60, len(blobs)):
            continue
        res.append((a['path'], (a.get('title') or '')[:90], len(blobs)))
    res.sort(key=lambda x: -x[2])
    os.makedirs(CACHE, exist_ok=True)
    json.dump(res[:40], open(cf, 'w'))
    return res[:maxacts]


def blob_text(repo, oid, maxbytes=1000000):
    """text of a blob if the repo holds it, else None (never fetched)."""
    if not oid or set(oid) == {'0'}:
        return ''
    chk = git(repo, 'cat-file', '--batch-check', inp=(oid + '\n').encode()).decode()
    if 'missing' in chk or not chk.strip():
        return None
    return git(repo, 'cat-file', 'blob', oid)[:maxbytes].decode('utf-8', 'replace')

# ---- corpus mode (appended to draftlib.py): current text of the tax acts fetched by fetch_corpus.py into DETDIR/corpus/<repo>/ ----
CORPUS = DETDIR + '/corpus'


def is_corpus(repo):
    return repo.startswith('corpus:')


def corpus_root(repo):
    """directory of a corpus repo name: 'corpus_li:<cc>' -> corpus_li/<cc>; 'corpus:<x>' -> corpus/<x>, else corpus_found/<x> (fix1, 29 Nov 2026)"""
    if repo.startswith('corpus_li:'):
        return '%s/corpus_li/%s' % (DETDIR, repo[10:])
    d = '%s/%s' % (CORPUS, repo[7:])
    if not os.path.isdir(d) and os.path.isdir('%s/corpus_found/%s' % (DETDIR, repo[7:])):
        return '%s/corpus_found/%s' % (DETDIR, repo[7:])
    return d


def load_corpus_act(repo, path, maxbytes=1000000):
    root = corpus_root(repo)
    base = '%s/%s' % (root, path)
    meta = json.load(open('%s/META.json' % root))
    provs = {}
    n = 0
    if os.path.isdir(base) and not any(f.endswith('.md') for f in os.listdir(base)):
        # acts nested in year folders (nepal-law/<act>/<year>/<n>/sec-001.md): read the latest version folder (cov1, 29 Nov 2026)
        cand = sorted(dp for dp, dn, fns in os.walk(base) if any(f.endswith('.md') and f.lower() != 'readme.md' for f in fns))
        if cand:
            base = cand[-1]
    for fn in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        if not fn.endswith('.md'):
            continue
        pid = prov_id(fn)
        if not pid:
            continue
        n += 1
        with open(os.path.join(base, fn), encoding='utf-8', errors='replace') as fh:
            provs.setdefault(pid, {'id': pid, 'file': fn, 'blob': '', 'text': fh.read(maxbytes)})
    # draft4: Swedish layout kap-<N>/<section>.md -> id '<N>-<section>'
    for sd in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        mk = re.match(r'^kap-(\d+)([a-z]?)$', sd)
        if not mk or not os.path.isdir(os.path.join(base, sd)):
            continue
        for fn in sorted(os.listdir(os.path.join(base, sd))):
            mf = re.match(r'^(\d+)([a-z]?)\.md$', fn)
            if not mf:
                continue
            pid = '%d%s-%d%s' % (int(mk.group(1)), mk.group(2), int(mf.group(1)), mf.group(2))
            n += 1
            with open(os.path.join(base, sd, fn), encoding='utf-8', errors='replace') as fh:
                provs.setdefault(pid, {'id': pid, 'file': sd + '/' + fn, 'blob': '', 'text': fh.read(maxbytes)})
    # 3 Dec 2026 (coverage push, switch DRAFT_SPLIT_WHOLE=1): a law held as ONE whole-text file (text.md, texto.md, tekst.md ...)
    # has no provision files; split that file at its article markers (li_convert.split_provisions: 5+ markers of one style)
    if n == 0 and rule_on('split_whole_files') and os.path.isdir(base):
        whole = [f for f in os.listdir(base) if f.endswith('.md') and f.lower() != 'readme.md' and not prov_id(f)]
        if whole:
            fn = max(whole, key=lambda f: os.path.getsize(os.path.join(base, f)))
            try:
                sys.path.insert(0, DETDIR + '/coverage')
                import li_convert as _lc
                with open(os.path.join(base, fn), encoding='utf-8', errors='replace') as fh:
                    t = re.sub(r'(?m)^[ \t]+', '', fh.read(3000000))
                _style, _ps = _lc.split_provisions(t)
            except Exception:
                _ps = []
            for pid, body in _ps:
                provs.setdefault(pid, {'id': pid, 'file': 'art-%s.md' % pid, 'blob': '', 'text': '# %s\n%s' % (pid, body[:maxbytes])})
            if not _ps:      # 3 Dec 2026: no article markers (policy rules, short decisions): the whole text is one provision
                with open(os.path.join(base, fn), encoding='utf-8', errors='replace') as fh:
                    provs['1'] = {'id': '1', 'file': 'art-1.md', 'blob': '', 'text': '# 1\n' + fh.read(maxbytes)}
            n = len(provs)
    # 3 Dec 2026: UK/US layouts README.md + section/ (+ schedule/): provisions in a section|article|paragraph subfolder
    if n == 0 and rule_on('split_whole_files') and os.path.isdir(base):
        for sd in sorted(os.listdir(base)):
            if not re.fullmatch(r'(sections?|articles?|art|paragraphs?|regulations?|rules?|clauses?)', sd, re.I) or not os.path.isdir(os.path.join(base, sd)):
                continue
            for fn in sorted(os.listdir(os.path.join(base, sd))):
                pid = prov_id(fn) if fn.endswith('.md') else None
                if not pid and fn.endswith('.md') and re.match(r'^\d+[a-z]{0,2}\.md$', fn): pid = fn[:-3]
                if not pid:
                    continue
                with open(os.path.join(base, sd, fn), encoding='utf-8', errors='replace') as fh:
                    provs.setdefault(pid, {'id': pid, 'file': 'art-%s.md' % pid, 'blob': '', 'text': fh.read(maxbytes)})
            n = len(provs)
    try:
        lang = open(root + '/LANG').read().strip()
    except OSError:
        lang = ''
    if lang != 'en':
        provs = heading_remap(provs)
    st = {'n_files': n, 'n_missing': 0, 'head_date': meta.get('fetched') or '', 'repo': repo, 'path': path}
    return provs, st


STOP = {
    'en': 'the of and to in shall any is be by for or that this with as which person',
    'es': 'el la los las de del que en por para con se un una es al como sus lo',
    'fr': 'le la les des du de et en un une est pour par sur au aux que qui ou',
    'pt': 'o a os as do da dos das de e em um uma que para por com se ao ou',
    'de': 'der die das und den des dem von zu mit ist im ein eine nicht auf werden oder',
    'it': 'il lo la gli le di del della dei che e in un una per con si non sono',
    'nl': 'de het een van en in op te dat is voor met niet zijn wordt of door',
    'ro': 'si de la in al pentru care cu din sau este se nu un o prin sunt',
    'pl': 'i w na z do nie sie jest o ktory oraz przez dla za lub od po',
    'cs': 'a v se na je pro do nebo ktery podle ze jako ve jsou ma po',
    'sk': 'a v sa na je pre do alebo ktory podla ze ako vo su ma po',
    'hu': 'a az es hogy nem is egy meg ki vagy kell vel ra',
    'hr': 'i u je se za na od koji ili da su iz sa kao koja koje biti ovog',
    'sv': 'och i att det som en av for till ar med pa inte om den ett',
    'da': 'og i at det som en af for til er med paa ikke om den et',
    'no': 'og i at det som en av for til er med paa ikke om den et skal',
    'fi': 'ja on ei se että tai joka tämän sekä jos kun mukaan sitä myös',
    'ru': 'и в не на что с по для или из от как к о при его',
    'tr': 've bir bu ile için olan da de olarak veya',
    'el': 'και το της του να στο που με από ή',
    'bg': 'и на в за се от е по с да или',
    'lt': 'ir yra kad is su ne apie del arba tai',
    'lv': 'un ir ka ar par no uz vai nav kas',
    'et': 'ja on et ei see kui või mis tuleb',
    'id': 'yang dan di dengan untuk atau dari dalam pada adalah tidak',
    'sq': 'dhe e të në për me nga një që ose',
}
STOPS = {k: set(v.split()) for k, v in STOP.items()}


def detect_lang(texts):
    import collections
    c = collections.Counter()
    w = 0
    for t in texts:
        for tok in re.findall(r"[^\W\d_]+", t.lower())[:400]:
            w += 1
            for k, sset in STOPS.items():
                if tok in sset:
                    c[k] += 1
    if not w or not c:
        return None
    k, v = c.most_common(1)[0]
    return k if v > 0.03 * w else None


def corpus_juris():
    """'corpus:<repo>' -> (jurisdiction code, language) for each fetched repo with acts; the language is detected from the texts
    (cached in corpus/<repo>/LANG)."""
    res = {}
    if not os.path.isdir(CORPUS):
        return res
    for repo in sorted(os.listdir(CORPUS)):
        mf = '%s/%s/META.json' % (CORPUS, repo)
        if not os.path.exists(mf):
            continue
        m = json.load(open(mf))
        if not m.get('acts'):
            continue
        cf = '%s/%s/LANG' % (CORPUS, repo)
        lang = open(cf).read().strip() if os.path.exists(cf) else None
        if lang is None:
            texts = []
            for a in m['acts'][:3]:
                d = '%s/%s/%s' % (CORPUS, repo, a['path'])
                for fn in (sorted(os.listdir(d))[:12] if os.path.isdir(d) else []):
                    if fn.endswith('.md'):
                        with open(os.path.join(d, fn), encoding='utf-8', errors='replace') as fh:
                            texts.append(fh.read(1500))
            lang = detect_lang(texts) or 'unk'
            try:
                open(cf, 'w').write(lang)
            except OSError:
                pass
        res['corpus:' + repo] = (m.get('code') or repo, lang)
    return res


def add_corpus_juris(verbose=True):
    """adds 'corpus:<repo>' to JURIS for fetched repos whose language has a patterns file; repos JURIS already reads (blobs held, acts found in
    cache/_acts_<repo>.json) are left to that reading. -> {language: number of repos skipped for want of a pattern file}"""
    import collections
    miss = collections.Counter()
    for k, (cc, lang) in corpus_juris().items():
        base = k[7:]
        cf = '%s/_acts_%s.json' % (CACHE, base)
        # 2 Dec 2026: no longer skipped when the history clone has a list; acts_for() leaves that list's acts to the clone
        if os.path.exists('%s/%s.json' % (PATTERNS, lang)):
            JURIS[k] = (cc, lang)
        else:
            miss[lang] += 1
    if verbose and miss:
        print('corpus repos without a pattern file, by language:', dict(miss.most_common()), file=sys.stderr)
    return miss


# ---- cov3 (29 Nov 2026): provisions whose file name is not the article number (norm-5 = section 1, a1-10 = article 18, naredba-art-001, kreu-1, ek-madde-1, 1dup-2) take the id of their heading ----
_HEADWORD = r'(?:§|Art(?:icle|ículo|iculo|ikel|igo|\.)?|Čl(?:anak|ánok|\.)?|Clanak|Članak|Статья|Статті|Чл\.|Член|Pasal|Ek\s+Madde|Madde|Neni|Հոդված|Artykuł|Článek|Cikk|Straipsnis|Pants)'
_HEAD_RE = re.compile(r'^[#*_\s]*(?P<w>' + _HEADWORD + r')\s*\.?\s*(?P<pre>[LRD]\s?\.?\s?(?=\d))?(?P<n>\d+(?:[.\-–]\d+)*)(?:(?:[º°]|o\.?)?[-–]?(?P<s>[A-Za-z]{1,3})(?![A-Za-z0-9]))?(?:[ ]+(?P<w2>bis|ter|qu[aá]ter|quinquies|sexies|septies|octies|nonies|decies)\b)?', re.I)
_PLAIN_ID = re.compile(r'^\d+[a-z]{0,2}(-\d+[a-z]{0,2})*$')


def heading_id(text):
    """id of the provision named by the first heading line of a text ('§ 4a' -> 4a, 'Artikel 3.114' -> 3-114, 'Ek Madde 1' -> ek1), else None"""
    for line in text.split('\n')[:6]:
        m = _HEAD_RE.match(line.strip())
        if m:
            toks = re.findall(r'\d+', m.group('n'))
            sfx = (m.group('s') or '').lower()
            if sfx in ('o', 'er', 'e', 'ere', 'eme', 'ª'):
                sfx = ''
            i = norm_tokens(toks) + sfx + (m.group('w2') or '').lower().replace('á', 'a')
            if m.group('pre'):
                i = m.group('pre')[0].lower() + i.replace('-', '-')      # French code numbering L56, R74-3, D16-1 (cov3)
            return ('ek' + i) if re.match(r'ek', m.group('w'), re.I) else i
    return None


def heading_remap(provs):
    """re-keys a provision dict by heading ids when the file-name ids are not article numbers: >= 30 % of ids hold a hyphen or are not plain numbers,
    and >= 50 % of the provisions have a heading id. Duplicate files ('dup') and files without any id (chapter headings) are dropped. Otherwise unchanged."""
    if len(provs) < 3:
        return provs
    bad = sum((not _PLAIN_ID.match(i)) or '-' in i for i in provs)
    if bad < 0.3 * len(provs):
        return provs
    hid = {k: heading_id(p['text']) for k, p in provs.items()}
    if sum(1 for v in hid.values() if v) < 0.5 * len(provs):
        return provs
    out = {}
    coll = 0
    for k, p in provs.items():
        if re.search(r'dup\d*\b|dup-\d', p['file'], re.I) and not hid[k]:
            continue
        i = hid[k] or (k if _PLAIN_ID.match(k) else None)
        if not i:
            continue
        if i in out:
            coll += 1
            continue
        out[i] = dict(p, id=i)
    # 3 Dec 2026: DRAFT_REMAP_COLL=1 keeps the first numbering when an annexed instrument repeats the numbers (Hamburg Verordnung + Satzung)
    return out if (len(out) >= 3 and (coll <= 0.1 * len(provs) or rule_on('heading_remap_keep_first'))) else provs


# ---- 4 Dec 2026: reading rules are data, not code. Country rules: profiles/<CC>.json (the most specific file wins: US-CFR over
# US). General rules: reading_rules.json, one named entry each, with its value and the reason it was set. An environment variable
# named in the entry still overrides it, as before.
_RULES = None
_PROFILES = None


def rule(name, env=None):
    global _RULES
    if _RULES is None:
        try:
            _RULES = json.load(open(os.path.join(DETDIR, 'reading_rules.json'), encoding='utf-8'))
        except Exception:
            _RULES = {}
    r = _RULES.get(name) or {}
    e = env or r.get('env')
    if e and os.environ.get(e) is not None:
        return os.environ.get(e)
    return r.get('value')


def rule_on(name, env=None):
    v = rule(name, env)
    return v == '1' if isinstance(v, str) else bool(v)


def profile(cc):
    """the merged country profile for a jurisdiction code: profiles/NL.json for NL and NL-NH; US-CFR.json overrides US.json"""
    global _PROFILES
    if _PROFILES is None:
        _PROFILES = {}
        pd = os.path.join(DETDIR, 'profiles')
        for f in (os.listdir(pd) if os.path.isdir(pd) else []):
            if f.endswith('.json'):
                try:
                    _PROFILES[f[:-5]] = json.load(open(os.path.join(pd, f), encoding='utf-8'))
                except Exception:
                    pass
    cc = (cc or '').upper(); out = {}
    for name in sorted(_PROFILES, key=len):
        if cc == name or cc.startswith(name + '-') or ('-' in name and cc.startswith(name)):
            out.update({k: v for k, v in _PROFILES[name].items() if k not in ('why', 'since')})
    return out


def composite_on(cc):
    """read composite numbering (5.2a, 401(k)) as parts: XREF_COMPOSITE_CC when set (the old switch), else the country profile"""
    if os.environ.get('XREF_COMPOSITE_CC') is not None:
        return cc.split('-')[0] in os.environ['XREF_COMPOSITE_CC'].split(',') and not cc.startswith('US-CFR')
    return bool(profile(cc).get('composite_numbering'))
