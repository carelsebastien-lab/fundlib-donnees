"""Le nombre d'actions D'ORIGINE des sociétés de comptes-deux-places.json, année par année, prouvé dans les « companyfacts » d'EDGAR (30/12/2026).

Aux États-Unis, une action cotée (ADS) vaut souvent plusieurs actions d'origine : le nombre ne se prend pas sans preuve. Une case n'est remplie que si :

1. le même rapport donne le nombre moyen d'actions de l'exercice, le bénéfice par action et le bénéfice qui, divisé par ce nombre, le redonne à 0,5 %
   près (dilué avec dilué ; de base sinon). Le bénéfice est la part du groupe, ou le montant que le rapport publie pour les seules actions ordinaires ;
2. un second témoin dit que ce nombre compte des actions d'origine et non des certificats : la page de garde du rapport annuel
   (dei:EntityCommonStockSharesOutstanding), ou une ligne « origine » de edgar/deux-places-actions.tsv, écrite après lecture du rapport ;
3. l'échelle après une division d'actions est celle du dernier rapport annuel : les rapports suivants republient les mêmes années à la nouvelle
   échelle, avec un bénéfice par action divisé d'autant. Sans cette preuve, la série commence après le saut.

Les lignes de edgar/deux-places-actions.tsv (chacune avec la phrase du rapport et son adresse) :
- origine : le nombre et le bénéfice par action balisés comptent des actions d'origine (parité du certificat, catégories d'actions) ;
- releve : un exercice lu dans le rapport quand l'archive ne le donne pas (une valeur par catégorie d'actions, étiquette maison) ;
  « valeur » = bénéfice en millions | nombre d'actions en millions | bénéfice par action ; la preuve à 0,5 % est refaite ;
- division : une division ou un regroupement que les années republiées ne montrent pas ; « exercice » = le jour, « valeur » = le facteur ;
- vide : la société reste sans nombre d'actions, avec la raison.
"""
import csv
import json
import os
import sys
from datetime import date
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


def prouve(benefice, nombre, par_action):
    """Le facteur d'unité (1, mille, un million ou leurs inverses) qui fait que bénéfice ÷ nombre redonne le bénéfice par action à 0,5 % près ; None sinon."""
    if not nombre or nombre <= 0 or not par_action or benefice is None:
        return None
    return next((k for k in ECHELLES if abs(benefice / (nombre * k) - par_action) <= TOLERANCE * abs(par_action)), None)


def preuve_annuelle(rapport, fin, devise):
    """(nombre d'actions, 'dilué' ou 'de base', 'retrouvé' ou 'expliqué') de l'exercice dans ce rapport ; None sans preuve.

    D'abord la part du groupe (dilué, puis de base), puis les montants des seules actions ordinaires. Un montant plus grand que la part du groupe
    (de plus de 5 %) n'est pas pris : il ajoute au bénéfice celui de parts échangeables, et le bénéfice de l'appli ne les compte pas (Restaurant Brands)."""
    for comment in ('retrouvé', 'expliqué'):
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
                            if k := prouve(montant, n, par):
                                return n * k, sorte, comment
    return None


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


def actions_societe(companyfacts, cik, devise, fins, spec=()):
    """([nombre d'actions en millions ou None] pour chaque fin, [détail par exercice], divisions prouvées)."""
    if vide := next((l for l in spec if l['regle'] == 'vide'), None):
        return [None] * len(fins), [{'fin': f, 'raison': vide['phrase']} for f in fins], []
    reps = rapports(companyfacts, cik)
    lues = [(l['exercice'], float(l['valeur'])) for l in spec if l['regle'] == 'division']
    facteurs, prouvees = echelles(reps, lues)
    trouves = []
    for fin in fins:
        x, raison = None, 'aucun bénéfice par action et nombre d\'actions du même rapport qui se redonnent à 0,5 %'
        for r in reversed(reps):
            if not (p := preuve_annuelle(r, fin, devise)):
                continue
            if r['accn'] not in facteurs:
                raison = 'saut non prouvé entre ce rapport et les suivants : la série commence après'
                continue
            x = {'fin': fin, 'actions': p[0] * facteurs[r['accn']], 'sorte': p[1], 'preuve': p[2], 'rapport': r['accn'], 'facteur': facteurs[r['accn']], 'garde': r['garde']}
            break
        trouves.append((fin, x, raison))
    # le témoin des actions d'origine : une ligne « origine », ou un exercice qui s'accorde avec la page de garde (de son rapport, ou d'un autre)
    gardes = [r['garde'] * facteurs[r['accn']] for r in reps if r['garde'] and r['accn'] in facteurs]
    temoin = any(l['regle'] == 'origine' for l in spec) or any(x and gardes and 0.7 <= x['actions'] / g <= 1.4 for _, x, _ in trouves for g in gardes[-1:]) or any(
        x and x['garde'] and 0.7 <= x['actions'] / (x['garde'] * x['facteur']) <= 1.4 for _, x, _ in trouves)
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
                    # à l'échelle du dernier rapport : celle du rapport relu ; sans nombre balisé, les divisions relevées après l'exercice
                    f = next((facteurs[r['accn']] for r in reps if r['accn'] in facteurs and r['accn'].replace('-', '') in l['document']), None)
                    if f is None:
                        f = 1.0
                        for d, k in lues:
                            f *= k if d > fin else 1
                    x = {'fin': fin, 'actions': n * f * 1e6, 'sorte': 'relevé', 'preuve': 'relevé', 'rapport': l['document'], 'facteur': f}
        valeurs.append(round(x['actions'] / 1e6, 3) if x else None)
        details.append(x or {'fin': fin, 'raison': raison})
    return valeurs, details, prouvees
