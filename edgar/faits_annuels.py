"""Les comptes annuels d'une société américaine, lus rapport par rapport dans ses « companyfacts » (SEC EDGAR).

Pourquoi rapport par rapport (24/12/2026) : les « frames » d'EDGAR, lues avant, donnent pour une année la dernière valeur déposée,
quel que soit le document. Une circulaire d'assemblée (DEF 14A) redonne le résultat net dans une autre échelle : Arista 3 511 $ au
lieu de 3,5 milliards ; un rapport trimestriel donne douze mois glissants, pris pour un exercice. Ici :

- seuls les rapports annuels comptent (FORMES) ;
- les chiffres d'un exercice viennent d'un même rapport tant qu'il les donne : le dernier déposé, donc retraité s'il y a lieu ;
- le chiffre d'affaires est choisi sur preuve, dans le compte de résultat du même rapport (`totaux`), car une société met souvent un
  sous-total, un secteur ou un montant avant remises sous une étiquette de vente ;
- la croissance et la dilution se mesurent entre deux années d'un même rapport : ni retraitement, ni division d'actions entre les deux.

Rien n'est deviné : une grandeur sans preuve suffisante reste vide.
"""
import re
from datetime import date, timedelta

FORMES = {'10-K', '10-K/A', '10-KT', '10-KT/A', '10-K405', '20-F', '20-F/A', '40-F', '40-F/A'}

# Les étiquettes qui veulent dire « ventes totales », dans l'ordre où elles sont essayées à égalité de preuve.
VENTES = ['Revenues', 'RevenueFromContractWithCustomerExcludingAssessedTax', 'SalesRevenueNet', 'RevenuesNetOfInterestExpense',
          'RevenueFromContractWithCustomerIncludingAssessedTax', 'RegulatedAndUnregulatedOperatingRevenue', 'ElectricUtilityRevenue']
# Celles d'un métier : le total pour les unes (Coca-Cola et ses ventes de biens), une partie pour les autres. Seulement sur preuve.
VENTES_D_UN_METIER = ['SalesRevenueGoodsNet', 'SalesRevenueServicesNet', 'HealthCareOrganizationRevenue', 'HealthCareOrganizationPatientServiceRevenue',
                      'HealthCareOrganizationRevenueNetOfPatientServiceRevenueProvisions', 'RealEstateRevenueNet', 'RefiningAndMarketingRevenue',
                      'HomeBuildingRevenue', 'FoodAndBeverageRevenue', 'ContractsRevenue', 'OilAndGasRevenue', 'LicenseAndServicesRevenue',
                      'AdvertisingRevenue', 'RegulatedOperatingRevenueGas', 'RegulatedOperatingRevenue', 'CargoAndFreightRevenue', 'OperatingLeaseLeaseIncome',
                      'OperatingLeasesIncomeStatementLeaseRevenue', 'InterestAndDividendIncomeOperating', 'FinancialServicesRevenue',
                      'GasGatheringTransportationMarketingAndProcessingRevenue', 'RevenueMineralSales', 'SalesRevenueServicesGross', 'PremiumsEarnedNet']

DUREE = {
    # une banque : produit net d'intérêts + autres produits
    'interets_nets': ['InterestIncomeExpenseNet'],
    'hors_interets': ['NoninterestIncome'],
    'brut': ['GrossProfit'],
    'cout_ventes': ['CostOfRevenue', 'CostOfGoodsAndServicesSold', 'CostOfGoodsSold', 'CostOfServices'],
    'exploitation': ['OperatingIncomeLoss'],
    'charges_totales': ['CostsAndExpenses'],
    'charges_exploitation': ['OperatingExpenses'],
    'charges_assurance': ['BenefitsLossesAndExpenses'],
    'net_groupe': ['NetIncomeLoss'],
    'net_total': ['ProfitLoss'],
    'net_ordinaires': ['NetIncomeLossAvailableToCommonStockholdersBasic'],
    'avant_impot': ['IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest',
                    'IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments'],
    'impot': ['IncomeTaxExpenseBenefit'],
    'amortissements': ['DepreciationDepletionAndAmortization', 'DepreciationAmortizationAndAccretionNet', 'DepreciationAndAmortization', 'Depreciation'],
    'flux_exploitation': ['NetCashProvidedByUsedInOperatingActivities', 'NetCashProvidedByUsedInOperatingActivitiesContinuingOperations'],
    'investissements': ['PaymentsToAcquirePropertyPlantAndEquipment', 'PaymentsToAcquireProductiveAssets', 'PaymentsToAcquireOtherPropertyPlantAndEquipment',
                        'PaymentsForCapitalImprovements'],
    'dividendes': ['PaymentsOfDividends', 'PaymentsOfDividendsCommonStock'],
}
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
# Les postes du bilan qui se combinent dans un même calcul (dette, loyers, trésorerie…) : toujours pris ensemble, dans un même rapport.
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

_TOUTES_VENTES = set(VENTES) | set(VENTES_D_UN_METIER)
_ETIQUETTES_DUREE = _TOUTES_VENTES | {e for l in DUREE.values() for e in l}
_ETIQUETTES_INSTANT = {e for l in INSTANT.values() for e in l}
# une étiquette de vente que le robot ne connaît pas peut encore servir de second témoin à un total du compte de résultat
_AUTRE_VENTE = re.compile(r'Revenue|Sales|Income$')


# --- Lire --------------------------------------------------------------------------------------------------------------

def jour(x):
    return date.fromisoformat(x)


def rapports(companyfacts):
    """{numéro du rapport: {'depot', 'exercices': {fin: {étiquette: valeur}}, 'dates': {jour: {étiquette: valeur}}}} : les rapports annuels
    d'une société, en dollars et aux normes américaines. Une durée ne compte que si elle fait un an (350 à 380 jours : 52 ou 53 semaines)."""
    res = {}
    faits = (companyfacts.get('facts') or {}).get('us-gaap') or {}
    for e, contenu in faits.items():
        duree = e in _ETIQUETTES_DUREE or e in ACTIONS
        instant = e in _ETIQUETTES_INSTANT
        temoin = not duree and not instant and _AUTRE_VENTE.search(e)
        if not (duree or instant or temoin):
            continue
        for f in contenu.get('units', {}).get('shares' if e in ACTIONS else 'USD', []):
            if f.get('form') not in FORMES:
                continue
            fin, debut = f['end'], f.get('start')
            if fin > f['filed']:
                continue  # une date fausse : personne ne publie un exercice qui n'est pas fini
            if debut is None:
                if not instant:
                    continue
                ou = 'dates'
            else:
                if instant or not 350 <= (jour(fin) - jour(debut)).days <= 380:
                    continue
                ou = 'exercices'
            r = res.setdefault(f['accn'], {'depot': f['filed'], 'exercices': {}, 'dates': {}})
            cle = '~' + e if temoin else e
            r[ou].setdefault(fin, {}).setdefault(cle, f['val'])
    for r in res.values():
        if r['exercices']:
            # un compte de résultat montre trois ans, quatre avec un exercice de transition ; au-delà, c'est un tableau depuis la création
            debut = (jour(max(r['exercices'])) - timedelta(days=1150)).isoformat()
            r['exercices'] = {f: p for f, p in r['exercices'].items() if f >= debut}
    return res


def premier(postes, etiquettes):
    """(valeur, étiquette) de la première étiquette présente ; None sinon."""
    return next(((postes[e], e) for e in etiquettes if e in postes), None)


def grandeurs(postes, table):
    return {g: x for g, l in table.items() if (x := premier(postes, l)) is not None}


# --- Le chiffre d'affaires ----------------------------------------------------------------------------------------------

def egal(x, y, part=0.005):
    return abs(x - y) <= part * abs(y)


def totaux(postes):
    """Le chiffre d'affaires que redonne le compte de résultat du rapport, de plusieurs façons indépendantes : {façon: total}."""
    v = {g: x[0] for g, x in grandeurs(postes, DUREE).items()}
    res = {}

    def somme(nom, a, b):
        if v.get(a) is not None and v.get(b) is not None:
            res[nom] = v[a] + v[b]
    if v.get('brut') and v.get('cout_ventes'):  # une marge brute nulle ou égale aux ventes ne dit rien
        somme('marge brute + coût des ventes', 'brut', 'cout_ventes')
    if v.get('charges_totales'):
        somme("résultat d'exploitation + charges", 'exploitation', 'charges_totales')
        somme('résultat avant impôt + charges', 'avant_impot', 'charges_totales')
    if v.get('charges_exploitation'):
        somme("résultat d'exploitation + charges d'exploitation", 'exploitation', 'charges_exploitation')
    if v.get('charges_assurance'):
        somme("résultat avant impôt + charges d'assurance", 'avant_impot', 'charges_assurance')
    if v.get('interets_nets') and v.get('hors_interets') is not None:
        somme("intérêts nets + autres produits", 'interets_nets', 'hors_interets')
    return {k: t for k, t in res.items() if t}


def candidates(postes):
    """Les ventes publiées sous les étiquettes connues, sans celles que le compte de résultat rend impossibles."""
    c = {e: postes[e] for e in VENTES + VENTES_D_UN_METIER if e in postes}
    if any(x > 0 for x in c.values()):
        c = {e: x for e, x in c.items() if x > 0}  # un zéro ou un négatif à côté de vraies ventes : un secteur, une élimination
    v = {g: x[0] for g, x in grandeurs(postes, DUREE).items()}
    planchers = [v['brut']] if v.get('brut') else []
    if v.get('exploitation') and any(v.get(g) for g in ('cout_ventes', 'charges_totales', 'charges_exploitation')):
        planchers.append(v['exploitation'])  # des charges existent : les ventes dépassent le résultat d'exploitation
    plancher = max(planchers, default=0)
    return {e: x for e, x in c.items() if plancher <= 0 or x >= plancher * 0.995}


def prouvees(postes):
    """[(étiquette, valeur)] des ventes égales à un total du compte de résultat, la mieux prouvée d'abord."""
    t = list(totaux(postes).values())
    c = candidates(postes)
    notes = [(-sum(1 for x in t if egal(v, x)), VENTES.index(e) if e in VENTES else 99, e, v) for e, v in c.items()]
    return [(e, v) for n, _, e, v in sorted(notes) if n]


def habitudes(liste):
    """Ce que les autres exercices de la société apprennent. liste : [(fin, postes)] de chaque exercice de chaque rapport.

    Renvoie (étiquettes, façons), chacune {nom: (pour, contre)} en nombre d'exercices :
    - étiquettes : combien de fois une étiquette de vente était le total, et combien de fois elle ne l'était pas alors qu'un autre chiffre
      l'était. Le total : celui que prouve le compte de résultat du rapport ; sans cette preuve, pour une étiquette de métier, celui que la
      société publie pour le même exercice, dans un autre rapport, sous une étiquette de ventes totales ;
    - façons : combien de fois une façon de recalculer les ventes (totaux) retombait sur une étiquette de vente, et combien de fois non."""
    pour, contre, facons = {}, {}, ({}, {})
    connues = {}
    for fin, postes in liste:
        connues.setdefault(fin, set()).update(v for e, v in candidates(postes).items() if e in VENTES)
    for fin, postes in liste:
        c, p = candidates(postes), prouvees(postes)
        justes = [v for _, v in p]
        for e, v in c.items():
            if justes:
                (pour if any(egal(v, j, 0.02) for j in justes) else contre).setdefault(e, set()).add(fin)
            elif e not in VENTES and connues[fin] and v < 2 * max(connues[fin]):  # au-delà, c'est l'autre étiquette qui n'est qu'une partie
                (pour if any(egal(v, j) for j in connues[fin]) else contre).setdefault(e, set()).add(fin)
        for k, t in totaux(postes).items():
            if c:
                facons[0 if any(egal(v, t) for v in c.values()) else 1].setdefault(k, set()).add(fin)
    compte = lambda a, b: {e: (len(a.get(e, ())), len(b.get(e, ()))) for e in set(a) | set(b)}
    return compte(pour, contre), compte(*facons)


def ventes(postes, usages):
    """(valeur, étiquette ou façon, preuve) du chiffre d'affaires d'un exercice dans un rapport ; None s'il n'y en a pas de sûr.

    preuve : 3, égal au compte de résultat du rapport ; 2, l'étiquette qui l'est les autres années ; 1, la seule information.
    usages : habitudes()."""
    etiquettes, facons = usages
    p = prouvees(postes)
    if p:
        return p[0][1], p[0][0], 3
    c, t = candidates(postes), totaux(postes)
    banque = t.get('intérêts nets + autres produits')
    if banque:
        return banque, 'intérêts nets + autres produits', 3  # deux lignes publiées, additionnées comme dans le rapport d'une banque
    # l'étiquette de ventes totales que tous les autres exercices confirment, sans une exception
    sures = sorted(((etiquettes[e][0], e) for e in c if e in VENTES and e in etiquettes and etiquettes[e][0] >= 3 and not etiquettes[e][1]), reverse=True)
    if sures:
        return c[sures[0][1]], sures[0][1], 2
    # des ventes avant droits d'accise (Molson Coors) : le compte de résultat donne celles qui restent, et les droits sont publiés à part
    accise = postes.get('~ExciseAndSalesTaxes')
    if accise and accise > 0:
        nettes = [(x, k) for k, x in t.items() if any(egal(v - accise, x) for v in c.values())]
        if nettes:
            return *nettes[0], 3
    # une façon de recalculer qui retombe presque toujours sur les ventes publiées : ici, l'étiquette publiée est autre chose. Les
    # « charges d'exploitation » excluent souvent le coût des ventes : cette façon-là ne compte que si elle n'a jamais été démentie
    fiables = sorted(((facons[k][0], k) for k in t if t[k] > 0 and k in facons and facons[k][0] >= max(3, 3 * facons[k][1])
                      and not (k.endswith("charges d'exploitation") and facons[k][1])), reverse=True)
    if fiables:
        return t[fiables[0][1]], fiables[0][1], 3
    habituelles = sorted(((etiquettes[e][0], e) for e in c if e in etiquettes and etiquettes[e][0] > etiquettes[e][1]), reverse=True)
    if habituelles:
        e = habituelles[0][1]
        return c[e], e, 2
    # deux totaux indépendants d'accord, ou un total et une étiquette de vente peu courante
    temoins = [x for e, x in postes.items() if e[0] == '~' and x]
    for k, x in t.items():
        autres = [y for k2, y in t.items() if k2 != k]
        if x > 0 and (any(egal(x, y) for y in temoins) or any(egal(x, y, 0.0005) for y in autres)) and not k.endswith("charges d'exploitation"):
            return x, k, 3
    seules = {e: x for e, x in c.items() if e in VENTES and not (e in etiquettes and etiquettes[e][1] > etiquettes[e][0])}
    if not seules:
        return None
    if 'RevenuesNetOfInterestExpense' in seules:
        e = 'RevenuesNetOfInterestExpense'
    else:
        e = max(seules, key=lambda k: (seules[k], -VENTES.index(k)))  # un sous-total est plus petit que le total
    return seules[e], e, 1


# --- Les exercices ------------------------------------------------------------------------------------------------------

def exercices(raps):
    """Les clôtures annuelles de la société, de la plus ancienne à la plus récente. Celle d'un rapport (sa dernière) passe avant une
    période d'un an qui n'est la clôture d'aucun rapport (douze mois glissants, exercice de transition)."""
    clotures, toutes = set(), set()
    for r in raps.values():
        fins = [f for f, p in r['exercices'].items() if _parle(p)]
        if fins:
            clotures.add(max(fins))
            toutes.update(fins)
    gardees = []
    for f in sorted(clotures):
        if gardees and (jour(f) - jour(gardees[-1])).days < 300:
            gardees[-1] = f  # changement de date de clôture : la plus récente
        else:
            gardees.append(f)
    for f in sorted(toutes - clotures):
        if all(abs((jour(f) - jour(g)).days) >= 300 for g in gardees):
            gardees.append(f)
    return sorted(gardees)


def _parle(postes):
    return any(e in postes for e in ('NetIncomeLoss', 'ProfitLoss', 'NetIncomeLossAvailableToCommonStockholdersBasic')) or any(e in postes for e in VENTES)


def rang(fin):
    """L'année d'un exercice, pour compter les ans : close dans les premiers jours de janvier, c'est l'année finie."""
    return (jour(fin) - timedelta(days=15)).year


def _cloture(rapport, fin, ecart=10):
    """La date de ce rapport pour l'exercice clos le `fin`, à quelques jours près ; None s'il n'en parle pas."""
    if fin in rapport['exercices']:
        return fin
    proches = sorted((abs((jour(f) - jour(fin)).days), f) for f in rapport['exercices'])
    return proches[0][1] if proches and proches[0][0] <= ecart else None


def _periode(rapport, fin):
    return rapport['exercices'].get(_cloture(rapport, fin), {})


def resultat_net(g):
    """Le résultat net part du groupe, contrôlé par « avant impôt - impôt » : une erreur d'échelle (mille, un million) n'est jamais montrée."""
    attendu = g['avant_impot'][0] - g['impot'][0] if 'avant_impot' in g and 'impot' in g else None
    for k in ('net_groupe', 'net_total', 'net_ordinaires'):
        if k in g:
            x = g[k][0]
            if attendu and x and not 1 / 300 < abs(x / attendu) < 300:
                continue
            return x
    return None


def bilan_du(raps, fin):
    """Le bilan de la clôture : {grandeur: (valeur, étiquette)}. Le dernier rapport qui en porte un total le donne ; un groupe de postes
    qu'il ne donne pas du tout (GROUPES_BILAN) vient du rapport d'avant. Dans un rapport, un poste peut être daté d'un jour voisin de la
    clôture (exercices de 52 ou 53 semaines) : c'est le même bilan, puisque c'est le même rapport."""
    trouves = []
    for r in sorted(raps.values(), key=lambda r: r['depot'], reverse=True):
        postes = {}
        for d in sorted(r['dates'], key=lambda d: (abs((jour(d) - jour(fin)).days), d)):
            if abs((jour(d) - jour(fin)).days) > 10:
                break
            for e, v in r['dates'][d].items():
                postes.setdefault(e, v)
        g = grandeurs(postes, INSTANT)
        if g:
            trouves.append(g)
    trouves.sort(key=lambda g: not TOTAUX_BILAN & set(g))  # tri stable : le plus récent d'abord parmi ceux qui ont un total
    groupe = {g: set(gr) for gr in GROUPES_BILAN for g in gr}
    res = {}
    for g in trouves:
        pris = set().union(*(groupe.get(k, {k}) for k in res)) if res else set()
        res.update({k: x for k, x in g.items() if k not in pris})
    return res


def a_l_echelle(lus):
    """Les rapports à écarter parce qu'ils se trompent d'échelle (des milliers à la place des unités) : pour un même exercice, leurs ventes
    ou leur résultat valent mille fois (ou un million) ceux d'un autre rapport. À chaque tour, celui qui contredit le plus de rapports ; à
    égalité, le plus récent. lus : {numéro du rapport: (dépôt, {fin: (ventes, résultat net)})}."""
    def contredit(a, b):
        for f, (ca, net) in lus[a][1].items():
            for x, y in zip((ca, net), lus[b][1].get(f, (None, None))):
                if x and y and any(egal(max(abs(x), abs(y)) / min(abs(x), abs(y)), fois, 0.02) for fois in (1e3, 1e6)):
                    return True
        return False
    restent, ecartes = set(lus), set()
    while True:
        n = {a: sum(1 for b in restent if b != a and contredit(a, b)) for a in restent}
        pire = max(restent, key=lambda a: (n[a], lus[a][0]), default=None)
        if pire is None or not n[pire]:
            return ecartes
        restent.discard(pire)
        ecartes.add(pire)


def taille(rapport, fin):
    """(capitaux propres, total du bilan) publiés à la clôture dans ce rapport, chacun un ensemble : part du groupe et total, ou vide."""
    proches = [p for d, p in rapport['dates'].items() if abs((jour(d) - jour(fin)).days) <= 10]
    return tuple({p[e] for p in proches for e in l if p.get(e)}
                 for l in (INSTANT['capitaux_totaux'], INSTANT['actif_total'] + INSTANT['passif_total']))


def annees_recopiees(lus):
    """{(rapport, exercice)} : un exercice qui porte, dans ce rapport, les ventes ou le résultat net de l'exercice suivant, alors qu'un autre
    rapport lui en donne d'autres. Le déclarant a daté deux fois le même chiffre (Teva 2009, KBR 2010)."""
    faux = set()
    for n, (_, f) in lus.items():
        fins = sorted(f)
        for a, b in zip(fins, fins[1:]):
            for i in (0, 1):
                x = f[a][i]
                if x and x == f[b][i] and any(y and not egal(x, y) for m, (_, g) in lus.items() if m != n for y in [g.get(a, (None, None))[i]]):
                    faux.add((n, a))
    return faux


def meme_taille(a, b):
    """Les deux bilans (taille) peuvent-ils être ceux d'une même entreprise au même moment ? None si rien ne permet de le dire."""
    proche = lambda i, bas, haut: any(x * y > 0 and bas < x / y < haut for x in a[i] for y in b[i]) if a[i] and b[i] else None
    if proche(1, 0.9, 1.1):
        return True
    actif, capitaux = proche(1, 2 / 3, 1.5), proche(0, 2 / 3, 1.5)
    if actif is False:
        return False
    return capitaux if capitaux is not None else actif


def autres_entreprises(raps, lus):
    """Les rapports qui parlent d'une autre entreprise : (annexes, rapports d'avant une fusion), deux ensembles de numéros.

    Une fusion où l'acquise prend la place de l'acquéreur garde le numéro de celui-ci : Johnson Controls et Tyco, Tilray et Aphria, une
    société d'acquisition et l'entreprise qu'elle introduit en bourse. Un rapport d'après redonne alors l'exercice d'un rapport d'avant avec
    d'autres ventes et un autre résultat net (une scission change les ventes, pas le résultat net), ou compare ses chiffres à des exercices
    clos à une autre date, aux ventes sans rapport ; et le bilan de cet exercice n'est pas du même ordre (un changement de norme, de méthode
    ou de date de clôture le laisse proche). Tout ce qui précède ce rapport-là est à écarter.

    Une annexe : un rapport isolé (les comptes d'une filiale joints par un 10-K/A), alors qu'un autre, pour le même exercice, est confirmé
    par la suite."""
    numeros = sorted((n for n in lus if lus[n][1]), key=lambda n: (lus[n][0], max(lus[n][1])))
    clos = {n: max(lus[n][1]) for n in numeros}
    ecart_jours = lambda a, b: abs((jour(a) - jour(b)).days)

    def meme(avant, k, fin, c):
        a, (ca, net) = taille(raps[avant], fin), lus[numeros[k]][1][c]
        for n in numeros[numeros.index(avant) + 1:]:
            autre = lus[n][1].get(c)  # un rapport qui parle de la même entreprise que le k-ième
            if autre and (autre[1] == net or (ca and autre[0] == ca)) and (x := meme_taille(a, taille(raps[n], c))) is not None:
                return x
        return None

    def dementi(avant, k):
        """L'exercice clos par le rapport `avant`, tel que le k-ième le redonne d'une autre entreprise : (ventes, résultat net) ; None sinon."""
        fin, f = clos[avant], lus[numeros[k]][1]
        ca, net = lus[avant][1][fin]
        if fin >= clos[numeros[k]]:
            return None
        for c in sorted(f)[:-1]:
            ecart, (ca_c, net_c) = ecart_jours(c, fin), f[c]
            if ecart <= 10:
                if not (net and net_c) or egal(net, net_c, 0.05):
                    continue
                if ca and ca_c and not 2 / 3 < ca_c / ca < 1.5 and not meme(avant, k, fin, c):
                    return f[c]
                if not ca and ca_c and meme(avant, k, fin, c) is False:
                    return f[c]  # une société d'acquisition n'a pas de ventes
            elif ecart < 300 and ca and ca_c and not 0.75 < ca_c / ca < 1.33 and not any(ecart_jours(x, fin) <= 10 for x in f):
                pareil = meme(avant, k, fin, c)
                if pareil is False or (pareil is None and ecart < 200):
                    return f[c]
        return None
    annexes, derniere = set(), None
    for i, avant in enumerate(numeros):
        vrai = next((x for k in range(i + 1, len(numeros)) if (x := dementi(avant, k))), None)
        if vrai is None:
            continue
        jumeaux = [lus[n][1][clos[n]] for n in numeros if n != avant and ecart_jours(clos[n], clos[avant]) <= 10]
        if any((x[1] and vrai[1] and egal(x[1], vrai[1], 0.05)) or (x[0] and vrai[0] and egal(x[0], vrai[0], 0.02)) for x in jumeaux):
            annexes.add(avant)
        else:
            derniere = i
    return annexes, set(numeros[:derniere + 1]) if derniere is not None else set()


def epurer(raps):
    """(rapports, ce qu'ils apprennent sur les ventes) : sans ceux qui se trompent d'échelle ou qui parlent d'une autre entreprise."""
    while True:
        usages = habitudes([(f, p) for r in raps.values() for f, p in r['exercices'].items()])
        lus = {n: (r['depot'], {f: ((x[0] if (x := ventes(p, usages)) else None), resultat_net(grandeurs(p, DUREE))) for f, p in r['exercices'].items()})
               for n, r in raps.items()}
        recopies = annees_recopiees(lus)
        if recopies:
            raps = {n: {**r, 'exercices': {f: p for f, p in r['exercices'].items() if (n, f) not in recopies}} for n, r in raps.items()}
            continue
        lus = {n: (depot, {f: x for f, x in lu.items() if _parle(raps[n]['exercices'][f])}) for n, (depot, lu) in lus.items()}
        faux = a_l_echelle(lus)
        if not faux:
            annexes, avant_fusion = autres_entreprises(raps, lus)
            faux = annexes or avant_fusion
        if not faux:
            return raps, usages
        raps = {n: r for n, r in raps.items() if n not in faux}


def lire_exercices(raps, *anciens):
    """Les exercices d'une société, du plus ancien au plus récent : [{'fin', 'rang', 'v': {grandeur: valeur}, 'etiquettes', 'preuve_ca',
    'croissance': ventes ÷ ventes d'avant dans un même rapport, 'actions_avant'}]. Une grandeur absente n'est pas dans 'v'.

    anciens : les rapports publiés sous d'autres numéros, un dictionnaire par numéro ; chacun s'épure seul."""
    raps, usages = epurer(raps)
    if anciens:
        raps = {n: r for a in (*anciens, raps) for n, r in (epurer(a)[0] if a is not raps else a).items()}
        usages = habitudes([(f, p) for r in raps.values() for f, p in r['exercices'].items()])
    if not raps:
        return []
    fins = exercices(raps)
    recents = sorted(raps.values(), key=lambda r: r['depot'], reverse=True)
    choix = []  # par rapport, du plus récent au plus ancien : {fin: (ventes, étiquette, preuve)}
    for r in recents:
        choix.append({f: ventes(p, usages) for f in fins if (p := _periode(r, f))})
    res = []
    for k, fin in enumerate(fins):
        avec = [(i, c[fin]) for i, c in enumerate(choix) if c.get(fin)]
        base = next((i for i, x in avec if x[2] >= 2), avec[0][0] if avec else None)
        if base is not None and choix[base][fin][2] < 3:  # du simple au double d'une valeur prouvée ailleurs : une étiquette mal posée
            lui = choix[base][fin][0]
            base = next((i for i, x in avec if x[2] == 3 and not 0.5 < lui / x[0] < 2), base)
        ordre = ([base] if base is not None else []) + [i for i in range(len(recents)) if i != base]
        v, etiquettes = {}, {}
        ca = choix[base][fin] if base is not None else None
        for i in ordre:
            p = _periode(recents[i], fin)
            if not p:
                continue
            g = grandeurs(p, DUREE)
            if 'net' not in v and (x := resultat_net(g)) is not None:
                v['net'] = x
            for nom, (x, e) in g.items():
                if nom not in v:
                    v[nom], etiquettes[nom] = x, e
            if 'actions' not in v and (x := premier(p, ACTIONS)) and x[0] > 0:
                v['actions'] = x[0]
        if ca is not None and not (ca[2] == 1 and v.get('net') is not None and v['net'] > ca[0] >= 0):
            v['ca'], etiquettes['ca'] = ca[0], ca[1]  # un bénéfice plus grand que des ventes sans preuve : ce n'est qu'une partie des ventes
        for nom, (x, e) in bilan_du(raps, fin).items():
            v[nom], etiquettes[nom] = x, e
        date_lue = next((d for i in ordre if (d := _cloture(recents[i], fin))), fin)  # celle du rapport dont viennent les chiffres
        ex = {'fin': date_lue, 'rang': rang(date_lue), 'v': v, 'etiquettes': etiquettes, 'preuve_ca': ca[2] if 'ca' in v else None, 'croissance': None, 'actions_avant': None}
        avant = fins[k - 1] if k and 340 <= (jour(fin) - jour(fins[k - 1])).days <= 390 else None
        if avant:
            for i, r in enumerate(recents):
                a, b = choix[i].get(avant), choix[i].get(fin)
                if ex['croissance'] is None and a and b and a[0] > 0 and (a[1] == b[1] or min(a[2], b[2]) == 3) and 'ca' in v:
                    ex['croissance'] = b[0] / a[0]
                x, y = premier(_periode(r, avant), ACTIONS), premier(_periode(r, fin), ACTIONS)
                if ex['actions_avant'] is None and x and y and x[0] > 0 and y[0] > 0 and x[1] == y[1] and v.get('actions'):
                    ex['actions_avant'] = x[0] / y[0] * v['actions']
        if 'net' in v or 'ca' in v:
            res.append(ex)
    return res


# --- La même société sous un autre numéro -------------------------------------------------------------------------------

def marques(exos):
    """{fin: {(résultat net, 'ca', ventes), (résultat net, 'capitaux', capitaux propres)}} : ce qui reconnaît une société sous un autre
    numéro. Après une scission, les ventes de l'exercice sont republiées sans l'activité partie ; les capitaux propres, eux, restent."""
    res = {}
    for x in exos:
        v = x['v'].get
        m = {(v('net'), nom, v(g)) for nom, g in (('ca', 'ca'), ('capitaux', 'capitaux_propres'), ('capitaux', 'capitaux_totaux')) if v('net') and v(g)}
        if m:
            res[x['fin']] = m
    return res


def suite_de(exos, anciens_exos, meme_nom):
    """Vrai si la société (exos) continue celle de l'ancien numéro : au moins deux exercices au même résultat net et aux mêmes ventes ou
    capitaux propres (un seul si le nom est le même) ; des années de plus à reprendre ; le premier exercice commun est l'un d'eux, ou n'a ni
    d'autres ventes ni d'autres capitaux propres ; et des ventes qui ne sautent pas du simple au double à la jonction (l'ancien numéro peut
    être celui d'une autre activité)."""
    a, b = marques(exos), marques(anciens_exos)
    egales = [f for f in a if a[f] & b.get(f, set())]
    if len(egales) < (1 if meme_nom else 2):
        return False
    premiere = exos[0]['fin']
    avant = [x for x in anciens_exos if x['fin'] < premiere]
    if not avant:
        return False
    lui = {x['fin']: x['v'] for x in anciens_exos}
    commun = next(x for x in exos if x['fin'] in lui)
    if commun['fin'] not in egales:
        for g in ('ca', 'capitaux_propres'):
            x, y = commun['v'].get(g), lui[commun['fin']].get(g)
            if x is not None and y is not None and not egal(x, y, 0.02):
                return False
    ventes_avant = next((x['v']['ca'] for x in reversed(avant) if x['v'].get('ca')), None)
    ventes_apres = next((x['v']['ca'] for x in exos if x['v'].get('ca')), None)
    return not (ventes_avant and ventes_apres and not 0.5 <= ventes_avant / ventes_apres <= 2)
