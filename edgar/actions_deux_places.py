"""Le nombre d'actions D'ORIGINE des sociétés de comptes-deux-places.json, année par année, prouvé dans les « companyfacts » d'EDGAR (30/12/2026).

Aux États-Unis, une action cotée (ADS) vaut souvent plusieurs actions d'origine : le nombre ne se prend pas sans preuve. Une case n'est remplie que si :

1. le même rapport donne le nombre moyen d'actions de l'exercice, le bénéfice par action et le bénéfice qui, divisé par ce nombre, le redonne : à
   0,5 % près, ou, arrondi au nombre de décimales publié, exactement, avec 2 % d'écart au plus (dilué avec dilué ; de base sinon). Le bénéfice est la
   part du groupe, ou le montant que le rapport publie pour les seules actions ordinaires ;
2. un second témoin dit que ce nombre compte des actions d'origine et non des certificats : la page de garde du rapport annuel
   (dei:EntityCommonStockSharesOutstanding), ou une ligne « origine » de edgar/deux-places-actions.tsv, écrite après lecture du rapport ;
3. le PER que l'appli en tirera n'est pas faux : net_m ÷ actions_m a le signe du bénéfice par action publié et s'en écarte de moins de moitié
   (rapport entre 0,67 et 1,5). Sinon la case est vide, relevés compris (per_juste, appliqué par construire_deux_places.py, qui a net_m) ;
4. l'échelle est celle de la base (comptes-us.json) : pour chaque exercice, le nombre du DERNIER rapport déposé qui le donne, tel qu'il est écrit.
   Après une division, les deux ou trois derniers exercices redonnés sont à la nouvelle échelle, les plus anciens à l'ancienne ; l'appli les accorde
   (echelleActions.ts). Si ce dernier rapport ne prouve pas l'exercice, un rapport plus ancien ne sert que s'il est prouvé à la même échelle.

Les lignes de edgar/deux-places-actions.tsv (chacune avec la phrase du rapport et son adresse) :
- origine : le nombre et le bénéfice par action balisés comptent des actions d'origine (parité du certificat, catégories d'actions) ;
- releve : un exercice lu dans le rapport quand l'archive ne le donne pas (une valeur par catégorie d'actions, étiquette maison) ;
  « valeur » = bénéfice en millions | nombre d'actions en millions | bénéfice par action ; la preuve est refaite ;
- division : une division (facteur > 1) ou un regroupement (< 1) lu dans un rapport ; « exercice » = le jour d'effet (le mois seul, AAAA-MM, si le
  jour n'est pas lu), « valeur » = le facteur. Publiée dans la société (« divisions ») ;
- vide : la société reste sans nombre d'actions, avec la raison.
"""
import csv
import json
import os
import sys
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from statistics import median

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
from nombre_actions import simple  # noqa: E402

FORMES = {'10-K', '10-K/A', '10-KT', '10-KT/A', '20-F', '20-F/A', '40-F', '40-F/A'}
COMPTES_EN_6K = {16868}  # comme construire_comptes_etrangers
GARDE = 'EntityCommonStockSharesOutstanding'
# (nombre d'actions, bénéfice par action, bénéfices des seules actions ordinaires) ; le dilué d'abord
SORTES = [
    ('dilué',
     ['WeightedAverageNumberOfDilutedSharesOutstanding', 'AdjustedWeightedAverageShares', 'WeightedAverageNumberOfShareOutstandingBasicAndDiluted'],
     ['DilutedEarningsLossPerShare', 'EarningsPerShareDiluted', 'BasicAndDilutedEarningsLossPerShare', 'EarningsPerShareBasicAndDiluted'],
     ['ProfitLossAttributableToOrdinaryEquityHoldersOfParentEntityIncludingDilutiveEffects', 'NetIncomeLossAvailableToCommonStockholdersDiluted',
      'ProfitLossAttributableToOrdinaryEquityHoldersOfParentEntity', 'NetIncomeLossAvailableToCommonStockholdersBasic']),
    ('de base',
     ['WeightedAverageNumberOfSharesOutstandingBasic', 'WeightedAverageShares', 'WeightedAverageNumberOfSharesIssuedBasic',
      'WeightedAverageNumberOfShareOutstandingBasicAndDiluted'],
     ['BasicEarningsLossPerShare', 'EarningsPerShareBasic', 'BasicAndDilutedEarningsLossPerShare', 'EarningsPerShareBasicAndDiluted'],
     ['ProfitLossAttributableToOrdinaryEquityHoldersOfParentEntity', 'NetIncomeLossAvailableToCommonStockholdersBasic']),
]
GROUPE = ['ProfitLossAttributableToOwnersOfParent', 'NetIncomeLoss']
MINORITAIRES = ['ProfitLossAttributableToNoncontrollingInterests', 'NetIncomeLossAttributableToNoncontrollingInterest']
NOMBRES = {e for s in SORTES for e in s[1]}
PAR_ACTION = {e for s in SORTES for e in s[2]}
BENEFICES = {e for s in SORTES for e in s[3]} | set(GROUPE) | set(MINORITAIRES) | {'ProfitLoss'}
ECHELLES = (1, 1000, 1000000, 0.001, 0.000001)  # un nombre balisé en milliers ou en millions, ou des unités balisées mille fois trop grand
TOLERANCE = 0.005
TOLERANCE_ARRONDI = 0.02  # au-delà, vide, même si l'arrondi tombe juste (un bénéfice de quelques centimes par action)
ACCORD_DU_PER = (0.67, 1.5)  # entre le bénéfice par action que l'appli recalcule (net_m ÷ actions_m) et le publié ; hors de là, pas de nombre d'actions


def jour(d):
    return date.fromisoformat(d)


def rapports(companyfacts, cik):
    """Les rapports annuels, du plus ancien au plus récent : [{'depot', 'faits': {(étiquette, unité, début, fin): valeur}, 'garde': nombre}]."""
    res = {}
    formes = FORMES | ({'6-K'} if cik in COMPTES_EN_6K else set())
    for espace in ('dei', 'ifrs-full', 'us-gaap'):
        for e, contenu in ((companyfacts.get('facts') or {}).get(espace) or {}).items():
            if e != GARDE and e not in NOMBRES and e not in PAR_ACTION and e not in BENEFICES:
                continue
            for unite, liste in contenu.get('units', {}).items():
                for f in liste:
                    if f.get('form') in formes and isinstance(f.get('val'), (int, float)) and 'end' in f:
                        r = res.setdefault(f['accn'], {'accn': f['accn'], 'depot': f['filed'], 'faits': {}, 'garde': {}})
                        if e == GARDE:
                            r['garde'][f['end']] = f['val']
                        else:
                            r['faits'].setdefault((e, unite, f.get('start'), f['end']), f['val'])
    for r in res.values():
        r['garde'] = r['garde'][max(r['garde'])] if r['garde'] else None
    return sorted(res.values(), key=lambda r: (r['depot'], r['accn']))


def periodes(rapport, fin):
    """[{étiquette: valeur}] par période d'un an finissant à `fin` (3 jours près), la monnaie des montants comprise : {(étiquette, unité): valeur}."""
    res = {}
    for (e, unite, debut, f), v in rapport['faits'].items():
        if debut and abs((jour(f) - jour(fin)).days) <= 3 and 350 <= (jour(f) - jour(debut)).days <= 380:
            res.setdefault((debut, f), {})[e, unite] = v
    return list(res.values())


def arrondit_juste(x, publie):
    """x, arrondi au nombre de décimales du bénéfice par action publié, est-il ce bénéfice ? Sous 100, deux décimales au moins : les données ne gardent
    pas les zéros de la fin (« 1,10 » y est écrit 1.1)."""
    decimales = max(0, -Decimal(repr(float(publie))).normalize().as_tuple().exponent, 2 if abs(publie) < 100 else 0)
    pas = Decimal(1).scaleb(-decimales)
    return Decimal(repr(float(x))).quantize(pas, ROUND_HALF_UP) == Decimal(repr(float(publie))).quantize(pas, ROUND_HALF_UP)


def prouve_de_pres(benefice, nombre, par_action):
    """Le facteur d'unité (1, mille, un million ou leurs inverses) qui fait que bénéfice ÷ nombre redonne le bénéfice par action à 0,5 % près ; None sinon."""
    if not nombre or nombre <= 0 or not par_action or benefice is None:
        return None
    return next((k for k in ECHELLES if abs(benefice / (nombre * k) - par_action) <= TOLERANCE * abs(par_action)), None)


def prouve_a_l_arrondi(benefice, nombre, par_action):
    """De même quand, arrondi comme le bénéfice par action publié, le quotient le redonne exactement, à 2 % près au plus ; None sinon."""
    if not nombre or nombre <= 0 or not par_action or benefice is None:
        return None
    return next((k for k in ECHELLES if abs((x := benefice / (nombre * k)) - par_action) <= TOLERANCE_ARRONDI * abs(par_action)
                 and arrondit_juste(x, par_action)), None)


def prouve(benefice, nombre, par_action):
    return prouve_de_pres(benefice, nombre, par_action) or prouve_a_l_arrondi(benefice, nombre, par_action)


def preuve_annuelle(rapport, fin, devise):
    """(nombre d'actions, 'dilué' ou 'de base', 'retrouvé' ou 'expliqué', à l'arrondi ou non) de l'exercice dans ce rapport ; None sans preuve.

    D'abord à 0,5 % près, puis à l'arrondi.

    D'abord la part du groupe (dilué, puis de base), puis les montants des seules actions ordinaires. Un montant plus grand que la part du groupe
    (de plus de 5 %) n'est pas pris : il ajoute au bénéfice celui de parts échangeables, et le bénéfice de l'appli ne les compte pas (Restaurant Brands)."""
    for preuve, comment in ((f, c) for f in (prouve_de_pres, prouve_a_l_arrondi) for c in ('retrouvé', 'expliqué')):
        for sorte, nombres, pars, ordinaires in SORTES:
            for p in periodes(rapport, fin):
                lu = lambda e, u=devise: p.get((e, u))
                groupe = [x for e in GROUPE if (x := lu(e)) is not None]
                if not groupe and not any(lu(e) for e in MINORITAIRES) and lu('ProfitLoss') is not None:
                    groupe = [lu('ProfitLoss')]
                repere = groupe or [x for e in SORTES[1][3] if (x := lu(e)) is not None]  # sans part du groupe publiée : les actions ordinaires, de base
                montants = groupe if comment == 'retrouvé' else [x for e in ordinaires if (x := lu(e)) is not None
                                                                 and (not repere or x <= repere[0] + 0.05 * abs(repere[0]))]
                for e_n in nombres:
                    n = p.get((e_n, 'shares'))
                    for e_p in pars:
                        par = lu(e_p, f'{devise}/shares')
                        for montant in montants:
                            if k := preuve(montant, n, par):
                                return n * k, sorte, comment, preuve is prouve_a_l_arrondi
    return None


def par_action_publie(rapport, fin, devise):
    """Le bénéfice par action publié de l'exercice dans ce rapport, le dilué d'abord ; None s'il n'y en a pas."""
    return next((p[e, f'{devise}/shares'] for _, _, pars, _ in SORTES for p in periodes(rapport, fin) for e in pars if (e, f'{devise}/shares') in p), None)


def per_juste(net_m, actions_m, par_action):
    """L'appli calcule le PER avec net_m ÷ actions_m : faux quand ce quotient est de signe opposé au bénéfice par action publié, ou s'en écarte trop
    (net_m d'avant un retraitement, dividendes de préférence qui pèsent autant que le reste). Sans net_m, rien à comparer."""
    if net_m is None or par_action is None:
        return True
    if not par_action:
        return not net_m
    bas, haut = ACCORD_DU_PER
    return bas <= net_m / actions_m / par_action <= haut


def _sans_milliers(x):
    for k in (1e-6, 1e-3, 1, 1e3, 1e6):
        if 0.98 <= x * k <= 1.02:
            return x * k
    return next((x * k for k in (1e-6, 1e-3, 1e3, 1e6) if 1 / 500 <= x * k <= 500 and not 1 / 500 <= x <= 500), x)


def lien(avant, apres):
    """Par combien les actions ont été multipliées entre deux rapports annuels, d'après les années qu'ils donnent tous les deux : 1 sans division,
    le facteur d'une division prouvée (le bénéfice par action des mêmes années est divisé d'autant), 0 quand les deux ne s'accordent pas, None sans
    année commune."""
    communs = [(k, v, apres['faits'][k]) for k, v in avant['faits'].items() if k in apres['faits'] and k[2]]
    nombres = [_sans_milliers(b / a) for k, a, b in communs if k[0] in NOMBRES and a > 0 and b > 0]
    pars = [a / b for k, a, b in communs if k[0] in PAR_ACTION and abs(a) >= 0.05 and abs(b) >= 0.05 and a * b > 0]
    if not nombres:
        return None
    f = simple(median(nombres))
    if f == 1 or f is None and 0.8 <= median(nombres) <= 1.25:  # un retraitement, une petite distribution : pas une division
        return 1
    if f is None or not pars or not abs(median(pars) / f - 1) <= 0.03:
        return 0
    return f


def continuite(avant, apres):
    """Deux rapports sans année commune : vrai si le dernier nombre d'actions de l'un et le premier de l'autre ne sautent pas (à un quart près)."""
    def serie(r):
        return sorted((k[3], v) for k, v in r['faits'].items() if k[0] in NOMBRES and k[2] and v > 0)
    a, b = serie(avant), serie(apres)
    return bool(a and b) and 0.8 <= _sans_milliers(b[0][1] / a[-1][1]) <= 1.25


def echelles(reps, divisions=()):
    """{numéro du rapport: facteur qui met ses actions à l'échelle du dernier rapport} et [(dépôt, facteur)] des divisions prouvées. Un rapport dont
    le lien avec les suivants n'est pas prouvé n'y est pas, ni ceux d'avant. `divisions` : [(jour, facteur)] lues dans un rapport (lignes « division »)."""
    avec = [r for r in reps if any(k[0] in NOMBRES for k in r['faits'])]
    if not avec:
        return {}, []
    res, prouvees = {avec[-1]['accn']: 1.0}, []
    for i in range(len(avec) - 2, -1, -1):
        r, suivant = avec[i], avec[i + 1]
        z, f = next(((z, f) for z in avec[i + 1:] if (f := lien(r, z)) is not None), (suivant, None))
        lue = next((k for d, k in divisions if r['depot'] < d <= z['depot']), None)
        if lue is not None:
            if f not in (None, 1) and abs(f / lue - 1) > 0.01:
                break
            f = f if f not in (None, 1) else lue
        elif f is None and continuite(r, suivant):
            f = 1
        if not f:
            break
        if f != 1:
            prouvees.append((z['depot'], f))
        res[r['accn']] = res[z['accn']] * f
    return res, sorted(set(prouvees))


def lire_specifications(chemin):
    """{symbole: [ligne]} de edgar/deux-places-actions.tsv."""
    res = {}
    if os.path.exists(chemin):
        with open(chemin, encoding='utf-8', newline='') as f:
            for l in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
                if l['regle'] not in ('origine', 'releve', 'division', 'vide') or not l['phrase'] or not l['document'].startswith('https://www.sec.gov/'):
                    raise SystemExit(f'deux-places-actions.tsv : ligne sans règle connue, sans phrase ou sans document ({l["symbole"]})')
                res.setdefault(l['symbole'], []).append(l)
    return res


def divisions_publiees(spec):
    """[{date, actions_multipliees_par, preuve}] des divisions lues dans un rapport, de la plus ancienne à la plus récente. 5 : une action en devient
    cinq ; 0,1 : dix en deviennent une. Le nom évite la confusion avec le `facteur` d'une division dans l'appli, qui est l'inverse."""
    res = []
    for l in sorted((l for l in spec if l['regle'] == 'division'), key=lambda l: l['exercice']):
        f = float(l['valeur'])
        res.append({'date': l['exercice'], 'actions_multipliees_par': int(f) if f == int(f) else f, 'preuve': l['phrase']})
    return res


def actions_societe(companyfacts, cik, devise, fins, spec=()):
    """([nombre d'actions en millions ou None] pour chaque fin, [détail par exercice], divisions prouvées)."""
    if vide := next((l for l in spec if l['regle'] == 'vide'), None):
        return [None] * len(fins), [{'fin': f, 'raison': vide['phrase']} for f in fins], []
    reps = rapports(companyfacts, cik)
    lues = [(l['exercice'], float(l['valeur'])) for l in spec if l['regle'] == 'division']
    facteurs, prouvees = echelles(reps, lues)
    trouves = []
    for fin in fins:
        x, raison = None, 'aucun bénéfice par action et nombre d\'actions du même rapport ne se redonnent'
        # du dernier rapport qui donne un nombre d'actions pour cet exercice aux plus anciens, tant que leur échelle est prouvée la même
        donnent = [r for r in reversed(reps) if any(e in NOMBRES for p in periodes(r, fin) for e, _ in p)]
        for r in donnent:
            if r is not donnent[0] and (r['accn'] not in facteurs or facteurs[r['accn']] != facteurs.get(donnent[0]['accn'])):
                raison = 'le dernier rapport qui donne l\'exercice ne le prouve pas, et les plus anciens ne sont pas à la même échelle'
                break
            if p := preuve_annuelle(r, fin, devise):
                x = {'fin': fin, 'actions': p[0], 'sorte': p[1], 'preuve': p[2], 'arrondi': p[3], 'rapport': r['accn'], 'facteur': facteurs.get(r['accn']), 'garde': r['garde'],
                     'par_action': par_action_publie(r, fin, devise)}
                break
        trouves.append((fin, x, raison))
    # le témoin des actions d'origine : une ligne « origine », ou un exercice qui s'accorde avec la page de garde (de son rapport, ou d'un autre)
    gardes = [r['garde'] * facteurs[r['accn']] for r in reps if r['garde'] and r['accn'] in facteurs]
    temoin = any(l['regle'] == 'origine' for l in spec) or any(
        x and x['facteur'] and gardes and 0.7 <= x['actions'] * x['facteur'] / gardes[-1] <= 1.4 for _, x, _ in trouves) or any(
        x and x['garde'] and 0.7 <= x['actions'] / x['garde'] <= 1.4 for _, x, _ in trouves)
    valeurs, details = [], []
    for fin, x, raison in trouves:
        if x and not temoin:
            x, raison = None, 'nombre démenti par la page de garde' if gardes else 'rien ne dit si ce nombre compte des actions d\'origine'
        if x is None:
            for l in spec:
                if l['regle'] == 'releve' and l['exercice'] == fin:
                    montant, n, par = (float(v) for v in l['valeur'].split('|'))
                    if prouve(montant, n, par) != 1:
                        raison = 'relevé qui ne redonne pas le bénéfice par action'
                        continue
                    x = {'fin': fin, 'actions': n * 1e6, 'sorte': 'relevé', 'preuve': 'relevé', 'arrondi': False, 'rapport': l['document'], 'par_action': par}
        valeurs.append(round(x['actions'] / 1e6, 3) if x else None)
        details.append(x or {'fin': fin, 'raison': raison})
    return valeurs, details, prouvees
