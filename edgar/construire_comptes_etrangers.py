"""Les sociétés étrangères cotées à New York (NYSE, Nasdaq) qui déposent leurs comptes annuels à la SEC (rapports 20-F ou
40-F, en normes IFRS ou américaines, dans leur propre devise) : ASML, TSMC, Novo Nordisk, SAP, Toyota, Shell…

construire_comptes_us.py ne lit que les comptes en dollars aux normes américaines : ces sociétés y manquent. Ici, la même
archive (« companyfacts.zip » d'EDGAR, déjà téléchargée, données publiques) ; les mêmes colonnes que les comptes
européens (mêmes calculs, esef/construire_comptes_europe.py), la devise des comptes en plus. À lancer après
construire_comptes_us.py : complète comptes-us.json, manques-us.json et codes-google-us.tsv.

Le nombre d'actions (actions_m) est laissé vide : une action cotée à New York (ADS) représente souvent plusieurs actions
d'origine (TSMC : 5), un rapport que les comptes ne donnent pas. Sans lui, l'appli ne calcule ni capitalisation par le
cours ni PER : elle ne montre pas de chiffre faux. Les ratios (rentabilité, marges, dette, Piotroski…) ne dépendent pas
du cours. Sous leur symbole d'origine, le nombre est rempli à part, sur preuve (actions_deux_places.py).

    python3 edgar/construire_comptes_etrangers.py [dossier_cache]
    ESSAI=TSM,ASML,NVO python3 edgar/construire_comptes_etrangers.py   # quelques sociétés, écrit comptes-etrangers-essai.json
"""
import json, os, re, sys, zipfile
from datetime import date, timedelta

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, RACINE)
sys.path.insert(0, os.path.join(RACINE, 'esef'))
from comptes_communs import GARDEES, chemin_historique, ecarter, ecrire_historique, ecrire_manques, manques_ligne  # noqa: E402
import dettes_ifrs  # noqa: E402
from raccord import accorder_actions, actions_du_benefice  # noqa: E402
import construire_comptes_europe as eu  # noqa: E402  (ratios, bilan, méthodes : les calculs des comptes IFRS)
sys.path.insert(0, ICI)
from construire_comptes_us import ARCHIVE, cotees, il_y_a, telecharger  # noqa: E402
import faits_annuels as fa  # noqa: E402

BOURSES = {'NYSE': 'NYSE', 'Nasdaq': 'NASDAQ'}
FORMES = {'20-F', '20-F/A', '40-F', '40-F/A', '10-K', '10-K/A'}
# sociétés qui déposent leurs comptes annuels audités dans un 6-K, et non dans leur 40-F (vérifié une à une, 29/12/2026) : Canadien National
COMPTES_EN_6K = {16868}
# fonds, sociétés d'acquisition (SPAC), trusts et véhicules sans activité propre : pas d'entreprise à lire
_PAS_UNE_ENTREPRISE = re.compile(r'\b(acquisition|fund|trust|etf|etn|income|municipal|portfolio|capital corp|bdc|spac|merger|ishares|proshares|direxion|invesco)\b', re.I)

# les étiquettes américaines (us-gaap) rangées sous les noms des grandeurs IFRS du calcul européen
DUREE_US = {
    'ca': ['Revenues', 'RevenueFromContractWithCustomerExcludingAssessedTax', 'SalesRevenueNet', 'RevenueFromContractWithCustomerIncludingAssessedTax'],
    'brut': ['GrossProfit'],
    'cout_ventes': ['CostOfRevenue', 'CostOfGoodsAndServicesSold', 'CostOfGoodsSold'],
    'exploitation': ['OperatingIncomeLoss'],
    'net': ['NetIncomeLoss', 'NetIncomeLossAvailableToCommonStockholdersBasic', 'ProfitLoss'],
    'avant_impot': ['IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest', 'IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments'],
    'impot': ['IncomeTaxExpenseBenefit'],
    'amortissements': ['DepreciationDepletionAndAmortization', 'DepreciationAmortizationAndAccretionNet', 'DepreciationAndAmortization'],
    'flux_exploitation': ['NetCashProvidedByUsedInOperatingActivities'],
    'invest_corporels': ['PaymentsToAcquirePropertyPlantAndEquipment', 'PaymentsToAcquireProductiveAssets'],
    'invest_incorporels': ['PaymentsToAcquireIntangibleAssets'],
    'dividendes': ['PaymentsOfDividends', 'PaymentsOfDividendsCommonStock'],
    'actions': ['WeightedAverageNumberOfDilutedSharesOutstanding', 'WeightedAverageNumberOfSharesOutstandingBasic'],
    'bpa': ['EarningsPerShareBasic'],
    'net_parent': ['NetIncomeLoss'],
    'interets': ['InterestExpense', 'InterestExpenseNonoperating', 'InterestExpenseDebt', 'InterestPaidNet', 'InterestPaid'],
}
INSTANT_US = {
    'capitaux_propres': ['StockholdersEquity', 'StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest'],
    'loyers': ['OperatingLeaseLiability'],
    'loyers_lt': ['OperatingLeaseLiabilityNoncurrent'],
    'loyers_ct': ['OperatingLeaseLiabilityCurrent'],
    'tresorerie': ['CashAndCashEquivalentsAtCarryingValue', 'CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents'],
    'actif_ct': ['AssetsCurrent'],
    'passif_ct': ['LiabilitiesCurrent'],
    'goodwill': ['Goodwill'],
    'incorporels': ['IntangibleAssetsNetExcludingGoodwill', 'FiniteLivedIntangibleAssetsNet'],
    'dettes_totales': ['Liabilities'],
    'actif_total': ['Assets'],
    'capitaux_totaux': ['StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest', 'StockholdersEquity'],
    'placements': ['ShortTermInvestments', 'MarketableSecuritiesCurrent'],
    'reserves': ['RetainedEarningsAccumulatedDeficit'],
    'immobilisations': ['PropertyPlantAndEquipmentNet'],
}
# les étiquettes IFRS du calcul européen, sans le préfixe « ifrs-full: »
DUREE_IFRS = {g: [c.split(':', 1)[1] for c in l] for g, l in eu.DUREE.items()}
INSTANT_IFRS = {g: [c.split(':', 1)[1] for c in l] for g, l in eu.INSTANT.items()}
# les étiquettes de la dette, lues toutes à la fois par dettes_ifrs ; les américaines, sous le nom de celle qui dit la même chose en IFRS
DETTE_IFRS = {c: [c.split(':', 1)[1]] for c in dettes_ifrs.CONCEPTS}
_I = dettes_ifrs.I
DETTE_US = {_I + 'LongtermBorrowings': ['LongTermDebtNoncurrent', 'LongTermDebtAndCapitalLeaseObligations'],
            _I + 'NoncurrentPortionOfNoncurrentBondsIssued': ['ConvertibleDebtNoncurrent', 'ConvertibleNotesPayableNoncurrent', 'ConvertibleLongTermNotesPayable'],
            _I + 'CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings': ['DebtCurrent'], _I + 'ShorttermBorrowings': ['ShortTermBorrowings', 'ShortTermBankLoansAndNotesPayable'],
            _I + 'CurrentPortionOfLongtermBorrowings': ['LongTermDebtCurrent', 'LongTermDebtAndCapitalLeaseObligationsCurrent'],
            _I + 'OtherCurrentBorrowingsAndCurrentPortionOfOtherNoncurrentBorrowings': ['OtherShortTermBorrowings', 'NotesPayableCurrent', 'LoansPayableCurrent'],
            _I + 'CurrentBondsIssuedAndCurrentPortionOfNoncurrentBondsIssued': ['ConvertibleDebtCurrent', 'ConvertibleNotesPayableCurrent']}


def lire_archive(archive, cik):
    """Les « companyfacts » d'une société ; vide si elle n'a rien déposé de balisé."""
    try:
        return json.loads(archive.read(f'CIK{cik:010d}.json'))
    except KeyError:
        return {}


def j(d):
    return date.fromisoformat(d)


def devise_des_comptes(faits):
    """La devise la plus présente dans les chiffres annuels (hors actions et montants par action)."""
    compte = {}
    for concept in faits.values():
        for unite, liste in concept.get('units', {}).items():
            if '/' in unite or unite in ('shares', 'pure'):
                continue
            compte[unite] = compte.get(unite, 0) + sum(1 for f in liste if f.get('form') in FORMES)
    return max(compte, key=compte.get) if compte else None


def annuels(faits, etiquettes, unite, duree):
    """{fin: valeur} des chiffres annuels des rapports 20-F, 40-F ou 10-K ; la première étiquette qui donne une date gagne."""
    res = {}
    for e in etiquettes:
        for f in faits.get(e, {}).get('units', {}).get(unite, []):
            if f.get('form') not in FORMES or 'end' not in f or not isinstance(f.get('val'), (int, float)):
                continue
            if duree:
                if 'start' not in f or not 350 <= (j(f['end']) - j(f['start'])).days <= 380:
                    continue
            elif 'start' in f:
                continue
            res.setdefault(f['end'], f['val'])
    return res


def sans_les_rapports(faits, numeros):
    """Les faits d'une société sans ceux des rapports `numeros` (écrits sans leur échelle, fa.rapports_sans_echelle) : rien n'en est lu."""
    if not numeros:
        return faits
    return {e: {**c, 'units': {u: [f for f in liste if f.get('accn') not in numeros] for u, liste in c.get('units', {}).items()}} for e, c in faits.items()}


def comme_annuels(faits):
    """Les faits d'une société de COMPTES_EN_6K, ses 6-K lus comme des rapports annuels. `annuels` ne garde ensuite que les flux d'un an ; un solde de
    trimestre est lu aussi, mais jamais pris : `proche` ne retient que celui d'une clôture annuelle."""
    return {e: {**c, 'units': {u: [{**f, 'form': '40-F'} if f.get('form') == '6-K' else f for f in liste] for u, liste in c.get('units', {}).items()}} for e, c in faits.items()}


def proche(serie, d, ecart):
    """La valeur de `serie` ({fin: valeur}) à la date `d`, à `ecart` jours près ; None sinon."""
    if d.isoformat() in serie:
        return serie[d.isoformat()]
    meilleure = None
    for k, v in serie.items():
        e = abs((j(k) - d).days)
        if e <= ecart and (meilleure is None or e < meilleure[0]):
            meilleure = (e, v)
    return meilleure[1] if meilleure else None


MINORITAIRES = {'net': ['ProfitLossAttributableToNoncontrollingInterests', 'NetIncomeLossAttributableToNoncontrollingInterest'],
                'capitaux_propres': ['NoncontrollingInterests', 'MinorityInterest']}


def part_du_groupe(faits, etiquettes, unite, duree, minoritaires=()):
    """Comme `annuels`, pour une grandeur dont la dernière étiquette est le total, minoritaires compris, et les autres la part du groupe. Le total ne remplace
    la part du groupe que là où les deux se valent. Si, à l'exercice le plus proche où les deux sont publiés, ils diffèrent de plus de 1 %, on retire du total
    les minoritaires publiés, quand ce calcul retrouvait bien la part du groupe à cet exercice-là ; sinon la case reste vide (Deutsche Bank, 29/12/2026 :
    depuis 2024 seul le total est balisé, et ses obligations perpétuelles y sont aussi)."""
    serie = annuels(faits, etiquettes, unite, duree)
    groupe, total, autres = (annuels(faits, e, unite, duree) for e in (etiquettes[:-1], etiquettes[-1:], minoritaires))
    communs = [d for d in groupe if d in total]
    res = {}
    for d, v in serie.items():
        if d in groupe or not communs:
            res[d] = v
            continue
        r = min(communs, key=lambda c: abs((j(c) - j(d)).days))
        ecart = 0.01 * abs(total[r])
        if abs(total[r] - groupe[r]) <= ecart:
            res[d] = v
        elif d in autres and r in autres and abs(total[r] - autres[r] - groupe[r]) <= ecart:
            res[d] = v - autres[d]
    return res


def grandeurs_societe(faits, devise, duree_map, instant_map, dette_map=None):
    """[(fin, {'N': {...}, 'N-1': {...}})] du plus ancien au plus récent, comme les rapports européens."""
    series = {}
    for g, liste in duree_map.items():
        unite = 'shares' if g == 'actions' else (f'{devise}/shares' if g == 'bpa' else devise)
        series[g] = (part_du_groupe(faits, liste, unite, True, MINORITAIRES[g]) if g == 'net' else annuels(faits, liste, unite, True), True)
    for g, liste in instant_map.items():
        series[g] = (part_du_groupe(faits, liste, devise, False, MINORITAIRES[g]) if g == 'capitaux_propres' else annuels(faits, liste, devise, False), False)
    dettes = {c: annuels(faits, liste, devise, False) for c, liste in (dette_map or {}).items()}
    fins = sorted(set(series['ca'][0]) | set(series['net'][0]))
    # deux clôtures à moins de 300 jours : la plus récente seulement (changement de date de clôture)
    gardees = []
    for f in fins:
        if gardees and (j(f) - j(gardees[-1])).days < 300:
            gardees[-1] = f
        else:
            gardees.append(f)
    lus = []
    for f in gardees:
        fin = j(f)
        avant = fin - timedelta(days=365)
        n = {g: v for g, (s, _) in series.items() if (v := proche(s, fin, 3)) is not None}
        p = {g: v for g, (s, _) in series.items() if (v := proche(s, avant, 10)) is not None}
        for r, d, ecart in ((n, fin, 3), (p, avant, 10)):
            if r and (dette := dettes_ifrs.lire({c: v for c, s in dettes.items() if (v := proche(s, d, ecart)) is not None}, r, eu.total_des_dettes(r), notes=dette_map is DETTE_IFRS)):
                r['dette'] = dette
            if 'actions' not in r and (x := actions_du_benefice(r)):
                r['actions'], r['actions_estime'] = x, 1
        lus.append((f, {'N': n, 'N-1': p}))
    accorder_actions([x for _, g in lus for x in g.values()])
    return lus


def main():
    essai = [s.strip().upper() for s in os.environ.get('ESSAI', '').split(',') if s.strip()]
    bourse = cotees()
    archive = zipfile.ZipFile(telecharger(ARCHIVE, 'companyfacts.zip'))
    chemin_us = os.path.join(RACINE, 'comptes-us.json')
    us = json.load(open(chemin_us))
    # une société lue par le robot américain, mais dont les comptes s'arrêtent il y a trois ans ou plus, est passée aux normes IFRS (Formula
    # Systems) : elle se relit ici, et ses comptes les plus récents l'emportent
    limite = il_y_a(3).isoformat()
    deja = {n for s in us['societes'].values() if s['exercices'][-1][0] > limite for n in (s.get('cik'), s.get('ancien_cik'))}
    dernier = {s: v['exercices'][-1][0] for s, v in us['societes'].items()}
    candidats = {}
    for cik, nom, symbole, place in bourse:
        if place not in BOURSES or cik in deja or cik in candidats:
            continue
        if essai and symbole not in essai:
            continue
        if not essai and _PAS_UNE_ENTREPRISE.search(nom or ''):
            continue
        candidats[cik] = (symbole, nom, place)
    print(f'{len(candidats)} sociétés à lire (NYSE et Nasdaq, sans comptes en dollars aux normes américaines)', flush=True)
    colonnes = us['colonnes']
    i_actions = colonnes.index('actions_m')
    sortie, devises, tout = {}, {}, {}  # tout : tous les exercices lus, pour l'historique
    for cik, (symbole, nom, place) in candidats.items():
        donnees = lire_archive(archive, cik)
        faits_ifrs = donnees.get('facts', {}).get('ifrs-full', {})
        faits_us = donnees.get('facts', {}).get('us-gaap', {})
        if faits_ifrs:
            faits, tables = faits_ifrs, (DUREE_IFRS, INSTANT_IFRS, DETTE_IFRS)
        elif faits_us:
            faits, tables = faits_us, (DUREE_US, INSTANT_US, DETTE_US)
        else:
            continue
        normes = 'IFRS' if faits is faits_ifrs else 'US GAAP'
        if cik in COMPTES_EN_6K:
            faits = comme_annuels(faits)
        devise = devise_des_comptes(faits)
        if not devise or (normes == 'US GAAP' and devise == 'USD'):
            continue  # une société américaine sans comptes annuels lisibles : ce n'est pas l'objet de ce script
        faits = sans_les_rapports(faits, fa.rapports_sans_echelle(donnees, devise, 'ifrs-full' if normes == 'IFRS' else 'us-gaap'))
        lus = grandeurs_societe(faits, devise, *tables)
        if len(lus) < 2:
            continue
        toutes = ecarter(colonnes, eu.lignes_societe(lus))
        lignes = toutes[-GARDEES:]
        if not lignes or lignes[-1][0] <= dernier.get(symbole, ''):
            continue
        for l in toutes:
            l[i_actions] = None  # voir plus haut : le rapport entre l'action cotée à New York et l'action d'origine est inconnu
        sortie[symbole] = {'nom': nom, 'cik': cik, 'devise': devise, 'normes': normes, 'etranger': True, 'exercices': lignes}
        tout[symbole] = dict(sortie[symbole], exercices=toutes)
        devises[symbole] = (place, devise)
    print(f'{len(sortie)} sociétés étrangères avec des comptes annuels', flush=True)
    if essai:
        json.dump({'prepare_le': date.today().isoformat(), 'colonnes': colonnes, 'societes': sortie}, open(os.path.join(RACINE, 'comptes-etrangers-essai.json'), 'w'), ensure_ascii=False, indent=1)
        return
    chemin_h = chemin_historique(RACINE)
    if not os.path.exists(chemin_h):
        raise SystemExit("l'historique américain manque : lancer d'abord construire_comptes_us.py")
    ecrire_historique(RACINE, colonnes, dict(json.load(open(chemin_h))['societes'], **tout))
    us['societes'].update(sortie)
    us['societes'] = dict(sorted(us['societes'].items()))
    us['source'] = 'SEC EDGAR, comptes annuels publics (10-K ; 20-F et 40-F des sociétés étrangères), companyfacts XBRL'
    with open(chemin_us, 'w') as f:
        json.dump(us, f, ensure_ascii=False, separators=(',', ':'))
    # les manques : une société trouvée ici n'est plus « sans comptes »
    chemin_m = os.path.join(RACINE, 'manques-us.json')
    if os.path.exists(chemin_m):
        m = json.load(open(chemin_m))
        manques = {s: v for s, v in m.get('societes', {}).items() if s not in sortie}
        for s, v in sortie.items():
            if manques_ligne(colonnes, v['exercices'][-1]):
                manques[s] = {'nom': v['nom'], 'raison': 'incomplet', 'manque': manques_ligne(colonnes, v['exercices'][-1])}
        ecrire_manques(chemin_m, m.get('source', 'SEC EDGAR'), manques)
    # les codes GOOGLEFINANCE des nouvelles sociétés (onglet Appli_base de la feuille Google, par IMPORTDATA)
    chemin_c = os.path.join(RACINE, 'codes-google-us.tsv')
    lignes_c = [l.rstrip('\n') for l in open(chemin_c)] if os.path.exists(chemin_c) else []
    connus = {l.split('\t')[0] for l in lignes_c if l}
    for s, (place, _) in sorted(devises.items()):
        if s not in connus:
            lignes_c.append(f'{s}\t{BOURSES[place]}:{s}\tUSD')
    open(chemin_c, 'w').write('\n'.join(lignes_c) + '\n')
    print(f'comptes-us.json : {len(us["societes"])} sociétés en tout', flush=True)


if __name__ == '__main__':
    main()
