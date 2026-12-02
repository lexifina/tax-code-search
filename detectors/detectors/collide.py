#!/usr/bin/env python3
"""collide: two different amendments that change the same provision with the same effective date (commit index).

In the lexifina law repos each commit is one amending act applied on its effective date (subject names the amending act). For each
tax act, `git log --raw` lists the files each commit changed with the blob before and after. A candidate is a file changed by two or
more commits of the same date whose subjects name different amending acts:
  same-day-revert    the later commit's new blob equals the earlier commit's old blob (the second amendment undoes the first)
  same-day-overlap   both change the file and end in different blobs (kept only when the blobs are not held: unverified)
  same-day-lost-edit both change the file and, in the held texts, lines the first added are gone after the second
Needs commits and trees only, so it runs on blobless clones; the pack shows the two texts when the blobs are held.
Writes candidates/collide.jsonl.

usage: collide.py [--repos finland-law,austria-law] [--maxacts 150] [--out PATH]      collide.py --selftest
"""
import os, sys, re, json, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from draftlib import *

DEFAULT_REPOS = ['finland-law', 'austria-law', 'croatia-law', 'denmark-law', 'france-law', 'portugal-law', 'spain-law', 'czechia-law',
                 'slovenia-law', 'slovakia-law', 'poland-law', 'estonia-law', 'sweden-law', 'switzerland-law', 'germany-law',
                 'united-kingdom-law', 'new-zealand-law', 'malta-law', 'argentina-law', 'chile-law', 'japan-law', 'italy-law']


def amender(subject):
    m = re.search(r'(?:as amended by|BGBl\.? ?(?:I|II)? ?Nr\.?|SFS|Sl\.|Dz\.U\.|n[º°o]\.?|Lov nr\.?|LOI n°|loi n°)\s*([\w./-]+)', subject)
    return m.group(1) if m else re.sub(r'\s+', ' ', subject)[:60]


def parse_log(out):
    commits = []
    cur = None
    for l in out.splitlines():
        if l.startswith('@@'):
            h, d, s = (l[2:].split('|', 2) + ['', ''])[:3]
            cur = {'h': h, 'date': d, 'subject': s, 'files': {}}
            commits.append(cur)
        elif l.startswith(':') and cur is not None:
            meta, _, fn = l.partition('\t')
            m = meta.split()
            if len(m) >= 5 and m[4][0] in 'MA':
                cur['files'][fn.strip()] = (m[2], m[3], m[4][0])
    return commits


def candidates(commits):
    by = {}
    for c in commits:
        for fn, (old, new, st) in c['files'].items():
            by.setdefault((c['date'], fn), []).append((c, old, new))
    for (d, fn), L in by.items():
        subs = {amender(c['subject']) for c, _, _ in L}
        if len(L) < 2 or len(subs) < 2:
            continue
        L = sorted(L, key=lambda x: commits.index(x[0]), reverse=True)  # oldest first (git log is newest first)
        (c1, o1, n1), (c2, o2, n2) = L[0], L[-1]
        kind = 'same-day-revert' if n2 == o1 and o1 != n1 else ('same-day-overlap' if n1 != n2 else None)
        if kind:
            yield d, fn, kind, c1, o1, n1, c2, o2, n2


def selftest():
    log = ('@@aaa|2026-01-01|Act (1/1), as amended by 5/2025\n:100644 100644 old1 new1 M\tx/par-1.md\n'
           '@@bbb|2026-01-01|Act (1/1), as amended by 6/2025\n:100644 100644 new1 old1 M\tx/par-1.md\n'
           '@@ccc|2025-01-01|Act (1/1), as amended by 4/2024\n:100644 100644 z y M\tx/par-2.md\n')
    got = [(k, fn) for d, fn, k, *_ in candidates(parse_log(log))]
    ok = got == [('same-day-revert', 'x/par-1.md')]
    print('collide selftest', 'ok' if ok else 'FAIL', got)
    return 0 if ok else 1


def main():
    a = sys.argv[1:]
    if '--help' in a or '-h' in a:
        print(__doc__)
        return 0
    if '--selftest' in a:
        return selftest()
    lower_priority()
    repos = a[a.index('--repos') + 1].split(',') if '--repos' in a else DEFAULT_REPOS
    maxacts = int(a[a.index('--maxacts') + 1]) if '--maxacts' in a else 150
    f = open(a[a.index('--out') + 1], 'w') if '--out' in a else open_out('collide')
    for repo in repos:
        if not os.path.isdir('%s/git/%s.git' % (GITLAW, repo)):
            continue
        cc = JURIS.get(repo, (repo.split('-')[0][:2].upper(), 'en'))[0]
        t0 = time.time()
        acts = tax_acts(repo)[:maxacts]
        n = 0
        for act in acts:
            if time.time() - t0 > 100:
                break
            try:
                out = git(repo, 'log', '--raw', '--no-renames', '--no-abbrev', '--format=@@%H|%ad|%s', '--date=short', '--', act['path'], timeout=60).decode('utf-8', 'replace')
            except Exception:
                continue
            for d, fn, kind, c1, o1, n1, c2, o2, n2 in candidates(parse_log(out)):
                held = True
                if kind == "same-day-overlap":
                    t0_, t1_, t2_ = (blob_text(repo, x) for x in (o1, n1, n2))
                    if None in (t0_, t1_, t2_):
                        held = False
                    else:
                        added = [l for l in t1_.splitlines() if l.strip() and l not in set(t0_.splitlines())]
                        gone = [l for l in added if l not in set(t2_.splitlines())]
                        if not added or not gone:
                            continue          # the second amendment kept every line the first one added: normal sequential application
                        kind = "same-day-lost-edit"
                pid = prov_id(fn) or fn
                span = 'Effective %s, %s: "%s" (%s) and "%s" (%s) both change this provision' % (
                    d, fn, c1['subject'][:90], c1['h'][:9], c2['subject'][:90], c2['h'][:9])
                emit(f, detector='collide', jurisdiction=cc, repo=repo, act=act['path'], act_title=(act.get('title') or '')[:90], provision=pid,
                     version_date=d, evidence_span=span, why='%s: two amendments on %s change %s' % (kind, d, pid), kind=kind, file=fn, text_held=held,
                     commits=[c1['h'], c2['h']], blobs={'first_old': o1, 'first_new': n1, 'second_old': o2, 'second_new': n2},
                     pattern_key='%s|%s|%s|%s' % (repo, act['path'], d, kind), tags=act.get('tags'))
                n += 1
        print('collide %s: %d acts scanned, %d candidates (%.0fs)' % (repo, len(acts), n, time.time() - t0))
    f.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
