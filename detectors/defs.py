#!/usr/bin/env python3
"""defs: defined terms that the act never uses, and quoted terms that no provision defines.

Per tax act of each repo in draftlib.JURIS (blobs >= 95 % readable), with patterns/<lang>.json:
  defined-unused     a term is defined (def_re) and its stem occurs in no other provision of the act
  quoted-undefined   (languages with quote_re only) a term in quotation marks occurs in two or more provisions, is defined nowhere
                     in the act and is not the name of a Part, Schedule or form
The stem is the first max(4, len-3) letters of each term word, so inflected forms count as a use.
Writes candidates/defs.jsonl.

usage: defs.py [--repos finland-law,belize-law] [--maxacts 10] [--out PATH]      defs.py --selftest
"""
import os, sys, re, json
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from draftlib import *

STOP = {'act', 'this', 'that', 'the', 'and', 'for', 'part', 'section', 'schedule', 'form', 'lain', 'lag', 'zakon', 'code'}


def stem(term, lang):
    ws = [w for w in re.findall(r'\w+', term.lower()) if w not in STOP]
    if not ws:
        return None
    keep = max(ws, key=len)
    return keep[:max(4, len(keep) - 3)] if lang != 'en' else keep.rstrip('s')


def find_defs(provs, lang, p):
    rx = [re.compile(x) for x in p.get('def_re', [])]
    out = []
    for pid, pr in provs.items():
        for r in rx:
            for m in r.finditer(pr['text']):
                t = re.sub(r'\s+', ' ', m.group('term')).strip(' ,.;:')
                if 3 <= len(t) <= 50:
                    out.append((t, pid, m.start(), m.end()))
    return out


def analyse(provs, lang, p):
    res = []
    defs = find_defs(provs, lang, p)
    alltext = {pid: pr['text'].lower() for pid, pr in provs.items()}
    defined = set()
    for t, pid, s, e in defs:
        st = stem(t, lang)
        if not st:
            continue
        defined.add(st)
        used = any(st in tx for q, tx in alltext.items() if q != pid)
        if not used:    # a definition scoped to its own provision: the term is used there again, outside the defining words
            own = provs[pid]['text'].lower()
            used = own.count(st) >= 2
        if not used:
            tx = provs[pid]['text']
            res.append(('defined-unused', pid, t, re.sub(r'\s+', ' ', tx[max(0, s - 40):e + 140])))
    if p.get('quote_re'):
        qr = re.compile(p['quote_re'])
        seen = {}
        defined_num = set()
        for pid, pr in provs.items():
            for m in qr.finditer(pr['text']):
                t = re.sub(r'\s+', ' ', m.group('term')).strip()
                if len(t) < 4 or len(t) > 40 or t[0].isdigit() or re.match(r'(Part|Schedule|Form|Section|Chapter|Table)\b', t):
                    continue
                ctx = pr['text'][max(0, m.start() - 110):m.end() + 40]
                if re.search(r'substitut|inserting|insert |striking|strike |omit|replac|in lieu|as defined|defined in|formula|method statement|component|amended to read|reference to|the words?\b|the term|the expression|kicker|so-called|commonly known', ctx, re.I):
                    continue      # a quotation in an amending instruction, a formula variable or a term defined elsewhere
                post_ = pr['text'][m.end():m.end() + 70]
                if re.match(r'\W{0,3}\s*(for [\w\s,]{0,40})?(means|shall mean|includes|refers)\b', post_):
                    defined_num.add(t.lower())     # defined here in a form the definition pattern missed
                if re.search(r'(?:^|[.;:]\s)\s*\(?\d+(?:-[a-z])?[.)]\s*[“"]' + re.escape(m.group('term')) + r'[.,]?[”"]', pr['text'], re.M):
                    defined_num.add(t.lower())     # numbered definition list: 12. "Group." Any group ...
                seen.setdefault(t.lower(), {})[pid] = (m.start(), m.end())
        for t, where in seen.items():
            st = stem(t, lang)
            if len(where) >= (3 if lang == 'en' else 2) and st and st not in defined and t not in defined_num:
                pid, (s, e) = sorted(where.items())[0]
                res.append(('quoted-undefined', pid, t, re.sub(r'\s+', ' ', provs[pid]['text'][max(0, s - 100):e + 100])))
    return res


def selftest():
    p = load_patterns('en')
    provs = {'2': {'text': 'In this Act, "widget" means a thing; "gadget" means another thing. '},
             '3': {'text': 'A widget shall be taxed. A "sprocket" is used. '},
             '4': {'text': 'The "sprocket" is exempt.'}, '5': {'text': 'A "sprocket" rule.'}}
    got = sorted((k, t) for k, _, t, _ in analyse(provs, 'en', p))
    ok = got == [('defined-unused', 'gadget'), ('quoted-undefined', 'sprocket')]
    print('defs selftest', 'ok' if ok else 'FAIL', got)
    return 0 if ok else 1


def main():
    a = sys.argv[1:]
    if '--help' in a or '-h' in a:
        print(__doc__)
        return 0
    if '--selftest' in a:
        return selftest()
    lower_priority()
    add_corpus_juris()
    repos = a[a.index('--repos') + 1].split(',') if '--repos' in a else list(JURIS)
    maxacts = int(a[a.index('--maxacts') + 1]) if '--maxacts' in a else 10
    f = open(a[a.index('--out') + 1], 'w') if '--out' in a else open_out('defs')
    for repo in repos:
        cc, lang = JURIS[repo]
        try:
            p = load_patterns(lang)
        except Exception:
            continue
        if not p.get('def_re'):
            continue
        for path, title, n in acts_for(repo, maxacts):
            if re.search(r'(izmjen|izmen[ae]|dopun|amending|amendment act|amendment \(|änderungs|ændrings|ändrings|muuttamis|zmene a|zmeně a|doplnen|modificazioni|modifiche alla|o zmianie|zmieniaj)', title or '', re.I):
                continue      # an amending act: its definitions and quotations belong to the act it amends
            provs, st = load_act(repo, path)
            if st['n_files'] < 15 or st['n_missing'] > 0.05 * st['n_files']:
                continue
            k = 0
            for kind, pid, term, span in analyse(provs, lang, p):
                emit(f, detector='defs', jurisdiction=cc, repo=repo, act=path, act_title=title, provision=pid, version_date=st['head_date'],
                     evidence_span=span, why='%s: "%s"' % (kind, term), kind=kind, term=term, file=provs[pid]['file'],
                     pattern_key='%s|%s|%s' % (repo, path, kind))
                k += 1
            print('defs %s %s: %d candidates' % (cc, path, k))
    f.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
