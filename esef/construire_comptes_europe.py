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
import csv, gzip, json, os, re, sys, time, unicodedata, urllib.parse, urllib.request, urllib.error
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from decimal import Decimal

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path[:0] = [RACINE, ICI]
from comptes_communs import (COUVERTURE, GARDEES, HISTORIQUE, METHODES, MONTANTS, RESULTATS, bilan, dans_ses_bornes, ecarter, ecrire_manques, historique,  # noqa: E402
                             manques_ligne, methodes, per_juste, resultats)
import complements  # noqa: E402
import dettes_ifrs  # noqa: E402
from raccord import actions_du_benefice, actions_prouvees, derniere_monnaie, echelle, lire_jugees, raccorder, remettre_a_l_echelle  # noqa: E402
from repertoire import lire_table  # noqa: E402
CACHE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(RACINE, '.cache')
UA = ' '.join((os.environ.get('EDGAR_UA') or '').split()) or 'Fundlib fundlib-donnees (github.com/carelsebastien-lab/fundlib-donnees)'
SITE = 'https://filings.xbrl.org'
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


# l'Espace économique européen : les pays dont les actions peuvent entrer dans un PEA, d'après le début du code ISIN
PAYS_PEA = {'FR', 'NL', 'BE', 'IT', 'ES', 'PT', 'SE', 'DK', 'FI', 'NO', 'AT', 'PL', 'IE', 'DE', 'LU', 'GR', 'CY', 'MT', 'IS', 'CZ', 'HU', 'RO', 'BG', 'HR', 'SI',
            'SK', 'EE', 'LV', 'LT', 'FO', 'LI'}


def nom_sur(nom, officiel):
    """Le nom de Wikidata, sauf quand il ne ressemble en rien à celui de la bourse : « Plesio » pour Casino, « Topsil » pour Cemat (l'ancien nom, ou une autre)."""
    simple = lambda n: re.sub(r'ae|oe|ue|aa', '', nom_court(n.replace('ø', 'oe').replace('Ø', 'Oe').replace('æ', 'ae').replace('Æ', 'Ae').replace('ü', 'ue').replace('ö', 'oe').replace('ä', 'ae').replace('å', 'aa')))
    a, b = simple(nom), simple(officiel)
    return nom if not officiel or not a or set(a.split()) & set(b.split()) or a.replace(' ', '')[:4] == b.replace(' ', '')[:4] else officiel


def societes_ajoutees(lei, liens, deja, table=None, aujourd_hui=None):
    """{symbole: {nom, lei, code, devise, pea, pays}} pour les sociétés à rapports ESEF absentes de la base livrée : par Wikidata, puis par le répertoire
    des actions cotées (repertoire.py), qui a le dernier mot quand les deux se contredisent."""
    pris, table, juges = set(liens.values()), table or {}, liens_juges()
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
        if symbole in deja or symbole in sortie or table.get(symbole, {}).get('lei', ident) != ident != juges.get(symbole):
            continue
        sortie[symbole] = {'nom': nom_sur((nom or lei[ident]['nom']).strip(), table.get(symbole, {}).get('nom', ''))[:120], 'lei': ident, 'code': f'{PLACE_SUFFIXE[suffixe]}:{t}',
                           'devise': DEVISE_PAYS.get(pays, 'EUR'), 'pea': pays not in HORS_PEA, 'pays': pays}
        pris.add(ident)
    limite = ((aujourd_hui or date.today()) - timedelta(days=FRAICHEUR_JOURS)).isoformat()
    for symbole, l in sorted(table.items()):
        ident, (t, suffixe) = l['lei'], symbole.rsplit('.', 1)
        if l['principale'] != '1' or ident in pris or ident not in lei or symbole in deja or symbole in sortie:
            continue
        pays = PAYS_SUFFIXE[suffixe]
        # la société dépose ses rapports là où elle est cotée ou immatriculée, et elle en dépose encore
        if not {pays, l['isin'][:2]} & lei[ident]['pays'] or max((r['fin'] or '' for r in lei[ident]['rapports']), default='') < limite:
            continue
        sortie[symbole] = {'nom': l['nom'][:120], 'lei': ident, 'code': f'{PLACE_SUFFIXE[suffixe]}:{t}', 'devise': DEVISE_PAYS.get(pays, 'EUR'),
                           'pea': l['isin'][:2] in PAYS_PEA, 'pays': pays}
        pris.add(ident)
    return sortie


def liens_juges():
    with open(os.path.join(ICI, 'liens-juges.tsv'), encoding='utf-8') as f:
        return {r['symbole']: r['lei'] for r in csv.DictReader((l for l in f if not l.startswith('#')), delimiter='\t')}


def relier(base, lei, table=None):
    """{symbole: LEI}. D'abord le code ISIN (repertoire.py) : l'identifiant officiel de l'émetteur. S'il n'a aucun rapport, la société n'est pas reliée,
    sauf jugement écrit dans liens-juges.tsv : un autre lien, par le nom, mènerait aux comptes d'une autre (Nestlé Holdings pour Nestlé)."""
    tickers, table, juges = wikidata_tickers(), table or {}, liens_juges()
    par_nom = {}
    for ident, x in lei.items():
        par_nom.setdefault(nom_court(x['nom']), set()).add(ident)
    liens, comment = {}, {'isin': 0, 'symbole': 0, 'nom': 0, 'bourse': 0, 'categorie': 0}
    for symbole, nom, pays in base:
        if symbole in table:
            officiel = table[symbole]['lei']
            ident = officiel if officiel in lei else juges.get(symbole)
            if ident:
                liens[symbole] = ident
                comment['isin'] += 1
            continue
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
    print(f'{len(liens)} sociétés reliées sur {len(base)} (par code ISIN : {comment["isin"]}, par symbole : {comment["symbole"]}, par nom : {comment["nom"]}, '
          f'par la bourse du suffixe : {comment["bourse"]}, sans la lettre de catégorie : {comment["categorie"]})', flush=True)
    return liens


# Le pays de la bourse d'après le suffixe du symbole (.L : Londres, .ST : Stockholm…) ; les bourses nordiques notent la
# catégorie d'actions d'une lettre après le symbole (ATCO-A, HEXA-B), que Wikidata omet souvent (ATCO).
PAYS_SUFFIXE = {s: p for p, s in SUFFIXE_PAYS.items()}
NORDIQUES = {'ST', 'CO', 'HE', 'OL'}


FRAICHEUR_JOURS = 913  # 30 mois : au-delà, un exercice suivant serait clos et publié depuis longtemps (rapport annuel en 4 mois)


def lien_par_bourse(symbole, tickers, lei, aujourd_hui=None):
    """(LEI, 'bourse' ou 'categorie') ou (None, None), quand le symbole ne se relie ni dans le pays de la société ni par le nom.

    1. le symbole sur une bourse du pays de son suffixe (une société immatriculée ailleurs que là où elle est cotée :
       Grafton, irlandaise, cotée à Londres ; Bakkafrost, féroïenne, cotée à Oslo) ;
    2. sur une bourse nordique, le symbole sans sa lettre de catégorie d'actions (ATCO-A : ATCO), seulement si le symbole
       complet ne désigne aucun LEI (s'il en désigne plusieurs, on s'arrête : c'est ambigu).
    La preuve reste la même qu'au symbole : le symbole et le LEI d'une même fiche Wikidata, un seul LEI possible ; avec deux
    sûretés de plus : la société dépose ses rapports dans le pays de cette bourse, et son dernier exercice publié est clos
    depuis moins de 30 mois (un LEI d'avant une fusion, comme Ferrovial SA devenue Ferrovial SE, n'est pas pris)."""
    aujourd_hui = aujourd_hui or date.today()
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
        if len(trouves) > 1:
            return None, None
        if not trouves:
            continue
        ident = next(iter(trouves))
        fins = [r['fin'] for r in lei[ident]['rapports'] if r.get('fin')]
        recent = fins and (aujourd_hui - date.fromisoformat(max(fins)[:10])).days <= FRAICHEUR_JOURS
        if pays in lei[ident]['pays'] and recent:
            return ident, par
        return None, None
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
    # les intérêts payés : ils disent si la dette lue est entière (dettes_ifrs)
    'interets': ['ifrs-full:InterestExpense', 'ifrs-full:AdjustmentsForInterestExpense', 'ifrs-full:InterestPaidClassifiedAsOperatingActivities',
                 'ifrs-full:InterestPaidClassifiedAsFinancingActivities', 'ifrs-full:FinanceCosts', 'ifrs-full:AdjustmentsForFinanceCosts'],
    'frais_financiers': ['ifrs-full:FinanceCosts', 'ifrs-full:AdjustmentsForFinanceCosts'],
    'dividendes': ['ifrs-full:DividendsPaidToEquityHoldersOfParentClassifiedAsFinancingActivities', 'ifrs-full:DividendsPaidClassifiedAsFinancingActivities'],
    'actions': ['ifrs-full:AdjustedWeightedAverageShares', 'ifrs-full:WeightedAverageShares'],
    # le bénéfice par action et le bénéfice qui lui sert de base, toujours balisés au compte de résultat : ils donnent le
    # nombre moyen d'actions quand le rapport ne le balise pas (la plupart des rapports européens)
    'bpa': ['ifrs-full:BasicEarningsLossPerShare'],
    'net_parent': ['ifrs-full:ProfitLossAttributableToOwnersOfParent'],
}
INSTANT = {
    'capitaux_propres': ['ifrs-full:EquityAttributableToOwnersOfParent', 'ifrs-full:Equity'],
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
    # sans total des dettes ni total du bilan : dettes courantes + non courantes (bilans britanniques « actif net »,
    # 12/12/2026) ; ce sont des totaux du bilan publié, rien n'est estimé
    'passif_nct': ['ifrs-full:NoncurrentLiabilities'],
    'actif_total': ['ifrs-full:Assets'],
    'capitaux_totaux': ['ifrs-full:Equity'],
    'passif_total': ['ifrs-full:EquityAndLiabilities'],
    'placements': ['ifrs-full:ShorttermDepositsNotClassifiedAsCashEquivalents'],
    # méthodes publiées (Altman, Greenblatt) : résultats non distribués, immobilisations corporelles (essai 111)
    'reserves': ['ifrs-full:RetainedEarnings'],
    'immobilisations': ['ifrs-full:PropertyPlantAndEquipment'],
}
CONCEPTS = {c for liste in list(DUREE.values()) + list(INSTANT.values()) for c in liste}
# Pour prouver un nombre d'actions là où il manque (completer_actions) : lu à part, sous la clé « _bpa », pour que rien d'autre ne change.
BPA = {'dilue': 'ifrs-full:DilutedEarningsLossPerShare', 'les_deux': 'ifrs-full:BasicAndDilutedEarningsLossPerShare',
       'base': 'ifrs-full:BasicEarningsLossPerShare',
       'dilue_poursuivies': 'ifrs-full:DilutedEarningsLossPerShareFromContinuingOperations',
       'base_poursuivies': 'ifrs-full:BasicEarningsLossPerShareFromContinuingOperations'}
# Le bénéfice des seuls porteurs d'actions ordinaires, balisé par la norme ou par la société (OMV, SSE, Lloyds)
ORDINAIRE = 'ifrs-full:ProfitLossAttributableToOrdinaryEquityHoldersOfParentEntity'
ORDINAIRE_MAISON = re.compile(r'(?!ifrs-full:)[^:]+:(?!.*Comprehensive)(Profit(Loss)?(Thereof)?AttributableTo(Ordinary(Equity)?(Share)?[Hh]olders)(OfTheParent(Entity|Company)?)?'
                              r'|Profit\w*AttributableTo\w*(ExcludingHybridCapitalOwners|ExclHybridCapital))$')
# D'autres porteurs de capitaux propres que les actionnaires ordinaires : titres perpétuels et hybrides, AT1, actions de préférence
HYBRIDES = re.compile(r'OtherEquity(Instrument|Interest|Holder|Owner)|Perpetual|Hybrid(?!Software)|Preference(Share|Equity|Dividend)|PreferredShare|AdditionalTier1|AT1(?![a-z])|At1Securities', re.I)
# trop généraux pour défaire un chiffre déjà en ligne : trois concepts de la norme qui servent souvent de ligne fourre-tout, et des placements détenus à l'actif
HYBRIDES_VAGUES = re.compile(r'^ifrs-full:(OtherEquityInterest|ProceedsFromIssuingOtherEquityInstruments|PaymentsOfOtherEquityInstruments)$'
                             r'|FairValue|Investment|SharesParticipations|AndPaymentsOf', re.I)
DETTE = re.compile(r'Liabilit|Borrowing')
BPA_ABANDON = ('ifrs-full:BasicEarningsLossPerShareFromDiscontinuedOperations', 'ifrs-full:DilutedEarningsLossPerShareFromDiscontinuedOperations')
BPA_AUTRES = {'abandon': 'ifrs-full:ProfitLossFromDiscontinuedOperations', 'poursuivies': 'ifrs-full:ProfitLossFromContinuingOperations',
              'total': 'ifrs-full:ProfitLoss'}
CONCEPTS_BPA = set(BPA.values()) | set(BPA_AUTRES.values()) | set(BPA_ABANDON)
MINORITAIRES = {'ifrs-full:NoncontrollingInterests', 'ifrs-full:ProfitLossAttributableToNoncontrollingInterests'}


def jour(x):
    return datetime.fromisoformat(x.replace('Z', '')).date()


# Le cache des rapports (gardé d'un passage à l'autre par le robot) :
# - « esefb-… .json.gz » (12/12/2026) : le rapport entier, réduit à ses faits numériques sans dimension (concept, période,
#   unité, valeur), ce que le lecteur peut lire ; il ne dépend pas de la liste des concepts : une nouvelle correspondance
#   ne demande pas de tout relire ;
# - « esef4-… .json » : les rapports lus avant, réduits aux concepts de l'époque ; relus tant que leur forme complète
#   n'est pas en cache (sans les concepts ajoutés depuis), et remplacés peu à peu, dans le temps qui reste à chaque passage.
PREFIXE_BRUT, PREFIXE_ANCIEN = 'esefb-', 'esef4-'


def chemins_cache(url_json):
    nom = re.sub(r'[^A-Za-z0-9]+', '_', url_json)[-120:]
    return os.path.join(CACHE, PREFIXE_BRUT + nom + '.json.gz'), os.path.join(CACHE, PREFIXE_ANCIEN + nom + '.json')


def resume_du_rapport(brut):
    """Les faits numériques sans dimension d'un rapport xBRL-JSON, dans l'ordre du fichier : [[concept, période, unité, valeur]]."""
    try:
        d = json.loads(brut) if brut else {}
    except ValueError:
        d = {}
    resume = []
    for f in (d.get('facts') or {}).values():
        dims = f.get('dimensions') or {}
        if set(dims) - {'concept', 'entity', 'period', 'unit', 'language'}:
            continue  # une grandeur détaillée par segment, pays… ne sert pas
        try:
            float(f.get('value'))
        except (TypeError, ValueError):
            continue
        ligne = [dims.get('concept'), dims.get('period', ''), dims.get('unit') or '', f.get('value')]
        if '/' in ligne[2] and f.get('decimals') is not None:  # un montant par action : sa précision annoncée
            ligne.append(f['decimals'])
        resume.append(ligne)
    return resume


def decimales(valeur, annoncees=None):
    """Le nombre de décimales sûres d'un montant : celles de son écriture (« 2 » n'en a aucune, « 2.00 » deux), jamais de la valeur convertie ;
    moins encore si la balise en annonce moins."""
    try:
        ecrites = max(-Decimal(str(valeur)).as_tuple().exponent, 0)
        return min(ecrites, int(annoncees)) if annoncees not in (None, 'INF') else ecrites
    except (ArithmeticError, ValueError, TypeError):
        return None


def faits_du_resume(resume):
    """Les grandeurs utiles au lecteur (CONCEPTS) : {concept: {période: valeur}}, et la devise des montants."""
    faits, unites, autres, minoritaires, par_action, monnaies_bpa, decimales_bpa = {}, {}, {}, {}, {}, {}, {}
    hybrides = nommes = False
    for c, periode, u, valeur, *annoncees in resume:
        if c in MINORITAIRES and u.startswith('iso4217:'):
            minoritaires.setdefault(c, {})[periode] = float(valeur)
        if u.startswith('iso4217:') and (plus := complements.garder(c)):
            autres.setdefault(plus, {})[periode] = float(valeur)
        nom = (c or '').split(':')[-1]
        if not (c or '').startswith('hybridsoftware') and HYBRIDES.search(nom) and not DETTE.search(nom) and float(valeur):
            hybrides = True
            nommes = nommes or not HYBRIDES_VAGUES.search(c)
        if u.startswith('iso4217:') and '/' in periode and c and (c.startswith(ORDINAIRE) or ORDINAIRE_MAISON.match(c)):
            cle = 'ordinaire_dilue' if c.endswith('IncludingDilutiveEffects') else 'ordinaire'
            par_action.setdefault(cle, {}).setdefault(periode, float(valeur))
        if c in CONCEPTS_BPA and '/' in periode:
            par_action.setdefault(c, {})[periode] = float(valeur)
            monnaies_bpa.setdefault(c, {})[periode] = u[8:11]
            decimales_bpa.setdefault(c, {})[periode] = decimales(valeur, *annoncees)
        cle = c if c in CONCEPTS else dettes_ifrs.garder(c) if '/' not in periode and u.startswith('iso4217:') else None
        if cle is None:
            continue
        faits.setdefault(cle, {})[periode] = float(valeur)
        if u.startswith('iso4217:') and '/' not in u:
            unites[u[8:]] = unites.get(u[8:], 0) + 1
    if unites:
        faits['_devise'] = max(unites, key=unites.get)  # la devise des montants du rapport
    faits['_minoritaires'] = minoritaires  # vide : le rapport entier a été lu et n'en publie aucun
    faits['_bpa'] = (par_action, monnaies_bpa, decimales_bpa)
    faits['_hybrides'] = 'nommes' if nommes else hybrides
    if autres:
        faits['_complements'] = autres  # sous une clé à part : ni la date d'exercice ni les règles d'avant ne les voient
    return faits


def extraire(url_json, lire_si_absent=True):
    """Les faits du rapport ({concept: {période: valeur}}), ou None s'il n'a pas pu être lu (ni en cache, ni en ligne)."""
    chemin_brut, chemin_ancien = chemins_cache(url_json)
    if os.path.exists(chemin_brut):
        with gzip.open(chemin_brut, 'rt') as f:
            return faits_du_resume(json.load(f))
    if not lire_si_absent:
        if os.path.exists(chemin_ancien):
            with open(chemin_ancien) as f:
                ancien = json.load(f)
            # l'ancien lecteur gardait {} pour une réponse vide (404) ou illisible : ce n'est pas un rapport lu
            return ancien if any(not k.startswith('_') for k in ancien) else None
        return None
    try:
        # un nom de fichier peut contenir une espace : l'adresse est encodée
        brut = telecharger(SITE + urllib.parse.quote(url_json, safe='/:%'))
    except Exception as e:  # noqa: BLE001 — réseau, adresse invalide, refus : ce rapport seul est passé
        # un rapport injoignable ne bloque pas les autres : il sera relu au prochain passage, rien n'est mis en cache
        print(f'rapport injoignable, passé : {url_json[-60:]} ({e})', flush=True)
        return None
    TELECHARGES[0] += 1
    if TELECHARGES[0] % 50 == 0:
        print(f'{TELECHARGES[0]} rapports lus ({time.strftime("%H:%M:%S")})', flush=True)
    time.sleep(0.3)
    resume = resume_du_rapport(brut)
    if not resume:
        # une réponse vide (404), une page qui n'est pas du xBRL-JSON, un rapport sans aucun fait : non lu, et rien n'est
        # mis en cache (le cache est gardé d'un passage à l'autre : il serait pris pour un rapport lu, à jamais)
        print(f'rapport vide ou illisible, passé : {url_json[-60:]}', flush=True)
        return None
    provisoire = f'{chemin_brut}.{os.getpid()}.{time.monotonic_ns()}'
    os.makedirs(CACHE, exist_ok=True)
    with gzip.open(provisoire, 'wt') as f:
        json.dump(resume, f)
    os.replace(provisoire, chemin_brut)
    return faits_du_resume(resume)


def redresser_signes(g):
    """Un total des dettes négatif n'existe pas. Quand le rapport écrit tout le passif au signe contraire, ce que prouve l'égalité « total de l'actif −
    capitaux propres totaux = dettes » (Berkeley 2022, IDS 2022, Coats 2021, Pricer 2022), le signe est remis ; sinon le passif reste vide. Si la part du
    groupe est elle aussi à l'envers, les réserves ne sont pas sûres : elles sont écartées. Rend True quand le signe a été remis : les emprunts du même
    bilan sont à remettre aussi."""
    dettes = g.get('dettes_totales')
    if dettes is None or dettes >= 0:
        return
    actif, capitaux = g.get('actif_total'), g.get('capitaux_totaux')
    prouve = actif and capitaux is not None and abs(actif - capitaux + dettes) <= 0.001 * abs(actif)
    for cle in ('dettes_totales', 'passif_ct', 'passif_nct', 'loyers', 'loyers_lt', 'loyers_ct'):  # les loyers sont du passif
        x = g.pop(cle, None)
        if prouve and x is not None:
            g[cle] = abs(x)
    cp = g.get('capitaux_propres')
    if cp is not None and cp < 0 and capitaux is not None and capitaux > 0:
        g.pop('reserves', None)
        if prouve and abs(capitaux + cp) <= 0.25 * capitaux:
            g['capitaux_propres'] = -cp
        else:
            g.pop('capitaux_propres')
    return bool(prouve)


def total_des_dettes(n):
    """Le total des dettes : publié ; sinon total du bilan moins capitaux propres ; sinon dettes courantes et non courantes.

    Un « total des dettes » égal au total du bilan alors qu'il y a des capitaux propres est la ligne « total passif », capitaux propres compris, mal
    étiquetée (Andritz, Lagardère, Juventus, NRJ) : il est refusé (30/12/2026). « passif_total » ne sert qu'à le reconnaître."""
    v = n.get
    dettes, actif, capitaux = v('dettes_totales'), v('actif_total'), v('capitaux_totaux')
    bilan = actif if actif is not None else v('passif_total')
    if dettes is not None and bilan and capitaux and abs(dettes - bilan) <= 0.001 * abs(bilan) and abs(capitaux) > 0.005 * abs(bilan):
        dettes = None
    if dettes is None and actif is not None and capitaux is not None:
        dettes = actif - capitaux
    if dettes is None and v('passif_ct') is not None and v('passif_nct') is not None:
        dettes = v('passif_ct') + v('passif_nct')
    return dettes if dettes is None or dettes >= 0 else None


def un_an_avant(fin):
    return date(fin.year - 1, 2, 28) if (fin.month, fin.day) == (2, 29) else fin.replace(year=fin.year - 1)


def de_l_exercice(periode, fin_excl):
    """La période est une durée d'environ un an qui finit à cette date."""
    if '/' not in periode:
        return False
    debut, fin_p = periode.split('/')
    return abs((jour(fin_p) - fin_excl).days) <= 3 and 350 <= (jour(fin_p) - jour(debut)).days <= 380


def grandeurs(faits, fin, completer=False):
    """Les grandeurs de l'exercice clos le `fin` et de l'exercice précédent, d'après un même rapport. completer : avec les règles de complements.py."""
    res = {'N': {}, 'N-1': {}}
    for rang, d in (('N', fin), ('N-1', un_an_avant(fin))):
        fin_excl = d + timedelta(days=1)
        for g, concepts in DUREE.items():
            for c in concepts:
                for periode, v in faits.get(c, {}).items():
                    if de_l_exercice(periode, fin_excl):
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
        # un zéro balisé pour la part du groupe alors que le total ne l'est pas et qu'aucun minoritaire n'est publié (Beazley 2024) : c'est le total
        r = res[rang]
        if r.get('capitaux_propres') == 0 and r.get('capitaux_totaux') and '_minoritaires' in faits and not any(
                v and (de_l_exercice(p, fin_excl) if '/' in p else abs((jour(p) - fin_excl).days) <= 3)
                for periodes in faits['_minoritaires'].values() for p, v in periodes.items()):
            r['capitaux_propres'] = r['capitaux_totaux']
        a_l_envers = redresser_signes(res[rang])
        if completer and res[rang]:
            autres = {}
            for c, periodes in faits.get('_complements', {}).items():
                for periode, v in periodes.items():
                    if de_l_exercice(periode, fin_excl) if '/' in periode else abs((jour(periode) - fin_excl).days) <= 3:
                        autres.setdefault(c, v)
            complements.completer(res[rang], autres)
        # la dette : lue à part, sur toutes ses étiquettes à la fois ; absente du résultat quand elle est inconnue
        valeurs = {}
        for c, periodes in faits.items():
            if c in dettes_ifrs.CONCEPTS or c.startswith(('maison:', 'aclasser:')):
                for periode, v in periodes.items():
                    if '/' not in periode and abs((jour(periode) - fin_excl).days) <= 3:
                        valeurs.setdefault(c, v)
        if a_l_envers:  # les lignes d'emprunts du même bilan sont écrites de la même façon
            valeurs = {c: abs(v) for c, v in valeurs.items()}
        dette = dettes_ifrs.lire(valeurs, res[rang], total_des_dettes(res[rang])) if res[rang] else None
        if dette is not None:
            res[rang]['dette'] = dette
    for rang, d in (('N', fin), ('N-1', un_an_avant(fin))):
        if res[rang] and '_bpa' in faits:
            res[rang]['_bpa'] = par_action_de(faits, d + timedelta(days=1))
            b = res[rang]['_bpa']
            if res[rang].get('actions') in b.get('faux_nombres', ()):  # la balise du nombre porte un montant par action : l'autre, sinon rien
                del res[rang]['actions']
                if autre := next((b[k] for k in ('moy_dilue', 'moy_base') if k in b), None):
                    res[rang]['actions'] = autre
    for r in res.values():
        if 'actions' not in r and (n := actions_du_benefice(r)):
            r['actions'], r['actions_estime'] = n, 1
    return res


def lu_moyen(periodes, fin_excl):
    return next((v for p, v in periodes.items() if de_l_exercice(p, fin_excl)), None)


def echanger_les_balises(res):
    """Des balises posées l'une pour l'autre : un nombre moyen d'actions écrit comme bénéfice par action, ou l'inverse, au chiffre près. Altareit 2022 balise
    1 748 412 actions en bénéfice dilué par action et 42,57 € par action en nombre moyen : divisé par 1 748 412, le bénéfice donnait « 42,57 actions ».
    Ni l'un ni l'autre n'est ce que sa balise annonce : écartés de ce qui prouve un nombre. Modifie res."""
    moyens = [res[k] for k in ('moy_dilue', 'moy_base') if k in res]
    par_action = [res[k] for k in BPA if k in res]
    for k in BPA:  # un bénéfice de 10 000 et plus par action, égal à un nombre moyen balisé : c'est ce nombre
        if k in res and abs(res[k]) >= 1e4 and res[k] in moyens:
            del res[k], res['decimales'][k]
    for k in ('moy_dilue', 'moy_base'):  # moins de 10 000 actions, égales à un bénéfice par action balisé : c'est ce montant
        if k in res and abs(res[k]) < 1e4 and res[k] in par_action:
            res['faux_nombres'] = res.get('faux_nombres', []) + [res.pop(k)]


def par_action_de(faits, fin_excl):
    """Ce qu'il faut pour prouver un nombre d'actions sur l'exercice : les bénéfices par action écrits dans la monnaie des comptes, et si des
    minoritaires existent (le rapport entier doit avoir été lu : « _minoritaires »)."""
    par_action, monnaies, *ecritures = faits['_bpa']

    def lu(concept):
        return next(((v, monnaies[concept][p]) for p, v in par_action.get(concept, {}).items() if de_l_exercice(p, fin_excl)), (None, None))

    res = {'decimales': {}}
    for k, concept in BPA.items():
        v, monnaie = lu(concept)
        if v is not None and monnaie == faits.get('_devise'):
            res[k] = v
            res['decimales'][k] = next((d for p, d in (ecritures[0] if ecritures else {}).get(concept, {}).items() if de_l_exercice(p, fin_excl)), None)
    for k, concept in BPA_AUTRES.items():
        if (v := lu(concept)[0]) is not None:
            res[k] = v

    # le bénéfice par action des seules activités poursuivies vaut pour le total quand le rapport montre qu'aucune activité n'a été abandonnée
    abandon = res.get('abandon') or any(lu(c)[0] for c in BPA_ABANDON)
    egal = res.get('total') and res.get('poursuivies') is not None and abs(res['poursuivies'] / res['total'] - 1) < 0.001
    res['sans_abandon'] = not abandon and bool(egal or res.get('abandon') == 0)
    res['abandon_non_nul'] = bool(abandon or res.get('total') and res.get('poursuivies') is not None and not egal)

    def au_jour(periodes):
        return next((v for p, v in periodes.items() if (de_l_exercice(p, fin_excl) if '/' in p else abs((jour(p) - fin_excl).days) <= 3)), None)

    if '_minoritaires' in faits:
        total, part = (au_jour(faits.get(c, {})) for c in ('ifrs-full:Equity', 'ifrs-full:EquityAttributableToOwnersOfParent'))
        res['sans_minoritaires'] = not any(au_jour(p) for p in faits['_minoritaires'].values()) and not (
            total and part and abs(total - part) > 0.005 * abs(part))
        # des minoritaires dont le bénéfice est écrit : la part du groupe est le total moins le leur (en proportion : l'échelle peut avoir été corrigée)
        leur = au_jour(faits['_minoritaires'].get('ifrs-full:ProfitLossAttributableToNoncontrollingInterests', {}))
        base = au_jour(faits.get('ifrs-full:ProfitLossAttributableToOwnersOfParent', {}))
        base = res.get('total') if base is None else base
        # total et part du groupe à plus de 2 % l'un de l'autre : le bénéfice par action peut porter sur l'un ou sur l'autre
        res['deux_numerateurs'] = bool(leur and (not base or abs(leur / base) > 0.02))
        if leur and res.get('total'):
            res['part_du_total'] = 1 - leur / res['total']
    res['devise'] = faits.get('_devise')
    for k, concept in (('moy_dilue', 'ifrs-full:AdjustedWeightedAverageShares'), ('moy_base', 'ifrs-full:WeightedAverageShares')):
        if (v := lu_moyen(faits.get(concept, {}), fin_excl)) is not None:
            res[k] = v
    echanger_les_balises(res)
    res['hybrides'] = bool(faits.get('_hybrides'))
    res['hybrides_nommes'] = faits.get('_hybrides') == 'nommes'
    # la part des actionnaires ordinaires, en proportion du bénéfice lu comme « net » (l'échelle du rapport peut être corrigée ensuite)
    net = au_jour(faits.get('ifrs-full:ProfitLossAttributableToOwnersOfParent', {}))
    net = res.get('total') if net is None else net
    for k in ('ordinaire', 'ordinaire_dilue'):
        if net and (v := au_jour(par_action.get(k, {}))) is not None:
            res[k] = v / net
    return res


CODES = [('roic', -1, 3), ('roe', -1, 3), ('marge', -1, 1), ('marge_brute', -1, 1), ('marge_ebitda', -1, 1),
         ('marge_fcf', -1, 1), ('croissance', -0.9, 3), ('dette', 0, 50), ('liquidite', 0, 50),
         ('dilution', -0.5, 0.5), ('distribution', 0, 3)]


def ratios(n, p):
    v = n.get
    ca, net, expl, cp = v('ca'), v('net'), v('exploitation'), v('capitaux_propres')
    brut = v('brut') if v('brut') is not None else (ca - abs(v('cout_ventes')) if ca and v('cout_ventes') is not None else None)
    dette = v('dette')['totale'] if v('dette') else None
    loyers = v('loyers') if v('loyers') is not None else (v('loyers_lt') or 0) + (v('loyers_ct') or 0)
    if v('dette') and v('dette')['loyers_compris']:
        loyers = 0  # déjà dans la dette lue
    taux = abs(v('impot')) / v('avant_impot') if v('impot') is not None and v('avant_impot') else None
    taux = min(max(taux, 0), 0.5) if taux is not None else 0.25
    # sans les loyers, comme pour les sociétés américaines ; capitaux propres ou dette non lus : pas de ROIC (rien n'est deviné)
    capital = cp + dette - (v('tresorerie') or 0) if cp is not None and dette is not None else 0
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
        'dette': (dette + loyers) / cp if cp and cp > 0 and dette is not None else None,
        'liquidite': v('actif_ct') / v('passif_ct') if v('actif_ct') and v('passif_ct') else None,
        'dilution': v('actions') / p['actions'] - 1 if v('actions') and p.get('actions') else None,
        'distribution': abs(v('dividendes')) / net if v('dividendes') is not None and net and net > 0 else None,
    }
    return [dans_ses_bornes(c, r[c], lo, hi) for c, lo, hi in CODES]


def bilan_ifrs(n):
    """La couverture du fonds de roulement et les montants du bilan (voir comptes_communs)."""
    v = n.get
    goodwill, inc = v('goodwill'), v('incorporels')
    if goodwill is None and inc is None and v('incorporels_et_ecart') is not None:
        goodwill = v('incorporels_et_ecart')
    dettes, dette = total_des_dettes(n), v('dette') or {}
    treso = v('tresorerie') + (v('placements') or 0) if v('tresorerie') is not None else None
    couverture, montants = bilan(v('capitaux_propres'), goodwill, inc, v('actif_ct'), v('passif_ct'), dettes, treso, dette.get('totale'), dette.get('lt'), v('actions'))
    return couverture if dette.get('lt') is not None else None, montants  # « pas de dette à long terme » ne se dit que si on l'a lu


def grand_ifrs(n):
    """Les grandeurs des méthodes publiées (voir comptes_communs.methodes) d'après un exercice IFRS."""
    v = n.get
    if not n:
        return None
    ca = v('ca')
    brut = v('brut') if v('brut') is not None else (ca - abs(v('cout_ventes')) if ca and v('cout_ventes') is not None else None)
    dette = v('dette') or {}
    dette_lt, dette_ct = dette.get('lt'), dette.get('ct')
    treso = v('tresorerie') + (v('placements') or 0) if v('tresorerie') is not None else None
    return {'actif': v('actif_total'), 'net': v('net'), 'cfo': v('flux_exploitation'), 'ca': ca, 'brut': brut, 'dette_lt': dette_lt,
            'actif_ct': v('actif_ct'), 'passif_ct': v('passif_ct'), 'actions': v('actions'), 'actions_estime': v('actions_estime'), 'reserves': v('reserves'),
            # dette inconnue : pas de rentabilité de Greenblatt non plus, ses emprunts à court terme compteraient pour zéro (comme aux États-Unis)
            'ebit': v('exploitation'), 'immo': v('immobilisations') if dette else None, 'treso': treso, 'dette_ct': dette_ct}


def annee(fin):
    """L'année d'un exercice : clos dans les premiers jours de janvier (52 ou 53 semaines), c'est l'année finie. Sans cela, deux exercices
    clos les 1er janvier et 31 décembre 2023 se confondaient (Ahold Delhaize, Gildan)."""
    return (date.fromisoformat(fin) - timedelta(days=15)).year


def lignes_societe(lus):
    """lus : [(fin, grandeurs)] du plus ancien au plus récent. Une ligne par exercice qui a un chiffre d'affaires ou un bénéfice."""
    def point(g):
        fcf = None
        if g.get('flux_exploitation') is not None and (g.get('invest_corporels') is not None or g.get('invest_incorporels') is not None):
            fcf = g['flux_exploitation'] - abs(g.get('invest_corporels') or 0) - abs(g.get('invest_incorporels') or 0)
        return {'ca': g.get('ca'), 'net': g.get('net'), 'fcf': fcf}
    # l'historique : chaque rapport donne son exercice, et le précédent quand il manque
    serie = {annee(fin): point(g['N']) for fin, g in lus}
    for fin, g in lus:
        serie.setdefault(annee(fin) - 1, point(g['N-1']))
    # les grandeurs des méthodes, par année : le rapport de l'année, sinon l'exercice précédent du rapport suivant
    grand = {annee(fin): grand_ifrs(g['N']) for fin, g in lus}
    for fin, g in lus:
        if grand.get(annee(fin) - 1) is None:
            grand[annee(fin) - 1] = grand_ifrs(g['N-1'])
    lignes = []
    for fin, g in lus:
        if 'ca' not in g['N'] and 'net' not in g['N']:
            continue
        couverture, montants = bilan_ifrs(g['N'])
        an = annee(fin)
        lignes.append([fin] + ratios(g['N'], g['N-1']) + [couverture] + historique(serie, an) + montants
                      + methodes(grand.get(an), grand.get(an - 1), grand.get(an - 2))
                      + resultats(serie[an]['ca'], serie[an]['fcf']))
    return lignes


TOLERANCE_PUBLICATION = 0.02  # au-delà de 2 % de sociétés en moins qu'au fichier publié, rien n'est publié


class ColonnesIncompatibles(Exception):
    """Une entrée publiée à garder ne peut pas être relue colonne par colonne : la publier décalerait ses chiffres."""


def dans_l_ordre(entree, colonnes_avant, colonnes):
    """L'entrée publiée, ses lignes remises dans l'ordre des colonnes actuelles, par nom de colonne ; une colonne ajoutée
    depuis reste vide (une case vide n'est jamais un chiffre faux). ColonnesIncompatibles seulement si l'entrée ne se lit
    pas colonne par colonne : une ligne qui n'a pas autant de cases que de colonnes, ou pas de colonne « fin_exercice »."""
    if 'fin_exercice' not in colonnes_avant or any(len(ligne) != len(colonnes_avant) for ligne in entree['exercices']):
        raise ColonnesIncompatibles(f'lignes publiées illisibles colonne par colonne ({len(colonnes_avant)} colonnes publiées)')
    if colonnes_avant == colonnes:
        return entree
    rang = [colonnes_avant.index(c) if c in colonnes_avant else None for c in colonnes]
    return dict(entree, exercices=[[None if i is None else ligne[i] for i in rang] for ligne in entree['exercices']])


def fins_des_periodes(faits):
    """{fin de période (date) : (nombre de faits, dont d'environ un an)} ; durées et dates de bilan (fins exclues dans
    les rapports : le jour d'avant)."""
    fins = {}
    for c, periodes in faits.items():
        if c.startswith('_'):
            continue
        for periode in periodes:
            debut, _, fin_p = periode.rpartition('/')
            f = jour(fin_p) - timedelta(days=1)
            n, annuels = fins.get(f, (0, 0))
            fins[f] = (n + 1, annuels + (1 if debut and 350 <= (jour(fin_p) - jour(debut)).days <= 380 else 0))
    return fins


def a_la_date(fins, jour_liste):
    return [f for f in fins if abs((f - jour_liste).days) <= 3]


def fin_exercice(faits, fin_liste):
    """La fin de l'exercice d'un rapport. filings.xbrl.org date parfois un rapport du jour de sa publication (Unilever :
    rapport 2025 classé au 12/02/2026). La date de la liste n'est changée que si **aucune** période du rapport (durée ou
    date de bilan) ne finit à cette date, à 3 jours près : un rapport semestriel ou de transition garde la sienne. Elle
    devient alors la dernière fin des périodes d'environ un an qui portent au moins la moitié des faits annuels de la fin
    la plus fournie, si elle tombe dans l'année qui précède la date de la liste."""
    fins = fins_des_periodes(faits)
    liste = date.fromisoformat(fin_liste[:10])
    annuelles = {f: annuels for f, (_, annuels) in fins.items() if annuels}
    if a_la_date(fins, liste) or not annuelles:
        return fin_liste
    plus = max(annuelles.values())
    trouvee = max(f for f, n in annuelles.items() if 2 * n >= plus)
    if not 0 < (liste - trouvee).days <= 366:
        return fin_liste
    return trouvee.isoformat()


def est_intermediaire(faits, fin_liste):
    """Un rapport intermédiaire (semestre, trimestre, exercice de transition) : des périodes finissent à sa date, mais
    aucune d'environ un an. Ce n'est pas un rapport annuel : il ne donne pas de ligne, et ce n'est pas une anomalie."""
    fins = fins_des_periodes(faits)
    proches = a_la_date(fins, date.fromisoformat(fin_liste[:10]))
    return bool(proches) and not any(fins[f][1] for f in proches)


def mois_clos(fin):
    return (date.fromisoformat(fin[:10]) - timedelta(days=15)).month


def mois_de_cloture(fins):
    """Le mois où une société clôt ses comptes, d'après les dates de ses rapports : le plus fréquent, décembre s'il y a doute. Certaines déposent aussi leurs semestres ou
    leurs trimestres, parfois avec les douze derniers mois dedans : ils passeraient pour des exercices (DFDS)."""
    vus = Counter(mois_clos(f) for f in {f[:10] for f in fins})
    plus = max(vus.values(), default=0)
    return 12 if not vus or vus.get(12, 0) == plus else max(m for m, n in vus.items() if n == plus)


def trop_proches(fins):
    """Deux clôtures à moins de onze mois : l'une des deux n'est pas celle d'un exercice."""
    d = [date.fromisoformat(f[:10]) for f in sorted(f for f in fins if isinstance(f, str) and re.match(r'\d{4}-\d\d-\d\d', f))]
    return any((b - a).days < 330 for a, b in zip(d, d[1:]))


def fusionner(colonnes, avant, apres):
    """Les lignes des règles d'avant, leurs cases vides remplies par les règles avec compléments (même fin d'exercice) : aucun chiffre déjà lu n'est changé,
    sauf l'actif courant quand la liquidité vient des compléments : la colonne est alors le montant que ce ratio compte (Tele2 2025 : 7 512, pas 6 395)."""
    par_fin = {l[0]: l for l in apres}
    lignes = []
    for l in avant:
        c = par_fin.get(l[0])
        ligne = [x if x is not None or c is None else c[i] for i, x in enumerate(l)]
        if c is not None and 'liquidite' in colonnes and 'actif_ct_m' in colonnes:
            liquidite, actif = colonnes.index('liquidite'), colonnes.index('actif_ct_m')
            if l[liquidite] is None and c[liquidite] is not None and c[actif] is not None:
                ligne[actif] = c[actif]
        lignes.append(ligne)
    return sorted(lignes + [l for f, l in par_fin.items() if f not in {x[0] for x in avant}], key=lambda l: l[0])


def fin_precedente(faits, fin):
    """La date de clôture de l'exercice d'avant, telle que le rapport l'écrit pour son compte de résultat ; None s'il n'en porte pas."""
    fin_excl = un_an_avant(date.fromisoformat(fin[:10])) + timedelta(days=1)
    vues = Counter(jour(p.split('/')[1]) for c in DUREE['ca'] + DUREE['net'] + DUREE['brut'] for p in faits.get(c, {}) if de_l_exercice(p, fin_excl))
    return (vues.most_common(1)[0][0] - timedelta(days=1)).isoformat() if vues else None


def exercices_d_avant(colonnes, lignes, lus, precedentes, toutes_les_fins, gardees=GARDEES):
    """Un rapport redonne l'exercice d'avant : il fait une ligne quand aucune n'existe pour cette année-là (le premier rapport publié, une année sautée).
    Jamais à moins de onze mois d'une ligne ou d'un rapport (changement de clôture), jamais d'un rapport dont les deux exercices ne sont pas à la même échelle,
    jamais plus de `gardees` lignes en tout. lus : [(fin, grandeurs)] vérifiés ; precedentes : {fin du rapport: fin de l'exercice d'avant}."""
    ecart = lambda a, b: abs((date.fromisoformat(a[:10]) - date.fromisoformat(b[:10])).days)
    ajouts = []
    for fin, g in reversed(lus):
        avant, p = precedentes.get(fin), g['N-1']
        if not avant or ('ca' not in p and 'net' not in p) or echelle(p, g['N']) != 1:
            continue
        if any(annee(avant) == annee(x) for x in [l[0] for l in lignes]) or any(ecart(avant, x) < 330 for x in [l[0] for l in lignes] + toutes_les_fins + [a[0] for a in ajouts]):
            continue
        ajouts.append((avant, {'N': p, 'N-1': {}}))
    if not ajouts:
        return lignes
    complete = ecarter(colonnes, lignes_societe(sorted(lus + ajouts, key=lambda x: x[0])))
    nouvelles = [l for l in complete if l[0] in {a[0] for a in ajouts}]
    place = max(gardees - len(lignes), 0)
    return sorted(lignes + (sorted(nouvelles, key=lambda l: l[0])[-place:] if place else []), key=lambda l: l[0])


def ecarter_actions_douteuses(colonnes, lignes, avant):
    """Un nombre d'actions ajouté (exercice d'avant, case remplie) à plus d'une fois et demie ou moins des deux tiers de celui de l'exercice déjà lu le plus proche reste vide, avec
    la dilution et le score qui s'en servent : division ou augmentation de capital, ou calcul par le bénéfice par action faussé, rien ne le dit. avant : les lignes des seules règles d'avant."""
    if 'actions_m' not in colonnes:
        return lignes
    i = colonnes.index('actions_m')
    lies = [i] + [colonnes.index(c) for c in ('dilution', 'piotroski', 'piotroski_signaux', 'piotroski_sur', 'piotroski_mesures') if c in colonnes]
    anciennes = {l[0]: l for l in avant}
    reperes = {int(f[:4]): l[i] for f, l in anciennes.items() if l[i]}
    sortie = []
    for l in lignes:
        l, ancienne = list(l), anciennes.get(l[0])
        if l[i] and reperes and (ancienne is None or ancienne[i] is None):
            repere = reperes[min(reperes, key=lambda a: (abs(a - int(l[0][:4])), a))]
            if not 2 / 3 <= l[i] / repere <= 1.5:
                for j in lies:
                    if ancienne is None or ancienne[j] is None:
                        l[j] = None
        sortie.append(l)
    return sortie


def redit_autrement(avant, apres):
    """Deux rapports donnent, pour le même exercice, deux bénéfices par action qu'aucun arrondi n'explique (retraitement, regroupement d'actions)."""
    # « de base et dilué » (une seule balise) se compare à l'un ou à l'autre quand l'autre rapport les sépare (Allfunds 2021)
    for ka, kb in [(k, k) for k in BPA] + [('les_deux', 'dilue'), ('les_deux', 'base'), ('dilue', 'les_deux'), ('base', 'les_deux')]:
        a, b = avant.get(ka), apres.get(kb)
        if a is not None and b is not None:
            d = min(x for x in (avant.get('decimales', {}).get(ka), apres.get('decimales', {}).get(kb), 10) if x is not None)
            return abs(a - b) > 0.5 * 10 ** -d + 1e-9
    return False


def completer_actions(colonnes, lignes, lus, jugees=()):
    """Les cases « actions_m » encore vides d'exercices qui ont un bénéfice : remplies par un nombre prouvé (raccord.actions_prouvees), pris dans le rapport
    de l'exercice, sinon dans le comparatif du rapport suivant. Aucune case déjà remplie n'est touchée. Il faut en plus :
    - que l'appli n'en tire pas un PER faux (per_juste) ;
    - qu'il s'accorde, à moins d'une fois et demie, avec le nombre déjà lu de l'exercice le plus proche ; sans aucun nombre déjà lu, avec un autre nombre
      prouvé d'un autre exercice (à un rapport de trois au plus), et de proche en proche ;
    - sans aucun nombre déjà lu, rien n'est déduit d'une société dont un rapport écrit un bénéfice par action trop grand pour être sûr (5 en euro, livre,
      dollar ou franc suisse, 50 dans les autres monnaies) : des centimes écrits pour des unités diviseraient le nombre par cent, et rien ne le verrait
      (Chesnara, en pence, dont une année à 2,5 passait seule) ;
    - sans aucun nombre déjà lu, pas de nombre balisé sans bénéfice par action pour le vérifier, ni de nombre déduit sous 5 millions d'actions
      (Trustpilot, dont les centimes écrits pour des dollars donnaient 4 millions au lieu de 400), ni au-dessus de 50 milliards (Lenta, dont un bénéfice
      par action en milliers de roubles donnait 96 milliards au lieu de 97 millions) ;
    - même avec des nombres déjà lus, pas de nombre déduit sous 5 millions d'un bénéfice par action trop grand : ces nombres peuvent venir des mêmes pence
      (XP Power : 0,2 million au lieu de 20).
    La dilution et le score de Piotroski, vides faute de ce nombre, sont alors calculés comme ailleurs."""
    if 'actions_m' not in colonnes or 'net_m' not in colonnes:
        return lignes
    i, i_net = colonnes.index('actions_m'), colonnes.index('net_m')
    if any(quoi == 'actions' for _, quoi, _ in jugees):  # une échelle jugée à la main : rien de plus n'est déduit
        return lignes
    juges = {int(j[:4]) for j, quoi, _ in jugees if quoi == 'valeur:actions'}
    juges |= {annee(fin) for fin, g in lus if g['N'].get('_bpa', {}).get('actions_douteuses')}
    dits = {(annee(fin) - rang, rang): g[k]['_bpa'] for fin, g in lus for rang, k in enumerate(('N', 'N-1')) if '_bpa' in g[k]}
    redits = {an for an, rang in dits if rang == 0 and (an, 1) in dits and redit_autrement(dits[an, 0], dits[an, 1])}
    sources = {}  # (année, rang) -> (grandeurs, nombre, bénéfice par action, déduit) ; rang 0 : le rapport de l'exercice, 1 : le comparatif
    for fin, g in lus:
        for rang, k in enumerate(('N', 'N-1')):
            x = g[k]
            if trouve := actions_prouvees(x):
                sources[annee(fin) - rang, rang] = (x, *trouve)
    # un nombre à plus de dix fois de celui d'un rapport plus récent est refusé ; le même bénéfice par action recopié au rapport suivant ne prouve rien
    # (Energean : 0,0105 pour 1,05 aux rapports 2023 et 2024)
    retenues, refus = {}, False
    for (an, rang), s in sorted(sources.items(), key=lambda x: -sum(x[0])):
        # seul un nombre plausible en refuse un autre (Trustpilot : des centimes donnaient 4 millions au lieu de 400)
        if all(1 / 10 <= s[1] / t[1] <= 10 for (a, r), t in retenues.items() if a + r > an + rang and 5e6 <= t[1] <= 5e10):
            retenues[an, rang] = s
        else:
            refus = True
    sources, imprecises = retenues, {}
    if refus:  # après un tel refus, un bénéfice par action peu précis (-1,4) vaut s'il redonne à 2 % près le nombre précis d'un exercice voisin
        for fin, g in lus:
            for rang, k in enumerate(('N', 'N-1')):
                an = annee(fin) - rang
                if (an, rang) not in sources and (trouve := actions_prouvees(g[k], imprecis=True)):
                    # deux chiffres significatifs au moins : -0,09 pourrait être -0,094 (Outokumpu 2024)
                    if len(f'{abs(trouve[1]):.10g}'.replace('.', '').strip('0')) >= 2 and any(
                            abs(a - an) == 1 and abs(trouve[0] / t[1] - 1) <= 0.02 for (a, _), t in sources.items()):
                        imprecises[an, rang] = (g[k], *trouve)
        sources.update(imprecises)
    anciens = {int(l[0][:4]): l[i] for l in lignes if l[i]}
    reperes, lignes, ajoutes = dict(anciens), [list(l) for l in lignes], {}
    proche = lambda a, b: 2 / 3 <= a / b <= 1.5
    balises = [(annee(fin) - rang, g[k]['actions'] / 1e6) for fin, g in lus for rang, k in enumerate(('N', 'N-1'))
               if g[k].get('actions') and not g[k].get('actions_estime')]

    def temoin(an, m):
        """Un nombre balisé, ou déjà publié, de l'exercice ou d'un voisin, à 10 % près."""
        return any(abs(a - an) <= 1 and abs(m / x - 1) <= 0.1 for a, x in [*balises, *anciens.items()])

    centimes = any(abs(x['_bpa'].get(c, 0)) >= (5 if x['_bpa'].get('devise') in ('EUR', 'GBP', 'USD', 'CHF') else 50)
                   for _, g in lus for x in g.values() if '_bpa' in x for c in BPA)
    for l in sorted(lignes, key=lambda l: l[0], reverse=True):
        an = annee(l[0])
        if l[i] is not None or l[i_net] is None or an in juges:
            continue
        # « le nombre du dernier rapport qui le donne » : le rapport suivant redit-il l'exercice avec un autre bénéfice par action, il fait foi seul
        for rang in (1,) if an in redits else (0, 1):
            if (an, rang) not in sources:
                continue
            x, n, par_action, deduit = sources[an, rang]
            m = n / 1e6
            if not per_juste(l[i_net], m, par_action):
                continue
            seuil = 5 if x['_bpa'].get('devise') in ('EUR', 'GBP', 'USD', 'CHF') else 50
            if deduit and n < 5e6 and abs(par_action) >= seuil:
                continue
            if reperes:
                a = int(l[0][:4])
                if not proche(m, reperes[min(reperes, key=lambda b: (abs(b - a), b))]):
                    continue
            # ambigu sans second témoin : un bénéfice par action « total » alors qu'une activité est abandonnée (il peut n'être que celui des
            # poursuivies), ou des minoritaires qui pèsent (on l'a peut-être calculé sur le total)
            b = x['_bpa']
            # la part des actionnaires ordinaires, balisée, est le numérateur : il n'y a plus rien à départager (HSBA, SSE)
            ordinaire = b.get('ordinaire') is not None or b.get('ordinaire_dilue') is not None
            ambigu = not ordinaire and (b.get('abandon_non_nul') or b.get('deux_numerateurs'))
            if deduit and ambigu and not temoin(int(l[0][:4]), m):
                continue
            if not anciens and (par_action is None or deduit and (centimes or not 5e6 <= n <= 5e10)):
                continue
            if not anciens and not any(a != an and 1 / 3 <= n / s[1] <= 3 for (a, _), s in sources.items()):  # un AUTRE exercice
                continue
            l[i] = round(m, 3)
            reperes[int(l[0][:4])] = l[i]
            ajoutes[l[0]] = (an, rang)
            break
    if not ajoutes:
        return lignes
    # la dilution et le score : d'après les mêmes rapports, le nombre ajouté posé dans les grandeurs
    enrichis = [(fin, {k: dict(x) for k, x in g.items()}) for fin, g in lus]
    retenus = set(ajoutes.values())
    for fin, g in enrichis:
        an = annee(fin)
        if (an, 0) in retenus and 'actions' not in g['N']:
            g['N']['actions'], g['N']['actions_estime'] = sources[an, 0][1], 1
        # l'exercice d'avant selon le même rapport : la dilution compare deux nombres à la même échelle
        if g['N'].get('actions') and 'actions' not in g['N-1'] and (an - 1, 1) in sources and ((an, 0) in retenus or (an - 1, 1) in retenus):
            g['N-1']['actions'], g['N-1']['actions_estime'] = sources[an - 1, 1][1], 1
    refaites = {l[0]: l for l in lignes_societe(enrichis)}
    lies = [colonnes.index(c) for c in ('dilution', 'piotroski', 'piotroski_signaux', 'piotroski_sur', 'piotroski_mesures') if c in colonnes]
    for l in lignes:
        r = refaites.get(l[0])
        # seulement quand le rapport de l'exercice donne le même nombre que la case : sinon la dilution parlerait d'une autre échelle
        if r and l[i] and r[i] and abs(r[i] / l[i] - 1) < 0.005:
            for j in lies:
                if l[j] is None:
                    l[j] = r[j]
    return lignes


def garder_actions_en_ligne(colonnes, lignes, publie=None, colonnes_publiees=(), jugees=()):
    """Le dernier contrôle avant publication (30/12/2026, Altareit : 1,748 remplacé par 0,0). Un nombre d'actions que le calcul change de plus de dix
    fois ne remplace pas le nombre déjà en ligne quand l'exercice d'à côté s'accorde avec celui-ci (à moins d'une fois et demie) : la dilution et le score
    publiés reviennent avec lui. Puis aucun nombre nul, négatif ou qui s'arrondit à 0,000 n'est publié. Une case vidée par une autre règle le reste, et
    une valeur jugée à la main fait foi. publie : l'entrée en ligne de la société, dans l'ordre de colonnes_publiees."""
    if 'actions_m' not in colonnes:
        return lignes
    i = colonnes.index('actions_m')
    lies = [i] + [colonnes.index(c) for c in ('dilution', 'piotroski', 'piotroski_signaux', 'piotroski_sur', 'piotroski_mesures') if c in colonnes]
    juges = {int(j[:4]) for j, quoi, _ in jugees if quoi == 'valeur:actions'}
    anciens = {}
    if publie and not any(quoi == 'actions' for _, quoi, _ in jugees):
        anciens = {l[0]: dict(zip(colonnes_publiees, l)) for l in publie['exercices'] if annee(l[0]) not in juges}
    lignes = [list(l) for l in lignes]
    encore = True
    while encore:  # de proche en proche : un exercice rétabli témoigne pour son voisin
        encore = False
        for l in lignes:
            ancien = anciens.get(l[0], {})
            o = ancien.get('actions_m')
            if l[i] is None or not o or o <= 0 or 1 / 10 <= l[i] / o <= 10:
                continue
            if any(abs(annee(m[0]) - annee(l[0])) == 1 and m[i] and m[i] > 0 and 2 / 3 <= o / m[i] <= 1.5 for m in lignes):
                for j in lies:
                    l[j] = ancien.get(colonnes[j])
                encore = True
    for l in lignes:
        if isinstance(l[i], (int, float)) and round(l[i], 3) <= 0:
            for j in lies:
                l[j] = None
    return lignes


def assembler(societes, rapports_de, lire, precedent, colonnes, colonnes_precedentes=None, clotures=None):
    """Les comptes et les manques, société par société.

    societes : [(symbole, LEI, nom, ajoutée)] ; rapports_de(LEI) : [(fin, adresse)] du plus ancien au plus récent ;
    lire(adresse) : les faits du rapport, ou None s'il n'a pas pu être lu ; precedent : les sociétés du fichier publié,
    dont les colonnes sont colonnes_precedentes (les colonnes actuelles si None) ; clotures : {LEI: mois où elle clôt ses comptes}.
    La fin d'exercice d'un rapport lu vient de ses faits quand la liste le date autrement (fin_exercice) ; un tel rapport
    ne remplace jamais le rapport annuel du même exercice ; un rapport intermédiaire est passé. Deux marques, deux causes :
    - « non_relu » : un rapport n'a pas pu être lu (réseau, réponse vide) ; relancer le robot peut suffire ;
    - « sans_ligne » : le dernier rapport est lu mais ne donne aucune ligne (ni chiffre d'affaires ni bénéfice) ; la cause
      est dans le rapport ou dans les règles du lecteur, relancer ne change rien.
    Dans les deux cas, la société garde son entrée publiée, remise dans l'ordre des colonnes actuelles (dans_l_ordre) et
    marquée, sauf si son dernier rapport est lu et que les rapports lus donnent autant d'exercices ; sans entrée publiée,
    elle n'est publiée que si son dernier rapport donne une ligne : jamais un exercice dépassé présenté comme le dernier.
    Les manques ne sont recensés que pour la base livrée."""
    colonnes_precedentes = colonnes_precedentes or colonnes
    sortie, manques, jugees = {}, {}, lire_jugees()
    for symbole, ident, nom, ajoutee in societes:
        lus, non_lus, sans_ligne, monnaies, bilans = {}, [], [], {}, []
        completes, precedentes = {}, {}
        liste = rapports_de(ident) or []
        for fin_liste, adresse in liste:
            faits = lire(adresse)
            if faits is None:
                non_lus.append(fin_liste)
                continue
            if est_intermediaire(faits, fin_liste):
                bilans.append((fin_liste, grandeurs(faits, date.fromisoformat(fin_liste))['N'].get('actif_total')))
                continue  # un rapport semestriel ou trimestriel : pas un exercice annuel, rien à signaler
            fin = fin_exercice(faits, fin_liste)
            g = grandeurs(faits, date.fromisoformat(fin))
            if fin_liste == liste[-1][0] and 'ca' not in g['N'] and 'net' not in g['N']:
                sans_ligne.append(fin_liste)  # le dernier rapport, lu, sans chiffre d'affaires ni bénéfice
                continue
            annuel = fin == fin_liste  # la liste le date de la fin de son exercice : le rapport annuel
            if fin in lus and lus[fin][1] and not annuel:
                continue  # un rapport daté d'après ses faits ne remplace jamais le rapport annuel du même exercice
            lus[fin] = (g, annuel)  # sinon, deux rapports du même exercice : le plus récent de la liste
            completes[fin] = grandeurs(faits, date.fromisoformat(fin), completer=True)
            precedentes[fin] = fin_precedente(faits, fin)
            monnaies[fin] = faits.get('_devise')
        lus = sorted((fin, g) for fin, (g, _) in lus.items())
        if lus and trop_proches([fin for fin, _ in lus] + non_lus):  # un exercice pas encore lu compte aussi : le trimestre qui le suit n'est pas le nouvel exercice
            cloture = (clotures or {}).get(ident) or mois_de_cloture([f for f, _ in liste])
            au_mois = lambda m: [x for x in lus if (mois_clos(x[0]) - m) % 12 in (0, 1, 11)]
            gardes = au_mois(cloture)
            apres = [fin for fin, _ in lus if not gardes or fin > gardes[-1][0]]
            # deux exercices ou plus, à un an l'un de l'autre, après le dernier gardé : la société a changé de clôture, la dernière est la bonne
            ailleurs = any((date.fromisoformat(b) - date.fromisoformat(a)).days in range(350, 381) for a in apres for b in apres)
            lus = au_mois(mois_clos(lus[-1][0])) if ailleurs else gardes
        marques = {k: x for k, x in (('non_relu', non_lus), ('sans_ligne', sans_ligne)) if x}
        if marques:
            if not ajoutee:
                manques[symbole] = {'nom': nom, 'raison': 'rapport_non_lu' if non_lus else 'rapport_sans_ligne',
                                    **{('rapports_non_lus' if k == 'non_relu' else 'rapports_sans_ligne'): x for k, x in marques.items()}}
        # ses comptes déjà publiés ; pas ceux d'une autre société, reliée par erreur (Nacon), ni des trimestres pris pour des exercices (DFDS)
        garde = precedent[symbole] if marques and symbole in precedent and precedent[symbole].get('lei', ident) == ident and not trop_proches([e[0] for e in precedent[symbole]['exercices']]) else None
        depasse = marques and max(non_lus + sans_ligne) > max((fin for fin, _ in lus), default='')
        if depasse:  # le dernier rapport n'est pas lu ou ne donne rien : les comptes publiés, sinon rien plutôt qu'un exercice dépassé
            if garde:
                sortie[symbole] = dict(dans_l_ordre(garde, colonnes_precedentes, colonnes), **marques)
            continue
        bilans += [(fin, g['N'].get('actif_total')) for fin, g in lus]

        def verifier(rapports_lus):
            rapports_lus, remis = remettre_a_l_echelle(rapports_lus, bilans, jugees.get(ident, ()))
            rapports_lus, devise = derniere_monnaie(rapports_lus, monnaies)
            rapports_lus, corrige = raccorder(rapports_lus, jugees.get(ident, ()))
            return rapports_lus, devise, remis + corrige

        avec, _, _ = verifier([(fin, completes[fin]) for fin, _ in lus])
        lus, devise, corrige = verifier(lus)
        devise = next((f for _, quoi, f in jugees.get(ident, ()) if quoi == 'monnaie'), devise)
        if corrige:
            print(f'{symbole} : {" ; ".join(corrige)}', flush=True)
        anciennes = ecarter(colonnes, lignes_societe(lus))
        lignes = fusionner(colonnes, anciennes, ecarter(colonnes, lignes_societe(avec)))
        fin_de = lambda l, c: l[c.index('fin_exercice')]
        # un rapport plus ancien manque encore, et les comptes publiés remontent plus loin sans être dépassés
        if garde and len(garde['exercices']) > len(lignes) and (not lignes or fin_de(garde['exercices'][-1], colonnes_precedentes) >= fin_de(lignes[-1], colonnes)):
            sortie[symbole] = dict(dans_l_ordre(garde, colonnes_precedentes, colonnes), **marques)
            continue
        if lignes:
            deja = {l[0] for l in lignes}
            lignes = exercices_d_avant(colonnes, lignes, avec, precedentes, [f for f, _ in liste] + non_lus)
            redonnes = [l[0] for l in lignes if l[0] not in deja]  # dits comme tels : des chiffres retraités un an plus tard
            lignes = ecarter_actions_douteuses(colonnes, lignes, anciennes)
            lignes = completer_actions(colonnes, lignes, avec, jugees.get(ident, ()))
            en_ligne = precedent.get(symbole)
            if en_ligne and en_ligne.get('lei', ident) != ident:
                en_ligne = None
            lignes = garder_actions_en_ligne(colonnes, lignes, en_ligne, colonnes_precedentes, jugees.get(ident, ()))
            sortie[symbole] = dict({'nom': nom, 'lei': ident, 'devise': devise, 'exercices': lignes}, **marques)
            if redonnes:
                sortie[symbole]['redonnes'] = redonnes
            if not ajoutee and not marques and manques_ligne(colonnes, lignes[-1]):
                manques[symbole] = {'nom': nom, 'raison': 'incomplet', 'manque': manques_ligne(colonnes, lignes[-1])}
        elif not ajoutee and not marques:
            manques[symbole] = {'nom': nom, 'raison': 'illisible' if lus else 'sans_rapport'}
    for x in sortie.values():  # les entrées gardées du fichier publié passent par le même contrôle des nombres nuls
        x['exercices'] = garder_actions_en_ligne(colonnes, x['exercices'])
    return sortie, manques


def controle_publication(avant, apres, tolerance=TOLERANCE_PUBLICATION):
    """avant, apres : {fichier: nombre de sociétés}. Les fichiers qui en perdraient plus que la tolérance."""
    return [f'{f} : {apres.get(f, 0)} sociétés contre {n} publiées' for f, n in sorted(avant.items())
            if n and apres.get(f, 0) < n * (1 - tolerance)]


def garder_les_sites(sortie, manques, precedent, colonnes_avant, colonnes, raisons=None, aujourd_hui=None):
    """Les sociétés lues sur leur propre site (comptes_allemagne.py, « source » : « site ») ne sont pas chez filings.xbrl.org : le robot reprend leur entrée
    publiée, tant que son dernier exercice est clos depuis moins de 30 mois, sauf s'il a lui-même leurs comptes. Les autres sociétés sans lien gardent la
    raison relevée en les cherchant (raisons-allemagne.tsv). Complète sortie et manques sur place."""
    aujourd_hui = aujourd_hui or date.today()
    for symbole, x in precedent.items():
        if x.get('source') != 'site' or symbole in sortie or (aujourd_hui - date.fromisoformat(x['exercices'][-1][0])).days > FRAICHEUR_JOURS:
            continue
        sortie[symbole] = dans_l_ordre(x, colonnes_avant, colonnes)
        manques.pop(symbole, None)
        if absents := manques_ligne(colonnes, sortie[symbole]['exercices'][-1]):
            manques[symbole] = {'nom': x['nom'], 'raison': 'incomplet', 'manque': absents}
    for symbole, raison in (raisons or {}).items():
        if manques.get(symbole, {}).get('raison') == 'non_relie':
            manques[symbole]['raison'] = raison


def raisons_des_sites():
    res = {}
    for nom in ('raisons-allemagne.tsv', 'raisons-pluriannuel.tsv'):
        with open(os.path.join(ICI, nom), encoding='utf-8') as f:
            res.update({r['symbole']: r['raison'] for r in csv.DictReader((l for l in f if not l.startswith('#')), delimiter='\t')})
    return res


def lire_publie(nom):
    """Le fichier publié ({'societes': …, 'colonnes': …}), vide s'il n'existe pas."""
    chemin = os.path.join(RACINE, nom)
    if not os.path.exists(chemin):
        return {}
    with open(chemin) as f:
        return json.load(f)


def main():
    base = [(r['symbole'], r['nom'], r['pays']) for r in csv.DictReader(open(os.path.join(ICI, 'societes-europe.csv')), delimiter=';')]
    lei = liste_rapports()
    table = lire_table()
    liens = relier(base, lei, table)
    noms = {s: n for s, n, _ in base}
    essai = set(filter(None, os.environ.get('ESSAI', '').split(',')))
    ajoutees = {} if essai else societes_ajoutees(lei, liens, set(noms), table)
    print(f'{len(ajoutees)} sociétés à rapports ESEF hors de la base livrée', flush=True)
    noms.update({s: x['nom'] for s, x in ajoutees.items()})
    tous = dict(liens, **{s: x['lei'] for s, x in ajoutees.items()})

    def choisis(ident, gardees=GARDEES):
        # un rapport par exercice : le moins d'erreurs, puis le plus récent traité
        par_fin = {}
        for r in lei.get(ident, {}).get('rapports', []):
            if not r.get('fin'):
                continue
            meilleur = par_fin.get(r['fin'])
            if meilleur is None or (r['erreurs'], meilleur['traite']) < (meilleur['erreurs'], r['traite']):
                par_fin[r['fin']] = r
        # une société qui dépose ses trimestres (au moins trois mois différents, chacun deux fois) : ils prendraient la place des exercices. Une ou deux dates à part sont
        # celles de la publication (Unilever), pas des trimestres
        if sum(1 for n in Counter(map(mois_clos, par_fin)).values() if n > 1) > 2:
            cloture = mois_de_cloture(par_fin)
            exercices = sorted(f for f in par_fin if mois_clos(f) == cloture)[-gardees:]
            # les trimestres autour du dernier exercice restent : leurs bilans disent si celui-ci est à la bonne échelle (Netcompany)
            choisies = sorted({*exercices, *(f for f in par_fin if exercices and f > str(int(exercices[-1][:4]) - 1) + exercices[-1][4:])})
        else:
            choisies = sorted(par_fin)[-gardees:]
        return [(fin, par_fin[fin]['json']) for fin in choisies]

    societes = [(s, ident, noms[s], s in ajoutees) for s, ident in sorted(tous.items()) if not essai or s in essai]
    rapports = {ident: choisis(ident, GARDEES_AJOUTEES if ajoutee else GARDEES) for _, ident, _, ajoutee in societes}

    # Les rapports se lisent à plusieurs en même temps (ESEF_FILS, 4 par défaut), et pas au-delà d'ESEF_MINUTES (300) :
    # d'abord ceux qui ne sont pas du tout en cache, puis ceux qui ne le sont que sous l'ancienne forme réduite.
    # Ce qui n'est pas lu le sera au passage suivant (le cache est gardé d'un passage à l'autre).
    adresses = sorted({adresse for liste in rapports.values() for _, adresse in liste})
    absents = [a for a in adresses if not any(os.path.exists(c) for c in chemins_cache(a))]
    anciens = [a for a in adresses if not os.path.exists(chemins_cache(a)[0]) and os.path.exists(chemins_cache(a)[1])]
    print(f'{len(adresses)} rapports : {len(adresses) - len(absents) - len(anciens)} en cache, {len(absents)} à lire, '
          f'{len(anciens)} à relire en entier (en cache sous l\'ancienne forme réduite)', flush=True)
    debut = time.time()
    limite = float(os.environ.get('ESEF_MINUTES', '300')) * 60

    def tache(adresse):
        if time.time() - debut < limite:
            extraire(adresse)

    with ThreadPoolExecutor(int(os.environ.get('ESEF_FILS', '4'))) as ex:
        list(ex.map(tache, absents + anciens))
    colonnes = ['fin_exercice'] + [c for c, _, _ in CODES] + [COUVERTURE[0]] + [c for c, _, _ in HISTORIQUE] + MONTANTS + METHODES + RESULTATS
    publie = {} if essai else lire_publie('comptes-europe.json')
    precedent = publie.get('societes', {})
    try:
        sortie, manques = assembler(societes, rapports.get, lambda a: extraire(a, lire_si_absent=False), precedent, colonnes,
                                    publie.get('colonnes') or colonnes, {ident: mois_de_cloture([r['fin'] for r in x['rapports'] if r.get('fin')]) for ident, x in lei.items()})
    except ColonnesIncompatibles as e:
        # une entrée à garder ne peut pas être remise dans l'ordre actuel : rien n'est publié, le robot échoue
        print(f'::error::{e} : rien n\'est publié (fichiers précédents gardés)', flush=True)
        sys.exit(1)
    non_relus = sorted(s for s, x in sortie.items() if x.get('non_relu'))
    if non_relus:
        print(f'{len(non_relus)} sociétés gardent leurs comptes publiés, un rapport n\'ayant pas pu être lu : {", ".join(non_relus[:20])}', flush=True)
    sans_ligne = sorted(s for s, x in sortie.items() if x.get('sans_ligne'))
    if sans_ligne:
        print(f'{len(sans_ligne)} sociétés dont le dernier rapport, lu, ne donne aucune ligne (rapport ou règles de lecture) : '
              f'{", ".join(sans_ligne[:20])}', flush=True)
    if essai:
        with open(os.path.join(RACINE, 'comptes-europe-essai.json'), 'w') as f:
            json.dump({'prepare_le': date.today().isoformat(), 'colonnes': colonnes, 'societes': sortie}, f, ensure_ascii=False, separators=(',', ':'))
        return
    for symbole, nom, _ in base:
        if symbole not in liens:
            manques[symbole] = {'nom': nom, 'raison': 'non_relie'}  # l'identifiant (LEI) de la société n'a pas été trouvé
    try:
        garder_les_sites(sortie, manques, precedent, publie.get('colonnes') or colonnes, colonnes, raisons_des_sites())
    except ColonnesIncompatibles as e:
        print(f'::error::{e} : rien n\'est publié (fichiers précédents gardés)', flush=True)
        sys.exit(1)
    for x in sortie.values():  # les sociétés lues sur leur site comprises : aucun nombre d'actions nul
        x['exercices'] = garder_actions_en_ligne(colonnes, x['exercices'])
    # la base européenne agrandie : les sociétés ajoutées qui ont des comptes
    liste = {s: {k: v for k, v in ajoutees[s].items() if k != 'lei'} for s in sorted(ajoutees) if s in sortie}
    # Rien n'est publié si un fichier perd des sociétés au-delà de la tolérance : les trois fichiers publiés restent, le
    # robot échoue (le contrôle de la semaine le signale) ; il suffit de le relancer, les rapports lus restent en cache.
    problemes = controle_publication({'comptes-europe.json': len(precedent), 'societes-europe.json': len(lire_publie('societes-europe.json').get('societes', {}))},
                                     {'comptes-europe.json': len(sortie), 'societes-europe.json': len(liste)})
    if problemes:
        for p in problemes:
            print(f'::error::{p} : rien n\'est publié (fichiers précédents gardés)', flush=True)
        sys.exit(1)
    ecrire_manques(os.path.join(RACINE, 'manques-europe.json'), 'Rapports ESEF (filings.xbrl.org)', manques)
    print(f'{len(manques)} sociétés avec des manques (manques-europe.json)', flush=True)
    chemin = os.path.join(RACINE, 'comptes-europe.json')
    with open(chemin, 'w') as f:
        json.dump({'source': 'Rapports annuels ESEF publics (IFRS), recueillis par filings.xbrl.org', 'prepare_le': date.today().isoformat(),
                   'colonnes': colonnes, 'societes': sortie}, f, ensure_ascii=False, separators=(',', ':'))
    print(f'{len(sortie)} sociétés avec des comptes, {os.path.getsize(chemin) / 1e6:.1f} Mo', flush=True)
    with open(os.path.join(RACINE, 'societes-europe.json'), 'w') as f:
        json.dump({'source': 'Sociétés cotées publiant leurs comptes au format ESEF (filings.xbrl.org), symboles par Wikidata (CC0)',
                   'prepare_le': date.today().isoformat(), 'societes': liste}, f, ensure_ascii=False, separators=(',', ':'))
    print(f'{len(liste)} sociétés ajoutées à la base (societes-europe.json)', flush=True)


if __name__ == '__main__':
    main()
