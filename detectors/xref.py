#!/usr/bin/env python3
"""xref: internal cross-references to a provision that does not exist in the act as held (HEAD), or that was repealed.

For each tax act of each repo in draftlib.JURIS: read its provisions from the blobs the repo holds, find 'article/section/§ N'
references with the language's patterns (patterns/<lang>.json), keep those that name no other act, and flag
  absent            target id is not a file of the act, and no history says it was deleted
  repealed-deleted  target file was deleted from the act by a commit (date and subject given)
  repealed-stub     target file exists but its own text is a repeal stub
An act whose blobs are more than 5 % missing is skipped (a half-read act would produce dead references that are not).
Writes candidates/xref.jsonl.

usage: xref.py [--held-only] [--repos finland-law,croatia-law] [--maxacts 10] [--out PATH] [--no-cache]
       xref.py --selftest      (pattern samples of every language)
"""
import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import os, sys, re, json
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from draftlib import *

_cache = {}


def pat(lang):
    if lang not in _cache:
        p = load_patterns(lang)
        _cache[lang] = dict(p, _ref=re.compile(p['ref'], re.I if lang not in ('fr', 'en', 'pt', 'de', 'it', 'ro', 'pl', 'id') else 0),
                            _self=[re.compile(x, re.I) for x in p.get('self', [])],
                            _op=[re.compile(x) for x in p.get('other_pre', [])],
                            _oq=[re.compile(x) for x in p.get('other_post', [])],
                            _stub=re.compile(p['stub']) if p.get('stub') else None)
    return _cache[lang]


_KD = {'〇': 0, '一': 1, '二': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9}


def k2i(k):
    """kanji numeral (十二, 二百三十四, 一〇) -> int, or None"""
    tot = cur = 0
    seen = False
    for ch in k:
        if ch in _KD:
            cur = cur * 10 + _KD[ch] if not seen or cur else _KD[ch]
            seen = True
        elif ch in '十百千':
            mul = {'十': 10, '百': 100, '千': 1000}[ch]
            tot += (cur or 1) * mul
            cur = 0
            seen = True
        else:
            return None
    return tot + cur if seen else None


def refs(text, lang, no_art=False):
    """-> list of (target_id, start, end, confidence) for references that name no other act."""
    p = pat(lang)
    out = []
    for m in p['_ref'].finditer(text):
        try:
            num = m.group('num')
        except IndexError:
            num = None
        if num is None and m.groupdict().get('kan'):      # cov3: kanji numerals, 第二条の三 -> 2-3
            kn = k2i(m.group('kan'))
            ksub = [k2i(x) for x in re.findall(r'の([〇一二三四五六七八九十百千]+)', m.group('kansub') or '')]
            if kn is None or None in ksub:
                continue
            num = str(kn)
            suf = ''
            ksubid = '-'.join(str(x) for x in ksub)
        elif num is None:
            continue
        else:
            ksubid = None
        suf = (m.groupdict().get('suf') or '') if ksubid is None else ''
        if no_art and lang == 'en' and text[m.start():m.start() + 3].lower() == 'art':
            continue      # 'Article N' in a section-numbered act names a division of the act, not a provision
        pre = text[max(0, m.start() - 60):m.start()]
        post = text[m.end():m.end() + 90]
        near = text[max(0, m.start() - 40):m.end() + 70]
        selfpre = any(re.search('(' + r.pattern + r')[\s\d,a-z–-]*(ja|tai|sekä|och|and|og|et|y|e|i|a)?\s*$', pre, re.I) for r in p['_self'])
        if (not selfpre and any(r.search(pre) for r in p['_op'])) or any(r.search(post) for r in p['_oq']):
            continue
        if re.match(r'[.\-–]\d', text[m.end():m.end() + 2]) or re.search(r'\d[.\-–]$', pre[-2:]):
            continue          # a reference such as 357-85 or 193.114: a numbering with levels, which the id scheme does not hold
        conf = 'self' if any(r.search(near) for r in p['_self']) else 'bare'
        sub = m.groupdict().get('sub')
        pre_ = m.groupdict().get('pre')
        if pre_:      # French L/R/D numbering: L. 136-1 -> l136-1 (cov3)
            tid = pre_[0].lower() + str(int(num)) + (('-' + '-'.join(str(int(x)) for x in sub.split('-'))) if sub else '') + (suf or '').lower()
            out.append((tid, m.start(), m.end(), 'self' if any(r.search(near) for r in p['_self']) else 'bare'))
            continue
        tid = ('%d-%d%s' % (int(num), int(sub), (suf or '').lower())) if sub else (('%d-%s' % (int(num), ksubid)) if ksubid else norm_ref(num, suf))      # cov3: compound number 3.114 -> 3-114
        out.append((tid, m.start(), m.end(), conf))
    return out


def selftest():
    bad = 0
    for lang in sorted(f[:-5] for f in os.listdir(PATTERNS) if f.endswith('.json')):
        s = pat(lang).get('sample')
        if not s:
            continue
        got = sorted({r[0] for r in refs(s['text'], lang)})
        ok = got == sorted(s['expect'])
        bad += (not ok)
        print('%-3s %s got=%s expect=%s' % (lang, 'ok  ' if ok else 'FAIL', got, s['expect']))
    return 1 if bad else 0


AMEND = re.compile(r'(de[ğg]i[şs]iklik|DE[ĞG]İŞİKL|bazı kanun|BAZI KANUN|izmjen|izmen[ae]|dopun|amending|amendment act|amendment \(|änderungs|ændrings|ändrings|muuttamis|zmene a|zmeně a|doplnen|modificazioni|modifiche alla|o zmianie|zmieniaj)', re.I)


HELD = [  # whole-act texts already held (cc, lang, file, title, article-marker regex with groups num[, suffix])
    ('KZ', 'ru', '~/unpublished/exchange/law/KZ/tc_wb20250611.txt', 'Tax Code (held copy 2025-06-11)', r'^\s*Статья\s+(\d+)(?:-(\d+))?\.'),
    ('MC', 'fr', '~/unpublished/calculator/europe/mc/law/code_taxes_ca_v20250101_wb20250513.txt', 'Code des taxes (held copy 2025-01-01)', r'^\s*Article\s+(\d+|1er)(?:\s+(bis|ter|quater|[A-Z]))?\s'),
]


def build_held():
    import gzip
    for cc, lang, fn, title, rx in HELD:
        fn = _tcs_expand(fn)
        if not os.path.exists(fn):
            continue
        cf = '%s/held-%s__text.jsonl.gz' % (CACHE, cc)
        if os.path.exists(cf):
            continue
        r = re.compile(rx)
        provs = {}
        cur = None
        for line in open(fn, encoding='utf-8', errors='replace'):
            m = r.match(line)
            if m:
                num = '1' if m.group(1) == '1er' else m.group(1)
                cur = norm_ref(num, m.group(2) or '')
                provs.setdefault(cur, {'id': cur, 'file': os.path.basename(fn), 'blob': '', 'text': ''})
            if cur and len(provs[cur]['text']) < 30000:
                provs[cur]['text'] += line
        os.makedirs(CACHE, exist_ok=True)
        with gzip.open(cf, 'wt', encoding='utf-8') as f:
            f.write(json.dumps({'_stats': {'n_files': len(provs), 'n_missing': 0, 'head_date': title.split()[-1].strip('()'), 'repo': 'held-' + cc, 'path': 'text'}}) + '\n')
            for o in provs.values():
                f.write(json.dumps(o, ensure_ascii=False) + '\n')


def work(repos, maxacts):
    for repo in repos:
        cc, lang = JURIS[repo]
        for path, title, nfiles in acts_for(repo, maxacts):
            yield repo, cc, lang, path, title
    if HELD_ON:
        build_held()
        for cc, lang, fn, title, rx in HELD:
            if os.path.exists('%s/held-%s__text.jsonl.gz' % (CACHE, cc)):
                yield 'held-' + cc, cc, lang, 'text', title


HELD_ON = True


def run(repos, maxacts, out):
    f = open_out('xref') if out is None else open(out, 'w', encoding='utf-8')
    rep = []
    for repo, cc, lang, path, title in work(repos, maxacts):
        if True:
            provs, st = load_act(repo, path)
            if st['n_files'] < int(__import__('os').environ.get('XREF_MIN_FILES', '1')) or st['n_missing'] > 0.05 * st['n_files']:
                rep.append((cc, path, 'skipped: %d files, %d blobs missing' % (st['n_files'], st['n_missing'])))
                continue
            if AMEND.search(title or ''):
                rep.append((cc, path, 'skipped: amending act (its references point at the act it amends)'))
                continue
            ids = set(provs)
            if pat(lang).get('composite_ok') and sum(len(i) > 20 for i in ids) > 0.2 * len(ids):
                rep.append((cc, path, 'skipped: unreadable composite ids (draft4)'))
                continue
            if sum('-' in i for i in ids) > 0.3 * len(ids) and not (pat(lang).get('composite_ok') or __import__('os').environ.get('XREF_COMPOSITE_OK') == '1' or (cc.split('-')[0] in __import__('os').environ.get('XREF_COMPOSITE_CC', 'NL,US').split(',') and not cc.startswith('US-CFR'))):   # 3 Dec 2026: override for the coverage push trial   # draft4: composite ids are the scheme of no/sv
                rep.append((cc, path, 'skipped: composite numbering (%d of %d ids hold a hyphen)' % (sum('-' in i for i in ids), len(ids))))
                continue
            # 3 Dec 2026: in a composite-numbered act read under XREF_COMPOSITE_OK, a reference is present when its number is any
            # part of any id (5 matches 5-1 and 2-5): no mismatch noise, references to numbers the act lacks are still caught
            nums_all = sorted(int(re.match(r'\d+', i).group(0)) for i in ids if re.match(r'\d+', i))   # 3 Dec 2026: once per act, not once per reference
            parts = {q for i in ids for q in i.split('-')} if ((__import__('os').environ.get('XREF_COMPOSITE_OK') == '1' or (cc.split('-')[0] in __import__('os').environ.get('XREF_COMPOSITE_CC', 'NL,US').split(',') and not cc.startswith('US-CFR'))) and not pat(lang).get('composite_ok') and sum('-' in i for i in ids) > 0.3 * len(ids)) else set()
            deleted = None
            n = 0
            seen = set()
            for pid, pr in provs.items():
                body = pr['text'].split('\n', 1)[-1]
                if pat(lang).get('skip_prov') and re.search(pat(lang)['skip_prov'], body):
                    continue
                for tgt, s, e, conf in refs(body, lang, no_art=not pr['file'].lower().startswith('art')):
                    if tgt == pid or (pid, tgt) in seen:
                        continue
                    kind = None
                    info = ''
                    if tgt not in ids and tgt not in parts:
                        if deleted is None:
                            deleted = deleted_files(repo, path)
                        if tgt in deleted:
                            kind = 'repealed-deleted'
                            info = 'deleted %s by %s: %s' % deleted[tgt]
                        else:
                            kind = 'absent'
                            nums = nums_all
                            tn = int(re.match(r'\d+', tgt).group(0))
                            if nums and tn > nums[-1]:
                                info = 'beyond the last provision held (%d)' % nums[-1]
                            elif nums and (tn - 1) in nums and (tn + 1) in nums:
                                info = 'numbering gap: %d and %d are held, %d is not' % (tn - 1, tn + 1, tn)
                    elif tgt in provs and pat(lang)['_stub'] and pat(lang)['_stub'].search(provs[tgt]['text'][:400].split('\n', 1)[-1].strip()):
                        kind = 'repealed-stub'
                        info = provs[tgt]['text'][:120].replace('\n', ' ')
                    if not kind:
                        continue
                    if kind == 'absent' and len(ids) < 3:
                        continue      # 3 Dec 2026: a law held as one or two files is not split; its own article headings read as dead references
                    if kind == 'absent' and info.startswith('beyond') and conf == 'bare':
                        continue      # past the last provision, naming no act: almost always another act's provision
                    if kind == 'absent' and info.startswith('numbering gap'):
                        kind = 'absent-gap'   # the neighbours are held: a hole in OUR copy is likelier than a drafting fault
                    seen.add((pid, tgt))
                    span = re.sub(r'\s+', ' ', body[max(0, s - 90):e + 90])
                    key = '%s|%s|%s' % (repo, path, kind + (':' + info.split(' by ')[1].split(':')[0] if kind == 'repealed-deleted' else ''))
                    emit(f, detector='xref', jurisdiction=cc, repo=repo, act=path, act_title=title, provision=pid,
                         version_date=st['head_date'], evidence_span=span, why='%s: reference to %s %s' % (kind, 'provision', tgt),
                         target=tgt, kind=kind, target_info=info, confidence=conf, file=pr['file'], pattern_key=key,
                         ids_in_act=len(ids))
                    n += 1
            rep.append((cc, path, '%d provisions, %d candidates' % (len(ids), n)))
    f.close()
    for r in rep:
        print('xref %s %s: %s' % r)


if __name__ == '__main__':
    a = sys.argv[1:]
    if '--help' in a or '-h' in a:
        print(__doc__)
        sys.exit(0)
    if '--selftest' in a:
        sys.exit(selftest())
    lower_priority()
    add_corpus_juris()
    repos = a[a.index('--repos') + 1].split(',') if '--repos' in a else list(JURIS)
    HELD_ON = '--repos' not in a or '--held' in a or '--held-only' in a
    if '--held-only' in a:
        repos = []
    maxacts = int(a[a.index('--maxacts') + 1]) if '--maxacts' in a else 10
    out = a[a.index('--out') + 1] if '--out' in a else None
    run(repos, maxacts, out)
