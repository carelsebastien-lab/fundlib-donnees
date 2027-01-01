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
    'hors_exploitation': ['NonoperatingIncomeExpense'],
    'interets_payes': ['InterestExpense', 'InterestExpenseNonoperating', 'InterestExpenseDebt', 'InterestPaidNet', 'InterestPaid'],
    'net_groupe': ['NetIncomeLoss'],
    'net_total': ['ProfitLoss'],
    'net_ordinaires': ['NetIncomeLossAvailableToCommonStockholdersBasic'],
    'minoritaires': ['NetIncomeLossAttributableToNoncontrollingInterest', 'MinorityInterestInNetIncomeLossOfConsolidatedEntities'],
    'avant_impot': ['IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest',
                    'IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments'],
    'impot': ['IncomeTaxExpenseBenefit'],
    'amortissements': ['DepreciationDepletionAndAmortization', 'DepreciationAmortizationAndAccretionNet', 'DepreciationAndAmortization', 'Depreciation'],
    'flux_exploitation': ['NetCashProvidedByUsedInOperatingActivities', 'NetCashProvidedByUsedInOperatingActivitiesContinuingOperations'],
    'investissements': ['PaymentsToAcquirePropertyPlantAndEquipment', 'PaymentsToAcquireProductiveAssets', 'PaymentsToAcquireOtherPropertyPlantAndEquipment',
                        'PaymentsForCapitalImprovements'],
    'dividendes': ['PaymentsOfDividends', 'PaymentsOfDividendsCommonStock'],
}
PAR_ACTION = ['EarningsPerShareBasic', 'EarningsPerShareBasicAndDiluted', 'EarningsPerShareDiluted']
ACTIONS = ['WeightedAverageNumberOfDilutedSharesOutstanding', 'WeightedAverageNumberOfSharesOutstandingBasic']
INSTANT = {
    'capitaux_propres': ['StockholdersEquity', 'StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest'],
    'minoritaires_bilan': ['MinorityInterest'],
    'dette_lt': ['LongTermDebtNoncurrent', 'LongTermDebtAndCapitalLeaseObligations', 'LongTermLineOfCredit', 'LongTermNotesPayable'],
    'dette_ct': ['LongTermDebtCurrent', 'LongTermDebtAndCapitalLeaseObligationsCurrent', 'DebtCurrent'],
    # les dernières : une société qui n'a que des obligations les publie parfois sous leur seul nom
    'dette_totale': ['LongTermDebt', 'LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities', 'DebtLongtermAndShorttermCombinedAmount',
                      'SeniorNotes', 'UnsecuredLongTermDebt', 'UnsecuredDebt',
                     'SeniorLongTermNotes', 'ConvertibleLongTermNotesPayable', 'ConvertibleNotesPayableNoncurrent', 'DebtInstrumentCarryingAmount'],
    'dette_portee': ['DebtInstrumentCarryingAmount'],
    'dette_ct_toute': ['DebtCurrent'],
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
    'placements': ['ShortTermInvestments', 'MarketableSecuritiesCurrent', 'AvailableForSaleSecuritiesDebtSecuritiesCurrent',
                   'DebtSecuritiesHeldToMaturityAmortizedCostAfterAllowanceForCreditLossCurrent', 'HeldToMaturitySecuritiesCurrent'],
    'treso_et_placements': ['CashCashEquivalentsAndShortTermInvestments'],
    # des placements gardés jusqu'à l'échéance, sans dire s'ils sont à court ou à long terme (Copart) : lus sur preuve (placements_courants)
    'placements_echeance': ['DebtSecuritiesHeldToMaturityAmortizedCostAfterAllowanceForCreditLoss', 'HeldToMaturitySecurities'],
    'placements_echeance_lt': ['DebtSecuritiesHeldToMaturityAmortizedCostAfterAllowanceForCreditLossNoncurrent', 'HeldToMaturitySecuritiesNoncurrent'],
    # méthodes publiées (Piotroski, Altman, Greenblatt) : total du bilan, résultats non distribués, immobilisations corporelles
    'actif_total': ['Assets'],
    'reserves': ['RetainedEarningsAccumulatedDeficit'],
    'immobilisations': ['PropertyPlantAndEquipmentNet'],
    # la même ligne du bilan sous un nom de 2019, avec les biens pris en crédit-bail (Alphabet, Meta, Home Depot) : lue sur preuve (immobilisations)
    'immobilisations_et_bail': ['PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization'],
    'immobilisations_brutes': ['PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetBeforeAccumulatedDepreciationAndAmortization'],
    'immobilisations_amorties': ['PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAccumulatedDepreciationAndAmortization'],
    'biens_en_credit_bail': ['FinanceLeaseRightOfUseAsset'],
    # le reste de l'actif à long terme, pour dire si des biens publiés à part tiennent à côté des immobilisations (avec_les_biens_a_part)
    'biens_loues': ['OperatingLeaseRightOfUseAsset'],
    'autres_actifs_lt': ['OtherAssetsNoncurrent'],
    'placements_lt': ['LongTermInvestments'],
    'impots_differes_actifs': ['DeferredIncomeTaxAssetsNet'],
}
# Des biens corporels nets que certains métiers publient sur leur propre ligne du bilan, à côté des immobilisations ou dedans : une ligne par métier.
BIENS_A_PART = {
    'puits': ['OilAndGasPropertyFullCostMethodNet', 'OilAndGasPropertySuccessfulEffortMethodNet'],  # deux méthodes de compte, une seule sert
    'mines': ['MineralPropertiesNet'],
    'materiel_donne_en_location': ['PropertySubjectToOrAvailableForOperatingLeaseNet'],
    'immeubles_de_placement': ['RealEstateInvestmentPropertyNet'],
    'reseaux': ['PublicUtilitiesPropertyPlantAndEquipmentNet'],
    'avions': ['FlightEquipmentNet'],
    'autres_immobilisations': ['PropertyPlantAndEquipmentOtherNet'],  # d'ordinaire une partie de la ligne : ne compte que si elle la dépasse
}
PUITS_EN_NOTE = 'CapitalizedCostsOilAndGasProducingActivitiesNet'  # la note sur le pétrole : elle montre qu'il manque des puits, sans dire lesquels
INSTANT.update({e: [e] for l in BIENS_A_PART.values() for e in l} | {PUITS_EN_NOTE: [PUITS_EN_NOTE]})
# Des étiquettes de dette moins courantes, tantôt toute la dette, tantôt une partie (dettes.py)
DETTES_RARES = ['DebtAndCapitalLeaseObligations', 'NotesAndLoansPayable', 'NotesPayable', 'LoansPayable', 'SecuredLongTermDebt', 'SecuredDebt',
                'ConvertibleDebt', 'ConvertibleNotesPayable']
CONVERTIBLES = ['ConvertibleDebtNoncurrent', 'ConvertibleDebtCurrent']  # à additionner
# Toujours une partie de la dette : elles ne la donnent jamais, elles montrent seulement qu'une dette lue plus petite est incomplète
DETTES_BORNES = ['OtherLongTermDebt', 'OtherLongTermDebtNoncurrent', 'SubordinatedDebt', 'JuniorSubordinatedNotes', 'LinesOfCreditCurrent',
                 'ShortTermBankLoansAndNotesPayable', 'LongTermLoansPayable', 'AdvancesFromFederalHomeLoanBanks', 'WarehouseAgreementBorrowings', 'OtherBorrowings']
LIGNE_DE_CREDIT = 'LineOfCredit'  # une autre, mais certains y mettent le montant autorisé (Simpson Manufacturing)
INSTANT.update({e: [e] for e in DETTES_RARES + CONVERTIBLES + DETTES_BORNES + [LIGNE_DE_CREDIT]})
# Les postes du bilan qui se combinent dans un même calcul (dette, loyers, trésorerie…) : toujours pris ensemble, dans un même rapport.
GROUPES_BILAN = [
    ('dette_lt', 'dette_ct', 'dette_totale', 'dette_portee', 'dette_ct_toute'),
    ('emprunts_ct', 'papier_commercial', 'autres_emprunts_ct'),
    tuple(DETTES_RARES + CONVERTIBLES + DETTES_BORNES + [LIGNE_DE_CREDIT]),
    ('loyers', 'loyers_lt', 'loyers_ct'),
    ('credit_bail', 'credit_bail_lt', 'credit_bail_ct'),
    ('tresorerie', 'placements', 'treso_et_placements'),
    # à part : une note sur ces placements, sans la trésorerie, ne doit pas vider la trésorerie (JPMorgan 2016)
    ('placements_echeance', 'placements_echeance_lt'),
    ('goodwill', 'incorporels', 'incorporels_fini', 'incorporels_indefini', 'incorporels_et_ecart', 'incorporels_marques',
     'incorporels_franchises', 'incorporels_licences', 'incorporels_autres'),
    ('dettes_totales', 'passif_total', 'capitaux_totaux'),
    ('immobilisations_et_bail', 'immobilisations_brutes', 'immobilisations_amorties', 'biens_en_credit_bail'),
    ('biens_loues', 'autres_actifs_lt', 'placements_lt', 'impots_differes_actifs'),
    tuple([e for l in BIENS_A_PART.values() for e in l] + [PUITS_EN_NOTE]),
]
TOTAUX_BILAN = {'actif_ct', 'passif_ct', 'capitaux_propres', 'capitaux_totaux', 'actif_total', 'dettes_totales', 'passif_total'}

# Les sociétés de personnes n'ont pas de « StockholdersEquity » : la part des associés, avec ou sans les minoritaires.
ASSOCIES = [('PartnersCapital', 'PartnersCapitalIncludingPortionAttributableToNoncontrollingInterest'), ('MembersEquity', None)]

_TOUTES_VENTES = set(VENTES) | set(VENTES_D_UN_METIER)
_ETIQUETTES_DUREE = _TOUTES_VENTES | {e for l in DUREE.values() for e in l}
_ETIQUETTES_INSTANT = {e for l in INSTANT.values() for e in l}
_ETIQUETTES_INSTANT |= {e for c in ASSOCIES for e in c if e}
# une étiquette de vente que le robot ne connaît pas peut encore servir de second témoin à un total du compte de résultat ; ni un coût, ni
# une activité vendue, ni un flux de trésorerie, même quand leur nom contient « Revenue »
_AUTRE_VENTE = re.compile(r'^(?!.*(Cost|ProForma|Deferred|DisposalGroup|Discontinued|IncreaseDecrease|Payments|Proceeds|Expense))(.*(Revenue|Sales|Taxes$)|.*Income$)')


# --- Les règles en plus d'une lecture hors des dollars ordinaires (rapports marqués « converti ») ------------------------
# Les postes qui s'additionnent en un seul montant : pris dans un même dépôt.
_SOMMES = [
    ('tresorerie', 'placements', 'treso_et_placements', 'placements_echeance', 'placements_echeance_lt'),
    ('dette_lt', 'dette_ct', 'dette_totale', 'dette_portee', 'dette_ct_toute', 'emprunts_ct', 'papier_commercial', 'autres_emprunts_ct',
     'loyers', 'loyers_lt', 'loyers_ct', 'credit_bail', 'credit_bail_lt', 'credit_bail_ct', *DETTES_RARES, *CONVERTIBLES, *DETTES_BORNES, LIGNE_DE_CREDIT),
    ('goodwill', 'incorporels', 'incorporels_fini', 'incorporels_indefini', 'incorporels_et_ecart', 'incorporels_marques',
     'incorporels_franchises', 'incorporels_licences', 'incorporels_autres'),
]
_SOMMES_DE_FLUX = ('flux_exploitation', 'investissements')
GROUPES_STRICTS = _SOMMES + [g for g in GROUPES_BILAN if not set(g) & {e for s in _SOMMES for e in s}]
# Une dette du bilan sous une étiquette que la lecture ne prend pas : un zéro n'est alors pas prouvé.
_UNE_DETTE = re.compile(r'^(?!.*(Payments|Proceeds|Repayment|Securit|Receivable|Issuance|Cost|Interest|FairValue|Maturit|Asset|Deferred|Investment|Held'
                        r'|Extinguishment|Amortization|Face|Unused|Maximum|Capacity|Forgiv|Allowance|Instrument|Maturing|BadDebt|NotAssumed))(.*(LoansPayable|NotesPayable|Borrowings|BankLoans|BankDebt|Debt))')


def d_un_depot(depots, groupe, table):
    """{grandeur: (valeur, étiquette)} des grandeurs de `groupe`, toutes du même dépôt. depots : les postes de chaque dépôt, le
    préféré d'abord. Le préféré qui en porte donne le groupe ; un autre ne le remplace que s'il redit ses montants (à 0,1 % près : milliers
    arrondis) et en ajoute ; sinon le préféré reste, sans mélange."""
    etiquettes = [e for g in groupe for e in table.get(g, [])]
    res = {}
    for p in depots:
        x = {e: p[e] for e in etiquettes if e in p}
        if not res:
            res = x
            continue
        redit = all(egal(x[e], v, 0.001) for e, v in res.items() if e in x)
        complet = all(not v or any(egal(y, v, 0.001) for y in x.values()) for v in res.values()) and len(x) > len(res)
        # le total de la dette longue, que le préféré détaille sans le donner (Jinko 2023) : le détail tient dans ce total
        details = [v for e, v in res.items() if e.startswith('LongTerm') or e == 'NotesPayable' and e not in x]
        total = 'LongTermDebt' in x and 'LongTermDebt' not in res and sum(details) <= x['LongTermDebt'] \
            and all(not v or e in x or e.startswith('LongTerm') or e == 'NotesPayable' for e, v in res.items())
        if redit and (complet or total):
            res = x
    return grandeurs(res, {g: table[g] for g in groupe if g in table})


def remplaces_par_un_rectificatif(res):
    """Un rectificatif (20-F/A, 10-K/A) qui redonne le dernier exercice d'un rapport avec un autre résultat net refait ses comptes : ce que ce
    rapport-là disait de cet exercice ne se mêle plus au sien (CCM, décembre 2026). Les rapports des autres années ne bougent pas."""
    net = lambda p: premier(p, ['ProfitLoss', 'NetIncomeLoss'])
    for r in sorted((r for r in res.values() if r['rectificatif'] and r['exercices']), key=lambda r: r['depot']):
        fin = max(r['exercices'])
        x = net(r['exercices'][fin])
        for avant in res.values():
            if x and avant['depot'] < r['depot'] and max(avant['exercices'], default=None) == fin:
                y = net(avant['exercices'][fin])
                if y and x[1] == y[1] and not egal(x[0], y[0], 0.02):
                    del avant['exercices'][fin]


def erreur_isolee(vus, dates_de_depot, etiquette, valeur, depot):
    """La valeur d'une étiquette que ne redit aucun dépôt, alors qu'un dépôt d'avant et un d'après en donnent une même autre : celle-ci
    (SEED 2016, 3 575 000 au lieu de 54 509 000) ; None sinon."""
    autres = [(d, p[etiquette]) for d, p in zip(dates_de_depot, vus) if etiquette in p]
    if any(d != depot and egal(x, valeur) for d, x in autres):
        return None
    for d, x in autres:
        if d > depot and any(a < depot and egal(y, x) for a, y in autres):
            return x
    return None


# --- Lire --------------------------------------------------------------------------------------------------------------

def jour(x):
    return date.fromisoformat(x)


# Les totaux qui disent qu'une société recopie ses comptes dans une deuxième monnaie pour le lecteur (« convenience translation »).
TOTAUX_DE_DEVISE = ['Assets', 'LiabilitiesAndStockholdersEquity', 'StockholdersEquity', 'CashAndCashEquivalentsAtCarryingValue', 'NetIncomeLoss',
                    'ProfitLoss', 'Revenues', 'RevenueFromContractWithCustomerExcludingAssessedTax']
MONNAIE = re.compile(r'[A-Z]{3}')
ASSEZ_DE_MONTANTS = 50  # un rapport annuel plus court (une correction de quelques lignes) ne dit pas en quoi les comptes sont tenus
TROP_PROCHE = 0.75  # deux monnaies presque aussi présentes l'une que l'autre : laquelle est la conversion ne se voit pas


def autres_monnaies(companyfacts, fins=None):
    """Les monnaies dans lesquelles la société convertit ses comptes pour le lecteur : dans un même rapport, au moins trois totaux d'un même
    exercice (clos à une date de `fins`, ou n'importe laquelle) sont écrits en dollars et dans cette monnaie, avec un rapport différent de 1."""
    faits = (companyfacts.get('facts') or {}).get('us-gaap') or {}
    convertis = {}  # (rapport, monnaie, clôture) : les totaux écrits à un autre cours
    for e in TOTAUX_DE_DEVISE:
        unites = (faits.get(e) or {}).get('units', {})
        dollars = {(f.get('accn'), f.get('start'), f['end']): f['val'] for f in unites.get('USD', [])
                   if f.get('form') in FORMES and (fins is None or f['end'] in fins)}
        for unite, liste in unites.items():
            if unite == 'USD' or not MONNAIE.fullmatch(unite):
                continue
            for f in liste:
                x = dollars.get((f.get('accn'), f.get('start'), f['end']))
                if x and f['val'] and f.get('form') in FORMES and abs(f['val'] / x - 1) > 0.001:
                    convertis.setdefault((f.get('accn'), unite, f['end']), set()).add(e)
    return {unite for (_, unite, _), totaux in convertis.items() if len(totaux) >= 3}


def montants_par_monnaie(companyfacts):
    """{numéro du rapport: (dépôt, formulaire, {monnaie: nombre de montants})}. Un montant : une étiquette sur une période."""
    lus = {}
    for e, contenu in ((companyfacts.get('facts') or {}).get('us-gaap') or {}).items():
        for unite, liste in contenu.get('units', {}).items():
            if not MONNAIE.fullmatch(unite):
                continue
            for f in liste:
                lus.setdefault(f['accn'], (f['filed'], f.get('form'), {}))[2].setdefault(unite, set()).add((e, f.get('start'), f['end']))
    return {n: (depot, forme, {m: len(s) for m, s in monnaies.items()}) for n, (depot, forme, monnaies) in lus.items()}


def _en_tete(monnaies):
    """La monnaie la plus présente d'un rapport ; None à égalité."""
    rang = sorted(monnaies.values(), reverse=True)
    return max(monnaies, key=monnaies.get) if len(rang) < 2 or rang[0] > rang[1] else None


def monnaie_des_comptes(companyfacts, imposee=None):
    """(monnaie, rapports à lire) : la monnaie dans laquelle la société tient ses comptes, et les numéros des rapports qui les donnent dans
    cette monnaie (None : tous). imposee : la monnaie du numéro actuel, pour lire un ancien numéro de la même société.

    Sans conversion (autres_monnaies), rien ne change : dollars, tous les rapports. Avec conversion, la monnaie des comptes est celle qui
    porte le plus de montants dans le dernier rapport annuel : les comptes entiers et toutes les années sont dans cette monnaie, la
    conversion ne recopie que la dernière (parfois deux) et pas tout. Si la seconde monnaie en porte au moins les trois quarts, on ne
    choisit pas : (None, aucun rapport). Seuls les rapports tenus dans cette monnaie sont lus : ni les dollars de conversion d'un rapport,
    ni les comptes d'avant un changement de monnaie."""
    convertie = bool(autres_monnaies(companyfacts))
    if not convertie and imposee in (None, 'USD'):
        return 'USD', None
    montants = montants_par_monnaie(companyfacts)
    monnaie = imposee
    if monnaie is None:
        annuels = sorted((depot, n, m) for n, (depot, forme, m) in montants.items() if forme in FORMES)
        pleins = [x for x in annuels if sum(x[2].values()) >= ASSEZ_DE_MONTANTS]
        if not annuels:
            return None, set()
        dernier = (pleins or annuels)[-1][2]
        rang = sorted(dernier.values(), reverse=True)
        if len(rang) > 1 and rang[1] >= TROP_PROCHE * rang[0]:
            return None, set()
        monnaie = _en_tete(dernier)
    return monnaie, {n for n, (_, _, m) in montants.items() if _en_tete(m) == monnaie}


def portes_ailleurs(faits, monnaie):
    """{date: {'goodwill' | 'incorporels' | 'placements' | 'dette': montants}} : ce qu'un dépôt porte à cette date, quels que soient la
    monnaie et le formulaire. Une lecture convertie qui n'en a rien ne peut alors publier ni zéro ni partie (NBIS 2022, CANG 2023).
    Pour les placements, les montants sont les trésoreries, dans la monnaie des comptes, des dépôts qui en portent ; des placements d'au plus
    2 % de la caisse du même dépôt, dans la même monnaie, ne comptent pas (JFU 2021 : 0,7 pour 397)."""
    familles = {'goodwill': INSTANT['goodwill'], 'incorporels': [e for g, l in INSTANT.items() if g.startswith('incorporels') for e in l],
                'placements': INSTANT['placements'] + INSTANT['treso_et_placements'],
                'dette': [e for g in _SOMMES[1] if not g.startswith('loyers') for e in INSTANT.get(g, [])]}
    instants = lambda e: ((unite, f) for unite, l in (faits.get(e) or {}).get('units', {}).items() for f in l if f['val'] and not f.get('start'))
    caisses = {}  # (dépôt, date, monnaie) : ses trésoreries
    for e in INSTANT['tresorerie']:
        for unite, f in instants(e):
            caisses.setdefault((f.get('accn'), f['end'], unite), set()).add(f['val'])
    res = {}
    for famille, etiquettes in familles.items():
        for e in etiquettes:
            for unite, f in instants(e):
                if famille == 'placements':
                    siennes = caisses.get((f.get('accn'), f['end'], unite)) or [
                        x for (n, d, _), l in caisses.items() if (n, d) == (f.get('accn'), f['end']) for x in l]
                    if f['val'] <= 0.02 * max(siennes, default=0):
                        continue
                vus = res.setdefault(f['end'], {}).setdefault(famille, set())
                if famille == 'placements':
                    vus |= caisses.get((f.get('accn'), f['end'], monnaie), set())
    return res


def converties_par_rapport(faits, monnaie):
    """{numéro du rapport: {clôture: cours}} : les clôtures dont il écrit au moins trois totaux en `monnaie` et en dollars, à un autre cours."""
    vus = {}
    for e in TOTAUX_DE_DEVISE:
        unites = (faits.get(e) or {}).get('units', {})
        dollars = {(f.get('accn'), f.get('start'), f['end']): f['val'] for f in unites.get('USD', []) if f.get('form') in FORMES}
        for f in unites.get(monnaie, []):
            x = dollars.get((f.get('accn'), f.get('start'), f['end']))
            if x and f['val'] and f.get('form') in FORMES and abs(f['val'] / x - 1) > 0.001:
                vus.setdefault((f['accn'], f['end']), {})[e] = f['val'] / x
    res = {}
    for (n, fin), cours in vus.items():
        if len(cours) >= 3:
            res.setdefault(n, {})[fin] = sorted(cours.values())[len(cours) // 2]
    return res


def dettes_en_dollars_seulement(faits, monnaie, jumeaux, cours):
    """Marque « !incomplete:étiquette » (montant au cours du rapport) la clôture d'un rapport converti dont une dette n'est écrite qu'en
    dollars : la lire dans la monnaie des comptes l'oublierait (FXHO 2024 : le crédit-bail). Sauf si un autre poste de dette du rapport porte ce montant, au cours du rapport ou tel quel
    (un montant de la monnaie des comptes balisé « dollars »)."""
    etiquettes = [e for g in _SOMMES[1] if not g.startswith('loyers') for e in INSTANT.get(g, [])]
    ecrits, seuls = {}, []
    for e in etiquettes:
        unites = (faits.get(e) or {}).get('units', {})
        redits = {(f.get('accn'), f['end']) for f in unites.get(monnaie, [])}
        for f in unites.get(monnaie, []):
            ecrits.setdefault((f.get('accn'), f['end']), []).append(f['val'])
        seuls += [(e, f) for f in unites.get('USD', []) if f['val'] and not f.get('start') and (f.get('accn'), f['end']) not in redits]
    for e, f in seuls:
        c = cours.get(f.get('accn'), {}).get(f['end'])
        j = jumeaux.get(f.get('accn'))
        montants = ecrits.get((f['accn'], f['end']), [])
        montants = montants + [a + b for i, a in enumerate(montants) for b in montants[i + 1:]]  # LI 2022 : deux lignes de crédit, une somme
        if c and j and not any(egal(y, f['val'], 0.001) or egal(y, f['val'] * c, 0.02) for y in montants):
            j['dates'].setdefault(f['end'], {})['!incomplete:' + e] = f['val'] * c


def lire_les_jumeaux(exos, raps, anciens):
    """Une année convertie pour le lecteur se lit dans les lignes que le rapport a converties : les mêmes postes, des mêmes dépôts, que la
    lecture en dollars, mais dans la monnaie des comptes. Ni note de plus, ni rapport suivant qui ne redit qu'une partie de l'état."""
    jumeaux = lambda a: {n: r['jumeau_de'] for n, r in a.items() if 'jumeau_de' in r}
    converties = {f for a in (raps, *anciens) for r in a.values() for f in r.get('fins_converties', ())}
    if not converties:
        return exos
    autres = lire_exercices(jumeaux(raps), *[jumeaux(a) for a in anciens])
    res = []
    for x in exos:
        proche = lambda f: abs((jour(f) - jour(x['fin'])).days) <= 10
        y = next((y for y in autres if proche(y['fin'])), None) if any(proche(f) for f in converties) else None
        if y:
            # ce que seul le rapport entier dit : une dette ou des incorporels vus ; et les incorporels, si la conversion n'en recopie aucun
            repris = ['dette_non_lue', *(k for k in x['v'] if k.endswith('_ailleurs'))]
            if not any((k == 'goodwill' or k.startswith('incorporels')) and not k.endswith('_ailleurs') for k in y['v']):
                repris += [k for k in x['v'] if k == 'goodwill' or k.startswith('incorporels')]
            v = {**y['v'], **{k: x['v'][k] for k in repris if k in x['v']}}
            etiquettes = {**y['etiquettes'], **{k: x['etiquettes'][k] for k in repris if k in x['etiquettes']}}
            avant = x['actions_avant']
            if avant and x['v'].get('actions') and v.get('actions'):
                avant = avant / x['v']['actions'] * v['actions']
            x = {**x, 'v': v, 'etiquettes': etiquettes, 'preuve_ca': y['preuve_ca'], 'actions_avant': avant}
        res.append(x)
    # le rapport converti compte les actions d'avant un regroupement que le suivant redit, comme les années voisines (WETO 2025) : là
    # seulement où son nombre jure d'au moins vingt fois avec les deux voisines, et pas celui du rapport entier
    loin = lambda a, b: not 1 / 20 < a / b < 20
    nombres = [x['v'].get('actions') for x in res]
    for i in range(1, len(res) - 1):
        a, x, b, entier = nombres[i - 1], nombres[i], nombres[i + 1], exos[i]['v'].get('actions')
        if a and x and b and entier and loin(x, a) and loin(x, b) and not (loin(entier, a) or loin(entier, b)):
            res[i] = {**res[i], 'v': {**res[i]['v'], 'actions': entier},
                      'actions_avant': res[i]['actions_avant'] and res[i]['actions_avant'] / x * entier}
    return res


# --- Les rapports écrits sans leur échelle --------------------------------------------------------------------------------
# Certains écrivent leurs montants en milliers sans le dire dans la copie pour machines : tout y est mille fois trop petit. a_l_echelle ne les
# voit pas quand ils sont les plus nombreux : c'est alors le rapport juste qu'il écarte. Règle mesurée sur toute l'archive (1er janvier 2027).
EN_MILLIERS = 0.85  # un rapport écrit en milliers : au moins cette part de multiples de 1 000
BRUTS_AU_PLUS = 0.15  # un rapport sans son échelle : au plus cette part de multiples de 1 000…
PETITS_AU_MOINS = 0.90  # … et au moins cette part de montants sous SANS_ECHELLE_SOUS
SANS_ECHELLE_SOUS = 1_000_000


def rapports_sans_echelle(companyfacts, monnaie='USD', taxonomie='us-gaap', formes=FORMES):
    """Les numéros des rapports entiers écrits sans leur échelle, parmi ceux des `formes` (les annuels ; les trimestres y ajoutent les leurs,
    BGSF 2023 et 2024, confirmés par un second témoin : faits_trimestriels.rapports_sans_echelle). Un tel rapport est brut (BRUTS_AU_PLUS, PETITS_AU_MOINS) et un
    autre, en milliers, donne la moitié au moins de leurs montants communs (mêmes étiquette et dates, deux au moins) mille fois plus grands,
    à 0,5 % près ; ou bien il redonne, de même, les montants d'un rapport déjà reconnu. Sans témoin, rien n'est reconnu."""
    rapports = {}  # numéro : {(étiquette, début, clôture): montant}, zéros à part
    for e, contenu in ((companyfacts.get('facts') or {}).get(taxonomie) or {}).items():
        for f in contenu.get('units', {}).get(monnaie, []):
            if f.get('form') in formes and f.get('val') and f.get('accn'):
                rapports.setdefault(f['accn'], {})[e, f.get('start'), f['end']] = f['val']
    en_milliers = {n: sum(x % 1000 == 0 for x in m.values()) / len(m) for n, m in rapports.items()}
    bruts = {n for n, m in rapports.items()
             if en_milliers[n] <= BRUTS_AU_PLUS and sum(abs(x) < SANS_ECHELLE_SOUS for x in m.values()) >= PETITS_AU_MOINS * len(m)}
    temoins = [n for n in rapports if en_milliers[n] >= EN_MILLIERS]

    def partagent(a, b, fois):
        communs = rapports[a].keys() & rapports[b].keys()
        n = sum(abs(rapports[b][k] / rapports[a][k] - fois) <= 0.005 * fois for k in communs)
        return n >= 2 and 2 * n >= len(communs)

    pris = {a for a in bruts if any(partagent(a, b, 1000) for b in temoins)}
    while plus := {a for a in bruts - pris if any(partagent(a, b, 1) for b in pris)}:
        pris |= plus
    return pris


def lu_sans_echelle(v, recents, fin):
    """Vrai si l'exercice clos le `fin`, lu avec les montants `v`, doit être retiré en entier : tous les rapports retenus qui parlent de lui
    sont sans échelle, ou l'un de ses montants ne vient que d'un tel rapport. Rien n'est corrigé. recents : les rapports retenus."""
    parlent = [(r, f) for r in recents if (f := _cloture(r, fin))]
    if not any(r.get('sans_echelle') for r, _ in parlent):
        return False
    if all(r.get('sans_echelle') for r, _ in parlent):
        return True
    siens, autres = set(), set()
    for r, f in parlent:
        vus = siens if r.get('sans_echelle') else autres
        vus.update(r['exercices'][f].values())
        for d, p in r['dates'].items():
            if abs((jour(d) - jour(fin)).days) <= 10:
                vus.update(p.values())
    return any(x and x in siens and x not in autres for k, x in v.items() if k != 'actions' and isinstance(x, (int, float)))


def rapports(companyfacts, monnaie='USD', seulement=None):
    """{numéro du rapport: {'depot', 'exercices': {fin: {étiquette: valeur}}, 'dates': {jour: {étiquette: valeur}}}} : les rapports annuels
    d'une société, dans la monnaie `monnaie` (les dollars d'ordinaire) et aux normes américaines ; `seulement` : les numéros de rapport à
    lire (monnaie_des_comptes). Une durée ne compte que si elle fait un an (350 à 380 jours : 52 ou 53 semaines)."""
    res = {}
    if monnaie is None:
        return res
    faits = (companyfacts.get('facts') or {}).get('us-gaap') or {}
    converti = monnaie != 'USD' or seulement is not None
    jumeaux, fins_converties = {}, {}  # les seuls montants écrits aussi en dollars dans le même rapport ; les clôtures qu'il convertit
    if monnaie != 'USD':
        fins_converties = converties_par_rapport(faits, monnaie)
    for e, contenu in faits.items():
        duree = e in _ETIQUETTES_DUREE or e in ACTIONS or e in PAR_ACTION
        instant = e in _ETIQUETTES_INSTANT
        temoin = not duree and not instant and _AUTRE_VENTE.search(e)
        dette = converti and not duree and not instant and _UNE_DETTE.search(e)
        if not (duree or instant or temoin or dette):
            continue
        dollars = set()
        if monnaie != 'USD' and e not in ACTIONS:
            dollars = {(f.get('accn'), f.get('start'), f['end'])
                       for f in contenu.get('units', {}).get('USD/shares' if e in PAR_ACTION else 'USD', [])}
        for f in contenu.get('units', {}).get('shares' if e in ACTIONS else monnaie + '/shares' if e in PAR_ACTION else monnaie, []):
            if f.get('form') not in FORMES or (seulement is not None and f['accn'] not in seulement):
                continue
            fin, debut = f['end'], f.get('start')
            if fin > f['filed']:
                continue  # une date fausse : personne ne publie un exercice qui n'est pas fini
            if debut is None:
                if not (instant or dette and f['val']):
                    continue
                ou = 'dates'
            else:
                if instant or dette or not 350 <= (jour(fin) - jour(debut)).days <= 380:
                    continue
                ou = 'exercices'
            r = res.setdefault(f['accn'], {'depot': f['filed'], 'exercices': {}, 'dates': {}})
            cle = '!dette' if dette else '~' + e if temoin else e
            if converti:
                r['converti'] = True
                r['rectificatif'] = f['form'].endswith('/A')
            r[ou].setdefault(fin, {}).setdefault(cle, f['val'])
            if fins_converties and (e in ACTIONS or (f.get('accn'), debut, fin) in dollars):
                j = jumeaux.setdefault(f['accn'], {'depot': f['filed'], 'exercices': {}, 'dates': {}, 'converti': True,
                                                   'rectificatif': r['rectificatif'], 'jumeau': True})
                j[ou].setdefault(fin, {}).setdefault(cle, f['val'])
    ajouter_incorporels_des_trimestriels(res, faits, monnaie, seulement)
    if converti:
        remplaces_par_un_rectificatif(res)
        for n, j in jumeaux.items():  # ce qu'un rectificatif remplace l'est aussi dans le jumeau, que le rectificatif recopie ou non
            j['exercices'] = {f: p for f, p in j['exercices'].items() if f in res[n]['exercices']}
    dettes_en_dollars_seulement(faits, monnaie, jumeaux, fins_converties)
    if converti:
        ailleurs = portes_ailleurs(faits, monnaie)
        cours = sorted(c for fins in fins_converties.values() for c in fins.values()) if monnaie != 'USD' else []
        for r in res.values():
            r['ailleurs'] = ailleurs
            if cours:
                r['cours'] = cours[len(cours) // 2]  # l'ordre de grandeur d'un dollar, pour les seuils comptés en dollars
    for n, j in jumeaux.items():
        res[n]['jumeau_de'], res[n]['fins_converties'] = j, set(fins_converties.get(n, ()))
    for n in rapports_sans_echelle(companyfacts, monnaie) & res.keys():
        res[n]['sans_echelle'] = True  # gardé pour a_l_echelle et les habitudes ; ses exercices sont retirés à la fin de la lecture
        if n in jumeaux:
            jumeaux[n]['sans_echelle'] = True
    for r in [*res.values(), *jumeaux.values()]:
        if r['exercices']:
            # un compte de résultat montre trois ans, quatre avec un exercice de transition ; au-delà, c'est un tableau depuis la création
            debut = (jour(max(r['exercices'])) - timedelta(days=1150)).isoformat()
            r['exercices'] = {f: p for f, p in r['exercices'].items() if f >= debut}
    return res


def ajouter_incorporels_des_trimestriels(res, faits, monnaie='USD', seulement=None):
    """Les incorporels d'une clôture qu'aucun rapport annuel ne balise, mais que les rapports trimestriels de l'année suivante redonnent en
    comparatif (Alphabet 2025 : 1 283 à côté de 33 380 d'écart d'acquisition). Seulement quand le trimestriel porte, à la même date, le même
    écart d'acquisition que le rapport annuel : c'est alors le même bilan. Le dernier trimestriel déposé l'emporte."""
    siens = [e for g, l in INSTANT.items() if g.startswith('incorporels') for e in l]
    baliges = {d for r in res.values() for d, p in r['dates'].items() if any(e in p for e in siens)}
    total, ecart = INSTANT['incorporels'][0], INSTANT['goodwill'][0]
    lus = {}  # (rapport, date) : {étiquette: valeur}
    for e in (total, ecart):
        for f in (faits.get(e) or {}).get('units', {}).get(monnaie, []):
            if f.get('form') in ('10-Q', '10-Q/A') and (seulement is None or f['accn'] in seulement) and not f.get('start') and f['end'] <= f['filed']:
                lus.setdefault((f['filed'], f['accn'], f['end']), {}).setdefault(e, f['val'])
    for (_, _, d), p in sorted(lus.items(), reverse=True):
        if d in baliges or total not in p or ecart not in p:
            continue
        for r in res.values():
            postes = r['dates'].get(d)
            if postes and postes.get(ecart) == p[ecart]:
                postes.setdefault(total, p[total])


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
        planchers.append(0.5 * v['exploitation'])  # des charges existent ; mais une plus-value peut gonfler ce résultat (Clearway 2022)
    plancher = max(planchers, default=0)
    return {e: x for e, x in c.items() if plancher <= 0 or x >= plancher * 0.995}


def prouvees(postes):
    """[(étiquette, valeur)] des ventes égales à un total du compte de résultat, la mieux prouvée d'abord."""
    t = list(totaux(postes).values())
    c = candidates(postes)
    g = {k: x[0] for k, x in grandeurs(postes, DUREE).items()}
    charges = g.get('charges_totales') or g.get('charges_exploitation')
    # avant impôt + charges - produits hors exploitation (Ares) : trois postes, donc un accord au demi-millième seulement
    exact = g['avant_impot'] + charges - g['hors_exploitation'] if charges and 'avant_impot' in g and 'hors_exploitation' in g else 0
    notes = [(-sum(1 for x in t if egal(v, x)) - (exact > 0 and egal(v, exact, 0.0005)), VENTES.index(e) if e in VENTES else 99, e, v) for e, v in c.items()]
    return [(e, v) for n, _, e, v in sorted(notes) if n]


def habitudes(liste):
    """Ce que les autres exercices de la société apprennent. liste : [(fin, postes)] de chaque exercice de chaque rapport.

    Renvoie (étiquettes, façons, accises) ; les deux premières, {nom: (pour, contre)} en nombre d'exercices :
    - étiquettes : combien de fois une étiquette de vente était le total, et combien de fois elle ne l'était pas alors qu'un autre chiffre
      l'était. Le total : celui que prouve le compte de résultat du rapport ; sans cette preuve, pour une étiquette de métier, celui que la
      société publie pour le même exercice, dans un autre rapport, sous une étiquette de ventes totales ;
    - façons : combien de fois une façon de recalculer les ventes (totaux) retombait sur une étiquette de vente, et combien de fois non ;
    - accises : les façons qui donnent les ventes publiées moins les droits d'accise, publiés à part au moins une fois (Altria)."""
    pour, contre, facons, accises = {}, {}, ({}, {}), set()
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
        droits = postes.get('~ExciseAndSalesTaxes')
        for k, t in totaux(postes).items():
            if droits and droits > 0 and any(egal(v - droits, t) for v in c.values()):
                accises.add(k)
            if c:
                facons[0 if any(egal(v, t) for v in c.values()) else 1].setdefault(k, set()).add(fin)
    compte = lambda a, b: {e: (len(a.get(e, ())), len(b.get(e, ()))) for e in set(a) | set(b)}
    return compte(pour, contre), compte(*facons), accises


def ventes(postes, usages):
    """(valeur, étiquette ou façon, preuve) du chiffre d'affaires d'un exercice dans un rapport ; None s'il n'y en a pas de sûr.

    preuve : 3, égal au compte de résultat du rapport ; 2, l'étiquette qui l'est les autres années ; 1, la seule information.
    usages : habitudes()."""
    etiquettes, facons, accises = usages
    p, c, t = prouvees(postes), candidates(postes), totaux(postes)
    pour = lambda e: etiquettes.get(e, (0, 0))[0]
    contre = lambda e: etiquettes.get(e, (0, 0))[1]
    # les étiquettes de ventes totales, sans celles que le compte de résultat dément d'habitude (quelques hasards ne suffisent pas)
    bonnes = {e: x for e, x in c.items() if e in VENTES and not (contre(e) >= 4 and contre(e) > pour(e))}
    total = max((k for k in ('Revenues', 'SalesRevenueNet') if k in bonnes), key=bonnes.get, default=None)
    if p and not (p[0][0] not in VENTES and total and bonnes[total] > 1.015 * p[0][1]):  # les ventes de biens et leur coût : une partie
        return p[0][1], p[0][0], 3
    banque = t.get('intérêts nets + autres produits')
    if banque:
        return banque, 'intérêts nets + autres produits', 3  # deux lignes publiées, additionnées comme dans le rapport d'une banque
    # une société qui publie ses ventes avant droits d'accise (Molson Coors, Altria) : le compte de résultat donne celles qui restent
    for k in sorted(accises & set(t)):
        if any(0.3 * v < t[k] < v for v in c.values()):
            return t[k], k, 3
    marge = 'marge brute + coût des ventes'
    if bonnes:
        plus_grand = lambda x: total and bonnes[total] > 1.015 * x  # le total publié dans le même rapport dépasse : x n'est qu'une partie
        # toujours confirmée ailleurs, sans une exception
        sures = [e for e in bonnes if pour(e) >= 3 and not contre(e)]
        if sures:
            e = max(sures, key=lambda e: (pour(e), -VENTES.index(e)))
            return (bonnes[total], total, 2) if plus_grand(bonnes[e]) else (bonnes[e], e, 2)
        # marge brute + coût des ventes, toujours juste ailleurs : ici, l'étiquette publiée est autre chose (un carnet de commandes…)
        if t.get(marge, 0) > 0 and marge in facons and facons[marge][0] >= 3 and not facons[marge][1]:
            return t[marge], marge, 3
        connues = [e for e in bonnes if pour(e) > contre(e)]
        if connues:
            e = max(connues, key=lambda e: (pour(e), -VENTES.index(e)))
            if not plus_grand(bonnes[e]):
                return bonnes[e], e, 2
        if 'RevenuesNetOfInterestExpense' in bonnes:
            e = 'RevenuesNetOfInterestExpense'
        else:
            e = max(bonnes, key=lambda k: (bonnes[k], -VENTES.index(k)))  # un sous-total est plus petit que le total
            if 'Revenues' in bonnes and bonnes['Revenues'] >= 0.6 * bonnes[e]:
                e = 'Revenues'  # les contrats avant pertes de couverture dépassent le total (Vistra)
        if contre(e) > pour(e):  # une étiquette déjà démentie cède à deux totaux indépendants d'accord (BKV)
            accord = [k for k, x in t.items() if x > 0 and any(egal(x, y, 0.0005) for k2, y in t.items() if k2 != k)]
            if accord:
                return t[accord[0]], accord[0], 3
        metiers = [k for k in c if k not in VENTES and pour(k) > contre(k) and c[k] > 2 * bonnes[e]]
        if metiers:  # des loyers toujours confirmés, à côté de quelques contrats (Camden)
            e = max(metiers, key=pour)
            return c[e], e, 2
        return bonnes[e], e, 1
    # aucune étiquette de ventes totales : une façon de recalculer qui retombe presque toujours dessus. Les « charges d'exploitation »
    # excluent souvent le coût des ventes : cette façon-là ne compte que si elle n'a jamais été démentie
    fiables = sorted(((facons[k][0], k) for k in t if t[k] > 0 and k in facons and facons[k][0] >= max(3, 3 * facons[k][1])
                      and not (k.endswith("charges d'exploitation") and facons[k][1])), reverse=True)
    if fiables:
        return t[fiables[0][1]], fiables[0][1], 3
    if t.get(marge, 0) > 0 and facons.get(marge, (0, 0))[0] >= 3:
        return t[marge], marge, 3  # démentie seulement par une étiquette de métier, d'avant droits d'accise (Constellation Brands)
    habituelles = sorted(((pour(e), e) for e in c if pour(e) > contre(e)), reverse=True)
    if habituelles:
        e = habituelles[0][1]
        return c[e], e, 2
    # deux totaux indépendants d'accord, ou un total et une étiquette de vente peu courante
    temoins = [x for e, x in postes.items() if e[0] == '~' and x]
    for k, x in t.items():
        autres = [y for k2, y in t.items() if k2 != k]
        if x > 0 and (any(egal(x, y) for y in temoins) or any(egal(x, y, 0.0005) for y in autres)) and not k.endswith("charges d'exploitation"):
            return x, k, 3
    return None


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


def nets(postes):
    """Les résultats nets part du groupe qu'un rapport permet, le plus direct d'abord : [(montant, sûr, soutenu)].

    sûr : l'étiquette de la part du groupe, ou le total moins les minoritaires. soutenu : vrai si un autre poste du même rapport dit à peu
    près la même chose (avant impôt - impôt, total, bénéfice par action x actions), faux si tous disent autre chose, None s'il n'y en a pas.
    Un montant qu'aucun poste ne rapproche à un facteur 300 (une erreur d'échelle) n'est pas donné."""
    g = {k: x[0] for k, x in grandeurs(postes, DUREE).items() if k in ('net_groupe', 'net_total', 'net_ordinaires', 'minoritaires', 'avant_impot', 'impot')}
    par_action, actions = premier(postes, PAR_ACTION), premier(postes, ACTIONS)
    temoins = {}
    if 'avant_impot' in g and 'impot' in g:
        temoins['impot'] = g['avant_impot'] - g['impot']
    if par_action and actions and abs(par_action[0]) >= 0.05:
        temoins['action'] = par_action[0] * actions[0]
    for k in ('net_groupe', 'net_total', 'net_ordinaires'):
        if k in g:
            temoins[k] = g[k]
    pres = lambda a, b: a * b > 0 and 0.75 < a / b < 4 / 3
    possibles = []
    if 'net_groupe' in g:
        possibles.append((g['net_groupe'], True, 'net_groupe'))
    if 'net_total' in g and 'minoritaires' in g:
        x, ordinaires = g['net_total'] - g['minoritaires'], g.get('net_ordinaires')
        if ordinaires and not pres(x, ordinaires):
            # les minoritaires, balisés avec le signe contraire (Freeport 2019) ; sinon, une partie seulement d'entre eux (TPG)
            x = g['net_total'] + g['minoritaires'] if pres(g['net_total'] + g['minoritaires'], ordinaires) else None
        if x is not None:
            possibles.append((x, True, 'net_total'))
    incertains = [(g[k], False, k) for k in ('net_ordinaires', 'net_total') if k in g and not (k == 'net_total' and 'minoritaires' in g)]
    if 'action' in temoins:  # le bénéfice par action tranche (PNC 2020, dont l'un des deux oublie l'activité vendue)
        incertains.sort(key=lambda p: not pres(p[0], temoins['action']))
    possibles += incertains
    res, credible = [], False
    for x, sur, source in possibles:
        autres = {k: y for k, y in temoins.items() if k != source and y}
        if x and 'action' in autres and not 1 / 300 < abs(x / autres['action']) < 300:
            del autres['action']  # le nombre d'actions est plus souvent à la mauvaise échelle que le résultat net (McDonald's)
        if not x or not autres:
            soutenu = None
        elif all(not 1 / 300 < abs(x / y) < 300 for y in autres.values()):
            continue
        else:
            soutenu = any(pres(x, y) for y in autres.values())
            if source == 'net_total':  # le total, dont on retire les minoritaires, se juge avant ce retrait
                soutenu = soutenu or pres(g['net_total'], temoins.get('impot', 0))
            elif source == 'net_groupe' and 'net_total' in g and 'minoritaires' in g:
                soutenu = soutenu or egal(abs(g['net_total'] - x), abs(g['minoritaires']), 0.1)
        if source == 'net_groupe':
            # de grands minoritaires éloignent la part du groupe de tous les autres postes ; seul un signe contraire à tous, pour un montant
            # comparable, dit que l'étiquette se trompe (Vivid Seats 2025)
            credible = soutenu is not False or not all(x * y < 0 and abs(x) > abs(y) / 2 for y in autres.values())
        elif credible:
            soutenu = False
        res.append((x, sur, soutenu))
    return res


def meilleur_net(rapports_nets):
    """Le résultat net d'un exercice d'après ce que chaque rapport permet (nets), le rapport préféré d'abord : le premier montant qui n'est
    pas démenti par son propre rapport, en commençant par ceux qui sont sûrs ; à défaut, le premier."""
    tous = [(x[2] is False, not x[1], rang_, k, x[0]) for rang_, l in enumerate(rapports_nets) for k, x in enumerate(l)]
    return min(tous)[4] if tous else None


def resultat_net(postes):
    """Le résultat net part du groupe d'un exercice dans un rapport ; None s'il n'y en a pas de crédible."""
    return meilleur_net([nets(postes)])


def nombre_d_actions(postes, net):
    """Le nombre moyen d'actions, remis à l'échelle quand le bénéfice par action montre des milliers pris pour des unités (McDonald's)."""
    x, par_action = premier(postes, ACTIONS), premier(postes, PAR_ACTION)
    if not x or x[0] <= 0:
        return None
    if net and par_action and abs(par_action[0]) >= 0.05:
        fois = net / par_action[0] / x[0]
        for k in (1e3, 1e6, 1e-3, 1e-6):
            if egal(fois, k, 0.15):
                return x[0] * k
    return x[0]


def bilan_du(raps, fin):
    """Le bilan de la clôture : {grandeur: (valeur, étiquette)}.

    Le dernier rapport qui porte ce bilan le donne : celui qui a un total « passif et capitaux propres » (ou « actif ») à cette date. Les
    rapports au même total décrivent le même bilan : une étiquette que le dernier ne met plus vient des autres (les placements de NVIDIA).
    Un rapport plus récent, sans ce total, redonne les capitaux propres et la trésorerie de cette date dans d'autres tableaux, minoritaires
    et sommes bloquées comprises : il ne sert que pour un groupe de postes (GROUPES_BILAN) resté tout à fait vide.
    Dans un rapport, un poste peut être daté d'un jour voisin de la clôture (exercices de 52 ou 53 semaines) : c'est le même bilan, puisque
    c'est le même rapport."""
    vus, depots = [], []
    strict = any(r.get('converti') for r in raps.values())
    for r in sorted(raps.values(), key=lambda r: r['depot'], reverse=True):
        postes = {}
        for d in sorted(r['dates'], key=lambda d: (abs((jour(d) - jour(fin)).days), d)):
            if abs((jour(d) - jour(fin)).days) > 10:
                break
            for e, v in r['dates'][d].items():
                postes.setdefault(e, v)
        if postes:
            vus.append(postes)
            depots.append(r['depot'])
    tous = vus
    # « Assets » seul peut venir d'une note sectorielle, sur un autre périmètre (Marsh 2021)
    passif = next((x for p in vus if (x := p.get('LiabilitiesAndStockholdersEquity'))), None)
    total = lambda p: p.get('LiabilitiesAndStockholdersEquity') if passif else p.get('Assets')
    reference = passif or next((x for p in vus if (x := total(p))), None)
    if reference:
        memes = [p for p in vus if total(p) and egal(total(p), reference, 0.001)]
        un = {e: v for p in reversed(memes) for e, v in p.items()}
        if strict:
            des_memes = [(d, p) for d, p in zip(depots, tous) if p in memes]
            for e, v in list(un.items()):
                depot = next(d for d, p in des_memes if e in p and p[e] == v)
                if (x := erreur_isolee(tous, depots, e, v, depot)) is not None:
                    un[e] = x
                    memes = [{**p, e: x} if e in p else p for p in memes]
        # hors des dollars ordinaires, un dépôt au total différent décrit un autre bilan : il ne complète pas celui-ci
        vus = [un] + [p for p in vus if total(p) is None or not strict and not egal(total(p), reference, 0.001)]
    trouves = [g for p in vus if (g := grandeurs(p, INSTANT))]
    groupes = GROUPES_STRICTS if strict else GROUPES_BILAN
    if strict and reference and trouves:
        # les postes qui s'additionnent viennent d'un seul des dépôts au même total, pas de leur réunion
        for groupe_ in _SOMMES:
            trouves[0] = {k: x for k, x in trouves[0].items() if k not in groupe_} | d_un_depot(memes, groupe_, INSTANT)
    trouves[1:] = sorted(trouves[1:], key=lambda g: ('passif_total' not in g, 'actif_total' not in g, not TOTAUX_BILAN & set(g)))
    if not reference:
        trouves.sort(key=lambda g: not TOTAUX_BILAN & set(g))
    groupe = {g: set(gr) for gr in groupes for g in gr}
    res = {}
    for g in trouves:
        # des placements sans leur trésorerie ne ferment pas le groupe (3M 2020)
        pris = set().union(*(groupe.get(k, {k}) for k in res if k != 'placements' or 'tresorerie' in res)) if res else set()
        res.update({k: x for k, x in g.items() if k not in pris})
    if 'tresorerie' in res and not {'placements', 'treso_et_placements'} & set(res):
        # la trésorerie et les placements ensemble, publiés plus tard à côté de la même trésorerie (Ford 2014)
        for g in trouves:
            if 'treso_et_placements' in g and 'tresorerie' in g and g['tresorerie'][0] == res['tresorerie'][0] <= g['treso_et_placements'][0]:
                res['treso_et_placements'] = g['treso_et_placements']
                break
    if strict:
        # un zéro ne se prouve pas quand un des dépôts de cette date porte une dette, lue ou non
        dettes = {e for g in _SOMMES[1] if not g.startswith('loyers') for e in INSTANT.get(g, [])} | {'!dette'}
        if x := next((p[e] for p in tous for e in p if e in dettes and p[e]), None):
            res['dette_non_lue'] = (x, '!dette')
    if strict:
        if seules := {k.split(':', 1)[1]: x for p in (memes if reference else tous) for k, x in p.items() if k.startswith('!incomplete:')}:
            res['dette_incomplete'] = (seules, '!incomplete')
        for r in raps.values():
            for d, familles in r.get('ailleurs', {}).items():
                if abs((jour(d) - jour(fin)).days) <= 10:
                    for famille, montants in familles.items():
                        deja = res.get(famille + '_ailleurs', (frozenset(),))[0]
                        res[famille + '_ailleurs'] = (deja | montants if famille == 'placements' else True, 'un dépôt')
    return res


def immobilisations_communes(raps):
    """La dernière date où un rapport donne les immobilisations sous leur nom ordinaire et un rapport, le même ou un autre, sous leur nom de 2019 :
    le second montant ÷ le premier (le couple le plus proche) ; None sans date commune."""
    ordinaire, reunie = INSTANT['immobilisations'][0], INSTANT['immobilisations_et_bail'][0]
    a, b = {}, {}
    for r in raps.values():
        for d, p in r['dates'].items():
            for e, res in ((ordinaire, a), (reunie, b)):
                if p.get(e, 0) > 0:
                    res.setdefault(d, set()).add(p[e])
    communes = set(a) & set(b)
    return min((y / x for d in [max(communes)] for x in a[d] for y in b[d]), key=lambda k: abs(k - 1)) if communes else None


def immobilisations(v, commun):
    """Les immobilisations d'un bilan (v) qui ne les donne que sous leur nom de 2019 ; None si rien ne prouve que c'est bien la ligne entière : certains
    n'y mettent que les biens pris en crédit-bail (Marathon Petroleum en 2019, 525 millions pour 40 870).

    La preuve : le montant était du même ordre que sous le nom ordinaire à la dernière date où l'on a les deux (commun, immobilisations_communes) ; à
    défaut, brut moins amortissements le redonne. Et il dépasse les seuls biens en crédit-bail, sans dépasser l'actif à long terme."""
    x = v.get('immobilisations_et_bail')
    if x is None or x <= 1.02 * v.get('biens_en_credit_bail', 0) or 'actif_total' in v and 'actif_ct' in v and x > v['actif_total'] - v['actif_ct']:
        return None
    if commun is not None:
        return x if 0.5 <= commun <= 2 else None
    brut, amorti = v.get('immobilisations_brutes'), v.get('immobilisations_amorties')
    return x if brut is not None and amorti is not None and egal(brut - amorti, x) else None


NOTABLE = 0.2  # un doute sur une ligne à part se néglige jusqu'à un cinquième des immobilisations lues


def placements_courants(v):
    """Les placements courants d'un bilan. Ceux que la société publie sans dire leur durée ne comptent que sur preuve : tout ce qui n'est pas courant
    est déjà nommé (immobilisations, biens loués, incorporels, écarts d'acquisition, autres), donc ces placements sont dans l'actif circulant."""
    if v.get('placements') is not None:
        return v['placements']
    p, actif, courant = v.get('placements_echeance'), v.get('actif_total'), v.get('actif_ct')
    if not p or v.get('placements_echeance_lt') or not actif or not courant or p + (v.get('tresorerie') or 0) > courant:
        return None
    nommes = [v[k] for k in ('immobilisations', 'biens_loues', 'incorporels', 'goodwill', 'autres_actifs_lt', 'placements_lt', 'impots_differes_actifs') if v.get(k)]
    # l'écart permis doit rester bien plus petit que les placements : sinon il pourrait les cacher
    return p if abs(actif - courant - sum(nommes)) <= min(0.002 * actif, 0.1 * p) else None


def avec_les_biens_a_part(v):
    """Les immobilisations d'un bilan (v), avec les biens corporels publiés sur une autre ligne (BIENS_A_PART, et les biens pris en location-financement) ; None
    quand rien ne dit si une ligne notable s'y ajoute ou en fait partie. Quand le bilan porte aussi le nom de 2019, qui compte ces biens loués, il tranche.

    La preuve est l'actif à long terme du même bilan (total moins court terme). Une ligne plus grande que les immobilisations n'en est pas une partie : elle
    s'ajoute si elle tient à côté d'elles et des actifs incorporels (Permian Resources, WillScot). Plus petite, elle est dedans s'il n'y a pas la place pour les
    deux ; sinon il faut que le compte de tout l'actif à long terme tombe juste, avec elle (Tronox, Sonic Automotive) ou sans elle (Wesco)."""
    lues, somme = v['immobilisations'], v['immobilisations']
    lignes = [x for nom, l in BIENS_A_PART.items() if (x := max(v.get(e, 0) for e in l)) > (lues if nom == 'autres_immobilisations' else 0)]
    bail, reunies = v.get('biens_en_credit_bail', 0), v.get('immobilisations_et_bail')
    if bail > 0 and not (reunies and egal(reunies, lues)):
        if reunies and egal(reunies, lues + bail):
            somme += bail
        else:
            lignes.append(bail)
    lignes = sorted((x for x in lignes if not egal(x, lues, 0.02)), reverse=True)
    total = v.get('actif_total', v.get('passif_total'))
    long = total - v['actif_ct'] if total is not None and 'actif_ct' in v else None
    incorporels = v['incorporels'] if 'incorporels' in v else v.get('incorporels_fini', 0) + v.get('incorporels_indefini', 0)
    incorporels = max(v.get('goodwill', 0) + incorporels, v.get('incorporels_et_ecart', 0))
    reste = incorporels + sum(v.get(g, 0) for g in ('biens_loues', 'autres_actifs_lt', 'placements_lt', 'impots_differes_actifs'))
    doute = 0
    for x in lignes:
        if long is None:
            doute += x
        elif x > long:
            continue  # plus que tout l'actif à long terme : un montant avant amortissements (American Water)
        elif x > lues:
            if somme + x + incorporels <= 1.02 * long:
                somme += x
            else:
                doute += x
        elif somme + x + incorporels <= 1.02 * long:
            manque, precision = long - somme - reste, min(0.002 * long, 0.05 * x)
            if abs(manque - x) <= precision:
                somme += x
            elif abs(manque) > precision:
                doute += x
    doute = max(doute, v.get(PUITS_EN_NOTE, 0) - somme)
    return somme if doute <= NOTABLE * lues else None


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
    if proche(1, 0.9, 1.1) or proche(0, 0.98, 1.02):  # les mêmes capitaux propres : une filiale sortie des comptes (BRT), pas une fusion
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

    Une annexe : un rapport isolé (les comptes d'une filiale joints par un 10-K/A, des comptes refaits ensuite), alors qu'un autre de la
    même époque est confirmé par la suite."""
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

    def suivi(i):
        """Un exercice d'avant, au même résultat net (2 %) et à peu près aux mêmes ventes dans un rapport d'avant et dans un rapport d'après :
        la même entreprise continue."""
        avant, apres = numeros[:i], numeros[i + 1:]
        connus = {(f, x) for n in avant for f, x in lus[n][1].items() if x[1]}
        return any(egal(net, x[1], 0.02) and (not ca or not x[0] or egal(ca, x[0], 0.15))
                   for f, (ca, net) in connus for m in apres if (x := lus[m][1].get(f)) and x[1])
    annexes, derniere = set(), None
    for i, avant in enumerate(numeros):
        vrai = next((x for k in range(i + 1, len(numeros)) if (x := dementi(avant, k))), None)
        if vrai is None:
            continue
        jumeaux = [lus[n][1][clos[n]] for n in numeros if n != avant and ecart_jours(clos[n], clos[avant]) <= 10]
        if any((x[1] and vrai[1] and egal(x[1], vrai[1], 0.05)) or (x[0] and vrai[0] and egal(x[0], vrai[0], 0.02)) for x in jumeaux) or suivi(i):
            annexes.add(avant)
        else:
            derniere = i
    return annexes, set(numeros[:derniere + 1]) if derniere is not None else set()


def epurer(raps, dire=None):
    """(rapports, ce qu'ils apprennent sur les ventes) : sans ceux qui se trompent d'échelle ou qui parlent d'une autre entreprise.
    dire(raison, dépôts) : appelée pour chaque lot de rapports écartés."""
    while True:
        usages = habitudes([(f, p) for r in raps.values() for f, p in r['exercices'].items()])
        lus = {n: (r['depot'], {f: ((x[0] if (x := ventes(p, usages)) else None), resultat_net(p)) for f, p in r['exercices'].items()})
               for n, r in raps.items()}
        recopies = annees_recopiees(lus)
        if recopies:
            raps = {n: {**r, 'exercices': {f: p for f, p in r['exercices'].items() if (n, f) not in recopies}} for n, r in raps.items()}
            continue
        lus = {n: (depot, {f: x for f, x in lu.items() if _parle(raps[n]['exercices'][f])}) for n, (depot, lu) in lus.items()}
        faux, raison = a_l_echelle(lus), "erreur d'échelle"
        if not faux:
            annexes, avant_fusion = autres_entreprises(raps, lus)
            faux, raison = (annexes, 'annexe') if annexes else (avant_fusion, 'autre entreprise avant une fusion')
        if not faux:
            return raps, usages
        if dire:
            dire(raison, sorted(raps[n]['depot'] for n in faux))
        raps = {n: r for n, r in raps.items() if n not in faux}


def rapports_retenus(raps, *anciens, dire=None):
    """(rapports, ce qu'ils apprennent sur les ventes) que lire_exercices lit : épurés, avec ceux des anciens numéros."""
    raps, usages = epurer(raps, dire)
    if anciens:
        clos = lambda r: max((f for f, p in r['exercices'].items() if _parle(p)), default=None)
        siens = [f for r in raps.values() if (f := clos(r))]
        # une filiale qui publie encore sous l'ancien numéro (NCL Corporation, Apache) : les exercices clos sous le nouveau n'en viennent pas
        libre = lambda r: (f := clos(r)) is None or all(abs((jour(f) - jour(g)).days) > 10 for g in siens)
        raps = {**{n: r for a in anciens for n, r in epurer(a)[0].items() if libre(r)}, **raps}
        usages = habitudes([(f, p) for r in raps.values() for f, p in r['exercices'].items()])
    return raps, usages


def lire_exercices(raps, *anciens, dire=None, periodes=None):
    """Les exercices d'une société, du plus ancien au plus récent : [{'fin', 'rang', 'v': {grandeur: valeur}, 'etiquettes', 'preuve_ca',
    'croissance': ventes ÷ ventes d'avant dans un même rapport, 'actions_avant'}]. Une grandeur absente n'est pas dans 'v'.

    anciens : les rapports publiés sous d'autres numéros, un dictionnaire par numéro ; chacun s'épure seul.
    periodes : une liste que l'on veut remplie, pour chaque exercice rendu, des périodes d'un an qui le donnent, la préférée d'abord (les
    objets mêmes de raps : ils disent de quel rapport vient un montant)."""
    bruts = raps  # avant les rapports écartés : lire_les_jumeaux épure les siens
    raps, usages = rapports_retenus(raps, *anciens, dire=dire)
    if not raps:
        return []
    fins = exercices(raps)
    recents = sorted(raps.values(), key=lambda r: r['depot'], reverse=True)
    commun = immobilisations_communes(raps)
    choix = []  # par rapport, du plus récent au plus ancien : {fin: (ventes, étiquette, preuve)}
    for r in recents:
        choix.append({f: ventes(p, usages) for f in fins if (p := _periode(r, f))})
    res, lus = [], []
    for k, fin in enumerate(fins):
        avec = [(i, c[fin]) for i, c in enumerate(choix) if c.get(fin)]
        base = next((i for i, x in avec if x[2] >= 2), avec[0][0] if avec else None)
        if base is not None and choix[base][fin][2] < 3:  # du simple au double d'une valeur prouvée ailleurs : une étiquette mal posée
            lui = choix[base][fin][0]
            base = next((i for i, x in avec if x[2] == 3 and not 0.5 < lui / x[0] < 2), base)
        ordre = ([base] if base is not None else []) + [i for i in range(len(recents)) if i != base]
        v, etiquettes = {}, {}
        net = meilleur_net([nets(p) for i in ordre if (p := _periode(recents[i], fin))])
        if net is not None:
            v['net'] = net
        ca = choix[base][fin] if base is not None else None
        for i in ordre:
            p = _periode(recents[i], fin)
            if not p:
                continue
            for nom, (x, e) in grandeurs(p, DUREE).items():
                if nom not in v:
                    v[nom], etiquettes[nom] = x, e
            if 'actions' not in v and (x := nombre_d_actions(p, v.get('net'))):
                v['actions'] = x
        if any(r.get('converti') for r in recents):
            flux = d_un_depot([p for i in ordre if (p := _periode(recents[i], fin))], _SOMMES_DE_FLUX, DUREE)
            for nom in _SOMMES_DE_FLUX:
                v.pop(nom, None)
                etiquettes.pop(nom, None)
            for nom, (x, e) in flux.items():
                v[nom], etiquettes[nom] = x, e
        if ca is not None and not (ca[2] == 1 and v.get('net') is not None and v['net'] > ca[0] >= 0):
            v['ca'], etiquettes['ca'] = ca[0], ca[1]  # un bénéfice plus grand que des ventes sans preuve : ce n'est qu'une partie des ventes
        for nom, (x, e) in bilan_du(raps, fin).items():
            v[nom], etiquettes[nom] = x, e
        if 'immobilisations' not in v and (x := immobilisations(v, commun)) is not None:
            v['immobilisations'], etiquettes['immobilisations'] = x, etiquettes['immobilisations_et_bail']
        if v.get('immobilisations', 0) > 0:
            v['immobilisations'] = avec_les_biens_a_part(v)
            if v['immobilisations'] is None:
                del v['immobilisations'], etiquettes['immobilisations']
        if v.get('capitaux_propres', 0) < 0 < v.get('capitaux_totaux', 0) and not v.get('minoritaires_bilan') and not v.get('minoritaires') and (
                'net_total' not in v or 'net_groupe' not in v or egal(v['net_total'], v['net_groupe'], 0.1)):  # StepStone : -743 en tout, -536 pour le groupe
            v['capitaux_propres'] = v['capitaux_totaux']  # une réserve négative sous l'étiquette du groupe, sans aucun minoritaire (Quad)
        date_lue = next((d for i in ordre if (d := _cloture(recents[i], fin))), fin)  # celle du rapport dont viennent les chiffres
        ex = {'fin': date_lue, 'rang': rang(date_lue), 'v': v, 'etiquettes': etiquettes, 'preuve_ca': ca[2] if 'ca' in v else None, 'croissance': None, 'actions_avant': None}
        if any(r.get('converti') for r in recents):
            ex['converti'] = True
            ex['cours'] = next((r['cours'] for r in recents if r.get('cours')), 1)
        avant = fins[k - 1] if k and 340 <= (jour(fin) - jour(fins[k - 1])).days <= 390 else None
        if avant:
            for i, r in enumerate(recents):
                a, b = choix[i].get(avant), choix[i].get(fin)
                if ex['croissance'] is None and a and b and a[0] > 0 and (a[1] == b[1] or min(a[2], b[2]) == 3) and 'ca' in v:
                    ex['croissance'] = b[0] / a[0]
                x, y = premier(_periode(r, avant), ACTIONS), premier(_periode(r, fin), ACTIONS)
                if ex['actions_avant'] is None and x and y and x[0] > 0 and y[0] > 0 and x[1] == y[1] and v.get('actions'):
                    ex['actions_avant'] = x[0] / y[0] * v['actions']
        if ('net' in v or 'ca' in v) and not lu_sans_echelle(v, recents, fin):
            res.append(ex)
            lus.append((ex, [p for i in ordre if (p := _periode(recents[i], fin))]))
            completer(ex, recents, fin)
    completer_exploitation(lus)
    if periodes is not None:
        periodes.extend(p for _, p in lus)
    if any(r.get('jumeau') for r in recents) or not any(r.get('converti') for r in recents):
        return res
    res = lire_les_jumeaux(res, bruts, anciens)
    for ex in res:  # après les jumeaux : le résultat par action n'est pas toujours recopié en dollars
        if ex['v'].get('actions', ACTIONS_A_PROUVER) < ACTIONS_A_PROUVER and not actions_confirmees(ex, recents):
            ex['v'] = {k: x for k, x in ex['v'].items() if k != 'actions'}
            ex['actions_avant'] = None
    return res


# --- Compléter les cases vides, sur preuve --------------------------------------------------------------------------------
# Rien ici ne remplace un montant déjà lu : seules des grandeurs absentes sont ajoutées, avec la preuve dans le nom de leur étiquette.

def _poser(ex, grandeur, valeur, etiquette):
    ex['v'][grandeur], ex['etiquettes'][grandeur] = valeur, etiquette


def exploitation_recomposee(ca, postes):
    """Ventes - charges, quand le même compte de résultat prouve que ces charges sont celles de l'exploitation : ventes - charges + résultat hors
    exploitation = résultat avant impôt. (valeur, étiquette des charges) ; None sinon."""
    avant, hors = premier(postes, DUREE['avant_impot']), postes.get('NonoperatingIncomeExpense')
    if not ca or ca <= 0 or not avant or not hors:
        return None  # sans résultat hors exploitation publié, les intérêts peuvent être dans les charges
    interets = premier(postes, DUREE['interets_payes'])
    if interets and interets[0] > 0 and hors > -0.8 * interets[0]:
        return None  # des intérêts que le résultat hors exploitation ne contient pas : ils sont peut-être dans les charges
    for e in ('CostsAndExpenses', 'OperatingExpenses'):
        if postes.get(e) and abs(ca - postes[e] + hors - avant[0]) <= 0.0005 * ca:
            return ca - postes[e], e
    return None


def part_des_associes(recents, fin):
    """Les capitaux des associés, quand ils bouclent le bilan : total du passif - dettes = leur montant (minoritaires compris)."""
    for r in recents:
        for d in sorted((d for d in r['dates'] if abs((jour(d) - jour(fin)).days) <= 10), key=lambda d: (abs((jour(d) - jour(fin)).days), d)):
            p = r['dates'][d]
            total, dues = p.get('LiabilitiesAndStockholdersEquity'), p.get('Liabilities')
            if not total or dues is None or 'StockholdersEquity' in p:
                continue
            for part, avec in ASSOCIES:
                if part in p and abs(total - dues - p.get(avec, p[part])) <= 0.001 * total:
                    return p[part], part
    return None


ACTIONS_A_PROUVER = 100_000  # dans des comptes convertis, un nombre d'actions plus petit ne vaut que redit par le résultat par action


def actions_confirmees(ex, recents):
    """Vrai si, dans un même rapport, le résultat net ÷ le résultat par action redonne ce nombre d'actions à 2 % près (FXHO : 721 actions
    que rien ne confirme ; SUGP : 46 000 qui le sont)."""
    for r in recents:
        p = _periode(r, ex['fin'])
        actions = [p[e] for e in ACTIONS if e in p]
        if not any(egal(a, ex['v']['actions'], 0.02) for a in actions):
            continue
        for e in PAR_ACTION:
            if e.startswith('EarningsPerShare') and p.get(e):
                for n in ('NetIncomeLoss', 'ProfitLoss', 'NetIncomeLossAvailableToCommonStockholdersBasic'):
                    if n in p and egal(p[n] / p[e], ex['v']['actions'], 0.02):
                        return True
    return False


def exploitation_dementie(exos_lus):
    """Vrai si, un exercice où la société publie son résultat d'exploitation, la recomposition aurait donné autre chose."""
    for ex, periodes in exos_lus:
        ref = ex['v'].get('exploitation')
        if ref is None or ex['etiquettes']['exploitation'].startswith('ventes - ') or 'ca' not in ex['v']:
            continue
        x = next((x for p in periodes if (x := exploitation_recomposee(ex['v']['ca'], p))), None)
        if x and abs(x[0] - ref) > max(0.01 * abs(ref), 1000):
            return True
    return False


def completer(ex, recents, fin):
    if 'capitaux_propres' not in ex['v'] and (x := part_des_associes(recents, fin)):
        _poser(ex, 'capitaux_propres', *x)


def completer_exploitation(exos_lus):
    """exos_lus : [(exercice, ses périodes dans chaque rapport, le préféré d'abord)]."""
    if exploitation_dementie(exos_lus):
        return
    for ex, periodes in exos_lus:
        v = ex['v']
        if 'exploitation' in v or 'ca' not in v or 'interets_nets' in v and 'hors_interets' in v:
            continue
        for p in periodes:
            if x := exploitation_recomposee(v['ca'], p):
                _poser(ex, 'exploitation', x[0], 'ventes - ' + x[1])
                break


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
