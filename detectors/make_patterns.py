#!/usr/bin/env python3
"""make_patterns.py: writes patterns/<lang>.json, the per-language reference and definition patterns used by detectors xref and defs.
Edit the table below (or drop a new patterns/<lang>.json by hand, same keys) and rerun; `--help` shows the keys.

Keys of a pattern file:
  ref         regex, one internal-reference marker; named groups num (digits) and optional suf (letter/bis suffix)
  self        regexes: text near the reference (40 chars before, 70 after) that says 'this act'  -> confidence 'self'
  other_pre   regexes: text right before the reference that names ANOTHER act/directive          -> dropped
  other_post  regexes: text right after the reference that names another act                      -> dropped
  skip_prov   regex: provisions whose text matches are not scanned (amending text: its references point at other acts)
  stub        regex: a provision whose own text matches this (first 400 chars) is a repealed stub
  def_re      regexes (group 'term'): a defined term; defs detector
  quote_re    regex (group 'term'): a term in quotes used as defined
  sample      {text, expect:[ids]} used by test_draft.sh
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
P = {}

P['fi'] = dict(
    ref=r'(?P<num>\d{1,4})\s*(?P<suf>[a-z])?\s*§',
    self=[r'tämän lain', r'tässä laissa', r'tämän pykälän', r'edellä \d'],
    other_pre=[r'(laki|lain|lakia|lailla|laissa|asetuksen|asetuksessa|direktiivin|säännöksen|määräyksen|luvun)\s*(\([^)]*\))?[\s\d,a-z–-]*(ja|tai|sekä)?\s*$',
               r'\b\w{4,}(lain|lakia|laissa|asetuksen)\s*(\([^)]*\))?[\s\d,a-z–-]*(ja|tai|sekä)?\s*$', r'\d{1,4}\s*/\s*\d{2,4}\)?\s*$'],
    other_post=[r'^\s*(?::\w+)?\s*(mukaan|nojalla)?\s*(Euroopan|direktiiv|asetuks)', r'^\s*:?\w*\s+(\w+\s+){0,3}(laki|lain|lailla|laissa)\s'],
    stub=r'^\W*(kumottu|Kumottu)\b|\(kumottu\)',
    def_re=[r'(?P<term>[\wäöå-]{4,40}) tarkoitetaan'],
    sample={'text': 'Tämän lain 12 a §:ssä tarkoitettu tulo ja 99 §:n mukainen vähennys.', 'expect': ['12a', '99']},
)
P['hr'] = dict(
    ref=r'(?<![\wčćžšđ])(?:članc?a?k?a?|članak|člank\w*|čl\.|član\w*)\s+(?P<num>\d{1,4})\.?(?P<suf>[a-z])?\b',
    self=[r'ovoga Zakona', r'ovog Zakona', r'ovog zakona', r'ovoga zakona', r'ovog člana', r'ovoga članka', r'ovog članka', r'ovog zakonika'],
    other_pre=[r'(Zakona|zakona|Zakonika|zakonika|Direktive|direktive|Uredbe|uredbe)\s+(o|br|broj)\b.{0,40}$',
               r'\b(Zakona|zakona)\s*$'],
    other_post=[r'^[^.;]{0,50}(Zakona o|zakona o|Direktiv|Uredb|Ugovora|Zakonika o|zakonika o|Zakona br|zakona br|\(.?Narodne novine)',
                r'^[^.;]{0,25}(Sl\.|"Službeni)'],
    stub=r'^\W*(brisan|Brisan|Prestao|prestao)\b|\(brisan\)',
    def_re=[r'„(?P<term>[^“"]{3,50})“ *(?:je|su|znači|znače|označava|označavaju)'],
    sample={'text': 'Iznos iz članka 12. ovoga Zakona i članka 40a. ovog Zakona.', 'expect': ['12', '40a']},
)
P['da'] = dict(
    ref=r'§§?\s*(?P<num>\d{1,4})\s*(?P<suf>[a-z])?\b',
    self=[r'denne lov', r'loven\b', r'stk\.', r'nr\.'],
    other_pre=[r'\b\w{3,}(loven|lovens|lov)\s*§§?\s*[\d\sA-Za-z.,§-]{0,70}$', r'\b\w{3,}(loven|lovens|lov)\s*$', r'(lov om|lov nr|bekendtgørelse|direktiv|forordning)\b.{0,60}$', r'(ligningsloven|skattekontrolloven|momsloven)\s*$'],
    other_post=[r'^[^.;]{0,30}(i|af) [\w ]{3,50}(loven|lov om|lov nr)', r'^[^.;]{0,20}(forordning|direktiv)'],
    stub=r'^\W*(Ophævet|Ophævet\.|\(Ophævet\))',
    def_re=[r'(?P<term>[\wæøå -]{3,40}) forstås'],
    sample={'text': 'Reglerne i § 12 a og efter §§ 14 og 99 finder anvendelse.', 'expect': ['12a', '14']},
)
P['fr'] = dict(
    ref=r'articles?\s+(?P<num>\d{1,4})(?:\s+(?P<suf>bis|ter|quater|quinquies|sexies|septies|octies|nonies|decies|[A-Z]{1,2})\b)?',
    self=[r'du présent code', r'du code général des impôts', r'du même code', r'présent article', r'du présent article'],
    other_pre=[r'(annexe|Annexe)\s+(I|II|III|IV)\s*,?\s*$', r'(L|R|D|A)\.?\s*$'],
    other_post=[r'^[^.;]{0,40}(livre des procédures fiscales|code de commerce|code civil|code de la sécurité|code monétaire|code du travail|code de l|code des|code pénal|code de procédure|du traité|du règlement|de la directive|de la loi n|du décret|de l\'ordonnance|de l\'annexe|du code (?!général))',
                r'^\s*(de la loi|du décret|de l\'ordonnance|de la directive)'],
    stub=r'^\W*(Abrogé|Abrogée)\b|\(abrogé\)|\(Abrogé\)',
    def_re=[r'« *(?P<term>[^»]{3,50}?) *» *(?:désigne|s.entend|signifie|:)'],
    sample={'text': 'Les dispositions des articles 156 et article 200 A du code général des impôts et de l\'article 157 bis.', 'expect': ['156', '200a', '157bis']},
)
P['es'] = dict(
    ref=r'art(?:ículos?|\.|s\.)\s*(?P<num>\d{1,4})(?:\s*(?:\.º|º|°))?(?:\s+(?P<suf>bis|ter|quáter|quater|quinquies|sexies))?',
    self=[r'de esta ley', r'de la presente ley', r'presente ley', r'de este decreto', r'del presente decreto', r'de este código', r'de esta norma'],
    other_pre=[r'(Ley|Decreto|Código|Reglamento|Directiva|Convenio)\s+[\w./ -]{0,40}$'],
    other_post=[r'^[^.;]{0,40}(de la Ley \d|del Código|del Real Decreto|del Decreto|del Reglamento|de la Directiva|del Tratado|de la Ley N|de la Ley Nº|de la ley \d|del Estatuto|del Convenio|de la Constitución)'],
    stub=r'^\W*(Derogado|Derogada|Suprimido|Suprimida|Sin contenido)\b|\(derogado\)|\(Derogado\)',
    skip_prov=r'Se modifica|Se a[ñn]ade|Se suprime|Se da nueva redacci|Se deroga|Se introduce|queda(n)? redactad|se a[ñn]ade',
    def_re=[r'se entenderá por (?P<term>[\wáéíóúñ -]{3,40})', r'[“"](?P<term>[^”"]{3,40})[”"]\s+(?:es|son|significa|se entiende)'],
    sample={'text': 'Conforme al artículo 12 de esta ley y los artículos 40 bis de la presente ley.', 'expect': ['12', '40bis']},
)
P['pt'] = dict(
    ref=r'artigos?\s+(?P<num>\d{1,4})\s*\.?\s*[ºo°]?(?:\s*-\s*(?P<suf>[A-Z]))?',
    self=[r'do presente (código|lei|decreto|diploma)', r'deste (código|diploma)', r'da presente lei', r'desta lei'],
    other_pre=[r'(Lei|Decreto|Código|Regulamento|Diretiva|Directiva)\s+[\w./ -]{0,30}$'],
    other_post=[r'^[^.;]{0,30}(do|da|dos)\s+(CIRS|CIRC|CIVA|IRC|IRS|IVA|CPPT|LGT|RGIT|EBF|CIMT|CIMI|CIEC|Código\s+(?!do presente)|Regulamento|Decreto|Lei\s+n|Tratado|Constituição|Estatuto|Diretiva|Directiva)'],
    stub=r'^\W*(Revogado|Revogada)\b|\(revogado\)|\(Revogado\)',
    def_re=[r'entende-se por (?P<term>[\wáàâãéêíóôõúç -]{3,40})'],
    sample={'text': 'Nos termos do artigo 12.º-A do presente código e do artigo 40.º do CIRS.', 'expect': ['12a']},
)
P['mk'] = dict(
    ref=r'член\s+(?P<num>\d{1,4})(?:\s*(?P<suf>[a-z]))?\b',
    self=[r'од овој закон', r'на овој закон', r'овој член', r'од овој член'],
    other_pre=[r'(Законот|закон|Закон)\s+(за|од)\s+[\w ]{0,30}$'],
    other_post=[r'^[^.;]{0,40}(од Законот за|од законот за|на Законот за|на законот за|од Законик|од Уставот|директива)'],
    stub=r'^\W*(Бришан|Престанал)\b|\(бришан\)',
    def_re=[r'„(?P<term>[^“"]{3,50})“ *(?:е|се|означува)'],
    sample={'text': 'од членот 12 на овој закон член 45 од овој закон.', 'expect': ['45']},
)
P['en'] = dict(
    ref=r'\b(?:[Ss]ections?|ss?\.|[Aa]rticles?|[Rr]egulations?)\s+(?P<num>\d{1,4})\s*(?P<suf>[A-Z]{1,2})?(?![a-z])',
    self=[r'of this (Act|Ordinance|Code|Law)', r'this (Act|Ordinance|Code|Law)', r'of this (section|Part|Schedule)', r'under this section', r'subsection'],
    other_pre=[r'(Act|Ordinance|Code|Regulations?|Law)\s*,?\s*(\d{4}\s*)?$', r'(Directive|Treaty|Convention)\s+[\w/ ]{0,20}$'],
    other_post=[r'^\s*(\(\w+\)\s*)*(\(\w+\)\s*)?of\s+the\s+[A-Z][\w\s,\'-]{2,60}(Act|Ordinance|Code|Regulations?|Law|Treaty|Constitution)',
                r'^\s*(\(\w+\)\s*)*(\(\w+\)\s*)?(of|in|under)\s+(the\s+)?[A-Z][\w\s\'-]{2,60}(Act|Ordinance|Code|Law)\b(?! of this)',
                r'^[\s,]*(\(\w+\)\s*)*[,;]?\s*(Art\.|Article|Amendment|Chapter|Title|Division|Part|Schedule)\s+[IVXLC\d]',
                r'^[^.;]{0,40}(Constitution|U\.S\.C|Statutes|Public Law|Treasury Regulation|Revised Code)'],
    stub=r'^\W*(\[?Repealed|Repealed|Omitted|\[Omitted|Deleted|Revoked|Expired)\b|\(repealed\)|\[repealed\]',
    def_re=[r'[“"](?P<term>[A-Za-z][^”"]{2,50})[”"]\s*(?:,\s*)?(?:means|includes|has the meaning|refers to|shall mean|means and includes)'],
    quote_re=r'[“"](?P<term>[A-Za-z][^”"]{2,50})[”"]',
    sample={'text': 'Section 77 applies. Subject to section 12A of this Act and section 40 of the Companies Act.', 'expect': ['12a', '77']},
)

P['ru'] = dict(
    ref=r'стать(?:я|и|ей|е|ью|ям|ях)\s+(?P<num>\d{1,3})(?:-(?P<suf>\d))?',
    self=[r'настоящего Кодекса', r'настоящей статьи', r'настоящего Закона', r'настоящим Кодексом'],
    other_pre=[r'(Закона|закона|Кодекса|кодекса)\s+[\w ]{0,40}$'],
    other_post=[r'^[^.;]{0,50}(Закона|закона)\s+(Республики|о |об )', r'^[^.;]{0,40}(Конституции|Гражданского|Трудового|Таможенного|Бюджетного|Уголовного|Кодекса Республики|Кодекса «)'],
    stub=r'^\W*(Исключен|Исключена|Утратил)',
    sample={'text': 'в соответствии со статьей 12-1 настоящего Кодекса и порядке.', 'expect': ['12-1']},
)

P['de'] = dict(
    ref=r'(?:§§?|Art\.|Artikel)\s*(?P<num>\d{1,4})\s*(?P<suf>[a-z]{1,2})?(?!\w)',
    self=[r'dieses Gesetzes', r'dieses Gesetz', r'dieser Verordnung', r'dieses Gesetzbuches', r'dieses Titels', r'dieses Artikels', r'dieses Paragraphen'],
    other_pre=[r'(Gesetzes|Gesetz|Verordnung|Gesetzbuches|Gesetzbuch|Abgabenordnung|BGB|StGB|SGB|EStG|UStG|DBG|StHG|ZGB|OR|MWSTG|BV)\s*$'],
    other_post=[r'^\s*(Abs\.\s*\d+\s*)?(Bst\.\s*[a-z]\s*)?(Satz\s*\d+\s*)?(des|der|dem)\s+([A-ZÄÖÜ][\w-]*\s+){0,2}[A-ZÄÖÜ][\w-]*(gesetze|gesetzen|abkommen|gesetz|gesetzes|gesetzbuch|gesetzbuches|ordnung|verordnung|verfassung|vertrag|vertrages|richtlinie)',
                r'^\s*(Abs\.\s*\d+\s*)?(Bst\.\s*[a-z]\s*)?(Ziff\.\s*\d+\s*)?(DBG|StHG|ZGB|OR|BV|StGB|SchKG|MWSTG|VStG|BGG|VwVG|EStG|UStG|AO|BGB|HGB|KStG|GewStG|ErbStG|AStG|SGB|AHVG|IVG|BVG|UVG)\b',
                r'^[^.;]{0,25}(Verfassung|Staatsvertrag|Richtlinie|Verordnung \(E)', r'^\s*(Abs\.\s*\d+\s*)?[A-ZÄÖÜ]{2,9}\b', r'^[^;]{0,60}(BGBl|LGBl)'],
    stub=r'^\W*(aufgehoben|Aufgehoben)|\(aufgehoben\)|\[aufgehoben\]',
    sample={'text': 'Nach § 12a dieses Gesetzes und § 5 des Einkommensteuergesetzes sowie Art. 7 DBG gilt Artikel 9.', 'expect': ['12a', '9']},
)
P['it'] = dict(
    ref=r'\b(?:[Aa]rtt?\.|[Aa]rticol[oi])\s*(?P<num>\d{1,4})(?:[\s-]*(?P<suf>bis|ter|quater|quinquies|sexies|septies|octies|novies|decies|[a-z])(?![a-z]))?',
    self=[r'del presente (decreto|codice|testo unico|titolo|capo|articolo)', r'presente articolo', r'della presente legge'],
    other_pre=[r'(decreto|legge|D\.Lgs\.|d\.lgs\.|D\.P\.R\.|d\.P\.R\.)\s+[\w./ ]{0,30}$'],
    other_post=[r'^[^.;]{0,60}\b(del|della|dello|dei|delle|alla)\s+(citata\s+|predetta\s+)?(decreto|legge|codice|d\.lgs|d\.p\.r|regio|testo unico|TUIR|c\.c|costituzione|direttiva|regolamento|Trattato)',
                r'^[^.;]{0,30}(c\.c\.|c\.p\.|c\.p\.c\.|TUIR|d\.lgs|D\.Lgs|D\.P\.R|L\. n)'],
    stub=r'^\W*(\(?[Aa]brogat[oa]|\[?[Aa]brogat[oa])',
    sample={'text': 'Ai sensi dell\'art. 12-bis del presente decreto e dell\'art. 5 del codice civile, nonche art. 9.', 'expect': ['12bis', '9']},
)
P['ro'] = dict(
    ref=r'\b(?:[Aa]rt\.|[Aa]rticolul|[Aa]rticolele)\s*(?P<num>\d{1,4})(?!\d)(?:\^?(?P<suf>\d))?',
    self=[r'prezentului (cod|lege|titlu|capitol|articol)', r'prezentul articol', r'prezentei legi'],
    other_pre=[r'(Legea|Ordonan[tț]a|Codul|Hot[aă]r[aâ]rea)\s+[\w./ ]{0,30}$'],
    other_post=[r'^[^.;]{0,60}\b(din|al)\s+(Legea|Ordonan[tț]a|Codul|Hot[aă]r[aâ]rea|Constitu[tț]i|Directiva|Regulamentul|O\.U\.G|Tratat)',
                r'^[^.;]{0,25}(din\s+Legea|Codul\s+civil|Codul\s+penal)'],
    stub=r'^\W*(Abrogat|Abrogată)|\(abrogat\)|\(abrogat[ăa]\)',
    sample={'text': 'Conform art. 77 din prezentul cod si art. 5 din Legea nr. 31/1990, precum si art. 9.', 'expect': ['77', '9']},
)
P['pl'] = dict(
    ref=r'\b[Aa]rt\.\s*(?P<num>\d{1,4})(?P<suf>[a-z])?(?![a-z0-9])',
    self=[r'niniejszej ustawy', r'tej ustawy', r'niniejszego kodeksu', r'niniejszego rozporz'],
    other_pre=[],
    other_post=[r'^(?![^;]{0,60}(niniejszej|tej) ustawy)(?:[^.;]|(?<=ust)\.|(?<=pkt)\.|(?<=lit)\.|(?<=poz)\.|(?<=nr)\.){0,60}(ustawy|ustawie|kodeksu|rozporządzenia|dyrektywy|Konstytucji|Ordynacji|ustawą|traktatu)'],
    stub=r'^\W*(uchylony|uchylona|uchylone)|\(uchylony\)|\(uchylon',
    sample={'text': 'Na podstawie art. 21a niniejszej ustawy oraz art. 5 ustawy z dnia 6 marca 2018 r., art. 9.', 'expect': ['21a', '9']},
)
P['id'] = dict(
    ref=r'\bPasal\s+(?P<num>\d{1,4})(?P<suf>[A-Z])?(?![A-Za-z0-9])',
    self=[r'Undang-Undang ini', r'Pasal ini', r'Peraturan ini'],
    other_pre=[r'(Undang-Undang|Peraturan)\s+[\w./ ]{0,40}$'],
    other_post=[r'^\s*(ayat\s*\(\d+\)\s*)?(huruf\s*\w\s*)?(Undang-Undang|Peraturan|Kitab)\s+(?!ini)'],
    stub=r'^\W*(Dihapus|dihapus|Dicabut)',
    sample={'text': 'Berdasarkan Pasal 12A Undang-Undang ini dan Pasal 5 Undang-Undang Nomor 7 Tahun 1983, Pasal 9.', 'expect': ['12a', '9']},
)


if __name__ == '__main__':
    if '--help' in sys.argv or '-h' in sys.argv:
        print(__doc__)
        sys.exit(0)
    os.makedirs(HERE + '/patterns', exist_ok=True)
    for k, v in P.items():
        with open('%s/patterns/%s.json' % (HERE, k), 'w', encoding='utf-8') as f:
            json.dump(v, f, ensure_ascii=False, indent=1)
    print('wrote %d pattern files: %s' % (len(P), ' '.join(sorted(P))))
