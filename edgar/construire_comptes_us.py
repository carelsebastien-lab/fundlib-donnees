"""Comptes annuels des sociétés cotées aux États-Unis (NYSE, Nasdaq), tirés de SEC EDGAR.

Source : les « frames » d'EDGAR (https://www.sec.gov/edgar/sec-api-documentation) :
une demande donne une grandeur pour toutes les sociétés à la fois. Données publiques.

Sortie : comptes-us.json, par société et par exercice : ROIC, ROE, marges, croissance,
dette ÷ capitaux propres, liquidité, dilution, distribution ; couverture du fonds de roulement ;
croissances sur 5 et 10 ans, années de perte ; montants du bilan (millions de dollars) et
nombre d'actions. Des constats chiffrés, jamais un conseil.

    python3 edgar/construire_comptes_us.py [dossier_cache]
"""
import json, os, re, sys, time, urllib.request, urllib.error
from datetime import date

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, RACINE)
from comptes_communs import (COUVERTURE, GARDEES, HISTORIQUE, METHODES, MONTANTS, RESULTATS, bilan, ecrire_historique, ecrire_manques,  # noqa: E402
                             historique, manques_ligne, methodes, resultats)
CACHE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(RACINE, '.cache')
UA = ' '.join((os.environ.get('EDGAR_UA') or '').split()) or 'Fundlib fundlib-donnees (github.com/carelsebastien-lab/fundlib-donnees)'
BOURSES = {'NYSE', 'Nasdaq'}
AN = date.today().year
# Les comptes balisés commencent en 2009 pour les plus grandes sociétés, en 2010 ou 2011 pour les autres (SEC) ; les premiers
# rapports donnent aussi l'exercice d'avant. L'année en cours sert aux exercices déjà clos (juin, septembre…).
PREMIERE_ANNEE = 2008
ANNEES = list(range(PREMIERE_ANNEE, AN + 1))

DUREE = {
    'ca': ['Revenues', 'RevenueFromContractWithCustomerExcludingAssessedTax', 'SalesRevenueNet', 'RevenueFromContractWithCustomerIncludingAssessedTax',
           # banques, courtiers et énergéticiens : leurs propres étiquettes
           'RevenuesNetOfInterestExpense', 'RegulatedAndUnregulatedOperatingRevenue', 'ElectricUtilityRevenue'],
    # une banque qui ne publie pas de chiffre d'affaires : produit net d'intérêts + autres produits
    'interets_nets': ['InterestIncomeExpenseNet', 'InterestIncomeExpenseAfterProvisionForLoanLoss'],
    'hors_interets': ['NoninterestIncome'],
    'brut': ['GrossProfit'],
    'cout_ventes': ['CostOfRevenue', 'CostOfGoodsAndServicesSold', 'CostOfGoodsSold'],
    'exploitation': ['OperatingIncomeLoss'],
    'charges_totales': ['CostsAndExpenses'],  # avec le résultat d'exploitation, elles redonnent le chiffre d'affaires : voir totaux()
    'net': ['NetIncomeLoss', 'ProfitLoss'],
    'avant_impot': ['IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest', 'IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments'],
    'impot': ['IncomeTaxExpenseBenefit'],
    'amortissements': ['DepreciationDepletionAndAmortization', 'DepreciationAmortizationAndAccretionNet', 'DepreciationAndAmortization', 'Depreciation'],
    'flux_exploitation': ['NetCashProvidedByUsedInOperatingActivities'],
    'investissements': ['PaymentsToAcquirePropertyPlantAndEquipment', 'PaymentsToAcquireProductiveAssets', 'PaymentsToAcquireOtherPropertyPlantAndEquipment', 'PaymentsForCapitalImprovements'],
    'dividendes': ['PaymentsOfDividends', 'PaymentsOfDividendsCommonStock'],
}
# Avant 2018, une société qui n'a qu'un métier balisait parfois ses ventes totales sous le nom de ce métier (biens, services, soins,
# immobilier, raffinage…). D'autres n'y mettaient qu'une partie de leurs ventes : ces étiquettes ne servent que sur preuve, voir ventes_prouvees().
VENTES_A_PROUVER = ['SalesRevenueGoodsNet', 'SalesRevenueServicesNet', 'HealthCareOrganizationRevenue', 'HealthCareOrganizationPatientServiceRevenue',
                    'RealEstateRevenueNet', 'RefiningAndMarketingRevenue', 'HomeBuildingRevenue', 'FoodAndBeverageRevenue', 'ContractsRevenue',
                    'OilAndGasRevenue', 'LicenseAndServicesRevenue', 'AdvertisingRevenue', 'RegulatedOperatingRevenueGas', 'CargoAndFreightRevenue']
DUREE.update({f'ventes:{e}': [e] for e in VENTES_A_PROUVER})
ACTIONS = ['WeightedAverageNumberOfDilutedSharesOutstanding', 'WeightedAverageNumberOfSharesOutstandingBasic']
INSTANT = {
    'capitaux_propres': ['StockholdersEquity', 'StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest'],
    'dette_lt': ['LongTermDebtNoncurrent', 'LongTermDebtAndCapitalLeaseObligations', 'LongTermLineOfCredit', 'LongTermNotesPayable'],
    'dette_ct': ['LongTermDebtCurrent', 'LongTermDebtAndCapitalLeaseObligationsCurrent', 'DebtCurrent'],
    'dette_totale': ['LongTermDebt', 'DebtLongtermAndShorttermCombinedAmount'],
    'emprunts_ct': ['ShortTermBorrowings'],
    'papier_commercial': ['CommercialPaper'],
    'autres_emprunts_ct': ['OtherShortTermBorrowings'],
    'loyers': ['OperatingLeaseLiability'],
    'loyers_lt': ['OperatingLeaseLiabilityNoncurrent'],
    'loyers_ct': ['OperatingLeaseLiabilityCurrent'],
    'credit_bail': ['FinanceLeaseLiability'],
    'credit_bail_lt': ['FinanceLeaseLiabilityNoncurrent'],
    'credit_bail_ct': ['FinanceLeaseLiabilityCurrent'],
    'tresorerie': ['CashAndCashEquivalentsAtCarryingValue', 'CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents'],
    'actif_ct': ['AssetsCurrent'],
    'passif_ct': ['LiabilitiesCurrent'],
    # pour l'actif net tangible, le « net-net » et la trésorerie nette
    'goodwill': ['Goodwill'],
    'incorporels': ['IntangibleAssetsNetExcludingGoodwill'],
    'incorporels_fini': ['FiniteLivedIntangibleAssetsNet'],
    'incorporels_indefini': ['IndefiniteLivedIntangibleAssetsExcludingGoodwill'],
    'incorporels_et_ecart': ['IntangibleAssetsNetIncludingGoodwill'],
    # les morceaux, quand le total n'est pas publié (marques, franchises, licences, autres)
    'incorporels_marques': ['IndefiniteLivedTrademarks'],
    'incorporels_franchises': ['IndefiniteLivedFranchiseRights'],
    'incorporels_licences': ['IndefiniteLivedLicenseAgreements'],
    'incorporels_autres': ['OtherIntangibleAssetsNet'],
    'dettes_totales': ['Liabilities'],
    'passif_total': ['LiabilitiesAndStockholdersEquity'],
    'capitaux_totaux': ['StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest', 'StockholdersEquity'],
    'placements': ['ShortTermInvestments', 'MarketableSecuritiesCurrent', 'AvailableForSaleSecuritiesDebtSecuritiesCurrent'],
    'treso_et_placements': ['CashCashEquivalentsAndShortTermInvestments'],
    # méthodes publiées (Piotroski, Altman, Greenblatt) : total du bilan, résultats non distribués, immobilisations corporelles
    'actif_total': ['Assets'],
    'reserves': ['RetainedEarningsAccumulatedDeficit'],
    'immobilisations': ['PropertyPlantAndEquipmentNet'],
}
# Codes de l'appli, dans l'ordre du fichier, avec les bornes au-delà desquelles un chiffre est écarté.
CODES = [('roic', -1, 3), ('roe', -1, 3), ('marge', -1, 1), ('marge_brute', -1, 1), ('marge_ebitda', -1, 1),
         ('marge_fcf', -1, 1), ('croissance', -0.9, 3), ('dette', 0, 50), ('liquidite', 0, 50),
         ('dilution', -0.5, 0.5), ('distribution', 0, 3)]


TELECHARGES = [0]


# Les postes du bilan qui se combinent dans un même calcul (dette, loyers, trésorerie…) : ils sont toujours pris ensemble,
# à une même date, comme dans le bilan publié.
GROUPES_BILAN = [
    ('dette_lt', 'dette_ct', 'dette_totale'),
    ('emprunts_ct', 'papier_commercial', 'autres_emprunts_ct'),
    ('loyers', 'loyers_lt', 'loyers_ct'),
    ('credit_bail', 'credit_bail_lt', 'credit_bail_ct'),
    ('tresorerie', 'placements', 'treso_et_placements'),
    ('goodwill', 'incorporels', 'incorporels_fini', 'incorporels_indefini', 'incorporels_et_ecart', 'incorporels_marques',
     'incorporels_franchises', 'incorporels_licences', 'incorporels_autres'),
    ('dettes_totales', 'passif_total', 'capitaux_totaux'),
]
TOTAUX_BILAN = {'actif_ct', 'passif_ct', 'capitaux_propres', 'capitaux_totaux', 'actif_total', 'dettes_totales', 'passif_total'}


FUSIONS = []  # les bilans réunis sur deux dates voisines, pour le journal du robot


def preuve_meme_bilan(res, autre):
    """La preuve que deux dates voisines portent le même bilan, ou None : deux postes communs non nuls, égaux d'une date
    à l'autre, pris dans deux groupes différents (GROUPES_BILAN) et de valeurs différentes (deux étiquettes d'un même
    groupe portent souvent un seul montant : dette à long terme et dette totale, trésorerie avec ou sans placements) ;
    ou un seul s'il n'est pas un compte rond (pas un multiple de 1 000 000) et pèse au moins 1 % de l'actif courant (à
    défaut du total du bilan, des capitaux propres) de la date voisine. Une seule valeur ronde peut coïncider par hasard."""
    egaux = sorted((g, x[0]) for g, x in res.items() if g in autre and x[0] == autre[g][0] and x[0] != 0)
    groupe = {g: gr for gr in GROUPES_BILAN for g in gr}
    for i, (g1, v1) in enumerate(egaux):
        for g2, v2 in egaux[i + 1:]:
            if groupe.get(g1, (g1,)) != groupe.get(g2, (g2,)) and v1 != v2:
                return [(g1, v1), (g2, v2)]
    reference = next((abs(autre[g][0]) for g in ('actif_ct', 'actif_total', 'capitaux_propres') if g in autre and autre[g][0]), None)
    for g, valeur in egaux:
        if valeur % 1000000 != 0 and reference and abs(valeur) >= 0.01 * reference:
            return [(g, valeur)]
    return None


def bilan_a_la_cloture(dates, fin, cik=None):
    """Le bilan de la clôture `fin` : dates = {date: {grandeur: (valeur, étiquette)}} d'une société.

    Comme avant le 12/12/2026 : les postes de la date de clôture, sinon de la date la plus proche à 10 jours près (à
    égale distance, la date la plus ancienne). Un même bilan est parfois balisé à deux jours voisins selon les postes,
    surtout pour les exercices de 52 ou 53 semaines (YETI, exercice clos le 3/1/2026 : dettes et loyers datés du 3/1,
    actif courant et capitaux propres du 2/1) : quand la première date ne porte aucun des totaux du bilan (TOTAUX_BILAN),
    les postes manquants sont pris à **une seule** date voisine, celle, la plus proche, que preuve_meme_bilan() relie à
    la première (autour d'une fusion, le bilan voisin peut être celui d'une autre entité). Les postes qui se combinent
    (GROUPES_BILAN) viennent d'une même date. Chaque fusion est écrite dans le journal du robot."""
    f = date.fromisoformat(fin)
    proches = sorted((d for d in dates if abs((date.fromisoformat(d) - f).days) <= 10),
                     key=lambda d: (abs((date.fromisoformat(d) - f).days), d))
    if not proches:
        return {}
    res = dict(dates[proches[0]])
    if TOTAUX_BILAN & set(res):
        return res
    groupe = {g: set(gr) for gr in GROUPES_BILAN for g in gr}
    for d in proches[1:]:
        autre = dates[d]
        preuve = preuve_meme_bilan(res, autre)
        if not preuve:
            continue  # rien ne prouve que c'est le même bilan
        pris = set().union(*(groupe.get(g, {g}) for g in res))
        repris = []
        for g in autre:
            if g not in pris:
                membres = groupe.get(g, {g})
                res.update({m: autre[m] for m in membres if m in autre})
                repris += sorted(m for m in membres if m in autre)
                pris |= membres
        FUSIONS.append((cik, fin, d))
        print(f'bilan réuni : CIK {cik}, clôture {fin} ({proches[0]}), postes repris du {d} : {", ".join(repris) or "aucun"} ; '
              f'preuve : {", ".join(f"{g} = {v:.0f}" for g, v in preuve)}', flush=True)
        break  # une seule date voisine
    return res


def totaux(b):
    """Le chiffre d'affaires retrouvé dans le compte de résultat : marge brute + coût des ventes, résultat d'exploitation + charges totales."""
    sommes = [b[x][0] + b[y][0] for x, y in (('brut', 'cout_ventes'), ('exploitation', 'charges_totales')) if x in b and y in b]
    return [t for t in sommes if t]


def egal(x, y, part=0.005):
    return abs(x - y) <= part * abs(y)


def ecart(x, y):
    """Combien de fois l'un est plus grand que l'autre ; l'infini si l'un est nul ou s'ils n'ont pas le même signe."""
    return max(x / y, y / x) if x and y and (x > 0) == (y > 0) else float('inf')


def ventes_verifiees(annees):
    """Les années dont le chiffre d'affaires retenu est démenti par le compte de résultat : {année: (valeur, étiquette, fin)}.

    annees : {année: grandeurs} d'une société ; « candidats » : toutes les étiquettes de vente publiées cette année-là. Une société
    met parfois un sous-total sous l'étiquette la plus large (Xerox en 2018 : 117 millions, pour 9,8 milliards de ventes), ou se
    trompe d'échelle (IonQ en 2022 : 1 235 millions au lieu de 11). Trois corrections, et seulement sur preuve :
    - l'écart avec le compte de résultat dépasse 20 % et une autre étiquette de l'année lui est égale : elle est prise ;
    - aucune ne lui est égale, l'écart dépasse trois fois, et la valeur est aussi à plus de huit fois des années voisines, alors
      que le total du compte de résultat en est proche : le total est pris ;
    - le compte de résultat ne permet pas ce contrôle, la valeur est à plus de huit fois de l'année d'avant et de celle d'après,
      et une seule autre étiquette de l'année est à moins de huit fois des deux : elle est prise."""
    res = {}
    for an, b in annees.items():
        if 'ca' not in b:
            continue
        valeur, sommes = b['ca'][0], totaux(b)
        voisines = [annees[a]['ca'][0] for a in (an - 1, an + 1) if 'ca' in annees.get(a, {})]
        if not sommes and len(voisines) == 2 and all(ecart(valeur, v) > 8 for v in voisines):
            proches = [x for e, x in b.get('candidats', {}).items() if e != b['ca'][1] and all(ecart(x[0], v) < 8 for v in voisines)]
            if len(proches) == 1:
                res[an] = proches[0]
        if not sommes or min(ecart(valeur, t) for t in sommes) < 1.2:
            continue
        confirmees = [x for e, x in b.get('candidats', {}).items() if e != b['ca'][1] and any(egal(x[0], t, 0.01) for t in sommes)]
        if confirmees:
            res[an] = confirmees[0]
            continue
        proches = [t for t in sommes if voisines and all(ecart(t, v) < 8 for v in voisines)]
        if proches and all(ecart(valeur, v) > 8 for v in voisines) and min(ecart(valeur, t) for t in sommes) > 3:
            res[an] = (proches[0], 'compte de résultat', b['ca'][2])
    return res


def ventes_prouvees(annees):
    """Le chiffre d'affaires des années où seule une étiquette de VENTES_A_PROUVER le donne : {année: (valeur, étiquette, fin)}.

    annees : {année: grandeurs} d'une société. Coca-Cola ou Johnson & Johnson balisaient ainsi leurs ventes totales, d'autres
    seulement une partie. La valeur n'est prise que si elle est prouvée : elle est égale, à 0,5 % près, au total retrouvé dans le
    compte de résultat de l'année (totaux) ; ou, sans ce total, elle est la seule de son espèce, et la même étiquette est égale
    au chiffre d'affaires publié au moins une autre année, et jamais différente."""
    cles = [f'ventes:{e}' for e in VENTES_A_PROUVER]
    toujours = {}  # l'étiquette a-t-elle toujours été le total, les autres années ?
    for g in cles:
        communes = [egal(b[g][0], b['ca'][0]) for b in annees.values() if g in b and 'ca' in b]
        toujours[g] = bool(communes) and all(communes)
    res = {}
    for an, b in annees.items():
        presentes = [g for g in cles if g in b]
        if 'ca' in b or not presentes:
            continue
        sommes = totaux(b)
        if sommes:
            prouvees = [g for g in presentes if any(egal(b[g][0], t) for t in sommes)]
            biens, services = b.get(cles[0]), b.get(cles[1])
            if prouvees:
                res[an] = b[prouvees[0]]
            elif biens and services and any(egal(biens[0] + services[0], t) for t in sommes):
                res[an] = (biens[0] + services[0], 'SalesRevenueGoodsNet+SalesRevenueServicesNet', biens[2])
        elif len(presentes) == 1 and toujours[presentes[0]]:
            res[an] = b[presentes[0]]
    return res


# Les changements de numéro que les chiffres ne prouvent pas seuls (résultat des activités poursuivies republié), vérifiés à la main dans les
# rapports : Alphabet a succédé à Google en octobre 2015.
SUCCESSIONS = {1652044: 1288776}


def ancien_numero(annees, anciens, meme_nom):
    """Le numéro EDGAR sous lequel la société publiait avant (nouvelle société de tête, changement de pays : Disney en 2019,
    BlackRock en 2024), ou None. annees : {année: grandeurs} de la société ; anciens : {numéro: {année: grandeurs}}.

    La preuve est dans les chiffres : pour au moins deux années (une seule si le nom est le même), les deux numéros publient
    exactement le même chiffre d'affaires, le même résultat net et la même date de clôture. Et le chiffre d'affaires ne saute
    pas du simple au double à la jonction : l'ancien numéro peut être celui d'une autre activité, dont la société a pris la suite."""
    marque = lambda b: (b['ca'][0], b['net'][0], b['ca'][2]) if 'ca' in b and 'net' in b and b['ca'][0] and b['net'][0] else None
    siennes = {an: m for an, b in annees.items() if (m := marque(b))}
    if not siennes:
        return None
    premiere = min(an for an, b in annees.items() if 'ca' in b)
    trouves = []
    for cik, lui in anciens.items():
        communes = sum(1 for an, m in siennes.items() if an in lui and marque(lui[an]) == m)
        avant = [an for an, b in lui.items() if an < premiere and 'ca' in b]
        if communes >= (1 if meme_nom(cik) else 2) and avant and annees[premiere]['ca'][0]:
            jonction = lui[max(avant)]['ca'][0] / annees[premiere]['ca'][0]
            if 0.5 <= jonction <= 2:
                trouves.append((len(avant), cik))
    return max(trouves)[1] if trouves else None


def lire(url, nom):
    chemin = os.path.join(CACHE, nom)
    if not os.path.exists(chemin):
        os.makedirs(CACHE, exist_ok=True)
        req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Encoding': 'identity'})
        for essai in range(6):
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    contenu = r.read()
                break
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    contenu = b'{"data": []}'
                    break
                if e.code in (429, 503) and essai < 5:
                    print(f'EDGAR demande de ralentir ({e.code}), pause de {30 * (essai + 1)} s', flush=True)
                    time.sleep(30 * (essai + 1))  # EDGAR demande de ralentir : on attend
                    continue
                raise
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if essai < 5:
                    print(f'coupure réseau ({e}), nouvel essai dans {15 * (essai + 1)} s', flush=True)
                    time.sleep(15 * (essai + 1))
                    continue
                raise
        open(chemin, 'wb').write(contenu)
        TELECHARGES[0] += 1
        if TELECHARGES[0] % 100 == 0:
            print(f'{TELECHARGES[0]} fichiers téléchargés ({time.strftime("%H:%M:%S")})', flush=True)
        time.sleep(0.5)  # bien en dessous de la limite d'EDGAR (10 demandes par seconde)
    return json.load(open(chemin))


def frame(etiquette, unite, periode):
    url = f'https://data.sec.gov/api/xbrl/frames/us-gaap/{etiquette}/{unite}/{periode}.json'
    return lire(url, f'{etiquette}-{unite}-{periode}.json').get('data', [])


def main():
    bourse = lire('https://www.sec.gov/files/company_tickers_exchange.json', 'company_tickers_exchange.json')
    societes, autres = {}, {}
    for cik, nom, symbole, place in bourse['data']:
        if place not in BOURSES:
            continue
        if cik not in societes:
            societes[cik] = (symbole, nom)
        elif symbole != societes[cik][0]:
            autres.setdefault(cik, []).append(symbole)  # autre catégorie d'actions (GOOG pour GOOGL…)
    noms = {}  # cik -> nom déclaré dans les comptes (aussi pour les anciens numéros sans symbole)

    # brut[(cik, année)][grandeur] = (valeur, étiquette, fin)
    brut = {}
    def charger(grandeur, etiquettes, unite, instant):
        for an in ANNEES:
            for e in reversed(etiquettes):  # la première étiquette de la liste passe en dernier : elle l'emporte
                for f in frame(e, unite, f'CY{an}Q4I' if instant else f'CY{an}'):
                    b = brut.setdefault((f['cik'], an), {})
                    b[grandeur] = (f['val'], e, f['end'])
                    if grandeur == 'ca':
                        b.setdefault('candidats', {})[e] = b['ca']
                    noms[f['cik']] = f.get('entityName', '')
    for g, et in DUREE.items():
        charger(g, et, 'USD', False)
    charger('actions', ACTIONS, 'shares', False)
    for b in brut.values():
        if 'ca' not in b and 'interets_nets' in b and 'hors_interets' in b:
            b['ca'] = (b['interets_nets'][0] + b['hors_interets'][0], 'InterestIncomeExpenseNet+NoninterestIncome', b['interets_nets'][2])
    par_societe = {}  # {numéro: {année: grandeurs}}, les mêmes objets que brut
    for (cik, an), b in brut.items():
        par_societe.setdefault(cik, {})[an] = b
    corrigees = 0
    for cik, annees in par_societe.items():
        for an, x in ventes_verifiees(annees).items():
            if cik in societes:
                corrigees += 1
                print(f'ventes corrigées : CIK {cik}, exercice {an} : {annees[an]["ca"][0] / 1e6:.1f} ({annees[an]["ca"][1]}) -> {x[0] / 1e6:.1f} ({x[1]})', flush=True)
            annees[an]['ca'] = x
        for an, x in ventes_prouvees(annees).items():
            annees[an]['ca'] = x
    print(f'{corrigees} chiffres d\'affaires corrigés d\'après le compte de résultat', flush=True)
    # Une société qui a changé de numéro EDGAR (nouvelle société de tête…) : ses comptes passés sont sous l'ancien numéro,
    # qui n'a plus de symbole. On les reprend si un seul ancien numéro porte le même nom.
    def nom_court(n):
        mots = [m for m in ''.join(c if c.isalnum() else ' ' for c in n.lower()).split()
                if m not in ('inc', 'corp', 'corporation', 'co', 'company', 'holdings', 'holding', 'ltd', 'plc', 'group', 'the', 'new')]
        return ''.join(mots)
    # (des comptes d'il y a plus de dix ans ne comptent pas : ils ne disent pas que la société publie encore sous ce numéro)
    avec_comptes = {cik for (cik, an), b in brut.items() if 'ca' in b and an >= AN - 11}
    recents = {cik for (cik, an), b in brut.items() if 'ca' in b and an >= AN - 1}  # comptes publiés l'an dernier ou cette année
    commandite = lambda n: bool(re.search(r'\bl\.?\s?p\.?$', n.strip().lower()))  # « L.P. » : la société de tête n'est pas l'entreprise
    sans_symbole = {}
    for cik in (avec_comptes & recents) - set(societes):
        if not commandite(noms.get(cik, '')):
            sans_symbole.setdefault(nom_court(noms.get(cik, '')), []).append(cik)
    remplacement = {}
    for cik, (_, nom) in societes.items():
        if cik in avec_comptes:
            continue
        anciens = sans_symbole.get(nom_court(nom), [])
        if len(anciens) == 1 and nom_court(nom) and not commandite(nom):
            remplacement[cik] = anciens[0]
    # … ou qui publie déjà sous le nouveau numéro : les années d'avant viennent de l'ancien, sur preuve (ancien_numero)
    cotees = {ligne[0] for ligne in bourse['data']}
    par_marque = {}  # (année, chiffre d'affaires) -> numéros sans symbole
    for cik, annees in par_societe.items():
        if cik not in cotees:
            for an, b in annees.items():
                if 'ca' in b and b['ca'][0]:
                    par_marque.setdefault((an, b['ca'][0]), set()).add(cik)
    suites = {}
    for cik_cote, (_, nom) in societes.items():
        cik = remplacement.get(cik_cote, cik_cote)
        annees = par_societe.get(cik, {})
        possibles = {c for an, b in annees.items() if 'ca' in b for c in par_marque.get((an, b['ca'][0]), ())} - {cik}
        court = nom_court(noms.get(cik, nom))
        avant = ancien_numero(annees, {c: par_societe[c] for c in possibles}, lambda c: nom_court(noms.get(c, '')) == court) if possibles else None
        avant = SUCCESSIONS.get(cik, avant)
        if avant is not None and avant in par_societe:
            suites[cik] = avant
            reprises = [an for an, b in par_societe[avant].items() if an not in annees or not ({'ca', 'net'} & set(annees[an]))]
            for an in reprises:
                brut[(cik, an)] = annees[an] = par_societe[avant][an]
            print(f'ancien numéro : CIK {cik} ({nom}) reprend {len(reprises)} exercices de {avant} ({noms.get(avant, "")})', flush=True)
    sans_symbole = set(remplacement.values()) | set(suites.values())

    # Bilan : lu à la date de clôture de l'exercice (pas au 31 décembre), dans le trimestre qui la contient.
    bilans = {}  # bilans[cik][fin][grandeur] = (valeur, étiquette)
    for g, et in INSTANT.items():
        for an in ANNEES:
            for q in (1, 2, 3, 4):
                for e in reversed(et):
                    for f in frame(e, 'USD', f'CY{an}Q{q}I'):
                        if f['cik'] in societes or f['cik'] in sans_symbole:
                            bilans.setdefault(f['cik'], {}).setdefault(f['end'], {})[g] = (f['val'], e)

    for cik, avant in suites.items():  # ses propres bilans l'emportent, date par date
        bilans[cik] = {**bilans.get(avant, {}), **bilans.get(cik, {})}

    def bilan_a(cik, fin):
        return bilan_a_la_cloture(bilans.get(cik, {}), fin, cik)

    sortie, manques, tout = {}, {}, {}  # tout : tous les exercices lus, pour l'historique
    colonnes = ['fin_exercice'] + [c for c, _, _ in CODES] + [COUVERTURE[0]] + [c for c, _, _ in HISTORIQUE] + MONTANTS + METHODES + RESULTATS
    for cik_cote, (symbole, nom) in societes.items():
        cik = remplacement.get(cik_cote, cik_cote)
        toutes, lignes, grand = [], [], {}  # toutes : pour l'historique ; grand[année] : les grandeurs des méthodes publiées
        for i, an in enumerate(ANNEES):
            b = dict(brut.get((cik, an), {}))
            # sans chiffre d'affaires publié (une jeune société de recherche), un exercice qui a un résultat net va dans l'historique seulement
            repere = b.get('ca') or b.get('net')
            if not repere:
                continue
            fin = repere[2]
            b.update(bilan_a(cik, fin))
            v = lambda k, b=b: b[k][0] if k in b else None
            p = brut.get((cik, an - 1), {})
            vp = lambda k, p=p: p[k][0] if k in p else None
            ca, net, expl, cp = v('ca'), v('net'), v('exploitation'), v('capitaux_propres')
            brut_ = v('brut') if v('brut') is not None else (ca - v('cout_ventes') if ca is not None and v('cout_ventes') is not None else None)
            if v('dette_lt') is not None or v('dette_ct') is not None:
                longue = (v('dette_lt') or 0) + (v('dette_ct') or 0)
            else:
                longue = v('dette_totale') or 0
            courte = v('emprunts_ct') if v('emprunts_ct') is not None else (v('papier_commercial') or 0) + (v('autres_emprunts_ct') or 0)
            loyers = v('loyers') if v('loyers') is not None else (v('loyers_lt') or 0) + (v('loyers_ct') or 0)
            bail = v('credit_bail') if v('credit_bail') is not None else (v('credit_bail_lt') or 0) + (v('credit_bail_ct') or 0)
            if b.get('dette_lt', (0, ''))[1] == 'LongTermDebtAndCapitalLeaseObligations':
                bail = 0  # déjà compris dans la dette
            taux = v('impot') / v('avant_impot') if v('impot') is not None and v('avant_impot') else None
            taux = min(max(taux, 0), 0.5) if taux is not None else 0.21
            capital = (cp or 0) + longue + courte - (v('tresorerie') or 0)  # sans les loyers
            if cp is None:
                capital = 0  # capitaux propres non lus : pas de capital investi, pas de ROIC (rien n'est deviné ; avant le 12/12/2026, compté pour zéro)
            # bilan : actif net tangible, net-net, trésorerie nette (les cours sont dans l'appli)
            goodwill, inc = v('goodwill'), v('incorporels')
            if inc is None:
                fini, indefini = v('incorporels_fini'), v('incorporels_indefini')
                if indefini is None:
                    morceaux = [v(k) for k in ('incorporels_marques', 'incorporels_franchises', 'incorporels_licences')]
                    indefini = sum(x for x in morceaux if x is not None) if any(x is not None for x in morceaux) else None
                if fini is None:
                    fini = v('incorporels_autres')
                if fini is not None or indefini is not None:
                    inc = (fini or 0) + (indefini or 0)
            if goodwill is None and inc is None and v('incorporels_et_ecart') is not None:
                goodwill = v('incorporels_et_ecart')
            dettes = v('dettes_totales')
            if dettes is None and v('passif_total') is not None and v('capitaux_totaux') is not None:
                dettes = v('passif_total') - v('capitaux_totaux')
            if v('treso_et_placements') is not None:
                treso = v('treso_et_placements')
            else:
                treso = v('tresorerie') + (v('placements') or 0) if v('tresorerie') is not None else None
            dette_lt = v('dette_lt') if v('dette_lt') is not None else max((v('dette_totale') or 0) - (v('dette_ct') or 0), 0)
            couverture, montants = bilan(cp, goodwill, inc, v('actif_ct'), v('passif_ct'), dettes, treso,
                                         longue + courte + bail, dette_lt, v('actions'))
            fcf = v('flux_exploitation') - v('investissements') if v('flux_exploitation') is not None and v('investissements') is not None else None
            r = {
                'roic': expl * (1 - taux) / capital if expl is not None and capital > 0 else None,
                'roe': net / cp if net is not None and cp and cp > 0 else None,
                'marge': net / ca if net is not None and ca else None,
                'marge_brute': brut_ / ca if brut_ is not None and ca else None,
                'marge_ebitda': (expl + v('amortissements')) / ca if expl is not None and v('amortissements') is not None and ca else None,
                'marge_fcf': fcf / ca if fcf is not None and ca else None,
                'croissance': ca / vp('ca') - 1 if vp('ca') and ca else None,
                'dette': (longue + courte + loyers + bail) / cp if cp and cp > 0 else None,
                'liquidite': v('actif_ct') / v('passif_ct') if v('actif_ct') and v('passif_ct') else None,
                'dilution': v('actions') / vp('actions') - 1 if v('actions') and vp('actions') else None,
                'distribution': abs(v('dividendes')) / net if v('dividendes') is not None and net and net > 0 else None,
            }
            valeurs = []
            for code, lo, hi in CODES:
                x = r[code]
                valeurs.append(round(x, 4) if x is not None and lo <= x <= hi else None)
            serie = {}
            for a in range(an - 10, an + 1):
                h = brut.get((cik, a), {})
                x = lambda k, h=h: h[k][0] if k in h else None
                serie[a] = {'ca': x('ca'), 'net': x('net'),
                            'fcf': x('flux_exploitation') - x('investissements') if x('flux_exploitation') is not None and x('investissements') is not None else None}
            g_an = {'actif': v('actif_total') if v('actif_total') is not None else v('passif_total'), 'net': net,
                         'cfo': v('flux_exploitation'), 'ca': ca, 'brut': brut_, 'dette_lt': dette_lt, 'actif_ct': v('actif_ct'),
                         'passif_ct': v('passif_ct'), 'actions': v('actions'), 'reserves': v('reserves'), 'ebit': expl,
                         'immo': v('immobilisations'), 'treso': treso, 'dette_ct': courte + (v('dette_ct') or 0)}
            ligne = ([fin] + valeurs + [couverture] + historique(serie, an) + montants
                     + methodes(g_an, grand.get(an - 1), grand.get(an - 2)) + resultats(ca, fcf))
            toutes.append(ligne)
            if ca is not None:
                grand[an] = g_an
                lignes.append(ligne)
        if lignes and int(lignes[-1][0][:4]) < AN - 7:
            lignes = []  # plus aucun compte publié depuis longtemps : un exercice de 2012 ne se présente pas comme le dernier
        lignes = lignes[-GARDEES:]
        if not lignes:
            # souvent une société étrangère (rapport 20-F en normes IFRS) ou un fonds : pas de comptes en normes américaines
            manques[symbole] = {'nom': nom, 'raison': 'sans_comptes'}
        elif manques_ligne(colonnes, lignes[-1]):
            manques[symbole] = {'nom': nom, 'raison': 'incomplet', 'manque': manques_ligne(colonnes, lignes[-1])}
        if lignes:
            sortie[symbole] = {'nom': nom, 'cik': cik_cote, 'devise': 'USD', 'exercices': lignes}
            if cik_cote in autres:
                sortie[symbole]['autres'] = autres[cik_cote]
            if cik != cik_cote:
                sortie[symbole]['ancien_cik'] = cik
            tout[symbole] = dict(sortie[symbole], exercices=toutes)

    resultat = {
        'source': 'SEC EDGAR, comptes annuels publics (10-K), frames XBRL',
        'prepare_le': date.today().isoformat(),
        'colonnes': colonnes,
        'societes': dict(sorted(sortie.items())),
    }
    chemin = os.path.join(RACINE, 'comptes-us.json')
    with open(chemin, 'w') as f:
        json.dump(resultat, f, ensure_ascii=False, separators=(',', ':'))
    ecrire_historique(RACINE, colonnes, tout)
    print(f'{len(sortie)} sociétés, {os.path.getsize(chemin) / 1e6:.1f} Mo, {len(remplacement)} anciens numéros repris, '
          f'{len(FUSIONS)} bilans réunis sur deux dates voisines (détail plus haut, « bilan réuni »)')
    ecrire_manques(os.path.join(RACINE, 'manques-us.json'), 'SEC EDGAR (frames XBRL)', manques)
    print(f'{len(manques)} sociétés avec des manques (manques-us.json)')


if __name__ == '__main__':
    main()
