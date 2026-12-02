#!/usr/bin/env python3
"""li_unsplit.py (cov2): heading splitter v2 for whole-text acts (status unsplit in li_docs.*.jsonl) and OCR texts.
Styles added to li_convert's: inline headings (a capitalised Article/Art./Section/... N after a sentence end, not only at a line start), inline '§ N',
and French L/R/D numbering (L. 136-1; R*196-1; D. 241-7) which is split and kept as ids 'L136-1' but only used for the repealed-stub check.
usage: li_unsplit.py [--docs unsplit|ocr] [--limit N]
Writes corpus_li/<cc>/<slug>/art-<id>.md, coverage/li_docs.u.jsonl (records status split), candidates/{xref,defs}_li2.jsonl, coverage/li_parsed_u.tsv.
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
sys.path.insert(0, DETDIR); sys.path.insert(0, DETDIR); sys.path.insert(0, DETDIR + '/coverage')
import li_convert as L
import run_li
from draftlib import *
import xref

WORDC = r'(?:Article|Articles|Art\.?|Artikel|Artículo|Artigo|Articolo|Articolul|Section|Sec\.|Čl\.?|Člen|Članak|Član|Чл\.?|Cikk|Madde|Điều|Pasal|Regulation|Rule|Clause)'
INL = re.compile(r'(?<![\w§])' + WORDC + r'\s*' + L.NUM + L.SUF + r'\s*[.:\-–—]\s+(?=[A-ZÄÖÜÉÈÀÇ(«“"0-9])')
INL_PARA = re.compile(r'(?<![\w§])§{1,2}\s*' + L.NUM + L.SUF + r'(?=\s+[A-ZÄÖÜ(])')


def split2(t):
    style, provs = L.split_provisions(t)
    if len(provs) >= 5:
        return style, provs
    best = None
    for name, rx in (('inline-word', INL), ('inline-para', INL_PARA)):
        ms = [(m.start(), int(m.group(1)), (m.group(2) or '') if m.lastindex >= 2 else '') for m in rx.finditer(t)]
        if len(ms) < 5: continue
        items = [(n * 1000 + L.sufkey(s), i) for i, (_, n, s) in enumerate(ms)]
        keep, last = [], None
        for i in L.lis(items):
            k = items[i][0]
            if last is not None and k - last > 40000: continue
            keep.append(i); last = k
        if len(keep) >= 15 and (best is None or len(keep) > len(best[2])):
            best = (name, ms, keep)
    if not best: return None, []
    name, ms, keep = best
    out = []
    for a, i in enumerate(keep):
        s = ms[i][0]; e = ms[keep[a + 1]][0] if a + 1 < len(keep) else len(t)
        n, suf = ms[i][1], ms[i][2]
        out.append((str(n) + ('-' + suf if suf.isdigit() else suf.lower()), t[s:e].strip()[:1000000]))
    return name, out


def main():
    a = sys.argv[1:]
    mode = a[a.index('--docs') + 1] if '--docs' in a else 'unsplit'
    src = []
    for f in sorted(glob.glob(DETDIR + '/coverage/li_docs.*.jsonl')):
        if f.endswith('.u.jsonl'): continue
        for l in open(f, encoding='utf-8'):
            o = json.loads(l)
            if o['status'] == 'unsplit': src.append(o)
    recs = []
    for o in src:
        t = open('%s/corpus_li/%s/%s.txt' % (DETDIR, o['cc'], o['act_slug']), encoding='utf-8', errors='replace').read()
        if o['lang'] in ('ja', 'zh'): continue
        style, provs = split2(t)
        if len(provs) < 15: continue
        slug = o['act_slug'].split('/', 1)[1] + '_s2'
        d = '%s/corpus_li/%s/%s' % (DETDIR, o['cc'], slug)
        os.makedirs(d, exist_ok=True)
        for pid, body in provs:
            open('%s/art-%s.md' % (d, pid), 'w', encoding='utf-8').write('# %s\n%s\n' % (pid, body))
        r = dict(o, status='split', act_slug=slug, nprov=len(provs), reason='split by %s markers (cov2 splitter v2)' % style, supersedes=o['act_slug'])
        recs.append(r)
    with open(DETDIR + '/coverage/li_docs.u.jsonl', 'w', encoding='utf-8') as f:
        for r in recs: f.write(json.dumps(r, ensure_ascii=False) + '\n')
    print('split2: %d of %d unsplit docs reach 15 provisions' % (len(recs), len(src)), flush=True)
    run_li.lower_priority()
    fx = open(DETDIR + '/candidates/xref_li2.jsonl', 'w', encoding='utf-8'); fd = open(DETDIR + '/candidates/defs_li2.jsonl', 'w', encoding='utf-8')
    rows = []
    for r in recs:
        try: row = run_li.run_act(r['cc'], r, fx, fd, None)
        except Exception as e: row = dict(cc=r['cc'], slug=r['act_slug'], detectors='none', xref=0, defs=0, lang=r['lang'], note='error %s' % str(e)[:80])
        rows.append(row)
        print('xref %s %s: %s' % (r['cc'], row['slug'], row['note'] or '%d candidates, defs %d' % (row['xref'], row['defs'])), flush=True)
    fx.close(); fd.close()
    with open(DETDIR + '/coverage/li_parsed_u.tsv', 'w', encoding='utf-8') as f:
        f.write('cc\tslug\tdetectors\txref_candidates\tdefs_candidates\tlang\tnote\n')
        for r in rows: f.write('%s\t%s\t%s\t%d\t%d\t%s\t%s\n' % (r['cc'], r['slug'], r['detectors'], r['xref'], r['defs'], r['lang'], r['note']))
    print('done', sum(1 for r in rows if r['detectors'] != 'none'), 'parsed')


if __name__ == '__main__':
    main()
