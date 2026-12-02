#!/usr/bin/env python3
"""marginal: marginal tax rates over 100 % or below 0 in the frozen Lean models, found by sweeping the wage of one adult.

For every country binary in the bundle (read-only; default XB4-d14e319b7e90) one adult (age 45, wages only) is run over a
geometric grid of wages (default 2,000 to 5,000,000 USD, 260 points) and the take-home `net` of adjacent points gives
    marginal = 1 - d(net) / d(gross)
Flagged intervals are refined (a dense grid inside the interval) and classified:
  cliff             one step of the dense grid carries the whole excess: a discrete jump of `jump_usd` in tax
  slope-over-100    the marginal rate stays above 100 % over a stretch of income (wages x, y)
  negative          marginal below 0 (take-home rises faster than pay: a benefit phase-in; usually intended)
The sweep method is the one of R216/R217 and KIT/probe.py (same binaries, same input line); the unit is the model's own currency.
Writes candidates/marginal.jsonl; every candidate carries `repro` = the two wage values to feed probe.py.

usage: marginal.py [--bundle ID] [--ccs DE,FR] [--points 260] [--out PATH]
"""
import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '../..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import os, sys, re, json, glob, math, subprocess
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from draftlib import *

SEARCH = HOME + '/unpublished/calculator/search'
FX = HOME + '/unpublished/calculator/assertions/assert/fx.json'


def line(cc, w, ident, year=2026):
    h = {'country': cc, 'year': year, 'adults': [{'age': 45, 'wages': w, 'selfEmployment': 0, 'pension': 0}], 'married': False,
         'children': [], 'interest': 0, 'dividends': 0, 'capitalGains': 0, 'rentalIncome': 0, 'charitable': 0,
         'pensionContributions': 0, 'id': ident}
    return {'kind': 'household', 'country': cc, 'year': year, 'schema': 'global/2.0', 'entity': 'household', 'household': h, 'id': ident}


def cmd_for(tree, cc):
    fr = json.load(open(tree + '/frozen.json')).get(cc)
    if fr and isinstance(fr, dict) and fr.get('cmd'):
        return [tree + '/bin/' + os.path.basename(fr['cmd'][0])] + list(fr['cmd'][1:])
    return [tree + '/bin/%sglobal' % cc.lower(), '--global']


def run(cmd, lines):
    p = subprocess.run(cmd, input='\n'.join(json.dumps(l) for l in lines) + '\n', capture_output=True, text=True, timeout=120, cwd=TCS_TMP + '/draft1/run')
    out = {}
    for raw in p.stdout.splitlines():
        try:
            o = json.loads(raw)
        except Exception:
            continue
        if o.get('id') is not None:
            out[str(o['id'])] = o
    return out


def sweep(cmd, cc, ws):
    res = run(cmd, [line(cc, w, 'w%d' % i) for i, w in enumerate(ws)])
    pts = []
    for i, w in enumerate(ws):
        o = res.get('w%d' % i)
        if not o or 'error' in o or o.get('net') is None:
            continue
        pts.append((w, float(o['net']), o))
    return pts


def main():
    a = sys.argv[1:]
    if '--help' in a or '-h' in a:
        print(__doc__)
        return 0
    lower_priority()
    bundle = a[a.index('--bundle') + 1] if '--bundle' in a else 'XB4-d14e319b7e90'
    npts = int(a[a.index('--points') + 1]) if '--points' in a else 260
    tree = '%s/CLUSTER/bundles/%s/tree' % (SEARCH, bundle)
    fx = json.load(open(FX))
    os.makedirs(TCS_TMP + '/draft1/run', exist_ok=True)
    ccs = a[a.index('--ccs') + 1].split(',') if '--ccs' in a else sorted(os.path.basename(p)[:-6].upper() for p in glob.glob(tree + '/bin/*global'))
    f = open(a[a.index('--out') + 1], 'w') if '--out' in a else open_out('marginal')
    nrun = ncand = 0
    for cc in ccs:
        cmd = cmd_for(tree, cc)
        if not os.path.exists(cmd[0]):
            continue
        probe = sweep(cmd, cc, [50000.0])
        if not probe:
            continue
        cur = probe[0][2].get('currency') or ''
        rate = fx.get(cur)
        if not rate:
            continue
        nrun += 1
        ws = [round(2000 * rate * math.exp(i * math.log(5000000 / 2000) / (npts - 1)), 0) for i in range(npts)]
        pts = sweep(cmd, cc, ws)
        flagged = []
        for (w0, n0, _), (w1, n1, _) in zip(pts, pts[1:]):
            dg = w1 - w0
            if dg <= 0:
                continue
            m = 1 - (n1 - n0) / dg
            if m > 1.0 + 1e-9:
                flagged.append((w0, w1, n0, n1, 'over'))
            elif m < -1e-9:
                flagged.append((w0, w1, n0, n1, 'neg'))
        groups = []
        for fl in flagged:   # merge neighbours of the same sign
            if groups and groups[-1][-1][4] == fl[4] and groups[-1][-1][1] == fl[0]:
                groups[-1].append(fl)
            else:
                groups.append([fl])
        for g in groups:
            sign = g[0][4]
            w0, w1, n0, n1 = g[0][0], g[-1][1], g[0][2], g[-1][3]
            if sign == 'over':
                excess = sum(-(x[3] - x[2]) for x in g)                 # take-home lost by earning more
                if excess / rate < 10:
                    continue
                dense = [w0 + (w1 - w0) * k / 80 for k in range(81)]
                dp = sweep(cmd, cc, dense)
                drops = [y0 - y1 for (_, y0, _), (_, y1, _) in zip(dp, dp[1:]) if y1 < y0]
                kind = 'cliff' if drops and max(drops) >= 0.5 * sum(drops) and len(dp) > 10 else 'slope-over-100'
                mx = max(1 - (x[3] - x[2]) / (x[1] - x[0]) for x in g)
            else:
                excess = sum((x[3] - x[2]) - (x[1] - x[0]) for x in g)  # take-home gained beyond the extra pay
                if excess / rate < 100:
                    continue
                kind = 'negative'
                mx = min(1 - (x[3] - x[2]) / (x[1] - x[0]) for x in g)
            usd = excess / rate
            span = 'wages %s -> %s %s: take-home %s -> %s (marginal rate up to %.0f %%; %s %s %s = %.0f USD)' % (
                int(w0), int(w1), cur, int(n0), int(n1), 100 * mx, 'take-home lost by earning more' if sign == 'over' else 'take-home gained beyond the extra pay',
                int(excess), cur, usd)
            emit(f, detector='marginal', jurisdiction=cc, act='model %sglobal (%s)' % (cc.lower(), bundle), provision='wages sweep, one adult age 45',
                 version_date='2026 model', evidence_span=span, why='%s: marginal rate %s' % (kind, 'above 100 %' if sign == 'over' else 'below 0'),
                 kind=kind, money_usd=round(usd, 1), pattern_key='%s|%s' % (kind, cc), currency=cur,
                 repro={'country': cc, 'bundle': bundle, 'wages': [w0, w1]}, file='bundle %s' % bundle)
            ncand += 1
    f.close()
    print('marginal: %d countries swept, %d candidates' % (nrun, ncand))
    return 0


if __name__ == '__main__':
    sys.exit(main())
