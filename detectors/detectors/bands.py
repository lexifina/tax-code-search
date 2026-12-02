#!/usr/bin/env python3
"""bands: faults in the rate and threshold tables of the Lean models (read-only).

Scans every current model source (*.lean under ~/unpublished, skipping backups, 'before', tmp, audit, work and bundle copies) for
`def NAME : List T := [ ⟨a, b, c⟩, ... ]` tables of 2 or 3 numbers per row (lower bound, [cumulative tax], rate), and checks
  non-monotonic-threshold   lower bounds that go up and down (a descending table is fine if it is descending throughout)
  duplicate-threshold       two rows with the same lower bound and different rates (an overlap)
  cumulative-mismatch       3-column tables: cum[i] != cum[i-1] + rate[i-1] * (lower[i] - lower[i-1])  (table-vs-formula)
  rate-drop                 the rate falls at a higher band (a regressive step; may be intended)
  quote-mismatch            a lower bound that does not occur in the statute table quoted in the doc comment above the table
The doc comment above the table, which quotes the statute, is the evidence span. Writes candidates/bands.jsonl.

usage: bands.py [--root ~/unpublished] [--out PATH]      bands.py --selftest

lang2 (30 Nov 2026): `--statutes [--roots DIR ...] [--out PATH]` also recomputes the tariff tables printed in the STATUTE TEXTS held
(corpus, corpus_li, corpus_found: .md/.txt/.html), whatever the language, from the table's own columns:
  chain-per-unit   rows (threshold X, base B, unit U, rate r) as in "für 51 500 Franken Basis 4635.00 ... und für je weitere 100 Franken 15.00":
                   B(next) must equal B + r x (X(next) - X) / U, within rounding to the currency unit; a gap above 1 unit is flagged when the
                   same table chains exactly (|gap| <= 0.51) at two or more other rows
  rate-times-top   rows (lower, upper, rate per mille or percent, tax): tax must equal rate x upper / 1000 (or 100)
Evidence rows are written with kind cumulative-mismatch; file is path:line of the table.
"""
import os, sys, re, json, glob, hashlib
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from draftlib import *

SKIP = re.compile(r'(/backup|/bak/|before|/tmp|kcheck|/audit/|/work/|_prev|\.orig|/bundles/|/improve-[a-z]+/backup|/GV3/|/ENG\d|/xbtest|OLD|old_)')
DEF = re.compile(r'def\s+(\w+)\s*:\s*(?:List|Array)\s+[\w ×()]+?\s*:=\s*\n?\s*(?:#?\[)', re.S)
ROW = re.compile(r'⟨([^⟨⟩]*)⟩|\(\s*(-?[\d_.]+(?:\s*[*/+]\s*[\d_.]+)*\s*(?:,\s*-?[\d_.]+(?:\s*[*/+]\s*[\d_.]+)*\s*){1,3})\)')
NUM = re.compile(r'^[\d_.\s*/+()-]+$')


def val(s):
    s = s.strip().replace('_', '')
    if not s or not NUM.match(s):
        return None
    try:
        return float(eval(s, {'__builtins__': {}}, {}))
    except Exception:
        return None


def tables(text):
    for m in DEF.finditer(text):
        i = m.end() - 1
        depth = 0
        j = i
        while j < len(text):
            c = text[j]
            if c == '[':
                depth += 1
            elif c == ']':
                depth -= 1
                if depth == 0:
                    break
            j += 1
        body = text[i + 1:j]
        rows = []
        for r in ROW.finditer(body):
            cells = (r.group(1) if r.group(1) is not None else r.group(2)).split(',')
            vs = [val(c) for c in cells]
            if any(v is None for v in vs):
                rows = []
                break
            rows.append(vs)
        if len(rows) >= 3 and len({len(r) for r in rows}) == 1 and len(rows[0]) in (2, 3):
            # doc comment right above the def
            pre = text[:m.start()]
            k = pre.rfind('/--')
            doc = ''
            if k >= 0 and pre[k:].count('-/') == 1 and len(pre) - k < 4000:
                doc = pre[k + 3:pre.rfind('-/')].strip()
            yield m.group(1), rows, doc, text[:m.start()].count('\n') + 1


def norm_numbers(doc):
    """numbers in the quoted statute text, in the forms a table may hold them (units, cents, thousands)."""
    out = set()
    for t in re.findall(r'\d[\d.,\s]*\d|\d', doc):
        t = t.strip()
        cands = []
        t1 = re.sub(r'\s', '', t)
        if ',' in t1 and '.' in t1:
            cands.append(t1.replace('.', '').replace(',', '.') if t1.rfind(',') > t1.rfind('.') else t1.replace(',', ''))
        elif ',' in t1:
            cands += [t1.replace(',', ''), t1.replace(',', '.')]
        elif '.' in t1:
            cands += [t1.replace('.', ''), t1]
        else:
            cands.append(t1)
        for c in cands:
            try:
                out.add(round(float(c), 4))
            except Exception:
                pass
    return out


def in_doc(v, nums):
    for sc in (1, 100, 0.01, 1000, 0.001, 10, 0.1):
        if round(v * sc, 4) in nums or round(v / sc, 4) in nums:
            return True
    return False


def check(rows, doc):
    out = []
    lo = [r[0] for r in rows]
    # a rate schedule starts at zero and has no negative sentinel; other tables (lookup lists, vehicle tariffs) are not scales
    if min(lo) < 0 or (lo[0] != 0 and lo[-1] != 0) or len(set(lo)) < 3:
        return []
    asc =all(b >= a for a, b in zip(lo, lo[1:]))
    desc = all(b <= a for a, b in zip(lo, lo[1:]))
    if not asc and not desc:
        bad = [i for i in range(1, len(lo)) if lo[i] < lo[i - 1]]
        out.append(('non-monotonic-threshold', 'lower bounds go down at row %d (%s then %s)' % (bad[0], lo[bad[0] - 1], lo[bad[0]])))
    dup = [i for i in range(1, len(lo)) if lo[i] == lo[i - 1] and rows[i][-1] != rows[i - 1][-1]]
    if dup:
        out.append(('duplicate-threshold', 'rows %d and %d have the same lower bound %s and different rates' % (dup[0] - 1, dup[0], lo[dup[0]])))
    if len(rows[0]) == 3 and asc:
        rates = [r[2] for r in rows]
        cum = [r[1] for r in rows]
        if all(b >= a for a, b in zip(cum, cum[1:])) and 0 <= max(rates) <= 10000 and cum[0] == 0:
            best = None
            for sc in (10000, 100, 1000):
                bad = []
                for i in range(1, len(rows)):
                    exp = cum[i - 1] + rates[i - 1] * (lo[i] - lo[i - 1]) / sc
                    tol = max(2.0, 0.0004 * abs(cum[i]))
                    if abs(exp - cum[i]) > tol:
                        bad.append((i, exp, cum[i]))
                if best is None or len(bad) < len(best[1]):
                    best = (sc, bad)
            sc, bad = best
            if bad and len(bad) <= max(1, (len(rows) - 1) // 2):
                i, exp, got = bad[0]
                out.append(('cumulative-mismatch', 'row %d: cumulative printed %s, the rates above it give %s (difference %s; scale 1/%d)' % (
                    i, got, round(exp, 2), round(got - exp, 2), sc)))
    rt = [r[-1] for r in rows]
    if asc and len(rows) >= 3 and all(r <= 10000 for r in rt):
        drops = [i for i in range(1, len(rt)) if rt[i] < rt[i - 1] and lo[i] > lo[i - 1]]
        if drops and rt[-1] < max(rt) and len(drops) <= 2:
            i = drops[0]
            out.append(('rate-drop', 'rate falls from %s to %s at lower bound %s (row %d)' % (rt[i - 1], rt[i], lo[i], i)))
    nums = norm_numbers(doc)
    if doc and len(nums) >= 0.6 * len(rows) and len(rows) >= 4:
        miss = [r[0] for r in rows[1:] if r[0] > 0 and not in_doc(r[0], nums)]
        if miss and len(miss) <= max(2, len(rows) // 3):
            out.append(('quote-mismatch', 'lower bound(s) %s do not occur in the statute table quoted above the table' % miss[:4]))
    return out


# ---------------------------------------------------------------- statute-text tariff tables (lang2)
SNUM = re.compile(r"(?<![\w.,'’])(\d{1,3}(?:(?:[^\S\n]|['’.,])\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)(?![\w]*\d)")
ENUM = re.compile(r'^\s*(?:[a-z]\.|\d{1,2}\.?)\s*\*?\s*$', re.I)
FNMARK = re.compile(r'\[\d{1,3}\]')


def sval(tok):
    t = tok.replace('’', "'")
    try:
        if re.search(r"[^\S\n]|'", t):
            return float(re.sub(r"[^\S\n]|'", '', t).replace(',', '.'))
        seps = re.findall(r'[.,]', t)
        if not seps:
            return float(t)
        if len(seps) > 1:
            if len(set(seps)) == 1:
                return float(t.replace(seps[0], ''))
            last = max(t.rfind('.'), t.rfind(','))
            return float(re.sub(r'[.,]', '', t[:last]) + '.' + t[last + 1:])
        i = t.find(seps[0])
        head, tail = t[:i], t[i + 1:]
        if len(tail) == 3 and head not in ('0', '00') and len(head) <= 3:
            return float(head + tail)
        return float(head + '.' + tail)
    except ValueError:
        return None


def stokens(text):
    """[(value, line index, raw)] of the numbers of a statute text, without footnote markers, row enumerators (1. / a.) and markdown headings."""
    out = []
    for ln, line in enumerate(text.split('\n')):
        if line.startswith('#') or ENUM.match(line):
            continue
        line = FNMARK.sub(' ', line)
        for m in SNUM.finditer(line):
            v = sval(m.group(1))
            if v is not None:
                out.append((v, ln, m.group(1)))
    return out


STATS = {'chain_tables': 0, 'chain_rows': 0, 'top_tables': 0, 'top_rows': 0, 'files': 0}


def chain_runs(toks):
    """tables 'threshold, base, unit, rate' (und für je weitere 100 Franken 15.00): returns [(rows, flagged transitions, exact count)] per run."""
    vals = [t[0] for t in toks]
    res = []
    for U in (100.0, 1000.0):
        P = [i for i, v in enumerate(vals) if v == U]
        rows = []
        prev = -1
        for p in P:
            if p < 1 or p + 1 >= len(vals):
                continue
            r = vals[p + 1]
            if not (0 < r < U):
                continue
            b = vals[p - 1]
            x = vals[p - 2] if p - 2 > prev else None
            if x is not None and x > b > -1 and x > 0:
                X, B, xi = x, b, p - 2
            else:
                X, B, xi = b, 0.0, p - 1
            rows.append((X, B, r, p, xi))
            prev = p + 1
        runs, cur = [], []
        for row in rows:
            if cur and (row[0] <= cur[-1][0] or row[3] - cur[-1][3] > 9):
                runs.append(cur)
                cur = []
            cur.append(row)
        if cur:
            runs.append(cur)
        for run in runs:
            if len(run) < 4:
                continue
            trans = []
            for a, b2 in zip(run, run[1:]):
                if b2[4] - (a[3] + 2) > 0:        # numbers between the two rows: another row without a rate (a flat top rate) sits in between
                    continue
                exp = a[1] + a[2] * (b2[0] - a[0]) / U
                trans.append((a, b2, exp, b2[1] - exp))
            exact = [t for t in trans if abs(t[3]) <= 0.51]
            if len(exact) >= 2:
                STATS['chain_tables'] += 1
                STATS['chain_rows'] += len(run)
            # a printed base below the base before it is a misread table, not a tariff; a progressive scale spreads its thresholds
            bad = [t for t in trans if abs(t[3]) > 1.0 and abs(t[3]) < 0.25 * max(1.0, abs(t[2])) + 5 and t[1][1] >= t[0][1] > -1]
            if run[-1][0] < 3 * run[0][0] or run[0][0] < 100:
                bad = []
            if len(exact) >= 2 and bad and len(bad) <= len(trans) - len(exact):
                res.append(('chain-per-unit', U, run, bad, len(exact), len(trans)))
    return res


def top_runs(toks):
    """tables 'lower, upper, rate, tax' (wealth tax per mille): the tax of a class must be rate x upper bound / 1000 (or 100)."""
    vals = [t[0] for t in toks]
    n = len(vals)
    good, valid = {}, {}
    for i in range(n - 3):
        lo, hi, rate, tax = vals[i:i + 4]
        if 0 < lo < hi and 0 < rate <= 100 and tax > 0 and hi >= 100 and tax < hi:
            valid[i] = True
            for S in (1000.0, 100.0):
                if abs(tax - rate * hi / S) <= max(1.0, 0.002 * tax):
                    good[i] = S
                    break
    out = []
    gi = sorted(good)
    grp = []
    for i in gi:
        if grp and i - grp[-1] == 4:
            grp.append(i)
        else:
            if len(grp) >= 3:
                STATS['top_tables'] += 1
                STATS['top_rows'] += len(grp)
            grp = [i]
    if len(grp) >= 3:
        STATS['top_tables'] += 1
        STATS['top_rows'] += len(grp)
    for i in sorted(valid):
        if i in good:
            continue
        near = [good[j] for j in (i - 8, i - 4, i + 4, i + 8) if j in good]
        if len(near) >= 3 and len(set(near)) == 1:
            S = near[0]
            lo, hi, rate, tax = vals[i:i + 4]
            exp = rate * hi / S
            if abs(tax - exp) > max(1.5, 0.005 * tax) and abs(tax - exp) < 0.3 * tax and tax >= 50:
                out.append(('rate-times-top', S, i, exp))
    return out


def statute_files(roots):
    for root in roots:
        for dp, dn, fn in os.walk(root):
            for f in fn:
                if f.endswith('.md') and not f.startswith(('README', 'readme')):
                    yield os.path.join(dp, f)


def scan_statutes(roots, f, seen):
    n = nt = 0
    for fn in statute_files(roots):
        try:
            text = open(fn, encoding='utf-8', errors='replace').read()
        except Exception:
            continue
        if len(text) < 300 or len(text) > 400000 or len(re.findall(r'\d+', text)) < 16:
            continue
        n += 1
        toks = stokens(text)
        if len(toks) < 12:
            continue
        lines = text.split('\n')
        rel = fn.replace(DETDIR + '/', '')
        parts = rel.split('/')
        if parts[0] in ('corpus_li', 'corpus_found') and len(parts) >= 3:
            jur, act = parts[1], parts[2]
        elif len(parts) >= 3:
            jur, act = parts[1], parts[2] if len(parts) > 3 else parts[1]
        else:
            jur, act = 'XX', parts[0]
        prov = os.path.splitext(parts[-1])[0]
        found = []
        for kind, U, run, bad, nex, ntr in chain_runs(toks):
            a, b2, exp, gap = bad[0]
            found.append((kind, run, bad, nex, ntr, 'chain-per-unit (per %g)' % U, toks, a, b2, exp, gap, U))
        for kind, S, i, exp in top_runs(toks):
            found.append((kind, None, None, 0, 0, 'rate-times-top (per %g)' % S, toks, None, None, exp, toks[i + 3][0] - exp, S, i))
        for fd in found:
            kind = fd[0]
            if kind == 'chain-per-unit':
                _, run, bad, nex, ntr, label, toks_, a, b2, exp, gap, U = fd
                ln = toks_[a[3]][1]
                key = hashlib.sha1(json.dumps([[r[0], r[1], r[2]] for r in run]).encode()).hexdigest()[:10]
                gaps = '; '.join('base %s after %s: %s printed, %s computed (%+.2f)' % (
                    ('%g' % t[1][0]), ('%g' % t[0][0]), ('%.2f' % t[1][1]), ('%.2f' % t[2]), t[3]) for t in bad[:5])
                why = 'cumulative-mismatch: table in the statute text does not join: %d of %d rows chain exactly, %d off by more than 1 unit (%s)' % (
                    nex, ntr, len(bad), gaps)
                rows = [[r[0], r[1]] for r in run][:14]
                nrows = len(run)
            else:
                _, _, _, _, _, label, toks_, _, _, exp, gap, S, i = fd
                ln = toks_[i + 3][1]
                lo, hi, rate, tax = [toks_[i + k][0] for k in range(4)]
                key = hashlib.sha1(('top|%s|%s|%s|%s|%s' % (S, lo, hi, rate, tax)).encode()).hexdigest()[:10]
                why = 'cumulative-mismatch: class %g-%g at rate %g per %g gives tax %.2f at the class top, the table prints %g (gap %+.2f)' % (
                    lo, hi, rate, S, exp, tax, gap)
                rows = [[lo, hi, rate, tax]]
                nrows = 1
            if (fn, key) in seen:
                continue
            seen[(fn, key)] = 1
            if kind == 'chain-per-unit':       # from the row before the first gap, so the flagged base is inside the 700 characters
                a0, b0 = max(0, ln - 2), ln + 28
            else:
                a0, b0 = max(0, ln - 14), ln + 10
            span = re.sub(r'\n\s*\n+', '\n', '\n'.join(lines[a0:b0])).strip()
            emit(f, detector='bands', jurisdiction=jur, act=act, provision=prov, version_date='statute text',
                 evidence_span=span[:700], why=why, kind='cumulative-mismatch', pattern_key='statute-table|%s|%s' % (jur, key),
                 file='%s:%d' % (fn, ln + 1), rows=rows, n_rows=nrows, table_hash=key, table_kind=label)
            nt += 1
    return n, nt


def cc_of(path):
    m = re.search(r'/(?:europe|R5|anglo|continental|nordic|emerging|baltic|central|germanic|southeast|world/[^/]+)/([a-z]{2})/', path)
    if m:
        return m.group(1).upper()
    m = re.search(r'/owners/([A-Z]{2})/', path)
    if m:
        return m.group(1)
    m = re.search(r'/([A-Za-z]{2})(?:Tax|Global|TAX)', path)
    return m.group(1).upper() if m else 'XX'


def selftest():
    t = '''/-- escala: "0,00 | 0,00 | 12.450,00 | 9,50 / 12.450,00 | 1.182,75 | 7.750,00 | 12,00 / 20.200,00 | 2.112,75 | 15.000,00 | 15,00 / 35.200,00 | 4.362,75 | x | 18,50" -/
def escala : List Row :=
  [⟨0, 0, 950⟩, ⟨1245000, 118275, 1200⟩, ⟨2020000, 211275, 1500⟩, ⟨3520000, 436275, 1850⟩, ⟨6000000, 999999, 2250⟩]'''
    r = [(n, check(rows, doc)) for n, rows, doc, _ in tables(t)]
    ok = bool(r) and any(k == 'cumulative-mismatch' for k, _ in r[0][1])
    rows_ = [('10 300', '0.00', '8.00'), ('20 600', '824.00', '11.00'), ('30 900', '1957.00', '13.00'), ('51 500', '4635.00', '15.00'),
             ('103 100', '12 372.00', '16.00'), ('154 600', '20 613.33', '17.00')]
    st = '\n\n'.join('für %s Franken\n\nBasis\n\n%s Franken\n\nund für je weitere 100 Franken\n\n%s Franken' % r_ for r_ in rows_)
    cr = chain_runs(stokens(st))
    ok2 = len(cr) == 1 and len(cr[0][3]) >= 1 and abs(cr[0][3][0][3] + 3.0) < 0.01
    cls = [('1\'401\'000', '1\'500\'000', '2.75', '4\'125'), ('1\'501\'000', '1\'600\'000', '2.8', '4\'480'), ('1\'601\'000', '1\'700\'000', '2.8', '4\'845'),
           ('1\'701\'000', '1\'800\'000', '2.9', '5\'220'), ('1\'801\'000', '1\'900\'000', '2.95', '5\'605'), ('1\'901\'000', '2\'000\'000', '3.0', '6\'000')]
    tt = stokens('\n\n'.join('Fr. %s à %s\n\n%s\n\nFr. %s' % c_ for c_ in cls))
    tr = top_runs(tt)
    ok3 = len(tr) == 1 and abs(tr[0][3] - 4760.0) < 0.01
    print('bands selftest', 'ok' if ok and ok2 and ok3 else 'FAIL', r, [(c[0], c[3][0][3]) for c in cr], tr)
    return 0 if ok and ok2 and ok3 else 1


def main():
    a = sys.argv[1:]
    if '--help' in a or '-h' in a:
        print(__doc__)
        return 0
    if '--selftest' in a:
        return selftest()
    lower_priority()
    if '--statutes' in a:
        roots = [a[i + 1] for i, x in enumerate(a) if x == '--roots'] or [DETDIR + '/corpus_li', DETDIR + '/corpus_found', DETDIR + '/corpus']
        f = open(a[a.index('--out') + 1], 'w') if '--out' in a else open_out('bands_lang2')
        n, nt = scan_statutes(roots, f, {})
        f.close()
        print('bands --statutes: %d statute files with numbers read; recomputed %d chain tables (%d rows) and %d rate-times-top tables (%d rows); %d tables that do not join' % (
            n, STATS['chain_tables'], STATS['chain_rows'], STATS['top_tables'], STATS['top_rows'], nt))
        return 0
    root = a[a.index('--root') + 1] if '--root' in a else HOME + '/unpublished'
    f = open(a[a.index('--out') + 1], 'w') if '--out' in a else open_out('bands')
    seen = {}
    nfiles = ntab = 0
    for fn in glob.glob(root + '/**/*.lean', recursive=True):
        if SKIP.search(fn):
            continue
        try:
            text = open(fn, encoding='utf-8', errors='replace').read()
        except Exception:
            continue
        if '⟨' not in text and 'List (' not in text:
            continue
        nfiles += 1
        for name, rows, doc, line in tables(text):
            ntab += 1
            h = hashlib.sha1(json.dumps(rows).encode()).hexdigest()[:10]
            cc = cc_of(fn)
            for kind, why in check(rows, doc):
                key = (cc, name, kind, h)
                if key in seen:
                    continue
                seen[key] = 1
                emit(f, detector='bands', jurisdiction=cc, act=os.path.basename(fn), provision=name, version_date='model',
                     evidence_span=re.sub(r'\s+', ' ', doc)[:700], why='%s: %s' % (kind, why), kind=kind, pattern_key='%s|%s' % (kind, cc),
                     file='%s:%d' % (fn.replace(HOME, '~'), line), rows=rows[:12], n_rows=len(rows), table_hash=h)
    f.close()
    print('bands: %d files with tables, %d tables, %d candidates' % (nfiles, ntab, len(seen)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
