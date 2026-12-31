"""Les « comptes en lignes » des sociétés américaines : des montants écrits dans leurs rapports annuels, exercice par exercice, avec
l'étiquette sous laquelle ils y sont et, quand un même rapport porte tout un état, son numéro de dépôt (la preuve, sur sec.gov).

Les sociétés, les rapports et l'épuration sont ceux de construire_comptes_us.py (lire_societes) et de faits_annuels.py
(lire_exercices). La lecture propose des montants ; ce programme ne garde que ceux-ci :
- LU : le montant est, à la clôture, sous une des étiquettes admises pour sa ligne (SOURCES), dans un rapport annuel retenu ;
- CALCULÉ : à partir de lignes elles-mêmes publiées, et son étiquette le dit (« calcul : a + b », avec leurs codes).
Tout le reste est vide : une somme de pièces non publiées, un montant lu sous une étiquette d'un autre sens, un montant d'un rapport
trimestriel, une case plus grande que le total du bilan. Les calculs faits pour les ratios restent dans le programme des ratios.
Rien n'est corrigé.

Sortie : lignes-us-paquets/00.json à 63.json, la même société au même numéro de paquet que historique-paquets/.
- « lignes » : les codes, par état ; « libelles » : leur nom en français ;
- une ligne par exercice : [fin, depot_resultat, depot_bilan, depot_flux, montants…], dans l'ordre de « lignes », en millions de dollars ;
- « etiquettes » par société : l'étiquette du rapport, ou « calcul : … » ; quand elle change : [[clôture, étiquette], …] ;
- un « depot » : le numéro du rapport annuel (accn) qui porte chacun des montants LUS de l'état (les montants calculés en découlent),
  vide s'il n'y en a pas ; https://www.sec.gov/Archives/edgar/data/{cik}/{depot sans tirets}/{depot}-index.htm
  (cik : depots_cik[depot], sinon cik de la société) ;
- « signalements » par société ({clôture: [codes]}), décrits en tête : ce qu'il faut dire à l'écran. L'absence de signalement ne prouve
  pas que tout a pu être vérifié.

Ne sont pas écrites : les sociétés que comptes-us.json lit comme étrangères, et celles dont les dollars sont une conversion « de
commodité » : dans un même rapport, au moins trois totaux d'un même exercice, à une clôture publiée, existent dans deux monnaies avec un
rapport différent de 1. Un montant isolé dans une autre monnaie (un emprunt, une étiquette d'unité erronée) ne retire personne ; seuls les
montants en dollars sont écrits.

L'en-tête de chaque paquet donne aussi « voisins » : {code: {code de sens proche: libellé}}, ce que l'appli peut montrer, sous son propre
libellé, quand une case est vide. Une aide à l'affichage, pas un calcul.

N'écrit que dans lignes-us-paquets/ (et lit comptes-us.json et comptes-europe.json) ; aucune demande au réseau.

    python3 edgar/construire_lignes_us.py companyfacts.zip [company_tickers_exchange.json [mesures.json]]
"""
import json
import os
import sys
import time
import zipfile
from concurrent.futures import ProcessPoolExecutor
from datetime import date

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)
from comptes_communs import flux_libre, resultats  # noqa: E402
import construire_comptes_us as us  # noqa: E402
import faits_annuels as fa  # noqa: E402
from historique import decouper as historique  # noqa: E402

DOSSIER = 'lignes-us-paquets'
VERSION = 4

AVANT_IMPOT = 'IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest'
AVANT_IMPOT_HORS = 'IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments'

# Par état, dans l'ordre d'un comptable : (code, grandeur de la lecture, étiquettes admises, libellé). La liste des étiquettes est fermée :
# elles veulent toutes dire la même chose. Grandeur None : ligne lue ici (AJOUTS) ou seulement calculée (flux_libre).
SOURCES = {
    'resultat': [
        ('ca', 'ca', fa.VENTES + fa.VENTES_D_UN_METIER, "Chiffre d'affaires"),
        ('interets_nets', 'interets_nets', ['InterestIncomeExpenseNet'], "Produits d'intérêts nets"),
        ('hors_interets', 'hors_interets', ['NoninterestIncome'], 'Autres produits (hors intérêts)'),
        ('cout_ventes', 'cout_ventes', ['CostOfRevenue', 'CostOfGoodsAndServicesSold', 'CostOfGoodsSold'], 'Coût des ventes'),
        ('brut', 'brut', ['GrossProfit'], 'Marge brute'),
        ('charges_assurance', 'charges_assurance', ['BenefitsLossesAndExpenses'], 'Prestations, sinistres et charges'),
        ('charges_exploitation', 'charges_exploitation', ['OperatingExpenses'], "Charges d'exploitation"),
        ('charges_totales', 'charges_totales', ['CostsAndExpenses'], 'Total des coûts et charges'),
        ('exploitation', 'exploitation', ['OperatingIncomeLoss'], "Résultat d'exploitation"),
        ('charge_interets', 'interets_payes', ['InterestExpense', 'InterestExpenseNonoperating'], "Charge d'intérêts"),
        ('hors_exploitation', 'hors_exploitation', ['NonoperatingIncomeExpense'], 'Résultat hors exploitation'),
        ('avant_impot', 'avant_impot', [AVANT_IMPOT], 'Résultat avant impôt'),
        ('avant_impot_hors_equivalences', 'avant_impot', [AVANT_IMPOT_HORS], 'Résultat avant impôt et mises en équivalence'),
        ('impot', 'impot', ['IncomeTaxExpenseBenefit'], 'Impôt sur les bénéfices'),
        ('mises_en_equivalence', None, ['IncomeLossFromEquityMethodInvestments'], 'Résultat des sociétés mises en équivalence'),
        ('activites_abandonnees', None, ['IncomeLossFromDiscontinuedOperationsNetOfTax'], 'Résultat des activités abandonnées'),
        ('activites_abandonnees_groupe', None, ['IncomeLossFromDiscontinuedOperationsNetOfTaxAttributableToReportingEntity'],
         'Activités abandonnées, part du groupe'),
        ('net_total', 'net_total', ['ProfitLoss'], 'Résultat net total'),
        ('minoritaires', 'minoritaires', fa.DUREE['minoritaires'], 'Part des actionnaires minoritaires'),
        ('net_groupe', 'net_groupe', ['NetIncomeLoss'], 'Résultat net, part du groupe'),
        ('net_ordinaires', 'net_ordinaires', ['NetIncomeLossAvailableToCommonStockholdersBasic'], 'Résultat net des actions ordinaires'),
    ],
    'bilan': [
        ('tresorerie', 'tresorerie', ['CashAndCashEquivalentsAtCarryingValue'], 'Trésorerie et équivalents'),
        ('tresorerie_et_sommes_bloquees', 'tresorerie', ['CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents'],
         'Trésorerie, sommes bloquées comprises'),
        ('placements', 'placements', ['ShortTermInvestments', 'MarketableSecuritiesCurrent'], 'Placements à court terme'),
        ('actif_ct', 'actif_ct', ['AssetsCurrent'], 'Actif à court terme'),
        ('immobilisations', 'immobilisations', ['PropertyPlantAndEquipmentNet'], 'Immobilisations corporelles nettes'),
        ('immobilisations_et_bail', 'immobilisations_et_bail', fa.INSTANT['immobilisations_et_bail'],
         'Immobilisations corporelles et crédit-bail, nettes'),
        ('biens_loues', 'biens_loues', ['OperatingLeaseRightOfUseAsset'], "Droits d'utilisation des biens loués"),
        ('goodwill', 'goodwill', ['Goodwill'], "Écarts d'acquisition"),
        ('incorporels', 'incorporels', ['IntangibleAssetsNetExcludingGoodwill'], "Actifs incorporels (hors écarts d'acquisition)"),
        ('impots_differes_actifs', 'impots_differes_actifs', ['DeferredIncomeTaxAssetsNet'], 'Impôts différés actifs'),
        ('placements_lt', 'placements_lt', ['LongTermInvestments'], 'Placements à long terme'),
        ('autres_actifs_lt', 'autres_actifs_lt', ['OtherAssetsNoncurrent'], 'Autres actifs à long terme'),
        ('actif_total', 'actif_total', ['Assets'], "Total de l'actif"),
        ('dette_longue_part_courante', 'dette_ct', ['LongTermDebtCurrent'], "Dette à long terme, part à moins d'un an"),
        ('loyers_ct', 'loyers_ct', ['OperatingLeaseLiabilityCurrent'], "Loyers à payer à moins d'un an"),
        ('passif_ct', 'passif_ct', ['LiabilitiesCurrent'], 'Passif à court terme'),
        ('dette_longue_hors_part_courante', 'dette_lt', ['LongTermDebtNoncurrent'], "Dette à long terme, part à plus d'un an"),
        ('loyers_lt', 'loyers_lt', ['OperatingLeaseLiabilityNoncurrent'], "Loyers à payer à plus d'un an"),
        ('dette_longue', 'dette_totale', ['LongTermDebt'], 'Dette à long terme (ligne du rapport)'),
        ('dettes_totales', 'dettes_totales', ['Liabilities'], 'Total des dettes'),
        ('reserves', 'reserves', ['RetainedEarningsAccumulatedDeficit'], 'Bénéfices mis en réserve (ou pertes cumulées)'),
        ('capitaux_propres', 'capitaux_propres', ['StockholdersEquity', 'PartnersCapital', 'MembersEquity'], 'Capitaux propres, part du groupe'),
        ('minoritaires_bilan', 'minoritaires_bilan', ['MinorityInterest'], 'Intérêts minoritaires'),
        ('capitaux_totaux', 'capitaux_totaux', ['StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest'],
         'Capitaux propres totaux, minoritaires compris'),
        ('passif_total', 'passif_total', ['LiabilitiesAndStockholdersEquity'], 'Total du passif et des capitaux propres'),
    ],
    'flux': [
        ('amortissements', 'amortissements', ['DepreciationDepletionAndAmortization', 'DepreciationAndAmortization'], 'Amortissements'),
        ('amortissements_corporels', 'amortissements', ['Depreciation'], 'Amortissements des immobilisations corporelles'),
        ('flux_exploitation', 'flux_exploitation', ['NetCashProvidedByUsedInOperatingActivities'], "Flux de trésorerie d'exploitation"),
        ('flux_exploitation_poursuivies', 'flux_exploitation', ['NetCashProvidedByUsedInOperatingActivitiesContinuingOperations'],
         "Flux d'exploitation des activités poursuivies"),
        ('investissements', 'investissements', ['PaymentsToAcquirePropertyPlantAndEquipment', 'PaymentsToAcquireProductiveAssets'],
         "Achats d'immobilisations"),
        ('flux_libre', None, [], 'Flux de trésorerie libre'),
        ('dividendes', 'dividendes', ['PaymentsOfDividends'], 'Dividendes versés'),
        ('dividendes_ordinaires', 'dividendes', ['PaymentsOfDividendsCommonStock'], 'Dividendes versés aux actions ordinaires'),
        ('interets_verses', None, ['InterestPaidNet', 'InterestPaid'], 'Intérêts payés'),
    ],
}
LIGNES = {etat: [c for c, _, _, _ in l] for etat, l in SOURCES.items()}
ETATS = list(LIGNES)  # l'ordre des trois colonnes de dépôt
CODES = [c for l in LIGNES.values() for c in l]
ADMISES = {c: tags for l in SOURCES.values() for c, _, tags, _ in l}
LIBELLES = {c: nom for l in SOURCES.values() for c, _, _, nom in l}
CLE = {c: cle for l in SOURCES.values() for c, cle, _, _ in l if cle}  # code -> grandeur de la lecture
# Toutes les grandeurs que la lecture peut rendre : une nouvelle arrête le programme, pour qu'on décide où elle va.
CONNUES = set(fa.DUREE) | set(fa.INSTANT) | {'ca', 'net', 'actions'}
# Les lignes lues ici et nulle part ailleurs, telles quelles, dans le rapport qui donne le résultat avant impôt de l'exercice (à défaut, l'impôt).
AJOUTS = {c: tags for c, cle, tags, _ in SOURCES['resultat'] if cle is None}
ETIQUETTES_AJOUTEES = {e for l in AJOUTS.values() for e in l}
# Les façons de recalculer les ventes (fa.totaux) : des codes dont la somme doit redonner le montant.
VENTES_CALCULEES = {
    'marge brute + coût des ventes': ('brut', 'cout_ventes'),
    "résultat d'exploitation + charges": ('exploitation', 'charges_totales'),
    'résultat avant impôt + charges': ('avant_impot', 'charges_totales'),
    "résultat d'exploitation + charges d'exploitation": ('exploitation', 'charges_exploitation'),
    "résultat avant impôt + charges d'assurance": ('avant_impot', 'charges_assurance'),
    'intérêts nets + autres produits': ('interets_nets', 'hors_interets'),
}
# La lecture range parfois le même montant sous deux grandeurs : publié sous l'une, il ne manque pas à l'autre.
MEME_MONTANT = {'capitaux_totaux': 'capitaux_propres', 'capitaux_propres': 'capitaux_totaux', 'immobilisations': 'immobilisations_et_bail'}
CHARGES_DE = {'ventes - CostsAndExpenses': 'charges_totales', 'ventes - OperatingExpenses': 'charges_exploitation'}
# Les cases d'actif et de passif qu'un total de l'actif plus petit dément. Un passif peut le dépasser quand les capitaux propres sont
# négatifs ; les capitaux propres ne sont pas contrôlés : avec des minoritaires négatifs, la part du groupe dépasse l'actif à raison.
ACTIF = ['tresorerie', 'tresorerie_et_sommes_bloquees', 'placements', 'actif_ct', 'immobilisations', 'immobilisations_et_bail', 'biens_loues',
         'goodwill', 'incorporels', 'impots_differes_actifs', 'placements_lt', 'autres_actifs_lt']
PASSIF = ['dette_longue_part_courante', 'loyers_ct', 'passif_ct', 'dette_longue_hors_part_courante', 'loyers_lt', 'dette_longue', 'dettes_totales']
# Une monnaie de plus sur l'un de ces totaux, au même exercice : la société publie aussi ses comptes dans sa monnaie.
TOTAUX_DE_DEVISE = ['Assets', 'LiabilitiesAndStockholdersEquity', 'StockholdersEquity', 'CashAndCashEquivalentsAtCarryingValue', 'NetIncomeLoss',
                    'ProfitLoss', 'Revenues', 'RevenueFromContractWithCustomerExcludingAssessedTax']
# Les capitaux propres de toute la société, sous chacun de leurs noms : négatifs, ils expliquent un passif plus grand que l'actif.
CAPITAUX_PUBLIES = ['StockholdersEquity', 'StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest', 'CommonStockholdersEquity',
                    'MembersEquity', 'MembersCapital', 'LimitedLiabilityCompanyLlcMembersEquityIncludingPortionAttributableToNoncontrollingInterest',
                    'PartnersCapital', 'PartnersCapitalIncludingPortionAttributableToNoncontrollingInterest']
# Les paiements d'intérêts (et non la charge), dans l'ordre de préférence.
INTERETS_PAYES = ['InterestPaidNet', 'InterestPaid']
# Les codes de sens proche : ce que l'appli peut montrer, sous son propre libellé, quand le premier est vide.
PROCHES = [('capitaux_propres', 'capitaux_totaux'), ('tresorerie', 'tresorerie_et_sommes_bloquees'), ('immobilisations', 'immobilisations_et_bail'),
           ('avant_impot', 'avant_impot_hors_equivalences'), ('activites_abandonnees', 'activites_abandonnees_groupe'),
           ('net_groupe', 'net_total'), ('net_groupe', 'net_ordinaires'), ('dividendes', 'dividendes_ordinaires'),
           ('flux_exploitation', 'flux_exploitation_poursuivies'), ('amortissements', 'amortissements_corporels'),
           ('dette_longue', 'dette_longue_hors_part_courante')]
VOISINS = {c: {v: LIBELLES[v] for a, b in PROCHES for v in ((b,) if a == c else (a,) if b == c else ())} for c in CODES}
SIGNALEMENTS = {
    'actif_passif': "le total de l'actif ne fait pas le total du passif (à 0,5 % près)",
    'brut': "chiffre d'affaires moins coût des ventes ne fait pas la marge brute publiée : le coût des ventes est peut-être partiel",
    'resultat_net': 'du résultat avant impôt au résultat net, les lignes publiées ne tombent pas juste',
    'dette_longue': "la ligne « dette à long terme » du rapport n'est pas la somme de ses deux parts publiées (à 0,5 % près)",
    'chevauche': "la période de cet exercice recouvre celle d'un autre (changement de date de clôture, ou deux entités)",
}


# --- La preuve : les montants écrits dans les rapports annuels ----------------------------------------------------------

def annuels_seuls(companyfacts):
    """Les mêmes « companyfacts » sans les rapports trimestriels : fa.rapports n'y ajoute alors rien qui ne soit dans un rapport annuel."""
    faits = (companyfacts.get('facts') or {}).get('us-gaap') or {}
    return {'facts': {'us-gaap': {e: {'units': {u: [f for f in l if f.get('form') in fa.FORMES] for u, l in c.get('units', {}).items()}}
                                  for e, c in faits.items()}}}


def bilan_du_rapport(rapport, fin):
    """Les postes de ce seul rapport à la clôture `fin`, à dix jours près, la date la plus proche d'abord (comme fa.bilan_du)."""
    postes = {}
    for d in sorted(rapport['dates'], key=lambda d: (abs((fa.jour(d) - fa.jour(fin)).days), d)):
        if abs((fa.jour(d) - fa.jour(fin)).days) > 10:
            break
        for e, v in rapport['dates'][d].items():
            postes.setdefault(e, v)
    return postes


def postes_de(rapport, fin):
    """{état: {étiquette: montant}} de ce rapport pour l'exercice clos le `fin`."""
    cloture = fa._cloture(rapport, fin)
    duree = rapport['exercices'].get(cloture, {})
    return {'resultat': {**duree, **rapport.get('ajouts', {}).get(cloture, {})}, 'bilan': bilan_du_rapport(rapport, fin), 'flux': duree}


def faits_ajoutes(companyfacts):
    """{(numéro du rapport, fin, étiquette): valeur} des étiquettes d'AJOUTS dans les rapports annuels, sur un an (comme fa.rapports)."""
    res, faits = {}, (companyfacts.get('facts') or {}).get('us-gaap') or {}
    for e in ETIQUETTES_AJOUTEES:
        for f in (faits.get(e) or {}).get('units', {}).get('USD', []):
            if f.get('form') in fa.FORMES and f.get('start') and f['end'] <= f['filed'] and 350 <= (fa.jour(f['end']) - fa.jour(f['start'])).days <= 380:
                res.setdefault((f['accn'], f['end'], e), f['val'])
    return res


def ajouts_de(periodes, origine, faits):
    """{code: (valeur, étiquette)} d'AJOUTS, dans le rapport de la première période (la préférée) qui donne le résultat avant impôt, à
    défaut l'impôt ; vide sans l'un ni l'autre. origine : {id(période): (numéro du rapport, fin)}."""
    for grandeur in ('avant_impot', 'impot'):
        for p in periodes:
            if fa.premier(p, fa.DUREE[grandeur]) and id(p) in origine:
                numero, fin = origine[id(p)]
                return {code: (faits[numero, fin, e], e) for code, l in AJOUTS.items()
                        if (e := next((e for e in l if (numero, fin, e) in faits), None))}
    return {}


def autres_monnaies(companyfacts, fins):
    """Les monnaies dans lesquelles la société convertit ses comptes pour le lecteur : dans un même rapport, au moins trois totaux d'un même
    exercice (clos à une date de `fins`) sont écrits en dollars et dans cette monnaie, avec un rapport différent de 1."""
    faits = (companyfacts.get('facts') or {}).get('us-gaap') or {}
    convertis = {}  # (rapport, monnaie, clôture) : les totaux écrits à un autre cours
    for e in TOTAUX_DE_DEVISE:
        unites = (faits.get(e) or {}).get('units', {})
        dollars = {(f.get('accn'), f.get('start'), f['end']): f['val'] for f in unites.get('USD', [])
                   if f.get('form') in fa.FORMES and f['end'] in fins}
        for unite, liste in unites.items():
            if unite == 'USD' or len(unite) != 3 or not (unite.isalpha() and unite.isupper()):
                continue
            for f in liste:
                x = dollars.get((f.get('accn'), f.get('start'), f['end']))
                if x and f['val'] and f.get('form') in fa.FORMES and abs(f['val'] / x - 1) > 0.001:
                    convertis.setdefault((f.get('accn'), unite, f['end']), set()).add(e)
    return {unite for (_, unite, _), totaux in convertis.items() if len(totaux) >= 3}


def paiement_d_interets(periodes):
    """(valeur, étiquette) des intérêts payés dans la première période (la préférée) qui les donne, sinon None."""
    return next(((p[e], e) for p in periodes for e in INTERETS_PAYES if e in p), None)


def capitaux_du_rapport(companyfacts):
    """{numéro du rapport: [(date, montant)]} des capitaux propres, sous tous leurs noms (CAPITAUX_PUBLIES), dans les rapports annuels."""
    res, faits = {}, (companyfacts.get('facts') or {}).get('us-gaap') or {}
    for e in CAPITAUX_PUBLIES:
        for f in (faits.get(e) or {}).get('units', {}).get('USD', []):
            if f.get('form') in fa.FORMES and not f.get('start'):
                res.setdefault(f.get('accn'), []).append((f['end'], f['val']))
    return res


# --- Les lignes d'un exercice -------------------------------------------------------------------------------------------

def en_lignes(ex, ajouts, postes, trimestriels=None):
    """L'exercice tel qu'il est publié : {'fin', 'v': {code: montant}, 'etiquettes': {code: étiquette ou calcul}, 'vides': {code: raison}}.
    ex : un exercice de la lecture (non modifié) ; ajouts : ajouts_de() ; postes : [postes_de(rapport)] des rapports annuels retenus ;
    trimestriels : les mêmes postes de bilan avec ce que les rapports trimestriels y ajoutent, pour dire la raison d'une case vide."""
    inconnues = set(ex['v']) - CONNUES
    if inconnues:
        raise SystemExit(f'grandeurs que le programme des lignes ne connaît pas : {", ".join(sorted(inconnues))}')
    propose = {}  # code : (montant, étiquette)
    for etat, l in SOURCES.items():
        for code, cle, admises, _ in l:
            if cle is None:
                if code in ajouts:
                    propose[code] = ajouts[code]
            elif cle in ex['v'] and ex['etiquettes'].get(cle) in admises:
                propose[code] = (ex['v'][cle], ex['etiquettes'][cle])
    v, etiquettes, vides = {}, {}, {}

    # LU : le montant est sous son étiquette dans un rapport annuel
    for etat, codes in LIGNES.items():
        for code in codes:
            if code in propose:
                x, e = propose[code]
                if any(p[etat].get(e) == x for p in postes):
                    v[code], etiquettes[code] = x, e
                elif trimestriels and trimestriels.get(e) == x:
                    vides[code] = 'seulement dans un rapport trimestriel'
                else:
                    vides[code] = "pas sous cette étiquette dans un rapport annuel (somme ou montant d'ailleurs)"

    # les garde-fous : on vide, on ne corrige pas
    for code in ('charge_interets', 'interets_verses'):
        if v.get(code, 0) < 0:
            del v[code], etiquettes[code]
            vides[code] = 'montant négatif : un produit sous le nom d\'une charge'
    total = v.get('actif_total')
    # quand le total de l'actif et celui du passif se contredisent, on ne sait pas lequel est faux : rien n'est vidé (signalé actif_passif)
    if total is not None and not ('passif_total' in v and faux(total, v['passif_total'])):
        for code in ACTIF + PASSIF:
            if code not in v:
                continue
            limite = total
            if code in PASSIF:
                # les capitaux propres des rapports qui portent ce montant ; illisibles : seule une erreur d'échelle est vidée
                capitaux = [c for p in postes if p['bilan'].get(etiquettes[code]) == v[code] for c in p.get('capitaux', [])]
                limite = total - min([0, *capitaux]) if capitaux else 10 * total
            if v[code] > limite + max(0.005 * abs(limite), 1500):
                del v[code], etiquettes[code]
                vides[code] = "dépasse le total de l'actif"

    # CALCULÉ, à partir de lignes publiées
    def calcul(code, x, a, signe, b):
        if a in v and b in v and abs(v[a] + (v[b] if signe == '+' else -v[b]) - x) < 1:
            v[code], etiquettes[code] = x, f'calcul : {a} {signe} {b}'
            vides.pop(code, None)
            return True
        return False

    if 'ca' not in v and 'ca' in ex['v']:
        e = ex['etiquettes']['ca']
        if e in VENTES_CALCULEES:
            a, b = VENTES_CALCULEES[e]
            essais = [a, 'avant_impot_hors_equivalences'] if a == 'avant_impot' else [a]
            if not any(calcul('ca', ex['v']['ca'], a, '+', b) for a in essais):
                vides['ca'] = 'somme de lignes non publiées'
    if 'exploitation' not in v and ex['etiquettes'].get('exploitation') in CHARGES_DE:
        if not calcul('exploitation', ex['v']['exploitation'], 'ca', '-', CHARGES_DE[ex['etiquettes']['exploitation']]):
            vides['exploitation'] = 'différence de lignes non publiées'
    if (libre := flux_libre(ex['v'])) is not None:
        a = 'flux_exploitation' if 'flux_exploitation' in v else 'flux_exploitation_poursuivies'
        if not calcul('flux_libre', libre, a, '-', 'investissements'):
            vides['flux_libre'] = 'différence de lignes non publiées'

    # ce que la lecture donne sous une étiquette d'un autre sens, et que rien ne publie
    for cle in ex['v']:
        siens = [c for c, k in CLE.items() if k == cle]
        if cle in MEME_MONTANT and v.get(MEME_MONTANT[cle]) == ex['v'][cle]:
            continue  # publié sous le nom qui est le sien
        if cle == 'interets_payes' and ex['etiquettes'].get(cle) in INTERETS_PAYES and 'interets_verses' in v:
            continue
        if siens and not any(c in v or c in vides for c in siens):
            vides[siens[0]] = "étiquette d'un autre sens, ou calcul non publiable"
    return {'fin': ex['fin'], 'v': {c: v[c] for c in CODES if c in v}, 'etiquettes': {c: etiquettes[c] for c in CODES if c in etiquettes},
            'vides': vides}


def faux(a, b):
    return abs(a - b) > max(0.005 * max(abs(a), abs(b)), 1500)  # 1 500 : l'arrondi au millier de dollars


def signalements(ex):
    """Les codes de SIGNALEMENTS qui portent sur les montants de cet exercice (en_lignes). Une mesure : rien n'est corrigé."""
    v = ex['v']

    res = []
    if 'actif_total' in v and 'passif_total' in v and faux(v['actif_total'], v['passif_total']):
        res.append('actif_passif')
    if all(c in v for c in ('brut', 'ca', 'cout_ventes')) and faux(v['brut'], v['ca'] - v['cout_ventes']):
        res.append('brut')
    parts = ('dette_longue', 'dette_longue_part_courante', 'dette_longue_hors_part_courante')
    if all(c in v for c in parts) and faux(v[parts[0]], v[parts[1]] + v[parts[2]]):
        res.append('dette_longue')
    avant = v.get('avant_impot', v.get('avant_impot_hors_equivalences'))
    if avant is not None and 'impot' in v:
        abandon, cible = v.get('activites_abandonnees', 0), v.get('net_total')
        if cible is None and 'net_groupe' in v and 'minoritaires' in v:
            cible = v['net_groupe'] + v['minoritaires']
        retrait = 0
        if 'activites_abandonnees' not in v and 'activites_abandonnees_groupe' in v and 'net_groupe' in v:
            # la part du groupe des activités abandonnées se compare au résultat du groupe, pas au total
            abandon, cible, retrait = v['activites_abandonnees_groupe'], v['net_groupe'], v.get('minoritaires', 0)
        if cible is not None:
            x = avant - v['impot'] + abandon - retrait
            # avec ou sans les mises en équivalence : le nom de l'étiquette ne dit pas toujours si le déclarant les a comptées
            if faux(x, cible) and faux(x + v.get('mises_en_equivalence', 0), cible):
                res.append('resultat_net')
    return res


def chevauchements(fins):
    """Les clôtures dont l'année recouvre celle d'une autre (moins de 350 jours entre les deux)."""
    fins = sorted(fins)
    return {f for a, b in zip(fins, fins[1:]) if (fa.jour(b) - fa.jour(a)).days < 350 for f in (a, b)}


def prouver(lire, cik, anciens, exos):
    """{'monnaies': […]} d'une société publiée aussi dans une autre monnaie ; sinon {'exercices': [(exercice en lignes, [dépôts des
    états])], 'depots_cik': {dépôt: numéro de société} des rapports d'un ancien numéro}.
    lire : numéro -> companyfacts. Les rapports sont ceux que la lecture retient (fa.rapports_retenus), dans leur version sans
    trimestriels."""
    donnees = [(c, lire(c)) for c in [cik] + anciens]
    fins = {x['fin'] for x in exos}
    monnaies = sorted({m for _, d in donnees for m in autres_monnaies(d, fins)})
    if monnaies:
        return {'monnaies': monnaies}
    complets = [fa.rapports(d) for _, d in donnees]
    # comme construire_comptes_us : les anciens numéros du plus ancien au plus récent
    periodes = []
    lus = fa.lire_exercices(complets[0], *reversed(complets[1:]), periodes=periodes)
    periodes = {x['fin']: p for x, p in zip(lus, periodes)}
    origine = {id(p): (n, f) for raps in complets for n, r in raps.items() for f, p in r['exercices'].items()}
    retenus, _ = fa.rapports_retenus(complets[0], *reversed(complets[1:]))
    seuls, numero_de, ajoutes, capitaux = {}, {}, {}, {}
    for c, d in donnees:
        for n, l in capitaux_du_rapport(d).items():
            capitaux.setdefault(n, l)
        faits = faits_ajoutes(d)
        ajoutes = {**faits, **ajoutes}
        for n, r in fa.rapports(annuels_seuls(d)).items():
            if n in retenus and n not in seuls:
                seuls[n] = {**r, 'exercices': {f: p for f, p in r['exercices'].items() if f in retenus[n]['exercices']}}
                seuls[n]['ajouts'] = {f: {e: faits[n, f, e] for e in ETIQUETTES_AJOUTEES if (n, f, e) in faits} for f in seuls[n]['exercices']}
                numero_de[n] = c
    candidats = sorted(seuls.items(), key=lambda t: (t[1]['depot'], t[0]), reverse=True)
    res = []
    for ex in exos:
        cloture = fa.jour(ex['fin'])
        postes = [(n, {**postes_de(r, ex['fin']), 'capitaux': [x for d, x in capitaux.get(n, []) if abs((fa.jour(d) - cloture).days) <= 10]})
                  for n, r in candidats]
        trimestriels = {}
        for r in retenus.values():
            for e, x in bilan_du_rapport(r, ex['fin']).items():
                trimestriels.setdefault(e, x)
        ajouts = ajouts_de(periodes.get(ex['fin'], []), origine, ajoutes)
        if (paye := paiement_d_interets(periodes.get(ex['fin'], []))):
            ajouts['interets_verses'] = paye
        ligne = en_lignes(ex, ajouts, [p for _, p in postes], trimestriels)
        res.append((ligne, depots_de(postes, ligne)))
    return {'exercices': res, 'depots_cik': {n: numero_de[n] for _, depots in res for n in depots if n and numero_de[n] != cik}}


def depots_de(postes, ex):
    """[dépôt de chaque état] : le dernier déposé des rapports qui portent tous ses montants LUS, sinon ''. postes : [(numéro,
    postes_de())], le dernier déposé d'abord."""
    res = []
    for etat in ETATS:
        lus = [(ex['etiquettes'][c], ex['v'][c]) for c in LIGNES[etat] if c in ex['v'] and not ex['etiquettes'][c].startswith('calcul : ')]
        res.append(next((n for n, p in postes if lus and all(p[etat].get(e) == x for e, x in lus)), ''))
    return res


def _ouvrir(chemin):
    global _ZIP
    _ZIP = zipfile.ZipFile(chemin)


def _prouver(s):
    return prouver(lambda c: json.loads(_ZIP.read(f'CIK{c:010d}.json')), s['cik'], s['anciens'], s['exos'])


# --- Ranger ------------------------------------------------------------------------------------------------------------

def montants(ex):
    """Les montants d'un exercice en lignes, dans l'ordre de CODES, en millions (comme ca_m)."""
    return [resultats(ex['v'].get(c), None)[0] for c in CODES]


def etiquettes(exos):
    """{code: étiquette} ; quand elle change d'un exercice à l'autre : {code: [[clôture, étiquette], …]}, la première puis chaque changement."""
    suites = {}
    for ex in exos:
        for code, e in ex['etiquettes'].items():
            suite = suites.setdefault(code, [])
            if not suite or suite[-1][1] != e:
                suite.append([ex['fin'], e])
    return {c: suites[c][0][1] if len(suites[c]) == 1 else suites[c] for c in CODES if c in suites}


def societe(cik, preuve):
    lignes = [ex for ex, _ in preuve['exercices']]
    res = {'cik': cik, 'devise': 'USD', 'etiquettes': etiquettes(lignes),
           'exercices': [[ex['fin']] + depots + montants(ex) for ex, depots in preuve['exercices']]}
    if preuve['depots_cik']:
        res['depots_cik'] = preuve['depots_cik']
    doubles = chevauchements(ex['fin'] for ex in lignes)
    dits = {ex['fin']: e for ex in lignes if (e := signalements(ex) + ['chevauche'] * (ex['fin'] in doubles))}
    if dits:
        res['signalements'] = dits
    return res


def lecture_etrangere():
    """(symboles de l'appli, numéros) des sociétés que comptes-us.json publie par la lecture « étrangère » (etranger). Sans aucune, le
    fichier n'est pas celui qu'on attend (absent, ou récrit avant construire_comptes_etrangers.py) : le programme s'arrête."""
    chemin = os.path.join(RACINE, 'comptes-us.json')
    siennes = {}
    if os.path.exists(chemin):
        with open(chemin, encoding='utf-8') as f:
            siennes = {k: v for k, v in json.load(f).get('societes', {}).items() if v.get('etranger')}
    if not siennes:
        raise SystemExit(f'{chemin} : aucune société marquée « etranger » (fichier absent, ou pas encore complété par '
                         'construire_comptes_etrangers.py) : impossible de savoir qui retirer, rien n\'est écrit')
    return {k.replace('-', '.') for k in siennes}, {v['cik'] for v in siennes.values()}


def symboles_europeens():
    """Les symboles des sociétés d'Europe : comme dans historique-paquets/, un même symbole des deux côtés (« AUB.PA » : Aubay à Paris, ou une
    action de préférence américaine) reste à la société européenne, donc la société américaine n'est pas rangée sous lui."""
    chemin = os.path.join(RACINE, 'comptes-europe.json')
    if not os.path.exists(chemin):
        return set()
    with open(chemin, encoding='utf-8') as f:
        return set(json.load(f)['societes'])


def construire(archive, table):
    """({symbole de l'appli: société}, mesures) ; les sociétés que construire_comptes_us.py publie, sans celles que l'appli lit autrement
    ni celles dont les dollars sont une conversion."""
    symboles, numeros = lecture_etrangere()  # d'abord : s'arrêter avant les lectures longues
    with open(table, encoding='utf-8') as f:
        bourse = json.load(f)['data']
    lues, autres, _ = us.lire_societes(bourse, us.Archive(archive))
    lues = [s for s in lues if not us.sans_comptes(s['nom'], s['exos'])]
    siennes = {s['symbole'] for s in lues}
    noms = lambda s: [n for _, n in historique.symboles_de_l_appli(s['symbole'], autres.get(s['cik_cote'], []), siennes, 'edgar')]
    etrangeres = [s for s in lues if {s['cik'], s['cik_cote']} & numeros or set(noms(s)) & symboles]
    lues = [s for s in lues if s not in etrangeres]
    print(f'{len(etrangeres)} sociétés retirées, lues comme étrangères : {", ".join(sorted(s["symbole"] for s in etrangeres))}', flush=True)
    print(f'{len(lues)} sociétés à examiner ({time.strftime("%H:%M:%S")})', flush=True)
    with ProcessPoolExecutor(initializer=_ouvrir, initargs=(archive,)) as ex:
        preuves = list(ex.map(_prouver, lues, chunksize=20))
    converties = {s['symbole']: p['monnaies'] for s, p in zip(lues, preuves) if 'monnaies' in p}
    print(f'{len(converties)} sociétés retirées, dollars de conversion : {", ".join(sorted(converties))}', flush=True)
    societes, vides, depasse, pris, ecrites = {}, {}, [], symboles_europeens(), 0
    for s, p in zip(lues, preuves):
        if 'monnaies' in p:
            continue
        ecrites += 1
        une = societe(s['cik'], p)
        for ligne, _ in p['exercices']:
            for code, raison in ligne['vides'].items():
                vides.setdefault(code, {}).setdefault(raison, 0)
                vides[code][raison] += 1
                if raison == "dépasse le total de l'actif":
                    depasse.append([s['symbole'], ligne['fin'], code])
        for nom in noms(s):
            if nom not in pris:
                societes[nom] = une
    return societes, {'societes': ecrites, 'etrangeres': sorted(s['symbole'] for s in etrangeres),
                      'converties': dict(sorted(converties.items())), 'vides': vides, 'depasse': depasse}


def ecrire(dossier, societes):
    tete = {'version': VERSION, 'source': 'SEC EDGAR, comptes annuels publics (10-K), companyfacts XBRL',
            'prepare_le': date.today().isoformat(), 'lignes': LIGNES, 'libelles': LIBELLES, 'voisins': VOISINS,
            'signalements': SIGNALEMENTS}
    paquets = {f'{n:02d}.json': dict(tete, societes={}) for n in range(historique.PAQUETS)}
    for k in sorted(societes):  # ordre des symboles : mêmes données, mêmes octets
        paquets[f'{historique.numero_paquet(k):02d}.json']['societes'][k] = societes[k]
    historique.ranger(dossier, paquets)


def main(archive, table=None, mesures_dans=None):
    debut = time.time()
    table = table or os.path.join(os.path.dirname(os.path.abspath(archive)), 'company_tickers_exchange.json')
    societes, mesures = construire(archive, table)
    dossier = os.path.join(RACINE, DOSSIER)
    ecrire(dossier, societes)
    octets = [os.path.getsize(os.path.join(dossier, f'{n:02d}.json')) for n in range(historique.PAQUETS)]
    print(f'{DOSSIER} : {mesures["societes"]} sociétés sous {len(societes)} symboles, {sum(octets) / 1e6:.1f} Mo, le plus gros '
          f'{max(octets) / 1e6:.2f} Mo, {time.time() - debut:.0f} s')
    print('cases vidées : ' + json.dumps(mesures['vides'], ensure_ascii=False))
    if mesures_dans:
        with open(mesures_dans, 'w', encoding='utf-8') as f:
            json.dump(mesures, f, ensure_ascii=False)


if __name__ == '__main__':
    main(*sys.argv[1:4])
