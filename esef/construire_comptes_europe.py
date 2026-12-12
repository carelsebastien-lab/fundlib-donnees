"""Comptes annuels des sociétés européennes de la base de l'appli, tirés des rapports annuels publics au format ESEF
(normes IFRS), recueillis par filings.xbrl.org (XBRL International). Données publiques.

1. La liste des rapports (filings.xbrl.org) : société (identifiant LEI), pays, fin d'exercice, adresse du fichier.
2. Chaque société de la base (esef/societes-europe.csv) est reliée à son LEI : par son symbole boursier (Wikidata),
   sinon par son nom (même nom officiel, une seule correspondance), sinon par son symbole sur la bourse de son suffixe
   ou sans sa lettre de catégorie d'actions (lien_par_bourse), jamais au hasard.
3. Pour chaque société reliée, les derniers rapports annuels : on n'en garde que les grandeurs utiles.

Sortie : comptes-europe.json, même forme que comptes-us.json (ROIC, ROE, marges, croissance, dette, liquidité,
dilution, distribution). Des constats chiffrés, jamais un conseil.

    python3 esef/construire_comptes_europe.py [dossier_cache]
"""
import csv, json, os, re, sys, time, unicodedata, urllib.parse, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, RACINE)
from comptes_communs import COUVERTURE, HISTORIQUE, METHODES, MONTANTS, bilan, ecrire_manques, historique, manques_ligne, methodes  # noqa: E402
CACHE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(RACINE, '.cache')
UA = ' '.join((os.environ.get('EDGAR_UA') or '').split()) or 'Fundlib fundlib-donnees (github.com/carelsebastien-lab/fundlib-donnees)'
SITE = 'https://filings.xbrl.org'
GARDEES = 6
PAYS = {'France': 'FR', 'Netherlands': 'NL', 'Belgium': 'BE', 'Italy': 'IT', 'Spain': 'ES', 'Portugal': 'PT', 'Sweden': 'SE',
        'Denmark': 'DK', 'Finland': 'FI', 'Norway': 'NO', 'Austria': 'AT', 'Poland': 'PL', 'Ireland': 'IE', 'United Kingdom': 'GB',
        'Germany': 'DE', 'Switzerland': 'CH', 'Luxembourg': 'LU', 'Jersey': 'GB', 'Bermuda': None, 'Faroe Islands': 'DK'}
TELECHARGES = [0]


def telecharger(url, donnees=None, accept='application/json'):
    req = urllib.request.Request(url, data=donnees, headers={'User-Agent': UA, 'Accept': accept})
    for essai in range(7):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (429, 500, 502, 503, 504) and essai < 6:
                time.sleep(20 * (essai + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if essai < 6:
                time.sleep(10 * (essai + 1))
                continue
            raise


def lire_json(url, nom, pause=0.3, donnees=None):
    chemin = os.path.join(CACHE, nom)
    if not os.path.exists(chemin):
        os.makedirs(CACHE, exist_ok=True)
        contenu = telecharger(url, donnees) or b'{}'
        open(chemin, 'wb').write(contenu)
        time.sleep(pause)
    return json.load(open(chemin))


# --- 1. les rapports ---------------------------------------------------------------------------------------------

def liste_rapports():
    rapports, noms = [], {}
    page = 1
    while True:
        d = lire_json(f'{SITE}/api/filings?page%5Bsize%5D=500&page%5Bnumber%5D={page}&include=entity', f'esef-liste-{page}.json')
        for e in d.get('included', []):
            if e.get('type') == 'entity':
                noms[e['id']] = (e['attributes'].get('identifier'), e['attributes'].get('name') or '')
        for f in d.get('data', []):
            a = f['attributes']
            ent = ((f.get('relationships') or {}).get('entity') or {}).get('data') or {}
            if a.get('json_url') and ent.get('id'):
                rapports.append({'entite': ent['id'], 'pays': a.get('country'), 'fin': a.get('period_end'), 'json': a['json_url'],
                                 'traite': a.get('processed') or '', 'erreurs': a.get('error_count') or 0})
        if not (d.get('links') or {}).get('next') or not d.get('data'):
            break
        page += 1
    lei = {}
    for r in rapports:
        ident, nom = noms.get(r['entite'], (None, ''))
        if ident:
            r['lei'] = ident
            lei.setdefault(ident, {'nom': nom, 'pays': set(), 'rapports': []})
            lei[ident]['pays'].add(r['pays'])
            lei[ident]['rapports'].append(r)
    print(f'{len(rapports)} rapports, {len(lei)} sociétés', flush=True)
    return lei


# --- 2. relier les sociétés de la base à leur LEI -----------------------------------------------------------------

FORMES = {'sa', 'se', 'nv', 'ag', 'ab', 'asa', 'as', 'oyj', 'plc', 'spa', 'sab', 'bv', 'publ', 'group', 'groupe', 'holding', 'holdings',
          'the', 'ltd', 'limited', 'company', 'co', 'corporation', 'inc', 'a', 's', 'p', 'kgaa', 'gmbh', 'abp', 'sca', 'nyrt', 'ord', 'reit'}


def nom_court(n):
    n = unicodedata.normalize('NFD', n).encode('ascii', 'ignore').decode().lower()
    mots = [m for m in re.split(r'[^a-z0-9]+', n) if m and m not in FORMES]
    return ' '.join(mots)


def wikidata_tickers():
    requete = """SELECT ?lei ?ticker ?pays (SAMPLE(?fr) AS ?nomfr) (SAMPLE(?en) AS ?nomen) WHERE {
      ?item wdt:P1278 ?lei ; p:P414 ?s . ?s ps:P414 ?ex ; pq:P249 ?ticker . ?ex wdt:P17 ?p .
      VALUES (?p ?pays) { (wd:Q142 "FR") (wd:Q55 "NL") (wd:Q31 "BE") (wd:Q38 "IT") (wd:Q29 "ES") (wd:Q45 "PT") (wd:Q34 "SE") (wd:Q35 "DK")
        (wd:Q33 "FI") (wd:Q20 "NO") (wd:Q40 "AT") (wd:Q36 "PL") (wd:Q27 "IE") (wd:Q145 "GB") (wd:Q183 "DE") (wd:Q39 "CH") (wd:Q32 "LU") }
      OPTIONAL { ?item rdfs:label ?fr FILTER(LANG(?fr) = "fr") } OPTIONAL { ?item rdfs:label ?en FILTER(LANG(?en) = "en") }
    } GROUP BY ?lei ?ticker ?pays"""
    corps = urllib.parse.urlencode({'query': requete, 'format': 'json'}).encode()
    d = lire_json('https://query.wikidata.org/sparql', 'wikidata-tickers-europe2.json', pause=2, donnees=corps)
    idx, par_lei = {}, {}
    for b in d.get('results', {}).get('bindings', []):
        cle = (re.sub(r'[\s.\-_]', '', b['ticker']['value'].upper()), b['pays']['value'])
        idx.setdefault(cle, set()).add(b['lei']['value'])
        nom = (b.get('nomfr') or b.get('nomen') or {}).get('value', '')
        par_lei.setdefault(b['lei']['value'], []).append((b['ticker']['value'], b['pays']['value'], nom))
    WIKIDATA_PAR_LEI.update(par_lei)
    return idx


# Les sociétés cotées qui publient au format ESEF sans être dans la base livrée (élargie le 10/12/2026) : retrouvées par
# leur LEI et leur symbole sur une bourse de leur pays (Wikidata). Rangées après celles de la base pour la lecture.
WIKIDATA_PAR_LEI = {}
SUFFIXE_PAYS = {'FR': 'PA', 'NL': 'AS', 'BE': 'BR', 'IT': 'MI', 'ES': 'MC', 'PT': 'LS', 'SE': 'ST', 'DK': 'CO', 'FI': 'HE',
                'NO': 'OL', 'AT': 'VI', 'PL': 'WA', 'IE': 'IR', 'GB': 'L', 'DE': 'DE', 'CH': 'SW'}
PLACE_SUFFIXE = {'PA': 'EPA', 'AS': 'AMS', 'BR': 'EBR', 'MI': 'BIT', 'MC': 'BME', 'LS': 'ELI', 'ST': 'STO', 'CO': 'CPH', 'HE': 'HEL',
                 'OL': 'OSL', 'VI': 'VIE', 'WA': 'WSE', 'IR': 'ISE', 'L': 'LON', 'DE': 'ETR', 'SW': 'SWX'}
DEVISE_PAYS = {'SE': 'SEK', 'DK': 'DKK', 'NO': 'NOK', 'PL': 'PLN', 'GB': 'GBP', 'CH': 'CHF'}
HORS_PEA = {'GB', 'CH'}
GARDEES_AJOUTEES = 3  # 3 rapports : 4 exercices, assez pour les méthodes (Piotroski, Altman, Greenblatt)


def societes_ajoutees(lei, liens, deja):
    """{symbole: {nom, lei, code, devise, pea, pays}} pour les sociétés à rapports ESEF absentes de la base livrée."""
    pris = set(liens.values())
    sortie = {}
    for ident, cotations in sorted(WIKIDATA_PAR_LEI.items()):
        if ident in pris or ident not in lei:
            continue
        # la bourse doit être dans le pays où la société dépose ses rapports (Wikidata range parfois une cotation ailleurs)
        choix = sorted((c for c in cotations if c[1] in SUFFIXE_PAYS and c[1] in lei[ident]['pays']),
                       key=lambda c: (not re.search(r'[\s\-]B$', c[0]), len(c[0]), c[0]))
        if not choix:
            continue
        ticker, pays, nom = choix[0]
        t = re.sub(r'\s+', '-', ticker.strip().upper()).replace('.', '-').strip('-')
        if not re.fullmatch(r'[A-Z0-9][A-Z0-9\-]{0,11}', t):
            continue
        suffixe = SUFFIXE_PAYS[pays]
        symbole = f'{t}.{suffixe}'
        if symbole in deja or symbole in sortie:
            continue
        sortie[symbole] = {'nom': (nom or lei[ident]['nom']).strip()[:120], 'lei': ident, 'code': f'{PLACE_SUFFIXE[suffixe]}:{t}',
                           'devise': DEVISE_PAYS.get(pays, 'EUR'), 'pea': pays not in HORS_PEA, 'pays': pays}
    return sortie


def relier(base, lei):
    tickers = wikidata_tickers()
    par_nom = {}
    for ident, x in lei.items():
        par_nom.setdefault(nom_court(x['nom']), set()).add(ident)
    liens, comment = {}, {'symbole': 0, 'nom': 0, 'bourse': 0, 'categorie': 0}
    for symbole, nom, pays in base:
        racine = re.sub(r'[\s.\-_]', '', symbole.rsplit('.', 1)[0].upper())
        code = PAYS.get(pays)
        trouves = {x for x in tickers.get((racine, code), set()) if x in lei} if code else set()
        if len(trouves) == 1:
            liens[symbole] = trouves.pop()
            comment['symbole'] += 1
            continue
        candidats = par_nom.get(nom_court(nom), set())
        if len(candidats) == 1:
            liens[symbole] = next(iter(candidats))
            comment['nom'] += 1
            continue
        ident, par = lien_par_bourse(symbole, tickers, lei)
        if ident:
            liens[symbole] = ident
            comment[par] += 1
    print(f'{len(liens)} sociétés reliées sur {len(base)} (par symbole : {comment["symbole"]}, par nom : {comment["nom"]}, '
          f'par la bourse du suffixe : {comment["bourse"]}, sans la lettre de catégorie : {comment["categorie"]})', flush=True)
    return liens


# Le pays de la bourse d'après le suffixe du symbole (.L : Londres, .ST : Stockholm…) ; les bourses nordiques notent la
# catégorie d'actions d'une lettre après le symbole (ATCO-A, HEXA-B), que Wikidata omet souvent (ATCO).
PAYS_SUFFIXE = {s: p for p, s in SUFFIXE_PAYS.items()}
NORDIQUES = {'ST', 'CO', 'HE', 'OL'}


def lien_par_bourse(symbole, tickers, lei, an=None):
    """(LEI, 'bourse' ou 'categorie') ou (None, None), quand le symbole ne se relie ni dans le pays de la société ni par le nom.

    1. le symbole sur une bourse du pays de son suffixe (une société immatriculée ailleurs que là où elle est cotée :
       Grafton, irlandaise, cotée à Londres ; Bakkafrost, féroïenne, cotée à Oslo) ;
    2. sur une bourse nordique, le symbole sans sa lettre de catégorie d'actions (ATCO-A : ATCO).
    La preuve reste la même qu'au symbole : le symbole et le LEI d'une même fiche Wikidata, un seul LEI possible ; avec deux
    sûretés de plus : la société dépose ses rapports dans le pays de cette bourse, et son dernier rapport a moins de deux
    ans (un LEI d'avant une fusion, comme Ferrovial SA devenue Ferrovial SE, n'est pas pris)."""
    an = an or date.today().year
    if '.' not in symbole:
        return None, None
    racine, suffixe = symbole.rsplit('.', 1)
    pays = PAYS_SUFFIXE.get(suffixe)
    if not pays:
        return None, None
    essais = [(re.sub(r'[\s.\-_]', '', racine.upper()), 'bourse')]
    categorie = re.fullmatch(r'(.+?)[\-\s]([A-D])', racine.upper())
    if categorie and suffixe in NORDIQUES:
        essais.append((re.sub(r'[\s.\-_]', '', categorie.group(1)), 'categorie'))
    for cle, par in essais:
        trouves = {x for x in tickers.get((cle, pays), set()) if x in lei}
        if len(trouves) != 1:
            continue
        ident = next(iter(trouves))
        fins = [r['fin'] for r in lei[ident]['rapports'] if r.get('fin')]
        if pays in lei[ident]['pays'] and fins and int(max(fins)[:4]) >= an - 2:
            return ident, par
    return None, None


# --- 3. les grandeurs d'un rapport --------------------------------------------------------------------------------

DUREE = {
    'ca': ['ifrs-full:Revenue', 'ifrs-full:RevenueFromContractsWithCustomers'],
    'brut': ['ifrs-full:GrossProfit'],
    'cout_ventes': ['ifrs-full:CostOfSales'],
    'exploitation': ['ifrs-full:ProfitLossFromOperatingActivities'],
    'net': ['ifrs-full:ProfitLossAttributableToOwnersOfParent', 'ifrs-full:ProfitLoss'],
    'avant_impot': ['ifrs-full:ProfitLossBeforeTax'],
    'impot': ['ifrs-full:IncomeTaxExpenseContinuingOperations'],
    'amortissements': ['ifrs-full:DepreciationAndAmortisationExpense', 'ifrs-full:AdjustmentsForDepreciationAndAmortisationExpense',
                       'ifrs-full:DepreciationAmortisationAndImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss',
                       'ifrs-full:AdjustmentsForDepreciationAmortisationAndImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss'],
    'flux_exploitation': ['ifrs-full:CashFlowsFromUsedInOperatingActivities'],
    'invest_corporels': ['ifrs-full:PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities', 'ifrs-full:PurchaseOfPropertyPlantAndEquipment',
                         'ifrs-full:PurchaseOfPropertyPlantAndEquipmentIntangibleAssetsOtherThanGoodwillInvestmentPropertyAndOtherNoncurrentAssets'],
    'invest_incorporels': ['ifrs-full:PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities', 'ifrs-full:PurchaseOfIntangibleAssets'],
    'dividendes': ['ifrs-full:DividendsPaidToEquityHoldersOfParentClassifiedAsFinancingActivities', 'ifrs-full:DividendsPaidClassifiedAsFinancingActivities'],
    'actions': ['ifrs-full:AdjustedWeightedAverageShares', 'ifrs-full:WeightedAverageShares'],
    # le bénéfice par action et le bénéfice qui lui sert de base, toujours balisés au compte de résultat : ils donnent le
    # nombre moyen d'actions quand le rapport ne le balise pas (la plupart des rapports européens)
    'bpa': ['ifrs-full:BasicEarningsLossPerShare'],
    'net_parent': ['ifrs-full:ProfitLossAttributableToOwnersOfParent'],
}
INSTANT = {
    'capitaux_propres': ['ifrs-full:EquityAttributableToOwnersOfParent', 'ifrs-full:Equity'],
    'emprunts': ['ifrs-full:Borrowings'],
    'emprunts_lt': ['ifrs-full:NoncurrentPortionOfNoncurrentBorrowings', 'ifrs-full:LongtermBorrowings', 'ifrs-full:NoncurrentBorrowings'],
    'emprunts_ct': ['ifrs-full:CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings', 'ifrs-full:ShorttermBorrowings', 'ifrs-full:CurrentBorrowings'],
    'emprunts_ct2': ['ifrs-full:CurrentPortionOfLongtermBorrowings'],
    'loyers': ['ifrs-full:LeaseLiabilities'],
    'loyers_lt': ['ifrs-full:NoncurrentLeaseLiabilities'],
    'loyers_ct': ['ifrs-full:CurrentLeaseLiabilities'],
    'tresorerie': ['ifrs-full:CashAndCashEquivalents'],
    'actif_ct': ['ifrs-full:CurrentAssets'],
    'passif_ct': ['ifrs-full:CurrentLiabilities'],
    # pour l'actif net tangible, le « net-net » et la trésorerie nette
    'goodwill': ['ifrs-full:Goodwill'],
    'incorporels': ['ifrs-full:IntangibleAssetsOtherThanGoodwill'],
    'incorporels_et_ecart': ['ifrs-full:IntangibleAssetsAndGoodwill'],
    'dettes_totales': ['ifrs-full:Liabilities'],
    # sans total des dettes : dettes non courantes + courantes (bilans britanniques « actif net »), ou total du passif et
    # des capitaux propres − capitaux propres (12/12/2026) ; ce sont les totaux du bilan publié, rien n'est estimé
    'passif_nct': ['ifrs-full:NoncurrentLiabilities'],
    'actif_total': ['ifrs-full:Assets', 'ifrs-full:EquityAndLiabilities'],
    'capitaux_totaux': ['ifrs-full:Equity'],
    'placements': ['ifrs-full:ShorttermDepositsNotClassifiedAsCashEquivalents'],
    # méthodes publiées (Altman, Greenblatt) : résultats non distribués, immobilisations corporelles (essai 111)
    'reserves': ['ifrs-full:RetainedEarnings'],
    'immobilisations': ['ifrs-full:PropertyPlantAndEquipment'],
}
CONCEPTS = {c for liste in list(DUREE.values()) + list(INSTANT.values()) for c in liste}


def jour(x):
    return datetime.fromisoformat(x.replace('Z', '')).date()


def extraire(url_json, nom, lire_si_absent=True):
    """Les grandeurs du rapport, pour l'exercice et le précédent : {'N': {...}, 'N-1': {...}, 'fin': date}."""
    chemin = os.path.join(CACHE, nom)
    if os.path.exists(chemin):
        return json.load(open(chemin))
    if not lire_si_absent:
        return {}
    try:
        # un nom de fichier peut contenir une espace : l'adresse est encodée
        brut = telecharger(SITE + urllib.parse.quote(url_json, safe='/:%'))
    except Exception as e:  # noqa: BLE001 — réseau, adresse invalide, refus : ce rapport seul est passé
        # un rapport injoignable ne bloque pas les autres : il sera relu au prochain passage
        print(f'rapport injoignable, passé : {url_json[-60:]} ({e})', flush=True)
        return {}
    TELECHARGES[0] += 1
    if TELECHARGES[0] % 50 == 0:
        print(f'{TELECHARGES[0]} rapports lus ({time.strftime("%H:%M:%S")})', flush=True)
    time.sleep(0.3)
    faits, unites = {}, {}
    if brut:
        try:
            d = json.loads(brut)
        except ValueError:
            d = {}
        for f in (d.get('facts') or {}).values():
            dims = f.get('dimensions') or {}
            c = dims.get('concept')
            if c not in CONCEPTS or set(dims) - {'concept', 'entity', 'period', 'unit', 'language'}:
                continue  # une grandeur détaillée par segment, pays… ne sert pas
            try:
                v = float(f.get('value'))
            except (TypeError, ValueError):
                continue
            faits.setdefault(c, {})[dims.get('period', '')] = v
            u = dims.get('unit') or ''
            if u.startswith('iso4217:') and '/' not in u:
                unites[u[8:]] = unites.get(u[8:], 0) + 1
    if unites:
        faits['_devise'] = max(unites, key=unites.get)  # la devise des montants du rapport
    open(chemin, 'w').write(json.dumps(faits))
    return faits


def grandeurs(faits, fin):
    """Les grandeurs de l'exercice clos le `fin` et de l'exercice précédent, d'après un même rapport."""
    res = {'N': {}, 'N-1': {}}
    for rang, d in (('N', fin), ('N-1', date(fin.year - 1, fin.month, min(fin.day, 28)) if (fin.month, fin.day) == (2, 29) else fin.replace(year=fin.year - 1))):
        fin_excl = d + timedelta(days=1)
        for g, concepts in DUREE.items():
            for c in concepts:
                for periode, v in faits.get(c, {}).items():
                    if '/' not in periode:
                        continue
                    debut, fin_p = periode.split('/')
                    if abs((jour(fin_p) - fin_excl).days) <= 3 and 350 <= (jour(fin_p) - jour(debut)).days <= 380:
                        res[rang].setdefault(g, v)
                if g in res[rang]:
                    break
        for g, concepts in INSTANT.items():
            for c in concepts:
                for periode, v in faits.get(c, {}).items():
                    if '/' not in periode and abs((jour(periode) - fin_excl).days) <= 3:
                        res[rang].setdefault(g, v)
                if g in res[rang]:
                    break
    for r in res.values():
        # le nombre moyen d'actions retrouvé : bénéfice revenant aux actionnaires ÷ bénéfice par action (un BPA trop petit
        # rendrait l'arrondi trop grossier)
        if 'actions' not in r and r.get('bpa') and r.get('net_parent') and abs(r['bpa']) >= 0.05:
            n = r['net_parent'] / r['bpa']
            if 1e5 <= n <= 1e11:
                r['actions'], r['actions_estime'] = n, 1
    return res


CODES = [('roic', -1, 3), ('roe', -1, 3), ('marge', -1, 1), ('marge_brute', -1, 1), ('marge_ebitda', -1, 1),
         ('marge_fcf', -1, 1), ('croissance', -0.9, 3), ('dette', 0, 50), ('liquidite', 0, 50),
         ('dilution', -0.5, 0.5), ('distribution', 0, 3)]


def ratios(n, p):
    v = n.get
    ca, net, expl, cp = v('ca'), v('net'), v('exploitation'), v('capitaux_propres')
    brut = v('brut') if v('brut') is not None else (ca - abs(v('cout_ventes')) if ca and v('cout_ventes') is not None else None)
    if v('emprunts') is not None:
        dette = v('emprunts')
    else:
        dette = (v('emprunts_lt') or 0) + (v('emprunts_ct') or 0) + (v('emprunts_ct2') or 0 if v('emprunts_ct') is None else 0)
    loyers = v('loyers') if v('loyers') is not None else (v('loyers_lt') or 0) + (v('loyers_ct') or 0)
    taux = abs(v('impot')) / v('avant_impot') if v('impot') is not None and v('avant_impot') else None
    taux = min(max(taux, 0), 0.5) if taux is not None else 0.25
    capital = (cp or 0) + dette - (v('tresorerie') or 0) if cp is not None else 0  # sans les loyers, comme pour les sociétés américaines ; capitaux propres non lus : pas de ROIC
    invest = None
    if v('invest_corporels') is not None or v('invest_incorporels') is not None:
        invest = abs(v('invest_corporels') or 0) + abs(v('invest_incorporels') or 0)
    fcf = v('flux_exploitation') - invest if v('flux_exploitation') is not None and invest is not None else None
    amort = abs(v('amortissements')) if v('amortissements') is not None else None
    r = {
        'roic': expl * (1 - taux) / capital if expl is not None and capital > 0 else None,
        'roe': net / cp if net is not None and cp and cp > 0 else None,
        'marge': net / ca if net is not None and ca else None,
        'marge_brute': brut / ca if brut is not None and ca else None,
        'marge_ebitda': (expl + amort) / ca if expl is not None and amort is not None and ca else None,
        'marge_fcf': fcf / ca if fcf is not None and ca else None,
        'croissance': ca / p['ca'] - 1 if ca and p.get('ca') else None,
        'dette': (dette + loyers) / cp if cp and cp > 0 else None,
        'liquidite': v('actif_ct') / v('passif_ct') if v('actif_ct') and v('passif_ct') else None,
        'dilution': v('actions') / p['actions'] - 1 if v('actions') and p.get('actions') else None,
        'distribution': abs(v('dividendes')) / net if v('dividendes') is not None and net and net > 0 else None,
    }
    return [round(r[c], 4) if r[c] is not None and lo <= r[c] <= hi else None for c, lo, hi in CODES]


def bilan_ifrs(n):
    """La couverture du fonds de roulement et les montants du bilan (voir comptes_communs)."""
    v = n.get
    goodwill, inc = v('goodwill'), v('incorporels')
    if goodwill is None and inc is None and v('incorporels_et_ecart') is not None:
        goodwill = v('incorporels_et_ecart')
    dettes = v('dettes_totales')
    if dettes is None and v('actif_total') is not None and v('capitaux_totaux') is not None:
        dettes = v('actif_total') - v('capitaux_totaux')
    if dettes is None and v('passif_ct') is not None and v('passif_nct') is not None:
        dettes = v('passif_ct') + v('passif_nct')
    if v('emprunts') is not None:
        dette = v('emprunts')
    else:
        dette = (v('emprunts_lt') or 0) + (v('emprunts_ct') or 0) + (v('emprunts_ct2') or 0 if v('emprunts_ct') is None else 0)
    if v('emprunts_lt') is not None:
        dette_lt = v('emprunts_lt')
    else:
        dette_lt = max(dette - (v('emprunts_ct') or 0) - (v('emprunts_ct2') or 0), 0)
    treso = v('tresorerie') + (v('placements') or 0) if v('tresorerie') is not None else None
    return bilan(v('capitaux_propres'), goodwill, inc, v('actif_ct'), v('passif_ct'), dettes, treso, dette, dette_lt, v('actions'))


def grand_ifrs(n):
    """Les grandeurs des méthodes publiées (voir comptes_communs.methodes) d'après un exercice IFRS."""
    v = n.get
    if not n:
        return None
    ca = v('ca')
    brut = v('brut') if v('brut') is not None else (ca - abs(v('cout_ventes')) if ca and v('cout_ventes') is not None else None)
    if v('emprunts_lt') is not None:
        dette_lt = v('emprunts_lt')
    elif v('emprunts') is not None:
        dette_lt = max(v('emprunts') - (v('emprunts_ct') or 0) - (v('emprunts_ct2') or 0), 0)
    else:
        dette_lt = None
    dette_ct = v('emprunts_ct') if v('emprunts_ct') is not None else v('emprunts_ct2')
    treso = v('tresorerie') + (v('placements') or 0) if v('tresorerie') is not None else None
    return {'actif': v('actif_total'), 'net': v('net'), 'cfo': v('flux_exploitation'), 'ca': ca, 'brut': brut, 'dette_lt': dette_lt,
            'actif_ct': v('actif_ct'), 'passif_ct': v('passif_ct'), 'actions': v('actions'), 'actions_estime': v('actions_estime'), 'reserves': v('reserves'),
            'ebit': v('exploitation'), 'immo': v('immobilisations'), 'treso': treso, 'dette_ct': dette_ct}


def lignes_societe(lus):
    """lus : [(fin, grandeurs)] du plus ancien au plus récent. Une ligne par exercice qui a un chiffre d'affaires ou un bénéfice."""
    def point(g):
        fcf = None
        if g.get('flux_exploitation') is not None and (g.get('invest_corporels') is not None or g.get('invest_incorporels') is not None):
            fcf = g['flux_exploitation'] - abs(g.get('invest_corporels') or 0) - abs(g.get('invest_incorporels') or 0)
        return {'ca': g.get('ca'), 'net': g.get('net'), 'fcf': fcf}
    # l'historique : chaque rapport donne son exercice, et le précédent quand il manque
    serie = {int(fin[:4]): point(g['N']) for fin, g in lus}
    for fin, g in lus:
        serie.setdefault(int(fin[:4]) - 1, point(g['N-1']))
    # les grandeurs des méthodes, par année : le rapport de l'année, sinon l'exercice précédent du rapport suivant
    grand = {int(fin[:4]): grand_ifrs(g['N']) for fin, g in lus}
    for fin, g in lus:
        if grand.get(int(fin[:4]) - 1) is None:
            grand[int(fin[:4]) - 1] = grand_ifrs(g['N-1'])
    lignes = []
    for fin, g in lus:
        if 'ca' not in g['N'] and 'net' not in g['N']:
            continue
        couverture, montants = bilan_ifrs(g['N'])
        an = int(fin[:4])
        lignes.append([fin] + ratios(g['N'], g['N-1']) + [couverture] + historique(serie, an) + montants
                      + methodes(grand.get(an), grand.get(an - 1), grand.get(an - 2)))
    return lignes


def main():
    base = [(r['symbole'], r['nom'], r['pays']) for r in csv.DictReader(open(os.path.join(ICI, 'societes-europe.csv')), delimiter=';')]
    lei = liste_rapports()
    liens = relier(base, lei)
    noms = {s: n for s, n, _ in base}
    essai = set(filter(None, os.environ.get('ESSAI', '').split(',')))
    ajoutees = {} if essai else societes_ajoutees(lei, liens, set(noms))
    print(f'{len(ajoutees)} sociétés à rapports ESEF hors de la base livrée', flush=True)
    noms.update({s: x['nom'] for s, x in ajoutees.items()})
    tous = dict(liens, **{s: x['lei'] for s, x in ajoutees.items()})
    sortie = {}

    def choisis(ident, gardees=GARDEES):
        # un rapport par exercice : le moins d'erreurs, puis le plus récent traité
        par_fin = {}
        for r in lei[ident]['rapports']:
            if not r.get('fin'):
                continue
            meilleur = par_fin.get(r['fin'])
            if meilleur is None or (r['erreurs'], meilleur['traite']) < (meilleur['erreurs'], r['traite']):
                par_fin[r['fin']] = r
        return [(fin, par_fin[fin], 'esef5-' + re.sub(r'[^A-Za-z0-9]+', '_', par_fin[fin]['json'])[-120:] + '.json') for fin in sorted(par_fin)[-gardees:]]

    # Les rapports se lisent à plusieurs en même temps (ESEF_FILS, 4 par défaut), et pas au-delà d'ESEF_MINUTES (300) :
    # ce qui n'est pas lu le sera au passage suivant (le cache est gardé d'un passage à l'autre), le fichier sort quand même.
    # d'abord la base livrée, puis les sociétés ajoutées (moins de rapports chacune)
    a_lire = [(r['json'], nom) for symbole, ident in sorted(liens.items()) if not essai or symbole in essai for _, r, nom in choisis(ident)]
    a_lire += [(r['json'], nom) for symbole, ident in sorted(ajoutees.items()) for _, r, nom in choisis(ident['lei'], GARDEES_AJOUTEES)]
    print(f'{len(a_lire)} rapports à lire, {sum(os.path.exists(os.path.join(CACHE, n)) for _, n in a_lire)} déjà en cache', flush=True)
    debut = time.time()
    limite = float(os.environ.get('ESEF_MINUTES', '300')) * 60

    def tache(x):
        if time.time() - debut < limite:
            extraire(*x)

    with ThreadPoolExecutor(int(os.environ.get('ESEF_FILS', '4'))) as ex:
        list(ex.map(tache, a_lire))
    manques = {}
    colonnes = ['fin_exercice'] + [c for c, _, _ in CODES] + [COUVERTURE[0]] + [c for c, _, _ in HISTORIQUE] + MONTANTS + METHODES
    for symbole, ident in sorted(tous.items()):
        if essai and symbole not in essai:
            continue
        ajoutee = symbole in ajoutees
        lus, devise = [], None
        for fin, r, nom in choisis(ident, GARDEES_AJOUTEES if ajoutee else GARDEES):
            faits = extraire(r['json'], nom, lire_si_absent=False)
            lus.append((fin, grandeurs(faits, date.fromisoformat(fin))))
            devise = faits.get('_devise') or devise
        lignes = lignes_societe(lus)
        if lignes:
            sortie[symbole] = {'nom': noms[symbole], 'lei': ident, 'devise': devise, 'exercices': lignes}
            if ajoutee:
                continue  # les manques ne sont recensés que pour la base livrée
            if manques_ligne(colonnes, lignes[-1]):
                manques[symbole] = {'nom': noms[symbole], 'raison': 'incomplet', 'manque': manques_ligne(colonnes, lignes[-1])}
        elif not essai and not ajoutee:
            manques[symbole] = {'nom': noms[symbole], 'raison': 'illisible' if lus else 'sans_rapport'}
    if not essai:
        for symbole, nom, _ in base:
            if symbole not in liens:
                manques[symbole] = {'nom': nom, 'raison': 'non_relie'}  # l'identifiant (LEI) de la société n'a pas été trouvé
        ecrire_manques(os.path.join(RACINE, 'manques-europe.json'), 'Rapports ESEF (filings.xbrl.org)', manques)
        print(f'{len(manques)} sociétés avec des manques (manques-europe.json)', flush=True)
    resultat = {
        'source': 'Rapports annuels ESEF publics (IFRS), recueillis par filings.xbrl.org',
        'prepare_le': date.today().isoformat(),
        'colonnes': colonnes,
        'societes': sortie,
    }
    chemin = os.path.join(RACINE, 'comptes-europe-essai.json' if essai else 'comptes-europe.json')
    if not essai and os.path.exists(chemin):
        avant = len(json.load(open(chemin)).get('societes', {}))
        if len(sortie) < 0.9 * avant:
            # un passage interrompu avant d'avoir tout relu : l'ancien fichier reste, le suivant reprendra les rapports déjà lus
            print(f'{len(sortie)} sociétés seulement (contre {avant}) : fichier gardé tel quel', flush=True)
            return
    with open(chemin, 'w') as f:
        json.dump(resultat, f, ensure_ascii=False, separators=(',', ':'))
    print(f'{len(sortie)} sociétés avec des comptes, {os.path.getsize(chemin) / 1e6:.1f} Mo', flush=True)
    if not essai:
        # la base européenne agrandie : les sociétés ajoutées qui ont des comptes lus
        liste = {s: {k: v for k, v in ajoutees[s].items() if k != 'lei'} for s in sorted(ajoutees) if s in sortie}
        with open(os.path.join(RACINE, 'societes-europe.json'), 'w') as f:
            json.dump({'source': 'Sociétés cotées publiant leurs comptes au format ESEF (filings.xbrl.org), symboles par Wikidata (CC0)',
                       'prepare_le': date.today().isoformat(), 'societes': liste}, f, ensure_ascii=False, separators=(',', ':'))
        print(f'{len(liste)} sociétés ajoutées à la base (societes-europe.json)', flush=True)


if __name__ == '__main__':
    main()
