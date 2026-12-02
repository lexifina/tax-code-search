#!/usr/bin/env python3
"""pack.py <row>: writes packs/<detector>/<pattern>.md, the evidence pack a reviewer reads (at most 6 KB).

<row> is a rank from queue.tsv, a pattern id, or `--top N` (packs for the N best rows, `--detector D` restricts them).
A pack holds: the pattern and its size, the representative's evidence span, the provision text, the target or conflicting text, the
history lines, up to 8 other members, and where the Lean model of the country names the provision. It never holds more than
the judge needs; the judge decides in 1-2 calls among FAULT / INTENDED / ARTEFACT / MODEL_ERROR (briefs/draft_judge.md).

usage: pack.py 12 | pack.py xref-1a2b3c4d5e6f | pack.py --top 20 [--detector xref] [--print]
"""
import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import os, sys, re, json, glob, difflib, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from draftlib import *

LIMIT = 6000


def clip(s, n):
    s = s.strip()
    return s if len(s) <= n else s[:n - 12].rstrip() + ' [...cut]'


def load_row(sel):
    rows = [l.rstrip('\n').split('\t') for l in open(DETDIR + '/queue.tsv', encoding='utf-8')]
    hdr = rows[0]
    for r in rows[1:]:
        d = dict(zip(hdr, r))
        if d['rank'] == sel or d['pattern'] == sel:
            return d
    raise SystemExit('no such row: %s' % sel)


def members(pattern):
    for l in open(DETDIR + '/patterns.jsonl', encoding='utf-8'):
        o = json.loads(l)
        if o['pattern'] == pattern:
            return o
    return {'members': []}


def window(text, span, n):
    """the part of text around the evidence span (the span's first 40 characters locate it)."""
    t = re.sub(r'[ \t]+', ' ', text)
    k = t.find(span[:40]) if span else -1
    if k < 0 and span:
        k = re.sub(r'\s+', ' ', t).find(span[:40])
    if k < 0:
        return clip(t, n)
    a = max(0, k - n // 3)
    return clip(t[a:a + n], n)


def lean_refs(cc, pid, n=3):
    num = re.match(r'\d+', pid)
    if not num:
        return ''
    suf = re.sub(r'^\d+', '', pid)
    rx = re.compile(r'(§|art\.?|artículo|artigo|article|artikel|section|članak|člen)\s*0*%s\s*%s\b' % (num.group(0), re.escape(suf)), re.I)
    dirs = glob.glob('%s/unpublished/*/%s/lean' % (HOME, cc.lower())) + glob.glob('%s/unpublished/calculator/*/%s/lean' % (HOME, cc.lower()))
    out = []
    for d in dirs:
        for fn in glob.glob(d + '/**/*.lean', recursive=True):
            if re.search(r'backup|/bak|before|tmp', fn):
                continue
            try:
                for i, l in enumerate(open(fn, encoding='utf-8', errors='replace'), 1):
                    if rx.search(l):
                        out.append('%s:%d: %s' % (fn.replace(HOME, '~').split('/lean/')[-1], i, clip(l.strip(), 150)))
                        if len(out) >= n:
                            return '\n'.join(out)
            except Exception:
                pass
    return '\n'.join(out)


def history(repo, path, n=5):
    out = git(repo, 'log', '-%d' % n, '--format=%h %ad %s', '--date=short', '--', path).decode('utf-8', 'replace')
    return '\n'.join(clip(l, 130) for l in out.splitlines())


def show_diff(a, b, n=10):
    d = [l for l in difflib.unified_diff(a.splitlines(), b.splitlines(), lineterm='', n=0) if not l.startswith(('---', '+++', '@@'))]
    return '\n'.join(clip(l, 160) for l in d[:n])


def source_line(rep):
    """for a corpus repo (corpus:, corpus_li:, corpus_found): where the text came from, read from the repo's PROVENANCE.tsv (fix1, 29 Nov 2026)"""
    repo = rep.get('repo') or ''
    try:
        root = corpus_root(repo)
        rows = [l.rstrip(chr(10)).split(chr(9)) for l in open(root + '/PROVENANCE.tsv', encoding='utf-8', errors='replace')]
    except Exception:
        return 'no PROVENANCE.tsv for %s' % repo
    h = rows[0]
    act = rep.get('act') or ''
    for r in rows[1:]:
        d = dict(zip(h, r))
        pth = d.get('path', '')
        if pth.startswith(act + '/') or os.path.splitext(pth)[0] == act or act in pth:
            return clip('Source (corpus, current text only, no amendment history): %s | official url: %s | date: %s | note: %s' % (
                d.get('act_title', ''), d.get('official_source_url') or 'not recorded', d.get('source_date') or '?', d.get('versions_note', '')), 420)
    return 'Source: %s (act not listed in PROVENANCE.tsv)' % repo


def build(row):
    det = row['detector']
    mem = members(row['pattern'])
    cands = {c['id']: c for c in read_cands(det)}
    rep = cands[row['rep_id']]
    others = [cands[i] for i in mem['members'] if i in cands and i != rep['id']]
    B = []
    B.append(('head', 500, '# Pack %s\n%s | %s | %s | pattern size %s (%s jurisdictions) | score %s\nFlagged: %s\nAct: %s %s | version %s | provision %s' % (
        row['pattern'], det, row['kind'], rep['jurisdiction'], row['group_size'], row['jurisdictions'], row['score'], rep['why'],
        rep['act'], ('| ' + rep.get('act_title', '')) if rep.get('act_title') else '', rep.get('version_date'), rep['provision'])))
    B.append(('span', 650, '## Evidence span (verbatim)\n' + clip(rep['evidence_span'], 650)))
    if det in ('xref', 'defs', 'repealcite'):
        if det == 'repealcite' and rep.get('source_path') and 'citer_text' in rep:
            # repeal3 (30 Nov 2026): a flat text of a reader read in place (/tmp may not last): the citer's and the stub's text are carried in the candidate
            t = rep['target']
            tsub = ('(' + rep['target_sub'] + ')') if rep.get('target_sub') else ''
            B.append(('prov', 1700, '## Citing provision %s (text embedded from the reader file)\n%s' % (rep['provision'], window(rep['citer_text'].split(chr(10), 1)[-1], rep['evidence_span'], 1700))))
            B.append(('target', 1500, '## Target %s%s as the act holds it (subkind %s)%s\nStub text: %s\nProvision %s in full:\n%s' % (t, tsub, rep.get('subkind'), ' | the stub names a successor (check)' if rep.get('successor_note') else '',
                      clip(rep.get('stub_text') or rep.get('target_info') or '', 300), t, clip((rep.get('stub_provision_text') or '').split(chr(10), 1)[-1], 900))))
            B.append(('others', 350, '## Other members (provision -> target)\n' + '; '.join('%s->%s%s' % (o['provision'], o['target'], ('(' + o['target_sub'] + ')') if o.get('target_sub') else '') for o in others[:12])))
            B.append(('hist', 450, '## Source\nofficial url: %s\ntext read in place from the reader file %s (not a held corpus; no amendment history); jurisdiction %s' % (rep.get('official_url') or 'not recorded by the reader', rep['source_path'], rep['jurisdiction'])))
            B.append(('lean', 300, '## Where the Lean model names it\n' + (lean_refs(rep['jurisdiction'], rep['provision']) or 'no reference to this provision found in the country model sources')))
            B.append(('foot', 450, '## Decide\nFAULT (drafting fault: say what a reader cannot do or know, money effect if any) | INTENDED | ARTEFACT (corpus or parsing) | MODEL_ERROR (model differs from the law). Quote the statute words verbatim from this pack. Format: briefs/draft_judge.md.'))
            return B
        provs, st = load_act(rep['repo'], rep['act'])
        B.append(('prov', 1500, '## Provision %s text (%s)\n%s' % (rep['provision'], rep['file'], window(find_prov(provs, rep['provision'], rep.get('file'))['text'], rep['evidence_span'], 1500))))
        if det == 'repealcite':
            # repeal1 (30 Nov 2026): a live provision citing a provision the act itself shows as repealed
            t = rep['target']
            tsub = ('(' + rep['target_sub'] + ')') if rep.get('target_sub') else ''
            if rep.get('target_act'):      # repeal2: a cross-act reference; the stub is in the named act, not in this one
                tsub = tsub + ' of the OTHER act "%s" (%s, named in the text as "%s")' % (rep.get('target_act_title') or rep['target_act'], rep['target_act'], rep.get('target_named_as'))
            B.append(('target', 800, '## Target %s%s as the act holds it (%s): %s\nSubkind: %s%s' % (t, tsub, rep.get('stub_file') or 'stated in the act',
                      clip(rep.get('stub_text') or rep.get('target_info') or '', 500), rep.get('subkind'), ' | the stub names a successor (check)' if rep.get('successor_note') else '')))
            B.append(('others', 450, '## Other members (provision -> target)\n' + '; '.join('%s->%s%s' % (o['provision'], o['target'], ('(' + o['target_sub'] + ')') if o.get('target_sub') else '') for o in others[:12])))
        elif det == 'xref':
            t = rep['target']
            if t in provs:
                B.append(('target', 800, '## Target %s exists; its text\n%s' % (t, clip(provs[t]['text'], 800))))
            else:
                num = int(re.match(r'\d+', t).group(0)) if re.match(r'\d+', t) else 0
                near = sorted((i for i in provs if re.match(r'\d+', i) and abs(int(re.match(r'\d+', i).group(0)) - num) <= 2),
                              key=lambda i: (int(re.match(r'\d+', i).group(0)), i))
                B.append(('target', 800, '## Target %s is not a provision of the act. Why: %s\nNeighbouring provisions held: %s\n%s' % (
                    t, rep['target_info'] or 'no deletion in the history', ', '.join(near) or 'none',
                    '\n'.join('  %s: %s' % (i, clip(provs[i]['text'].split('\n', 1)[0], 90)) for i in near[:5]))))
            B.append(('others', 450, '## Other members (provision -> target)\n' + '; '.join('%s->%s' % (o['provision'], o['target']) for o in others[:12])))
        else:
            B.append(('others', 450, '## Other members\n' + '; '.join(o['why'][:70] for o in others[:6])))
            tm = re.search(r'"(.+)"', rep['why'])
            if tm:
                t = tm.group(1).lower()[:8]
                hits = [i for i, p in provs.items() if t in p['text'].lower()]
                B.append(('target', 400, '## Occurrences of the term stem "%s" in the act: %d provisions %s' % (t, len(hits), hits[:8])))
        if str(rep['repo']).startswith('corpus'):
            B.append(('hist', 500, '## Source of %s' % rep['file'] + chr(10) + source_line(rep)))
        else:
            B.append(('hist', 500, '## History of %s\n%s' % (rep['file'], history(rep['repo'], rep['file'] if '/' in rep['file'] else rep['act'] + '/' + rep['file']))))
        B.append(('lean', 450, '## Where the Lean model names it\n' + (lean_refs(rep['jurisdiction'], rep['provision']) or 'no reference to this provision found in the country model sources')))
    elif det == 'collide':
        bl = rep['blobs']
        txt = {k: blob_text(rep['repo'], v) for k, v in bl.items()}
        if all(v is not None for v in (txt['first_old'], txt['first_new'], txt['second_new'])):
            B.append(('diff', 1800, '## First amendment (%s) changed:\n%s\n## Second amendment (%s) then changed:\n%s\n## Lines the first added that the second removed:\n%s' % (
                rep['commits'][0][:9], show_diff(txt['first_old'], txt['first_new']), rep['commits'][1][:9], show_diff(txt['first_new'], txt['second_new']),
                '\n'.join(l for l in show_diff(txt['first_new'], txt['second_new'], 40).splitlines() if l.startswith('-'))[:500] or 'none')))
        else:
            B.append(('diff', 600, '## Texts are not held in the local clone (blobs missing): only the two commit subjects can be judged.'))
        B.append(('hist', 700, '## History of %s\n%s' % (rep['file'], history(rep['repo'], rep['file']))))
        B.append(('others', 450, '## Same pair on other provisions: %d\n%s' % (len(others), ', '.join(o['provision'] for o in others[:25]))))
    elif det == 'bands':
        rows_ = rep['rows']
        tr = '\n'.join('  %s' % r for r in rows_)
        exp = ''
        if len(rows_[0]) == 3:
            e = []
            for i in range(1, len(rows_)):
                for sc in (10000, 100, 1000):
                    pass
                e.append('row %d: printed cumulative %s, rates above give %s' % (i, rows_[i][1], round(rows_[i - 1][1] + rows_[i - 1][2] * (rows_[i][0] - rows_[i - 1][0]) / 10000, 2)))
            exp = '\nRecomputed with rate/10000 (rate in basis points): ' + '; '.join(e[:8])
        src = ''
        fn, _, ln = rep['file'].replace('~', HOME).rpartition(':')
        try:
            ls = open(fn, encoding='utf-8', errors='replace').read().splitlines()
            src = '\n'.join(ls[max(0, int(ln) - 2):int(ln) + 8])
        except Exception:
            pass
        B.append(('table', 1800, '## Table %s (%d rows; columns lower bound, [cumulative], rate)\n%s%s' % (rep['provision'], rep['n_rows'], tr, exp)))
        B.append(('src', 1300, '## Model source %s\n%s' % (rep['file'], src)))
        B.append(('others', 400, '## Same kind in other tables: %d\n%s' % (len(others), '; '.join('%s %s' % (o['jurisdiction'], o['provision']) for o in others[:10]))))
    elif det == 'marginal' and (rep.get('repro') or {}).get('profile'):
        sys.path.insert(0, DETDIR)
        from wide_pack import wide_sections
        B.extend(wide_sections(rep, others, DETDIR, HOME))
    elif det == 'marginal':
        sys.path.insert(0, DETDIR)
        import marginal as M
        r = rep['repro']
        tree = '%s/unpublished/calculator/search/CLUSTER/bundles/%s/tree' % (HOME, r['bundle'])
        os.makedirs(TCS_TMP + '/draft1/run', exist_ok=True)
        ws = [r['wages'][0] + (r['wages'][1] - r['wages'][0]) * k / 8 for k in range(9)]
        pts = M.sweep(M.cmd_for(tree, r['country']), r['country'], ws)
        tr = '\n'.join('  wages %.0f -> take-home %.0f (tax+social %.0f)' % (w, n, w - n) for w, n, _ in pts)
        B.append(('sweep', 1500, '## Model sweep, one adult age 45, wages only (%s)\n%s\nReproduce: KIT/probe.py with country %s, adults [{"age":45,"wages":W}], W in %s' % (
            rep['currency'], tr, r['country'], [round(w) for w in r['wages']])))
        B.append(('others', 500, '## Same kind in other countries/intervals: %d\n%s' % (len(others), '; '.join('%s %s' % (o['jurisdiction'], clip(o['evidence_span'], 60)) for o in others[:8]))))
        B.append(('hint', 600, '## Check against the law\nA marginal rate over 100 %% is usually a benefit cliff (income-tested benefit, surtax threshold, rate applied to the whole income). Find the provision that creates it (the head with the jump), quote it, and say whether the cliff is written in the law or comes from the model.'))
    elif det == 'referred':
        lt = ''
        try:
            lt = open(rep['law_file'], encoding='utf-8', errors='replace').read()
        except Exception:
            pass
        B.append(('law', 1600, '## Law text held (%s)' % rep.get('law_file', '') + chr(10) + (clip(lt, 1600) or 'file not readable')))
        B.append(('who', 500, '## Affected: %s | money: %s %s | source: %s' % (rep.get('who_affected'), rep.get('money_usd'), rep.get('money_basis'), rep.get('source'))))
    elif det == 'numbers':
        # num1 (29 Nov 2026): a model amount against the provision it cites
        B.append(('claim', 900, '## Model parameter %s = %s (stated %s at scale %s) in %s:%s\nModel comment: %s\nQuoted by the model: %s' % (
            rep.get('parameter'), rep.get('model_expr'), rep.get('stated_value'), rep.get('scale'), str(rep.get('model_file', '')).split('/lean/')[-1],
            rep.get('model_line'), clip(rep.get('model_comment', ''), 500), clip(rep.get('model_quote') or '(no quotation)', 250))))
        try:
            provs, st = load_act(rep['repo'], rep['act'])
            ptxt = find_prov(provs, rep['provision'], rep.get('file'))['text']
        except Exception:
            ptxt = rep['evidence_span']
        B.append(('prov', 1700, '## Provision %s of %s (text year %s, source date %s)\nNumbers in it: %s\n%s' % (
            rep['provision'], rep['act'], rep.get('text_year') or '?', rep.get('version_date'),
            ', '.join('%g' % x for x in (rep.get('provision_number') or rep.get('provision_numbers') or [])[:24]),
            window(ptxt, rep['evidence_span'], 1500))))
        B.append(('years', 350, '## Years: model file year %s; laws named in the comment %s; version label in the comment: %s; the text is held as current text only (no amendment history).' % (
            rep.get('model_year') or '?', rep.get('law_years_in_comment') or 'none',
            'yes (the model quotes a labelled version: probably not an error)' if rep.get('version_labelled') else 'no')))
        B.append(('hist', 450, '## Source of %s\n%s' % (rep['file'], source_line(rep))))
        B.append(('others', 400, '## Same provision, other parameters: %d\n%s' % (
            len(others), '; '.join('%s %s -> %s' % (o.get('parameter'), o.get('stated_value'), o.get('provision_number') or 'absent') for o in others[:8]))))
    elif det == 'amend':
        # amend1 (29 Nov 2026): the amending instruction as printed, the principal text it is checked against (dates both), and the target provision
        B.append(('instr', 700, '## The amending instruction (verbatim, from %s, dated %s)\n%s' % (rep['act'], rep.get('amending_date') or '?', clip(rep.get('instruction') or '', 700))))
        txt = ''
        try:
            sys.path.insert(0, DETDIR)
            import amend as _am
            if rep.get('principal_fs'):
                P_ = _am.Principal(rep['principal'], _am.read_any(rep['principal_fs']), None, '')
                sm = re.search(r's\. (\d+[A-Z]{0,3})', rep['provision'])
                if sm and P_.region(sm.group(1)):
                    txt = _am.re.sub(r'\s+', ' ', P_.region(sm.group(1)))
        except Exception:
            txt = ''
        B.append(('target', 1100, '## Principal text checked: %s (version %s)%s' % (rep.get('principal') or 'none held', rep.get('principal_date') or 'undated',
                 ('\n' + clip(txt, 1000)) if txt else '\n(provision text not shown: the evidence span above is the cited text)')))
        B.append(('others', 450, '## Same pattern, other rows (%d)\n%s' % (len(others), '; '.join('%s: %s' % (o['provision'][-18:], o['why'][:60]) for o in others[:5]))))
    elif det == 'lang':
        B.append(('lang', 2400, '## Both versions\n' + clip(rep['evidence_span'], 700) + '\n' + '; '.join(o['why'][:80] for o in others[:6])))
    B.append(('foot', 450, '## Decide\nFAULT (drafting fault: say what a reader cannot do or know, money effect if any) | INTENDED | ARTEFACT (corpus or parsing) | MODEL_ERROR (model differs from the law). Quote the statute words verbatim from this pack. Format: briefs/draft_judge.md.'))
    return B


def assemble(B):
    out = []
    left = LIMIT - 40
    for name, quota, text in B:
        t = clip(text, min(quota, max(left, 120)))
        out.append(t)
        left -= len(t.encode('utf-8')) + 2
    s = '\n\n'.join(out)
    while len(s.encode('utf-8')) > LIMIT:
        s = s[:-200]
    return s + '\n'


def main():
    a = sys.argv[1:]
    if not a or a[0] in ('-h', '--help'):
        print(__doc__)
        return 0
    lower_priority()
    rows = [l.rstrip('\n').split('\t') for l in open(DETDIR + '/queue.tsv', encoding='utf-8')]
    hdr = rows[0]
    if a[0] == '--top':
        n = int(a[1])
        det = a[a.index('--detector') + 1] if '--detector' in a else None
        sel = [dict(zip(hdr, r)) for r in rows[1:] if not det or r[hdr.index('detector')] == det][:n]
    else:
        sel = [load_row(a[0])]
    for row in sel:
        s = assemble(build(row))
        d = '%s/packs/%s' % (DETDIR, row['detector'])
        os.makedirs(d, exist_ok=True)
        fn = '%s/%s.md' % (d, row['pattern'])
        open(fn, 'w', encoding='utf-8').write(s)
        print('%s  %d bytes' % (fn.replace(HOME, '~'), len(s.encode('utf-8'))))
        if '--print' in a:
            print(s)
    return 0


if __name__ == '__main__':
    sys.exit(main())
