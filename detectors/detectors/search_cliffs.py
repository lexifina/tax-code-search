#!/usr/bin/env python3
"""search_cliffs: drafting-fault candidates from the loophole search that has already run (read only, no model, no download).

Signals turned into candidates (jurisdiction, tax, threshold, size, reach, provision when known):
  R216/REVIEW.tsv     cliffs (and kinks that a reader marked IN THE LAW) found in BIN1 bins and the registry; verdict IN THE LAW and
                     INCOMPLETE cliffs are kept; INTENDED, "IN THE LAW, small" and MODEL ERROR are not
  R217/REVIEW.tsv     impossible numbers: TAX-CODE ISSUE and INCOMPLETE kept; LAWFUL / TEST INPUT FAULT / MODEL ERROR not
  structural_findings.jsonl   CLIFF, KINK, MARGINAL RATE OVER 100 % OR NEGATIVE, ZERO TAX ON REAL INCOME, NEGATIVE TAX LINE
                     (law_status CLOSED and status upheld-as-fixed are dropped)
  TRI1/SHAPES.tsv    mechanism shapes a reader marked SURVIVOR or TAX_CODE_ISSUE (KNOWN-FAULT / WRONG-DIRECTION tiers are model
                     faults or no saving, not tax-code faults: not emitted)
Dropped as already settled: country + provision match in ~/unpublished/exchange/FIXV/errors.jsonl (model errors). Cliffs the readers
judged to be model errors go to DETDIR/search_model_errors.jsonl (never into candidates/), for review.
Reads snapshots in $TCS_TMP/draft2/snap/ (copy of files rewritten elsewhere: TRI1, BIN1) and the static R216/R217 files.
Writes candidates/search_cliffs.jsonl.   usage: search_cliffs.py [--snap DIR]"""
import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '../..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import os, sys, re, json, csv, collections
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from draftlib import *

SEARCH = HOME + '/unpublished/calculator/search'
SNAP = TCS_TMP + '/draft2/snap'
csv.field_size_limit(10 ** 8)


def rd(path):
    return list(csv.DictReader(open(path, encoding='utf-8', errors='replace'), delimiter='\t', quoting=csv.QUOTE_NONE))


def numtok(s):
    out = set()
    for m in re.findall(r'\d[\d.,/]*\d|\d', s or ''):
        m = m.replace(',', '').replace('.', '')
        if len(m) >= 2 and not re.fullmatch(r'(19|20)\d\d', m):
            out.add(m)
    return out


def fixv_index():
    idx = collections.defaultdict(list)
    for l in open(HOME + '/unpublished/exchange/FIXV/errors.jsonl', encoding='utf-8', errors='replace'):
        try:
            o = json.loads(l)
        except Exception:
            continue
        txt = ' '.join(str(o.get(k) or '') for k in ('provision', 'where', 'family', 'law_says'))
        idx[(o.get('country') or '').upper()].append((numtok(o.get('provision') or ''), txt.lower()))
    return idx


FIXV = {}


def settled(cc, provision, threshold=''):
    """country + provision match in FIXV errors: the same article number (>= 2 shared number tokens, or 1 when it is 3+ digits)."""
    pt = numtok(provision)
    pl = (provision or '').lower()
    if not pt and len(pl) < 12:
        return False
    for et, txt in FIXV.get(cc.upper(), []):
        sh = pt & et
        if len(sh) >= 2 and any(len(x) >= 3 for x in sh):
            return True
        if len(pl) > 25 and pl[:40] in txt:
            return True
    return False


def tags_for(text):
    t = (text or '').lower()
    tg = []
    if re.search(r'income|wage|salary|self-employ|earn|personal|1100|2100', t):
        tg.append('INC')
    if re.search(r'vat|value.added|gst|sales', t):
        tg.append('VAT')
    if re.search(r'contribut|social|pension|health|insurance|levy|prsi|2200|2300', t):
        tg.append('SSC')
    return tg


def num(x):
    try:
        return float(str(x).replace(',', '').split()[0])
    except Exception:
        return None


def main():
    global SNAP
    a = sys.argv[1:]
    if '--help' in a or '-h' in a:
        print(__doc__)
        return 0
    if '--snap' in a:
        SNAP = a[a.index('--snap') + 1]
    lower_priority()
    FIXV.update(fixv_index())
    f = open_out('search_cliffs')
    me = open(DETDIR + '/search_model_errors.jsonl', 'w', encoding='utf-8')
    n = collections.Counter()
    # reach from the R216 inventory: (cc, threshold) -> (bins, rows, max_saving_usd)
    reach = {}
    for r in rd(SEARCH + '/R216/INVENTORY.tsv'):
        t = num(r['jump_at_lo'])
        if t is not None:
            k = (r['cc'], int(t))
            o = reach.get(k, (0, 0, 0.0))
            reach[k] = (o[0] + int(num(r['bins']) or 0), o[1] + int(num(r['rows']) or 0), max(o[2], num(r['max_saving_usd']) or 0))

    # --- R216 REVIEW ----------------------------------------------------------------------------------
    for r in rd(SEARCH + '/R216/REVIEW.tsv'):
        v = r['verdict'].strip()
        cc = r['country']
        if not cc or len(cc) > 3:
            continue
        vu = v.upper()
        if vu.startswith('MODEL ERROR') or 'MODEL ERROR' in vu[:30]:
            me.write(json.dumps({'source': 'R216', 'case': r['case'], 'country': cc, 'provision': r['provision'], 'verdict': v[:200]}, ensure_ascii=False) + '\n')
            n['model_error_out'] += 1
            continue
        intheLaw = vu.startswith('IN THE LAW')
        if not intheLaw and re.search(r'does not reproduce|re-run impossible|no longer reproduces|cannot be re-run', v + ' ' + r['note'], re.I):
            n['skip_unreproducible'] += 1
            continue
        if vu.startswith('INTENDED') or 'SMALL' in vu[:30] or vu.startswith('NOT READ') or not v:
            n['skip_intended'] += 1
            continue
        if not intheLaw and not (vu.startswith('INCOMPLETE') and r['class'] == 'CLIFF'):
            n['skip_other'] += 1
            continue
        if settled(cc, r['provision']):
            n['skip_fixv'] += 1
            continue
        thr = num(r['threshold'])
        rc = reach.get((cc, int(thr))) if thr is not None else None
        why = '%s at %s: %s' % (r['class'].lower(), r['threshold'], 'in the law (reader verdict)' if intheLaw else 'unread cliff (reader could not read the law)')
        span = 'axis %s; below %s; above %s; jump in the model %s; provision: %s; law source: %s; reader: %s; note: %s' % (
            r['axis'], r['below_value'], r['above_value'], r['jump_model'], r['provision'][:260], r['law_source'][:120], v[:300], r['note'][:200])
        emit(f, detector='search_cliffs', jurisdiction=cc, repo='', act='search R216: tax heads %s' % r['tax_heads'], act_title=r['axis'],
             provision=r['provision'][:200] or r['case'], version_date='2026-11-28', evidence_span=span, why=why,
             kind='search-cliff-in-law' if intheLaw else 'search-cliff-unread', confidence='self' if intheLaw else 'bare',
             pattern_key='R216|%s|%s|%s' % (cc, r['class'], re.sub(r'\D', '', r['threshold'])[:8]), source='R216 ' + r['case'],
             threshold=r['threshold'], jump=r['jump_model'], reach_bins=rc[0] if rc else None, reach_rows=rc[1] if rc else None,
             money_usd=rc[2] if rc else None, tags=tags_for(r['tax_heads'] + ' ' + r['axis'] + ' ' + r['provision']))
        n['R216'] += 1

    # --- R217 REVIEW ----------------------------------------------------------------------------------
    for r in rd(SEARCH + '/R217/REVIEW.tsv'):
        v = r['verdict'].strip().upper()
        cc = r['country']
        if v.startswith('MODEL ERROR'):
            me.write(json.dumps({'source': 'R217', 'rule': r['rule'], 'country': cc, 'line': r['line'], 'figures': r['figures'][:300], 'verdict': v}, ensure_ascii=False) + '\n')
            n['model_error_out'] += 1
            continue
        if v.startswith('INCOMPLETE') and re.search(r'impossible|does not reproduce|no longer reproduce|not reproduce', r['reason'] + ' ' + r['affected_or_lead'] + ' ' + r['rerun_on_XB4'], re.I):
            n['skip_unreproducible'] += 1
            continue
        if not (v.startswith('TAX-CODE') or v.startswith('INCOMPLETE')):
            n['skip_R217'] += 1
            continue
        if settled(cc, r['provision_and_source']):
            n['skip_fixv'] += 1
            continue
        span = 'figures: %s; provision: %s; reader: %s' % (r['figures'][:260], r['provision_and_source'][:260], (r['reason'] + ' ' + r['affected_or_lead'])[:300])
        emit(f, detector='search_cliffs', jurisdiction=cc, repo='', act='search R217: line %s rule %s' % (r['line'], r['rule']), act_title=r['line'],
             provision=r['provision_and_source'][:200], version_date='2026-11-28', evidence_span=span,
             why='impossible number (rule %s, %s): %s' % (r['rule'], r['line'], r['reason'][:120]),
             kind='search-impossible-taxcode' if v.startswith('TAX-CODE') else 'search-impossible-unread',
             confidence='self' if v.startswith('TAX-CODE') else 'bare', pattern_key='R217|%s|%s|%s' % (cc, r['rule'], r['line']),
             source='R217 bin %s' % r['bin'], reach_candidates=num(r['candidates']), reach_groups=num(r['groups']), tags=tags_for(r['line'] + ' ' + r['figures']))
        n['R217'] += 1

    # --- structural_findings (registry) ----------------------------------------------------------------
    cats = {'CLIFF', 'KINK', 'MARGINAL RATE OVER 100 % OR NEGATIVE', 'ZERO TAX ON REAL INCOME', 'NEGATIVE TAX LINE'}
    seenreg = set()
    for l in open(HOME + '/unpublished/results/structural_findings.jsonl', encoding='utf-8', errors='replace'):
        try:
            o = json.loads(l)
        except Exception:
            continue
        if o.get('category') not in cats or o.get('law_status') == 'CLOSED' or o.get('fixed'):
            continue
        if o['category'] == 'KINK' and not re.search(r'100|negative|cliff', o.get('title') or '', re.I):
            continue
        for cc in (o.get('countries') or [''])[:3]:
            if not cc or settled(cc, o.get('provision') or ''):
                n['skip_fixv'] += 1
                continue
            key = (cc, o['category'], (o.get('title') or '')[:80])
            if key in seenreg:
                continue
            seenreg.add(key)
            span = 'registry %s: %s; threshold %s; jump %s; marginal rate %s; tax: %s; provision: %s; status %s / law %s; households %s' % (
                o['id'], (o.get('title') or '')[:260], o.get('threshold_or_kink_at'), o.get('jump_size'), o.get('marginal_rate'), o.get('tax'),
                (o.get('provision') or '')[:200], o.get('status'), o.get('law_status'), o.get('count'))
            emit(f, detector='search_cliffs', jurisdiction=cc, repo='', act='search registry: %s' % (o.get('tax') or o['category']), act_title=o['category'],
                 provision=(o.get('provision') or o['id'])[:200], version_date=o.get('last_changed') or '', evidence_span=span,
                 why='%s: %s' % (o['category'].lower(), (o.get('title') or '')[:110]),
                 kind='search-marginal' if o['category'].startswith(('MARG', 'NEG', 'ZERO')) else 'search-cliff-registry',
                 confidence='bare', pattern_key='REG|%s|%s|%s' % (cc, o['category'], re.sub(r'\W+', '', (o.get('title') or '').lower())[:40]),
                 source=o['id'], reach_count=o.get('count'), threshold=str(o.get('threshold_or_kink_at')), tags=tags_for((o.get('tax') or '') + ' ' + (o.get('title') or '')))
            n['REG'] += 1

    # --- TRI1 SHAPES survivors ---------------------------------------------------------------------------
    for r in rd(SNAP + '/SHAPES.tsv'):
        if r['read_verdict'] not in ('SURVIVOR', 'TAX_CODE_ISSUE'):
            continue
        cc = r['cc']
        span = 'mechanism %s (method %s, tier %s): %s groups of households or companies; reader verdict %s (%s)' % (
            r['mechanism'], r['method'], r['tier'], r['groups'], r['read_verdict'], r['read_source'])
        emit(f, detector='search_cliffs', jurisdiction=cc, repo='', act='search TRI1: %s' % r['mechanism'], act_title=r['mechanism'], provision=r['mechanism'],
             version_date='2026-11-29', evidence_span=span, why='mechanism survives the statute check: %s' % r['mechanism'],
             kind='search-mechanism-survivor' if r['read_verdict'] == 'SURVIVOR' else 'search-mechanism-taxcode', confidence='bare',
             pattern_key='TRI1|%s|%s' % (cc, r['mechanism']), source='TRI1 ' + r['read_source'], reach_groups=num(r['groups']), tags=tags_for(r['mechanism']))
        n['TRI1'] += 1
    f.close()
    me.close()
    print('search_cliffs:', dict(n))
    return 0


if __name__ == '__main__':
    sys.exit(main())
