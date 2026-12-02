#!/usr/bin/env python3
"""repealcite (repeal1, 30 Nov 2026): a LIVE provision that cites a provision the same act shows as repealed, omitted, derogated or deleted.

For every held act (corpus/, corpus_found/, corpus_li/, and the git-law acts through their guarded draftlib caches only):
  1. stubs      provisions whose whole current text is a repeal stub ('Repealed', '[Omitted]', 'Derogado', 'Abrogé', 'Aufgehoben', 'Abrogato',
                'Revogado', '(Deleted)', 'Reserved', '...', and the same in about 40 languages); a range file (815-820) stubs every number in it;
                a numbered sub-paragraph stub inside a live provision ('(3) [Repealed]') stubs 'P(3)'.
                'Section N is repealed / omitted' statements inside the act stub N when N is not held (kind repealed-deleted).
  2. citers     every live provision of the act that cites a stub by a same-act reference (xref.refs rules + a dotted pass for 13.3 style).
  3. noise      citers that are stubs, history/editorial notes, amending instructions, transitional or saving text that names the old law on
                purpose, 'as in force before' wording; stubs whose number is also a live heading elsewhere; the xref noise filters (range files,
                contents headings) for deleted targets.
repeal2 (30 Nov 2026): cross-act references (--cross: "section N of the X Act", "art. N CGI", "§ N EStG" where X is a held act of the same jurisdiction, resolved by exact
title / cap / year or a held-act abbreviation, and N is a stub of X; kind repealed-stub-crossact), the Swiss cantonal LexWork acts (corpus_found/CH-*), and noise rules
taken from the 136 artefact verdicts (editorial and history notes, other-act wording in 12 languages, quoted amendments, contents and amendment tables).
Writes candidates/repealcite.jsonl (kind repealed-stub | repealed-deleted; subkind whole | range | sub | stated) and a per-act log.

usage: repealcite.py [--files LIST.tsv (repeal3: flat text files read in place; columns path, cc, lang, act id, title, official_url)] [--sources corpus,found,li,git] [--out PATH] [--log PATH] [--limit N] [--cross PATH] [--only-repos corpus:CH-AG,...] [--catalog PATH]
       repealcite.py --selftest
"""
import os, sys, re, json, gzip, glob, collections, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from draftlib import *
import xref

# ---- stub vocabulary (all languages together: acts mix languages) ------------------------------------------------------------
_W = [
    r'repealed|omitted|deleted|revoked|rescinded|reserved|expired|spent|cancell?ed|vacant|lapsed|intentionally\s+(?:left\s+)?blank|not\s+in\s+use|no\s+longer\s+in\s+(?:force|use)|\[?omitted\]?',
    r'derogad[oa]s?|suprimid[oa]s?|sin\s+contenido|sin\s+efecto|revogad[oa]s?|abrogad[oa]s?|abrogat[oa]|abrogat[ăa]|abrogé[e]?s?|supprimé[e]?s?|devenu[e]?\s+sans\s+objet|omissis|soppress[oa]|r[ée]serv[ée]e?|reservad[oa]|riservato|eliminad[oa]|anulad[oa]',
    r'aufgehoben|weggefallen|gestrichen|entfallen|vervallen|ingetrokken|opgeheven|upph[äa]vd|upph[äa]vt|upph[öo]rt|oph[æa]vet|bortfaldet|opphevet|bortfalt|kumottu|poistettu|frist\s+verstrichen',
    r'uchylon[yae]|skre[śs]lon[yae]|zru[šs]en[aoeýé]?|vypu[šs]t[ěe]n[oy]?|vypusten[ýoy]|zrušený|brisan[oa]?|prestao\s+va[žz]iti|prestal[ao]?\s+va[žz]iti|črtan|razveljavljen[oa]?|prenehal[oa]?\s+veljati',
    r'утратил[аи]?\s+силу|утратила\s+силу|исключен[аоы]?|отменен[аоы]?|отм\.|виключено|втратила\s+чинність|втратив\s+чинність|скасовано|изтрит|отпаднал[аои]?',
    r'hat[áa]lyon\s+k[ií]v[üu]l|hat[áa]ly[áa]t\s+vesztette|mülga|yürürlükten\s+kaldırıl\w*|kaldırılmıştır|καταργ[ήη]θηκε|καταργείται|καταργημένο|netekęs\s+galios|panaikint\w*|zaudējis\s+spēku|izslēgts|kehtetu|kehtetud|välja\s+jäetud',
    r'dicabut|dihapus\w*|削除|删除|刪除|废止|廢止|삭제|ملغ[ىاي]ة?|בוטל|bị\s+bãi\s+bỏ|đã\s+bị\s+xóa|bãi\s+bỏ|ยกเลิก|shfuqizuar|hequr',
]
STUBW = '(?:' + '|'.join(_W) + ')'
STRONGW = r'(?:repealed|omitted|deleted|revoked|derogad[oa]s?|abrogad[oa]s?|abrog[ée]e?s?|aufgehoben|revogad[oa]s?|suprimid[oa]s?|supprim[ée]e?s?)'
REENACT = re.compile(r'\bnew,\s*(?:SG|AS|ДВ|No)\b|,\s*нов\b|\(new\b|\bnew\s*[-–]\s*(?:SG|ДВ)|re-?enacted|as\s+substituted|zmieniony\s+brzmieniem', re.I)
TOC_STUB = re.compile(r'^(?:deleted|repealed|omitted)\d{0,3}\*?\s*\[?(?:sub-?part|part|chapter|division|heading)\b', re.I)
LABEL2 = re.compile(r'^\s*(?:(?:section|sec\.?|s\.|articles?|arts?\.?|art[ií]culos?|artigos?|artikel|§§?|madde|člen|članak|статья|pasal|neni)\s*\d[\w.\-–^/()]*(?:\s*(?:bis|ter|quater|quinquies|sexies|[A-Z]{1,2}(?![a-z])))?\s*[º°ª.]*\s*[.:)\-–—]*\s*|제\s*\d+\s*조(?:의\s*\d+)?\s*|第[\d〇一二三四五六七八九十百千]+条(?:の[\d〇一二三四五六七八九十百千]+)?\s*|第[\d一二三四五六七八九十百千]+條\s*)', re.I)
STUB_START = re.compile(r'^[\[\(\*_\s–—\-:.]*(?:(?:comma|articolo|art[ií]culo|article|artigo|section|paragraph|párrafo|apartado)\s+)?' + STUBW + r'(?![^\W\d_])', re.I)
STUB_BRACKET = re.compile(r'[\[\(]\s*' + STUBW + r'(?![^\W\d_])', re.I)
STUB_AFTER_TITLE = re.compile(r'^[^\n\d]{1,100}?[.:]\s*' + STUBW + r'(?![^\W\d_])', re.I)
DOTS = re.compile(r'^[\s.…\-–—*_\[\]()]{1,40}$')
LABEL = re.compile(r'^[#*_\s>]*(?:(?:section|sec\.?|s\.|ss\.|sections|articles?|arts?\.?|art[ií]culos?|artigos?|artikel|§§?|paragraph|par\.|madde|člen|članak|член|статья|статті|pasal|neni|第)\s*)?\d[\w.\-–^/()]*(?:\s*(?:bis|ter|quater|quinquies|sexies|septies|octies|[A-Z]{1,2}(?![a-z])))?\s*[º°ª.]*\s*[.:)\-–—]*\s*', re.I)
INVIS = re.compile('[­​‌‍⁠﻿]')
RANGE = re.compile(r'(\d{1,4})\s*[a-z]{0,2}\s*(?:to|à|a|al|au|-|–|—|through|thru|until|bis|do|až|po)\s*(\d{1,4})', re.I)


def stub_text(text):
    """-> (is_stub, body) : the body is the provision text without its heading label, collapsed"""
    t = INVIS.sub('', text)
    lines = [l.strip() for l in t.splitlines() if l.strip()]
    if not lines:
        return False, ''
    first = LABEL.sub('', lines[0], count=1)
    first = LABEL2.sub('', first, count=1)      # a second label: '# 8 Article 8. Repealed', '# 63-3 제63조의3 삭제'
    rest = ([first] if first.strip() else []) + lines[1:]
    if rest and not first.strip():
        rest[0] = LABEL2.sub('', rest[0], count=1)      # the label alone on the first line, the second label on the next
    cell = re.split(r'\s{3,}', rest[0], 1)[0] if rest and re.search(r'\S\s{3,}\S', rest[0]) else ''
    if cell and len(cell) <= 120 and STUB_START.match(cell):
        return True, re.sub(r'\s+', ' ', cell)      # two-column page text: the stub is the first cell, the rest is the neighbouring column
    body =re.sub(r'\s+', ' ', ' '.join(rest)).strip()
    if not body:
        return False, ''
    if rest and len(rest) <= 8 and all(re.match(r'^[\(\[]?\d{1,3}[A-Za-z]?(?:\s*[–-]\s*\d{1,3})?[\)\]]?[.]?\s*[\[\(\*_]*\s*' + STUBW + r'(?![^\W\d_])', l, re.I) for l in rest) and not REENACT.search(body[:240]) and not re.search(r'\.{5,}|(?:\.\s){6,}', body):
        return True, body      # every numbered paragraph is a stub: the article is repealed
    if TOC_STUB.match(body) or REENACT.search(body[:240]):
        return False, body      # a footnote marker before a contents heading; a unit re-enacted ('repealed ..., new, SG No. 96/2019')
    if re.match(r'^(?:les?\s+dispositions?|la\s+disposition|the\s+provisions?|section\s+\d|articles?\s+\d|art\.\s*\d|las?\s+disposici[oó]n|le\s+disposizioni)\b', body, re.I):
        return False, body      # a repeal clause of an amending text ('Les dispositions de l'article 147 bis sont abrogées'), not a stub
    if len(body) > 320 or re.search(r'\.{5,}|(?:\.\s){6,}', body):
        return False, body      # a long text, or a contents line with leaders: not a stub
    if DOTS.match(body) and re.search(r'\.\.|…', body):
        return True, body
    for l in rest[:3]:
        l2 = LABEL.sub('', l, count=1) if re.match(r'^[#*_\s>]*\d', l) else l
        if STUB_START.match(l2) or STUB_START.match(l):
            return True, body
    if len(rest) <= 2 and not re.match(r'^\(?\w{1,3}\)', body):
        mb = STUB_BRACKET.search(body[:200]) or STUB_AFTER_TITLE.match(body)
        if mb and len(body) - mb.end() <= 140:
            return True, body
    return False, body


SUB_STUB = re.compile(r'(?m)^[ \t>*_-]*(?:[\(\[]\s*(\d{1,3}[A-Za-z]?(?:\s*[–-]\s*\d{1,3})?|[a-z]{1,2}|[ivxl]{1,5})\s*[\)\]]|(\d{1,3})\.)\s*[\[\(\*_]*\s*' + STUBW + r'(?![^\W\d_])[^\n]{0,160}$', re.I)

_SUBW = r'(?:apartado|p[áa]rrafo|punto|subsection|paragraph|comma|commi|alin[ée]a|absatz|abs\.|stk\.|ledd|ust\.|sub-?section)'
# '3.' alone on a line, the stub on the next ('3.\n\nCOMMA ABROGATO DALLA L. ...')
SUB_STUB_B = re.compile(r'(?m)^[ \t>*_-]*\(?(\d{1,3}[A-Za-z]?|[a-z]{1,2})[.)\]]?[ \t]*\n+[ \t]*(?:(?:comma|paragraph|p[áa]rrafo|apartado)\s+)?[\[\(\*_]*' + STUBW + r'(?![^\W\d_])[^\n]{0,160}$', re.I)
# 'Se deroga el apartado 3', 'subsection (3) is repealed'
SUB_STUB_C = re.compile(r'(?:se\s+(?:deroga|suprime)|queda\s+derogad[oa]|derogad[oa]|abrog\w+|supprim\w+)\s+(?:el\s+|la\s+|le\s+|the\s+)?' + _SUBW + r'\s*\(?(\d{1,3}[a-z]?(?:\.[a-z]\))?)\)?(?![\w])[^\n]{0,80}', re.I)
SUB_STUB_D = re.compile(_SUBW + r'\s*\(?(\d{1,3}[a-z]?)\)?\s+(?:is|was|has\s+been|fue|queda|est|è|é)?\s*(?:hereby\s+)?' + STRONGW + r'(?![^\W\d_])[^\n]{0,80}', re.I)
PRE_SUB = re.compile(_SUBW + r'\s*\(?(\d{1,3}[a-z]?)\)?\s+(?:del?|of|du|des|dell[\'’]|dello|della|do|da)\s+(?:the\s+)?$', re.I)

# a statement 'section 12 is repealed' inside the act
STATED = re.compile(r'(?P<ids>(?:sections?|ss?\.|articles?|arts?\.|art[ií]culos?|artigos?|§§?)\s+\d{1,4}[A-Za-z]{0,2}(?:\s*(?:,|and|or|to|y|e|et|und|a|ou)\s*\d{1,4}[A-Za-z]{0,2})*)\s*(?:\([^)]{1,12}\)\s*)?(?:of\s+this\s+(?:Act|Ordinance|Code|Law)\s*)?(?:is|are|was|were|has\s+been|have\s+been|stands?|shall\s+be|se\s+deroga|queda(?:n)?|est|sont|ist|sind|é|são|fica(?:m)?)\s+(?:hereby\s+|expressly\s+|also\s+)?(?:repealed|omitted|deleted|revoked|derogad[oa]s?|abrogad[oa]s?|abrogé[e]?s?|aufgehoben|revogad[oa]s?)', re.I)

# ---- context rules -------------------------------------------------------------------------------------------------------------
HIST_LINE = re.compile(r'^[\s>*_\-]*[\[\(]?\s*(?:amended|inserted|added|substituted|repealed|omitted|renumbered|source|note|notes|history|editor|editorial|annotation|cross[- ]?reference|historical|legislative\s+history|nota|fonte|fuente|historique|anmerkung|ver\s+nota|modifi[ée]\s+par|modificado|ajout[ée])\b', re.I)
HIST_NEAR = re.compile(r'\bNo\.?\s*\d+\s+of\s+(?:19|20)\d\d\s+(?:s|ss|sch)\.?\s*\d|\)\s*\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+(?:19|20)\d\d\b|\bby\s+(?:omitting|substituting|inserting|deleting|repealing|adding|replacing)\b|:\s*(?:inserted|amended|repealed|substituted|added|replaced|omitted)\b,?[\s(]*(?:on|with|from)\b|amendments?\s+made\s+by\b|(?:inserted|added|substituted|amended|replaced|renumbered|enacted|repealed|omitted|introduced|re-?numbered)\s+(?:by|in|under|via)\b|(?:Act|Law|Ordinance|Decree|Loi|Ley|Lei|Decreto)\s+(?:No\.?\s*)?\d+\s*(?:/\s*\d+)?\s*(?:of|de|du|del|din)?\s*(?:19|20)\d\d\s*,?\s*(?:s|sec|art|§)\b|(?:inserted|ajouté|introducido|incluído|aggiunto|eingefügt)\s+(?:par|por|dal|durch)\b', re.I)
AMEND_PRE = re.compile(r'개정한다|으?로\s*한다|를\s*삭제한다|를\s*다음과\s*같이|を次のように改め|を削る|に改める|(?:is|are|shall\s+be|be)\s+(?:hereby\s+)?(?:amended|repealed|omitted|substituted|inserted|deleted|renumbered)\b|\bamend(?:ed|s)?\b[^.]{0,60}$|insert(?:ed)?\s+(?:after|before|in)\b|\bomit\s+(?:the\s+)?(?:words?|paragraph|subsection|section)|\bsubstitute\b|\bfor\s+(?:the\s+)?words?\s+["“]|after\s+(?:section|subsection|paragraph|article)\s+\S+\s*,?\s*insert|se\s+(?:modifica|a[ñn]ade|adiciona|sustituye|suprime|introduce)|qued(?:ar[aá]|a)\s+redactad|est\s+(?:modifi[ée]|ins[ée]r[ée]|remplac[ée]|supprim[ée])|wird\s+[^.]{0,40}(?:ge[äa]ndert|eingef[üu]gt|ersetzt|gestrichen)|[èe]\s+(?:sostituit|aggiunt|modificat|soppress)|[ée]\s+(?:alterad|acrescentad|substitu[ií]d)', re.I)
TRANS = re.compile(r'zoals\s+(?:dit|dat|deze|die|het)\s+(?:artikel|bepaling|lid|wet)?\s*luidde|blijft\s+van\s+toepassing|treated\s+as\s+coming\s+into|(?:come|comes|came|coming)\s+into\s+(?:force|operation|effect)|as\s+in\s+force\s+(?:before|prior|immediately|on|at|until)|as\s+(?:it|they)\s+(?:stood|read|was|were)|as\s+(?:it|they)\s+(?:was|were)\s+in\s+force|continues?\s+to\s+(?:apply|have\s+effect)|shall\s+continue|continue[sd]?\s+in\s+force|savings?\b|saved\b|for\s+(?:the\s+)?years?\s+(?:of\s+(?:assessment|income)\s+)?(?:ending\s+)?(?:before|prior|preceding)|years?\s+of\s+assessment\s+(?:before|prior|ending\s+before)|before\s+(?:its|their|the)\s+(?:repeal|omission|deletion|revocation|commencement)|prior\s+to\s+(?:its|their|the)\s+(?:repeal|omission|deletion|revocation|commencement)|(?:before|prior\s+to)\s+(?:the\s+)?(?:coming\s+into\s+(?:force|operation)|commencement)|former(?:ly)?\b|old\s+law|previously\s+in\s+force|transitional|repealed\s+(?:section|enactment|provision|law)|formerly|hitherto|en\s+su\s+redacci[óo]n\s+(?:anterior|vigente)|redacci[óo]n\s+anterior|vigente\s+(?:hasta|antes|con\s+anterioridad)|anteriormente\s+(?:vigente|en\s+vigor)|antes\s+de\s+(?:su|la)\s+(?:derogaci[óo]n|entrada)|dans\s+sa\s+r[ée]daction|dans\s+leur\s+r[ée]daction|ant[ée]rieur(?:e|ement)?\s+(?:à|a)\s+(?:son|leur|l[\'’])|avant\s+(?:son|leur|l[\'’])\s*abrogation|in\s+der\s+(?:bis|vor|zuvor|am)\b|bis\s+zum\s+(?:in|au[ßs]er)|alte[nr]?\s+Fassung|a\s+[^,.]{0,20}\bnella\s+formulazione|previgente|nel\s+testo\s+(?:vigente|anteriore)|abrogat[oa]\s+(?:dal|con)|reda[çc][ãa]o\s+anterior|em\s+vigor\s+at[ée]|anteriormente\s+vigente|regime\s+transit[óo]rio|disposi[çc][õo]es?\s+transit[óo]rias?|disposiciones?\s+transitorias?|dispositions?\s+transitoires?|[Üü]bergangs|disposizioni\s+transitorie', re.I)
TRANS_HEAD = re.compile(r'^[\s#*_]*(?:\d+[A-Za-z]*\.?\s*)?(?:transitional|savings?|repeals?\s+and\s+savings|transitory|disposiciones?\s+transitorias|dispositions?\s+transitoires|[Üü]bergangs|disposizioni\s+transitorie|disposi[çc][õo]es\s+transit[óo]rias|temporary\s+provisions?|repeal\s+and\s+(?:saving|transition))', re.I)
SUCCESSOR = re.compile(r'replaced\s+by|substituted\s+by|renumbered|re-?enacted|now\s+(?:section|article|s\.)|see\s+(?:section|article|s\.)|moved\s+to|transferred\s+to|consolidated\s+(?:in|into)|sustituid[oa]\s+por|remplac[ée]\s+par|ersetzt\s+durch|sostituit[oa]\s+da|substitu[ií]d[oa]\s+por|(?:section|article|art\.|s\.|§)\s*\d+[A-Za-z]?\s+(?:now|replaces)', re.I)
AMEND_ACT_TITLE = xref.AMEND

# dotted references 'artículo 13.3', 'art. 68, comma 3'
DOT_SUB = re.compile(r'^\s*(?:\.|,\s*(?:comma|apartado|punto|alin\.?|alin[ée]a|par[áa]grafo|n[º°o]\.?)\s*)(\d{1,2})(?![\d])|^\s*(?:,\s*)?\(\s*(\d{1,3}[A-Za-z]?|[a-z]{1,2}|[ivxl]{1,5})\s*\)')


# ---- repeal2 noise rules (from the 136 artefact verdicts of judged/repealcite.jsonl) -------------------------------------------
AGG_NOTE = re.compile(r'AGGIORNAMENT[OI]\s*\(\d+\)[^\n]{0,260}?ha\s+disposto', re.I)
NOTE_OPEN = re.compile(r'[\(\[]\s*(?:As[ií]\s+(?:adicionad|reformad|modificad|derogad|corrid|suprimid|ampliad)|N\.\s*DE\s*E\.|Ver\s+Decreto|Sans\s+objet)', re.I)
LINE_NOTE = re.compile(r'^[\s>*_]*(?:Lov[æa]ndringen\s+vedr[øo]rer|REFORMAS\s*:|AGGIORNAMENT[OI]\s*\(\d+\)|Antecedentes\s+Normativos|Amending\s+law\b|SE\s+DEROGAN?\s*:)', re.I)
APPX_BEFORE = re.compile(r'(?:^|\n)[#*_\s]*(?:REFORMAS\s*:|List\s+of\s+Amendments|Endnotes?\b|Antecedentes\s+Normativos|Legislative\s+history|Historical\s+and\s+Statutory\s+Notes|Amending\s+law\s+Short\s+title)', re.I)
BRACKET_REN = re.compile(r'\[\s*(?:s|section|sec|art|article)\.?\s*\d+\w*\s*\]\s*$|\[\s*(?:s|section|sec)\.?\s*$', re.I)
OPEN_RANGE = re.compile(r'^\s*(?:et\s+suivants?|ss\.?(?![\w])|ff?\.(?![\w])|y\s+siguientes|e\s+seguenti|und\s+folgende[nr]?|and\s+following|et\s+seq|et\s+sqq|en\s+volgende|a\s+nast[eę]pne|и\s+следващите|a\s+následující|i\s+nast\.)', re.I)
X_POST = [
    re.compile(r'^\s*(?:\([^)]{1,12}\)\s*)*(?:(?:,|and|or)\s*(?:sections?\s+)?\d{1,4}[A-Za-z]{0,2}\s*(?:\([^)]{1,12}\)\s*){0,3}){0,4}\s*of\s+(?:the\s+)?(?:Act|Ordinance)\s+(?:No\.?\s*)?\d+', re.I),
    re.compile(r'^\s*(?:\([^)]{1,12}\)\s*)*(?:\d+[A-Za-z]?\s*)?(?:thereof\b|of\s+(?:that|the\s+said|the\s+aforesaid)\s+(?:Act|Ordinance|Law|Code)\b)', re.I),
    # DE / CH: ref + abbreviation or the genitive of a named instrument
    re.compile(r'^\s*(?:Abs(?:atz|\.)?\s*\d+\w*\s*)?(?:(?:lit|Bst|Ziff|Z|Buchstaben?|Ziffern?)\.?\s*\w{1,4}\s*){0,3}(?:(?:erster|zweiter|dritter|vierter|letzter)\s+(?:Satz|Halbsatz|Unterabsatz)\s*|Satz\s*\d+\s*)?(?:in\s+Verbindung\s+mit\s+(?:§|Art\.?)\s*\d+\w*\s*(?:Abs\.?\s*\d+\s*)?(?:lit\.\s*\w\s*)?)?(?:(?:und|oder|sowie)\s+(?:Art\.?|Artikel|§)?\s*\d{1,4}[a-z]{0,2}\s*(?:Abs\.?\s*\d+\s*)?){0,4}(?:des\s+|der\s+|nach\s+|gem[äa](?:ss|ß)\s+)?(?:[A-ZÄÖÜ]{2,8}|[A-Z][a-z]{1,5}[A-Z]{1,3})(?![\w-])'),
    re.compile(r'^\s*(?:Abs(?:atz|\.)?\s*\d+\w*\s*)?(?:(?:lit|Bst|Ziff|Z|Buchstaben?|Ziffern?)\.?\s*\w{1,4}\s*){0,3}(?:(?:erster|zweiter|dritter|vierter|letzter)\s+(?:Satz|Halbsatz|Unterabsatz)\s*|Satz\s*\d+\s*)?(?:in\s+Verbindung\s+mit\s+(?:§|Art\.?)\s*\d+\w*\s*(?:Abs\.?\s*\d+\s*)?(?:lit\.\s*\w\s*)?)?(?:(?:und|oder)\s+(?:Art\.?|Artikel|§)?\s*\d{1,4}[a-z]{0,2}\s*){0,4}(?:des|der|dem)\s+(?!(?:vorliegenden|gegenw[äa]rtigen))(?:[A-ZÄÖÜ][\w\-]*\s+(?:und\s+|oder\s+)?){0,2}(?:[A-ZÄÖÜ][\w\-]*?)?(?i:reglements?|verfassung|richtlinie|gesetz\w*|verordnung|kodex|abkommens?|vereinbarung|konkordats?|beschlusses)\b'),
    re.compile(r'^\s*(?:Abs(?:atz|\.)?\s*\d+\w*\s*)?(?:(?:erster|zweiter|dritter|vierter|letzter)\s+(?:Satz|Halbsatz|Unterabsatz)\s*|Satz\s*\d+\s*)?(?:(?:lit|Bst|Ziff|Z)\.?\s*\w{1,4}\s*){0,3}(?:der|des|dem)\s+(?:in\s+[^.;]{0,25}?\s+)?(?:oben\s+)?(?:genannten|zitierten|erw[äa]hnten)\b'),
    # ES
    re.compile(r'^[\s\d.,)ºª°a-z]{0,30}?(?:de|del)\s+(?:la\s+)?(?:misma\s+(?:norma|ley|disposici[oó]n)|(?:citad[oa]|dich[oa])\s+(?:Ley|Decreto|Real\s+Decreto|norma|c[oó]digo|texto)|Constituci[oó]n|Orden\b|Ley\s+Org[aá]nica|(?:Real\s+)?Decreto|texto\s+refundido|Directiva|Reglamento\s*\(|decreto\s+con\s+fuerza)', re.I),
    # IT
    re.compile(r'^[\s\d,\w)°]{0,25}?(?:della|del|dello|dell[\'’]|dal|dei)\s+(?:L\.|l\.r\.|l\.\s|legge\b(?!\s+presente)|D\.Lgs\.|d\.lgs\.|D\.P\.R\.|d\.p\.r\.|D\.L\.|d\.l\.|decreto|T\.U\.|testo\s+unico|codice|Costituzione|regolamento)'),
    # NL
    re.compile(r'^\s*(?:,?\s*(?:lid|onder|sub)\s*\w+\s*)*(?:,?\s*onder\s+\w+(?:\s+tot\s+en\s+met\s+\w+)?(?:\s+en\s+\w+)?\s*)?,?\s*van\s+(?:de\s+|het\s+|een\s+)?(?:richtlijn|verordening|hetzelfde|dezelfde|voornoemde?|genoemde|(?:[A-Z]\w*wet|Wet)\b|[A-Z]\w*wetboek\b)'),
    # FR
    re.compile(r'^\s*(?:,?\s*(?:alin[ée]as?|al\.|§|\d+°?|[a-z]°|et|ou|à)\s{0,2}(?:\d{1,3}[a-z]{0,2}\b)?){0,8},?\s*(?:du|de\s+la|de\s+ce|des)\s+(?:m[eê]me|Charte|ce\s+(?:d[ée]cret|code|arr[eê]t[ée])|pr[ée]cit[ée]e?|susdit[e]?|dit[e]?\s+(?:loi|code))\b', re.I),
    # BG
    re.compile(r'^\s*(?:,?\s*(?:ал\.?|т\.?|б\.?|буква|ст\.?|чл\.?|и|или)\s{0,2}[\d\w()]{0,6}){0,8}\s*(?:от\s+(?:същия|същата|същото)\s+(?:закон|кодекс|наредба)|от\s+Закона\s|от\s+Кодекса)', re.I),
]
PL_CHAIN = re.compile(r'^(?:[\s,;]|(?:art|ust|pkt|lit)\b\.?|\b\d+[a-z]{0,2}\b|§|\bi\b|\boraz\b|\blub\b|\balbo\b|[–-]|\(\w{1,3}\)){0,60}\s*(?:ustaw\w*|rozporz[aą]dzeni\w*|kodeks\w*|dyrektyw\w*)\s+(?:z\s+dnia|o\b|–|nr|\w+\s+z\s+dnia)', re.I)
KO_CHAIN = re.compile(r'[」』]\s*제[\d조의항호목ㆍ,·\s부터까지및또는에따른제각가나다라마바사)(]{0,120}$')
JA_PARENT = re.compile(r'(?:法|令|規則|条約)第?\s*$|(?:同|当該|該)?(?:法|令)第[^。]{0,60}?(?:及び|又は|若しくは|並びに|、)\s*第?\s*$')
GUILLEMET = ('«', '»')
CITER_STUB_LINE = re.compile(r'^[#*_\s>]*(?:[^\n(\[]{0,60}?)[\(\[]\s*(?:derogad|abrogat|repealed|revogad|abrog|aufgehoben|supprim|uchylon|omitted)\w*\s*[\)\]]\s*$', re.I)
AMEND_HEAD = re.compile(r'^[#*_\s]*(?:art(?:icle|\.|[ií]culo)?\s*)?\d+\w*[.°º]?\s*[-–.:]?\s*(?:À|A|Dans|In|Aan|En)\s+(?:l[\'’]\s*)?(?:article|artikel|art[ií]culo)\s+\d', re.I)
REPEALS_HEAD = re.compile(r'^[#*_\s\d.]*(?:schedule\s+\w+\s*[-–.:]?\s*)?(?:repeals?\b|enactments?\s+(?:repealed|revoked)|acts?\s+repealed|legislation\s+repealed|repealed\s+legislation)', re.I)
CONTENTS_HEAD = re.compile(r'(?:table\s+of\s+contents|arrangement\s+of\s+sections|satura\s+r[āa]d[īi]t[āa]js|inhaltsverzeichnis|sommaire|[ií]ndice\s+general)', re.I)
EXAMPLE_CTX = re.compile(r'(?:^|\n)\s*(?:Example|For\s+example)\b|A\s+reference\s+to\s+["“]sections?\s', re.I)


def extra_noise(body, s, e, prov_text):
    """repeal2: noise rules shared by same-act and cross-act references -> rule name or ''"""
    a0 = body.rfind('\n', 0, s) + 1
    b0 = body.find('\n', e)
    if LINE_NOTE.match(body[a0:b0 if b0 >= 0 else len(body)]):
        return 'editorial-note'
    pre0 = body[max(0, s - 300):s]
    if AGG_NOTE.search(body[max(0, s - 500):s]):
        return 'editorial-note'      # inside a Normattiva 'AGGIORNAMENTO (n) Il D.Lgs. ... ha disposto:' block
    mo = None
    for mo in NOTE_OPEN.finditer(pre0):
        pass
    if mo and not re.search(r'[\)\]]', pre0[mo.end():]):
        return 'editorial-note'      # inside a '(Así adicionado por ...)' / '[N. DE E. ...]' note
    if APPX_BEFORE.search(body[:s]):
        return 'history-appendix'
    if body[max(0, s - 3):s].rstrip().endswith('[') and body[e:e + 3].lstrip().startswith(']'):
        return 'renumbering-tag'
    if OPEN_RANGE.match(body[e:e + 30]):
        return 'open-range'
    if EXAMPLE_CTX.search(body[max(0, s - 300):s]):
        return 'example'
    bef = body[max(0, s - 700):s]
    if bef.count(GUILLEMET[0]) > bef.count(GUILLEMET[1]) or bef.count('<<') > bef.count('>>') or bef.count('„') > bef.count('“'):
        return 'quoted-amendment'
    return ''


def other_act_extra(body, s, e):
    """repeal2: the reference names another act (wording of 12 languages)"""
    post = body[e:e + 220]
    pre = body[max(0, s - 200):s]
    for k, rx in enumerate(X_POST):
        if rx.match(post):
            if k == 1 and not re.search(r'[A-Z][\w’\']*\s+(?:Act|Ordinance|Code|Law)\b', pre):
                continue
            return 'other-act'
    if PL_CHAIN.match(post[:260]) and not re.match(r'^\s*(?:[,;i\s]|art\.|ust\.|pkt|lit\.|\d+\w*)*(?:niniejsz|tej)\w*', post[:60], re.I):
        return 'other-act'
    if KO_CHAIN.search(pre) or JA_PARENT.search(pre.rstrip()):
        return 'other-act'
    return ''


def span_of(body, s, e):
    return re.sub(r'\s+', ' ', body[max(0, s - 90):e + 90])


def is_history_line(body, s, e):
    a = body.rfind('\n', 0, s) + 1
    b = body.find('\n', e)
    line = body[a:b if b >= 0 else len(body)].strip()
    if HIST_LINE.match(line):
        return 'history-line'
    if line.startswith('[') and line.rstrip().endswith(']') and len(line) < 400:
        return 'bracket-note'
    if HIST_NEAR.search(body[max(0, s - 70):s + 90]):
        return 'history-near'
    return ''


OTHER_POST_EN = re.compile(r'^\s*(?:\([^)]{1,12}\)\s*)*(?:and\s+(?:section\s+)?\S+\s+)?of\s+(?:the\s+)?(?:[A-Z][\w’\'&\-]*\s+(?:\([^)]*\)\s+)?){1,12}(?:Act|Ordinance|Code|Law|Regulations?|Rules|Decree|Treaty|Convention|Statute)\b')
OTHER_PRE_EN = re.compile(r'[A-Z][\w’\'\-]*\s+(?:Act|Ordinance|Code|Law|Regulations?)\s*(?:,?\s*(?:19|20)\d\d|\s+No\.?\s*\d+[/ ]?\d*|\s+\(\w+\))?\s*,?\s*(?:\(\d+\)\s*)?(?:section|sections|s\.|ss\.|sec\.|article|art\.|regulation|reg\.)\s*$')
OTHER_POST_SC = re.compile(r'^\s*(?:,?\s*(?:stk|stk\.|st\.|ledd|stycke|moment|momentti|mom)\.?\s*\d+[^§;]{0,40})?\s*(?:(?:i|af|etter|enligt|i\s+henhold\s+til|ifølge|ifolge)\s+)(?:lov\b|loven\b|lagen\b|lag\b|lova\b|[a-zæøåäö]+(?:loven|lagen|lov)\b)', re.I)
OTHER_PRE_SC = re.compile(r'\w+(?:loven?s?|lagens?|lovs|lagen|lova)\s*(?:§§?|kap\.?|kapitel)?\s*$|\w+(?:loven?s?|lagens?|lovs)\s+(?:§§?|kap\.?)[^.;]{0,120}$', re.I)
LEADERS = re.compile(r'\.{5,}|(?:\.\s){6,}|…{3,}')


AMEND_QUOTE = re.compile(r'(?:la\s+phrase|les?\s+mots?|the\s+(?:words?|sentence)|las?\s+(?:palabras?|frase)|die\s+W[öo]rter|der\s+Satz|le\s+texte)\s*[«“"„]', re.I)
OTHER_POST_DE = re.compile(r'^\s*(?:Abs\.?\s*\d+\s*)?(?:Z\s*\d+\s*(?:und\s*\d+\s*)?)?(?:lit\.\s*\w+\s*)?(?:,?\s*(?:und|oder)\s+(?:§\s*)?\d+\w*\s*)*des\s+(?!(?:vorliegenden|gegenwärtigen))[A-ZÄÖÜ]\w*(?:gesetzes|ordnung|gesetzbuches|gesetz|abkommens)\b', re.I)
OTHER_POST_SLAV = re.compile(r'^\s*(?:[.,]?\s*(?:i|ili|te|и|или)\s+(?:čl\.?\s*|članka?\s*|чл\.?\s*)?\d+\w*\.?\s*)*(?:[,;]?\s*(?:ал|т|чл|ст|буква|ust|pkt|lit|odst|písm|st)\.?\s*[\w.()]+\s*)*(?:от|на|z|ze|zákona|zakona)?\s*(?:Закона|закона|Кодекса|Наредба|ustawy\s+z\s+dnia|ustawy\s+o\b|zákona\s+(?:č|o\b)|zakona\s+(?:o\b|br)|закон[ау]?\s+(?:от|№|за|о)\b)', re.I)
OTHER_PRE_CA = re.compile(r'\bc\.\s*\d+[^,;]{0,14},\s*(?:ss?\.|sections?|sch\.)\s*$|\b(?:S\.C\.|R\.S\.C?\.?|S\.O\.|SC|SO|RSC|R\.S\.)\s*(?:19|20)?\d{2,4}\s*,?\s*c\.\s*[\d\w.-]+\s*,?\s*(?:ss?\.|sections?)\s*$')
OTHER_POST_ML = re.compile(r'^\s*(?:,?\s*(?:comma|commi|alin\w*|par\w*|Abs\.?|Absatz|lett\.?|al\.?)\s*[\w.()]+\s*)*,?\s*(?:des|der|du|de\s+la|de\s+l[\'’]|del|della|dello|dei|degli|delle|dell[\'’]|de\s+los|de\s+las|da|do|dos|das)\s+(?:Gesetzes|Bundesgesetzes|Gesetz|Verordnung|Dekrets|Abkommens|loi|décret|ordonnance|ley|legge|decreto|lei|reglamento|regolamento|código|codice|code|Code)\s+(?:f[ée]d[ée]ral[e]?\s+|federale\s+|federal\s+)?(?:du|sur|relative?|vom|über|zum|zur|concernant|portant|relatif|sobre|n[º°o.]?\s*\d|\d|del\s+\d|de\s+\d|di\s+\d|dell[\'’]|[A-ZÄÖÜ])', re.I)
OTHER_PRE_CJK = re.compile(r'(?:[」』]|(?<![가-힣])법|(?<![가-힣])시행령)\s*제[\d조의항호목ㆍ,·\s부터까지및제각가나다라마바사)(]{0,70}$|法第[\d条第一二三四五六七八九十百千項号の若しくは又はおよび及びから、]{0,60}$|(?:同|前|当該|該)\s*(?:法|令|規則)\s*(?:第)?\s*$|(?:法|令|規則|条約|협정|법률|시행령)\s*(?:（[^）]{0,40}）|\([^)]{0,40}\))?\s*(?:第|제)\s*$|[」』](?:第|제)?\s*$')
CONTENTS_CTX = re.compile(r'(?:\b\d+\s*\.?\s*(?:pants|panta|nodaļa|straipsnis|artikkel|Artikel|Article|Art\.|§)\s*\.?\s*){6,}', re.I)
CJK_ADD = re.compile(r'부칙|시행일|경과조치|적용례|개정규정|개정한다|附則|経過措置|施行期日|改正後|改正前|なお従前|附则|过渡', re.I)


OTHER_POST_IT = re.compile(r'^\s*(?:,?\s*\w+\s+comma\s*)?\s*(?:R\.\s*decreto|T\.U\.|decreto|legge|D\.?\s*Lgs|D\.P\.R\.|L\.\s*\d)', re.I)
OTHER_POST_PL = re.compile(r'(?:unijn\w+|wspólnotow\w+)\s+kodeks|kodeksu\s+celnego|kodeksu\s+(?:cywilnego|karnego|pracy|postępowania)', re.I)


def other_act_noise(body, s, e):
    post = body[e:e + 160]
    if OTHER_POST_IT.match(post) or OTHER_POST_PL.search(body[e:e + 40]) or re.search(r'\b(?:è|sono)\s+(?:sostituit|aggiunt)\w*\s+(?:dal\s+seguente|i\s+seguenti)', body[max(0, s - 200):s]):
        return 'other-act'
    pre = body[max(0, s - 110):s]
    if OTHER_POST_EN.match(post) or OTHER_PRE_EN.search(pre) or OTHER_POST_SC.match(post) or OTHER_PRE_SC.search(pre) or OTHER_PRE_CA.search(pre) \
            or OTHER_POST_ML.match(post) or OTHER_PRE_CJK.search(pre) or OTHER_POST_DE.match(post):
        return 'other-act'
    if re.search(r'\bc\.\s*\d+,\s*(?:ss?\.|sections?)', body[max(0, s - 120):e + 60]):
        return 'history-near'
    a = body.rfind('\n', 0, s) + 1
    b = body.find('\n', e)
    if LEADERS.search(body[a:b if b >= 0 else len(body)]) or CONTENTS_CTX.search(body[max(0, s - 100):e + 100]):
        return 'contents-line'
    return ''


PL_THIS = re.compile(r'^\s*(?:ust\.\s*[\d\w]+\s*(?:i|oraz|lub)?\s*)?(?:(?:pkt|lit)\.?\s*[\w)]+\s*)*(?:i\s+art\.\s*[\d\w]+\s*(?:ust\.\s*\d+\s*)?)?tej\s+ustawy')
PL_OTHER_BEFORE = re.compile(r'ustaw[aiyę]\s+(?:z\s+dnia|o\b)|ustawie\s+(?:z\s+dnia|o\b)|Dz\.\s*U\.|rozporządzeni')
KR_LAW = re.compile(r'(?<![가-힣])법\s*(?:제)?\s*$')
TRANS_SL = re.compile(r'primenjiva[ćc]e\s+se\s+od|primjenjivat\s+[ćc]e\s+se|stupa\s+na\s+snagu|stupaju\s+na\s+snagu|se\s+primenjuje\s+od|stosuje\s+si[ęe]\s+od|wchodzi\s+w\s+życie|wchodz[ąa]\s+w\s+życie|vstupuje\s+v\s+platnost|nadobúda\s+účinnosť|влиза\s+в\s+сила|се\s+прилага\s+от', re.I)
TRANS_CH = re.compile(r'für\s+die\s+Steuer(?:jahre|perioden?)\s+\d{4}|besteuert\s+wurden|tritt\s+(?:am|per|auf)\b.{0,50}in\s+Kraft|treten\s+.{0,50}in\s+Kraft|Inkrafttreten|Grossratsbeschluss|Kantonsratsbeschluss|[Üü]bergangsbestimm|entre\s+en\s+vigueur|entrent\s+en\s+vigueur|entrata\s+in\s+vigore', re.I)
CUR_REPO = ''
CUR_LANG = ''
DE_CONSOL = re.compile(r'corpus:(?:austria|germany)-law$|corpus_li:(?:AT|DE)$')
TRANS_DE_PROV = re.compile(r'(?:in|au[ßs]er)\s+Kraft|Inkrafttret|Au[ßs]erkrafttret|[Üü]bergangs|Schlussbestimmung|in\s+der\s+Fassung\s+(?:des|vor|nach)\s+(?:dem\s+)?Bundesgesetz|BGBl\.[^\n]{0,40}(?:sind|ist)\b[^\n]{0,30}anzuwenden', re.I)
TRANS_DE2 = re.compile(r'Aufhebung\s+(?:des|der)\s|\bmit\s+\d{1,2}\.\s*(?:J[äa]nner|Januar|Februar|M[äa]rz|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember)\s+\d{4}|\bmit\s+Ablauf\s+des|\bmit\s+Ende\s+des', re.I)
TRANS_DE = re.compile(r'in\s+der\s+Fassung|(?:tritt|treten|trat|traten)\b[^.]{0,90}(?:in|au[ßs]er)\s+Kraft|(?:in|au[ßs]er)\s+Kraft\s+(?:tritt|treten|getreten)|Inkrafttret|Au[ßs]erkrafttret|BGBl\.|LGBl\.|(?:erstmals|letztmals|letztmalig)\b|(?:ist|sind)\s+(?:weiterhin\s+)?(?:anzuwenden|anwendbar)|vor\s+dem\s+Inkrafttreten|bis\s+zum\s+Ablauf\s+des|Anmerkung', re.I)
TRANS_X = re.compile(r'yürürlüğe|yürürlük|tarihinde\s+yürür|počev\s+(?:od|za)|počinje\s+da\s+se\s+primenjuje|u\s+delu\s+u\s+kome|\bwhereas\b|úč?inností?\s+tohoto\s+zákona|před\s+účinností|přechodn|do\s+nabytí\s+účinnosti|read\s+as\s+follows|omitted\s+section|was\s+(?:added|omitted|inserted)\s+by|po\s+wejściu\s+w\s+życie|przepisy\s+przejściowe|do\s+dnia\s+wejścia', re.I)
SAID_ACT = re.compile(r'^\s*(?:\(\d+\)\s*)?(?:and\s+(?:Article|Section)\s+\S+\s*(?:\(\d+\)\s*)?)?(?:of\s+)?the\s+said\s+(?:Act|Law|Code)\b', re.I)


def context_noise(body, s, e, prov_text, cross=False):
    """rule name, or '' (the reference is a live citation). cross: the reference names a held act on purpose, so the other-act rules do not apply"""
    r = extra_noise(body, s, e, prov_text)
    if r:
        return r
    if not cross:
        r = other_act_noise(body, s, e) or other_act_extra(body, s, e)
        if r:
            return r
    else:
        r = ""
        a = body.rfind(chr(10), 0, s) + 1
        b = body.find(chr(10), e)
        if LEADERS.search(body[a:b if b >= 0 else len(body)]) or CONTENTS_CTX.search(body[max(0, s - 100):e + 100]):
            return "contents-line"
    if not cross and ((PL_THIS.match(body[e:e + 80]) and PL_OTHER_BEFORE.search(body[max(0, s - 300):s])) or KR_LAW.search(body[max(0, s - 6):s]) or SAID_ACT.match(body[e:e + 60])):
        return 'other-act'
    if CJK_ADD.search(body[max(0, s - 70):e + 70]) or TRANS_SL.search(body[max(0, s - 160):e + 160]) or TRANS_X.search(body[max(0, s - 200):e + 200]):
        return 'transitional'
    if not cross and (re.match(r'^\s*(?:(?:lub|oraz|i)\s+art\.\s*\d+\w*\s*)?(?:rozporz[aą]dzenia|dyrektywy|decyzji)', body[e:e + 60], re.I) or re.search(r'odno[sś]nik|Dz\.\s*U\.|Dziennik\s+Ustaw', body[max(0, s - 120):e + 120])):
        return 'other-act'
    if re.search(r'\d{2}\.\d{2}\.\d{4}\s*[-–]?\s*\d{2}\.\d{2}\.\d{4}|(?:aufgehoben|eingefügt|geändert|abrogé|inséré|modifié)\s+(?:SBE|AS|BBl|LGBl|BGBl|SR|RO|FF)\b', body[max(0, s - 150):e + 150]):
        return 'history-near'
    if not cross and OTHER_POST_SLAV.search(body[e:e + 70]):
        return 'other-act'
    r = is_history_line(body, s, e)
    if r:
        return r
    pre = body[max(0, s - 160):s]
    post = body[e:e + 90]
    sent_a = max(pre.rfind('. '), pre.rfind('; '), pre.rfind('\n'))
    sent_pre = pre[sent_a + 1:] if sent_a >= 0 else pre
    if AMEND_PRE.search(sent_pre[-150:]) or AMEND_QUOTE.search(pre[-90:]) or re.match(r'^[^.]{0,40}\b(?:is|are|shall\s+be)\s+(?:hereby\s+)?(?:amended|repealed|omitted|substituted|deleted)\b', post, re.I) \
            or re.match(r'^[^.]{0,80}[»”"]\s*(?:est|sont|ist|sind|se)\s+(?:supprim|remplac|abrog|modifi|ersetzt|gestrichen|suprim|sustitu)', post, re.I):
        return 'amending-instruction'
    near = body[max(0, s - 260):e + 200]
    if TRANS.search(near) or (CUR_REPO.startswith(('corpus:CH-', 'tmp:CH-')) and TRANS_CH.search(near)) or (CUR_LANG == 'de' and DE_CONSOL.match(CUR_REPO) and TRANS_DE.search(near)) or (CUR_LANG == 'de' and DE_CONSOL.match(CUR_REPO) and TRANS_DE2.search(near)):
        return 'transitional'
    return ''


# ---- repeal3 noise rules (30 Nov 2026): only for the flat texts read in place (repo 'tmp:'); the held corpora are untouched ----------
R3_HIST_PAR = re.compile(r'(?:modifi|abrog|cr[ée]{1,2}|compl[ée]t|ins[ée]r|r[ée]tabli|remplac|compris|supprim|ajout)\w*\s+(?:\w+\s+){0,2}par\s+(?:l[‘’\']\s*)?(?:(?:les?\s+)?(?:articles?|art\.|lois?|ordonnances?))?[^.\n]{0,40}$', re.I)
R3_FOOT = re.compile(r'Arts?\.?\s*[\w\-]+(?:\s*(?:,|et|à)\s*[\w\-]+){0,4}\s*:\s*(?:modifi|abrog|cr[ée]{1,2}|compl[ée]t|ins[ée]r|r[ée]tabli|remplac|supprim)', re.I)
R3_LF_POST = re.compile(r'^\s*(?:\w{0,3}\s*)?/\s*(?:LF|LFC|LFR|LFSS|loi)\b', re.I)
R3_OTHER_POST = re.compile(r'^[^.;]{0,90}?\b(?:de\s+(?:la\s+)?l[‘’\']?\s*(?:ordonnance|arr[êe]t[ée]|d[ée]cret)|du\s+(?:d[ée]cret|r[èe]glement)|de\s+la\s+loi\s*(?:n[°o]|du|de\s+finances?)|van\s+het\s+(?:koninklijk\s+besluit|ministerieel\s+besluit)|de\s+la\s+d[ée]cision)', re.I)
R3_AMEND_HEAD = re.compile(r'^[#*_\s]*(?:art(?:icle|\.|[ií]culo)?\s*)?\d+\w*[.°º]?\s*[-–.:]?\s*(?:Dans|In|À|A|Aan|En)\s+(?:les\s+|de\s+)?(?:articles?|artikelen|artikel|art\.)', re.I)
R3_TABLE = re.compile(r'keine\s+Angabe|[ÄA]nderungstabelle|\d{2}\.\d{2}\.\d{4}\s+(?:keine|\d{4}\s)', re.I)
R3_OLDLAW = re.compile(r'bisherigen?\s+(?:§|Art)|Ende\s+(?:der|dieser)\s+Besteuerung|(?:Holding|Verwaltungs|Domizil|Gemischte)\w*gesellschaft|besteuerten\s+\w+gesellschaft|bisherigen?\s+(?:Rechts?|Gesetz)|bisherigem\s+Recht|fr[üu]heren?\s+(?:Rechts?|Gesetz)|nach\s+altem\s+Recht|ancien(?:ne)?\s+(?:droit|loi|article|texte)|ancienne\s+r[ée]daction|oud(?:e)?\s+recht|diritto\s+previgente|previgente', re.I)
R3_AMEND_POST = re.compile(r'^[^.;\n]{0,40}\b(?:(?:wird|werden)\s+(?:\w+\s+){0,3}aufgehoben|(?:est|sont)\s+(?:\w+\s+){0,2}(?:abrog|supprim)\w+|(?:è|sono)\s+(?:abrogat|soppress)\w+|(?:queda|quedan)\s+(?:derogad|suprimid)\w+|(?:wordt|worden)\s+(?:\w+\s+){0,2}(?:opgeheven|ingetrokken|geschrapt))', re.I)
R3_NOTICE = re.compile(r'\bNOTICE\b[^\n]{0,60}\b(?:made|issued)\s+under|in\s+pursuance\s+of\s+the\s+provisions\s+of\s+section', re.I)

R3_CONTENTS = re.compile(r'(?:\b(?:Artikel|Article|Art\.|Art[ií]culo|Artigo|Articolo|§)\s*\d+\s*[A-Za-z]{0,2}\s+(?:[A-Z][^\d\n]{0,40}\s+)?){4,}')
R3_HEAD_ECHO_PRE = re.compile(r'(?:^|[.;:!?\n)]\s*|\*\s*)(?:Art[ií]culo|Artikel|Article|Artigo|Articolo|Art\.|Section|§)\s*$', re.I)
R3_HEAD_ECHO_POST = re.compile(r"^\s*(?:['’]\s*)?(?:\*\s*)?(?:[.°º:]\s+[A-ZÁÉÍÓÚÄÖÜ]|\*)")
R3_ABBR_PRE = r'^(?:\s*(?:(?:bis|und|sowie|oder|et|ou|,)\s*(?:Art\.?|Artikel|§§?)?\s*\d+\w*|Abs\.\s*\d+\w*|lit\.\s*\w\b|Bst\.\s*\w\b(?:\s*[–-]\s*\w\b)?|Ziff\.\s*\w+)\s*)*'
R3_ABBR = re.compile(R3_ABBR_PRE + r'(?:(?!StG\b|StV\b)[A-Z][A-Za-zÄÖÜ]{1,7}(?:G|V|O|R)\b)')
R3_ABBR_ALL = re.compile(R3_ABBR_PRE + r'[A-Z][A-Za-zÄÖÜ]{1,7}(?:G|V|O|R)\b')
R3_VO = re.compile(r'(?i)verordnung|(?:^|[_/])(?:vo|vv|stv|stgv)(?:[_.]|$)')
R3_THAT = re.compile(r'^\s*(?:\([^)]{1,12}\)\s*)*of\s+(?:that|the\s+said)\s+(?:Act|Ordinance|Law|Code)\b', re.I)
R3_CONTENTS2 = re.compile(r'(?:\b(?:Artikel|Article|Art\.|Art[ií]culo)\s*\d+\s*[A-Za-z]{0,2}\s+){2}(?:\b(?:Artikel|Article|Art\.|Art[ií]culo|HOOFDSTUK|CHAPITRE|CHAPTER|TITRE|TITEL)\b)')
R3_TABLE2 = re.compile(r'\|\s*(?:ge[äa]ndert|aufgehoben|eingef[üu]gt|neu|modifi[ée]|abrog[ée]|ins[ée]r[ée])\s*\|', re.I)
R3_REPLIST = re.compile(r'(?:werden|wird|sind)\s+(?:\w+\s+){0,3}aufgehoben|aufgehoben\s*:|sont\s+abrog[ée]e?s\s*:|abrog[ée]s?\s*:', re.I)
R3_APOS = re.compile(r"^['’]\s*\*")
R3_FASSUNG = re.compile(r'in\s+der\s+Fassung\s+vom|dans\s+sa\s+teneur\s+du|nella\s+versione\s+del', re.I)
R3_MARGIN = re.compile(r'\b\d{1,2}\s+of\s+(?:19|20)\d\d\s+s\.\s*\d')
R3_SU_ART = re.compile(r'\b(?:en\s+)?su\s+art[ií]culo\s*$', re.I)
R3_CITER_STUB = re.compile(r'^[#*_\s>]*(?:\S+\s+){0,3}?[\(\[]\s*(?:derogad|abrogad|repealed|revogad|aufgehoben|vervallen|abrog|omitted|supprim)', re.I)
R3_DECREE = re.compile(r'Im\s+Namen\s+des\s+(?:Grossen\s+Rates|Regierungsrates|Kantonsrates|Landrates)|Au\s+nom\s+du\s+Grand\s+Conseil', re.I)
R3_OTHER_DE2 = re.compile(r'^\s*(?:Abs\.\s*\d+\w*\s*)?(?:(?:Bst|lit)\.\s*\w\s*(?:und\s+\w\s*)?)?(?:und\s+\w+\s*)?des\s+(?:eidgen[öo]ssischen|Bundes|schweizerischen)\b', re.I)
R3_VO_STG = re.compile(r'^\s*(?:Abs\.\s*\d+\w*\s*)?(?:(?:Bst|lit)\.\s*\w\s*(?:und\s+\w\s*)?)?(?:und\s+\w+\s*)?des\s+Steuergesetzes', re.I)
R3_STUBECHO_POST = re.compile(r'^\W{0,3}\[\d+\]\s*\(\.\.\.\)|^\.?\s*\(\.\.\.\)')
R3_FORMNOTE = re.compile(r'\(\s*$')
R3_UEB = re.compile(r'[ÜU]bergangs(?:-\s*und\s+Schluss)?bestimmung|Dispositions?\s+transitoires|Disposizioni\s+transitorie|Disposiciones\s+transitorias|Schlussbestimmungen', re.I)
R3_NEWLAW = re.compile(r'neuen?\s+Rechts?|neues\s+Recht|altem\s+Recht|bisherigen?\s+Rechts?|nouveau\s+droit|ancien\s+droit', re.I)
R3_VO_HEAD = re.compile(r'^[#\s]*\S+\s+\S+\s+(?:\S+\s+)?(?:Art\.|§)\s*\d+\w*\s+StG\b')
R3_STUB_OK = re.compile(r'^[\s*…\.\-–—_\[\]()]*$')
R3_GAZETTE = re.compile(r'(?i)belgisch\s+staatsblad|moniteur\s+belge')


def r3_noise(body, s, e, prov_text, tgt_txt='', act_id='', whole_stub=False):
    pre = body[max(0, s - 260):s]
    post = body[e:e + 160]
    pre = body[max(0, s - 260):s]
    post = body[e:e + 160]
    if R3_AMEND_HEAD.match(body.lstrip()[:90]) and s < 200:
        return 'amending-heading'
    if len(R3_CONTENTS.findall(body[max(0, s - 160):e + 160])) >= 1 and len(re.findall(r'(?:Artikel|Article|Art\.|Art[ií]culo|§)\s*\d+', body[max(0, s - 200):e + 200])) >= 5:
        return 'contents-line'
    if s > 20 and R3_HEAD_ECHO_PRE.search(body[max(0, s - 14):s]) and R3_HEAD_ECHO_POST.match(body[e:e + 12]):
        return 'heading-echo'
    if CUR_LANG == 'de' and (R3_ABBR_ALL if R3_VO.search(act_id) else R3_ABBR).match(post):
        return 'other-act'
    if R3_THAT.match(post):
        return 'other-act'
    if R3_CONTENTS2.search(body[max(0, s - 40):e + 80]):
        return 'contents-line'
    if R3_TABLE2.search(body[max(0, s - 120):e + 120]) or R3_REPLIST.search(pre[-220:]):
        return 'change-table-or-repeal-list'
    if CUR_REPO.startswith('tmp:CH-') or CUR_LANG == 'de':
        k_ = R3_UEB.search(body)
        if k_ and k_.start() < s:
            return 'transitional'
        if R3_NEWLAW.search(body[max(0, s - 300):e + 300]):
            return 'transitional'
        if R3_VO.search(act_id) and R3_VO_HEAD.match(prov_text[:120]):
            return 'other-act'
    if R3_DECREE.search(prov_text):
        return 'decree-footer'
    if R3_OTHER_DE2.match(post) or (R3_VO.search(act_id) and R3_VO_STG.match(post)):
        return 'other-act'
    if R3_STUBECHO_POST.match(post):
        return 'heading-echo'
    if R3_FORMNOTE.search(pre[-3:]) and re.match(r'^\)\s*[A-Z][A-Z ]{5,}', post):
        return 'form-reference-note'
    refw = body[s:e]
    if re.match(r'(?i)(?:art|§|sec|artikel)', refw) and re.search(r'(?:^|[.;:!?*)]\s*)$', body[max(0, s - 4):s]) and re.match(r"^\s*(?:['’]\s*)?(?:\*\s*)?[.:]?\s*[A-ZÁÉÍÓÚÄÖÜ(\[]", body[e:e + 6]) and s > 20:
        return 'heading-echo'
    if re.search(r'\bsu\s+art[ií]culo\s*\d+\w*$', body[max(0, s - 14):e]):
        return 'other-act'
    if len(re.findall(r'(?:Artikel|Article|Art\.|Art[ií]culo|Artikelen)\s*\d+', body[max(0, s - 200):e + 200])) >= 3 and re.search(r'HOOFDSTUK|CHAPITRE|TITRE|TITEL|KAPITEL|CAPÍTULO', body[max(0, s - 150):e + 150]):
        return 'contents-line'
    if re.match(r"^['’](?!\w)", post):
        return 'primed-number'      # Graubuenden 'Art. 97a'' is another article than 97a
    if re.match(r'^\s*(?:bis|ter|quater|quinquies|sexies|septies|octies)\b', post):
        return 'suffix-not-read'      # 'Art. 97a bis': the number is 97abis
    if R3_APOS.match(post):
        return 'heading-echo'
    if R3_FASSUNG.search(body[max(0, s - 120):e + 120]):
        return 'transitional'
    if R3_MARGIN.search(body[max(0, s - 70):e + 70]):
        return 'history-near'
    if R3_SU_ART.search(body[max(0, s - 14):e]) or R3_SU_ART.search(pre[-16:]):
        return 'other-act'
    if R3_CITER_STUB.match(body.lstrip()[:120]):
        return 'citer-is-stub'
    if R3_HIST_PAR.search(pre[-120:]) or R3_FOOT.search(pre[-220:]) or R3_LF_POST.match(post):
        return 'amendment-history'
    if R3_TABLE.search(body[max(0, s - 160):e + 160]):
        return 'change-table'
    if R3_OLDLAW.search(body[max(0, s - 160):e + 160]):
        return 'old-law-wording'
    if R3_OTHER_POST.match(post):
        return 'other-act'
    if R3_AMEND_POST.match(post) or re.search(r'Auf\s+den\s+gleichen\s+Zeitpunkt', pre[-80:]):
        return 'amending-instruction'
    if R3_NOTICE.search(body[max(0, s - 300):e + 60]):
        return 'subsidiary-notice'
    if tgt_txt and whole_stub:
        x_ = LABEL2.sub('', LABEL.sub('', tgt_txt, count=1), count=1).lstrip()
        if not (STUB_START.match(x_) or R3_STUB_OK.match(x_[:12]) or STUB_AFTER_TITLE.match(x_) or STUB_BRACKET.match(x_) or (STUB_BRACKET.search(x_[:80]) and not re.search(r'\d+\s*[-–]\s*\d+\.?\s*[\[(]?\s*$', x_[:STUB_BRACKET.search(x_[:80]).start() + 1]))):
            return 'not-a-stub'
    if tgt_txt and re.search(r'\bcr[ée]{1,2}s?\s+par\b|\brecr[ée]{1,2}s?\b|\br[ée]tabli', tgt_txt[:300], re.I):
        return 'stub-reenacted'
    return ''


def refs_with_sub(body, pname, lang, no_art, reg_act=True):
    """-> [(tid, sub or '', s, e, conf)] : xref.refs plus the sub-paragraph written after the reference: 'section 5(3)', 'art. 13.3'"""
    out = []
    for tid, s, e, conf in xref.refs(body, pname, no_art=no_art):
        if e < len(body) and body[e].isalnum() and body[e - 1].isalnum() and body[e - 1].isdigit() and not body[e].isspace():
            continue      # the pattern backtracked inside a longer number ('33quat' read as 3)
        if lang == 'en' and re.match(r'\([A-Z]{1,2}\)', body[e:e + 5]) and not re.search(r'[A-Z]$', body[s:e]):
            continue      # 'section 38(B)(1)(a)': the letter is part of the number (38B), which the id scheme reads as '38'
        if lang == 'en' and not reg_act and re.match(r'regulations?\b', body[s:s + 12], re.I):
            continue      # 'regulation 16(2) of Part A of the Sixth Schedule' cites a regulation, not a section of the act
        m = DOT_SUB.match(body[e:e + 30])
        sub = (m.group(1) or m.group(2) or '').lower() if m else ''
        if m and m.group(1) and not m.group(2):
            ml = re.match(r'\.?\s*([a-z])\)', body[e + m.end():e + m.end() + 4])
            if ml and body[e + m.end() - 1].isdigit():
                sub += '.' + ml.group(1)      # 'art. 11.1.a)' cites the letter 1.a, not apartado 1
        if not sub:
            mp = PRE_SUB.search(body[max(0, s - 40):s])      # 'el apartado 3 del artículo 13'
            sub = mp.group(1).lower() if mp else ''
        subs = [sub]
        if not sub and lang == 'de':
            md2 = re.match(r'\s*(?:Abs\.|Absatz|Absätze|Abs)\s*((?:\d{1,2}(?:bis|ter|quater)?)(?:\s*(?:und|,|bis|oder|–|-)\s*\d{1,2}(?:bis|ter|quater)?)*)', body[e:e + 70])
            if md2:
                lst = re.findall(r'\d{1,2}(?:bis|ter|quater)?', md2.group(1))
                subs = [x.lower() for x in lst]
        for sub in subs:
            out.append((tid, sub, s, e, conf))
    # the dotted form 13.3 / 103.5 that xref.refs drops as 'a numbering with levels'
    if lang in ('es', 'pt', 'it', 'fr', 'ro', 'ca'):
        p = xref.pat(pname)
        have = {(t, s) for t, _, s, _, _ in out}
        for m in p['_ref'].finditer(body):
            try:
                num = m.group('num')
            except IndexError:
                continue
            if num is None:
                continue
            tail = body[m.end():m.end() + 6]
            md = re.match(r'\.(\d{1,2})(?!\d)', tail)
            if not md:
                continue
            tid = norm_ref(num, (m.groupdict().get('suf') or ''))
            if (tid, m.start()) in have:
                continue
            pre = body[max(0, m.start() - 60):m.start()]
            post = body[m.end() + 2:m.end() + 90]
            if any(r.search(post) for r in p['_oq']):
                continue
            selfpre = any(re.search('(' + r.pattern + r')[\s\d,a-z–-]*(ja|tai|sekä|och|and|og|et|y|e|i|a)?\s*$', pre, re.I) for r in p['_self'])
            if not selfpre and any(r.search(pre) for r in p['_op']):
                continue
            near = body[max(0, m.start() - 40):m.end() + 70]
            conf = 'self' if any(r.search(near) for r in p['_self']) else 'bare'
            dsub = md.group(1)
            ml2 = re.match(r'\.?\s*([a-z])\)', body[m.end() + 1 + len(md.group(1)):m.end() + 7 + len(md.group(1))])
            if ml2:
                dsub += '.' + ml2.group(1)      # 'art. 11.1.a)' cites the letter 1.a
            out.append((tid, dsub, m.start(), m.end() + 2, conf))
    return out


def find_stubs(provs, pid_range=True, lang=''):
    """-> (whole {id: info}, sub {(id, label): line}). Range files stub every number in them."""
    whole = {}
    for pid, pr in provs.items():
        ok, body = stub_text(pr['text'])
        if not ok:
            continue
        info = {'file': pr['file'], 'text': body[:240], 'sub': 'whole', 'range': False}
        whole[pid] = info
        first = INVIS.sub('', pr['text']).strip().split('\n', 1)[0][:160]
        mr = (re.fullmatch(r'(\d+)[a-z]{0,2}(?:to|do|bis|through|thru|al|till)?-(\d+)[a-z]{0,2}', pid) if pid_range else None) or (RANGE.search(first) if re.match(r'^[#*_\s>]*(?:articles?|arts?\.?|sections?|ss?\.|§§|art[ií]culos?|artigos?)', first, re.I) else None)
        if mr:
            a, b = int(mr.group(1)), int(mr.group(2))
            if 0 < b - a <= 60:
                for n in range(a, b + 1):
                    whole.setdefault(str(n), dict(info, sub='range', range=True))
    sub = {}
    for pid, pr in provs.items():
        if pid in whole:
            continue
        for rx in (SUB_STUB, SUB_STUB_B, SUB_STUB_C, SUB_STUB_D):
            for m in rx.finditer(pr['text']):
                if lang == 'de' and rx is SUB_STUB and not m.group(1):
                    continue      # '3. (weggefallen)' in a German text is a numbered item (Nummer), not Absatz 3
                lab = next((g for g in m.groups() if g), '').lower().rstrip(').')
                if lab and len(m.group(0)) < 260 and not REENACT.search(m.group(0)):
                    mr = re.match(r'^(\d{1,3})\s*[–-]\s*(\d{1,3})$', lab)
                    labs = [str(i) for i in range(int(mr.group(1)), int(mr.group(2)) + 1)] if mr and 0 < int(mr.group(2)) - int(mr.group(1)) < 12 else [lab]
                    for lab1 in labs:
                        sub.setdefault((pid, lab1), re.sub(r'\s+', ' ', m.group(0)).strip())
    return whole, sub


def stated_repeals(provs, ids, lang):
    """{id: (provision, statement)} for numbers an act states repealed that it does not hold"""
    res = {}
    for pid, pr in provs.items():
        for m in STATED.finditer(pr['text']):
            seg = m.group(0)
            post = pr['text'][m.end():m.end() + 40]
            pre = pr['text'][max(0, m.start() - 80):m.start()]
            if re.search(r'of\s+the\s+(?:principal|[A-Z][\w ]{2,40})\s+(?:Act|Ordinance|Code|Law)', seg + ' ' + post[:0], re.I):
                continue
            if re.search(r'principal\s+(?:Act|Ordinance|Law)|(?:Act|Ordinance|Law|Code)\s+(?:No\.?\s*)?\d+\s+of\s+\d{4}', pre[-60:] + seg, re.I) and 'of this' not in seg.lower():
                continue
            nums = re.findall(r'(\d{1,4})([A-Za-z]{0,2})', re.sub(r'^[^\d]*', '', m.group('ids')))
            span_range = re.search(r'(\d{1,4})\s*(?:to|a|à)\s*(\d{1,4})', m.group('ids'), re.I)
            tg = [norm_ref(n, s) for n, s in nums if n]
            if span_range and 0 < int(span_range.group(2)) - int(span_range.group(1)) <= 40:
                tg += [str(i) for i in range(int(span_range.group(1)), int(span_range.group(2)) + 1)]
            for t in tg:
                if t not in ids and t != pid:
                    res.setdefault(t, (pid, re.sub(r'\s+', ' ', seg)[:200]))
    return res


TRANS_HEAD2 = re.compile(r'[Üü]bergangs|Schlussbestimmung|Schlussartikel|Inkrafttreten|Inkraftsetzung|dispositions?\s+(?:transitoires|finales)|disposizioni\s+(?:transitorie|finali)|Schluss-\s+und', re.I)
TITLE_DEAD = re.compile(r'Drucksache|Moniteur\s+belge|Belgisch\s+Staatsblad', re.I)


def act_run(repo, cc, lang, pname, path, title, provs, st, out, log, tags, catalog=None):
    global CUR_REPO, CUR_LANG
    CUR_REPO = repo
    CUR_LANG = lang
    ids = set(provs)
    row = dict(repo=repo, cc=cc, path=path, n=len(ids), stubs=0, subs=0, stated=0, cands=0, status='')
    if len(ids) < 3:
        row['status'] = 'skipped: <3 provisions'
        return row
    if AMEND_ACT_TITLE.search(re.sub(r'(?i)hand[äa]nderung|hand_nderung', 'handaenderung', title or '')) and not re.search(r'(?i)handänderung|hand_nderung', title or ''):
        row['status'] = 'skipped: amending act'
        return row
    if TITLE_DEAD.search(title or ''):
        row['status'] = 'skipped: act marked repealed or a gazette issue'
        return row
    reg_act = bool(re.search(r'regulation|rules|order|notice|decree', (title or '') + ' ' + path, re.I))
    hy = sum('-' in i for i in ids)
    composite = hy > 0.3 * len(ids) and not (pname and xref.pat(pname).get("composite_ok"))
    whole, sub = find_stubs(provs, pid_range=not composite, lang=lang)
    stated =stated_repeals(provs, ids, lang)
    row['stubs'] = len(whole)
    row['subs'] = len(sub)
    row['stated'] = len(stated)
    if not (whole or sub or stated):
        row['status'] = 'no stub'
        return row
    if not pname:
        row['status'] = 'stubs found, no pattern file for %s' % lang
        return row
    P = xref.pat(pname)
    ex = None
    # resolution gate: a numbering the id scheme does not read must not produce dead references
    nref = nres = 0
    cache_refs = {}
    for pid, pr in provs.items():
        body = pr['text'].split('\n', 1)[-1]
        if P.get('skip_prov') and re.search(P['skip_prov'], body):
            cache_refs[pid] = None
            continue
        body = INVIS.sub('', body)
        rl = refs_with_sub(body, pname, lang, not pr['file'].lower().startswith('art'), reg_act)
        cache_refs[pid] = rl
        for tid, sb, s, e, cf in rl:
            nref += 1
            nres += (tid in ids or tid in whole)
    if (nref >= 20 and nres < 0.4 * nref) or (composite and (nref < 8 or nres < 0.6 * nref)):
        row['status'] = 'skipped: numbering unresolved (%d of %d references resolve)' % (nres, nref)
        return row
    if catalog is not None and (whole or sub):
        catalog[(repo, path)] = dict(whole=whole, sub=sub, ids=ids)
    seen = set()
    for pid, pr in provs.items():
        if pid in whole and not whole[pid]['range']:
            continue      # a stub does not cite
        body = INVIS.sub('', pr['text'].split('\n', 1)[-1])
        first_line = INVIS.sub('', pr['text']).strip().split('\n', 1)[0]
        if CITER_STUB_LINE.match(first_line[:200]):
            log['noise']['citer-marked-repealed'] += 1      # '# ARTICULO 66 (DEROGADO)' with leftover text
            continue
        if REPEALS_HEAD.match(first_line[:160]) or CONTENTS_HEAD.search(pr['text'][:140]) or re.search(r'Amending\s+law[\s\S]{0,80}Short\s+title', pr['text']):
            log['noise']['repeals-schedule-or-contents-or-amendment-table'] += 1
            continue
        if AMEND_HEAD.match(first_line[:200]):
            log['noise']['amending-article'] += 1      # 'Art. 57. Artikel 23 van hetzelfde Wetboek ...': an amending instruction, its numbers name another text
            continue
        if len(CJK_ADD.findall(pr['text'])) >= 3:
            log['noise']['supplementary-provisions'] += 1      # addenda (부칙, 附則): their references name the numbering of the day
            continue
        if TRANS_HEAD.match(pr['text'][:120]) or (repo.startswith('corpus:CH-') and TRANS_HEAD2.search(first_line[:140])) or re.search(r'(?i)\b(transitional|transitory|savings?\s+and|repeals?\s+and\s+savings)\b', pr['text'][:100]):
            continue
        rl = cache_refs.get(pid) or []
        if len(rl) >= 12 and len(body) < 14 * len(rl):
            log['noise']['list-like'] += 1      # a contents list or an enumeration of numbers
            continue
        if DE_CONSOL.match(repo) and TRANS_DE_PROV.search(pr['text']):
            log['noise']['de-transitional-provision'] += 1
            continue
        if repo.startswith(('corpus:CH-', 'tmp:CH-')) and re.match(r'^[tu]-\d', pid):
            continue      # Swiss transitional articles (T71, U1): they cite the numbering of the day
        pbase = re.sub(r'(?:-\d+|[a-z]+)$', '', pid)
        for tid, sb, s, e, cf in rl:
            if tid == pid or (tid == pbase and s < 80):
                continue      # a provision's own heading read as a reference ('§ 51 1.', 'Art. 105-A')
            if re.match(r'[-–]\s?[A-Za-z]\b', body[e:e + 3]) or re.match(r'\s*\*?\s*(?:…|\.{3})', body[e:e + 10]):
                continue      # '105-A': the suffix was not read; 'Art. 99 * …': the next article's heading in a split text
            kind = subk = info = None
            tgt_txt = ''
            if tid in whole and tid not in ids or (tid in whole and whole[tid]['file'] != pr['file']):
                kind, subk = 'repealed-stub', whole[tid]['sub']
                tgt_txt = whole[tid]['text']
                info = tgt_txt
            elif sb and (tid, sb) in sub:
                kind, subk = 'repealed-stub', 'sub'
                tgt_txt = sub[(tid, sb)]
                info = 'sub-paragraph (%s) of %s: %s' % (sb, tid, tgt_txt)
            elif tid in stated and tid not in ids:
                kind, subk = 'repealed-deleted', 'stated'
                tgt_txt = stated[tid][1]
                info = 'stated repealed in %s: %s' % (stated[tid][0], tgt_txt)
                if stated[tid][0] == pid:
                    continue
            if not kind or (pid, tid, sb) in seen:
                continue
            rule = context_noise(body, s, e, pr['text'])
            if not rule and repo.startswith('tmp:'):
                rule = r3_noise(body, s, e, pr['text'], tgt_txt, (title or '') + ' ' + path, subk == 'whole')
            if rule:
                log['noise'][rule] += 1
                continue
            if kind == 'repealed-deleted' and repo.startswith('tmp:') and tid.startswith(pid) and s < 80:
                log['noise']['heading-echo'] += 1
                continue
            if kind == 'repealed-deleted':
                try:
                    import noise2
                    ex = ex if ex is not None else noise2.extras(repo, path, provs)
                    r2 = noise2.xref_noise({'kind': 'absent', 'target': tid, 'provision': pid}, provs, ex)
                    if r2:
                        log['noise'][r2] += 1
                        continue
                except Exception:
                    pass
            seen.add((pid, tid, sb))
            span = span_of(body, s, e)
            succ = bool(SUCCESSOR.search(tgt_txt))
            tdisp = tid + ('(%s)' % sb if subk == 'sub' else '')
            if kind == 'repealed-stub' and cf != 'self' and subk != 'sub':
                kind = 'repealed-stub-bare'      # the reference does not name 'this Act': ranked below the ones that do (cluster.py gives an unknown kind weight 0.5)
            key = '%s|%s|%s' % (repo, path, kind)
            emit(out, detector='repealcite', jurisdiction=cc, repo=repo, act=path, act_title=title, provision=pid, version_date=st.get('head_date') or st.get('date') or '',
                 evidence_span=span, why='%s: live provision cites %s, which the act itself shows as repealed' % (kind, tdisp), target=tid, target_sub=sb if subk == 'sub' else '',
                 kind=kind, subkind=subk, target_info=info[:240], stub_text=tgt_txt[:300], stub_file=whole[tid]['file'] if tid in whole else '',
                 successor_note=succ, confidence=cf, file=pr['file'], pattern_key=key, ids_in_act=len(ids), tags=tags, lang=lang)
            row['cands'] += 1
    row['status'] = 'ok'
    return row


# ---- cross-act references (repeal2) -------------------------------------------------------------------------------------------
import unicodedata
MONTHS = r'enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre|janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre|gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre|janeiro|fevereiro|mar[cç]o|maio|junho|julho|setembro|outubro|novembro|dezembro|january|february|march|april|may|june|july|august|september|october|november|december'
PART = r'the|la|le|les|el|los|las|l|d|de|du|des|del|della|dello|dei|di|der|die|das|dem|von|van|het|een|il|lo|gli|a|an|of|and|et|y|e|und|en|i|og|och'


def norm_name(t):
    t = unicodedata.normalize('NFKD', INVIS.sub('', t or ''))
    t = ''.join(c for c in t if not unicodedata.combining(c)).lower()
    t = re.sub(r'\bas\s+at\b.*$', ' ', t)
    t = re.sub(r'\((?=[^)]*(?:cap|act\s*\d|no\.|as\s+at|consolidat|\d{4}|revised|edition|version|\d))[^)]*\)|\[[^\]]*\]', ' ', t)
    t = re.sub(r'\b(?:cap(?:ter)?|chapter|no|n[o°º]|nr|num|act)\.?\s*\d[\w.:/-]*', lambda m: ' act ' if m.group(0).startswith('act') else ' ', t)
    t = re.sub(r'\b(?:1[5-9]|20)\d\d\b', ' ', t)
    t = re.sub(r'\b(?:%s)\b' % MONTHS, ' ', t)
    t = re.sub(r'\b(?:as\s+amended|consolidated|consolidation|compilation|current\s+version|revised\s+edition|edition|version)\b', ' ', t)
    t = re.sub(r'(?<=\w)(?:gesetzes|gesetze)\b', 'gesetz', t)
    t = re.sub(r'[^\w\s]', ' ', t)
    t = re.sub(r'\b\d+\w*\b', ' ', t)
    t = re.sub(r'\b(?:%s)\b' % PART, ' ', t)
    return re.sub(r'\s+', ' ', t).strip()


def ccan(cc):
    return JURIS[cc][0] if cc in JURIS and not str(cc).startswith('corpus') else cc


ANNUAL = re.compile(r'finance|appropriation|budget|loi\s+de\s+finances|financ|amendment\s+act\b|principal\s+act|taxes\s+act', re.I)


def first_year(t):
    m = re.search(r'\b(1[5-9]\d\d|20\d\d)\b', t or '')
    return m.group(1) if m else ''


def cap_of(t):
    m = re.search(r'\b(?:cap(?:ter)?\.?|chapter)\s*(\d+[A-Za-z]?(?::\d+)?)', t or '', re.I)
    return m.group(1).lower() if m else ''


ABBR = {   # curated abbreviation -> normalised base title (resolved only when the jurisdiction holds exactly that instrument)
    'estg': 'einkommensteuergesetz', 'kstg': 'koerperschaftsteuergesetz', 'ustg': 'umsatzsteuergesetz', 'ao': 'abgabenordnung', 'gewstg': 'gewerbesteuergesetz', 'erbstg': 'erbschaftsteuer erbschaftsteuergesetz',
    'cgi': 'code general impots', 'lir': 'loi concernant impot revenu', 'tuir': 'testo unico imposte sui redditi', 'lis': 'ley impuesto sobre sociedades', 'lirpf': 'ley impuesto sobre renta personas fisicas',
    'liva': 'ley impuesto sobre valor anadido', 'lgt': 'ley general tributaria', 'ita': 'income tax act', 'vata': 'value added tax act', 'cita': 'companies income tax act', 'pita': 'personal income tax act',
    'cgt': 'capital gains tax act', 'sdla': 'stamp duties act', 'dbg': 'bundesgesetz direkte bundessteuer', 'sthg': 'bundesgesetz harmonisierung direkten steuern kantone gemeinden',
}


def build_names(CAT):
    """-> {cc: {base: {instrument key (year, cap): [catalog keys]}}}, {cc: {abbr: [keys]}}"""
    B = collections.defaultdict(lambda: collections.defaultdict(lambda: collections.defaultdict(list)))
    AB = collections.defaultdict(lambda: collections.defaultdict(set))
    for key, a in CAT.items():
        t = a['title'] or re.sub(r'[_\-]+', ' ', re.sub(r'\.\w+$', '', a['path']))
        base = norm_name(t)
        a['base'] = base
        a['year'] = first_year(t)
        a['cap'] = cap_of(t + ' ' + a['path'])
        if len(base) < 8 or len(base.split()) < 2:
            continue
        if ANNUAL.search(base):
            continue      # annual or amending instruments share their titles across years: never resolved by title
        B[ccan(a['cc'])][base][(a['year'], a['cap'])].append(key)
        for ab, bb in ABBR.items():
            if base == bb:
                AB[ccan(a['cc'])][ab].add((a['year'], a['cap'], base))
        words = re.findall(r"[A-Z][a-z]+", re.sub(r'\([^)]*\)', '', t))
        if a['lang'] == 'en' and len(words) >= 3 and words[-1] in ('Act', 'Code', 'Ordinance') and not re.search(r'\d', words[0]):
            AB[ccan(a['cc'])][''.join(w[0] for w in words).lower()].add((a['year'], a['cap'], base))
    return B, AB


NAME_SUBDES = re.compile(r"^(?:\s{0,3}\([^)]{1,12}\)|\s{0,3},?\s{0,3}(?:Abs\.?|Absatz|Absätze|ust\.|§|alin\w{0,4}|al\.|comma|apartado|p[aá]rrafo|lid|letra|lit\.|Bst\.|Ziff\.|n[uú]mero|stk\.|ledd|mom\.|subsection|paragraph|para\.)\s{0,3}\w{1,5}\)?|\s{0,3}\.\s{0,2}\d{1,3}|\s{0,3},?\s{0,3}(?:and|or|et|y|e|und|oder|en|i|og|och|ou)\s+(?:sections?\s+|ss?\.\s*|articles?\s+|art\.\s*|art[ií]culos?\s+|artigos?\s+|§\s*)?\d{1,4}[a-z]{0,2}\b){0,6}")
NAME_CONN = re.compile(r"^\s*,?\s*(?:of|in|under|du|de\s+la|de\s+l['’]|del|des|della|dello|dell['’]|de|do|da|dos|das|der|dem|van|von|nach|gem[äa](?:ss|ß)|im|i|af|av|en|som)\s+(?:the\s+|la\s+|le\s+|il\s+|el\s+|l['’]|die\s+|das\s+|den\s+)?(?P<name>[A-ZÁÉÍÓÚÀÈÌÒÙÂÊÎÔÛÄÖÜÇÑŁŚŻŹĆŃ][^,;.:()\[\]]{3,110})")
ABBR_POST = re.compile(r'^\s*(?:Abs\.?\s*\d+\w*\s*)?(?:\([^)]{1,12}\)\s*)*(?P<ab>[A-ZÄÖÜ][A-Za-zÄÖÜ]{1,9})(?![\w])')
TAIL_CAP = re.compile(r"^\s*,?\s*\(?\s*(?:Cap(?:ter)?\.?|Chapter)\s*(\d+[A-Za-z]?(?::\d+)?)", re.I)
TAIL_YEAR = re.compile(r"^\s*,?\s*\(?\s*((?:1[5-9]|20)\d\d)\b")


def resolve_name(post, cc, lang, B, AB):
    """-> (instrument keys, label) when the text after a reference names a held act exactly (title + year/cap, or a held-act abbreviation), else (None, '')"""
    m0 = NAME_SUBDES.match(post)
    rest = post[m0.end():] if m0 else post
    m = NAME_CONN.match(rest)
    if m:
        name = m.group('name')
        words = name.split()
        tail_src = rest[m.end('name') - 0:m.end('name') + 40]
        for n in range(min(len(words), 10), 1, -1):
            cand = ' '.join(words[:n])
            base = norm_name(cand)
            insts = B.get(cc, {}).get(base)
            if not insts:
                continue
            after = ' '.join(words[n:n + 3]) + ' ' + tail_src if n < len(words) else tail_src
            year = first_year(cand) or (TAIL_YEAR.match(after).group(1) if TAIL_YEAR.match(after) else '')
            cap = cap_of(cand) or (TAIL_CAP.match(after).group(1).lower() if TAIL_CAP.match(after) else '')
            keys = [k for (y, c), ks in insts.items() for k in ks if (not year or y == year) and (not cap or c == cap)]
            groups = {(y, c) for (y, c) in insts if (not year or y == year) and (not cap or c == cap)}
            if cap and not groups:
                return None, ''
            if keys and len({y for y, c in groups if y}) <= 1 and len({c for y, c in groups if c}) <= 1:
                return keys, cand      # the held copies are one instrument (same year and cap where they state one)
            return None, ''      # several instruments carry that title: not resolved
    ma = ABBR_POST.match(post)
    if ma and ma.group('ab').lower() in AB.get(cc, {}):
        insts = AB[cc][ma.group('ab').lower()]
        if len(insts) == 1:
            y, c, base = next(iter(insts))
            keys = [k for ks in B[cc][base].values() for k in ks] if len({yy for (yy, cc2) in B[cc][base] if yy}) <= 1 and len({cc2 for (yy, cc2) in B[cc][base] if cc2}) <= 1 else []
            if keys:
                return keys, ma.group('ab')
    return None, ''


UNRES = re.compile(r"^(?:\s{0,3}\([^)]{1,12}\)){0,4}\s{0,3}of\s+the\s+([A-Z][^,;.:()\[\]]{3,80}?(?:Act|Ordinance|Code|Law))\b")


def cross_run(repo, cc, lang, pname, path, title, provs, st, out, log, tags, CAT, B, AB):
    """citations in a live provision of this act of a stub of another held act of the same jurisdiction, named by exact title / cap / year or a held abbreviation"""
    row = dict(repo=repo, cc=cc, path=path, cands=0, status='')
    me = CAT.get((repo, path))
    if not pname or not me or (AMEND_ACT_TITLE.search(title or '') and not re.search(r'(?i)handänderung|hand_nderung', title or '')) or TITLE_DEAD.search(title or ''):
        row['status'] = 'skip'
        return row
    P = xref.pat(pname)
    mybase = (me.get('base'), me.get('year'), me.get('cap'))
    jk = ccan(cc)
    emitted = set()
    for pid, pr in provs.items():
        text = INVIS.sub('', pr['text'])
        body = text.split('\n', 1)[-1]
        first_line = text.strip().split('\n', 1)[0]
        if CITER_STUB_LINE.match(first_line[:200]) or REPEALS_HEAD.match(first_line[:160]) or CONTENTS_HEAD.search(text[:140]) or AMEND_HEAD.match(first_line[:200]) \
                or re.search(r'Amending\s+law[\s\S]{0,80}Short\s+title', text) or len(CJK_ADD.findall(text)) >= 3 or TRANS_HEAD.match(text[:120]):
            continue
        if stub_text(pr['text'])[0]:
            continue
        for m in P['_ref'].finditer(body):
            try:
                num = m.group('num')
            except IndexError:
                continue
            if num is None:
                continue
            e = m.end()
            if e < len(body) and body[e].isalnum() and body[e - 1].isdigit():
                continue
            post = body[e:e + 240]
            keys, label = resolve_name(post, jk, lang, B, AB)
            if not keys:
                mu = UNRES.match(post)
                if mu:
                    log.setdefault('xlinks', collections.Counter())['unres:%s:%s' % (jk, norm_name(mu.group(1)))] += 1
                continue
            xl = log.setdefault('xlinks', collections.Counter())
            xl['resolved references'] += 1
            xl['pair:%s>%s' % (path, keys[0][1])] += 0
            keys = [k for k in keys if k != (repo, path) and (CAT[k].get('base'), CAT[k].get('year'), CAT[k].get('cap')) != mybase]
            keys = [k for k in keys if k in CAT and CAT[k].get('whole') is not None]
            xl['pair:%s>%s' % (path, (keys or [(0, '?')])[0][1])] += 1
            if not keys:
                continue
            tid = norm_ref(num, (m.groupdict().get('suf') or ''))
            xl['references to a held act with stubs'] += 1
            sb = ''
            md = DOT_SUB.match(body[e:e + 30])
            if md:
                sb = (md.group(1) or md.group(2) or '').lower()
            else:
                md2 = re.match(r'\s*(?:Abs\.|Absatz|ust\.|§|subsection|alin\w*|comma)\s*\(?(\d{1,3}[a-z]?)\)?', body[e:e + 25], re.I)
                if md2 and lang != 'en':
                    sb = md2.group(1).lower()
            if lang == 'en':
                mp = re.match(r'\((\d{1,3}[A-Za-z]?)\)', body[e:e + 8])
                sb = mp.group(1).lower() if mp else sb
            tk = max(keys)      # latest snapshot of the cited act
            X = CAT[tk]
            info = X['whole'].get(tid)
            kind = tgt_txt = ''
            subk = ''
            if info:
                tgt_txt, subk = info['text'], info['sub']
            elif sb and (tid, sb) in X['sub']:
                tgt_txt, subk = X['sub'][(tid, sb)], 'sub'
            else:
                continue
            xl['stub number hit'] += 1
            rule = context_noise(body, m.start(), e, text, cross=True)
            if rule:
                log['noise']['cross:' + rule] += 1
                continue
            k2 = (pid, tk, tid, sb if subk == 'sub' else '')
            ek = (me.get('base'), me.get('year'), pid, X.get('base'), tid, sb if subk == 'sub' else '')
            if k2 in emitted or ek in log.setdefault('emitted_keys', set()):
                continue
            emitted.add(k2)
            log['emitted_keys'].add(ek)
            tdisp = tid + ('(%s)' % sb if subk == 'sub' else '')
            xrepo, xpath = tk
            emit(out, detector='repealcite', jurisdiction=cc, repo=repo, act=path, act_title=title, provision=pid, version_date=st.get('head_date') or st.get('date') or '',
                 evidence_span=span_of(body, m.start(), e), why='repealed-stub-crossact: live provision cites %s of %s (%s), which that act shows as repealed' % (tdisp, X['title'] or xpath, label),
                 target=tid, target_sub=sb if subk == 'sub' else '', kind='repealed-stub-crossact', subkind=subk, target_info=(tgt_txt or '')[:240], stub_text=(tgt_txt or '')[:300],
                 target_repo=xrepo, target_act=xpath, target_act_title=X['title'], target_named_as=label, successor_note=bool(SUCCESSOR.search(tgt_txt or '')), confidence='named', file=pr['file'],
                 pattern_key='%s|%s|repealed-stub-crossact|%s|%s' % (repo, path, xrepo, xpath), ids_in_act=len(provs), tags=tags, lang=lang)
            row['cands'] += 1
    row['status'] = 'ok'
    return row


# ---- act sources ---------------------------------------------------------------------------------------------------------------
def src_corpus(found):
    base = DETDIR + ('/corpus_found' if found else '/corpus')
    if not os.path.isdir(base):
        return
    if not found:
        add_corpus_juris(verbose=False)
    for name in sorted(os.listdir(base)):
        mf = '%s/%s/META.json' % (base, name)
        if not os.path.exists(mf):
            continue
        repo = 'corpus:' + name
        if not found and repo not in JURIS:
            continue      # a git repo with cached acts is read through its cache (src_git); a language without patterns is reported below
        m = json.load(open(mf))
        if found:
            try:
                lang = open('%s/%s/LANG' % (base, name)).read().strip()
            except OSError:
                lang = 'en'
            cc = m.get('code') or name
        else:
            cc, lang = JURIS[repo]
        for a in m.get('acts', []):
            if a.get('files', 0) < 3:
                continue
            try:
                provs, st = load_corpus_act(repo, a['path'])
            except Exception as ex:
                continue
            yield repo, cc, lang, a['path'], a.get('title') or '', provs, st, a.get('tags') or []


def src_li():
    sys.path.insert(0, DETDIR + '/coverage')
    import run_li
    docs = run_li.load_docs()
    for (cc, slug), rec in sorted(docs.items()):
        d = '%s/corpus_li/%s/%s' % (DETDIR, cc, slug)
        if not os.path.isdir(d):
            continue
        provs = {}
        for fn in sorted(os.listdir(d)):
            if fn.endswith('.md'):
                pid = prov_id(fn)
                if pid:
                    with open(os.path.join(d, fn), encoding='utf-8', errors='replace') as fh:
                        provs.setdefault(pid, {'id': pid, 'file': fn, 'blob': '', 'text': fh.read(1000000)})
        lang = run_li.LANGMAP.get(rec['lang'], rec['lang'])
        yield 'corpus_li:' + cc, cc, lang, slug, rec['title'], provs, {'head_date': rec.get('date') or ''}, run_li.tags_of(rec['title'])


def src_git():
    seen = set()
    fs = sorted(glob.glob(CACHE + '/*.m1M.jsonl.gz')) + sorted(glob.glob(CACHE + '/*.jsonl.gz'))
    for fn in fs:
        b = os.path.basename(fn)
        if b.startswith('_'):
            continue
        try:
            g = gzip.open(fn, 'rt', encoding='utf-8')
            st = json.loads(g.readline()).get('_stats') or {}
        except Exception:
            continue
        repo, path = st.get('repo'), st.get('path')
        if not repo or repo not in JURIS or repo.startswith('corpus') or (repo, path) in seen:
            continue
        provs = {}
        for l in g:
            o = json.loads(l)
            provs[o['id']] = o
        seen.add((repo, path))
        if not fn.endswith('.m1M.jsonl.gz') and any(len(o.get('text', '').encode('utf-8', 'replace')) >= 39000 for o in provs.values()):
            continue      # an old cache cut at 40,000 characters
        if st.get('n_missing', 0) > 0.05 * max(1, st.get('n_files', 1)):
            continue
        cc, lang = JURIS[repo]
        yield repo, cc, lang, path, '', provs, st, []


# ---- repeal3 (30 Nov 2026): a list of flat text files read in place (--files LIST.tsv) -------------------------------------------
# LIST columns (tab separated): path, cc, lang (pattern file name), act id, title, official_url. The text is read from path (html / xml are stripped), split into
# provisions with the held-text splitter (li_unsplit.split2, the one the LAW_INDEX texts use) and run through the same act_run as a held act. Nothing is copied.
def read_flat_text(fn):
    import html as _html
    from html.parser import HTMLParser

    class HP(HTMLParser):
        def __init__(s):
            super().__init__()
            s.o = []
            s.skip = 0

        def handle_starttag(s, t, a):
            if t in ('script', 'style'):
                s.skip += 1
            if t in ('p', 'div', 'br', 'tr', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'table'):
                s.o.append('\n')
            if t in ('td', 'th'):
                s.o.append(' ')

        def handle_endtag(s, t):
            if t in ('script', 'style'):
                s.skip = max(0, s.skip - 1)
            if t in ('p', 'div', 'tr', 'li'):
                s.o.append('\n')

        def handle_data(s, d):
            if not s.skip:
                s.o.append(d)
    t = open(fn, 'rb').read().decode('utf-8', 'replace')
    ext = fn.rsplit('.', 1)[-1].lower()
    if ext in ('html', 'htm', 'xml') or (ext == 'json' and t.startswith('SOURCE:')):
        if ext == 'json':
            try:
                o = json.loads(t[t.find('{'):])
                tol = o.get('text_of_law', o)
                t = tol.get('xhtml_tol') or tol.get('xhtml') or ''
            except Exception:
                return ''
        p = HP()
        try:
            p.feed(t)
        except Exception:
            pass
        t = _html.unescape(''.join(p.o))
        t = re.sub(r'[ \t\xa0]+', ' ', t)
        t = re.sub(r'\n\s*\n+', '\n', t)
    return t


def src_files(listp):
    sys.path.insert(0, DETDIR + '/coverage')
    import li_unsplit as _U
    for line in open(listp, encoding='utf-8'):
        c = line.rstrip('\n').split('\t')
        if len(c) < 5 or c[0].startswith('#'):
            continue
        path, cc, lang, act, title = c[:5]
        url = c[5] if len(c) > 5 else ''
        try:
            t = read_flat_text(path)
            style, ps = _U.split2(t[:3000000])
        except Exception:
            continue
        pre = 'sec' if lang in ('en', 'en_comp') else 'art'
        provs = {}
        for pid, body in ps:
            q = prov_id('%s-%s.md' % (pre, pid))
            if q:
                provs.setdefault(q, {'id': q, 'file': '%s-%s.md' % (pre, pid), 'blob': '', 'text': '# %s\n%s\n' % (pid, body)})
        yield 'tmp:' + cc, cc, lang, act, title, provs, {'head_date': ''}, []


class ProvWriter:
    """adds official_url and the /tmp path of the text to every candidate row an act writes"""
    def __init__(self, f):
        self.f = f
        self.extra = {}

    def write(self, line):
        if line.strip():
            try:
                o = json.loads(line)
                o.update(self.extra)
                line = json.dumps(o, ensure_ascii=False) + '\n'
            except Exception:
                pass
        return self.f.write(line)

    def flush(self):
        self.f.flush()

    def close(self):
        self.f.close()


def main():
    a = sys.argv[1:]
    if '--help' in a or '-h' in a:
        print(__doc__)
        return 0
    if '--selftest' in a:
        return selftest()
    lower_priority()
    srcs = a[a.index('--sources') + 1].split(',') if '--sources' in a else ['corpus', 'found', 'li', 'git']
    filesp = a[a.index('--files') + 1] if '--files' in a else None
    if filesp:
        srcs = ['files']
    FILEMETA = {}
    if filesp:
        for l in open(filesp, encoding='utf-8'):
            c = l.rstrip('\n').split('\t')
            if len(c) >= 5:
                FILEMETA[c[3]] = dict(official_url=c[5] if len(c) > 5 else '', source_path=c[0])
    outp = a[a.index('--out') + 1] if '--out' in a else None
    logp = a[a.index('--log') + 1] if '--log' in a else None
    limit = int(a[a.index('--limit') + 1]) if '--limit' in a else 10 ** 9
    crossp = a[a.index('--cross') + 1] if '--cross' in a else None
    onlyr = set(a[a.index('--only-repos') + 1].split(',')) if '--only-repos' in a else None
    f = open_out('repealcite') if outp is None else open(outp, 'w', encoding='utf-8')
    CAT = {}
    STUBCAT = {}
    lg = open(logp, 'w', encoding='utf-8') if logp else sys.stdout
    log = {'noise': collections.Counter()}
    tot = collections.Counter()
    n = 0
    gens = []
    if filesp:
        f = ProvWriter(f)
        gens.append(('files', src_files(filesp)))
    if 'corpus' in srcs:
        gens.append(('corpus', src_corpus(False)))
    if 'found' in srcs:
        gens.append(('found', src_corpus(True)))
    if 'li' in srcs:
        gens.append(('li', src_li()))
    if 'git' in srcs:
        gens.append(('git', src_git()))
    nopat = collections.Counter()
    for sname, g in gens:
        for repo, cc, lang, path, title, provs, st, tags in g:
            if onlyr and repo not in onlyr:
                continue
            n += 1
            if n > limit:
                break
            pname = lang
            if sname == 'files':
                f.extra = FILEMETA.get(path, {})
            if sname == 'li':
                try:
                    sys.path.insert(0, DETDIR + '/coverage')
                    import run_li
                    pname = run_li.pattern_for(lang)[0] if os.path.exists('%s/%s.json' % (PATTERNS, lang)) else None
                except Exception:
                    pname = lang if os.path.exists('%s/%s.json' % (PATTERNS, lang)) else None
            elif not os.path.exists('%s/%s.json' % (PATTERNS, lang)):
                pname = None
            if pname is None:
                nopat[lang] += 1
            try:
                row = act_run(repo, cc, lang, pname, path, title, provs, st, f, log, tags, STUBCAT)
                CAT[(repo, path)] = dict(cc=cc, lang=lang, title=title, path=path, n=len(provs), pname=pname, **{k: v for k, v in STUBCAT.get((repo, path), {}).items() if k in ('whole', 'sub')})
            except Exception as e:
                row = dict(repo=repo, cc=cc, path=path, n=len(provs), stubs=0, subs=0, stated=0, cands=0, status='error %s' % str(e)[:80])
            tot[sname + ':acts'] += 1
            tot[sname + ':with_stub'] += (row['stubs'] + row['subs'] + row['stated'] > 0)
            tot[sname + ':stubs'] += row['stubs'] + row['subs']
            tot[sname + ':stated'] += row['stated']
            tot[sname + ':cands'] += row['cands']
            tot[sname + ':' + row['status'].split(':')[0].split(' ')[0]] += 1
            lg.write('repealcite %s %s %s: %d prov, %d stubs, %d sub, %d stated, %d candidates [%s]\n' % (sname, repo, path, row['n'], row['stubs'], row['subs'], row['stated'], row['cands'], row['status']))
            lg.flush()
            f.flush()
    f.close()
    if crossp:
        B, AB = build_names(CAT)
        fc = open(crossp, 'w', encoding='utf-8')
        stub_ccs = {ccan(v['cc']) for v in CAT.values() if v.get('whole') or v.get('sub')}
        ncross = collections.Counter()
        gens2 = []
        if 'corpus' in srcs:
            gens2.append(src_corpus(False))
        if 'found' in srcs:
            gens2.append(src_corpus(True))
        if 'li' in srcs:
            gens2.append(src_li())
        if 'git' in srcs:
            gens2.append(src_git())
        for g in gens2:
            for repo, cc, lang, path, title, provs, st, tags in g:
                if onlyr and repo not in onlyr or ccan(cc) not in stub_ccs:
                    continue
                pname = lang if os.path.exists('%s/%s.json' % (PATTERNS, lang)) else None
                if repo.startswith('corpus_li:'):
                    try:
                        import run_li
                        pname = run_li.pattern_for(lang)[0] if os.path.exists('%s/%s.json' % (PATTERNS, lang)) else None
                    except Exception:
                        pass
                try:
                    r2 = cross_run(repo, cc, lang, pname, path, title, provs, st, fc, log, tags, CAT, B, AB)
                except Exception as ex:
                    r2 = dict(cands=0, status='error %s' % str(ex)[:60])
                ncross['acts'] += 1
                ncross['cands'] += r2['cands']
                if r2['cands']:
                    lg.write('cross %s %s: %d candidates\n' % (repo, path, r2['cands']))
        fc.close()
        xl = log.get('xlinks', collections.Counter())
        pairs = {k for k, v in xl.items() if k.startswith('pair:') and v > 0 and not k.endswith('>?')}
        lg.write('CROSS %s\n' % json.dumps(dict(ncross)))
        lg.write('XLINKS %s\n' % json.dumps({'resolved references': xl['resolved references'], 'to an act with stubs': xl['references to a held act with stubs'], 'stub hits before noise': xl['stub number hit'], 'distinct citing->cited act pairs': len(pairs), 'distinct cited acts': len({k.split('>')[1] for k in pairs})}))
        for k, v in sorted(((k, v) for k, v in xl.items() if k.startswith('unres:')), key=lambda kv: -kv[1])[:60]:
            lg.write('UNRES %d %s\n' % (v, k[6:]))
        if '--pairs' in a:
            for k in sorted(pairs):
                lg.write('PAIR %s\n' % k[5:])
        lg.write('CROSSNAMES %s\n' % json.dumps({cc: sum(len(i) for i in d.values()) for cc, d in B.items()}, sort_keys=True))
    lg.write('TOTAL %s\n' % json.dumps(dict(tot), sort_keys=True))
    lg.write('NOISE %s\n' % json.dumps(dict(log['noise'])))
    lg.write('NOPATTERN %s\n' % json.dumps(dict(nopat)))
    if logp:
        lg.close()
    return 0


def selftest():
    bad = 0

    def chk(name, got, want):
        nonlocal bad
        ok = got == want
        bad += (not ok)
        print('%-4s %s got=%r want=%r' % ('ok' if ok else 'FAIL', name, got, want))
    for t, w in [('# 34A\n\nRepealed by Act 12 of 1990.', True), ('Section 5. [Repealed]', True), ('# 12\n(Derogado)', True), ('Art. 3 - Abrogé', True), ('§ 5\naufgehoben', True),
                 ('Articolo 7\nAbrogato dall\'art. 3', True), ('Artigo 4.º\n(Revogado)', True), ('10. Deleted', True), ('# 9\n...', True), ('Art. 5. Omissis', True),
                 ('# 5\n\nA person who is repealed from nothing shall pay tax at the rate of ten per cent on all income arising in the year.', False),
                 ('# 8\n\nThe tax is chargeable on the income of every person. Where the person has been omitted from the register, notice is given.', False),
                 ('Reserved powers of the Minister are exercised under this Act ' + 'x' * 400, False), ('# 5\n(1) Tax shall be paid.\n(2) [Repealed]', False)]:
        chk('stub %r' % t[:30], stub_text(t)[0], w)
    provs = {'5': {'file': 'a.md', 'text': '# 5\n(1) Tax.\n(2) [Repealed]\n(3) Omitted'}, '34A': {'file': 'b.md', 'text': 'Section 34A\nRepealed'}, '815-820': {'file': 'c.md', 'text': 'Articles 815 to 820 [Abrogé]'}}
    w, s = find_stubs(provs)
    chk('whole', sorted(w), ['34A', '815', '815-820', '816', '817', '818', '819', '820'])
    chk('sub', sorted(s), [('5', '2'), ('5', '3')])
    chk('trans', bool(context_noise('For years before 2010 section 34A continues to apply to such a person.', 21, 32, '')), True)
    chk('live', context_noise('Tax is payable under section 34A of this Act.', 20, 30, ''), '')
    chk('amend', bool(context_noise('Section 12 is amended by omitting the words in section 34A.', 40, 52, '')), True)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
