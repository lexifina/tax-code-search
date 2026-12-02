#!/usr/bin/env python3
"""cluster.py: groups the candidates of every detector into patterns and writes the judge's queue.

A pattern is what one judgement settles: one act's renumbering leaving many dead references, one table error, one amending act's
same-day clash, one defined term. `pattern_key` of each candidate (set by its detector) is the grouping key; the queue holds ONE
representative per pattern.

score = money weight x (1 + log2 group size) x (1 + 0.5 x (jurisdictions in the group - 1))
  money weight: model detectors (marginal, bands) the model's own USD figure when there is one (capped at 100,000), else a prior
                by kind; text detectors a prior by kind x the heading of the act (income and VAT 1.0, social contributions 0.8,
                the rest 0.4). The prior is a proxy and the column money_basis says so.
Writes queue.tsv (rank, pattern id, detector, kind, jurisdiction, act, size, jurisdictions, score, money_usd, money_basis, rep id,
rep provision, why, evidence), patterns.jsonl (pattern id -> member ids) and prints a table by detector.

usage: cluster.py [--cands DIR] [--top N]
"""
import os, sys, re, json, math, collections, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from draftlib import *

KIND_W = {'absent-gap': 0.25, 'repealed-deleted': 3.0, 'repealed-stub': 2.0, 'absent': 1.0, 'defined-unused': 0.3, 'quoted-undefined': 0.3,
          'same-day-lost-edit': 3.0, 'same-day-revert': 3.0, 'same-day-overlap': 0.4, 'number-differs': 2.0,
          'cumulative-mismatch': 4.0, 'non-monotonic-threshold': 3.0, 'duplicate-threshold': 3.0, 'rate-drop': 0.8, 'quote-mismatch': 1.0,
          'cliff': 2.0, 'slope-over-100': 3.0, 'negative': 0.5,
          'search-cliff-in-law': 2.5, 'search-cliff-unread': 0.8, 'search-cliff-registry': 1.0, 'search-marginal': 2.5,
          'search-impossible-taxcode': 3.0, 'search-impossible-unread': 1.2, 'search-mechanism-survivor': 1.5, 'search-mechanism-taxcode': 3.0}
TAGMAP = {}
HEAD_W = {'INC': 1.0, 'VAT': 1.0, 'SSC': 0.8, 'WEALTH': 0.6, 'GEN': 0.4}


def heading_weight(c):
    tags = c.get('tags') or TAGMAP.get((c.get('repo'), c.get('act'))) or []
    if not tags:
        return 0.5
    return max(HEAD_W.get(t, 0.3) for t in tags)


def _rules():
    fn = DETDIR + '/auto_artefact_rules.json'
    if not os.path.exists(fn):
        return []
    return [dict(r, _rx=re.compile(r['regex'], re.I | re.S)) for r in json.load(open(fn))]


RULES = _rules()


def _judged():
    import glob
    out = set()
    for fn in glob.glob(DETDIR + '/judged/*.jsonl'):
        for l in open(fn, encoding='utf-8', errors='replace'):
            try:
                out.add(json.loads(l).get('pattern'))
            except Exception:
                pass
    return out


JUDGED = _judged()


def _noise2():
    """fix2: {candidate id: rule} from apply_noise2.py (detectors/noise2.py filters over the candidates already written)"""
    fn = DETDIR + '/noise2.json'
    try:
        return json.load(open(fn)) if os.path.exists(fn) else {}
    except Exception:
        return {}


NOISE2 = _noise2()


def kind_auto(c):
    """rule name when the candidate falls in a class the judges showed to be an artefact (auto_artefact_rules.json: detector, optional kind,
    regex tested on why + evidence_span + act). Such a row is written AUTO-artefact:<rule> and no reviewer rules on it."""
    for r in RULES:
        if c.get('jurisdiction') in r.get('jurisdiction_not', ()):
            continue      # fix1: a rule can name jurisdictions it must not hide
        if r.get('detector') in (None, c['detector']) and r.get('kind') in (None, c.get('kind')) and r['_rx'].search(
                ' '.join(str(c.get(k) or '') for k in ('why', 'evidence_span', 'act'))):
            return r['rule']
    return ''


def main():
    a = sys.argv[1:]
    if '--help' in a or '-h' in a:
        print(__doc__)
        return 0
    top = int(a[a.index('--top') + 1]) if '--top' in a else 0
    for r in inventory():
        for x in r['tax_acts_list']:
            TAGMAP[(r['repo'], x['path'])] = x.get('tags')
    for repo_ in (os.listdir(DETDIR + '/corpus') if os.path.isdir(DETDIR + '/corpus') else []):
        try:
            for x in json.load(open('%s/corpus/%s/META.json' % (DETDIR, repo_))).get('acts', []):
                TAGMAP[('corpus:' + repo_, x['path'])] = x.get('tags')
        except Exception:
            pass
    groups = collections.OrderedDict()
    inv_tags = {}
    for c in read_cands():
        groups.setdefault((c['detector'], c.get('pattern_key') or c['id']), []).append(c)
    rows = []
    with open(DETDIR + '/patterns.jsonl', 'w', encoding='utf-8') as pj:
        for (det, key), L in groups.items():
            pid = '%s-%s' % (det, cid(det, key))
            auto2 = ''
            L_all = L      # the old rules look at every member, also the ones noise2 drops
            if NOISE2 and det in ('defs', 'xref') and pid not in JUDGED:      # fix2: open patterns only; judged ones are never touched
                fl2 = [c for c in L if c['id'] in NOISE2]
                if fl2 and len(fl2) == len(L):
                    auto2 = NOISE2[fl2[0]['id']]
                elif fl2:
                    L = [c for c in L if c['id'] not in NOISE2]
            rep = max(L, key=lambda c: (c.get('confidence') == 'self', c.get('money_usd') or 0, c.get('text_held') is not False, -len(c['evidence_span'])))
            kind = rep.get('kind') or ''
            ju = {c['jurisdiction'] for c in L}
            if det in ('marginal', 'bands') and rep.get('money_usd'):
                money = min(100000.0, sum(c.get('money_usd') or 0 for c in L) / max(1, len(L)))
                basis = 'model USD'
                w = max(money, 10.0) / 100.0
            elif det == 'search_cliffs':
                reach = max([c.get('reach_rows') or c.get('reach_candidates') or c.get('reach_count') or c.get('reach_groups') or 0 for c in L] + [0])
                money = max([c.get('money_usd') or 0 for c in L] + [0]) or ''
                basis = 'search: reach %d, max saving USD' % reach
                w = KIND_W.get(kind, 0.5) * (1 + math.log10(1 + reach) / 2) * (heading_weight(rep) if rep.get('tags') else 0.7)
            else:
                money = ''
                basis = 'proxy (kind x heading)'
                w = KIND_W.get(kind, 0.5) * (heading_weight(rep) if det not in ('marginal', 'bands') else 1.0)
            ar = auto2 or next((kind_auto(c) for c in L_all if kind_auto(c)), '')
            if ar and pid not in JUDGED:
                kind = 'AUTO-artefact:' + ar
            score = w * (1 + math.log2(len(L))) * (1 + 0.5 * (len(ju) - 1))
            if det == 'referred':
                score += 1000000.0      # referred cases are ruled on first
            rows.append((score, pid, det, kind, rep['jurisdiction'], rep['act'], len(L), len(ju), money, basis, rep['id'], rep['provision'], rep['why'],
                         re.sub(r'\s+', ' ', rep['evidence_span'])[:160]))
            pj.write(json.dumps({'pattern': pid, 'detector': det, 'key': key, 'members': [c['id'] for c in L][:500], 'size': len(L)}) + '\n')
    rows.sort(key=lambda r: -r[0])
    # rank numbers are labels that never change: a pattern keeps the rank it was first given (queue_ranks.tsv); new patterns get the next
    # numbers. queue.tsv is written best score first (claim.py reads it in file order). Rewrites run under flock queue.lock (the caller).
    rf = DETDIR + '/queue_ranks.tsv'
    ranks = {}
    if os.path.exists(rf):
        for l in open(rf, encoding='utf-8'):
            p = l.rstrip(chr(10)).split(chr(9))
            if len(p) == 2:
                ranks[p[0]] = int(p[1])
    else:
        for l in (list(open(DETDIR + '/queue.tsv', encoding='utf-8'))[1:] if os.path.exists(DETDIR + '/queue.tsv') else []):
            p = l.split(chr(9))
            ranks[p[2]] = int(p[0])
    nxt = max(list(ranks.values()) or [0]) + 1
    for r in rows:
        if r[1] not in ranks:
            ranks[r[1]] = nxt
            nxt += 1
    with open(rf, 'w', encoding='utf-8') as f:
        for k, v in sorted(ranks.items(), key=lambda kv: kv[1]):
            f.write('%s' % k + chr(9) + '%d' % v + chr(10))
    # keep judged patterns (30 Nov): a nightly full re-run with newer noise filters or caps can drop a judged pattern's candidates;
    # its old queue row is carried over unchanged, so verdicts stay attached and nobody re-judges it under a new id.
    _judged = set()
    for _f in glob.glob(DETDIR + '/judged/*.jsonl'):
        for _l in open(_f, encoding='utf-8'):
            try:
                _judged.add(json.loads(_l).get('pattern'))
            except Exception:
                pass
    _new = {r[1] for r in rows}; _kept = []
    if os.path.exists(DETDIR + '/queue.tsv'):
        for _l in list(open(DETDIR + '/queue.tsv', encoding='utf-8'))[1:]:
            _c = _l.rstrip(chr(10)).split(chr(9))
            if len(_c) > 3 and _c[2] in _judged and _c[2] not in _new:
                _kept.append(_l if _l.endswith(chr(10)) else _l + chr(10))
    with open(DETDIR + '/queue.tsv', 'w', encoding='utf-8') as f:
        f.write('rank\tscore\tpattern\tdetector\tkind\tjurisdiction\tact\tgroup_size\tjurisdictions\tmoney_usd\tmoney_basis\trep_id\trep_provision\twhy\tevidence\n')
        for r in rows:
            f.write('%d\t%.2f\t%s\n' % (ranks[r[1]], r[0], '\t'.join(str(x).replace('\t', ' ') for x in r[1:])))
        for _l in _kept:
            f.write(_l)
    cnt = collections.Counter()
    pat = collections.Counter()
    for r in rows:
        pat[r[2]] += 1
        cnt[r[2]] += r[6]
    print('%-9s %10s %9s' % ('detector', 'candidates', 'patterns'))
    for d in sorted(pat):
        print('%-9s %10d %9d' % (d, cnt[d], pat[d]))
    print('queue.tsv: %d patterns' % len(rows))
    for r in rows[:top]:
        print('%6.1f %-22s %-8s %-18s %-3s size %-4d %s' % (r[0], r[1], r[2], r[3], r[4], r[6], r[13][:90]))
    return 0


if __name__ == '__main__':
    sys.exit(main())
