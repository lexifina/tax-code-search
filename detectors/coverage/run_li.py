#!/usr/bin/env python3
"""run_li.py (cov1): xref and defs on the LAW_INDEX texts converted into corpus_li/<cc>/<act>/art-<id>.md (li_convert.py).
Same rules and records as detectors/xref.py and detectors/defs.py (no git history here: only 'absent' references and unused/undefined terms),
patterns from patterns/<lang>.json. Order: jurisdictions with no parsed text first, largest economies first, then the rest.
Writes candidates/xref_li.jsonl, candidates/defs_li.jsonl, coverage/li_parsed.tsv (one row per converted act), logs through stdout.
usage: run_li.py [--ccs FI,DE] [--langs nl,cs] [--out-suffix _li] [--no-parsed-first]
"""
import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '../..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import os, sys, re, json, glob, collections
sys.dont_write_bytecode = True
DETDIR = _tcs_expand('~/detectors')
sys.path.insert(0, DETDIR)
sys.path.insert(0, DETDIR)
from draftlib import *
import xref, defs
sys.path.insert(0, DETDIR + '/coverage')
import li_convert

CORP = DETDIR + '/corpus_li'
COV = DETDIR + '/coverage'
BIG = 'US CN JP DE IN UK FR IT BR CA RU KR AU MX ES ID NL SA TR CH PL TW BE SE AR NO AT IE IL TH AE NG EG ZA DK SG MY PH HK CO CL FI CZ RO PT NZ GR HU PE KZ VN BD PK UA'.split()
LANGMAP = {'bs': 'hr', 'sr': 'hr', 'nn': 'no', 'nb': 'no'}


def tags_of(title):
    t = (title or '').lower()
    if re.search(r'value.added|\bvat\b|\bgst\b|\btva\b|\biva\b|umsatz|mehrwert|消費|btw|moms|arvonlis|ддс|pdv', t): return ['VAT']
    if re.search(r'income|inkomst|tulo|dohod|renta|einkommen|所得|impôt sur le revenu|irpf|irpef|ιр|inkomsten|příjm|dochod|ienākum|jövedelem', t): return ['INC']
    if re.search(r'social|pension|insurance|contribution|sozial|sécurité|seguridad|assurance|previdenc', t): return ['SSC']
    return ['GEN']


def load_docs():
    docs = {}
    for fn in sorted(glob.glob(COV + '/li_docs.*.jsonl')) if '--docs' not in sys.argv else [sys.argv[sys.argv.index('--docs') + 1]]:      # fix1: --docs FILE reads only that records file
        for l in open(fn, encoding='utf-8'):
            if l.strip():
                o = json.loads(l)
                if o['status'] == 'split':
                    docs[(o['cc'], o['act_slug'])] = o
    return docs


def read_provs(cc, slug):
    d = '%s/%s/%s' % (CORP, cc, slug)
    provs = {}
    for fn in sorted(os.listdir(d)):
        if fn.endswith('.md'):
            pid = prov_id(fn)
            if pid:
                provs.setdefault(pid, {'id': pid, 'file': fn, 'blob': '', 'text': re.sub('[­​‌‍⁠﻿]', '', open(os.path.join(d, fn), encoding='utf-8', errors='replace').read(40000))})
    return provs


def parsed_before_ccs():
    ran = set()
    for fn in glob.glob(DETDIR + '/logs/xref*.log'):
        for l in open(fn, encoding='utf-8', errors='replace'):
            m = re.match(r'^xref (\S+) .+?: \d+ provisions', l)
            if m: ran.add(m.group(1).split('-')[0].upper())
    return ran


BADDOC = re.compile(r'drucksache|\bbill\b|gazette|explanatory|begr[uü]ndung|committee|protocol|treaty|convention|amendment|amending|change act|änderung|aendg|novel|finance act|muutmis|wijziging|izmjen', re.I)


CASE_BASE = ('fr', 'en', 'pt', 'de', 'it', 'ro', 'pl', 'id')


def pattern_for(lang):
    """patterns/<lang>_li.json (tighter variant for whole-act copies) when it exists, else patterns/<lang>.json; cached by xref.pat"""
    name = lang + '_li' if os.path.exists('%s/%s_li.json' % (PATTERNS, lang)) else lang
    P = xref.pat(name)
    P['_ref'] = re.compile(P['ref'], 0 if lang in CASE_BASE else re.I)      # xref.pat decides case by the file name: keep the base language's choice
    return name, P


def labels_in_text(provs):
    """ids of every heading-like marker at a line start anywhere in the act text (also those the chain split dropped)"""
    out = set()
    big = '\n'.join(pr['text'] for pr in provs.values())
    for name, rx, explicit in li_convert.STYLES:
        if not explicit:
            continue
        for m in rx.finditer(big):
            try:
                n = li_convert.kan2int(m.group(1)) if name in ('cjk', 'ko') else int(m.group(1))
            except Exception:
                continue
            suf = (m.group(2) or '') if m.lastindex and m.lastindex >= 2 else ''
            out.add(str(n) + ('-' + suf if suf.isdigit() else str(suf).lower()))
    return out


def stubtext(t):
    # the file is a synthetic '# id' line, then the marker line ('Section 5. [Repealed]'): the stub test reads the text after the marker
    body = t.split('\n', 1)[-1].strip()[:400]
    return re.sub(r'^\W*[^\W\d_]*\.?\s*\d+[\w-]*\s*[.:)\-–—]*\s*', '', body)


def run_act(cc, rec, fx, fd, tmpl):
    slug, title, lang = rec['act_slug'], rec['title'], rec['lang']
    lang = LANGMAP.get(lang, lang)
    row = dict(cc=cc, slug=slug, detectors='none', xref=0, defs=0, lang=rec['lang'], note='')
    if not os.path.exists('%s/%s.json' % (PATTERNS, lang)):
        row['note'] = 'no pattern file for language %s' % lang
        return row
    provs = read_provs(cc, slug)
    ids = set(provs)
    if len(ids) < int(os.environ.get('LI_MIN_PROV', '1')):   # 3 Dec 2026: floor from LI_MIN_PROV (default 15 = unchanged)
        row['note'] = 'fewer than %s provisions (%d)' % (os.environ.get('LI_MIN_PROV', '1'), len(ids)); return row
    if xref.AMEND.search(title or ''):
        row['note'] = 'amending act'; return row
    if sum('-' in i for i in ids) > 0.3 * len(ids):
        row['note'] = 'composite numbering'; return row
    nums0 = sorted({int(re.match(r'\d+', i).group(0)) for i in ids if re.match(r'\d+', i)})
    excerpt = bool(nums0) and len(nums0) < 0.6 * nums0[-1] and os.environ.get('LI_EXCERPT', '1') == '1'
    if not nums0 or (len(nums0) < 0.6 * nums0[-1] and not excerpt):
        row['note'] = 'split incomplete: %d numbers up to %d (a missing provision would read as a dead reference)' % (len(nums0), nums0[-1] if nums0 else 0); return row
    if BADDOC.search(title + ' ' + rec['url']):
        row['note'] = 'bill, gazette, explanatory or committee document'; return row
    pname, p = pattern_for(lang)
    labels = labels_in_text(provs)
    repo = 'corpus_li:' + cc
    date = rec.get('date') or ''
    n = 0
    seen = set()
    for pid, pr in provs.items():
        body = pr['text'].split('\n', 1)[-1]
        if lang == 'ja':
            body = re.split(r'\n\s*附\s*則', body)[0]      # supplementary provisions restart the numbering
        if p.get('skip_prov') and re.search(p['skip_prov'], body):
            continue
        for tgt, s, e, conf in xref.refs(body, pname, no_art=False):
            if tgt == pid or (pid, tgt) in seen:
                continue
            if tgt in ids:
                if p['_stub'] and p['_stub'].search(stubtext(provs[tgt]['text'])[:30]):
                    kind, info = 'repealed-stub', provs[tgt]['text'][:120].replace('\n', ' ')
                else:
                    continue
            else:
                if excerpt:
                    continue      # excerpt mode: the rest of the law is not in this copy
                kind, info = 'absent', ''
                nums = sorted(int(re.match(r'\d+', i).group(0)) for i in ids if re.match(r'\d+', i))
                tn = int(re.match(r'\d+', tgt).group(0))
                if nums and tn > nums[-1]:
                    info = 'beyond the last provision held (%d)' % nums[-1]
                elif nums and (tn - 1) in nums and (tn + 1) in nums:
                    info = 'numbering gap: %d and %d are held, %d is not' % (tn - 1, tn + 1, tn)
                if lang in ('ja', 'zh', 'ko'):
                    continue      # the CJK split cannot tell a reference to this law from one to the law a clause amends or quotes
                if tgt in labels:
                    continue      # the marker is in the text: our split dropped it, the act has it
                if info.startswith('beyond') or info.startswith('numbering gap') or conf != 'self':
                    continue      # text split from a whole-act copy: only a reference that names 'this Act' to a number inside the held range is kept
            seen.add((pid, tgt))
            span = re.sub(r'\s+', ' ', body[max(0, s - 90):e + 90])
            emit(fx, detector='xref', jurisdiction=cc, repo=repo, act=slug, act_title=title, provision=pid, version_date=date, evidence_span=span,
                 why='%s: reference to provision %s' % (kind, tgt), target=tgt, kind=kind, target_info=info, confidence=conf, file=pr['file'],
                 pattern_key='%s|%s|%s' % (repo, slug, kind), ids_in_act=len(ids), tags=tags_of(title), source_url=rec['url'], lang=lang)
            n += 1
    row['detectors'] = 'xref'
    row['xref'] = n
    k = 0
    if excerpt:
        row['note'] = 'excerpt: only references to repealed provisions it holds are checked'
    if p.get('def_re') and not xref.AMEND.search(title or '') and not excerpt:
        for kind, pid, term, span in defs.analyse(provs, lang, p):
            if kind == 'quoted-undefined':
                continue      # hand check: about nine in ten are amendment notes, headings or inline definitions in whole-act copies
            emit(fd, detector='defs', jurisdiction=cc, repo=repo, act=slug, act_title=title, provision=pid, version_date=date, evidence_span=span,
                 why='%s: "%s"' % (kind, term), kind=kind, term=term, file=provs[pid]['file'], pattern_key='%s|%s|%s' % (repo, slug, kind),
                 tags=tags_of(title), source_url=rec['url'], lang=lang)
            k += 1
        row['detectors'] = 'xref,defs'
        row['defs'] = k
    return row


def main():
    a = sys.argv[1:]
    lower_priority()
    only_cc = set(x.upper() for x in a[a.index('--ccs') + 1].split(',')) if '--ccs' in a else None
    only_lang = set(a[a.index('--langs') + 1].split(',')) if '--langs' in a else None
    suffix = a[a.index('--out-suffix') + 1] if '--out-suffix' in a else '_li'
    docs = load_docs()
    pb = parsed_before_ccs()
    bycc = collections.defaultdict(list)
    for (cc, slug), rec in docs.items():
        if only_cc and cc not in only_cc: continue
        if only_lang and LANGMAP.get(rec['lang'], rec['lang']) not in only_lang: continue
        bycc[cc].append(rec)
    def order(cc):
        rank = BIG.index(cc) if cc in BIG else 999
        return (cc in pb, rank, cc)
    ccs = sorted(bycc, key=order)
    fx = open('%s/xref%s.jsonl' % (CAND, suffix), 'w', encoding='utf-8')
    fd = open('%s/defs%s.jsonl' % (CAND, suffix), 'w', encoding='utf-8')
    rows = []
    for cc in ccs:
        for rec in sorted(bycc[cc], key=lambda r: -r['nprov']):
            try:
                row = run_act(cc, rec, fx, fd, None)
            except Exception as e:
                row = dict(cc=cc, slug=rec['act_slug'], detectors='none', xref=0, defs=0, lang=rec['lang'], note='error %s' % str(e)[:80])
            rows.append(row)
            print('xref %s %s: %s' % (cc, row['slug'], row['note'] or ('%d candidates, defs %d' % (row['xref'], row['defs']))), flush=True)
        fx.flush(); fd.flush()
    fx.close(); fd.close()
    with open('%s/li_parsed%s.tsv' % (COV, '' if suffix == '_li' else suffix), 'w', encoding='utf-8') as f:
        f.write('cc\tslug\tdetectors\txref_candidates\tdefs_candidates\tlang\tnote\n')
        for r in rows:
            f.write('%s\t%s\t%s\t%d\t%d\t%s\t%s\n' % (r['cc'], r['slug'], r['detectors'], r['xref'], r['defs'], r['lang'], r['note']))
    print('done: %d acts, %d parsed' % (len(rows), sum(1 for r in rows if r['detectors'] != 'none')))


if __name__ == '__main__':
    main()
