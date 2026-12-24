"""Le nombre d'actions actuel d'une société américaine et son bénéfice dilué par action, lus dans ses « companyfacts » (SEC EDGAR).

La façon la plus sûre d'avoir le nombre d'actions d'aujourd'hui (24/12/2026), dans le dernier rapport déposé (10-Q ou 10-K) :
1. la page de garde (dei:EntityCommonStockSharesOutstanding), comptée quelques jours avant le dépôt ;
2. si elle manque, parce qu'une société à plusieurs catégories d'actions les compte à part et que l'archive n'a pas ce détail (Alphabet) :
   le nombre au bilan de ce rapport, sinon le nombre moyen de son dernier trimestre (Mastercard, Nike).
Ce nombre ne sert que si le même rapport le confirme par un autre chemin : son nombre moyen d'actions, ou résultat net ÷ bénéfice par action.
C'est la règle du contrat (cours ÷ bénéfice par action = capitalisation ÷ résultat net), appliquée au dernier trimestre plutôt qu'au dernier
exercice : entre les deux, une fusion, un rachat ou une division changent le nombre sans que rien ne soit faux.

Une division d'actions entre les comptes annuels et ce rapport se lit sans deviner : les rapports suivants republient les mêmes périodes
à la nouvelle échelle (facteur). Après le dernier rapport, seul le cours peut la montrer (prix_sec.rupture).
"""
from datetime import date, timedelta
from fractions import Fraction
from statistics import median

from faits_annuels import FORMES, VENTES, egal, jour

GARDE, FLOTTANT = 'EntityCommonStockSharesOutstanding', 'EntityPublicFloat'
# les activités poursuivies (Freeport, Halliburton) et les parts d'une société en commandite (Enterprise Products) : sous d'autres noms
BPA_DILUE = ['EarningsPerShareDiluted', 'EarningsPerShareBasicAndDiluted', 'IncomeLossFromContinuingOperationsPerDilutedShare',
             'NetIncomeLossNetOfTaxPerOutstandingLimitedPartnershipUnitDiluted']
BPA = ['EarningsPerShareBasic', 'EarningsPerShareBasicAndDiluted', 'EarningsPerShareDiluted', 'IncomeLossFromContinuingOperationsPerBasicShare',
       'NetIncomeLossPerOutstandingLimitedPartnershipUnitBasicNetOfTax']
MOYEN = ['WeightedAverageNumberOfSharesOutstandingBasic', 'WeightedAverageNumberOfShareOutstandingBasicAndDiluted',
         'WeightedAverageLimitedPartnershipUnitsOutstanding']
DILUE = ['WeightedAverageNumberOfDilutedSharesOutstanding', 'WeightedAverageLimitedPartnershipUnitsOutstandingDiluted']
MOYEN_DILUE = DILUE + MOYEN
AU_BILAN = 'CommonStockSharesOutstanding'
NET_GROUPE, NET_TOTAL = 'NetIncomeLoss', 'ProfitLoss'
NETS = ['NetIncomeLossAvailableToCommonStockholdersBasic', 'NetIncomeLossAvailableToCommonStockholdersDiluted', NET_GROUPE, NET_TOTAL]
MINORITAIRES, CAPITAUX = 'MinorityInterest', 'StockholdersEquity'
CAPITAUX_TOTAL, PARTS = 'StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest', 'MinorityInterestInOperatingPartnerships'
RAPPORTS = FORMES | {'10-Q', '10-Q/A', '10-QT'}
PERIODIQUES = {'10-K', '10-K/A', '10-KT', '10-Q', '10-Q/A', '10-QT'}  # ceux d'une société qui publie chaque trimestre
UNITES = {**{e: 'shares' for e in [GARDE, AU_BILAN] + MOYEN_DILUE}, **{e: 'USD/shares' for e in BPA + BPA_DILUE},
          **{e: 'USD' for e in NETS + VENTES + [MINORITAIRES, CAPITAUX, CAPITAUX_TOTAL, PARTS, FLOTTANT]}}

ECART = 0.10       # entre les deux chemins du nombre d'actions
# la part de la société hors des actions cotées à partir de laquelle leur valeur n'est plus celle de la société : dans les capitaux, dans le
# résultat ; et le nombre dilué d'actions ÷ le nombre moyen
HORS_BOURSE, HORS_RESULTAT, DILUTION = 0.25, 0.20, 4 / 3
AGE = 150          # jours, du compte d'actions à la séance : au-delà, un rapport trimestriel au moins manque (143 au plus, le 27/11/2026)
EXERCICE = 550     # jours : au-delà, ce n'est plus le dernier exercice


def ecart(a, b):
    return (jour(b) - jour(a)).days


def depots(companyfacts):
    """{numéro du rapport: {'depot', 'forme', 'faits': {(étiquette, début, fin): valeur}}} : les rapports annuels et trimestriels."""
    res = {}
    for espace in ('dei', 'us-gaap'):
        for e, contenu in ((companyfacts.get('facts') or {}).get(espace) or {}).items():
            for f in contenu.get('units', {}).get(UNITES[e], []) if e in UNITES else []:
                if f.get('form') in RAPPORTS and isinstance(f.get('val'), (int, float)):
                    r = res.setdefault(f['accn'], {'depot': f['filed'], 'forme': f['form'], 'faits': {}})
                    r['faits'].setdefault((e, f.get('start'), f['end']), f['val'])
    return res


def meme_societe(d, rapport):
    """Ce rapport, rangé sous une autre société, est-il bien celui de la société dont voici les rapports (d) ? Au moins deux résultats nets
    d'une même période y sont les mêmes, et la plupart. Une société dépose aussi les rapports de filiales, qui n'ont pas ses chiffres."""
    connus = {}
    for x in d.values():
        for k, v in x['faits'].items():
            if k[0] in NETS:
                connus.setdefault(k, set()).add(v)
    communs = [any(egal(v, w) for w in connus[k]) for k, v in rapport['faits'].items() if k in connus]
    return sum(communs) >= 2 and sum(communs) > len(communs) / 2


def valeur(rapport, etiquettes, debut, fin):
    return next((rapport['faits'][e, debut, fin] for e in etiquettes if (e, debut, fin) in rapport['faits']), None)


def page_de_garde(rapport):
    """(nombre d'actions, date) ; None s'il n'y est pas."""
    return max(((v, fin) for (e, _, fin), v in rapport['faits'].items() if e == GARDE and v > 0), key=lambda x: x[1], default=None)


def periode(rapport):
    """(début, fin) de la dernière période du rapport, la plus courte : le trimestre d'un 10-Q, l'exercice d'un 10-K. None sans aucune."""
    p = {(fin, debut) for (e, debut, fin) in rapport['faits'] if e in MOYEN_DILUE + BPA and debut and ecart(debut, fin) >= 60}
    return max(p)[::-1] if p else None


def date_du_nombre(rapport):
    garde = page_de_garde(rapport)
    return garde[1] if garde else periode(rapport)[1]


def dernier(d, seance):
    """Le numéro du dernier rapport, trimestriel ou annuel, déposé au plus tard le jour de la séance ; None sans. Un rapport d'après peut déjà
    compter une division que le cours ne connaît pas encore : il ne sert que s'il compte ses actions avant la séance, et sans division entre les deux."""
    possibles = [(x['depot'], a) for a, x in d.items() if x['forme'] in PERIODIQUES and x['depot'] <= seance and periode(x) and date_du_nombre(x) <= seance]
    if not possibles:
        return None
    b = max(possibles)[1]
    tard = compte_depose_apres(d, b, seance)
    if tard and facteur(d, b, tard, page_de_garde(d[tard])[0] / (page_de_garde(d[b]) or temoins(d[b]))[0], True) == 1:
        return tard
    return b


def compte_depose_apres(d, b, seance):
    """Le rapport déposé après la séance dont la page de garde compte les actions entre le compte du rapport b et la séance (ESCO : comptées le
    15/11, déposées le 30) ; None sans."""
    tard = [(x['depot'], a) for a, x in d.items() if x['forme'] in PERIODIQUES and x['depot'] > seance and periode(x) and page_de_garde(x)
            and date_du_nombre(d[b]) < page_de_garde(x)[1] <= seance]
    return max(tard)[1] if tard else None


# --- Le nombre d'actions ------------------------------------------------------------------------------------------------

def temoins(rapport):
    """Les nombres d'actions que donne le compte de résultat de la dernière période : (le nombre moyen ou None, résultat ÷ bénéfice par action).
    Sans dilution si possible : la page de garde ne compte pas les actions promises."""
    p = periode(rapport)
    moyen, par_action = valeur(rapport, MOYEN + DILUE, *p), valeur(rapport, BPA, *p)
    if not par_action or abs(par_action) < 0.10:  # au-dessous, l'arrondi au centime fait plus de 5 %
        return moyen, []
    return moyen, [n / par_action for g in NETS if (n := rapport['faits'].get((g, *p))) and n * par_action > 0]


def associes_hors_bourse(rapport):
    """Vrai si une grande part de la société appartient à des associés par des titres que ni la page de garde ni les nombres moyens ne comptent.

    - Les parts de la société de personnes qui détient l'activité, échangeables contre des actions, quand le bilan les isole : un quart
      (Blackstone, 35 %).
    - Sans page de garde, donc à plusieurs catégories d'actions, la part des minoritaires :
      dans le résultat, un cinquième. Elle dit moins que la vraie part, car la société cotée paie seule l'impôt (Perella Weinberg, Fluence) ;
      dans les capitaux, un quart, si le résultat est absent ou trop petit pour parler (i3 Verticals : moins de 1 % des capitaux). Sinon non : des
      rachats d'actions réduisent les capitaux sans rien dire des associés (Expedia) ;
      ou un vingtième du résultat, avec un nombre dilué d'un tiers au-dessus du nombre moyen : les parts échangées y sont comptées (Newmark).
      Sans minoritaires qui comptent, ce tiers vient d'obligations convertibles (EZCORP).
    Un minoritaire d'une filiale peut ainsi vider à tort une capitalisation juste : TDS et Fortress Biotech, le 27/11/2026. C'est accepté.
    Avec une page de garde, des minoritaires dans des filiales ne changent rien au nombre d'actions (AT&T, Freeport, Williams)."""
    p = periode(rapport)
    au_bilan = lambda e: valeur(rapport, [e], None, p[1])
    capitaux, ensemble, parts = au_bilan(CAPITAUX), au_bilan(CAPITAUX_TOTAL), au_bilan(PARTS)
    if parts and parts > 0 and capitaux is not None and parts / (parts + max(capitaux, 0)) > HORS_BOURSE:
        return True
    if page_de_garde(rapport):
        return False
    minoritaires = au_bilan(MINORITAIRES)
    if minoritaires is None and capitaux is not None and ensemble is not None:
        minoritaires = ensemble - capitaux
    if ensemble is None and capitaux is not None:
        ensemble = capitaux + (minoritaires or 0)
    groupe, total = valeur(rapport, [NET_GROUPE], *p), valeur(rapport, [NET_TOTAL], *p)
    connu = groupe is not None and bool(total)
    du_resultat = abs(total - groupe) / abs(total) if connu else 0
    moyen, dilue = valeur(rapport, MOYEN, *p), valeur(rapport, DILUE, *p)
    if du_resultat >= HORS_RESULTAT or du_resultat >= 0.05 and moyen and dilue and dilue / moyen > DILUTION:
        return True
    if connu and not (ensemble is not None and abs(total) < 0.01 * abs(ensemble)):
        return False
    # des capitaux non publiés ne valent pas zéro : Robinhood ne donne que l'ensemble et les minoritaires
    return bool(minoritaires and minoritaires > 0 and ensemble is not None and (ensemble <= 0 or minoritaires / ensemble > HORS_BOURSE))


def garde_confirmee(rapport):
    """Le nombre de la page de garde est-il celui que donne le compte de résultat du même rapport ? None sans page de garde."""
    garde, (moyen, par_action) = page_de_garde(rapport), temoins(rapport)
    return any(egal(garde[0], x, ECART) for x in [moyen or 0] + par_action if x > 0) if garde else None


def nombre(d, numero, seance):
    """(nombre d'actions, date, None), ou (None, date, raison)."""
    if numero is None:
        return None, None, 'aucun rapport trimestriel lisible'
    r = d[numero]
    garde, (_, fin), (moyen, par_action) = page_de_garde(r), periode(r), temoins(r)
    confirme = lambda n: any(egal(n, x, ECART) for x in [moyen or 0] + par_action if x > 0)
    tard = compte_depose_apres(d, numero, seance)
    if tard and not egal(page_de_garde(d[tard])[0], garde[0] if garde else moyen or 0, ECART):
        return None, date_du_nombre(r), 'les deux chemins ne concordent pas'  # une division ou une fusion, que rien ne départage
    if garde:
        n, le = garde
        if ecart(le, seance) > AGE:
            return None, le, 'dernier rapport lisible trop ancien'
        if associes_hors_bourse(r):
            return None, le, 'une part de la société hors des actions cotées'
        return (n, le, None) if garde_confirmee(r) else (None, le, 'les deux chemins ne concordent pas')
    if ecart(fin, seance) > AGE:
        return None, fin, 'dernier rapport lisible trop ancien'
    if associes_hors_bourse(r):
        return None, fin, 'une part de la société hors des actions cotées'
    n = valeur(r, [AU_BILAN], None, fin)
    if n and confirme(n):
        return n, fin, None
    # le nombre moyen et le bénéfice par action viennent du même calcul : si le bilan les dément, rien n'est sûr (4D Molecular)
    if n and moyen:
        return None, fin, 'les deux chemins ne concordent pas'
    if moyen and any(egal(moyen, x, ECART / 2) for x in par_action):
        return moyen, fin, None
    return None, fin, "nombre d'actions par catégorie seulement"


# --- Les divisions d'actions --------------------------------------------------------------------------------------------

def _rapport_de(a, b):
    """Nombre d'actions dans b ÷ dans a, pour les mêmes périodes ; None sans période commune, 0 si elles se contredisent. Les nombres moyens
    d'abord : celui du bilan est parfois repris autrement, avec ou sans les actions rachetées (CRH, ITT)."""
    lus = lambda etiquettes: [b['faits'][k] / v for k, v in a['faits'].items() if k[0] in etiquettes and v > 0 and b['faits'].get(k, 0) > 0]
    communs = lus(MOYEN_DILUE) or lus([AU_BILAN])
    communs = [x for x in communs if not any(egal(x, k, 0.02) for k in (1e3, 1e6, 1e-3, 1e-6))]  # des milliers pris pour des unités
    if not communs:
        return None
    m = median(communs)
    return m if all(egal(x, m, 0.015) for x in communs) else 0


def simple(k):
    """25, 1/2, 3/2, 21/20 : le rapport d'une division, d'un regroupement ou d'une distribution d'actions ; None sinon."""
    if not k or egal(k, 1, 0.02):  # une petite distribution d'actions (Southern Copper, 1,8 % en un an) ne change pas le PER
        return 1 if k else None
    grand = k if k > 1 else 1 / k
    f = Fraction(grand).limit_denominator(20 if grand < 1.3 else 4)
    if f.denominator > 1 and not egal(grand, float(f), 0.002):
        return None  # 1,087 : des actions reprises autrement au bilan, pas une division
    return (float(f) if k > 1 else 1 / float(f)) if egal(grand, float(f), 0.01) else None


def facteur(d, a, b, croissance=None, sans_saut=False):
    """Par combien les actions ont été multipliées entre le rapport annuel a et le rapport b (25 : une action en est devenue 25 ; 0,5 : un
    regroupement de deux en une). None si rien ne le prouve, ou si les preuves se contredisent.

    1. Le dernier rapport trimestriel d'avant a, dont b republie le trimestre : sans changement, il n'y a pas eu de division.
    2. Les périodes que a et b publient tous les deux ; à défaut, par un rapport d'entre les deux, qui en partage avec l'un et avec l'autre.
    3. Si seul le premier parle d'une division, elle peut être d'avant ou d'après a : `croissance` (le nombre d'actions de b ÷ celui de a) et
       `sans_saut` (le cours n'a pas sauté entre les deux) tranchent. De même quand aucun des deux ne parle."""
    if a == b:
        return 1
    avant = [(x['depot'], r) for n, x in d.items() if n != a and x['depot'] <= d[a]['depot'] and (r := _rapport_de(x, d[b])) is not None]
    total, direct = simple(max(avant)[1]) if avant else None, _rapport_de(d[a], d[b])
    if total == 1:
        return 1
    if direct is None:
        entre = {simple(x * y) for c in d.values() if d[a]['depot'] <= c['depot'] <= d[b]['depot'] and (x := _rapport_de(d[a], c)) and (y := _rapport_de(c, d[b]))}
        direct = entre.pop() if len(entre) == 1 else None
    if direct is not None:
        direct = simple(direct)
        return direct if direct == 1 or not avant or direct == total else None
    if avant and total is None or not croissance:
        return None
    proche = lambda x: 0.8 <= x <= 1.25
    if total and proche(croissance / total) and not proche(croissance):
        return total
    return 1 if sans_saut and proche(croissance) and not (total and proche(croissance / total)) else None


def nombre_annuel(rapport, fin):
    """Le nombre moyen dilué d'actions de l'exercice, dans ce rapport ; None s'il n'y est pas."""
    return next((v for e in MOYEN_DILUE for (e2, debut, f), v in rapport['faits'].items()
                 if e2 == e and debut and 350 <= ecart(debut, f) <= 380 and abs(ecart(f, fin)) <= 10 and v > 0), None)


# --- Le bénéfice par action ---------------------------------------------------------------------------------------------

def bpa(d, fin):
    """(bénéfice dilué par action de l'exercice clos le `fin`, numéro du dernier rapport annuel qui le donne) ; (None, None) sinon."""
    possibles = []
    for a, x in d.items():
        for (e, debut, f), v in x['faits'].items():
            if x['forme'] in FORMES and e in BPA_DILUE and debut and 350 <= ecart(debut, f) <= 380 and abs(ecart(f, fin)) <= 10:
                possibles.append((x['depot'], -BPA_DILUE.index(e), a, v))
    return max(possibles)[:1:-1] if possibles else (None, None)


def bpa_confirme(rapport, par_action, net, fin):
    """Le bénéfice par action redonne-t-il le résultat net de l'exercice, avec le nombre moyen d'actions du même rapport ? À 15 % près, à cause
    des dividendes des actions de préférence ; celui des seules activités poursuivies, à 3 % près : sinon il en manque une partie."""
    part = 0.03 if not any(e in BPA_DILUE[:2] and v == par_action for (e, _, _), v in rapport['faits'].items()) else 0.15
    cles = [(debut, f) for (e, debut, f) in rapport['faits'] if e in MOYEN_DILUE and debut and 350 <= ecart(debut, f) <= 380 and abs(ecart(f, fin)) <= 10]
    for debut, f in cles:
        nets = [net] + [x for e in NETS[:2] if (x := rapport['faits'].get((e, debut, f)))]
        for e in MOYEN_DILUE:
            n = rapport['faits'].get((e, debut, f))
            if n and n > 0 and any(abs(x / (n * k) - par_action) <= max(part * abs(par_action), 0.006) for x in nets for k in (1, 1e3, 1e6)):
                return True
    return False


def perimetre_change(d, a, b):
    """Vrai si le rapport b republie les ventes d'une période passée avec plus de 15 % d'écart avec ce qu'on lisait jusqu'au rapport a : une
    grande activité vendue ou séparée depuis. Le bénéfice de l'exercice n'est alors plus celui de la société cotée."""
    ecarts = []
    for (e, debut, fin), v in d[b]['faits'].items():
        if e in VENTES and debut and v > 0:
            avant = [(x['depot'], x['faits'][e, debut, fin]) for x in d.values() if x['depot'] <= d[a]['depot'] and x['faits'].get((e, debut, fin), 0) > 0]
            if avant:
                ecarts.append(v / max(avant)[1])
    return bool(ecarts) and not 0.85 <= median(ecarts) <= 1.18
