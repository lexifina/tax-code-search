#!/usr/bin/env python3
"""li_convert.py (cov1): LAW_INDEX local copies -> text -> provision files under corpus_li/<cc>/<act>/art-<id>.md.
Writes only under DETDIR/corpus_li/ and DETDIR/coverage/. Read-only on law/ folders and LAW_INDEX.tsv.
usage: li_convert.py [--shard i/n] [--cc fi,de] [--limit N] [--selftest]
Output per shard: coverage/li_docs.<i>.jsonl (one record per LAW_INDEX row).
"""
import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '../..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import os, sys, re, json, gzip, hashlib, subprocess, html as H, zipfile, datetime, bisect
sys.dont_write_bytecode = True
DETDIR = _tcs_expand('~/detectors')
sys.path.insert(0, DETDIR)
import draftlib
from draftlib import STOPS, detect_lang
LI = _tcs_expand('~/unpublished/exchange/LAW_INDEX.tsv')
OUT = DETDIR + '/corpus_li'
COV = DETDIR + '/coverage'
MAXREAD = 40_000_000
TODAY = datetime.date.today().isoformat()

# extra stop-word sets for languages draftlib does not know (only used to label the text)
for k, v in {'uk': 'і в на що не з до та від для', 'mk': 'на и за се од да со', 'sr': 'и у је да се на за', 'sl': 'in je za se na da ki ter',
             'vi': 'và của là các trong', 'ms': 'yang dan di untuk atau', 'sw': 'na ya wa kwa', 'bs': 'i u je se za na'}.items():
    STOPS[k] = set(v.split())

TW = json.load(open(DETDIR + '/taxwords.json'))
TAXRX = re.compile('|'.join(x for v in TW.values() for x in v), re.I)
GUIDE = re.compile(r'circular|circulaire|guidance|guideline|guide\b|instruction|\bform\b|forms?[_-]|bulletin|\bboi\b|ruling|notice|communiqu|teblig|tebli[gğ]|\bfaq\b|manual|memo\b|press|explanatory|'
                   r'handbook|opinion|brochure|booklet|publication|notification|instrukc|wytyczn|interpret|commentary|kommentar|circolare|circular|'
                   r'rate[s_ -]?(table|sheet|card)|\bnotice\b|bill\b|draft|proposal|consultation|ordin\b|norma de aplic|resolu[cç][aã]o normativa|parecer|ato declarat', re.I)


def sniff(b):
    h = b[:600].lstrip()
    if h[:5] == b'%PDF-': return 'pdf'
    if h[:2] == b'PK': return 'zip'
    if h[:4] == b'\xd0\xcf\x11\xe0': return 'ole'
    if h[:1] in (b'{', b'['): return 'json'
    low = h.lower()
    if low.startswith(b'<?xml') or low.startswith(b'<legi') or low.startswith(b'<akn'): return 'xml'
    if b'<html' in low or b'<!doctype' in low or low.startswith(b'<!--') or low.startswith(b'<p') or low.startswith(b'<div') or b'<body' in low: return 'html'
    if h[:1] == b'<': return 'html'
    if h[:3] in (b'\xff\xd8\xff', b'\x89PN'): return 'img'
    return 'text'


def dec(b):
    try:
        return b.decode('utf-8')
    except UnicodeDecodeError:
        pass
    m = re.search(rb'(?i)(?:charset|encoding)\s*=\s*["\']?([\w-]+)', b[:3000])
    cands = ([m.group(1).decode()] if m else []) + ['cp932', 'cp1252']
    for e in cands:
        try:
            return b.decode(e)
        except (UnicodeDecodeError, LookupError):
            continue
    return b.decode('utf-8', 'replace')


def strip_markup(t):
    t = re.sub(r'(?is)<(script|style|head)\b.*?</\1>', ' ', t)
    t = re.sub(r'(?i)<(br|/p|/div|/li|/tr|/h\d|/article|/section|/table|/ul|/ol|/dd|/dt|/title|/Article|/Paragraph|/Sentence)[^>]*>', '\n', t)
    t = re.sub(r'<(?:Article|Chapter|Section|Part|Subsection|Division)\b[^>]*>', '\n', t)
    t = re.sub(r'(?i)</t[dh]>', ' ', t)
    t = H.unescape(re.sub(r'<[^>]+>', ' ', t))
    t = t.replace('\xa0', ' ')
    t = re.sub(r'[ \t\r\f\v]+', ' ', t)
    t = re.sub(r' *\n *', '\n', t)
    return re.sub(r'\n{3,}', '\n\n', t).strip()


def json_strings(o, out, depth=0):
    if isinstance(o, str):
        s = o.strip()
        if s and (len(s) > 1 or True): out.append(s)
    elif isinstance(o, list):
        for x in o: json_strings(x, out, depth + 1)
    elif isinstance(o, dict):
        for k, v in o.items():
            if k in ('tag', 'attr', 'id', 'url', 'href', 'sha', 'hash'): continue
            json_strings(v, out, depth + 1)


def convert(path):
    """-> (kind, text, title, note). kind: text|data|skip"""
    ext = os.path.splitext(path)[1].lower()
    b = gzip.open(path, 'rb').read(MAXREAD) if ext == '.gz' else open(path, 'rb').read(MAXREAD)
    k = sniff(b)
    if k == 'pdf':
        tmp = TCS_TMP + '/cov1/%d.pdf' % os.getpid()
        open(tmp, 'wb').write(b)
        try:
            r = subprocess.run(['pdftotext', '-layout', tmp, '-'], capture_output=True, timeout=120)
            t = r.stdout.decode('utf-8', 'replace')
        except subprocess.TimeoutExpired:
            return 'skip', '', '', 'pdftotext timeout'
        finally:
            try: os.remove(tmp)
            except OSError: pass
        if len(re.findall(r'\w', t)) < 800:
            return 'skip', '', '', 'pdf without a text layer (scanned) or empty'
        return 'text', t, '', 'pdf'
    if k in ('html', 'xml'):
        s = dec(b)
        m = re.search(r'(?is)<title[^>]*>(.*?)</title>', s)
        title = re.sub(r'\s+', ' ', H.unescape(m.group(1))).strip() if m else ''
        return 'text', strip_markup(s), title, k
    if k == 'json':
        try:
            o = json.loads(dec(b))
        except Exception:
            return 'skip', '', '', 'unreadable json'
        if isinstance(o, dict) and ('search' in o or 'searchCriteria' in o) and 'tedb' in path:
            return 'data', '', '', 'TEDB tax description record (rates data, not statute text)'
        if 'tedb_' in os.path.basename(path):
            return 'data', '', '', 'TEDB tax description record (rates data, not statute text)'
        out = []
        json_strings(o, out)
        import base64
        for i_, x in enumerate(out):
            if len(x) > 2000 and re.fullmatch(r'[A-Za-z0-9+/=\s]+', x[:3000]):
                try:
                    out[i_] = strip_markup(dec(base64.b64decode(x)))
                except Exception:
                    pass
        t = '\n'.join(x if '<' not in x else strip_markup(x) for x in out)
        return 'text', t, '', 'json'
    if k == 'zip':
        try:
            z = zipfile.ZipFile(path if ext != '.gz' else None) if ext != '.gz' else None
            if z and 'word/document.xml' in z.namelist():
                s = z.read('word/document.xml').decode('utf-8', 'replace')
                s = re.sub(r'</w:p>', '\n', s)
                return 'text', strip_markup(s), '', 'docx'
        except Exception:
            pass
        return 'skip', '', '', 'zip/xlsx/other office format not converted'
    if k == 'ole': return 'skip', '', '', 'legacy .doc/.xls not converted (no converter installed)'
    if k == 'img': return 'skip', '', '', 'image'
    return 'text', dec(b), '', 'text'


# ---- cc ------------------------------------------------------------------------------------------------------
HOSTCC = {'gov.uk': 'UK', 'legislation.gov.uk': 'UK', 'europa.eu': 'EU', 'gob.mx': 'MX', 'gov.br': 'BR', 'planalto.gov.br': 'BR'}


def derive_cc(local, url):
    m = re.search(r'/global/[^/]+/([^/]+)/', local)
    if m: return m.group(1).upper(), 'path'
    m = re.search(r'/exchange/law/([A-Za-z]{2})/', local)
    if m: return m.group(1).upper(), 'path'
    host = url.split('/')[0].lower()
    for h, c in HOSTCC.items():
        if host.endswith(h): return c, 'host'
    m = re.search(r'\.([a-z]{2})$', host)
    return (m.group(1).upper(), 'host') if m else ('XX', 'host')


# ---- language ---------------------------------------------------------------------------------------------------
def script_lang(t):
    s = t[:6000]
    n = len(re.findall(r'\S', s)) or 1
    c = lambda rx: len(re.findall(rx, s))
    if c(r'[぀-ヿ]') > 0.02 * n: return 'ja'
    if c(r'[가-힯]') > 0.05 * n: return 'ko'
    if c(r'[一-鿿]') > 0.2 * n: return 'zh'
    if c(r'[؀-ۿ]') > 0.2 * n: return 'ar'
    if c(r'[֐-׿]') > 0.2 * n: return 'he'
    if c(r'[฀-๿]') > 0.2 * n: return 'th'
    if c(r'[Ͱ-Ͽἀ-῿]') > 0.2 * n: return 'el'
    return None


def lang_of(t):
    sl = script_lang(t)
    if sl: return sl
    import collections
    cnt = collections.Counter()
    w = 0
    for tok in re.findall(r"[^\W\d_]+", t[:20000].lower())[:1500]:
        w += 1
        for k, ss in STOPS.items():
            if tok in ss: cnt[k] += 1
    if not w or not cnt: return 'unk'
    k, v = cnt.most_common(1)[0]
    if re.search(r'[Ѐ-ӿ]', t[:3000]) and k in ('hr', 'bs', 'sl'): k = 'sr'
    return k if v > 0.03 * w else 'unk'


# ---- splitting -------------------------------------------------------------------------------------------------
KAN = {'〇': 0, '一': 1, '二': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9}


def kan2int(s):
    s = s.translate(str.maketrans('０１２３４５６７８９', '0123456789'))
    if s.isdigit(): return int(s)
    tot = cur = 0
    for ch in s:
        if ch in KAN: cur = cur * 10 + KAN[ch] if False else KAN[ch]
        elif ch == '十': tot += (cur or 1) * 10; cur = 0
        elif ch == '百': tot += (cur or 1) * 100; cur = 0
        elif ch == '千': tot += (cur or 1) * 1000; cur = 0
    return tot + cur


NUM = r'(\d{1,4})'
SUF = r'(?:\s?[-–]?\s?([A-Za-z]{1,2}|bis|ter|quater|quinquies|sexies|septies|octies|nonies|decies|\d{1,2}))?'
LEAD = r'^[ \t#*>|_-]{0,12}'
WORDS = (r'Article|Articles|Art\.?|Artikel|Art[ií]culo|Artigo|Articolo|Articolul|Člen|Čl\.?|Clanak|Članak|Član|Clan|Člain|Член|Чл\.?|Статья|Статтия|Стаття|Cikk|'
         r'Madde|MADDE|Άρθρο|ΑΡΘΡΟ|Pasal|Điều|Straipsnis|Pants|Artikkel|Artikel|Pykälä|Grein|Gr\.|Çlen|Neni|Muddo|Ibara|Sehemu|Kifungu|'
         r'Section|Sec\.|Regulation|Rule|Clause|Cl\.')
STYLES = [
    ('word', re.compile(LEAD + r'(?:' + WORDS + r')\s*' + NUM + SUF + r'(?![\w])', re.M | re.I), 1),
    ('para', re.compile(LEAD + r'§{1,2}\s*' + NUM + SUF + r'(?![\w])', re.M), 1),
    ('hu', re.compile(LEAD + NUM + SUF + r'\.?\s*§', re.M), 1),
    ('cjk', re.compile(r'^[ \t#*>]{0,6}第\s*([0-9０-９一二三四五六七八九十百千〇]{1,8})\s*[条條]\s*(?:の\s*([0-9０-９一二三四五六七八九十]{1,4}))?', re.M), 1),
    ('ko', re.compile(r'^[ \t#*>]{0,6}제\s*(\d{1,4})\s*조\s*(?:의\s*(\d{1,3}))?', re.M), 1),
    ('ar', re.compile(LEAD + r'(?:المادة|مادة)\s*[\(\[]?\s*(\d{1,4})\s*[\)\]]?\s*(?:مكرر[ا]?\s*(\w)?)?', re.M), 1),
    ('th', re.compile(LEAD + r'มาตรา\s*(\d{1,4})(?:/(\d{1,2}))?', re.M), 1),
    ('bare', re.compile(LEAD + NUM + r'\s?([A-Z]{0,2})\s*[.\-–—)]\s+(?=\S)', re.M), 0),
]
SUFRANK = {'': 0, 'bis': 1, 'ter': 2, 'quater': 3, 'quinquies': 4, 'sexies': 5, 'septies': 6, 'octies': 7, 'nonies': 8, 'decies': 9}


def sufkey(s):
    s = (s or '').lower().strip()
    if not s: return 0
    if s.isdigit(): return int(s) + 1
    if s in SUFRANK: return SUFRANK[s]
    return ord(s[0]) - 96 + (0.5 if len(s) > 1 else 0) if s[0].isalpha() else 0


def lis(items):
    """items: list of (key, idx); strictly increasing key chain, longest. -> list of idx"""
    tails, tidx, prev = [], [], {}
    for key, i in items:
        j = bisect.bisect_left(tails, key)
        if j == len(tails): tails.append(key); tidx.append(i)
        else: tails[j] = key; tidx[j] = i
        prev[i] = tidx[j - 1] if j else None
    out = []
    k = tidx[-1] if tidx else None
    while k is not None:
        out.append(k); k = prev[k]
    return out[::-1]


def split_provisions(t):
    """-> (style, [(id, text)]) best chain or (None, [])"""
    best = None
    for name, rx, explicit in STYLES:
        ms = []
        for m in rx.finditer(t):
            if name in ('cjk', 'ko'):
                n = kan2int(m.group(1)); suf = m.group(2)
                suf = str(kan2int(suf)) if suf else ''
            else:
                n = int(m.group(1)); suf = (m.group(2) or '') if m.lastindex and m.lastindex >= 2 else ''
            if name == 'bare' and n > 1500: continue
            ms.append((m.start(), n, suf))
        if len(ms) < 5: continue
        items = [(n * 1000 + sufkey(s), i) for i, (_, n, s) in enumerate(ms)]
        ch = lis(items)
        # drop jumps over 40 provision numbers (years, amounts at a line start)
        keep = []
        last = None
        for i in ch:
            k = items[i][0]
            if last is not None and k - last > 40000: continue
            keep.append(i); last = k
        score = len(keep) + (0 if explicit else -5)
        if best is None or score > best[0]:
            best = (score, name, ms, keep)
    if not best or best[0] < 5: return None, []
    _, name, ms, keep = best
    provs = []
    for a, i in enumerate(keep):
        s = ms[i][0]
        e = ms[keep[a + 1]][0] if a + 1 < len(keep) else len(t)
        n, suf = ms[i][1], ms[i][2]
        pid = str(n) + ('-' + suf if suf.isdigit() else str(suf).lower())
        provs.append((pid, t[s:e].strip()[:1000000]))
    return name, provs


def slugify(s):
    return re.sub(r'[^a-zA-Z0-9]+', '_', s).strip('_')[:60] or 'doc'


def doc_date(url, local):
    for src in (url, os.path.basename(local)):
        src2 = re.sub(r'wb\d{8}', '', src)
        m = re.search(r'(20\d\d)[-_/]?(0[1-9]|1[0-2])[-_/]?(0[1-9]|[12]\d|3[01])', src2)
        if m: return '%s-%s-%s' % m.groups()
        m = re.search(r'(?<!\d)(20\d\d)(?!\d)', src2)
        if m and src is url: return m.group(1)
    return ''


def main():
    a = sys.argv[1:]
    i0, n0 = 0, 1
    if '--shard' in a: i0, n0 = [int(x) for x in a[a.index('--shard') + 1].split('/')]
    only = set(x.upper() for x in a[a.index('--cc') + 1].split(',')) if '--cc' in a else None
    limit = int(a[a.index('--limit') + 1]) if '--limit' in a else 10 ** 9
    os.makedirs(TCS_TMP + '/cov1', exist_ok=True)
    # fix1: --rows FILE converts the rows of FILE (same format as LAW_INDEX.tsv) instead; records go to coverage/li_docs.fix1.jsonl
    rowsf = a[a.index('--rows') + 1] if '--rows' in a else None
    rows = [l.rstrip('\n').split('\t') for l in open(rowsf or LI) if not l.startswith('#') and l.strip()]
    out = open('%s/li_docs.%s.jsonl' % (COV, 'fix1' if rowsf else i0), 'w', encoding='utf-8')
    done = 0
    for ri, (url, local) in enumerate(rows):
        if ri % n0 != i0: continue
        local = _tcs_expand(local)
        cc, ccsrc = derive_cc(local, url)
        if only and cc not in only: continue
        if done >= limit: break
        done += 1
        rec = dict(row=ri, url=url, local=local, cc=cc, cc_from=ccsrc, ext=os.path.splitext(local)[1].lower(), status='', kind='', lang='', title='', date=doc_date(url, local),
                   nprov=0, chars=0, tax_hits=0, act_slug='', reason='')
        if not os.path.exists(local):
            rec.update(status='missing', reason='local copy not on disk'); out.write(json.dumps(rec, ensure_ascii=False) + '\n'); continue
        try:
            kind, text, title, note = convert(local)
        except Exception as e:
            rec.update(status='error', reason='conversion error: %s' % str(e)[:100]); out.write(json.dumps(rec, ensure_ascii=False) + '\n'); continue
        if kind in ('data', 'skip'):
            rec.update(status='not_converted' if kind == 'skip' else 'data', kind=kind, reason=note); out.write(json.dumps(rec, ensure_ascii=False) + '\n'); continue
        text = re.sub(r'\x00', '', text)
        if not title:
            for l in text.split('\n')[:40]:
                if len(l.strip()) > 8: title = re.sub(r'\s+', ' ', l.strip())[:140]; break
        hits = len(TAXRX.findall(text[:200000])) + 3 * len(TAXRX.findall(title + ' ' + url))
        rec.update(title=title[:160], chars=len(text), tax_hits=hits, lang=lang_of(text))
        if len(text) < 3000 and hits < 40:
            rec.update(status='no_text', reason='copy holds a page shell or stub (%d chars), not statute text' % len(text)); out.write(json.dumps(rec, ensure_ascii=False) + '\n'); continue
        if hits < 10:
            rec.update(status='not_tax', reason='fewer than 10 tax-word hits'); out.write(json.dumps(rec, ensure_ascii=False) + '\n'); continue
        fn = os.path.basename(local)
        is_guid = bool(GUIDE.search(title + ' ' + fn + ' ' + url.split('/', 1)[-1][:200]))
        h = hashlib.sha1(local.encode()).hexdigest()[:8]
        slug = slugify(os.path.splitext(fn)[0]) + '_' + h
        base = '%s/%s' % (OUT, cc)
        if rec['lang'] in ('ja', 'zh'):      # kanji numerals in article numbers -> digits (the reference patterns read digits)
            text = re.sub(r'第\s*([0-9０-９一二三四五六七八九十百千〇]{1,8})\s*[条條](?:の\s*([0-9０-９一二三四五六七八九十]{1,4}))?',
                          lambda m: '第%d条' % kan2int(m.group(1)) + ('の%d' % kan2int(m.group(2)) if m.group(2) else ''), text)
        style, provs = split_provisions(text)
        if is_guid:
            d = base + '/_guidance'; os.makedirs(d, exist_ok=True)
            open('%s/%s.txt' % (d, slug), 'w', encoding='utf-8').write(text[:3_000_000])
            rec.update(status='guidance', kind='guidance', act_slug='_guidance/' + slug, nprov=len(provs), reason='circular/form/guidance/notice by name; kept separate, not parsed')
        elif len(provs) < 5:
            d = base + '/_unsplit'; os.makedirs(d, exist_ok=True)
            open('%s/%s.txt' % (d, slug), 'w', encoding='utf-8').write(text[:3_000_000])
            rec.update(status='unsplit', kind='statute', act_slug='_unsplit/' + slug, nprov=len(provs), reason='no article structure found (%d markers); text kept whole' % len(provs))
        else:
            d = '%s/%s' % (base, slug); os.makedirs(d, exist_ok=True)
            for pid, body in provs:
                open('%s/art-%s.md' % (d, pid), 'w', encoding='utf-8').write('# %s\n%s\n' % (pid, body))
            rec.update(status='split', kind='statute', act_slug=slug, nprov=len(provs), reason='split by %s markers' % style)
        out.write(json.dumps(rec, ensure_ascii=False) + '\n')
        out.flush()
    out.close()


if __name__ == '__main__':
    main()
