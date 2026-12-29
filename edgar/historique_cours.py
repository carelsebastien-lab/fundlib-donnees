"""Le passé du cours d'une action américaine, lu dans les fichiers « Fails-to-Deliver » de la SEC (prix_sec.py dit ce qu'ils contiennent), 29/12/2026.

Trois questions, chacune tranchée sur une preuve ; sans preuve, la série commence plus tard :
1. Quel titre ? Le numéro (CUSIP) d'aujourd'hui, puis celui d'avant quand la société l'a changé : même symbole ou ancien nom déclaré à la SEC, sans trou
   entre les deux. Un symbole repris par une autre société s'arrête à elle.
2. Une division d'actions ? Les rapports de la société la disent : ils republient les nombres d'actions passés à la nouvelle échelle (nombre_actions).
   Les cours d'avant sont alors divisés d'autant. Un saut que les rapports démentent est un vrai mouvement : il reste.
3. Ni l'un ni l'autre (avant 2009, la SEC n'a pas ces rapports sous une forme lisible) ? Un cours calme qui saute d'un rapport rond (2 pour 1) est une
   division ; un saut loin de tout rapport rond est un vrai mouvement ; entre les deux, la série s'arrête là.
"""
import re
import zipfile
from array import array
from bisect import bisect_left
from datetime import date, timedelta
from math import log
from statistics import median

import nombre_actions as na
import prix_sec as px

ORIGINE = date(2004, 1, 1)
SAUT = 0.17         # en logarithme : 15,6 % de baisse ou 18,5 % de hausse d'une clôture à la suivante
TROU = 45           # jours entre deux numéros de titre : au-delà, ce n'est plus la même action
LONG_TROU = 300     # jours sans cours sous un même numéro (Tesla, fin 2018 : aucune livraison manquée pendant trois mois)
_PRIX = re.compile(r'\d*\.?\d+')
RONDS = [2, 3, 4, 5, 6, 7, 8, 10, 12, 15, 20, 25, 30, 40, 50, 100, 1.5, 4 / 3, 1.25]


# --- Les jours ----------------------------------------------------------------------------------------------------------

def _paques(an):
    a, b, c = an % 19, an // 100, an % 100
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    mois, jour = divmod(h + m - 7 * n + 114, 31)
    return date(an, mois, jour + 1)


def _nieme(an, mois, jour_semaine, n):
    """Le n-ième lundi (0) d'un mois ; n = -1 : le dernier."""
    if n > 0:
        d = date(an, mois, 1)
        return d + timedelta(days=(jour_semaine - d.weekday()) % 7 + 7 * (n - 1))
    d = date(an + mois // 12, mois % 12 + 1, 1) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - jour_semaine) % 7)


# deuils nationaux et tempête : la bourse de New York a fermé ces jours-là
EXCEPTIONS = {date(2004, 6, 11), date(2007, 1, 2), date(2012, 10, 29), date(2012, 10, 30), date(2018, 12, 5), date(2025, 1, 9)}


def jours_fermes(an):
    """Les jours de fermeture de New York, par la règle de la bourse : un samedi se fête la veille (sauf le 1er janvier), un dimanche le lendemain."""
    fixes = [date(an, 1, 1), date(an, 7, 4), date(an, 12, 25)] + ([date(an, 6, 19)] if an >= 2022 else [])
    decale = lambda d: d - timedelta(days=1) if d.weekday() == 5 and d.month != 1 else d + timedelta(days=1) if d.weekday() == 6 else d
    return ({decale(d) for d in fixes} | {_nieme(an, 1, 0, 3), _nieme(an, 2, 0, 3), _paques(an) - timedelta(days=2), _nieme(an, 5, 0, -1),
                                          _nieme(an, 9, 0, 1), _nieme(an, 11, 3, 4)} | {d for d in EXCEPTIONS if d.year == an})


_FERMES = {}


def seance_avant(jour):
    jour -= timedelta(days=1)
    while jour.weekday() > 4 or jour in _FERMES.setdefault(jour.year, jours_fermes(jour.year)):
        jour -= timedelta(days=1)
    return jour


# --- Les fichiers -------------------------------------------------------------------------------------------------------

class Titre:
    """Les clôtures d'un numéro de titre, de la plus ancienne à la plus récente, et les symboles et noms sous lesquels la SEC les a écrites."""
    __slots__ = ('jours', 'cours', 'noms')

    def __init__(self):
        self.jours, self.cours, self.noms = array('H'), array('f'), []


def titre(jours, cours, noms):
    t = Titre()
    t.jours, t.cours, t.noms = jours, cours, noms
    return t


def lire(chemins):
    """{numéro: Titre}. `chemins` du plus ancien au plus récent. Les plus vieux fichiers n'ont pas de prix, ou pas de ligne de compte à la fin."""
    titres, seances = {}, {}
    for chemin in chemins:
        lignes = []
        with zipfile.ZipFile(chemin) as z:  # jusqu'en juin 2009, un trimestre par fichier, en trois morceaux
            for nom in z.namelist():
                texte = z.read(nom).decode('latin-1').splitlines()
                if not texte or not texte[0].upper().startswith('SETTLEMENT DATE|CUSIP|SYMBOL|'):
                    raise px.FichierIllisible(f'{chemin} : les colonnes ont changé ({texte[0][:80] if texte else "vide"})')
                for l in texte[1:]:
                    m = l.split('|')
                    # XXXX et ZZZZ : un titre qui s'en va ou qui arrive, avec un prix d'attente (0,01 $)
                    if len(m) >= 6 and (p := m[-1].strip()) not in ('', '.') and _PRIX.fullmatch(p) and float(p) > 0 and len(m[0]) == 8 and m[2][-4:] not in ('XXXX', 'ZZZZ') and 'INELIGIBLE' not in m[4]:
                        lignes.append((m[0], m[1], m[2], m[4], float(p)))
        lignes.sort()
        for jour, cusip, symbole, nom, prix in lignes:
            if jour not in seances:
                seances[jour] = (seance_avant(date(int(jour[:4]), int(jour[4:6]), int(jour[6:]))) - ORIGINE).days
            t = titres.get(cusip)
            if t is None:
                t = titres[cusip] = Titre()
            j = seances[jour]
            if t.jours and t.jours[-1] >= j:
                if t.jours[-1] == j:
                    t.cours[-1] = prix
                continue
            t.jours.append(j)
            t.cours.append(prix)
            if not t.noms or t.noms[-1][1] != symbole:
                t.noms.append((j, symbole, nom.strip()))
    return titres


def _attente(symbole):
    """Un symbole avec un chiffre (6205REGWAY, A104PS) : le titre se négocie d'avance ou s'en va, à un prix qui n'est pas celui de l'action. Aucun
    symbole américain n'a de chiffre."""
    return any(c.isdigit() for c in symbole)


def sans_attente(titres):
    """Les mêmes titres, sans leurs jours sous un symbole d'attente quand ils en ont porté un vrai."""
    for t in titres.values():
        if not any(_attente(s) for _, s, _ in t.noms) or all(_attente(s) for _, s, _ in t.noms):
            continue
        garde = [(j, c) for j, c in zip(t.jours, t.cours) if not _attente([s for d, s, _ in t.noms if d <= j][-1])]
        t.jours, t.cours = array('H', [j for j, _ in garde]), array('f', [c for _, c in garde])
        t.noms = [x for x in t.noms if not _attente(x[1])]
    return titres


def par_symbole(titres):
    """{symbole: [(dernier jour sous ce symbole, numéro)]}, du plus récent au plus ancien."""
    res = {}
    for cusip, t in titres.items():
        for i, (_, symbole, _) in enumerate(t.noms):
            fin = t.noms[i + 1][0] - 1 if i + 1 < len(t.noms) else t.jours[-1]
            res.setdefault(symbole, []).append((fin, cusip))
    return {s: sorted(l, reverse=True) for s, l in res.items()}


# --- 1. Le titre d'avant ------------------------------------------------------------------------------------------------

def _dit_le_nom(noms, titre, symbole):
    return any(px.meme_nom(n, titre, symbole) for n in noms if n)


def _mots(nom):
    return tuple(w for w in re.findall('[A-Z0-9]+', nom.upper()) if w not in ('THE', 'INC', 'CO', 'CORP', 'COMPANY', 'COM', 'NEW', 'DE', 'STK'))


def proche_de(t, veille, echelle):
    """Le dernier cours du titre avant ce jour, mis à cette échelle, vaut-il 1 à 15 % près ?"""
    return abs(log(t.cours[max(0, bisect_left(t.jours, veille) - 1)] * echelle)) < 0.15


def chaine(symbole, noms, titres, index, fins, scissions=()):
    """Les numéros de titre de la société, du plus récent au plus ancien : [(numéro, premier jour, dernier jour)]. `noms` : son nom et ceux d'avant.
    `fins` : {jour: [numéros dont c'est la dernière clôture]}, pour une société qui a changé de numéro et de symbole le même jour (Priceline, Booking) ;
    `scissions` : [(jour, facteur)], les activités données, qui font baisser le prix d'un numéro au suivant (HP, Kraft)."""
    cle = px.cle(symbole)
    candidats = index.get(cle)
    if not candidats:
        return []
    cusip = candidats[0][1]
    suite, vus = [], set()
    while cusip and cusip not in vus:
        vus.add(cusip)
        t = titres[cusip]
        debut = t.jours[0]
        suite.append((cusip, debut, t.jours[-1]))
        premier, titre = t.noms[0][1], t.noms[0][2]
        avant = [c for fin, c in index.get(premier, []) if c not in vus and debut - TROU <= fin and titres[c].jours[0] < debut]
        connus, prix = [titre] + noms, median(t.cours[:3])
        parti, veille = 1.0, debut
        for j, f in scissions:
            if debut - 25 <= j <= debut + 15:
                parti, veille = parti * f, min(veille, j)
        proche = lambda c, marge: abs(log(titres[c].cours[max(0, bisect_left(titres[c].jours, veille) - 1)] * parti / prix)) < marge  # son dernier cours d'avant
        cusip = next((c for c in avant if any(_dit_le_nom(connus, x[2], premier) for x in titres[c].noms[-2:])), None)
        if cusip is None:  # le même symbole, sans une séance d'écart et au même prix : la même action sous un autre nom (Google, Alphabet)
            cusip = next((c for c in avant if abs(titres[c].jours[-1] - debut) <= 10 and proche(c, 0.1)), None)
        if cusip is None and parti != 1:  # une activité donnée ces jours-là : les mêmes premiers mots, et le prix moins ce qui est parti
            # avec, parfois, un regroupement le même jour (DowDuPont, 1 pour 3)
            voisins = avant + [c for j in range(debut - 25, debut + 26) for c in fins.get(j, []) if c not in vus and titres[c].jours[0] < debut - 200]
            debuts = {_mots(n)[:2] for n in connus if _mots(n)}
            trouves = {c for c in voisins for k in (1, 2, 3) if proche_de(titres[c], veille, parti * k / prix) and
                       any(_mots(x[2])[:len(d)] == d for x in titres[c].noms[-2:] for d in debuts)}
            cusip = max(trouves, key=lambda c: len(titres[c].jours)) if trouves else None
        if cusip is None:
            trouves = {c for j in range(debut - 12, debut + 6) for c in fins.get(j, []) if c not in vus and proche(c, SAUT) and px.genre(titres[c].noms[-1][2]) == px.genre(titre)
                       and _dit_le_nom(noms, titres[c].noms[-1][2], '')}
            cusip = trouves.pop() if len(trouves) == 1 else None
    return suite


def serie(suite, titres):
    """[(jour, cours)] de la chaîne entière, sans un cours d'un seul jour qui ne ressemble ni au précédent ni au suivant."""
    points = {}
    for n in range(len(suite) - 1, -1, -1):
        t = titres[suite[n][0]]
        # un titre quitté peut continuer sous un autre nom (Crane NXT, d'où la nouvelle Crane est sortie) : il s'arrête au premier jour du suivant
        p = [x for x in zip(t.jours, t.cours) if not n or x[0] < suite[n - 1][1]]
        # les premiers prix d'un titre neuf sont parfois d'attente : ils ne ressemblent en rien aux suivants
        while len(p) > 6 and abs(log(p[0][1] / median(x[1] for x in p[1:6]))) > log(3):
            p = p[1:]
        points.update(p)
    s = sorted(points.items())
    loin = lambda a, b: abs(log(a[1] / b[1])) > SAUT
    garde = [x for i, x in enumerate(s) if not (0 < i < len(s) - 1 and loin(s[i - 1], x) and loin(x, s[i + 1]) and not loin(s[i - 1], s[i + 1]))]
    return garde


# --- 2. Les divisions ---------------------------------------------------------------------------------------------------

def _echelle(a, b, moyennes=True):
    """Par combien les actions ont été multipliées entre deux rapports, d'après les périodes qu'ils publient tous les deux ; None sans réponse sûre. Un
    rapport écrit parfois ses actions en milliers : ce mille-là n'est pas une division. `moyennes` : les seuls nombres moyens, que la règle comptable
    oblige à refaire après une division (Edwards a laissé le nombre du bilan d'avant tel quel)."""
    if moyennes:
        a, b = ({**x, 'faits': {k: v for k, v in x['faits'].items() if k[0] in na.MOYEN_DILUE}} for x in (a, b))
    r = na._rapport_de(a, b)
    if not r:
        return None
    if not 1 / 400 < r < 400:
        r = min((r * m for m in (1e3, 1e-3, 1e6, 1e-6)), key=lambda x: abs(log(x)))
    return na.simple(r)


def _nombre(rapport):
    """Le nombre d'actions de la dernière période d'un rapport, la plus courte ; None sans."""
    lus = [(fin, debut or '', v) for (e, debut, fin), v in rapport['faits'].items() if v > 0 and e in na.MOYEN_DILUE] or [
        (fin, '', v) for (e, _, fin), v in rapport['faits'].items() if v > 0]
    return max(lus)[2] if lus else None


def preuve(rapports, t):
    """Les actions multipliées entre le rapport t - 1 et le rapport t : ces deux-là s'ils se comparent, sinon leurs voisins, s'ils sont d'accord."""
    for moyennes in (True, False):
        lus = {}
        for a in range(max(0, t - 4), t):
            for b in range(t, min(len(rapports), t + 4)):
                if (k := _echelle(rapports[a], rapports[b], moyennes)) is not None:
                    lus.setdefault((t - 1 - a) + (b - t), []).append(round(k, 3))
        for d in sorted(lus):
            if len(set(lus[d])) == 1:
                return lus[d][0]
    # aucune période commune : le même nombre d'actions avant et après dit qu'il n'y a pas eu de division (la plus petite, 5 pour 4, en ajoute un quart)
    a, b = _nombre(rapports[t - 1]), _nombre(rapports[t])
    return 1 if a and b and 0.87 < b / a < 1.15 else None


def divisions_prouvees(rapports):
    """[(après ce jour, au plus tard ce jour, rapport ou None)] : ce que disent les rapports de chaque intervalle entre deux dépôts. Une même division vue
    dans deux intervalles voisins (un rapport sans nombre comparable entre les deux) n'en fait qu'une."""
    res = []
    for t in range(1, len(rapports)):
        de, a = rapports[t - 1]['depot'], rapports[t]['depot']
        if a == de:
            continue
        k = preuve(rapports, t)
        if res and k is not None and k != 1 and res[-1][2] == k:
            res[-1] = (res[-1][0], a, k)
        else:
            res.append((de, a, k))
    return res


def agitation(s, i):
    """L'écart habituel d'une clôture à la suivante autour de i, sans i lui-même : la médiane sur quarante séances de chaque côté."""
    e = [abs(log(s[j + 1][1] / s[j][1])) for j in range(max(0, i - 40), min(len(s) - 1, i + 41)) if j != i and s[j + 1][0] - s[j][0] <= 5]
    return median(e) * 1.48 if len(e) >= 15 else 1


def _rond(saut, ronds):
    """(le rapport rond le plus proche de ce saut, l'écart en logarithme)."""
    r = min(ronds, key=lambda x: abs(saut + log(x)))
    return r, abs(saut + log(r))


GROUPES = [1 / x for x in RONDS if x >= 2]


def juger(s, i, prouve, numero_change, tout_recent=False):
    """Un saut du cours que les rapports n'attribuent pas à une division : ('vrai', None), ('division', rapport) ou ('doute', None). `prouve` : les rapports
    de ce moment-là disent qu'il n'y en a pas eu. `tout_recent` : aucun rapport n'a encore été déposé depuis ; une baisse d'un tiers est alors une baisse
    (3 pour 2 et 5 pour 4 sont devenus très rares), et le rapport suivant le confirmera."""
    a, b = s[i][1], s[i + 1][1]
    saut, calme = log(b / a), agitation(s, i)
    if prouve:  # sauf une catégorie d'actions que les rapports comptent autrement : Berkshire, 50 pour 1 sur ses seules actions B
        r, e = _rond(saut, RONDS + GROUPES)
        return ('doute', None) if abs(saut) > log(2.9) and e < 0.15 and calme < 0.03 or numero_change and abs(saut) > log(4) else ('vrai', None)
    if saut > 0:  # un regroupement change toujours le numéro du titre
        if not numero_change:
            return ('doute', None) if saut > log(4) else ('vrai', None)
        r, e = _rond(saut, GROUPES)
        return ('vrai', None) if saut < log(1.8) else ('division', r) if e < 0.12 else ('doute', None)
    r, e = _rond(saut, RONDS)
    # une société ne divise pas une action pour la mettre au-dessous de quinze dollars
    if b < 15 or e > min(0.09, max(0.04, 3 * calme)):
        return ('doute', None) if saut < -log(4) else ('vrai', None)
    if r < 2 and tout_recent:
        return 'vrai', None
    if r < 1.5:  # 5 pour 4, 4 pour 3 : si rares, et une baisse de 20 ou 25 % en une séance l'est si peu, qu'il faut un cours très calme et un compte très juste pour en douter
        return ('doute', None) if e < 0.015 and calme < 0.02 else ('vrai', None)
    return ('division', r) if calme < 0.03 and e < (0.06 if r >= 2 else 0.03) else ('doute', None)


# les divisions que les rapports ne peuvent pas prouver : Berkshire compte ses actions en équivalent A (communiqué du 20/01/2010, 50 pour 1 sur les seules B)
CONNUES = {'084670702': [('2010-01-21', 50)]}


def ajuster(s, rapports, changements=(), connues=(), scissions=()):
    """(la série à l'échelle d'aujourd'hui, [(jour, rapport, preuve)], raison de l'arrêt ou None). `rapports` : ceux de nombre_actions.depots, triés par dépôt ;
    `changements` : les jours où le titre a changé de numéro ; `connues` : ses divisions relevées à la main (CONNUES) ; `scissions` : [(jour, facteur)],
    les activités données aux actionnaires (scissions.py) : les cours d'avant sont multipliés par le facteur, et le saut jugé est ce qu'il en reste."""
    if not s:
        return s, [], None
    n, sauts = (lambda iso: (date.fromisoformat(iso) - ORIGINE).days), [0.0] + [log(b[1] / a[1]) for a, b in zip(s, s[1:])]
    intervalles = [(n(a), n(b), k) for a, b, k in divisions_prouvees(rapports)]
    divisions, plancher, raison, absentes = {}, 0, None, []
    jours = [j for j, _ in s]
    donnees = {}
    for quand, f in scissions:
        if 0 < (x := bisect_left(jours, quand)) < len(jours):
            donnees[x] = donnees.get(x, 1.0) * f
            sauts[x] -= log(f)
    for quand, k in connues:
        if 0 < (x := bisect_left(jours, n(quand))) < len(jours):
            divisions[x] = (k, 'connue')
    for de, a, k in intervalles:
        if k is None or k == 1 or abs(log(k)) < 0.06:
            continue
        # le jour du saut : entre les deux dépôts, ou peu après le second, qui peut annoncer une division déjà décidée
        i, f = max(1, bisect_left(jours, de - 5)), bisect_left(jours, a + 60)
        libres = [x for x in range(i, f) if x not in divisions]
        if not libres:
            if jours[0] < a:
                plancher, raison = max(plancher, a), f'division prouvée sans cours autour du {jour(a)}'
            continue
        x = min(libres, key=lambda x: abs(sauts[x] + log(k)))
        if abs(log(k)) < 0.2:  # moins de 6 actions pour 5 : le cours le montre franchement, ou ce n'est qu'un nombre refait par la société
            au_change = [x for x in libres if jours[x] in changements and abs(sauts[x] + log(k)) < 0.06]  # un échange de titres (Charter, mai 2016 : 0,9042 pour 1)
            if au_change or k > 1 and abs(sauts[x] + log(k)) < 0.03:
                divisions[au_change[0] if au_change else x] = (k, 'rapports')
            continue
        if abs(sauts[x] + log(k)) < (0.25 if abs(log(k)) > 0.5 else 0.12) + 0.002 * max(0, jours[x] - jours[x - 1] - 5):
            divisions[x] = (k, 'rapports')
        else:
            absentes.append((de, a, k))
    for de, a, k in absentes:
        # une division trouvée quelques mois plus tôt ou plus tard et redite par un rapport écrit avec les nombres d'avant (Global Payments, exercice changé)
        if not any(p == 'rapports' and x == k and de - 300 < jours[i] < a + 300 for i, (x, p) in divisions.items()):
            # ou faite juste avant le premier des deux rapports, qui compte encore comme avant (Steven Madden, octobre 2018)
            avant = [x for x in range(max(1, bisect_left(jours, de - 60)), bisect_left(jours, de - 5)) if x not in divisions and abs(sauts[x] + log(k)) < 0.1]
            if len(avant) == 1:
                divisions[avant[0]] = (k, 'rapports')
                continue
            # un regroupement fait le jour où une activité est donnée aux actionnaires (Hilton, Honeywell) : le nouveau titre, lui, est d'une seule échelle
            change = [c for c in changements if de - 5 <= c <= a + 60 and c >= jours[0]]
            plancher, raison = max(plancher, max(change) if change else a + 60), f'division de {k:g} prouvée et introuvable avant le {jour(a)}'
    if plancher:
        raison = raison or 'division introuvable'
    echelle, res, faites = 1.0, [s[-1]], []
    for i in range(len(s) - 2, -1, -1):
        ja, jb = jours[i], jours[i + 1]
        if ja < plancher:
            return res[::-1], faites, raison
        dits = [k for de, a, k in intervalles if a > ja and de < jb]
        if jb - ja > LONG_TROU and not (dits and set(dits) == {1} and intervalles[0][0] <= ja and intervalles[-1][1] >= jb):  # sauf si chaque rapport du trou dit « aucune division »
            return res[::-1], faites, f'{jb - ja} jours sans cours avant le {jour(jb)}'
        if i + 1 in divisions:
            k, preuve_ = divisions[i + 1]
            echelle /= k
            faites.append((jb, k, preuve_))
        elif abs(sauts[i + 1]) > SAUT:
            prouve = any(de < jb <= a and k is not None for de, a, k in intervalles)
            net = s if i + 1 not in donnees else s[:i] + [(ja, s[i][1] * donnees[i + 1])] + s[i + 1:]
            verdict, r = juger(net, i, prouve, any(abs(jb - x) <= 5 for x in changements), bool(intervalles) and jb > intervalles[-1][1])
            if verdict == 'doute':
                return res[::-1], faites, f'saut du {jour(jb)} que rien n’explique'
            if verdict == 'division':
                echelle /= r
                faites.append((jb, r, 'rapport rond'))
        if i + 1 in donnees:
            echelle *= donnees[i + 1]
            faites.append((jb, donnees[i + 1], 'scission'))
        res.append((ja, s[i][1] * echelle))
    return res[::-1], faites, None


def jour(n):
    return ORIGINE + timedelta(days=n)


def n(iso):
    """L'inverse de jour, depuis « AAAA-MM-JJ »."""
    return (date.fromisoformat(iso) - ORIGINE).days


# --- 3. Ce qui se publie ------------------------------------------------------------------------------------------------

class Grille:
    """Les semaines communes à toutes les sociétés, dites par leur vendredi : une sur quatre jusqu'à il y a dix ans, puis chacune. L'appli retrouve la date
    d'un cours par son rang ; un cours d'un autre jour que le vendredi (jour fermé, titre peu échangé) dit de combien de jours il le précède."""

    def __init__(self, derniere):
        self.fin = derniere + timedelta(days=4 - derniere.weekday())
        self.hebdo = self.fin - timedelta(weeks=52 * 10)
        self.rares = (self.hebdo - ORIGINE).days // 28
        self.debut = self.hebdo - timedelta(days=28 * self.rares)
        self.taille = self.rares + 52 * 10 + 1

    def vendredi(self, i):
        return self.debut + timedelta(days=28 * i) if i < self.rares else self.hebdo + timedelta(weeks=i - self.rares)

    def rang(self, d):
        """Le premier vendredi de la grille à partir de ce jour ; None au-delà."""
        n = (d - self.debut).days
        i = max(0, -(-n // 28)) if d <= self.hebdo - timedelta(days=28) else None
        if i is None or i >= self.rares:
            i = self.rares + max(0, -(-(d - self.hebdo).days // 7))
        return i if i < self.taille else None

    def ecrire(self, s):
        """{'i': premier rang, 'c': [cours ou null], 'e': [rang depuis i, jours avant le vendredi, ...]} ; None sans deux points."""
        garde = {}
        for j, c in s:
            d = jour(j)
            if (r := self.rang(d)) is not None:
                garde[r] = (d, c)  # la dernière clôture d'avant ce vendredi
        if len(garde) < 2:
            return None
        i, fin = min(garde), max(garde)
        cours = [arrondi(garde[r][1]) if r in garde else None for r in range(i, fin + 1)]
        ecarts = [x for r in range(i, fin + 1) if r in garde and (n := (self.vendredi(r) - garde[r][0]).days) for x in (r - i, n)]
        return {'i': i, 'c': cours, 'e': ecarts}

    def lire(self, x):
        """L'inverse : [(date, cours)] (le même calcul que l'appli)."""
        e = dict(zip(x['e'][::2], x['e'][1::2]))
        return [(self.vendredi(x['i'] + n) - timedelta(days=e.get(n, 0)), c) for n, c in enumerate(x['c']) if c is not None]

    def entete(self):
        return {'debut': self.debut.isoformat(), 'rares': self.rares}


def arrondi(x):
    """Quatre chiffres significatifs, et le centime au moins au-dessus de dix dollars."""
    return round(x, 2) if x >= 10 else round(x, 3) if x >= 1 else float(f'{x:.4g}')
