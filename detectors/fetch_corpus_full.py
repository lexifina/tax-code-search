#!/usr/bin/env python3
"""fetch_corpus.py: current text of the tax acts of every lexifina law repo that has some, into corpus/<repo>/ (working files only).
Fresh depth-1 blobless clone from GitHub (public, no credentials) in $TCS_TMP/draft2/clone/<repo>; tree first (sizes measured), then a sparse
checkout of the selected tax acts only; .git is removed afterwards. Never touches ~/laws. One network command per 2 s.
Stops when free space on / would fall under FLOOR_GB (140). usage: fetch_corpus.py [--repos a,b] [--per-repo 12] [--cap-mb 250]"""
import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import os, sys, re, json, time, shutil, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from draftlib import *
FLOOR_GB = float(_os.environ.get('TCS_FLOOR_GB', '5'))   # stop when less free disk than this (GB)
try:
    STAMP = open(_tcs_expand('~/laws/INV_STAMP')).read().strip()
except Exception:
    STAMP = None
CORPUS = DETDIR + '/corpus'
TMP = TCS_TMP + '/draft2/clone'
PRIO = {'INC': 1.0, 'VAT': 1.0, 'SSC': 0.9, 'INH': 0.8, 'WEALTH': 0.6, 'PROP': 0.6, 'TRANS': 0.6, 'SALES': 0.8, 'EXC': 0.5}
PROC = re.compile(r'(tax|fiscal|revenue|imp[oô]t|steuer|abgaben|impuesto|imposta|belasting|skat|vero|porez|налог|vergi|podat|adó|dan[ií]|daň)', re.I)
PROC2 = re.compile(r'(procedure|procedur|code|codice|c[oó]digo|kodeks|kodex|administration|abgabenordnung|procedimiento|procédure)', re.I)
last = [0.0]
EST = 6000  # bytes per provision file, estimate


def net(args, **kw):
    w = 2.0 - (time.time() - last[0])
    if w > 0:
        time.sleep(w)
    env = dict(os.environ, GIT_TERMINAL_PROMPT='0')
    try:
        p = subprocess.run(['git', '-c', 'gc.auto=0', '-c', 'credential.helper='] + args, capture_output=True, env=env, timeout=5400, **kw)
    except subprocess.TimeoutExpired as e:      # a very large repository: report as failed, do not stop the worker
        class _F: returncode = 124; stderr = b'timeout'; stdout = b''
        p = _F()
    finally:
        last[0] = time.time()
    return p


def free_gb():
    s = os.statvfs('/')
    return s.f_bavail * s.f_frsize / 1e9


def du(path):
    t = 0
    for r, d, f in os.walk(path):
        for x in f:
            try:
                t += os.path.getsize(os.path.join(r, x))
            except OSError:
                pass
    return t


def pick(r, files, per_repo):
    """files: {path: size} of .md under HEAD. -> list of (path, tags, title, nfiles, bytes)"""
    byact = {}
    cand = []
    for a in r['tax_acts_list']:
        tags = a.get('tags') or []
        pr = max([PRIO.get(t, 0) for t in tags] + [0])
        if not pr and 'GEN' in tags and PROC.search(a.get('title') or '') and PROC2.search(a.get('title') or ''):
            pr = 0.4
        if not pr:
            pr = 0.2      # full fetch: every inventory tax act
        cand.append((pr, a))
    tw = taxwords()
    if tw and len(cand) < 3:
        have = {a['path'] for _, a in cand}
        for a in r['tax_acts_list']:
            if a['path'] not in have and tw.search((a.get('title') or '') + ' ' + a['path']):
                cand.append((0.3, a))
    if not cand:
        return []
    # act directories are not always at the repo root (e.g. aktnormativ/<act>): find each act dir by its path as a trailing path
    pmap = {}
    try:
        pmap = json.load(open(_tcs_expand('~/laws/raw/%s/paths.json' % r['repo']))).get('paths', {})
    except Exception:
        pass
    want = {a['path'].strip('/') for _, a in cand} | {pmap[a['path'].strip('/')].strip('/') for _, a in cand if a['path'].strip('/') in pmap}
    dirs = {}      # real dir -> [count, bytes]
    match = {}     # act path -> real dir (shortest)
    for p, s in files.items():
        parts = p.split('/')
        for i in range(1, len(parts)):
            d = '/'.join(parts[:i])
            if d not in dirs:
                dirs[d] = [0, 0]
                for j in range(i):
                    suf = '/'.join(parts[j:i])
                    if suf in want and suf not in match:
                        match[suf] = d
            dirs[d][0] += 1
            dirs[d][1] += s
    def forms(seg):
        seg = seg.lower()
        out = {seg}
        t = re.sub(r'^(cap|chapter|ch|act|ley|ligji|law)[-_]?\d+[a-z]{0,2}[-_]', '', seg)
        out.add(t)
        out.add(re.sub(r'[-_]\d{4}$', '', t))
        out.add(re.sub(r'[-_]\d{4}$', '', seg))
        return {x for x in out if len(x) >= 5}
    last = {}
    for d in dirs:
        for f_ in forms(d.rsplit('/', 1)[-1]):
            last.setdefault(f_, []).append(d)
    res = []
    for pr, a in cand:
        ap = a['path'].strip('/')
        k = match.get(ap) or (match.get(pmap[ap].strip('/')) if ap in pmap else None)
        if not k:
            for f_ in forms(a['path'].strip('/').rsplit('/', 1)[-1]):
                ds = [d for d in last.get(f_, []) if dirs[d][0] >= 5]
                if ds:
                    k = max(ds, key=lambda d: dirs[d][0])
                    break
        if not k or dirs[k][0] < 1:
            continue
        res.append((pr, dirs[k][0], k, a.get('tags') or [], (a.get('title') or '')[:90], dirs[k][1]))
    if not res:
        # fallback: directories whose own name holds the tax words (the inventory's act paths do not exist in this tree)
        tw = taxwords()
        if tw:
            for d, (cn, by) in dirs.items():
                last_ = d.rsplit('/', 1)[-1]
                if cn >= 8 and tw.search(last_.replace('-', ' ').replace('_', ' ')) and not re.search(r'case|judg|decision|appeal|court|tribunal', d, re.I):
                    res.append((0.3, cn, d, ['FALLBACK'], last_[:90], by))
    res.sort(key=lambda x: (-x[0], -x[1]))
    return [(c[2], c[3], c[4], c[1], c[5]) for c in res[:per_repo]]


def priority_codes():
    """code -> rank: countries with the most search signals (candidates/search_cliffs.jsonl), then the big economies, EU and OECD."""
    import collections
    cnt = collections.Counter()
    try:
        for l in open(DETDIR + '/candidates/search_cliffs.jsonl'):
            cnt[json.loads(l)['jurisdiction'][:2]] += 1
    except Exception:
        pass
    big = 'US CN JP DE IN GB FR IT BR CA RU KR AU MX ES ID NL SA TR CH PL TW BE SE AR NO AT IE IL TH AE NG EG ZA DK SG MY PH HK CO CL FI CZ RO PT NZ GR HU PE KZ VN BD PK UA'.split()
    eu = 'AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE IS LI NO CH GB JP KR AU NZ CA MX CL CO CR IL TR'.split()
    pri = {}
    for k, (c, _) in enumerate(cnt.most_common()):
        pri.setdefault(c, k)
    base = 100
    for k, c in enumerate(big):
        pri.setdefault(c, base + k)
    for c in eu:
        pri.setdefault(c, 200)
    return {k: v for k, v in pri.items()}


def taxwords():
    fn = DETDIR + '/taxwords.json'
    try:
        return re.compile('|'.join(sum(json.load(open(fn)).values(), [])), re.I)
    except Exception:
        return None


def main():
    a = sys.argv[1:]
    per_repo = int(a[a.index('--per-repo') + 1]) if '--per-repo' in a else 12
    cap = int(a[a.index('--cap-mb') + 1]) * 1000000 if '--cap-mb' in a else 60000000
    lower_priority()
    inv = [r for r in inventory() if r['tax_acts']]
    order = {'country': 0, 'national': 0, 'supranational': 0, 'state': 1, 'canton': 1, 'region': 1, 'province': 1, 'federal entity': 1, 'entity': 1}
    pri = priority_codes()
    inv.sort(key=lambda r: (order.get(r.get('level'), 2), pri.get(r.get('code'), 999), r['repo']))
    if '--redo-none' in a:
        for r in inv:
            mf = '%s/%s/META.json' % (CORPUS, r['repo'])
            if os.path.exists(mf) and not json.load(open(mf)).get('acts'):
                os.remove(mf)
    if '--redo-capped' in a:
        for r in inv:
            mf = '%s/%s/META.json' % (CORPUS, r['repo'])
            if os.path.exists(mf) and len(json.load(open(mf)).get('acts', [])) >= 12:
                os.remove(mf)
    if '--shard' in a:
        i, n_ = a[a.index('--shard') + 1].split('/')
        inv = [r for k, r in enumerate(inv) if k % int(n_) == int(i)]
        global TMP
        TMP = TCS_TMP + '/draft2/clone_w%s' % i
    if '--repos' in a:
        w = set(a[a.index('--repos') + 1].split(','))
        inv = [r for r in inv if r['repo'] in w]
    os.makedirs(CORPUS, exist_ok=True)
    os.makedirs(TMP, exist_ok=True)
    total = 0
    for r in inv:
        repo = r['repo']
        dst = '%s/%s' % (CORPUS, repo)
        if os.path.exists(dst + '/META.json') and json.load(open(dst + '/META.json')).get('full') and json.load(open(dst + '/META.json')).get('inv_stamp') == STAMP:
            total += json.load(open(dst + '/META.json')).get('bytes', 0)
            continue
        if free_gb() < FLOOR_GB + 1.0:
            print('STOP: free %.1f GB near floor %d GB at %s; fetched %d bytes so far' % (free_gb(), FLOOR_GB, repo, total), flush=True)
            break
        cl = '%s/%s' % (TMP, repo)
        shutil.rmtree(cl, ignore_errors=True)
        url = r['url'] if (r.get('url') or '').startswith('https://github.com/lexifina/') else 'https://github.com/lexifina/' + repo
        p = net(['clone', '--depth', '1', '--filter=blob:none', '--no-checkout', '--quiet', url, cl])
        if p.returncode:
            print('SKIP %s: clone failed (%s)' % (repo, p.stderr.decode()[-120:].strip().replace('\n', ' ')), flush=True)
            shutil.rmtree(cl, ignore_errors=True)
            continue
        g = ['git', '-c', 'gc.auto=0', '--git-dir=' + cl + '/.git']
        out = subprocess.run(g + ['ls-tree', '-r', 'HEAD'], capture_output=True, timeout=900).stdout.decode('utf-8', 'replace')
        files = {}
        for l in out.splitlines():
            m, _, fn = l.partition('\t')
            q = m.split()
            if len(q) == 3 and fn.endswith('.md'):
                files[fn] = EST   # size unknown before the blobs are fetched (ls-tree -l would fetch them all): estimate
        sel = pick(r, files, per_repo)
        nb = sum(s[4] for s in sel)
        head = subprocess.run(g + ['rev-parse', 'HEAD'], capture_output=True).stdout.decode().strip()
        treebytes = du(cl)
        if not sel:
            print('NONE %s: %d md files, no tax act selected' % (repo, len(files)), flush=True)
            shutil.rmtree(cl, ignore_errors=True)
            if not os.path.exists(dst + '/META.json'):
                os.makedirs(dst, exist_ok=True)
                json.dump({'repo': repo, 'bytes': 0, 'acts': [], 'head': head, 'url': url}, open(dst + '/META.json', 'w'))
            continue
        while nb > cap and len(sel) > 1:
            sel.pop()
            nb = sum(s[4] for s in sel)
        if free_gb() - (nb * 2.2) / 1e9 < FLOOR_GB:
            print('STOP: %s needs ~%.0f MB, free %.1f GB, floor %d' % (repo, nb * 2.2 / 1e6, free_gb(), FLOOR_GB), flush=True)
            shutil.rmtree(cl, ignore_errors=True)
            break
        pats = ''.join('/%s/\n' % s[0].strip('/') for s in sel)
        subprocess.run(g + ['config', 'core.sparseCheckout', 'true'])
        os.makedirs(cl + '/.git/info', exist_ok=True)
        open(cl + '/.git/info/sparse-checkout', 'w').write(pats)
        p = net(['--git-dir=' + cl + '/.git', '--work-tree=' + cl, 'checkout', '-q', 'HEAD'])
        if p.returncode:
            print('SKIP %s: checkout failed %s' % (repo, p.stderr.decode()[-120:].strip()), flush=True)
            shutil.rmtree(cl, ignore_errors=True)
            continue
        shutil.rmtree(cl + '/.git', ignore_errors=True)
        if os.path.exists(dst):
            os.makedirs(DETDIR + '/corpus_prev', exist_ok=True)
            shutil.move(dst, '%s/corpus_prev/%s_%d' % (DETDIR, repo, int(time.time())))
        shutil.move(cl, dst)
        b = du(dst)
        total += b
        json.dump({'repo': repo, 'full': True, 'inv_stamp': STAMP, 'code': r.get('code'), 'level': r.get('level'), 'url': url, 'public': True, 'head': head, 'bytes': b, 'selected_bytes': nb,
                   'treeclone_bytes': treebytes, 'fetched': time.strftime('%F'), 'latest_version': r.get('latest_version'),
                   'acts': [{'path': s[0], 'tags': s[1], 'title': s[2], 'files': s[3], 'bytes': s[4]} for s in sel]},
                  open(dst + '/META.json', 'w'), ensure_ascii=False)
        print('OK %s %s: %d acts, %d bytes (tree clone %d), total %d, free %.1f GB' % (repo, r.get('code'), len(sel), b, treebytes, total, free_gb()), flush=True)
    print('DONE total bytes %d' % total, flush=True)


main()
