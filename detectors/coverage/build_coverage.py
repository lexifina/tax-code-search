#!/usr/bin/env python3
"""build_coverage.py (cov1): the inventory of what the tax-code search covers. Rebuilds, from the files on disk:
    coverage/jurisdictions.tsv   one row per model jurisdiction (the 202 models of bundle XB7)
    coverage/acts.tsv            one row per tax act known for any jurisdiction (cited by a model / LAW_INDEX / corpus / git-law inventory)
    coverage/coverage.json       totals by region, parsed vs model-only, acts in three states, shares by tax type
Read-only on everything but coverage/. No model calls, no network.
Definitions (also in coverage.json "definitions"):
    parsed       a text detector (xref and/or defs) actually ran on the act: it is named in a detector log, or in coverage/li_parsed.tsv
    held, unparsed   text is on disk but no detector ran (guidance, data, no article structure, too few provisions, unreadable ...)
    cited only   a model cites the act and no text of it is held (matching of a citation to a held text is by act number or title: a heuristic)
usage: build_coverage.py [--quiet]
"""
import os as _os
TCS_ROOT = _os.environ.get('TCS_ROOT') or _os.path.abspath(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '../..'))   # repository root
TCS_TMP = _os.environ.get('TCS_TMP') or TCS_ROOT + '/.work/tmp'   # scratch space


def _tcs_expand(p):
    """'~/x' is read as <repository root>/x"""
    return TCS_ROOT + p[1:] if isinstance(p, str) and (p == '~' or p.startswith('~/')) else p


import os, sys, re, json, glob, csv, collections, datetime
sys.dont_write_bytecode = True
HOME = TCS_ROOT
DETDIR = os.environ.get('DRAFT_DIR', HOME + '/detectors')
COV = DETDIR + '/coverage'
G = HOME + '/unpublished/calculator'
BUNDLE = G + '/loopholes/search/CLUSTER/bundles/XB7-46698e150af8'
XB4 = G + '/loopholes/search/CLUSTER/bundles/XB4-d14e319b7e90'
LI = HOME + '/unpublished/exchange/LAW_INDEX.tsv'
TODAY = datetime.date.today().isoformat()

NAMES = """ad Andorra|ae United Arab Emirates|af Afghanistan|ag Antigua and Barbuda|al Albania|am Armenia|ao Angola|ar Argentina|at Austria|au Australia|az Azerbaijan|ba Bosnia and Herzegovina|bb Barbados|bd Bangladesh|be Belgium|bf Burkina Faso|bg Bulgaria|bh Bahrain|bi Burundi|bj Benin|bn Brunei|bo Bolivia|br Brazil|bs Bahamas|bt Bhutan|bw Botswana|by Belarus|bz Belize|ca Canada|cd DR Congo|cf Central African Republic|cg Republic of the Congo|ch Switzerland|ci Cote d'Ivoire|cl Chile|cm Cameroon|cn China|cnhk Hong Kong SAR|cnmo Macao SAR|co Colombia|cr Costa Rica|cu Cuba|cv Cabo Verde|cy Cyprus|cz Czechia|de Germany|dj Djibouti|dk Denmark|dm Dominica|do Dominican Republic|dz Algeria|ec Ecuador|ee Estonia|eg Egypt|er Eritrea|es Spain|et Ethiopia|fi Finland|fj Fiji|fm Micronesia|fr France|ga Gabon|gd Grenada|ge Georgia|gg Guernsey|gh Ghana|gm Gambia|gn Guinea|gq Equatorial Guinea|gr Greece|gt Guatemala|gw Guinea-Bissau|gy Guyana|hn Honduras|hr Croatia|ht Haiti|hu Hungary|id Indonesia|ie Ireland|il Israel|im Isle of Man|in India|iq Iraq|ir Iran|is Iceland|it Italy|je Jersey|jm Jamaica|jo Jordan|jp Japan|ke Kenya|kg Kyrgyzstan|kh Cambodia|ki Kiribati|km Comoros|kn Saint Kitts and Nevis|kp North Korea|kr South Korea|kw Kuwait|kz Kazakhstan|la Laos|lb Lebanon|lc Saint Lucia|li Liechtenstein|lk Sri Lanka|lr Liberia|ls Lesotho|lt Lithuania|lu Luxembourg|lv Latvia|ly Libya|ma Morocco|mc Monaco|md Moldova|me Montenegro|mg Madagascar|mh Marshall Islands|mk North Macedonia|ml Mali|mm Myanmar|mn Mongolia|mr Mauritania|mt Malta|mu Mauritius|mv Maldives|mw Malawi|mx Mexico|my Malaysia|mz Mozambique|na Namibia|ne Niger|ng Nigeria|ni Nicaragua|nl Netherlands|no Norway|np Nepal|nr Nauru|nz New Zealand|om Oman|pa Panama|pe Peru|pg Papua New Guinea|ph Philippines|pk Pakistan|pl Poland|ps Palestine|pt Portugal|pw Palau|py Paraguay|qa Qatar|ro Romania|rs Serbia|ru Russia|rw Rwanda|sa Saudi Arabia|sb Solomon Islands|sc Seychelles|sd Sudan|se Sweden|sg Singapore|si Slovenia|sk Slovakia|sl Sierra Leone|sm San Marino|sn Senegal|so Somalia|sr Suriname|ss South Sudan|st Sao Tome and Principe|sv El Salvador|sy Syria|sz Eswatini|td Chad|tg Togo|th Thailand|tj Tajikistan|tl Timor-Leste|tm Turkmenistan|tn Tunisia|to Tonga|tr Turkiye|tt Trinidad and Tobago|tv Tuvalu|tw Taiwan|tz Tanzania|ua Ukraine|ug Uganda|uk United Kingdom|us United States|uy Uruguay|uz Uzbekistan|va Vatican City|vc Saint Vincent and the Grenadines|ve Venezuela|vn Vietnam|vu Vanuatu|ws Samoa|xk Kosovo|ye Yemen|za South Africa|zm Zambia|zw Zimbabwe"""
NAME = {x.split(' ', 1)[0]: x.split(' ', 1)[1] for x in NAMES.split('|')}
EU = set('ad al am at ba be bg by ch cy cz de dk ee es fi fr gg ge gr hr hu ie im is it je li lt lu lv mc md me mk mt nl no pl pt ro rs ru se si sk sm tr ua uk va xk az'.split())
AM = set('ag ar bb bo br bs bz ca cl co cr cu dm do ec gd gt gy hn ht jm kn lc mx ni pa pe py sr sv tt us uy vc ve'.split())
MENA = set('ae bh dj dz eg il iq ir jo kw lb ly ma om ps qa sa sy tn ye'.split())
AP = set('af au bd bn bt cn cnhk cnmo fj fm id in jp kg kh ki kp kr kz la lk mh mm mn mv my np nr nz pg ph pk pw sb sg th tj tl tm to tv tw uz vn vu ws'.split())


def region(cc):
    return ('Europe' if cc in EU else 'Americas' if cc in AM else 'Middle East & North Africa' if cc in MENA else
            'Asia-Pacific' if cc in AP else 'Sub-Saharan Africa')


TYPES = ['income_personal', 'corporate', 'vat_gst', 'social_contributions', 'inheritance_gift', 'property_transfer', 'other']
MOD = {'income_personal': r'^(Pit|PitLine|Income|EarnedIncome|Payroll|Withholding|Wage|WageRecords|SelfEmployment|Deductions)$',
       'corporate': r'^(Corporate|Cit)$', 'vat_gst': r'^(Consumption|Vat|ConsumptionTaxConcepts|SupplyTaxConcepts|Gst)$',
       'social_contributions': r'^(Social|SocialSecurity)$', 'property_transfer': r'^(Property|RealProperty|Vehicles|Vehicle|Property\d+)$',
       'other': r'^(Customs|Excise|ExciseConcepts|Wealth|Other|Capital|CapitalGains|Local)$'}
KW = {'income_personal': r'personal income tax|income tax on individuals|salaries tax|wage tax|PAYE\b|employment income|individual income',
      'corporate': r'corporate income tax|corporation tax|company (income )?tax|profits tax|corporate tax',
      'vat_gst': r'value[- ]added tax|\bVAT\b|\bGST\b|goods and services tax|sales tax|\bIVA\b|\bTVA\b|\bMwSt',
      'social_contributions': r'social (security|insurance) contribution|social contributions|pension contribution',
      'inheritance_gift': r'inheritance tax|estate tax|gift tax|succession dut|legacy dut|estate duty|death dut',
      'property_transfer': r'stamp dut|transfer tax|property tax|land tax|real estate tax|conveyance|council tax|rates on (land|property)',
      'other': r'excise|customs dut|wealth tax|net worth tax|capital gains tax|carbon tax'}
KWRX = {k: re.compile(v, re.I) for k, v in KW.items()}
MODRX = {k: re.compile(v) for k, v in MOD.items()}

CITE1 = re.compile(r"\b((?:[A-Z][\w'’.&-]*\s+(?:(?:and|of|on|for|the|in)\s+)?){1,6}(?:Act|Code|Law|Ordinance|Decree|Proclamation|Statute|Regulations?)(?:\s+(?:No\.?\s*)?\d{1,5}(?:[/-]\d{2,4})?)?(?:,?\s+(?:of\s+)?(?:19|20)\d\d)?)")
CITE2 = re.compile(r"\b(Law|Act|Decree|Decree-Law|Ordinance|Proclamation|Statute|Code|Ley|Loi|Lei|Legge|Gesetz|Zakon|Dekret|Kanun|Undang-Undang|Nomos)\s+(?:No\.?\s*|n[ºo.°]?\s*|Nr\.?\s*|N°\s*)?(\d{1,5})(?:\s*\((?:I|II|III|IV|V)\))?(?:\s*[/-]\s*(\d{2,4})|,?\s+of\s+((?:19|20)\d\d)|,\s+((?:19|20)\d\d)\b|\s+(?:B\.?\s?E\.?\s*)?(25\d\d)\b)?")
GENERIC = {'this act', 'the act', 'this law', 'the law', 'this code', 'the code', 'tax act', 'tax code', 'the income tax act', 'act', 'law', 'code'}
LEADJUNK = re.compile(r'^(?:(?:The|This|That|These|Under|Per|See|Of|In|And|By|From|For|To|With|As|At|On|Only|Also|If|When|Where|Section|Sections|Article|Articles|Art|Arts|Schedule|Part|Chapter|Table|Rule|Rules|Note|Notes|Source|Canon|Lean|Tax|Kernel|Year|Any|Each|Every|Not|But|Or|Is|Are|Be|Was|Were|Has|Have|Had|Which|That|Then|Than|It|Its|No|Yes|Cf|Ie|Eg|Etc|Via|Such|Same|Other|Another|Both|Either|Neither|All|Some|One|Two|Three|Four|Five|Six)\b\s*)+', re.I)


def nrm(s):
    return re.sub(r'\s+', ' ', s.strip().lower().strip(' .,;:()'))


def read_tsv(fn):
    rows = []
    if os.path.exists(fn):
        for l in open(fn, encoding='utf-8', errors='replace'):
            if l.strip() and not l.startswith('#'):
                rows.append(l.rstrip('\n').split('\t'))
    return rows


def cc_base(code):
    return (code or '').split('-')[0].lower()


# ---------------------------------------------------------------------------------------------------------------- models
def model_ccs():
    return [r[0][:-6] for r in read_tsv(BUNDLE + '/BUILT_FROM.tsv') if r and r[0].endswith('global')]


def source_dir(cc):
    for r in ('americas', 'europe', 'asiapac', 'R4', 'R5'):
        d = '%s/%s/%s' % (G, r, cc)
        if os.path.isdir(d + '/lean'):
            return d
    return None


WEAK = {'federal', 'executive', 'business', 'list', 'national', 'general', 'local', 'tax', 'new', 'old', 'main', 'basic', 'the', 'and', 'of', 'for', 'law', 'act', 'code', 'decree', 'ordinance', 'regulation', 'regulations', 'statute', 'proclamation', 'order'}


def merge_cited(cnt):
    out = collections.Counter()
    longest = {}
    for k, n in cnt.items():
        if '_' in k or '.md' in k or '/' in k and not re.search(r'\d', k):
            continue
        k2 = re.sub(r'\bnos?\.?\s*', '', k)
        k2 = re.sub(r'(\d+)\s+of\s+((?:19|20)\d\d)', r'\1/\2', k2)
        k2 = re.sub(r'(\d+),?\s+((?:19|20)\d\d)$', r'\1/\2', k2)
        num = re.search(r'(?<![\d/])(\d{1,5}(?:[/-]\d{2,4})?)(?![\d/])', k2)
        if num:
            key = num.group(1)
            if len(key) < 2 and not re.search(r'[a-z]{4}', k2.replace('law', '').replace('act', '')):
                continue
            key = (re.sub(r'[^a-z]', '', k2.split(num.group(1))[0])[-12:] or 'n') + ' ' + key
        else:
            words = [w for w in re.findall(r"[^\W\d_]{3,}", k2) if w not in WEAK]
            if len(words) < 2 and not (words and len(words[0]) >= 6 and words[0] not in WEAK):
                continue
            key = k2
        out[key] += n
        if len(k) > len(longest.get(key, '')):
            longest[key] = k2
    res = collections.Counter()
    for key, n in out.items():
        res[longest[key]] += n
    # 'law 7' and 'law 7/1999': keep the dated one
    heads = {}
    for k in list(res):
        m = re.match(r'^(.*?\b\d{1,5})/((?:19|20)?\d\d)$', k)
        if m:
            heads[m.group(1)] = k
    for k in list(res):
        if k in heads and heads[k] != k:
            res[heads[k]] += res.pop(k)
    return res


def scan_model(cc):
    d = source_dir(cc)
    res = dict(source=d or '', types=set(), cited=collections.Counter(), nfiles=0)
    if not d:
        return res
    mods = set()
    text = ''
    for dp, dn, fns in os.walk(d + '/lean'):
        dn[:] = [x for x in dn if not x.startswith('.') and x not in ('build', 'lake-packages', 'packages')]
        for fn in fns:
            if fn.endswith('.lean'):
                res['nfiles'] += 1
                mods.add(fn[:-5].replace(cc.capitalize() + 'Global', '').replace(cc.capitalize() + 'Tax', ''))
                if len(text) < 6_000_000:
                    try:
                        text += open(os.path.join(dp, fn), encoding='utf-8', errors='replace').read(400_000) + '\n'
                    except OSError:
                        pass
    for t, rx in MODRX.items():
        if any(rx.match(m) for m in mods):
            res['types'].add(t)
    for t, rx in KWRX.items():
        if len(rx.findall(text)) >= 6:
            res['types'].add(t)
    # cited acts: from comment / doc-string text
    for m in CITE1.finditer(text):
        s = LEADJUNK.sub('', m.group(1)).strip()
        k = nrm(s)
        if len(k) < 8 or k in GENERIC or len(s.split()) < 2:
            continue
        res['cited'][k] += 1
    for m in CITE2.finditer(text):
        yr = next((g for g in m.groups()[2:] if g), None)      # 3 Dec 2026: keep the year ('167(I)/2002' -> 167/2002)
        k = nrm('%s %s' % (m.group(1), m.group(2) + ('/' + yr if yr else '')))
        res['cited'][k] += 1
    res['cited'] = merge_cited(res['cited'])
    return res


# ---------------------------------------------------------------------------------------------------------------- logs
LOGRX = re.compile(r'^(xref|defs) (\S+) (.+?): (?:(\d+) provisions, (\d+) candidates|(\d+) candidates)\s*$')


def parsed_from_logs():
    """-> {(detector, code, path)} for acts a text detector ran on (log lines are written only for acts it read)"""
    ran = collections.defaultdict(set)
    for fn in glob.glob(DETDIR + '/logs/xref*.log') + glob.glob(DETDIR + '/logs/defs*.log'):
        for l in open(fn, encoding='utf-8', errors='replace'):
            m = LOGRX.match(l)
            if m:
                ran[(m.group(2), m.group(3))].add(m.group(1))
    return ran


def main():
    quiet = '--quiet' in sys.argv
    ccs = model_ccs()
    models = {cc: scan_model(cc) for cc in ccs}
    # --- corpus acts (META.json per repo) + git-law inventory
    inv = json.load(open(G + '/gitlaw/INVENTORY.json'))
    repo_code = {r['repo']: r['code'] for r in inv}
    # fix1 (29 Nov 2026): 59 corpus repos have code null in META.json and None in INVENTORY.json: coverage/repo_codes.json maps repo -> [parent cc, subnational code]
    RC = json.load(open(COV + '/repo_codes.json')) if os.path.exists(COV + '/repo_codes.json') else {}
    def repo_cc(repo, code):
        if repo in RC:
            return RC[repo][0], RC[repo][1]
        return code or '', ''
    def jn(j):
        return RC[j][0] if j in RC else j
    ran = parsed_from_logs()
    acts = []          # dict rows
    corpus_acts = collections.Counter()
    gitlaw_known = collections.Counter()
    for d in sorted(glob.glob(DETDIR + '/corpus/*/META.json')):
        m = json.load(open(d))
        repo = os.path.basename(os.path.dirname(d))
        code, sub = repo_cc(repo, m.get('code') or repo_code.get(repo) or '')
        for a in m.get('acts', []):
            acts.append(dict(cc=code, subnational=sub, base=cc_base(code), title=a.get('title', ''), source='corpus', url=m.get('url', ''),
                             local='corpus/%s/%s' % (repo, a['path']), key=(code, a['path']), tags=','.join(a.get('tags') or []),
                             provisions=a.get('files', 0), kind='statute', repo=repo))
            corpus_acts[cc_base(code)] += 1
    seen_corpus = {(x['repo'], x['local'].split('/', 2)[2]) for x in acts}
    # 3 Dec 2026: the fetch stores the real folder (zbo/2024/37799), the inventory a slug of the title; match those by repo + title too
    seen_title = {(x['repo'], (x['title'] or '')[:90]) for x in acts if x['title']}
    for r in inv:      # git-law repos holding history, whose tax acts are not in corpus/
        for a in r.get('tax_acts_list', []):
            if (r['repo'], a['path']) in seen_corpus or (a.get('title') and (r['repo'], (a.get('title') or '')[:90]) in seen_title):
                continue
            gcode, gsub = repo_cc(r['repo'], r['code'])
            acts.append(dict(cc=gcode, subnational=gsub, base=cc_base(gcode), title=a.get('title', ''), source='gitlaw', url=r['url'],
                             local='gitlaw/git/%s.git:%s' % (r['repo'], a['path']), key=(gcode, a['path']), tags=','.join(a.get('tags') or []),
                             provisions=a.get('files', 0), kind='statute', repo=r['repo']))
            gitlaw_known[cc_base(gcode)] += 1
    held_git = set()
    for fn in glob.glob(DETDIR + '/cache/_acts_*.json'):
        repo = os.path.basename(fn)[6:-5]
        try:
            for a in json.load(open(fn)):
                held_git.add((repo, a[0]))
        except Exception:
            pass
    for x in acts:      # state from detector logs (key = jurisdiction code + act path)
        det = ran.get(x['key']) or ran.get((x['repo'], x['key'][1]))      # fix1: detector logs name a null-code repo by its repo name
        x['detectors'] = ','.join(sorted(det)) if det else ''
        x['state'] = 'parsed' if det else 'held_unparsed'
        x['reason'] = '' if det else 'text held in corpus/git-law; no detector log line (act skipped: <8 provisions, amending, blobs missing, no pattern file or not reached)'
        if x['source'] == 'gitlaw' and not det:
            if (x['repo'], x['local'].split(':', 1)[1]) in held_git:
                x['reason'] = 'blobs held in the git-law clone; no detector log line'
            else:
                x['state'] = 'known_not_held'
                x['reason'] = 'listed in the git-law inventory (INVENTORY.json); no text of it on disk (blobless clone, text not fetched)'
    # 2 Dec 2026: the inventory's tax keyword match also lists court and arbitration decisions (Portugal: 10,783 under
    # jurisprudencia/). They are not laws: own state 'decision', kept in acts.tsv, left out of the law counts.
    for x in acts:
        _p = x['local'].split(':', 1)[1] if x['source'] == 'gitlaw' else x['local'].split('/', 2)[2]
        if re.match(r'(jurisprudencia|jurisprudence|case-law|caselaw|judgments|court-decisions)/', _p, re.I):
            x['state'] = 'decision'; x['kind'] = 'decision'; x['reason'] = 'court or arbitration decision, not a law'
    # --- LAW_INDEX documents (conversion records from li_convert.py)
    li_docs = []
    for fn in sorted(glob.glob(COV + '/li_docs.*.jsonl')):
        for l in open(fn, encoding='utf-8'):
            if l.strip():
                li_docs.append(json.loads(l))
    _newer = {(d['cc'], d['local']) for d in li_docs if d['status'] == 'split' and (d.get('supersedes') or d.get('ocr'))}      # cov2: a re-split or OCR record replaces the older record of the same copy
    li_docs = [d for d in li_docs if not (d['status'] != 'split' and (d['cc'], d['local']) in _newer)]
    li_rows = read_tsv(LI)
    li_count, li_present = collections.Counter(), collections.Counter()
    li_cc_of = {}
    def derive(local, url):
        m = re.search(r'/global/[^/]+/([^/]+)/', local) or re.search(r'/exchange/law/([A-Za-z]{2})/', local)
        if m:
            return m.group(1).lower()
        mm = re.search(r'\.([a-z]{2})$', url.split('/')[0].lower())
        return mm.group(1) if mm else 'xx'
    for r in li_rows:
        if len(r) < 2:
            continue
        c = derive(_tcs_expand(r[1]), r[0])
        li_count[c] += 1
        if os.path.exists(_tcs_expand(r[1])):
            li_present[c] += 1
    liparsed = {}
    for r in [x for fn_ in sorted(glob.glob(COV + '/li_parsed*.tsv')) for x in read_tsv(fn_)]:      # cov2: li_parsed_u.tsv, li_parsed_ocr.tsv beside li_parsed.tsv
        if r and r[0] != 'cc':
            liparsed[(r[0].upper(), r[1])] = r
    doc_by_cc = collections.defaultdict(list)
    for d in li_docs:
        cc = d['cc'].lower()
        st = d['status']
        row = liparsed.get((d['cc'], os.path.basename(d.get('act_slug', ''))))
        if st == 'split' and row and (int(row[3] or 0) or int(row[4] or 0) or row[2] != 'none'):
            state, det, reason = 'parsed', row[2], ''
        elif st == 'split':
            state, det = 'held_unparsed', ''
            reason = 'split into provisions; detector not run' + (' (%s)' % row[6] if row and len(row) > 6 else ' yet')
        else:
            state, det = 'held_unparsed', ''
            reason = {'guidance': 'guidance (circular, form, notice or similar): kept apart, not parsed',
                      'unsplit': 'statute text held but no article structure found; not parsed',
                      'data': 'data record (rates), no statute text', 'no_text': 'copy is a page shell or stub, no statute text',
                      'not_tax': 'not a tax text (fewer than 10 tax-word hits)', 'not_converted': d.get('reason', 'not converted'),
                      'missing': 'local copy missing on disk', 'error': d.get('reason', 'error')}.get(st, st)
        x = dict(cc=d['cc'], base=cc, title=d.get('title') or os.path.basename(d['local']), source='law_index', url=d['url'], local=d['local'],
                 key=(d['cc'], d.get('act_slug', '')), tags='', provisions=d.get('nprov', 0), kind=d.get('kind') or st, repo='',
                 detectors=det, state=state, reason=reason, lang=d.get('lang', ''), li_status=st, date=d.get('date', ''))
        if st in ('not_tax', 'data', 'missing', 'no_text'):
            x['state'] = 'held_unparsed' if st in ('not_tax', 'no_text') else 'held_unparsed'
        acts.append(x)
        doc_by_cc[cc].append(x)
    # --- cited acts, matched against held texts (by number token or title tokens)
    cited_rows = []
    for cc, m in models.items():
        held = doc_by_cc.get(cc, []) + [x for x in acts if x['source'] != 'law_index' and x['base'] == cc]
        heldtxt = [(x, nrm(x['title'] + ' ' + x['url'] + ' ' + os.path.basename(x['local']))) for x in held]
        for k, n in m['cited'].most_common(120):
            num = re.search(r'\b(\d{2,5}(?:[/-]\d{2,4})?)\b', k)
            toks = [t for t in re.findall(r'[^\W\d_]{4,}', k) if t not in ('income', 'value', 'added', 'ordinance', 'regulations', 'statute', 'decree')]
            match = None
            for x, tx in heldtxt:
                if num and re.search(r'(?<!\d)' + re.escape(num.group(1)) + r'(?!\d)', tx):
                    match = x; break
                if not num and len(toks) >= 2 and all(t in tx for t in toks):
                    match = x; break
            cited_rows.append(dict(cc=cc.upper(), base=cc, title=k, mentions=n, match=match))
    for c in cited_rows:
        if c['match'] is not None:
            c['match'].setdefault('cited_by_model', 0)
            c['match']['cited_by_model'] += c['mentions']
            if not c['match']['source'].endswith('+cited'):
                c['match']['source'] += '+cited'
        else:
            acts.append(dict(cc=c['cc'], base=c['base'], title=c['title'], source='cited', url='', local='', key=(c['cc'], c['title']), tags='',
                             provisions=0, kind='statute?', repo='', detectors='', state='cited_only',
                             reason='cited by the model (%d mentions); no held text matched by number or title' % c['mentions'], cited_by_model=c['mentions']))
    # --- candidates, patterns, judged per act and per cc
    cand_cc, cand_act, cid2 = collections.Counter(), collections.Counter(), {}
    for fn in glob.glob(DETDIR + '/candidates/*.jsonl'):
        for l in open(fn, encoding='utf-8', errors='replace'):
            try:
                o = json.loads(l)
            except Exception:
                continue
            j = (o.get('jurisdiction') or '')
            j = jn(j)
            cand_cc[cc_base(j)] += 1
            cand_act[(j, o.get('act'))] += 1
            if o.get('id'):
                cid2[o['id']] = (j, o.get('act'))
    pat_cc, pat_act, pat2cc = collections.Counter(), collections.Counter(), {}
    if os.path.exists(DETDIR + '/patterns.jsonl'):
        for l in open(DETDIR + '/patterns.jsonl'):
            try:
                p = json.loads(l)
            except Exception:
                continue
            js = {cid2[m][0] for m in p.get('members', []) if m in cid2}
            pat2cc[p['pattern']] = {cc_base(j) for j in js}
            for c in pat2cc[p['pattern']]:
                pat_cc[c] += 1
            for m in p.get('members', [])[:1]:
                if m in cid2:
                    pat_act[cid2[m]] += 1
    judged_cc, fault_cc, merr_cc = collections.Counter(), collections.Counter(), collections.Counter()
    for fn in glob.glob(DETDIR + '/judged/*.jsonl'):
        for l in open(fn, encoding='utf-8', errors='replace'):
            try:
                o = json.loads(l)
            except Exception:
                continue
            for c in pat2cc.get(o.get('pattern'), ()):
                judged_cc[c] += 1
                v = (o.get('verdict') or '').lower()
                if v == 'fault':
                    fault_cc[c] += 1
                if v == 'model_error':
                    merr_cc[c] += 1
    for x in acts:
        x['candidates'] = cand_act.get((x['cc'], x['key'][1]), 0) if x['source'] != 'law_index' else cand_act.get((x['cc'], x['key'][1]), 0)
        x['patterns'] = pat_act.get((x['cc'], x['key'][1]), 0)
    # --- detectors run per jurisdiction
    collide_repos = re.findall(r"'([a-z-]+-law)'", open(DETDIR + '/detectors/collide.py').read().split('DEFAULT_REPOS')[1].split(']')[0])
    collide_cc = {cc_base(repo_cc(r, repo_code.get(r, ''))[0]) for r in collide_repos}
    lang_cc = {cc_base(r[0]) for r in read_tsv(DETDIR + '/lang_pairs.tsv') if r}
    xb4 = {os.path.basename(p)[:-6] for p in glob.glob(XB4 + '/tree/bin/*global')}
    det_cc = collections.defaultdict(set)
    for x in acts:
        for dd in (x['detectors'] or '').split(','):
            if dd:
                det_cc[x['base']].add(dd)
    jrows = []
    types_count = collections.Counter()
    for cc in ccs:
        m = models[cc]
        det = set(det_cc.get(cc, set()))
        if cc in collide_cc: det.add('collide')
        if cc in lang_cc: det.add('lang')
        if m['source']: det.add('bands')
        if cc in xb4: det.add('marginal')
        ncorp = corpus_acts.get(cc, 0)
        parsed_corpus = any(x['base'] == cc and x['state'] == 'parsed' and x['source'] in ('corpus', 'gitlaw') for x in acts)
        parsed_li = any(x['base'] == cc and x['state'] == 'parsed' and x['source'].startswith('law_index') for x in acts)
        for t in m['types']:
            types_count[t] += 1
        jrows.append(dict(cc=cc.upper(), name=NAME.get(cc, cc), region=region(cc), tax_types=','.join(t for t in TYPES if t in m['types']),
                          acts_cited=len(m['cited']), law_index_rows=li_count.get(cc, 0), law_index_present=li_present.get(cc, 0), corpus_acts=ncorp, gitlaw_acts_listed=gitlaw_known.get(cc, 0),
                          detectors_run=','.join(sorted(det)), parsed_corpus=int(parsed_corpus), parsed_law_index=int(parsed_li),
                          parsed_any=int(parsed_corpus or parsed_li), candidates=cand_cc.get(cc, 0), patterns=pat_cc.get(cc, 0),
                          judged=judged_cc.get(cc, 0), faults=fault_cc.get(cc, 0), model_errors=merr_cc.get(cc, 0),
                          model_source=m['source'].replace(HOME, '~')))
    # --- write
    os.makedirs(COV, exist_ok=True)
    jcols = list(jrows[0].keys())
    with open(COV + '/jurisdictions.tsv', 'w', encoding='utf-8') as f:
        f.write('\t'.join(jcols) + '\n')
        for r in jrows:
            f.write('\t'.join(str(r[c]) for c in jcols) + '\n')
    acols = ['cc', 'subnational', 'act_title', 'source', 'kind', 'official_url', 'local_text_path', 'state', 'parsed', 'detectors_run', 'provisions', 'candidates', 'patterns',
             'cited_by_model', 'lang', 'source_date', 'tags', 'reason']
    def tt(s):
        return re.sub(r'[\t\r\n]+', ' ', str(s))[:300]
    # 3 Dec 2026: a corpus act folder holding only README.md (and record.json) has no text: listed, not held
    for x in acts:
        if x.get('state') == 'held_unparsed' and x.get('source', '').startswith('corpus'):
            _d = os.path.join(DETDIR, x['local'])
            try:
                _fs = set(os.listdir(_d)) if os.path.isdir(_d) else None
            except OSError:
                _fs = None
            if _fs is not None and _fs <= {'README.md', 'record.json'}:
                x['state'] = 'known_not_held'; x['reason'] = 'act folder holds only a README: the repository has no text of it'
    # 4 Dec 2026: a held law the first full read has read in full (every chunk answered, sweep/full/out/read.jsonl) counts as read
    # in full: state 'parsed', detector 'fces_read'. Matched on the worklist's source_path / read_path = this row's local path.
    _fr, _fw = DETDIR + '/sweep/full/out/read.jsonl', DETDIR + '/sweep/stage0/worklist.tsv'
    if os.path.exists(_fr) and os.path.exists(_fw):
        _got, _need = collections.defaultdict(set), {}
        for _l in open(_fr, encoding='utf-8', errors='replace'):
            try:
                _d = json.loads(_l)
            except Exception:
                continue
            if not _d.get('answered'):
                continue
            _c = _d.get('chunk') or [1, 1]
            _got[_d.get('id')].add(int(_c[0])); _need[_d.get('id')] = int(_c[1])
        _full = {i for i, k in _got.items() if len(k) >= _need.get(i, 1)}
        _paths = set()
        csv.field_size_limit(10 ** 9)
        for _r in csv.DictReader(open(_fw, encoding='utf-8'), delimiter='\t'):
            if _r.get('id') in _full:
                for _k in ('source_path', 'read_path'):
                    _p = (_r.get(_k) or '').strip().rstrip('/')
                    if _p:
                        _paths.add(_p.replace(TCS_ROOT, '~'))
        _n = 0
        for x in acts:
            if x.get('state') == 'held_unparsed' and (x.get('local') or '').rstrip('/').replace(TCS_ROOT, '~') in _paths:
                x['state'] = 'parsed'; x['detectors'] = ','.join(filter(None, [x.get('detectors'), 'fces_read'])); x['reason'] = ''
                _n += 1
        print('fces_read: %d laws read in full by the first full read, %d of them had no detector' % (len(_full), _n))
    # 3 Dec 2026: not law text -> state 'not_law' (kept in acts.tsv, left out of the law counts like decisions)
    for x in acts:
        if x.get('state') in ('held_unparsed', 'parsed') and (x.get('kind') in ('not_tax', 'no_text', 'data', 'guidance') or 'lean-proofs' in str(x.get('local') or '') or re.search(r'(^|[/_.-])(pwc|kpmg|deloitte)[/_.-]|[/_.-]faq[/_.-]', str(x.get('local') or ''), re.I)):
            x['state'] = 'not_law'
    with open(COV + '/acts.tsv', 'w', encoding='utf-8') as f:
        f.write('\t'.join(acols) + '\n')
        for x in sorted(acts, key=lambda x: (str(x['cc'] or ''), x['source'], str(x['title'] or ''))):
            f.write('\t'.join(tt(v) for v in [x['cc'], x.get('subnational', ''), x['title'], x['source'], x['kind'], x['url'], x['local'].replace(HOME, '~'), x['state'],
                                              int(x['state'] == 'parsed'), x['detectors'], x['provisions'], x['candidates'], x['patterns'],
                                              x.get('cited_by_model', ''), x.get('lang', ''), x.get('date', ''), x['tags'], x['reason']]) + '\n')
    # --- summary
    reg = collections.OrderedDict()
    for r in jrows:
        g = reg.setdefault(r['region'], dict(models=0, with_text_held=0, parsed_before_law_index=0, parsed_after=0, models_only=0, law_index_rows=0, corpus_acts=0))
        g['models'] += 1
        g['with_text_held'] += int(r['law_index_present'] > 0 or r['corpus_acts'] > 0)
        g['parsed_before_law_index'] += r['parsed_corpus']
        g['parsed_after'] += r['parsed_any']
        g['models_only'] += int(not r['parsed_any'])
        g['law_index_rows'] += r['law_index_rows']
        g['corpus_acts'] += r['corpus_acts']
    states = collections.Counter(x['state'] for x in acts)
    by_src = collections.defaultdict(collections.Counter)
    for x in acts:
        by_src[x['source']][x['state']] += 1
    def act_type(x):
        s = (x['title'] + ' ' + x['tags'] + ' ' + x['local']).lower()
        for t, rx in (('income_personal', r'income|inkomst|tulo|dohod|renta|impôt sur le revenu|einkommen|所得|salary|wage|payroll'), ('corporate', r'corporat|company|profit|sociét|körperschaft|法人'),
                      ('vat_gst', r'value.added|\bvat\b|\bgst\b|\btva\b|\biva\b|umsatz|consumption|消費|sales tax|arvonlis|mervärde|pdv|dph'), ('social_contributions', r'social|pension|insurance|contribution|ssc|health|unemployment|bảo hiểm'),
                      ('inheritance_gift', r'inherit|estate|gift|succession|perint|dědic|nasled|erb'), ('property_transfer', r'property|land|stamp|transfer|real estate|vehicle|fastighet|grund|vero.*kiinteist'),
                      ('other', r'excise|customs|duty|tariff|zoll|douane|akciz|wealth|capital gain')):
            if re.search(rx, s):
                return t
        return 'unclassified'
    act_types = collections.Counter(act_type(x) for x in acts)
    n = len(jrows)
    cov = collections.OrderedDict()
    cov['built_utc'] = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    cov['definitions'] = {'known_not_held': 'listed in the git-law inventory (INVENTORY.json), no text on disk: a fourth state beside the three above',
                          'parsed': 'read in full: a text detector (xref/defs) ran on the act (detector log line or coverage/li_parsed.tsv), or the first full read read every chunk (fces_read)',
                          'held_unparsed': 'text is on disk, no detector ran on it (reason column in acts.tsv)',
                          'cited_only': 'cited by a model, no held text matched (heuristic: act number or title tokens)',
                          'parsed_before': 'jurisdictions with at least one corpus/git-law act read by xref or defs (before the LAW_INDEX conversion)',
                          'parsed_after': 'the same, plus acts converted from LAW_INDEX and run through xref/defs',
                          'jurisdiction_code': 'model cc; subnational corpus repos (AR-B, US-CA ...) count under their country'}
    cov['totals'] = dict(models=n, regions=len(reg), law_index_rows=len(li_rows), law_index_present=sum(li_present.values()), corpus_acts=sum(corpus_acts.values()), gitlaw_acts_listed_not_in_corpus=sum(gitlaw_known.values()),
                         acts_total=len(acts), jurisdictions_with_text_held=sum(1 for r in jrows if r['law_index_present'] or r['corpus_acts']),
                         jurisdictions_parsed_before=sum(r['parsed_corpus'] for r in jrows), jurisdictions_parsed_law_index=sum(r['parsed_law_index'] for r in jrows),
                         jurisdictions_parsed_after=sum(r['parsed_any'] for r in jrows), jurisdictions_models_only=sum(1 for r in jrows if not r['parsed_any']),
                         candidates=sum(cand_cc.values()), judged=sum(judged_cc.values()))
    cov['by_region'] = reg
    cov['parsed_vs_models_only'] = dict(parsed_text_and_model=[r['cc'] for r in jrows if r['parsed_any']], models_only=[r['cc'] for r in jrows if not r['parsed_any']])
    cov['acts_by_state'] = dict(states, by_source={k: dict(v) for k, v in by_src.items()})
    cov['shares_by_tax_type'] = {t: dict(models=types_count.get(t, 0), share=round(types_count.get(t, 0) / n, 3)) for t in TYPES}
    cov['acts_by_tax_type'] = dict(act_types)
    cov['li_conversion'] = dict(collections.Counter(d['status'] for d in li_docs))
    cov['notes'] = 'cited-act detection is a regex over the Lean sources (comments and doc-strings); tax types come from module names and keyword counts; see build_coverage.py'
    json.dump(cov, open(COV + '/coverage.json', 'w'), indent=1, ensure_ascii=False)
    if not quiet:
        print(json.dumps(cov['totals']), dict(states))


if __name__ == '__main__':
    main()
