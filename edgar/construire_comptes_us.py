"""Comptes annuels des sociétés cotées aux États-Unis (NYSE, Nasdaq), tirés de SEC EDGAR.

Source : les « frames » d'EDGAR (https://www.sec.gov/edgar/sec-api-documentation) :
une demande donne une grandeur pour toutes les sociétés à la fois. Données publiques.

Sortie : comptes-us.json, par société et par exercice : ROIC, ROE, marges, croissance,
dette ÷ capitaux propres, liquidité, dilution, distribution. Des constats chiffrés,
jamais un conseil.

    python3 edgar/construire_comptes_us.py [dossier_cache]
"""
import json, os, re, sys, time, urllib.request, urllib.error
from datetime import date

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
CACHE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(RACINE, '.cache')
UA = ' '.join((os.environ.get('EDGAR_UA') or '').split()) or 'Fundlib fundlib-donnees (github.com/carelsebastien-lab/fundlib-donnees)'
BOURSES = {'NYSE', 'Nasdaq'}
AN = date.today().year
ANNEES = list(range(AN - 7, AN + 1))  # la première sert de base aux variations ; l'année en cours sert aux exercices déjà clos (juin, septembre…)
GARDEES = 6

DUREE = {
    'ca': ['Revenues', 'RevenueFromContractWithCustomerExcludingAssessedTax', 'SalesRevenueNet', 'RevenueFromContractWithCustomerIncludingAssessedTax'],
    'brut': ['GrossProfit'],
    'cout_ventes': ['CostOfRevenue', 'CostOfGoodsAndServicesSold', 'CostOfGoodsSold'],
    'exploitation': ['OperatingIncomeLoss'],
    'net': ['NetIncomeLoss', 'ProfitLoss'],
    'avant_impot': ['IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest', 'IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments'],
    'impot': ['IncomeTaxExpenseBenefit'],
    'amortissements': ['DepreciationDepletionAndAmortization', 'DepreciationAmortizationAndAccretionNet', 'DepreciationAndAmortization', 'Depreciation'],
    'flux_exploitation': ['NetCashProvidedByUsedInOperatingActivities'],
    'investissements': ['PaymentsToAcquirePropertyPlantAndEquipment', 'PaymentsToAcquireProductiveAssets', 'PaymentsToAcquireOtherPropertyPlantAndEquipment', 'PaymentsForCapitalImprovements'],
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
}
# Codes de l'appli, dans l'ordre du fichier, avec les bornes au-delà desquelles un chiffre est écarté.
CODES = [('roic', -1, 3), ('roe', -1, 3), ('marge', -1, 1), ('marge_brute', -1, 1), ('marge_ebitda', -1, 1),
         ('marge_fcf', -1, 1), ('croissance', -0.9, 3), ('dette', 0, 50), ('liquidite', 0, 50),
         ('dilution', -0.5, 0.5), ('distribution', 0, 3)]


TELECHARGES = [0]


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
                    brut.setdefault((f['cik'], an), {})[grandeur] = (f['val'], e, f['end'])
                    noms[f['cik']] = f.get('entityName', '')
    for g, et in DUREE.items():
        charger(g, et, 'USD', False)
    charger('actions', ACTIONS, 'shares', False)
    # Une société qui a changé de numéro EDGAR (nouvelle société de tête…) : ses comptes passés sont sous l'ancien numéro,
    # qui n'a plus de symbole. On les reprend si un seul ancien numéro porte le même nom.
    def nom_court(n):
        mots = [m for m in ''.join(c if c.isalnum() else ' ' for c in n.lower()).split()
                if m not in ('inc', 'corp', 'corporation', 'co', 'company', 'holdings', 'holding', 'ltd', 'plc', 'group', 'the', 'new')]
        return ''.join(mots)
    avec_comptes = {cik for (cik, _), b in brut.items() if 'ca' in b}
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
    sans_symbole = set(remplacement.values())

    # Bilan : lu à la date de clôture de l'exercice (pas au 31 décembre), dans le trimestre qui la contient.
    bilans = {}  # bilans[cik][fin][grandeur] = (valeur, étiquette)
    for g, et in INSTANT.items():
        for an in ANNEES:
            for q in (1, 2, 3, 4):
                for e in reversed(et):
                    for f in frame(e, 'USD', f'CY{an}Q{q}I'):
                        if f['cik'] in societes or f['cik'] in sans_symbole:
                            bilans.setdefault(f['cik'], {}).setdefault(f['end'], {})[g] = (f['val'], e)

    def bilan_a(cik, fin):
        dates = bilans.get(cik, {})
        if fin in dates:
            return dates[fin]
        f = date.fromisoformat(fin)
        proches = [d for d in dates if abs((date.fromisoformat(d) - f).days) <= 10]
        return dates[min(proches, key=lambda d: abs((date.fromisoformat(d) - f).days))] if proches else {}

    sortie = {}
    for cik_cote, (symbole, nom) in societes.items():
        cik = remplacement.get(cik_cote, cik_cote)
        lignes = []
        for i, an in enumerate(ANNEES):
            b = dict(brut.get((cik, an), {}))
            if 'ca' not in b:
                continue
            b.update(bilan_a(cik, b['ca'][2]))
            v = lambda k, b=b: b[k][0] if k in b else None
            p = brut.get((cik, an - 1), {})
            vp = lambda k, p=p: p[k][0] if k in p else None
            ca, net, expl, cp = v('ca'), v('net'), v('exploitation'), v('capitaux_propres')
            brut_ = v('brut') if v('brut') is not None else (ca - v('cout_ventes') if v('cout_ventes') is not None else None)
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
            lignes.append([b['ca'][2]] + valeurs)
        lignes = lignes[-GARDEES:]
        if lignes:
            sortie[symbole] = {'nom': nom, 'cik': cik_cote, 'exercices': lignes}
            if cik_cote in autres:
                sortie[symbole]['autres'] = autres[cik_cote]
            if cik != cik_cote:
                sortie[symbole]['ancien_cik'] = cik

    resultat = {
        'source': 'SEC EDGAR, comptes annuels publics (10-K), frames XBRL',
        'prepare_le': date.today().isoformat(),
        'colonnes': ['fin_exercice'] + [c for c, _, _ in CODES],
        'societes': dict(sorted(sortie.items())),
    }
    chemin = os.path.join(RACINE, 'comptes-us.json')
    with open(chemin, 'w') as f:
        json.dump(resultat, f, ensure_ascii=False, separators=(',', ':'))
    print(f'{len(sortie)} sociétés, {os.path.getsize(chemin) / 1e6:.1f} Mo, {len(remplacement)} anciens numéros repris')


if __name__ == '__main__':
    main()
