#!/usr/bin/env python3
"""marginal_wide: marginal-rate and cliff detector over EVERY country model of a bundle, 8 household profiles x 8 income types.

For each country binary of the bundle (read-only; default XB7-46698e150af8) the take-home `net` is swept over a log grid from 0 to
3,000,000 USD (about 100 x the average wage of a rich country; the model's own currency, fx.json) for these sweeps:
  profiles   single | married1 (one earner) | married2 (spouse earns 40,000 USD) | parent1 (one child, 8) | parent3 (children 4, 8, 12)
             | aged67 | nonres (taxResident false)
  income     wages | selfEmployment | pension | dividends | interest | rentalIncome | capitalGains   (the swept person is adult 0)
  entities   ownermgr (company profit x, the after-tax profit paid out as dividends to one owner; take-home = owner's net)
             companyprofit (company entity, profit x retained)
Bisection: every interval that looks like a discontinuity is halved (all sweeps of a country in lockstep, up to 16 rounds).
Flags (kinds): cliff (take-home falls: tax jumps up by more than max(1 % of income, 50 USD)), cliff-down (tax drops abruptly by that
much), slope-over-100 (marginal rate above 100 % without a jump: take-home falls as income rises), negative (marginal below 0 over a
stretch), rate-dip (rates go down then up between three bands).
Candidates go to candidates/marginal_wide.jsonl with detector `marginal` (so cluster.py scores them by the model's USD figure).
Skips (logged in logs/marginal_wide_skipped.jsonl): thresholds found in FIXV errors.jsonl / verified.jsonl for the country, and R216 REVIEW.tsv
cliffs graded in the law / intended.
Model outputs are cached by input hash in cache/wide3/<CC>.jsonl.

usage: marginal_wide.py [--bundle ID] [--ccs DE,FR | --list FILE] [--profiles a,b] [--types a,b] [--out PATH] [--maxload 20] [--mindisk 140]
"""
import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '../..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import os, sys, re, json, math, glob, subprocess, hashlib, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from draftlib import *

SEARCH = HOME + '/unpublished/calculator/search'
FX = HOME + '/unpublished/calculator/assertions/assert/fx.json'
BUNDLE = 'XB7-46698e150af8'
PROFILES = ['single', 'married1', 'married2', 'parent1', 'parent3', 'aged67', 'nonres']
TYPES = ['wages', 'selfEmployment', 'pension', 'dividends', 'interest', 'rentalIncome', 'capitalGains']
TOP_USD = 3000000.0
STEP = 1.06
MAXROUND = 16
RUNDIR = TCS_TMP + '/draft3/run'


def hline(cc, prof, itype, x, fxr, ident='x'):
    ad0 = {'age': 45, 'wages': 0, 'selfEmployment': 0, 'pension': 0}
    h = {'country': cc, 'year': 2026, 'adults': [ad0], 'married': False, 'children': [], 'interest': 0, 'dividends': 0,
         'capitalGains': 0, 'rentalIncome': 0, 'id': ident}
    if prof in ('married1', 'married2'):
        h['married'] = True
        ad1 = {'age': 45, 'wages': 40000 * fxr if prof == 'married2' else 0, 'selfEmployment': 0, 'pension': 0}
        h['adults'].append(ad1)
    elif prof == 'parent1':
        h['children'] = [{'age': 8}]
    elif prof == 'parent3':
        h['children'] = [{'age': 4}, {'age': 8}, {'age': 12}]
    elif prof == 'aged67':
        ad0['age'] = 67
    elif prof == 'nonres':
        ad0['taxResident'] = False
    if itype in ('wages', 'selfEmployment', 'pension'):
        ad0[itype] = x
    else:
        h[itype] = x
    return {'kind': 'household', 'country': cc, 'year': 2026, 'schema': 'global/2.0', 'entity': 'household', 'household': h, 'id': ident}


def cline(cc, x, ident='x'):
    return {'id': ident, 'schema': 'global/2.0', 'entity': 'company', 'year': 2026, 'company': {'profit': x}}


class Model:
    def __init__(self, tree, cc):
        self.cc = cc
        fr = json.load(open(tree + '/frozen.json')).get(cc)
        if fr and isinstance(fr, dict) and fr.get('cmd'):
            self.cmd = [tree + '/bin/' + os.path.basename(fr['cmd'][0])] + list(fr['cmd'][1:])
        else:
            self.cmd = [tree + '/bin/%sglobal' % cc.lower(), '--global']
        os.makedirs(DETDIR + '/cache/wide3', exist_ok=True)
        self.cf = '%s/cache/wide3/%s.jsonl' % (DETDIR, cc)
        self.cache = {}
        if os.path.exists(self.cf):
            for l in open(self.cf):
                try:
                    k, v = json.loads(l)
                    self.cache[k] = v
                except Exception:
                    pass
        self.ncalls = 0

    def run(self, lines):
        """lines: list of dict (without id). returns list of compact results (None on error)."""
        keys = [hashlib.sha1(json.dumps({k: v for k, v in l.items() if k != 'id'}, sort_keys=True).encode()).hexdigest()[:16] for l in lines]
        need = {}
        for k, l in zip(keys, lines):
            if k not in self.cache and k not in need:
                need[k] = l
        items = list(need.items())
        newrows = []
        for i in range(0, len(items), 2500):
            chunk = items[i:i + 2500]
            inp = []
            for j, (k, l) in enumerate(chunk):
                l = json.loads(json.dumps(l))
                l['id'] = 'r%d' % j
                if 'household' in l:
                    l['household']['id'] = 'r%d' % j
                inp.append(l)
            p = subprocess.run(self.cmd, input='\n'.join(json.dumps(l) for l in inp) + '\n', capture_output=True, text=True, timeout=170, cwd=RUNDIR)
            self.ncalls += 1
            got = {}
            for raw in p.stdout.splitlines():
                try:
                    o = json.loads(raw)
                except Exception:
                    continue
                if o.get('id') is not None:
                    got[str(o['id'])] = o
            for j, (k, l) in enumerate(chunk):
                o = got.get('r%d' % j)
                if not o or 'error' in o or o.get('net') is None or any(('not computed' in str(u).lower() and ('fractional' in str(u).lower() or 'rounding' in str(u).lower())) for u in (o.get('unsupported') or [])):
                    v = None  # no result, or the model says it did not compute this input
                else:
                    v = {'g': o.get('gross'), 'n': float(o['net']), 'b': {a: b for a, b in (o.get('byOecd') or {}).items() if b}, 'c': o.get('currency')}
                self.cache[k] = v
                newrows.append(json.dumps([k, v]))
        if newrows:
            with open(self.cf, 'a') as f:
                f.write('\n'.join(newrows) + '\n')
        return [self.cache[k] for k in keys]


def evaluate(model, fxr, reqs):
    """reqs: list of (profile, itype, x) -> list of (net, byOecd) or None"""
    out = [None] * len(reqs)
    hl, hi = [], []
    cl, ci = [], []
    for i, (prof, it, x) in enumerate(reqs):
        if prof == 'companyprofit':
            cl.append(cline(model.cc, x)); ci.append(i)
        elif prof == 'ownermgr':
            cl.append(cline(model.cc, x)); ci.append(i)
        else:
            hl.append(hline(model.cc, prof, it, x, fxr)); hi.append(i)
    if hl:
        for i, r in zip(hi, model.run(hl)):
            out[i] = (r['n'], r['b']) if r else None
    if cl:
        res = model.run(cl)
        stage2, idx2 = [], []
        for i, r in zip(ci, res):
            if not r:
                continue
            if reqs[i][0] == 'companyprofit':
                out[i] = (r['n'], r['b'])
            else:
                stage2.append(hline(model.cc, 'single', 'dividends', max(0.0, r['n']), fxr)); idx2.append((i, r))
        if stage2:
            for (i, r), r2 in zip(idx2, model.run(stage2)):
                if r2:
                    by = dict(r['b'])
                    for a, b in r2['b'].items():
                        by[a] = by.get(a, 0) + b
                    out[i] = (r2['n'], by)
    return out


class Sweep:
    def __init__(self, prof, it, xs, fxr):
        self.prof, self.it, self.fxr = prof, it, fxr
        self.pts = {}      # x -> (net, by)
        self.pending = list(xs)
        self.done = False
        self.frozen = set()  # intervals that need no more bisection (x0,x1)

    def thr(self, x):
        return max(0.01 * x, 50.0 * self.fxr)

    def sorted_pts(self):
        return sorted((x, v[0], v[1]) for x, v in self.pts.items())

    def intervals(self):
        P = self.sorted_pts()
        iv = []
        for (x0, n0, b0), (x1, n1, b1) in zip(P, P[1:]):
            dx = x1 - x0
            dnet = n1 - n0
            iv.append({'x0': x0, 'x1': x1, 'dx': dx, 'dT': dx - dnet, 'm': 1 - dnet / dx, 'b0': b0, 'b1': b1, 'n0': n0, 'n1': n1})
        return iv

    def want(self, rnd):
        """points to add this round (bisection)."""
        iv = self.intervals()
        add = []
        cand = []
        for i, v in enumerate(iv):
            if v['dx'] <= 1.0 or int((v['x0'] + v['x1']) / 2.0) in (int(v['x0']), int(v['x1'])) and v['x1'] - v['x0'] <= 2:
                continue
            ms = [iv[j]['m'] for j in (i - 1, i + 1) if 0 <= j < len(iv)]
            hi = max(ms + [0.0]) if ms else 0.0
            lo = min(ms + [1.0]) if ms else 1.0
            th = self.thr(v['x1'])
            ex_up = v['dT'] - v['dx'] * hi
            ex_dn = v['dx'] * lo - v['dT']
            if ex_up > 0.25 * th or ex_dn > 0.25 * th:
                cand.append((max(ex_up, ex_dn), float(int((v['x0'] + v['x1']) / 2.0))))
        cand.sort(reverse=True)
        return [x for _, x in cand[:8]]


def merge_tiny(iv):
    """adjacent very short intervals that are both anomalous (a jump the model's rounding spread over 2-3 units) are one jump."""
    out = []
    for v in iv:
        if out:
            u = out[-1]
            tiny = lambda w: w['dx'] <= max(4.0, w['x0'] * 1e-4) and (w['dT'] > 2 * w['dx'] or w['dT'] < -w['dx'])
            if tiny(u) and tiny(v) and u['x1'] == v['x0']:
                out[-1] = {'x0': u['x0'], 'x1': v['x1'], 'dx': u['dx'] + v['dx'], 'dT': u['dT'] + v['dT'], 'm': 1 - ((v['n1'] - u['n0']) / (u['dx'] + v['dx'])),
                           'b0': u['b0'], 'b1': v['b1'], 'n0': u['n0'], 'n1': v['n1']}
                continue
        out.append(v)
    return out


def classify(sw, cc, cur, fxr):
    """returns candidate dicts from a finished sweep."""
    iv = merge_tiny(sw.intervals())
    res = []
    n = len(iv)
    tag = [None] * n
    for i, v in enumerate(iv):
        ms = [iv[j]['m'] for j in (i - 1, i + 1) if 0 <= j < n]
        hi = max(ms + [0.0]) if ms else 0.0
        lo = min(ms + [1.0]) if ms else 1.0
        th = sw.thr(v['x1'])
        if v['dT'] - v['dx'] * hi > th and v['dx'] <= max(2.0, v['x0'] * 1e-2):
            tag[i] = 'cliff'
        elif v['dx'] * lo - v['dT'] > th and v['dx'] <= max(2.0, v['x0'] * 1e-2):
            tag[i] = 'cliff-down'
        elif v['m'] > 1 + 1e-6:
            tag[i] = 'over'
        elif v['m'] < -1e-6:
            tag[i] = 'neg'
    i = 0
    while i < n:
        t = tag[i]
        if t is None:
            i += 1
            continue
        j = i
        while j + 1 < n and tag[j + 1] == t and (t in ('over', 'neg')):
            j += 1
        g = iv[i:j + 1]
        x0, x1 = g[0]['x0'], g[-1]['x1']
        if t in ('cliff', 'cliff-down'):
            jump = g[0]['dT'] - g[0]['dx'] * (0.0)
            usd = abs(jump) / fxr
            if x1 <= 31 * fxr:
                t = 'zero-income-charge' if t == 'cliff' else 'zero-income-relief'
            if usd >= 50:
                res.append(dict(kind=t, x0=x0, x1=x1, usd=usd, local=abs(jump), g=g, mx=None))
        elif t == 'over':
            exc = sum(v['dT'] - v['dx'] for v in g)
            small = len(g) == 1 and g[0]['dx'] <= max(2.0, g[0]['x0'] * 1e-3)
            if exc / fxr >= 50:
                res.append(dict(kind=('zero-income-charge' if x1 <= 31 * fxr else 'cliff-small') if small else 'slope-over-100', x0=x0, x1=x1, usd=exc / fxr, local=exc, g=g, mx=max(v['m'] for v in g)))
        else:
            exc = sum(v['dx'] - v['dT'] - v['dx'] for v in g)  # take-home gained beyond the extra pay = -dT
            exc = -sum(v['dT'] for v in g)
            if exc / fxr >= 100:
                res.append(dict(kind='negative', x0=x0, x1=x1, usd=exc / fxr, local=exc, g=g, mx=min(v['m'] for v in g)))
        i = j + 1
    # rate-dip: segments of constant marginal rate down then up (jump / flagged intervals left out)
    segs = []
    for k, v in enumerate(iv):
        if tag[k] is not None or v['x0'] < 100 * fxr:
            continue
        if segs and abs(v['m'] - segs[-1]['m']) < 0.015 and v['x0'] == segs[-1]['x1']:
            segs[-1]['x1'] = v['x1']; segs[-1]['len'] += 1
        else:
            segs.append({'m': v['m'], 'x0': v['x0'], 'x1': v['x1'], 'len': 1})
    segs = [s for s in segs if s['len'] >= 4]
    for a, b, c in zip(segs, segs[1:], segs[2:]):
        if a['m'] - b['m'] >= 0.10 and c['m'] - b['m'] >= 0.10 and b['m'] >= 0 and a['x1'] == b['x0'] and b['x1'] == c['x0'] and a['m'] > 0.05:
            exc = (c['m'] - b['m']) * 0.0
            res.append(dict(kind='rate-dip', x0=a['x0'], x1=c['x1'], usd=10.0, local=0, g=[], mx=None, rates=(a['m'], b['m'], c['m']), bounds=(a['x1'], b['x1'])))
    return res


def heads_moved(g, kind, sw):
    if kind in ('cliff', 'cliff-down', 'zero-income-charge', 'zero-income-relief'):
        v = g[0]
        b0, b1 = v['b0'], v['b1']
    elif g:
        b0, b1 = g[0]['b0'], g[-1]['b1']
    else:
        return ''
    out = []
    for k in sorted(set(b0) | set(b1)):
        d = b1.get(k, 0) - b0.get(k, 0)
        if abs(d) >= 1:
            out.append('%s%+d' % (k, round(d)))
    return ','.join(out)


# --- skip lists ----------------------------------------------------------------------------------------------------
def load_skips():
    errs = {}
    for fn in (HOME + '/unpublished/exchange/FIXV/errors.jsonl', HOME + '/unpublished/exchange/FIXV/verified.jsonl'):
        if os.path.exists(fn):
            for l in open(fn, encoding='utf-8', errors='replace'):
                try:
                    r = json.loads(l)
                except Exception:
                    continue
                errs.setdefault(r.get('country'), []).append(json.dumps(r, ensure_ascii=False))
    R216 = []
    fn = SEARCH + '/R216/REVIEW.tsv'
    if os.path.exists(fn):
        rows = [l.rstrip('\n').split('\t') for l in open(fn, encoding='utf-8', errors='replace')]
        hdr = rows[0]
        for r in rows[1:]:
            d = dict(zip(hdr, r))
            v = (d.get('verdict') or '').lower()
            if v.startswith('in the law') or 'intended' in v or 'small' in v:
                R216.append(d)
    return errs, R216


def nums_in(s):
    return [float(x.replace(',', '').replace(' ', '')) for x in re.findall(r'\d[\d,]{2,}', s or '') if x.replace(',', '').isdigit()]


def settled(c, errs, R216, skips):
    cc = c['jurisdiction']
    x = c['repro']['x'][0]
    ints = {str(int(round(x))), str(int(round(c['repro']['x'][1])))}
    for txt in errs.get(cc, []):
        t = txt.replace(',', '').replace(' ', '')
        for k in ints:
            if len(k) >= 4 and re.search(r'(?<!\d)' + k + r'(?!\d)', t):
                return 'FIXV threshold %s' % k
    for d in R216:
        if d.get('country') != cc:
            continue
        axis = (d.get('axis') or '')
        if c['itype'] not in axis and not (c['itype'] == 'wages' and 'income' in axis):
            continue
        for tv in nums_in(d.get('threshold')):
            if tv > 0 and (abs(x - tv) / tv < 0.02 or abs(c['repro']['x'][1] - tv) / tv < 0.02):
                return 'R216 %s %s' % (d.get('case'), d.get('verdict', '')[:30])
    return None


# --- Lean source hit -----------------------------------------------------------------------------------------------
def lean_dirs(cc):
    ds = glob.glob(HOME + '/unpublished/calculator/*/%s/lean' % cc.lower())
    return [d for d in ds if '/pilots/' not in d] or ds


def lean_hit(cc, x):
    v = int(round(x))
    if v < 1000:
        return ''
    s = str(v)
    pat = r'(?<![0-9_.])' + r'_?'.join(s[::-1][i:i + 3][::-1] for i in range(0, len(s), 3))[::1] + r'(?![0-9])'
    groups = [s[max(0, i - 3):i] for i in range(len(s), 0, -3)][::-1]
    pat = r'(?<![0-9_.])' + '_?'.join(groups) + r'(?![0-9_])'
    for d in lean_dirs(cc):
        try:
            p = subprocess.run(['grep', '-rnP', '--include=*.lean', '--exclude-dir=.lake', '-m1', pat, d], capture_output=True, text=True, timeout=20)
        except Exception:
            continue
        ln = p.stdout.splitlines()
        if ln:
            return ln[0].replace(HOME + '/', '')[:230]
    return ''


def load_ok(maxload, mindisk):
    try:
        if os.getloadavg()[0] > maxload:
            return 'load %.1f' % os.getloadavg()[0]
        st = os.statvfs(HOME)
        if st.f_bavail * st.f_frsize / 1e9 < mindisk:
            return 'disk %.0f GB' % (st.f_bavail * st.f_frsize / 1e9)
    except Exception:
        pass
    return None


def sweep_country(cc, tree, fx, profs, types, bundle, fout, errs, R216, skiplog, maxload, mindisk):
    m = Model(tree, cc)
    os.makedirs(RUNDIR, exist_ok=True)
    pr = m.run([hline(cc, 'single', 'wages', 120000.0, 1.0)])[0]
    if not pr:
        return 0, 0, 'no output'
    cur = pr['c'] or ''
    fxr = fx.get(cur)
    if not fxr:
        return 0, 0, 'no fx for ' + str(cur)
    xs0 = sorted({0.0, round(30 * fxr, 0)} | {round(100 * fxr * STEP ** i, 0) for i in range(int(math.log(TOP_USD / 100) / math.log(STEP)) + 1)})
    sweeps = [Sweep(p, t, xs0, fxr) for p in profs for t in types] + [Sweep('ownermgr', 'profit', xs0, fxr), Sweep('companyprofit', 'profit', xs0, fxr)]
    for rnd in range(MAXROUND + 1):
        reqs, owners = [], []
        for sw in sweeps:
            if rnd > 0:
                sw.pending = sw.want(rnd)
            for x in sw.pending:
                reqs.append((sw.prof, sw.it, x)); owners.append(sw)
        if not reqs:
            break
        res = evaluate(m, fxr, reqs)
        for sw, (p, it, x), r in zip(owners, reqs, res):
            if r:
                sw.pts[x] = r
            sw.pending = []
        if rnd > 0 and load_ok(maxload, mindisk):
            break
    ncand = 0
    nrun = 0
    skipped = 0
    found = {}
    for sw in sweeps:
        if len(sw.pts) < 10:
            continue
        nrun += 1
        for r in classify(sw, cc, cur, fxr):
            kind = r['kind']
            hm = heads_moved(r['g'], kind, sw) if kind != 'rate-dip' else ''
            x0, x1 = r['x0'], r['x1']
            if kind == 'rate-dip':
                span = 'bands up to %d %s: marginal rate %.0f %% then %.0f %% (from %d) then %.0f %% (from %d)' % (
                    x0, cur, 100 * r['rates'][0], 100 * r['rates'][1], r['bounds'][0], 100 * r['rates'][2], r['bounds'][1])
                why = 'rate-dip: marginal rate falls then rises again between adjacent bands'
            elif kind in ('cliff', 'cliff-down', 'zero-income-charge', 'zero-income-relief'):
                span = 'income %s %.6g -> %.6g %s: tax %s by %d %s = %d USD at one threshold (take-home %d -> %d); taxes moving: %s' % (
                    sw.it, x0, x1, cur, 'jumps up' if kind in ('cliff', 'zero-income-charge') else 'drops', r['local'], cur, r['usd'], r['g'][0]['n0'], r['g'][0]['n1'], hm or 'none by heading')
                why = '%s: %s jump at a threshold (%s, %s)' % (kind, 'tax' if kind in ('cliff', 'zero-income-charge') else 'benefit/tax relief', sw.prof, sw.it)
            else:
                span = 'income %s %d -> %d %s: take-home %d -> %d (marginal rate up to %.0f %%; %s %d %s = %d USD); taxes moving: %s' % (
                    sw.it, x0, x1, cur, r['g'][0]['n0'], r['g'][-1]['n1'], 100 * (r['mx'] or 0),
                    'take-home lost by earning more' if kind in ('slope-over-100', 'cliff-small') else 'take-home gained beyond the extra pay', r['local'], cur, r['usd'], hm or 'none by heading')
                why = '%s: marginal rate %s (%s, %s)' % (kind, 'above 100 %' if kind == 'slope-over-100' else 'below 0', sw.prof, sw.it)
            c = dict(detector='marginal', jurisdiction=cc, act='model %sglobal (%s)' % (cc.lower(), bundle),
                     provision='%s sweep of %s, profile %s' % ('income', sw.it, sw.prof), version_date='2026 model', evidence_span=span, why=why,
                     kind=kind, money_usd=round(r['usd'], 1), currency=cur, profile=sw.prof, itype=sw.it, heads=hm,
                     pattern_key='mw|%s|%s|%s|%s' % (kind, cc, sw.it if sw.prof not in ('ownermgr', 'companyprofit') else sw.prof, re.sub(r'[+-]\d+', '', hm) if hm else ''),
                     repro={'country': cc, 'bundle': bundle, 'wages': [x0, x1], 'x': [x0, x1], 'profile': sw.prof, 'itype': sw.it},
                     file='bundle %s' % bundle, jump_local=round(r['local'], 1), heads_detail=hm)
            why_skip = settled(c, errs, R216, None) if kind != 'rate-dip' else None
            if why_skip:
                skipped += 1
                skiplog.write(json.dumps({'cc': cc, 'kind': kind, 'x': [x0, x1], 'prof': sw.prof, 'itype': sw.it, 'why': why_skip}) + '\n')
                continue
            sig = '%.2e' % x0 if kind != 'rate-dip' else '%.2e|%.2e' % (x0, r['bounds'][1])
            gk = (kind, sig, '%.0e' % c['money_usd'] if kind != 'rate-dip' else '', c['heads'] and re.sub(r'[+-]\d+', '', c['heads']))
            if gk in found:
                f0 = found[gk]
                f0['profiles'].setdefault(sw.prof, 0); f0['itypes'].setdefault(sw.it, 0)
                if c['money_usd'] > f0['money_usd']:
                    keep = (f0['profiles'], f0['itypes']); f0.update(c); f0['profiles'], f0['itypes'] = keep
            else:
                c['profiles'] = {sw.prof: 0}; c['itypes'] = {sw.it: 0}
                found[gk] = c
    for c in found.values():
        c['profiles'] = list(c['profiles']); c['itypes'] = list(c['itypes'])
        c['why'] += ' [%d profile(s): %s; income type(s): %s]' % (len(c['profiles']), ','.join(c['profiles']), ','.join(c['itypes']))
        c['pattern_key'] = 'mw|%s|%s|%s|%s' % (c['kind'], cc, ','.join(sorted(c['itypes'])) if c['profiles'][0] not in ('ownermgr', 'companyprofit') else c['profiles'][0], re.sub(r'[+-]\d+', '', c['heads']))
        if c['kind'] != 'rate-dip' and c['money_usd'] >= 100 and ncand < 60:
            lh = lean_hit(cc, c['repro']['x'][0])
            if lh:
                c['provision_source'] = lh
        c['evidence_span'] += ' | profiles: %s | income types: %s' % (','.join(c['profiles']), ','.join(c['itypes']))
        emit(fout, **c)
        ncand += 1
    return nrun, ncand, 'ok (%d skipped as settled, %d model calls)' % (skipped, m.ncalls)


def main():
    a = sys.argv[1:]
    if '--help' in a or '-h' in a:
        print(__doc__)
        return 0
    lower_priority()
    arg = lambda n, d=None: a[a.index(n) + 1] if n in a else d
    bundle = arg('--bundle', BUNDLE)
    maxload = float(arg('--maxload', 20)); mindisk = float(arg('--mindisk', 140))
    tree = '%s/CLUSTER/bundles/%s/tree' % (SEARCH, bundle)
    fx = json.load(open(FX))
    profs = arg('--profiles', ','.join(PROFILES)).split(',')
    types = arg('--types', ','.join(TYPES)).split(',')
    if '--ccs' in a:
        ccs = arg('--ccs').split(',')
    elif '--list' in a:
        ccs = [l.split()[0].upper() for l in open(arg('--list')) if l.strip() and not l.startswith('#')]
    else:
        ccs = sorted(os.path.basename(p)[:-6].upper() for p in glob.glob(tree + '/bin/*global'))
    outp = arg('--out', CAND + '/marginal_wide.jsonl')
    os.makedirs(DETDIR + '/logs', exist_ok=True)
    errs, R216 = load_skips()
    fout = open(outp, 'a', encoding='utf-8')
    skiplog = open(DETDIR + '/logs/marginal_wide_skipped.jsonl', 'a')
    tot = [0, 0, 0]
    for cc in ccs:
        bad = load_ok(maxload, mindisk)
        if bad:
            print('STOP: %s' % bad); break
        t = time.time()
        try:
            nrun, nc, msg = sweep_country(cc, tree, fx, profs, types, bundle, fout, errs, R216, skiplog, maxload, mindisk)
        except Exception as e:
            nrun, nc, msg = 0, 0, 'ERROR %r' % e
        fout.flush(); skiplog.flush()
        tot[0] += 1 if nrun else 0; tot[1] += nrun; tot[2] += nc
        print('%s sweeps %d candidates %d %s %.0fs' % (cc, nrun, nc, msg, time.time() - t), flush=True)
    print('marginal_wide: %d countries, %d sweeps, %d candidates' % tuple(tot))
    return 0


if __name__ == '__main__':
    sys.exit(main())
