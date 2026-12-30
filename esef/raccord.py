"""Les rapports successifs d'une société européenne, vérifiés l'un par l'autre (28/12/2026).

Chaque rapport annuel redonne les chiffres de l'exercice d'avant : le même exercice est donc publié deux fois, dans deux rapports. Quand les deux ne
disent pas la même chose, l'un des deux est faux, et on sait souvent lequel :
- tout un rapport à la mauvaise échelle, mille ou un million de fois trop petit (Ageas 2022, Moury Construct jusqu'en 2023) : il est remis à la bonne ;
- une seule grandeur sans rapport avec les autres années (Brunello Cucinelli 2025 : 0,2 million d'euros de chiffre d'affaires) : elle est écartée ;
- un nombre d'actions en milliers ou en millions (Capgemini, Renault) : le bénéfice par action donne le bon ;
- un bénéfice par action en centimes (Thungela) : le nombre d'actions publié est le bon.
Les bilans des semestres, déposés à part, disent aussi quand un rapport annuel s'est trompé d'échelle (Newcap, Netcompany). Le reste, que rien ne départage dans
les rapports, est jugé à la main dans echelles-jugees.tsv.

Une société qui change de monnaie (Tomra, de la couronne à l'euro) ne garde que ses rapports dans la dernière : l'exercice d'avant y est redonné converti."""
import csv, os
from collections import Counter
from datetime import date
from statistics import median

JUGEES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'echelles-jugees.tsv')
ECHELLES = (1e3, 1e6, 1e9)
SANS_UNITE = {'bpa', 'actions', 'actions_estime', 'dette'}  # « dette » est lue ligne à ligne : elle suit l'échelle à part
MINIMUM = 3  # grandeurs communes, au moins, pour juger une échelle
FAUX = 50  # un rapport entre deux publications du même chiffre, au-delà duquel l'une est fausse (un retraitement ne va pas jusque-là)


def nombre(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x != 0


def rapports(avant, apres):
    """{grandeur: chiffre de l'exercice d'avant selon le nouveau rapport ÷ selon l'ancien}."""
    return {k: apres[k] / x for k, x in avant.items() if k not in SANS_UNITE and nombre(x) and nombre(apres.get(k)) and apres[k] / x > 0}


def echelle(avant, apres):
    """Le facteur entre deux rapports sur leur exercice commun : 1e3, 1e6… (le nouveau est plus grand), 1e-3… (plus petit), 1 sinon."""
    r = list(rapports(avant, apres).values())
    for f in (*ECHELLES, *(1 / e for e in ECHELLES)):
        proches = sum(1 for x in r if 0.8 <= x / f <= 1.25)
        if proches >= MINIMUM and proches >= 0.8 * len(r):
            return f
    return 1


def multiplier(g, f):
    res = {k: x * f if nombre(x) and k not in SANS_UNITE else x for k, x in g.items()}
    if g.get('dette'):
        res['dette'] = {k: x * f if nombre(x) else x for k, x in g['dette'].items()}
    return res


def actions_du_benefice(g):
    """Le nombre moyen d'actions d'après le compte de résultat : bénéfice revenant aux actionnaires ÷ bénéfice par action. None s'il ne se calcule pas ; un
    bénéfice par action de moins de 5 centimes rendrait l'arrondi trop grossier."""
    if not g.get('bpa') or not g.get('net_parent') or abs(g['bpa']) < 0.05:
        return None
    n = g['net_parent'] / g['bpa']
    return n if 1e5 <= n <= 1e11 else None


PRECISION = 0.02  # au-delà, l'arrondi du bénéfice par action publié laisse le nombre trop incertain


def precis(par_action, decimales):
    """L'arrondi du bénéfice par action, d'après son écriture dans le rapport, laisse le nombre juste à 2 % près. Précision inconnue : non."""
    return bool(par_action) and decimales is not None and 0.5 * 10 ** -decimales / abs(par_action) <= PRECISION


def actions_prouvees(g, imprecis=False):
    """(nombre, bénéfice par action qui le prouve, déduit ?) pour un exercice d'un rapport, ou None. Un nombre balisé, s'il a résisté aux
    contrôles ; sinon bénéfice revenant aux actionnaires ÷ bénéfice par action. Sans ligne « part du groupe », le bénéfice total la vaut quand le
    rapport, lu en entier, ne montre aucun minoritaire ; avec des minoritaires, le total moins leur bénéfice quand il est écrit. imprecis : sans exiger
    un bénéfice par action précis (le nombre doit alors être confirmé ailleurs)."""
    b = g.get('_bpa')
    if b is None:
        return None
    # la règle de la base : dilué d'abord, de base sinon. Un dilué et un de base sans rapport entre eux : l'un des deux est faux, on ne choisit pas.
    dilue, base = b.get('dilue'), b.get('base')
    ordre = ('dilue', 'les_deux', 'base') + (('dilue_poursuivies', 'base_poursuivies') if b.get('sans_abandon') else ())
    cle = next((k for k in ordre if b.get(k)), None)
    par_action = b.get(cle)
    if dilue and base and not 0.67 <= dilue / base <= 1.5:
        par_action = None
    if g.get('actions') and not g.get('actions_estime'):
        return g['actions'], par_action, False
    # la part des seuls actionnaires ordinaires quand elle est balisée ; sinon, avec d'autres porteurs de capitaux propres (perpétuels,
    # hybrides, préférence), ni la part du groupe ni le total ne se divisent par le bénéfice par action
    part = b.get('ordinaire_dilue' if cle.startswith('dilue') else 'ordinaire', b.get('ordinaire')) if cle else None
    num = None if b.get('hybrides') else g.get('net_parent')
    if part is not None and g.get('net') is not None:
        num = g['net'] * part
    elif b.get('hybrides'):
        return None
    elif num is None and b.get('sans_minoritaires'):
        num = g.get('net')
    elif num is None and b.get('part_du_total') and g.get('net') is not None:
        num = g['net'] * b['part_du_total']
    if num is None or par_action is None or not (imprecis and num / par_action > 0 or precis(par_action, b.get('decimales', {}).get(cle))):
        return None
    n = num / par_action
    return (n, par_action, True) if 1e5 <= n <= 1e11 else None


def corriger_balise(g, b, echelle_jugee=False):
    """Un nombre moyen balisé que le rapport lui-même dément : dilué et de base sans rapport (Moberg 2023 : celui qui redonne le bénéfice par action),
    échelle impossible (Novatek : 3 001,5 pour 3 001,5 millions), ou moins de 100 000 actions qui ne redonnent pas le bénéfice par action."""
    cle = next((k for k in ('dilue', 'les_deux', 'base') if b.get(k)), None)
    par_action, net = b.get(cle), g.get('net_parent', g.get('net'))
    calcule = net / par_action if par_action and net and net / par_action > 0 else None
    sur = calcule and precis(par_action, b.get('decimales', {}).get(cle))
    dilue, base = b.get('moy_dilue'), b.get('moy_base')
    if dilue and base and not 1 / 1.5 <= dilue / base <= 1.5:
        bons = [x for x in (g['actions'], g['actions'] * base / dilue) if sur and abs(x / calcule - 1) <= 0.02]
        if bons:
            g['actions'] = bons[0]
        else:
            del g['actions']
            g['_bpa'] = dict(b, actions_douteuses=True)  # le comparatif ne la remplit pas non plus (InQuik 2024)
        return
    if echelle_jugee or 1e5 <= g['actions'] <= 5e10:  # une échelle jugée à la main s'applique ensuite : pas deux fois (APR.OL)
        return
    for k in (1e3, 1e6, 1e-3, 1e-6):
        if sur and 0.95 <= calcule / (g['actions'] * k) <= 1.05:
            g['actions'] *= k
            return
    if g['actions'] < 1e5 and calcule and not 0.67 <= g['actions'] / calcule <= 1.5:
        del g['actions']


def corriger_actions(g, echelle_jugee=False, suivant=None):
    """Le nombre d'actions d'un exercice, déduit du bénéfice par action et déjà lu, quand le rapport montre d'autres porteurs de capitaux propres. Il
    reste, sauf témoin qui le dément : la part des actionnaires ordinaires balisée (le nombre est recalculé sur elle), ou, si ces instruments sont
    nommés, un nombre moyen balisé ou le comparatif du rapport suivant, à plus de 2 %. Sans témoin, on ne le vide pas : l'appli divise « net » par ce
    nombre, et « net » comprend les coupons, le PER reste donc celui du bénéfice par action publié. suivant : le même exercice selon le rapport
    suivant. Modifie g sur place."""
    b = g.get('_bpa')
    if not b or not g.get('actions'):
        return
    dilue, base = b.get('dilue'), b.get('base')
    if not g.get('actions_estime'):
        corriger_balise(g, b, echelle_jugee)
        return
    cle = next((k for k in ('dilue', 'les_deux', 'base') if b.get(k)), None)
    if dilue and base and dilue * base < 0:
        # l'un des deux est faux (Cellnex 2024 : -0,05 de base et +0,12 dilué). Le bénéfice de base reste cru quand son signe est celui du résultat et qu'il
        # est précis à 2 % près (IGD : une perte dont le dilué est écrit en positif ; Havila 2022 : -4,74 de base pour une perte, +0,36 dilué)
        net = g.get('net_parent', g.get('net'))
        if not (net and net / base > 0 and precis(base, b.get('decimales', {}).get('base'))
                and abs(net / base / g['actions'] - 1) <= PRECISION):
            del g['actions'], g['actions_estime']
            return
        cle = 'base'
    cote = 'ordinaire_dilue' if cle == 'dilue' else 'ordinaire'
    part = b.get(cote, b.get('ordinaire'))
    net = g.get('net_parent', g.get('net'))
    if part is not None and net is not None and g.get('net') is not None:
        num = g['net'] * part
        if abs(num / net - 1) <= 0.005:
            return
        if precis(b.get(cle), b.get('decimales', {}).get(cle)) and 1e5 <= num / b[cle] <= 1e11:
            g['actions'] = num / b[cle]
        elif abs(num / net - 1) > 0.02:
            del g['actions'], g['actions_estime']
        return
    if not b.get('hybrides_nommes') or not net:
        return
    # le premier témoin qui parle : le nombre moyen balisé du rapport ; puis le rapport suivant : part ordinaire, nombre moyen balisé, ou le nombre
    # que lui-même prouve (il ne montre alors aucun de ces instruments)
    for x in (g, suivant or {}):
        bx = x.get('_bpa', {})
        part_x = bx.get(cote, bx.get('ordinaire'))
        t = None
        if x is not g and part_x is not None and x.get('net') is not None:
            t = g['actions'] * x['net'] * part_x / net
        if t is None:
            moyen = bx.get('moy_dilue' if cle == 'dilue' else 'moy_base') or bx.get('moy_base')
            # souvent balisé en milliers ou en millions sans échelle (Trianon : 159 037,4)
            t = next((moyen * k for k in (1, 1e3, 1e6) if moyen and 1 / 1.5 <= moyen * k / g['actions'] <= 1.5), None)
        if t is None and x is not g and (prouve := actions_prouvees(x)):
            t = prouve[0]
        if t and 1 / 1.5 <= t / g['actions'] <= 1.5:  # au-delà : une division d'actions ou une échelle, pas un témoin
            if abs(t / g['actions'] - 1) > 0.02:
                g['actions'] = t
            return


def en_centimes(g):
    """Le bénéfice par action est en centimes : cent fois celui que donne le nombre d'actions publié."""
    publie, calcule = g.get('actions') if not g.get('actions_estime') else None, actions_du_benefice(g)
    return bool(publie and calcule and 90 <= publie / calcule <= 110)


def echelle_des_bilans(lus, bilans):
    """Un rapport annuel dont le total du bilan est mille ou un million de fois celui d'au moins deux autres bilans voisins (semestres compris), sans qu'aucun
    ne lui ressemble : {fin: facteur à appliquer}. Un seul voisin ne suffit pas : il pourrait être le faux."""
    jour, res = date.fromisoformat, {}
    for fin, g in lus:
        a = g['N'].get('actif_total')
        if not nombre(a) or a < 0:
            continue
        r = [a / x for f, x in bilans if f != fin and nombre(x) and x > 0 and abs((jour(f) - jour(fin)).days) <= 400]
        if any(1 / 4 <= x <= 4 for x in r):
            continue
        for e in (*ECHELLES, *(1 / e for e in ECHELLES)):
            if sum(1 for x in r if 1 / 4 <= x / e <= 4) >= 2:
                res[fin] = 1 / e
    return res


def memes_chiffres(avant, apres):
    """Deux rapports donnent les mêmes chiffres de leur exercice commun, au millième (la moitié au moins : des retraitements changent les autres)."""
    r = list(rapports(avant, apres).values())
    return len(r) >= MINIMUM and sum(1 for x in r if 0.999 <= x <= 1.001) >= 0.5 * len(r)


def tous_multiplies(avant, apres):
    """Tous les chiffres de l'exercice commun multipliés par un même nombre, loin de 1 et qui n'est pas une échelle : une autre monnaie."""
    r = rapports(avant, apres).values()
    if len(r) < MINIMUM or echelle(avant, apres) != 1:
        return False
    m = median(r)
    return not 0.8 <= m <= 1.25 and sum(1 for x in r if 0.9 <= x / m <= 1.1) >= 0.8 * len(r)


def derniere_monnaie(lus, monnaies):
    """(les rapports dans la monnaie du dernier, cette monnaie). monnaies : {fin: ce que le rapport écrit}. Une étiquette fausse ne coupe pas : les mêmes chiffres sont dans la
    même monnaie (Manner, « FJD » une année) ; et des chiffres tous multipliés par 11 n'y sont pas, quoi qu'il soit écrit (Essity)."""
    debut = 0
    for i in range(1, len(lus)):
        communs = (lus[i - 1][1]['N'], lus[i][1]['N-1']) if int(lus[i][0][:4]) - int(lus[i - 1][0][:4]) == 1 else ({}, {})
        a, b = monnaies.get(lus[i - 1][0]), monnaies.get(lus[i][0])
        if tous_multiplies(*communs) or a and b and a != b and not memes_chiffres(*communs):
            debut = i
    gardes = lus[debut:]
    ecrites = Counter(m for fin, _ in gardes if (m := monnaies.get(fin)))
    if not ecrites:
        return gardes, None
    plus = max(ecrites.values())
    return gardes, next(monnaies[fin] for fin, _ in reversed(gardes) if ecrites.get(monnaies.get(fin)) == plus)


def meme_benefice_par_action(avant, apres):
    """Le même exercice, avec le même bénéfice par action mais deux bénéfices sans rapport (Vopak 2021 : 29 millions dans un rapport, 214 dans le suivant) : un des deux
    est celui des minoritaires."""
    a, b, x, y = avant.get('bpa'), apres.get('bpa'), avant.get('net_parent'), apres.get('net_parent')
    return bool(a and b and nombre(x) and nombre(y) and x / y > 0 and 0.98 <= a / b <= 1.02 and not 1 / 1.5 <= x / y <= 1.5)


def lire_jugees(chemin=JUGEES):
    """{lei: [(exercice ou « * », « tout », « actions », « monnaie » ou « valeur:<grandeur> », facteur ; 0 : à écarter ; pour une monnaie, son code ;
    pour une valeur, le montant exact lu dans le rapport, en unités)]}"""
    res = {}
    if os.path.exists(chemin):
        with open(chemin, encoding='utf-8') as f:
            for x in csv.DictReader((l for l in f if not l.startswith('#')), delimiter='\t'):
                res.setdefault(x['lei'], []).append((x['exercice'], x['quoi'], x['facteur'] if x['quoi'] == 'monnaie' else float(x['facteur'])))
    return res


def imprecis_apres_correction(g):
    """Un exercice dont l'échelle du bénéfice par action a été corrigée et dont ce bénéfice ne donne plus le nombre à 2 % près."""
    b = g.get('_bpa', {})
    cle = next((k for k in CLES_BPA if b.get(k)), None)
    return bool(b.get('recale') and cle and not precis(b[cle], b.get('decimales', {}).get(cle)))


def accorder_actions(exercices):
    """Le nombre d'actions de chaque exercice, publié ou calculé : celui qui s'accorde, à un facteur vingt près, avec la majorité des autres. Un nombre
    publié en milliers (Renault) ou multiplié par un million (Capgemini) est ainsi remplacé, et un bénéfice par action en centimes (Autoliv) ne trompe pas.
    Un nombre publié que le bénéfice par action confirme est gardé même loin des autres années : les actions ont été regroupées ou divisées. Sans majorité, ou sans autre chiffre, le nombre est écarté."""
    centimes = {id(g) for g in exercices if en_centimes(g)}
    grossiers = {id(g) for g in exercices if imprecis_apres_correction(g)}
    vus = [(x, 3 if id(g) in centimes else 1) for g in exercices if nombre(x := g.get('actions')) and x > 0 and not g.get('actions_estime')]
    vus += [(x, 2) for g in exercices if id(g) not in centimes | grossiers and (x := actions_du_benefice(g))]  # calculé sur deux chiffres du compte de résultat : il compte double
    if not vus:
        return
    proche = lambda a, b: 1 / 20 <= a / b <= 20
    poids = {a: sum(p for b, p in vus if proche(a, b)) for a, _ in vus}
    repere = max(poids, key=poids.get)
    sur = poids[repere] > 0.5 * sum(p for _, p in vus)
    for g in exercices:
        publie, calcule = g.get('actions') if not g.get('actions_estime') else None, None if id(g) in centimes | grossiers else actions_du_benefice(g)
        g.pop('actions', None)
        g.pop('actions_estime', None)
        if publie and (sur and proche(publie, repere) or calcule and 0.9 <= publie / calcule <= 1.1):  # publié et calculé d'accord : un regroupement d'actions
            g['actions'] = publie
        elif sur and calcule and proche(calcule, repere):
            g['actions'], g['actions_estime'] = calcule, 1


def isolees(annees):
    """annees : {année: (nombre d'actions, calculé sur un bénéfice par action de moins de dix centimes)}. Celles dont un tel nombre ne ressemble à celui d'aucune autre année
    (Telefónica 2024 : 817 millions, tirés d'une perte de 0,06 € par action ; les autres années en disent plus de 5 000). Un bénéfice plus grand est cru : les actions ont pu être divisées."""
    if len(annees) < 2:
        return set()
    return {a for a, (n, calcule) in annees.items() if calcule and not any(1 / 2 <= n / m <= 2 for b, (m, _) in annees.items() if b != a)}


def remettre_a_l_echelle(lus, bilans=(), jugees=()):
    """Les rapports faux en entier, d'après un jugement ou les autres bilans : écartés, ou remis à la bonne échelle. Avant tout le reste : un rapport dix fois trop grand
    passerait pour une autre monnaie. (la liste, ce qui a été corrigé)"""
    dit, ecartes = [], {j for j, quoi, f in jugees if quoi == 'tout' and not f}
    dit += [f'{fin} : rapport écarté par un jugement' for fin, _ in lus if fin in ecartes]
    lus = [x for x in lus if x[0] not in ecartes]
    facteurs = {**echelle_des_bilans(lus, bilans), **{fin: f for j, quoi, f in jugees if quoi == 'tout' for fin, _ in lus if j in (fin, '*')}}
    for i, (fin, g) in enumerate(lus):
        if f := facteurs.get(fin):
            lus[i] = (fin, {k: multiplier(x, f) for k, x in g.items()})
            dit.append(f'{fin} : rapport à la mauvaise échelle d\'après les autres bilans ou un jugement, × {f:g}')
    return lus, dit


CLES_BPA = ('base', 'dilue', 'les_deux', 'dilue_poursuivies', 'base_poursuivies')


def corriger_centimes(lus):
    """Des centimes écrits pour des unités (XP Power, Travis Perkins : -102 pence balisés -102 livres) : prouvés quand deux rapports voisins donnent, pour
    le même exercice et le même bénéfice, deux bénéfices par action dans un rapport de cent. Le plus petit est le bon ; tous les bénéfices par action
    du rapport fautif, et de ceux qui s'accordent avec lui, sont divisés par cent. Modifie les grandeurs sur place."""
    lire = lambda g: next((v for v in [g.get('bpa'), *(g.get('_bpa', {}).get(k) for k in CLES_BPA)] if v), None)
    unites, suites = [1.0] * len(lus), [[0]] if lus else []
    for i in range(1, len(lus)):
        if int(lus[i][0][:4]) - int(lus[i - 1][0][:4]) != 1:
            suites.append([i])
            continue
        suites[-1].append(i)
        unites[i] = unites[i - 1]
        avant, apres = lus[i - 1][1]['N'], lus[i][1]['N-1']
        ba, bb = avant.get('_bpa', {}), apres.get('_bpa', {})
        cle = next((k for k in CLES_BPA if ba.get(k) and bb.get(k)), None)
        a, b = (ba[cle], bb[cle]) if cle else (avant.get('bpa'), apres.get('bpa'))
        x, y = avant.get('net_parent', avant.get('net')), apres.get('net_parent', apres.get('net'))
        if not (a and b and x and y) or not 0.8 <= x / y <= 1.25:
            continue
        r = abs(a / b)  # Lsl 2024, en pence, écrit la perte de 2023 en positif : seule la taille compte
        na, nb = avant.get('actions') if not avant.get('actions_estime') else None, apres.get('actions') if not apres.get('actions_estime') else None
        if na and nb and not 0.5 <= na / nb <= 2:
            continue  # les nombres balisés changent aussi : un regroupement, pas une unité
        if 90 <= r <= 111 or 0.009 <= r <= 0.0111:
            # en livres seulement (des pence) : ailleurs un rapport de cent peut être un regroupement de cent actions en une (XXL.OL). Et l'erreur va aussi
            # dans l'autre sens (Randstad 2021 : 0,0413 pour 4,13) : le plus grand n'est pris pour des pence que s'il dépasse 5 et donne moins de
            # 5 millions d'actions, là où le plus petit en donne davantage ; sinon rien n'est touché
            grand, petit = sorted((abs(a), abs(b)), reverse=True)
            if (ba or bb).get('devise') == 'GBP' and grand >= 5 and abs(x) / grand < 5e6 <= abs(x) / petit:
                unites[i] *= 100 if r > 1 else 0.01
    dit = []
    for suite in suites:
        juste = max(unites[i] for i in suite)
        for i in suite:
            f = unites[i] / juste
            if f > 0.5:
                continue
            for g in lus[i][1].values():
                multiplier_bpa(g, 0.01)
            dit.append(f'{lus[i][0]} : bénéfice par action en centimes, divisé par cent')
    return dit


def multiplier_bpa(g, f):
    """Les bénéfices par action d'un exercice multipliés par f (100 ou 0,01), et le nombre qui s'en déduit refait, s'il reste précis à 2 % près
    (Elkem 2023 : 0,11 après correction, soit 4,5 %). Modifie g sur place."""
    if g.get('bpa'):
        g['bpa'] *= f
    b = g.get('_bpa')
    if b:
        g['_bpa'] = dict(b, decimales=dict(b.get('decimales', {})), recale=True)
        for k in CLES_BPA:
            if g['_bpa'].get(k):
                g['_bpa'][k] *= f
                if g['_bpa']['decimales'].get(k) is not None:
                    g['_bpa']['decimales'][k] += 2 if f < 1 else -2
    if g.get('actions_estime'):
        del g['actions'], g['actions_estime']
        b = g.get('_bpa', {})
        cle = next((k for k in CLES_BPA if b.get(k)), None)
        if (n := actions_du_benefice(g)) and (cle is None or precis(b[cle], b.get('decimales', {}).get(cle))):
            g['actions'], g['actions_estime'] = n, 1


def corriger_echelle_bpa(lus):
    """Deux échelles de bénéfice par action que le rapprochement de cent ne voit pas. Des pence partout (Games Workshop : 409,7 « livres » par action et
    330 000 actions) : en livres, à partir de 100 par action avec moins d'un million d'actions. Et un bénéfice par action cent fois trop petit (Elkem :
    0,0744 pour 7,44), prouvé quand le nombre qu'il donne dépasse 50 milliards et vaut cent fois celui qu'un rapport plus récent prouve. Modifie les
    grandeurs sur place ; rend ce qui a été fait."""
    dit = []
    for i, (fin, g) in enumerate(lus):
        for x in g.values():
            b = x.get('_bpa', {})
            par_action = next((b[k] for k in CLES_BPA if b.get(k)), x.get('bpa'))
            net = x.get('net_parent', x.get('net'))
            if not par_action or not net:
                continue
            if b.get('devise') == 'GBP' and abs(par_action) >= 100 and abs(net / par_action) < 1e6:
                multiplier_bpa(x, 0.01)
                dit.append(f'{fin} : bénéfice par action en pence, divisé par cent')
            elif net / par_action > 5e10 and any(
                    (p := actions_prouvees(y)) and 90 <= net / par_action / p[0] <= 111 for _, h in lus[i + 1:] for y in h.values()):
                multiplier_bpa(x, 100)
                dit.append(f'{fin} : bénéfice par action cent fois trop petit, multiplié par cent')
    return dit


def poser_valeurs(lus, jugees):
    """Une valeur lue à la main dans le rapport (« valeur:actions », « valeur:brut »…) prend la place de ce qui est balisé, sur l'exercice visé, qu'il
    vienne de son rapport ou de la redite du rapport suivant ; 0 : la case reste vide, ce que le rapport balise à cet endroit n'est pas la grandeur."""
    for j, quoi, f in jugees:
        if not quoi.startswith('valeur:'):
            continue
        grandeur = quoi[len('valeur:'):]
        for fin, g in lus:
            for k, x in g.items():
                if x and int(fin[:4]) - (k == 'N-1') == int(j[:4]):
                    for cle in (grandeur, 'actions_estime') if grandeur == 'actions' else (grandeur,):
                        x.pop(cle, None)
                    if f:
                        x[grandeur] = f


def mettre_a_l_echelle_des_valeurs(lus, jugees):
    """Le déposant dont des nombres d'actions ont été lus à la main balise souvent encore les suivants en milliers (nombre publié, ou bénéfice par action
    en millièmes) : ce qui est à un facteur mille de ces nombres lus, et à moins de trois fois près une fois remis, l'est. Un rapport juste n'est pas touché."""
    lues = [f for _, quoi, f in jugees if quoi == 'valeur:actions' and f]
    if not lues:
        return
    repere = median(lues)
    facteur = lambda n: next((e for e in (1e3, 1e-3) if n and 1 / 3 <= n * e / repere <= 3), None)
    for _, g in lus:
        for x in g.values():
            if f := facteur(actions_du_benefice(x)):
                x['bpa'] /= f
            if f := facteur(x.get('actions')):
                x['actions'] *= f


def raccorder(lus, jugees=()):
    """lus : [(fin, {'N': grandeurs, 'N-1': grandeurs})] du plus ancien au plus récent. jugees : ce que lire_jugees donne
    pour cette société (les nombres d'actions). La même liste, vérifiée ; et ce qui a été corrigé, en clair."""
    lus, dit = [(fin, {k: dict(x) for k, x in g.items()}) for fin, g in lus], []
    voisins = [i for i in range(1, len(lus)) if int(lus[i][0][:4]) - int(lus[i - 1][0][:4]) == 1]
    facteurs = [1.0] * len(lus)
    for i in voisins:  # l'échelle de chaque rapport, par rapport au premier ; une erreur d'échelle oublie presque toujours des zéros
        facteurs[i] = facteurs[i - 1] * echelle(lus[i - 1][1]['N'], lus[i][1]['N-1'])
    debut = 0
    for i in range(1, len(lus) + 1):
        if i == len(lus) or i not in voisins:
            haut = max(facteurs[debut:i])
            grands = sum(1 for f in facteurs[debut:i] if haut / f <= 1.5)
            if grands <= i - debut - grands:  # les plus grands ont raison s'ils sont les plus nombreux : une erreur isolée peut aussi ajouter des zéros (Newcap)
                return [], dit + [f'{i - debut - grands} rapports sur {i - debut} à une échelle plus petite que les autres : rien ne dit qui a raison']
            for j in range(debut, i):
                if haut / facteurs[j] > 1.5:
                    f = haut / facteurs[j]
                    lus[j] = (lus[j][0], {k: multiplier(x, f) for k, x in lus[j][1].items()})
                    dit.append(f'{lus[j][0]} : rapport à la mauvaise échelle, × {f:.0f}')
            debut = i
    for i in voisins:
        avant, apres = lus[i - 1][1], lus[i][1]
        r = rapports(avant['N'], apres['N-1'])
        if sum(1 for x in r.values() if 0.8 <= x <= 1.25) < MINIMUM:
            continue
        for k in [k for k, x in r.items() if not 1 / FAUX <= x <= FAUX]:
            stable = nombre(avant['N-1'].get(k)) and 1 / FAUX <= avant['N'][k] / avant['N-1'][k] <= FAUX
            faux, fin = (apres, lus[i][0]) if stable else (avant, lus[i - 1][0])
            for x in faux.values():
                x.pop(k, None)
            dit.append(f'{fin} : « {k} » démenti par le rapport voisin, écarté')
    for i in voisins:
        a, b = lus[i - 1][1]['N'], lus[i][1]['N-1']
        if meme_benefice_par_action(a, b):
            autres = [n for j, (_, g) in enumerate(lus) for x in g.values() if x is not a and x is not b and (n := actions_du_benefice(x) or x.get('actions'))]
            if autres:
                bon = median(autres)
                pres = lambda x: 0.8 <= (actions_du_benefice(x) or 0) / bon <= 1.25
                if pres(a) != pres(b):
                    faux, juste, fin = (b, a, lus[i][0]) if pres(a) else (a, b, lus[i - 1][0])
                    for k in ('net', 'net_parent', 'actions', 'actions_estime'):
                        faux.pop(k, None)
                        if k in juste:
                            faux[k] = juste[k]
                    dit.append(f'{fin} : bénéfice démenti par le bénéfice par action, repris du rapport voisin')
    dit += corriger_centimes(lus)
    dit += corriger_echelle_bpa(lus)
    # avant d'accorder les nombres d'actions : sinon les années que le jugement corrige y font la majorité, et un rapport nouveau et juste est vidé
    mettre_a_l_echelle_des_valeurs(lus, jugees)
    poser_valeurs(lus, jugees)
    accorder_actions([x for _, g in lus for x in g.values()])
    par_an = {}
    for fin, g in lus:
        for k, x in g.items():
            if x.get('actions') and (k == 'N' or int(fin[:4]) - 1 not in par_an):
                par_an[int(fin[:4]) - (k == 'N-1')] = (x['actions'], bool(x.get('actions_estime')) and abs(x.get('bpa') or 1) < 0.1)
    for an in isolees(par_an):
        for fin, g in lus:
            for k, x in g.items():
                if int(fin[:4]) - (k == 'N-1') == an and x.get('actions_estime'):
                    x.pop('actions', None)
                    x.pop('actions_estime', None)
    redites = {int(fin[:4]) - 1: g['N-1'] for fin, g in lus}
    for fin, g in lus:
        for k, x in g.items():
            corriger_actions(x, any(quoi == 'actions' for _, quoi, _ in jugees), redites.get(int(fin[:4])) if k == 'N' else None)
    for j, quoi, f in jugees:
        for fin, g in lus:
            if quoi == 'actions' and j in (fin, '*'):
                for x in g.values():
                    if x.get('actions'):
                        x['actions'] *= f
                    if not x.get('actions'):
                        x.pop('actions', None)
                        x.pop('actions_estime', None)
    poser_valeurs(lus, jugees)  # et après tout le reste : la valeur lue reste exacte
    return lus, dit
