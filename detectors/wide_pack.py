"""wide_pack: pack sections for marginal_wide candidates (used by pack.py). Re-runs the model on the candidate's own case."""
import os, sys, json
sys.dont_write_bytecode = True
NL = chr(10)


def clip(s, n):
    s = s.strip()
    return s if len(s) <= n else s[:n - 12].rstrip() + ' [...cut]'


def wide_sections(rep, others, DETDIR, HOME):
    sys.path.insert(0, DETDIR)
    import marginal_wide as W
    r = rep['repro']
    tree = '%s/unpublished/calculator/search/CLUSTER/bundles/%s/tree' % (HOME, r['bundle'])
    os.makedirs(W.RUNDIR, exist_ok=True)
    cur = rep.get('currency', '')
    fxr = json.load(open(W.FX)).get(cur) or 1.0
    m = W.Model(tree, r['country'])
    x0, x1 = r['x']
    if rep['kind'] == 'rate-dip':
        xs = [x0, (x0 + x1) / 2.0, x1]
    elif x1 - x0 <= 4:
        xs = [x0 - 1, x0, x1, x1 + 1] if x0 > 1 else [x0, x1, x1 + 1, x1 + 100]
    else:
        xs = [x0, x0 + (x1 - x0) / 3.0, x0 + 2 * (x1 - x0) / 3.0, x1]
    xs = [float(int(round(x))) for x in xs]
    res = W.evaluate(m, fxr, [(r['profile'], r['itype'], x) for x in xs])
    rows = []
    for x, v in zip(xs, res):
        rows.append('  %s = %d %s: take-home %s; taxes by heading %s' % (r['itype'], x, cur, int(v[0]) if v else 'n/a', v[1] if v else ''))
    prof = r['profile']
    xi = xs[1]
    if prof in ('ownermgr', 'companyprofit'):
        inp = json.dumps(W.cline(r['country'], xi))
    else:
        inp = json.dumps(W.hline(r['country'], prof, r['itype'], xi, fxr), ensure_ascii=False)
    out = []
    out.append(('case', 1700, '## The case (model %s, bundle %s)%sprofile %s; income type %s; flagged: %s%sHeadings that move (change in amount due): %s%sSame jump also in profiles %s; income types %s%s%s' % (
        r['country'], r['bundle'], NL, prof, r['itype'], rep['why'], NL, rep.get('heads') or 'none', NL, ','.join(rep.get('profiles') or []),
        ','.join(rep.get('itypes') or []), NL, rep['evidence_span'][:500])))
    out.append(('rerun', 1300, '## Model re-run at the amounts either side of the jump (amounts in %s)%s%s%sInput line at %d: %s' % (cur, NL, NL.join(rows), NL, xi, inp[:420])))
    if rep.get('provision_source'):
        out.append(('src', 500, '## Lean source naming this amount' + NL + rep['provision_source']))
    out.append(('others', 500, '## Same kind elsewhere: %d%s%s' % (len(others), NL, '; '.join('%s %s' % (o['jurisdiction'], clip(o['evidence_span'], 60)) for o in others[:6]))))
    out.append(('hint', 500, '## Check against the law' + NL + 'Is the jump written in the law (a threshold, a benefit that stops, a minimum contribution), or does the model create it (a rate on the whole income, a missing taper, an input the law does not require)? Find the provision for the heading that moves and quote it.'))
    return out
