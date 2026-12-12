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
from comptes_communs import COUVERTURE, HISTORIQUE, METHODES, MONTANTS, bilan, ecrire_manques, historique, manques_ligne, methodes  # noqa: E402
CACHE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(RACINE, '.cache')
UA = ' '.join((os.environ.get('EDGAR_UA') or '').split()) or 'Fundlib fundlib-donnees (github.com/carelsebastien-lab/fundlib-donnees)'
BOURSES = {'NYSE', 'Nasdaq'}
AN = date.today().year
ANNEES = list(range(AN - 7, AN + 1))  # la première sert de base aux variations ; l'année en cours sert aux exercices déjà clos (juin, septembre…)
GARDEES = 6
# l'historique (chiffre d'affaires, bénéfice, flux) remonte plus loin : croissances et pertes sur dix ans
ANNEES_LONGUES = list(range(AN - 11, AN + 1))
HISTOIRE = {'ca', 'interets_nets', 'hors_interets', 'net', 'flux_exploitation', 'investissements'}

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
        for an in (ANNEES_LONGUES if grandeur in HISTOIRE else ANNEES):
            for e in reversed(etiquettes):  # la première étiquette de la liste passe en dernier : elle l'emporte
                for f in frame(e, unite, f'CY{an}Q4I' if instant else f'CY{an}'):
                    brut.setdefault((f['cik'], an), {})[grandeur] = (f['val'], e, f['end'])
                    noms[f['cik']] = f.get('entityName', '')
    for g, et in DUREE.items():
        charger(g, et, 'USD', False)
    charger('actions', ACTIONS, 'shares', False)
    for b in brut.values():
        if 'ca' not in b and 'interets_nets' in b and 'hors_interets' in b:
            b['ca'] = (b['interets_nets'][0] + b['hors_interets'][0], 'InterestIncomeExpenseNet+NoninterestIncome', b['interets_nets'][2])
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
        return bilan_a_la_cloture(bilans.get(cik, {}), fin, cik)

    sortie, manques = {}, {}
    colonnes = ['fin_exercice'] + [c for c, _, _ in CODES] + [COUVERTURE[0]] + [c for c, _, _ in HISTORIQUE] + MONTANTS + METHODES
    for cik_cote, (symbole, nom) in societes.items():
        cik = remplacement.get(cik_cote, cik_cote)
        lignes, grand = [], {}  # grand[année] : les grandeurs des méthodes publiées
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
            for a in ANNEES_LONGUES:
                h = brut.get((cik, a), {})
                x = lambda k, h=h: h[k][0] if k in h else None
                serie[a] = {'ca': x('ca'), 'net': x('net'),
                            'fcf': x('flux_exploitation') - x('investissements') if x('flux_exploitation') is not None and x('investissements') is not None else None}
            grand[an] = {'actif': v('actif_total') if v('actif_total') is not None else v('passif_total'), 'net': net,
                         'cfo': v('flux_exploitation'), 'ca': ca, 'brut': brut_, 'dette_lt': dette_lt, 'actif_ct': v('actif_ct'),
                         'passif_ct': v('passif_ct'), 'actions': v('actions'), 'reserves': v('reserves'), 'ebit': expl,
                         'immo': v('immobilisations'), 'treso': treso, 'dette_ct': courte + (v('dette_ct') or 0)}
            lignes.append([b['ca'][2]] + valeurs + [couverture] + historique(serie, an) + montants
                          + methodes(grand[an], grand.get(an - 1), grand.get(an - 2)))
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

    resultat = {
        'source': 'SEC EDGAR, comptes annuels publics (10-K), frames XBRL',
        'prepare_le': date.today().isoformat(),
        'colonnes': colonnes,
        'societes': dict(sorted(sortie.items())),
    }
    chemin = os.path.join(RACINE, 'comptes-us.json')
    with open(chemin, 'w') as f:
        json.dump(resultat, f, ensure_ascii=False, separators=(',', ':'))
    print(f'{len(sortie)} sociétés, {os.path.getsize(chemin) / 1e6:.1f} Mo, {len(remplacement)} anciens numéros repris, '
          f'{len(FUSIONS)} bilans réunis sur deux dates voisines (détail plus haut, « bilan réuni »)')
    ecrire_manques(os.path.join(RACINE, 'manques-us.json'), 'SEC EDGAR (frames XBRL)', manques)
    print(f'{len(manques)} sociétés avec des manques (manques-us.json)')


if __name__ == '__main__':
    main()
