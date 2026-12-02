# Multilingual tax keyword classifier for act titles / slugs.
import re, unicodedata

def norm(s):
    s = unicodedata.normalize('NFKD', s or '')
    s = ''.join(c for c in s if not unicodedata.combining(c))
    return s.lower()

R = lambda *ps: re.compile('|'.join(ps), re.I)

TAGS = {
 'EXC': R(r'excise', r'\baccis', r'akciz', r'акциз', r'aktsiis', r'akcyz', r'trosar', r'spotrebn', r'spotřebn',
          r'selectivo', r'consumos? especific', r'impuestos? especial', r'\bieps\b', r'imposto especial', r'\bipi\b',
          r'\btabac', r'tobacco', r'cigarett', r'alcohol', r'\balcool', r'bebidas', r'liquor', r'spirits', r'beer\b', r'\bwine',
          r'hydrocarbur', r'carburant', r'fuel (tax|levy)', r'petroleum (tax|levy|products tax)', r'road (fund )?levy',
          r'ozel tuketim', r'özel tüketim', r'\botv\b', r'verbrauchsteuer', r'tabaksteuer', r'biersteuer', r'mineralol',
          r'energiesteuer', r'alkoholsteuer', r'branntwein', r'schaumwein', r'kaffeesteuer', r'stromsteuer',
          r'消费税', r'消費税', r'酒税', r'たばこ税', r'揮発油税', r'cukai', r'tieu thu dac biet', r'ضريبة الاستهلاك', r'انتقائي', r'ضريبة السلع',
          r'สรรพสามิต', r'개별소비세', r'주세', r'담배', r'punktafgift', r'punktskatt', r'valmiste', r'accijns', r'sugar',
          r'tassa sui', r'imposta di consumo', r'consumo specific', r'tutun', r'dohan', r'алкогол', r'табак', r'thuế tiêu thụ đặc biệt',
          r'excisable', r'special consumption', r'consumption tax', r'selective (sales|consumption)', r'gaming tax', r'betting'),
 'PROP': R(r'property (tax|rate)', r'\brating\b', r'\brates?\b', r'valuation', r'land (tax|rent|value)', r'predial', r'\binmueble',
           r'bienes inmuebles', r'\bibi\b', r'contribucion territorial', r'catastr', r'impot foncier', r'contribution fonciere',
           r'taxe fonciere', r'propriete batie', r'grundsteuer', r'imposta municipale', r'\bimu\b', r'\bimi\b', r'imoveis', r'\biptu\b',
           r'porez na nekretnin', r'porez na imovin', r'porezu na imovin', r'dan z nehnutel', r'dan z nemovit', r'daň z nemovit', r'daň z nehnuteľ',
           r'podatek od nieruchomosci', r'podatku od nieruchomosci', r'podatkach i oplatach lokalnych', r'налог на имущество', r'налога на имущество', r'земельн',
           r'нерухом', r'nekilnojamojo', r'nekustama', r'maamaks', r'kiinteistovero', r'ejendomsskat', r'ejendomsvaerdi', r'fastighetsskatt', r'fastighetstaxering',
           r'eiendomsskatt', r'emlak', r'الأملاك', r'المسقفات', r'العقارات المبنية', r'pajak bumi', r'\bpbb\b', r'房产税', r'土地税', r'固定資産税', r'재산세',
           r'municipal (rates|tax|fees)', r'local government', r'land use', r'municipalit', r'municipio', r'municipal', r'local tax', r'impots locaux',
           r'fiscalite locale', r'impuestos? municipal', r'hacienda municipal', r'ley de municipios', r'codigo municipal', r'tributacion municipal',
           r'house tax', r'building tax', r'land tax', r'onroerende', r'\bozb\b', r'gemeentewet', r'imposto predial', r'contribuicao predial',
           r'налог на недвиж', r'данък върху недвиж', r'местни данъци', r'локалн', r'jordbruksbedrift'),
 'TRANS': R(r'stamp', r'timbre', r'\bsello', r'imposto do selo', r'\bselo\b', r'registration (fee|dut|tax)', r'enregistrement', r'imposta di registro',
            r'\bregistro\b', r'transfer (tax|dut)', r'conveyanc', r'land transfer', r'alcabala', r'\bitbi\b', r'transmisiones patrimoniales',
            r'\bitp\b', r'mutation', r'grunderwerb', r'transmiss', r'\bimt\b', r'promet nekretnin', r'prometu nekretnin', r'dan z prevodu', r'prevodu nehnut',
            r'czynnosci cywilnoprawnych', r'tapu', r'\bharc', r'harçlar', r'رسوم التسجيل', r'التسجيل العقاري', r'الطوابع', r'الدمغة', r'التمغة', r'notar',
            r'deeds', r'land regist', r'registered land', r'land titles?', r'title deed', r'bea perolehan', r'\bbphtb\b', r'印花税', r'契税', r'登録免許税',
            r'印紙税', r'취득세', r'등록', r'อากรแสตมป์', r'стамп', r'государственн(ая|ой) пошлин', r'держмит', r'пошлин', r'taxa de registo', r'documentary stamp',
            r'registreringsafgift af fast', r'tinglysning', r'stempelavgift', r'dokumentavgift', r'varainsiirtovero', r'overdrachtsbelasting',
            r'acquisition', r'real property gains', r'capital gains', r'plusvalia', r'plus-value', r'ganancia', r'property transfer'),
 'VEH': R(r'motor vehicle', r'vehicle', r'road traffic', r'road tax', r'motor tax', r'circulacion', r'circulation', r'vehicul', r'automotor',
          r'tenencia', r'patente automotor', r'\bipva\b', r'circulacao', r'\biuc\b', r'vehicule', r'vignette', r'\bkfz', r'kraftfahrzeug',
          r'motorfahrzeug', r'autoveicol', r'bollo auto', r'motorrijtuig', r'\bbpm\b', r'ajoneuv', r'vagtrafik', r'fordon', r'motorvogn',
          r'registreringsafgift', r'cestn', r'silnicni', r'silniční', r'srodkow transportowych', r'транспортн', r'transportn', r'motorn', r'motorlu tasit',
          r'motorlu taşıt', r'tasit', r'المركبات', r'السيارات', r'السير', r'kendaraan', r'\bpkb\b', r'자동차', r'自動車', r'軽自動車', r'车船', r'車船',
          r'ยานยนต์', r'รถยนต์', r'traffic', r'transit', r'transito', r'trafic', r'licensing', r'carriage', r'boat', r'vessel', r'aircraft', r'fahrzeug'),
 'SSC': R(r'social security', r'social insurance', r'national insurance', r'\bnssf\b', r'\bnis\b', r'\bnib\b', r'pension', r'provident',
          r'seguridad social', r'seguro social', r'prevision social', r'cotizacion', r'\biess\b', r'\bips\b', r'\bccss\b', r'\bbps\b',
          r'securite sociale', r'prevoyance sociale', r'\bcnss\b', r'\bcnps\b', r'seguranca social', r'previdencia', r'\binss\b',
          r'sozialversicherung', r'\basvg\b', r'\bahvg\b', r'\bavig\b', r'pensionsversicherung', r'krankenversicherung', r'unfallversicherung',
          r'arbeitslosenversicherung', r'sozialgesetzbuch', r'previdenza', r'contribut', r'sociale verzekering', r'socialforsikring', r'socialavgift',
          r'tyoelake', r'sosiaaliturva', r'vakuutusmaks', r'zdravotn', r'socialne poist', r'socialni zabezp', r'ubezpieczen spolecznych',
          r'ubezpieczeniach spolecznych', r'социальн', r'страхов', r'пенсион', r'osiguranj', r'doprinos', r'prispev', r'придонес', r'доприноси', r'осигур',
          r'sodra', r'socialinio draudimo', r'socialas apdrosin', r'sotsiaalmaks', r'sosyal sigorta', r'الضمان الاجتماعي', r'التأمينات', r'التأمين الاجتماعي',
          r'التقاعد', r'jaminan sosial', r'bao hiem xa hoi', r'bảo hiểm', r'국민연금', r'고용보험', r'사회보험', r'社会保险', r'社會保險', r'厚生年金', r'健康保険',
          r'雇用保険', r'ประกันสังคม', r'health insurance', r'medical (aid|insurance)', r'unemployment', r'workers.? compensation', r'employment injur',
          r'superannuation', r'gratuity', r'cpf\b', r'central provident', r'accident compensation', r'kiwisaver', r'housing fund', r'fonds? de garantie'),
 'PAY': R(r'payroll', r'skills? development', r'training levy', r'\bhrd\b', r'human resources development', r'apprentice', r'employment levy',
          r'foreign work', r'expatriate', r'work permit', r'employment of (non-citizens|foreign)', r'immigration', r'aliens', r'extranjer',
          r'etrangers', r'ausländer', r'auslander', r'وافد', r'العمل', r'labou?r', r'travail', r'trabajo', r'trabalho', r'arbeit', r'lavoro', r'employment',
          r'versement forfaitaire', r'taxe d.apprentissage', r'lohnsumme', r'contribution (fonciere )?des patentes'),
 'INH': R(r'estate duty', r'inheritance', r'succession', r'gift tax', r'\bgifts?\b', r'donation', r'herencia', r'sucesion', r'donacion', r'transmision gratuita',
          r'erbschaft', r'schenkung', r'successioni', r'donazion', r'erfbelasting', r'schenkbelasting', r'successiewet', r'arveafgift', r'boafgift',
          r'perintovero', r'perinto', r'lahjavero', r'arvsskatt', r'veraset', r'intikal', r'ميراث', r'التركات', r'الهبات', r'상속세', r'증여세', r'相続税',
          r'贈与税', r'遗产', r'наследств', r'спадщин', r'darov', r'dziedzicz', r'nasledst', r'nasljed', r'haereditas', r'probate', r'death dut',
          r'causa mortis', r'\bitcmd\b', r'\bitcd\b'),
 'WEALTH': R(r'wealth tax', r'net wealth', r'impuesto al patrimonio', r'impuesto sobre el patrimonio', r'patrimonio', r'fortune', r'vermogen', r'vermögen',
             r'formuesskatt', r'formueskat', r'varallisuusvero', r'servet', r'grandes fortunas', r'bienes personales', r'patrimoine'),
 'CUST': R(r'customs', r'tariff', r'douane', r'aduan', r'arancel', r'\bzoll', r'gumruk', r'gümrük', r'جمارك', r'الجمرك', r'kastam', r'bea masuk',
           r'kepabeanan', r'关税', r'關稅', r'関税', r'관세', r'dogana', r'doganal', r'carin', r'carinsk', r'clo\b', r'celn', r'таможен', r'митн', r'muitin',
           r'muita', r'toll', r'told', r'tulli', r'douan', r'import dut', r'export dut', r'import levy', r'export levy', r'external tariff', r'alfandeg', r'aduaneir'),
 'VAT': R(r'value added', r'\bvat\b', r'\btva\b', r'\biva\b', r'valor agregado', r'valor anadido', r'valor acrescentado', r'umsatzsteuer', r'mehrwertsteuer',
          r'\bmwst', r'\bustg', r'imposta sul valore aggiunto', r'omzetbelasting', r'merverdi', r'mervaerdi', r'mervärde', r'mervarde', r'arvonlisa', r'\bpdv\b',
          r'dodanu vrijednost', r'dodatu vrednost', r'dodano vrednost', r'dph\b', r'pridanej hodnoty', r'pridane hodnoty', r'podatek od towarow',
          r'podatku od towarow', r'ндс', r'добавленную стоимость', r'додану вартість', r'katma deger', r'katma değer', r'kdv\b', r'القيمة المضافة', r'pertambahan nilai',
          r'\bppn\b', r'gia tri gia tang', r'giá trị gia tăng', r'增值税', r'營業稅', r'부가가치세', r'ภาษีมูลค่าเพิ่ม', r'goods and services tax', r'\bgst\b', r'\bicms\b',
          r'pievienotās vērtības', r'pievienotas vertibas', r'pridėtinės vertės', r'pridetines vertes', r'kaibemaks', r'добавена стойност', r'αξίας', r'φπα'),
 'SALES': R(r'sales tax', r'turnover tax', r'general sales', r'impuesto a las ventas', r'impuesto sobre las ventas', r'chiffre d.affaires', r'\bisv\b',
            r'service tax', r'services tax', r'impuesto a los servicios', r'gross receipts', r'business tax', r'hotel', r'tourism', r'tourist', r'levy',
            r'consumption', r'imposto sobre servicos', r'\biss\b', r'ingresos brutos', r'industria y comercio', r'\bica\b', r'patente', r'turnover'),
 'INC': R(r'income tax', r'income and business', r'impuesto (a|sobre) la renta', r'impot sur le revenu', r'impots? sur les (revenus|societes|benefices)', r'imposto (sobre o|de) rend',
          r'imposto de renda', r'einkommensteuer', r'korperschaftsteuer', r'körperschaftsteuer', r'imposta sul reddito', r'inkomstenbelasting', r'vennootschapsbelasting',
          r'inkomstskatt', r'tuloverot?', r'indkomstskat', r'skatteloven', r'porez na dohod', r'porezu na dohod', r'porez na dobit', r'porezu na dobit', r'dan z prijm',
          r'daň z příjm', r'dani z prijmov', r'podatek dochodowy', r'podatku dochodowym', r'налог на доходы', r'налога на доходы', r'налог на прибыль', r'податок на доходи', r'gelir vergisi', r'kurumlar vergisi',
          r'ضريبة الدخل', r'الدخل', r'pajak penghasilan', r'thu nhap', r'thu nhập', r'所得税', r'소득세', r'법인세', r'ภาษีเงินได้', r'pajamu mokes', r'iedzivotaju ienakuma',
          r'tulumaks', r'zakat', r'زكاة', r'withholding', r'\bpaye\b', r'capital gain', r'minimum tax', r'profits tax', r'corporation tax', r'company tax'),
 'GEN': R(r'\btax(es|ation)?\b', r'\bduty\b', r'\bduties\b', r'revenue', r'finance act', r'finance law', r'financial act', r'\bfiscal', r'\bimpot', r'\bimpots\b', r'\btaxe', r'impuesto',
          r'tributar', r'\btribut', r'codigo tributario', r'imposto', r'\bsteuer', r'steuergesetz', r'abgaben', r'\bbao\b', r'imposta', r'imposte', r'belasting',
          r'skatt', r'skat\b', r'\bverot?\b', r'\bvero', r'porez', r'\bdan\b', r'\bdane\b', r'\bdani\b', r'daň', r'daní', r'podatk', r'podatek', r'налог', r'податк', r'податок',
          r'данъ', r'данок', r'даноц', r'mokesc', r'mokesč', r'nodok', r'\bmaks', r'vergi', r'ضريب', r'الضرائب', r'رسوم', r'رسم', r'مالیات', r'pajak', r'\bthue\b', r'thuế', r'\bphi\b',
          r'税', r'稅', r'세법', r'ภาษี', r'อากร', r'\blevy\b', r'\blevies\b', r'loi de finances', r'ley de presupuesto', r'presupuesto', r'orcamento', r'budget',
          r'appropriation', r'ley de ingresos', r'ley de hacienda', r'hacienda', r'kodi', r'ushuru', r'tatim', r'taksa', r'taks', r'soliq', r'салық', r'татвар', r'հարկ',
          r'საგადასახადო', r'გადასახად', r'ታክስ', r'ግብር', r'impozit', r'\btaxa', r'\bado\b', r'adó', r'illetek', r'illeték', r'jarulek', r'járulék', r'fees?\b', r'charges?\b',
          r'tasa', r'tasas', r'derechos', r'contribucion', r'droits', r'gebuhr', r'gebühr', r'tassa', r'tasse', r'emolument',
          r'φορ', r'τελών', r'τέλ', r'τελωνει', r'εφκ', r'ενφια', r'κληρονομ', r'μεταβίβασ', r'ασφαλιστικ'),
}

ORDER = ['EXC','PROP','TRANS','VEH','SSC','PAY','INH','WEALTH','CUST','VAT','SALES','INC','GEN']

# OECD heading -> tags that are directly relevant
HEAD_TAGS = {
 '5121': ['EXC'], '5126': ['SALES','EXC'], '5126/5121': ['EXC','SALES'], '5120': ['EXC','CUST','SALES'],
 '4100': ['PROP'], '4400': ['TRANS'], '4500': ['TRANS','PROP'], '4300': ['INH'], '4200': ['WEALTH'],
 '5200': ['VEH'], '2200': ['SSC'], '2300': ['SSC'], '3000': ['PAY','SSC'],
 '5111': ['VAT'], '5112': ['SALES','VAT'], '1100': ['INC'], '1200': ['INC'], '1200/1100': ['INC'], '6000': ['SALES','TRANS','GEN'],
}

def classify(*texts):
    s = ' '.join(t for t in texts if t)
    n = norm(s)
    tags = []
    for k in ORDER:
        if TAGS[k].search(s) or TAGS[k].search(n):
            tags.append(k)
    # weak tags need a tax word too
    weak = {'PROP': ['valuation','rates','municipal','local government','land use','municipio','municipalit','traffic'], }
    return tags

# Narrow tax test: GEN alone is ambiguous (fees, charges); taxlike requires a strong tag or a tax word.
STRONG_TAX = R(r'\btax', r'\bduty\b', r'\bduties\b', r'excise', r'\bvat\b', r'levy', r'levies', r'stamp', r'impot', r'impôt', r'\btaxe', r'impuesto', r'tribut',
               r'imposto', r'steuer', r'imposta', r'belasting', r'skatt', r'\bskat', r'vero', r'porez', r'daň', r'\bdan\b', r'\bdani\b', r'podat', r'налог', r'податк', r'данък', r'данок',
               r'mokes', r'nodok', r'maks', r'vergi', r'ضريب', r'الضرائب', r'رسوم', r'مالیات', r'pajak', r'thue', r'thuế', r'税', r'稅', r'세', r'ภาษี', r'อากร', r'accis', r'akciz', r'φορ', r'τελών', r'τέλ', r'τελωνει', r'ασφαλιστ',
               r'акциз', r'customs', r'douane', r'aduan', r'zoll', r'gumruk', r'gümrük', r'جمارك', r'arancel', r'tariff', r'social security', r'seguridad social', r'securite sociale',
               r'sécurité sociale', r'social insurance', r'national insurance', r'previd', r'prevoyance', r'prévoyance', r'pension', r'provident', r'contribu', r'cotisa', r'cotiza',
               r'sozialversicherung', r'finance act', r'loi de finances', r'ley de presupuesto', r'orçamento', r'orcamento', r'impozit', r'adó', r'illeték', r'harç', r'harc',
               r'tasa', r'derechos', r'droits', r'gebühr', r'gebuhr', r'abgab', r'enregistrement', r'timbre', r'sello', r'selo\b', r'rating', r'rates\b', r'estate dut',
               r'inheritance', r'succession', r'fiscal', r'revenue', r'kodi', r'ushuru', r'tatim', r'soliq', r'салық', r'татвар', r'հարկ', r'გადასახად', r'ታክስ', r'ግብር', r'taks',
               r'jaminan sosial', r'التأمينات', r'الضمان الاجتماعي', r'страх', r'осигур', r'osiguranj', r'doprinos', r'prispev', r'stg\b', r'stg-', r'motor vehicle', r'vehicle')

def taxlike(*texts):
    s = ' '.join(t for t in texts if t)
    return bool(STRONG_TAX.search(s) or STRONG_TAX.search(norm(s)))
