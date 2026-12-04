#!/usr/bin/env python3
"""quote_pdf2.py (4 Dec 2026): for official PDF pages whose cached text lacks a quote, fetch the PDF again and add two more
text extractions of the SAME file (pdftotext -raw and plain, beside the -layout text lawget kept) to ledger_verify's cache file,
so the half-hourly quote check can match quotes that column layout had interleaved. Same manners as lawget.sh: hosts listed in
unpublished/calculator/quality/skip_hosts.tsv skipped; one request per 2 s per host (lawget's own pace files); at most 2 at a time; a non-200, an HTML
challenge or a non-PDF answer is left alone (recorded, never retried). Disk: stops below 40 GB free. QP_LIMIT=n tests n urls."""
import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import collections, hashlib, json, os, re, subprocess, sys, tempfile, threading, time
D = _tcs_expand('~/detectors')
sys.path.insert(0, D)
import ledger_verify as L
LIMIT = int(os.environ.get('QP_LIMIT', '0'))
LOG = os.path.join(D, 'logs', 'quote_pdf2.tsv')
PDF = re.compile(r'\.pdf($|[?#])', re.I)
lock = threading.Lock(); inflight = set()


def cachefile(u):
    out = os.path.join(L.CACHE, hashlib.sha1(u.encode()).hexdigest()[:16])
    for p in (out, out + '.txt'):
        if os.path.exists(p) and os.path.getsize(p) > 200:
            return p
    return None


def pace(h):
    s = TCS_TMP + '/kit1/last_' + h
    os.makedirs(TCS_TMP + '/kit1', exist_ok=True)
    if os.path.exists(s):
        d = time.time() - os.path.getmtime(s)
        if d < 2:
            time.sleep(2 - d)
    open(s, 'a').close(); os.utime(s, None)


def one(u):
    cf = cachefile(u)
    if not cf:
        return 'no cache'
    if 'pdftotext -raw' in open(cf, encoding='utf-8', errors='replace').read()[-3000000:]:
        return 'done before'
    st = os.statvfs('/')
    if st.f_bavail * st.f_frsize / 1e9 < 40:
        return 'disk floor'
    h = L.host_of(u)
    with tempfile.TemporaryDirectory(dir=TCS_TMP + '/kit1') as td:
        pdf = os.path.join(td, 'x.pdf')
        pace(h)
        r = subprocess.run(['nice', '-n', '15', 'curl', '-sSL', '--max-time', '35', '-w', '%{http_code}', '-o', pdf, u],
                           capture_output=True, text=True, timeout=50)
        code = (r.stdout or '').strip()[-3:]
        if code != '200' or not os.path.exists(pdf) or open(pdf, 'rb').read(5) != b'%PDF-':
            return 'not fetched (%s)' % (code or 'error')
        add = []
        for mode in (['-raw'], []):
            o = os.path.join(td, 'x%s.txt' % (mode[0] if mode else ''))
            subprocess.run(['timeout', '120', 'pdftotext'] + mode + ['-enc', 'UTF-8', pdf, o], capture_output=True)
            if os.path.exists(o) and os.path.getsize(o) > 200:
                add.append('\n\n=== same file, pdftotext %s ===\n' % (mode[0] if mode else 'plain') + open(o, encoding='utf-8', errors='replace').read()[:3000000])
        if not add:
            return 'no text'
        with open(cf, 'a', encoding='utf-8') as f:
            f.write(''.join(add))
        return 'added %d extractions' % len(add)


def main():
    last = {}
    for l in open(L.OUT, encoding='utf-8'):
        try:
            d = json.loads(l); last[d['id']] = d
        except Exception:
            pass
    bh = L.blocked_hosts()
    urls = []
    for d in last.values():
        for s in d.get('sources') or []:
            u = s.get('url') or ''
            if not s.get('found') and PDF.search(u) and L.host_of(u) not in bh and cachefile(u):
                urls.append(u)
    urls = list(dict.fromkeys(urls))
    if LIMIT:
        urls = urls[:LIMIT]
    print(time.strftime('%H:%M:%SZ', time.gmtime()), 'pdf urls', len(urls), flush=True)
    q = list(urls); res = collections.Counter()

    def worker():
        while True:
            with lock:
                if not q:
                    return
                k = next((i for i, u in enumerate(q) if L.host_of(u) not in inflight), None)
                if k is not None:
                    u = q.pop(k); inflight.add(L.host_of(u))
            if k is None:
                time.sleep(1); continue
            try:
                out = one(u)
            except Exception as e:
                out = 'error ' + str(e)[:60]
            with lock:
                inflight.discard(L.host_of(u)); res[out.split(' (')[0]] += 1
                with open(LOG, 'a') as f:
                    f.write('%s\t%s\t%s\n' % (time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), out, u[:300]))
    ts = [threading.Thread(target=worker) for _ in range(2)]
    [t.start() for t in ts]; [t.join() for t in ts]
    print(time.strftime('%H:%M:%SZ', time.gmtime()), dict(res), flush=True)
    if LIMIT:                                   # test: re-check just the records with these urls, print the gain
        L.fetch = lambda url: (open(cachefile(url), encoding='utf-8', errors='replace').read() if url and cachefile(url) else None)
        got = tot = 0
        reg = {}
        for l in open(L.LEDGER, encoding='utf-8'):
            r = json.loads(l); reg[r.get('id')] = r
        us = set(urls)
        for i, d in last.items():
            if not any((s.get('url') or '') in us for s in d.get('sources') or []):
                continue
            r = reg.get(i) or {}
            for e in r.get('evidence') or []:
                if isinstance(e, dict) and e.get('quote') and L.clean_url(e.get('url'))[:200] in us:
                    tot += 1
                    t = L.fetch(L.clean_url(e.get('url')))
                    got += bool(t and L.find_quote(e['quote'], t))
        print('test: quotes now found %d of %d' % (got, tot))


if __name__ == '__main__':
    main()
