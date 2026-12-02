#!/usr/bin/env python3
"""provenance.py: writes corpus/<repo>/PROVENANCE.tsv for every fetched repo, from the repo's OWN metadata only (nothing guessed).

One row per act directory: path (inside corpus/<repo>/), act_title, official_source_url, source_date, versions_note, repo, commit_sha, fetched_utc, files.
  act_title / official_source_url / source_date come from the act's own README.md (its first heading, the first <https://...> link and
  'latest in force: YYYY-MM-DD'; 'from YYYY-MM-DD' is kept in versions_note). A README without a link leaves the URL blank.
  commit_sha is the HEAD that was fetched (corpus/<repo>/META.json), fetched_utc the time META.json was written.
Prints the number of acts and of provision files with no official source URL.   usage: provenance.py [--repos a,b]"""
import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import os, sys, re, json, glob, time

D = os.environ.get('DRAFT_DIR', _tcs_expand('~/detectors'))
CORPUS = D + '/corpus'
HDR = 'path\tact_title\tofficial_source_url\tsource_date\tversions_note\trepo\tcommit_sha\tfetched_utc\tfiles\n'


def clean(s):
    return re.sub(r'[\t\r\n]+', ' ', s or '').strip()


INV = {}
_RAW = {}


def rawmeta(repo):
    """folder or slug -> (official url, latest version date, note) from the repo's own data/versions.json (copy in gitlaw/raw) and paths.json."""
    if repo in _RAW:
        return _RAW[repo]
    out = {}
    base = _tcs_expand('~/laws/raw/%s/' % repo)
    try:
        v = json.load(open(base + 'versions.json', encoding='utf-8'))
        pm = {}
        try:
            pm = json.load(open(base + 'paths.json', encoding='utf-8')).get('paths', {})
        except Exception:
            pass
        for a in v.get('acts', []):
            vs = a.get('versions') or []
            url = a.get('url') or next((x.get('source_url') for x in reversed(vs) if x.get('source_url')), '')
            if not url:
                continue
            last = vs[-1].get('from', '') if vs else ''
            info = (url, last, '%d versions (versions.json)' % len(vs))
            out[a.get('slug', '')] = info
            if a.get('slug') in pm:
                out[pm[a['slug']].strip('/')] = info
    except Exception:
        pass
    _RAW[repo] = out
    return out


def load_inv():
    sys.path.insert(0, D)
    from draftlib import inventory
    for r in inventory():
        for x in r.get('tax_acts_list', []):
            if x.get('url'):
                INV.setdefault(r['repo'], {}).setdefault((x.get('title') or '')[:90], set()).add(x['url'])


def main():
    load_inv()
    a = sys.argv[1:]
    only = set(a[a.index('--repos') + 1].split(',')) if '--repos' in a else None
    nrepos = nacts = nblank = fblank = ftotal = 0
    for mf in sorted(glob.glob(CORPUS + '/*/META.json')):
        repo = os.path.basename(os.path.dirname(mf))
        if only and repo not in only:
            continue
        m = json.load(open(mf, encoding='utf-8'))
        if not m.get('acts'):
            continue
        fetched = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(os.path.getmtime(mf)))
        rows = []
        inv = INV.get(repo, {})
        for act in m['acts']:
            rd = '%s/%s/%s/README.md' % (CORPUS, repo, act['path'])
            title = url = sdate = vnote = ''
            if os.path.exists(rd):
                txt = open(rd, encoding='utf-8', errors='replace').read(4000)
                h = re.search(r'^#\s+(.+)$', txt, re.M)
                title = h.group(1) if h else ''
                u = re.search(r'<(https?://[^>\s]+)>', txt)
                url = u.group(1) if u else ''
                if not url:      # a plain link in the README header (before the provision table): e.g. 'Texto consolidado: https://www.boe.es/...'
                    head = re.split(r'^\| ', txt, maxsplit=1, flags=re.M)[0]
                    for mm in re.finditer(r'https?://[^\s)>\]]+', head):
                        if re.match(r'https?://[^/]+/.+', mm.group(0)):
                            url = mm.group(0).rstrip('.,;')
                            break
                lf = re.search(r'latest in force:\s*(\d{4}-\d\d-\d\d)', txt)
                sdate = lf.group(1) if lf else ''
                vm = re.search(r'(\d+ versions?, from \d{4}-\d\d-\d\d)', txt)
                vnote = vm.group(1) if vm else ''
            if not url:
                vi = rawmeta(repo).get(act['path'].strip('/')) or rawmeta(repo).get(act['path'].strip('/').rsplit('/', 1)[-1])
                if vi:
                    url = vi[0]
                    sdate = sdate or vi[1]
                    vnote = vnote or vi[2]
            if not url:
                c = inv.get((act.get('title') or '')[:90], set())
                if len(c) == 1:
                    url = next(iter(c))      # the inventory's act url (built from the repo's own data/versions.json)
            base = '%s/%s/%s' % (CORPUS, repo, act['path'])
            fl = sorted(x for x in os.listdir(base) if x.endswith('.md')) if os.path.isdir(base) else []
            for fn in fl:
                rows.append(('%s/%s' % (act['path'], fn), clean(title or act.get('title')), clean(url), sdate, clean(vnote), repo, m.get('head', ''), fetched, 1))
            nacts += 1
            ftotal += len(fl)
            if not url:
                nblank += 1
                fblank += len(fl)
        with open('%s/%s/PROVENANCE.tsv' % (CORPUS, repo), 'w', encoding='utf-8') as f:
            f.write(HDR)
            for r in rows:
                f.write('\t'.join(str(x) for x in r) + '\n')
        nrepos += 1
    print('provenance: %d repos, %d acts, %d provision files; no official source URL: %d acts, %d files' % (nrepos, nacts, ftotal, nblank, fblank))


if __name__ == '__main__':
    main()
