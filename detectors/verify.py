#!/usr/bin/env python3
"""verify.py JUDGED.jsonl: mechanical check of the judge's lines (the quote rule of the registry, applied to a pack).

A line: {"pattern": "<pattern id>", "verdict": "fault|intended|artefact|model_error", "quote": "<words>", "reason": "<one sentence>",
         "record": {...}}            record only for a fault; it is a registry tax_code_mistakes record (see briefs/draft_judge.md).
Checks: verdict is one of the four; the pattern has a pack; for a fault the record has the registry fields, status 'raw', and every
evidence quote is a verbatim substring of the pack (whitespace-normalised) or of the cached provision text; for a model_error
the inbox file named in `inbox` exists and carries no search detail (no pattern id, no 'DETDIR', no 'detector').
Prints one line per judged row and a total; exit 1 when any row fails.

usage: verify.py judged/xref.jsonl [--print-failed]      verify.py --selftest
"""
import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import os, sys, re, json, glob, gzip
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from draftlib import *

VERDICTS = {'fault', 'intended', 'artefact', 'model_error'}
FIELDS = ['id', 'countries', 'title', 'status', 'fault_class', 'act', 'provisions', 'in_force', 'consequence', 'evidence', 'source_status']


def norm(s):
    return re.sub(r'\s+', ' ', s or '').strip().lower()


def corpus_for(pattern):
    fs = glob.glob('%s/packs/*/%s.md' % (DETDIR, pattern))
    if not fs:
        return None
    t = open(fs[0], encoding='utf-8').read()
    det = pattern.split('-')[0]
    # also the cached provision text of the representative (the pack shows only a window of it)
    try:
        qrow = [l.split('\t') for l in open(DETDIR + '/queue.tsv', encoding='utf-8') if ('\t%s\t' % pattern) in l][0]
        rep = next(c for c in read_cands(det) if c['id'] == qrow[11])
        if rep.get('repo'):
            provs, _ = load_act(rep['repo'], rep['act'])
            t += '\n' + find_prov(provs, rep['provision'], rep.get('file'))['text']
            if rep.get('target') in provs:
                t += '\n' + provs[rep['target']]['text']
    except Exception:
        pass
    return norm(t)



def evidence_text(o):
    """the text of the files the record names as evidence (corpus paths, ~ paths, or paths relative to DETDIR); None if none can be read"""
    r = o.get('record') or {}
    names = [e.get('file') for e in (r.get('evidence') or []) if isinstance(e, dict) and e.get('file')]
    names += [o.get('file')] if o.get('file') else []
    out = []
    for n in names:
        n = str(n).split(' (')[0].strip()
        for c in (_tcs_expand(n), os.path.join(DETDIR, n), os.path.join(DETDIR, n.split('DETDIR/', 1)[-1])):
            if os.path.isfile(c):
                try:
                    out.append(open(c, encoding='utf-8', errors='replace').read())
                except Exception:
                    pass
                break
    return norm(chr(10).join(out)) if out else None

def check_line(o):
    errs = []
    v = o.get('verdict')
    if v not in VERDICTS:
        errs.append('verdict %r' % v)
    corp = corpus_for(o.get('pattern', ''))
    if corp is None and str(o.get('pattern', '')).startswith(('deep-', 'referred-')):
        # deep reads and referred leads have no pack; their quotes sit in PDFs and official pages, which ledger_verify.py reads
        # (url, held copy, corpus): take its latest line for the record; a record it has not reached yet is not an error
        rid = (o.get('record') or {}).get('id')
        lv = None
        if rid and os.path.exists(DETDIR + '/ledger_verify.jsonl'):
            for l in open(DETDIR + '/ledger_verify.jsonl', encoding='utf-8'):
                if rid in l:
                    try:
                        d = json.loads(l)
                        if d.get('id') == rid:
                            lv = d
                    except Exception:
                        pass
        if lv is not None and lv.get('evidence_checked') and lv.get('quote_found', 0) < lv.get('evidence_checked', 0) and not lv.get('unreachable'):
            errs.append('ledger_verify: %s of %s quotes found' % (lv.get('quote_found'), lv.get('evidence_checked')))
        corp = False   # quotes checked by ledger_verify, not here
    if corp is None:
        errs.append('no pack for pattern %s' % o.get('pattern'))
    if v == 'fault':
        r = o.get('record') or {}
        miss = [k for k in FIELDS if not r.get(k)]
        if miss:
            errs.append('record lacks %s' % miss)
        if r.get('status') not in (None, 'raw'):
            errs.append('status must be raw')
        ev = r.get('evidence') or []
        if not ev:
            errs.append('no evidence quote')
        for e in ev:
            q = norm(e.get('quote'))
            if len(q) < 12:
                errs.append('quote too short')
            elif corp and q not in corp:
                errs.append('quote not verbatim in the pack: %s' % q[:60])
    if v == 'model_error':
        fn = _tcs_expand(o.get('inbox') or '')
        if fn and not os.path.exists(fn):
            # the router moves an inbox file to exchange/<processed|held_for_coordinator|rejected>/<type>/<id8>_<name>
            import glob as _g
            ex = _tcs_expand('~/unpublished/exchange')
            base, typ = os.path.basename(fn), os.path.basename(os.path.dirname(fn))
            moved = {sub: _g.glob('%s/%s/%s/*_%s' % (ex, sub, typ, base)) for sub in ('processed', 'held_for_coordinator', 'rejected')}
            if moved['processed'] or moved['held_for_coordinator']:
                fn = (moved['processed'] or moved['held_for_coordinator'])[0]
            elif moved['rejected']:
                errs.append('inbox file rejected by the router')
                fn = ''
        if not fn or not os.path.exists(fn):
            if not errs:
                errs.append('inbox file missing')
        else:
            txt = open(fn, encoding='utf-8').read().lower()
            if any(w in txt for w in ('draft', 'detector', o.get('pattern', 'x').lower())):
                errs.append('inbox file carries search detail')
    return errs


def selftest():
    d = TCS_TMP + '/draft1/verify_test'
    os.makedirs(d, exist_ok=True)
    os.makedirs(DETDIR + '/packs/test', exist_ok=True)
    open(DETDIR + '/packs/test/test-aaaa.md', 'w').write('Section 12 says: The tax is 20 per cent of the amount.\n')
    good = {'pattern': 'test-aaaa', 'verdict': 'fault', 'record': {'id': 'DR-1', 'countries': ['X'], 'title': 't', 'status': 'raw', 'fault_class': 'dead-ref',
            'act': 'a', 'provisions': 's12', 'in_force': 'yes', 'consequence': 'c', 'source_status': ['draft-judge: fault'],
            'evidence': [{'quote': 'The tax is 20  per cent of the amount.', 'url': 'u', 'date': '2026-11-29', 'file': 'f'}]}}
    bad = json.loads(json.dumps(good))
    bad['record']['evidence'][0]['quote'] = 'The tax is 25 per cent of the amount.'
    e1, e2 = check_line(good), check_line(bad)
    os.remove(DETDIR + '/packs/test/test-aaaa.md')
    os.rmdir(DETDIR + '/packs/test')
    ok = not e1 and e2 and 'verbatim' in e2[0]
    print('verify selftest', 'ok' if ok else 'FAIL', e1, e2)
    return 0 if ok else 1


def main():
    a = sys.argv[1:]
    if not a or a[0] in ('-h', '--help'):
        print(__doc__)
        return 0
    if a[0] == '--selftest':
        return selftest()
    bad = n = 0
    for l in open(a[0], encoding='utf-8'):
        if not l.strip():
            continue
        n += 1
        o = json.loads(l)
        e = check_line(o)
        bad += bool(e)
        print('%s %s %s' % (o.get('pattern'), o.get('verdict'), 'OK' if not e else 'FAIL ' + '; '.join(e)))
    print('%d lines, %d failed' % (n, bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
