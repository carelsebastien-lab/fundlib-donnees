"""Les activités données aux actionnaires (scissions, « spin-offs ») des sociétés américaines depuis avril 2007, 29/12/2026. Sources : SEC.

Le jour où une société donne une activité à ses actionnaires, son cours baisse de ce qui est parti : les cours d'avant sont multipliés par
    facteur = cours de la mère après / (cours de la mère après + actions reçues par ancienne action × cours de la nouvelle).
Chaque scission vient d'un document d'information (10-12B, pièce 99.1) ou d'un 8-K, qui dit le rapport ; les cours viennent des fichiers Fails-to-Deliver ;
elle n'est gardée que si le cours de la mère la confirme, à 6 % près une fois retiré le mouvement du S&P 500 (fonds SPY) de la même séance.

    python3 edgar/scissions.py dossier_des_cours archive_des_comptes.zip
    python3 edgar/scissions.py --relecture dossier_des_cours liste.txt        # après la construction des cours (journal.json)
"""
import json
import os
import pickle
import re
import sys
import zipfile
from bisect import bisect_left
from collections import Counter
from datetime import date, datetime, timedelta
from math import log

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
for _d in (RACINE, ICI):
    sys.path.insert(0, _d)
import historique_cours as hc  # noqa: E402
import nombre_actions as na  # noqa: E402
import prix_sec as px  # noqa: E402
import scissions_sources as src  # noqa: E402

FICHIER = os.path.join(ICI, 'scissions.json')
SPY = '78462F103'
TOLERANCE = 0.06
DEBUT = '2007-04-01'
# ce qu'aucun 10-12B ne dit : la nouvelle société a fusionné le jour même dans une société déjà cotée, dont on reçoit les actions. Seul le 8-K de la
# mère est désigné ici ; le rapport est lu dedans.
# `motif` : deux groupes, (actions reçues) puis (anciennes), ou l'inverse quand `inverse`.
COMPLEMENTS = [
    {'mere': 'T', 'nouvelle': 'WBD', 'avant': 'DISCA', 'nom': 'WARNER BROS. DISCOVERY, INC.', 'de': '2022-04-05', 'a': '2022-04-20', 'distribution': '2022-04-08',
     # AT&T a monté d'environ 8 % le jour même : la seule scission gardée au-delà des 6 %, et la preuve le dit
     'tolerance': 0.09,
     'motif': r'(?P<m>NUM) shares of (?:WBD|Warner Bros\. Discovery|WarnerMedia Spinco|Spinco)[^.]{0,80}?for (?:each|every) (?P<n>NUM)?\s*shares? of AT&T'},
    {'mere': 'EXPE', 'nouvelle': 'TRIP', 'nom': 'TripAdvisor, Inc.', 'de': '2011-12-20', 'a': '2011-12-21', 'distribution': '2011-12-20',  # échange déclaré par S-4, pas de 10-12B
     'document': 'edgar/data/1526520/0001193125-11-290531.txt',
     'motif': r'For every (?P<n>NUM) shares of Expedia common stock that you own prior to[^.]{0,200}?(?P<m>NUM) share of TripAdvisor'},
    {'mere': 'GE', 'nouvelle': 'WAB', 'avant': 'WAB', 'nom': 'Westinghouse Air Brake Technologies Corp (Wabtec)', 'de': '2019-02-20', 'a': '2019-03-08',
     'distribution': '2019-02-25',  # GE Transportation donnée puis fondue dans Wabtec, déjà cotée : les actionnaires de GE ont reçu des actions Wabtec
     'motif': r'will receive (?P<m>NUM) shares of Wabtec common stock for (?:each|every) (?P<n>NUM)?\s*(?:outstanding )?shares? of GE'},
]

MOTS = {'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10, 'eleven': 11, 'twelve': 12, 'fifteen': 15,
        'twenty': 20, 'twenty-five': 25, 'fifty': 50, 'one hundred': 100, 'one thousand': 1000, 'one-half': .5, 'one half': .5, 'one-third': 1 / 3,
        'one third': 1 / 3, 'one-quarter': .25, 'one-fourth': .25, 'one-fifth': .2, 'one-sixth': 1 / 6, 'one-eighth': .125, 'one-tenth': .1, 'a': 1}
NUM = r'(?<![\w.,/-])(?:\d+/\d+|\d{1,3}(?:,\d{3})+|\d*\.\d+|\d+|' + '|'.join(sorted((m for m in MOTS if m != 'a'), key=len, reverse=True)) + r')(?![\w/])'
_DIRECT = re.compile(rf'(?i)(?P<m>{NUM})\s+(?:of (?:a|one) )?(?:whole |additional )?(?:shares?|units?)\b(?P<x>[^.;:]{{0,170}}?)\b(?:for|with respect to|on) (?:each|every)\s+(?:(?P<n>{NUM})\s+)?(?P<reste>[^.;]{{0,110}})')
_INVERSE = re.compile(rf'(?i)(?:for|with respect to) (?:each|every)\s+(?:(?P<n>{NUM})\s+)?(?P<reste>[^.;]{{0,170}}?)\b(?:will|shall)\b[^.;]{{0,90}}?\b(?:receive|distributed?)\s+(?P<m>{NUM}|a)\s+(?:of (?:a|one) )?(?:whole )?shares?\b(?P<x>[^.;]{{0,80}})')
MOIS = '(?:January|February|March|April|May|June|July|August|September|October|November|December)'
_QUAND = re.compile(rf'(?i)(?:distribution date|distribution (?:will|is expected to) (?:occur|be made|be effective|be completed|take place)|will be distributed|expects? to distribute|will distribute)[^.]{{0,160}}?({MOIS} \d{{1,2}}, ?\d{{4}})')
_QUAND2 = re.compile(rf'(?i)(?:on|about) ({MOIS} \d{{1,2}}, ?\d{{4}}),? (?:which we refer to as )?(?:\()?(?:the )?[“"]?distribution date')
_SYMBOLE = re.compile(r'(?i)(?:symbols?|ticker)\s*(?:of\s+)?[“"‘\']\s*([A-Z]{1,5}(?:[. ][AB])?)\b')


def nombre(t):
    t = t.lower().replace(',', '')
    if t in MOTS:
        return float(MOTS[t])
    if '/' in t:
        a, b = t.split('/')
        return float(a) / float(b) if float(b) else 0.0
    return float(t)


def nettoyer(texte):
    """Sans les nombres redits entre parenthèses (« three (3) shares ») ni les « of a share »."""
    return re.sub(r'\s*\((?:\d[\d.,/]*)\)', '', texte)


def rapports_lus(texte, nom_nouvelle=''):
    """[(actions reçues pour une ancienne, la suite de la phrase, qui nomme la mère, la phrase)] de tout ce que le texte dit « X actions pour chaque »."""
    texte, res = nettoyer(texte), []
    mot = next((w for w in re.findall(r'[a-z0-9]+', nom_nouvelle.lower()) if len(w) > 2 and w not in ('the', 'new', 'inc', 'corp')), '')
    for motif in (_DIRECT, _INVERSE):
        for m in motif.finditer(texte):
            x, reste = m['x'].lower(), m['reste']
            if 'share' not in (reste[:90] + m[0][-20:]).lower() or re.search(r'preferred|purchase right|restricted|option', x + ' ' + reste[:40].lower()):
                continue
            n = nombre(m['n']) if m['n'] else 1.0
            if n <= 0 or not 0.001 <= (a := nombre(m['m']) / n) <= 20:
                continue
            # ce qui est donné doit être la nouvelle société : son nom, « notre » action, ou le nom d'attente
            sienne = bool(mot and mot in x) or bool(re.search(r'\bour\b|spinco|splitco|newco|the company', x))
            res.append((a, reste, m[0][:320], sienne))
    return res


def le_rapport(lus):
    """Le rapport le plus redit, de préférence parmi ceux qui nomment la nouvelle société ; None sans, ou à égalité."""
    for choix in ([l for l in lus if l[3]], lus):
        c = Counter(round(l[0], 6) for l in choix).most_common(2)
        if c and (len(c) == 1 or c[0][1] > c[1][1]):
            a = c[0][0]
            return a, next(l[2] for l in choix if round(l[0], 6) == a)
    return None


_QUAND3 = re.compile(rf'(?i)(?:distribution|spin-?off|separation)\b[^.]{{0,200}}?\b(?:on|effective)(?: or about)? ({MOIS} \d{{1,2}}, ?\d{{4}})')


def dates_lues(texte):
    res = []
    for motif in (_QUAND, _QUAND2, _QUAND3):
        for m in motif.finditer(texte):
            try:
                res.append(datetime.strptime(re.sub(r',\s*', ', ', m[1]).title(), '%B %d, %Y').date())
            except ValueError:
                pass
    return sorted(set(res))


def symboles_lus(texte):
    return Counter(s.upper().replace(' ', '.') for s in _SYMBOLE.findall(texte))


# --- La mère ------------------------------------------------------------------------------------------------------------

VIDES = {'INC', 'INCORPORATED', 'CORP', 'CORPORATION', 'CO', 'COMPANY', 'COMPANIES', 'LTD', 'LIMITED', 'PLC', 'HOLDINGS', 'HOLDING', 'GROUP', 'THE', 'NV', 'SA', 'LLC', 'LP',
         'NEW', 'DE', 'INTERNATIONAL'}


def mots(nom):
    nom = re.sub(r'/[A-Z ]{2,}/?$|\\[A-Z]+\\?$', '', nom.upper().replace('&AMP;', '&'))
    l = re.findall(r'[A-Z0-9&]+', nom.replace("'", '').replace('’', '').replace('.COM', ' COM'))
    return tuple(w for w in l if w not in VIDES and w != '&' and w != 'AND')


class Noms:
    def __init__(self, base, anciens):
        self.base, self.tous, self.debuts = base, {}, {}
        for s, v in base.items():
            for n in [v['nom']] + anciens(v['cik']):
                if m := mots(n):
                    self.tous.setdefault(m, set()).add(s)
                    self.debuts.setdefault(m[0], set()).add((m, s))

    def chercher(self, suite):
        """Les sociétés que nomme le début de cette suite de mots."""
        if re.match(r'(?i)\W*(?:shares? of )?(?:the )?company\b', suite):
            return set()
        m = mots(suite)
        while m and m[0] in ('OF', 'OUR', 'PARENT', 'OUTSTANDING', 'SHARE', 'SHARES', 'COMMON', 'STOCK', 'ORDINARY'):
            m = m[1:]
        # « GE common stock », « shares of WDC » : la mère dite par son symbole
        brut = re.match(r'(?:(?:shares?|of|our|outstanding) )*([A-Z]{2,5})\b', suite.strip())
        if brut and brut[1] in self.base and not re.match(r'\s*(?:Co|Corp|Inc)\b', suite.strip()[brut.end():]):
            return {brut[1]}
        if not m or m[0] not in self.debuts:
            return set()
        coupe = next((i for i, w in enumerate(m) if w in ('COMMON', 'STOCK', 'ORDINARY', 'SHARES', 'SHARE', 'HELD', 'THAT', 'YOU', 'AS', 'ON', 'WHO', 'CLASS', 'PAR')), len(m))
        m = m[:coupe]
        for n in range(min(len(m), 6), 0, -1):
            if m[:n] in self.tous:
                return self.tous[m[:n]]
        r = {s for x, s in self.debuts.get(m[0], ()) if m and x[:len(m)] == m} if m else set()
        return r if len(r) <= 2 else set()


def meres_possibles(texte, noms, lus):
    c = Counter()
    for _, reste, _, sienne in lus:
        for s in noms.chercher(reste[:90]) | noms.chercher(re.sub(r'(?i)^.*?shares? of ', '', reste[:110])):
            c[s] += 3 if sienne else 1
    for m in re.finditer(r'(?:[Hh]olders|[Ss]hareholders|[Ss]tockholders|[Ss]hareowners) of ((?:[A-Z][\w&.\'’,-]*\s?){1,6})', texte[:400_000]):
        for s in noms.chercher(m[1]):
            c[s] += 1
    for m in re.finditer(r'(?:wholly[ -]owned subsidiary of|separation from|spin-?off from) ((?:[A-Z][\w&.\'’,-]*\s?){1,6})', texte[:200_000]):
        for s in noms.chercher(m[1]):
            c[s] += 4
    for s, n in symboles_lus(texte).items():
        if s in noms.base:
            c[s] += 2
    return [s for s, n in c.most_common(7) if n >= 2]


def noms_des_suites(lus):
    return {m[0] for _, reste, _, _ in lus[:40] if (m := mots(re.sub(r'(?i)^.*?shares? of ', '', reste[:80])))}


# --- Les cours ----------------------------------------------------------------------------------------------------------

def n_(d):
    return (d - hc.ORIGINE).days


class Cours:
    def __init__(self, titres, base, archive):
        self.T = titres
        self.index, self.fins = hc.par_symbole(titres), {}
        for c, t in titres.items():
            self.fins.setdefault(t.jours[-1], []).append(c)
        self.base, self.archive, self._meres, self._divisions = base, zipfile.ZipFile(archive), {}, {}
        t = titres[SPY]
        self.spy = (list(t.jours), list(t.cours))

    def marche(self, a, b):
        """Le mouvement du S&P 500 de la clôture a à la clôture b."""
        j, c = self.spy
        va, vb = c[max(0, bisect_left(j, a + 1) - 1)], c[max(0, bisect_left(j, b + 1) - 1)]
        return vb / va

    def anciens(self, cik):
        chemin = os.path.join(RACINE, '.cache', f'submissions-{cik}.json')
        if not os.path.exists(chemin):
            d = src.demander(f'https://data.sec.gov/submissions/CIK{cik:010d}.json')
            if d is None:
                return []
            os.makedirs(os.path.dirname(chemin), exist_ok=True)
            with open(chemin, 'wb') as f:
                f.write(d)
        with open(chemin, encoding='utf-8') as f:
            return [x.get('name') or '' for x in json.load(f).get('formerNames') or []]

    def mere_partie(self, symboles, suites, naissance):
        """Les mères qui ne sont plus dans la base (Marathon Oil, McDermott) : un symbole du document, déjà coté, dont le titre porte le nom que dit le rapport."""
        res = []
        for s, _ in symboles.most_common():
            if s in self.base and (x := self.mere(s)) and x[0][0][0] < naissance - 20:
                continue
            for _, c in self.index.get(px.cle(s), []):
                t = self.T[c]
                if t.jours[0] < naissance - 200 and t.jours[-1] > naissance - 25 and any(mots(n[2])[:1] and mots(n[2])[0] in suites for n in t.noms):
                    res.append('=' + s)
                    break
        return res

    def certificat(self, s):
        c = self.index.get(px.cle(s.lstrip('=')))
        return bool(c) and px.genre(self.T[c[0][1]].noms[-1][2]) == 'certificat'

    def societe_de(self, mere, m, noms):
        """Le symbole de la base d'une mère lue par son ancien titre (KFT : Mondelez ; HPQ : HP Inc), quand sa chaîne, la scission connue, y remonte."""
        if not mere.startswith('='):
            return mere
        serie = self.mere(mere)[0]
        x = bisect_left(serie, (m['jour'],))
        t = next((t for t in self.T.values() if serie[x - 1][0] in t.jours and abs(t.cours[bisect_left(t.jours, serie[x - 1][0])] - serie[x - 1][1]) < 1e-6
                  and any(px.cle(n[1]) == px.cle(mere[1:]) for n in t.noms)), None)
        possibles = {mere[1:]} & set(self.base) | (set().union(*(noms.chercher(n[2]) for n in t.noms)) if t else set())
        for b in sorted(possibles):
            v = self.base[b]
            suite = hc.chaine(b, [v['nom']] + self.anciens(v['cik']), self.T, self.index, self.fins, [(m['jour'], m['facteur'])])
            if any(self.T[c] is t for c, _, _ in suite):
                return b
        return mere[1:] if mere[1:] not in self.base else '=' + mere[1:]

    def mere_renommee(self, b, naissance):
        """Une société de la base dont la série ne remonte pas jusque-là (DuPont, hier DowDuPont) : le titre coté alors sous un de ses noms d'avant."""
        anciens = {mots(n) for n in self.anciens(self.base[b]['cik'])} - {()}
        for c, t in self.T.items():
            if t.jours[0] < naissance - 200 and t.jours[-1] > naissance - 25 and len(t.jours) > 100 and any(mots(n[2])[:len(m)] == m for n in t.noms for m in anciens):
                s = '=' + t.noms[-1][1]
                self._divisions[s] = self.mere(b)[1] if self.mere(b) else []
                return s
        return None

    def mere(self, s):
        """(série, divisions prouvées par les rapports) d'une société ; None sans cours."""
        if s.startswith('=') and s not in self._meres:
            # « =SYMBOLE » : le plus long des titres de ce symbole ; son successeur s'il porte le même nom
            l = self.index[px.cle(s[1:])]
            vieux = max((c for _, c in l), key=lambda c: len(self.T[c].jours))
            suite = hc.chaine(s[1:], [self.T[vieux].noms[0][2]], self.T, self.index, self.fins)
            if not any(c == vieux for c, _, _ in suite):
                suite = hc.chaine(s[1:], [], self.T, {px.cle(s[1:]): [x for x in l if x[1] == vieux]}, self.fins)
            self._meres[s] = (hc.serie(suite, self.T), self._divisions.get(s, [])) if suite else None
        if s not in self._meres:
            v = self.base[s]
            suite = hc.chaine(s, [v['nom']] + self.anciens(v['cik']), self.T, self.index, self.fins)
            d = {}
            for cik in (v['cik'], v.get('ancien_cik')):
                if cik:
                    try:
                        d.update(na.depots(json.loads(self.archive.read(f'CIK{cik:010d}.json'))))
                    except KeyError:
                        pass
            r = sorted(({'depot': x['depot'], 'faits': g} for x in d.values() if (g := {k: n for k, n in x['faits'].items() if k[0] in na.MOYEN_DILUE or k[0] == na.AU_BILAN})),
                       key=lambda x: x['depot'])
            div = [((date.fromisoformat(a) - hc.ORIGINE).days, (date.fromisoformat(b) - hc.ORIGINE).days, k) for a, b, k in hc.divisions_prouvees(r) if k and k != 1]
            self._meres[s] = (hc.serie(suite, self.T), div) if suite else None
        return self._meres[s]

    def nouvelle(self, symboles, nom, de, a):
        """[(numéro, symbole)] des titres nés entre les jours de et a, sous un symbole du document ou le nom de la société."""
        res = []
        for s, _ in symboles.most_common():
            for _, c in self.index.get(px.cle(s), []):
                if de <= self.T[c].jours[0] <= a and (c, s) not in res:
                    res.append((c, s))
        if not res:
            for c, t in self.T.items():
                if de <= t.jours[0] <= a and len(t.jours) > 20 and px.meme_nom(nom, t.noms[0][2], '') and px.genre(t.noms[0][2]) != 'certificat':
                    res.append((c, t.noms[-1][1]))
        # d'abord le titre qui porte le nom de la nouvelle société, puis le symbole que le document redit le plus
        porte = lambda x: any(px.meme_nom(nom, n[2], x[1]) or mots(n[2])[:1] == mots(nom)[:1] for n in self.T[x[0]].noms[:3])
        return sorted(res, key=lambda x: (not porte(x), -symboles[x[1]]))


def nettoyes(t):
    """Les clôtures d'un titre sans ses premiers prix d'attente (WBD, 1,00 $), qui ne ressemblent en rien aux suivants."""
    i = 0
    while len(t.jours) - i > 6 and abs(log(t.cours[i] / sorted(t.cours[i + 1:i + 6])[2])) > log(3):
        i += 1
    return t.jours[i:], t.cours[i:]


def prix_a(t_jours, t_cours, j, marge=8):
    """(jour, cours) de la première clôture à partir de j, à `marge` jours près."""
    i = bisect_left(t_jours, j)
    return (t_jours[i], t_cours[i]) if i < len(t_jours) and t_jours[i] - j <= marge else None


def mesurer(cours, serie, donnes, jour, k=1.0):
    """Ce que dit le cours au jour `jour` : donnes = [(numéro, actions par ancienne)], k = actions de la mère multipliées le même jour. None sans cours."""
    jours = [j for j, _ in serie]
    i = bisect_left(jours, jour)
    # les jours d'une scission, la SEC écrit souvent la mère « XXXX » avec un vieux prix : jusqu'à 25 jours sans cours
    if not 0 < i < len(serie) or jours[i] - jour > 8 or jours[i] - jours[i - 1] > 25:
        return None
    # la première séance où la mère et toutes les nouvelles ont un cours
    commune = None
    for x in range(i, min(i + 6, len(serie))):
        j = jours[x]
        lus = [prix_a(*nettoyes(cours.T[c]), j, 0) for c, _ in donnes]
        if all(lus) and j - jours[i] <= 9:
            commune = (j, serie[x][1], [p[1] for p in lus])
            break
    if not commune:
        return None
    j, p, autres = commune
    valeur = sum(a / k * c for (_, a), c in zip(donnes, autres))
    f = p / (p + valeur)
    observe = serie[i][1] * k / serie[i - 1][1] / cours.marche(serie[i - 1][0], serie[i][0])
    return {'jour': jours[i], 'facteur': f, 'observe': observe, 'ecart': observe / f - 1, 'commune': j, 'mere': p, 'nouvelles': autres,
            'avant': (serie[i - 1][0], serie[i - 1][1]), 'apres': (jours[i], serie[i][1]), 'k': k}


def dater(cours, serie, divisions, donnes, naissance, dites, tolerance=TOLERANCE):
    """La séance où la baisse est celle qu'il faut, près de la date du document ou du premier jour de la nouvelle : (mesure, raison du refus)."""
    fenetre = set(range(naissance - 3, naissance + 26))
    for d in dites:
        if naissance - 40 <= n_(d) <= naissance + 60:
            fenetre |= set(range(n_(d), n_(d) + 5))
    proches = {n_(d) + x for d in dites for x in range(0, 5)}
    essais, vus = [], set()
    jours = [j for j, _ in serie]
    # un trou de la mère autour de la date du document : la mesure se fait à la première clôture d'après
    fenetre |= {jours[i] for d in dites if 0 < (i := bisect_left(jours, n_(d))) < len(jours) and naissance - 40 <= n_(d) <= naissance + 60}
    for q in sorted(fenetre):
        i = bisect_left(jours, q)
        if i >= len(jours) or jours[i] in vus:
            continue
        j = jours[i]
        vus.add(j)
        ks = [1.0] + [k for de, a, k in divisions if de - 10 < j <= a + 60]
        for k in ks:
            # le rapport peut être dit par action d'avant le regroupement (Hilton) ou d'après
            for donne in ([donnes] if k == 1 else [donnes, [(c, a * k) for c, a in donnes]]):
                if m := mesurer(cours, serie, donne, j, k):
                    m['donnes'] = donne
                    trou = (jours[i - 1], j) if j - jours[i - 1] > 12 else None
                    m['dite'] = any(trou[0] < n_(d) + 1 <= trou[1] for d in dites) if trou else j in proches
                    if trou and not m['dite']:
                        continue
                    essais.append(m)
    if not essais:
        return None, 'pas de cours de la mère et de la nouvelle à la même séance'
    bons = [m for m in essais if abs(m['ecart']) <= tolerance]
    if not bons:
        m = min(essais, key=lambda m: abs(m['ecart']))
        return None, f'le cours de la mère ne confirme pas : au mieux {m["observe"]:.3f} observé pour {m["facteur"]:.3f} attendu le {hc.jour(m["jour"])}'
    # la date du document d'abord ; une petite scission se confond avec une séance ordinaire : sans date du document, rien ne la désigne
    dans = [m for m in bons if m['dite']]
    # une petite scission : la date de distribution est la dernière que disent les documents (la date d'inscription la précède)
    proche_dites = [n_(d) for d in dites if naissance - 40 <= n_(d) <= naissance + 60]
    if proche_dites and min((m['facteur'] for m in bons), default=0) > 0.88:
        dans = [m for m in dans if 0 <= m['jour'] - max(proche_dites) <= 4] or dans
    if not dans and min(m['facteur'] for m in bons) > 0.88:
        return None, 'petite scission sans date lisible dans le document : le cours ne désigne pas la séance'
    choix = dans or bons
    # à défaut d'une baisse bien plus juste ailleurs, la première séance après la date de distribution
    return min(choix, key=lambda m: (round(abs(m['ecart']) / 0.015), abs(m['jour'] - naissance), m['jour'])), None


# --- La liste de relecture ----------------------------------------------------------------------------------------------

def relecture(dossier, sortie):
    """Les sociétés de plus de 20 milliards de dollars dont le cours tombe, en une séance, de plus de 12 % de plus que le S&P 500, sans division ni
    scission connue : d'après le journal de la dernière construction."""
    with open(os.path.join(dossier, 'titres.pickle'), 'rb') as f:
        titres = hc.sans_attente({c: hc.titre(*x) for c, x in pickle.load(f).items()})
    with open(os.path.join(dossier, 'journal.json')) as f:
        journal = json.load(f)
    with open(os.path.join(RACINE, 'cours-us.json')) as f:
        cotes = json.load(f)['societes']
    spy = titres[SPY]
    marche = lambda a, b: spy.cours[bisect_left(spy.jours, b + 1) - 1] / spy.cours[max(0, bisect_left(spy.jours, a + 1) - 1)]
    lignes = []
    for s, v in sorted(journal.items()):
        cap = (cotes.get(s) or [None] * 3)[2] or 0
        if cap <= 20_000 or 'titres' not in v:
            continue
        serie = hc.serie([(c, hc.n(a), hc.n(b)) for c, a, b in v['titres']], titres)
        connus = [hc.n(j) for j, _, _ in v['divisions']]
        for (a, pa), (b, pb) in zip(serie, serie[1:]):
            if hc.jour(b).isoformat() < v['debut'] or b - a > 6 or any(a < j <= b for j in connus):
                continue
            ecart = pb / pa - marche(a, b)
            if ecart < -0.12:
                lignes.append(f'{s}\t{hc.jour(b).isoformat()}\t{100 * (pb / pa - 1):+.0f} %\tS&P {100 * (marche(a, b) - 1):+.0f} %\t{pa:.2f} -> {pb:.2f}\t{cap / 1000:.0f} Md$')
    with open(sortie, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lignes) + '\n')
    print(f'{len(lignes)} séances à relire, {len({l.split()[0] for l in lignes})} sociétés : {sortie}')


# --- Tout ---------------------------------------------------------------------------------------------------------------

def huit_k(cik, de, a):
    """Les 8-K d'une société déposés entre deux jours : [(jour, chemin)]."""
    def lire(nom):
        d = src.demander(f'https://data.sec.gov/submissions/{nom}')
        return None if d is None else d.decode('utf-8')

    base = json.loads(src.garder(f'depots-{cik}', lambda: lire(f'CIK{cik:010d}.json')) or '{}')
    listes = [base.get('filings', {}).get('recent', {})]
    for f in base.get('filings', {}).get('files', []):
        if f['filingFrom'] <= a and f['filingTo'] >= de:
            listes.append(json.loads(src.garder(f'depots-{f["name"]}', lambda: lire(f['name'])) or '{}'))
    res = [(j, f'edgar/data/{cik}/{n}.txt') for l in listes for j, forme, n in zip(l.get('filingDate', []), l.get('form', []), l.get('accessionNumber', []))
           if forme == '8-K' and de <= j <= a]
    return sorted(res)


def textes_8k(cik, de, a, limite=8):
    for _, chemin in huit_k(cik, de, a)[:limite]:
        def lire(chemin=chemin):
            d = src.demander(src.ARCHIVES + chemin)
            return None if d is None else src.en_texte(' '.join(x for t, x in src.pieces(d.decode('latin-1')) if t.startswith(('8-K', 'EX-99'))))

        yield src.garder('k-' + os.path.basename(chemin)[:-4], lire) or '', src.ARCHIVES + chemin


def texte_entier(chemin):
    def lire():
        d = src.demander(src.ARCHIVES + chemin)
        return None if d is None else src.en_texte(d.decode('latin-1'))

    return src.garder('e-' + os.path.basename(chemin)[:-4], lire) or ''


def chercher(cours, noms, declarations):
    """[proposition] : une nouvelle société, sa mère, le rapport. Et [(nom, raison)] de ce qui n'aboutit pas."""
    propositions, rates = [], []
    for cik, v in sorted(declarations.items()):
        depots = v['depots']
        texte, adresse = src.document(depots[-1][2])
        if not texte:
            continue
        premier, dernier = date.fromisoformat(_iso(depots[0][0])), date.fromisoformat(_iso(depots[-1][0]))
        symboles = symboles_lus(texte)
        nes = cours.nouvelle(symboles, v['nom'], max(n_(premier) - 20, n_(date.fromisoformat(DEBUT))), n_(dernier) + 420)
        lus = rapports_lus(texte, v['nom'])
        meres = meres_possibles(texte, noms, lus)
        meres = [m for m in meres if noms.base[m]['cik'] != cik]
        if nes:
            meres += cours.mere_partie(symboles, noms_des_suites(lus), cours.T[nes[0][0]].jours[0])
            ne = cours.T[nes[0][0]].jours[0]
            meres += [r for m in meres if m in noms.base and ((x := cours.mere(m)) is None or x[0][0][0] >= ne - 20) if (r := cours.mere_renommee(m, ne))]
        if not nes or not meres:
            if meres and dernier.isoformat() >= DEBUT:
                rates.append({'nom': v['nom'], 'meres': meres, 'raison': 'aucun titre né sous ce symbole ou ce nom', 'document': adresse})
            continue
        nes = [(c, s) for c, s in nes if px.cle(s) not in {px.cle(m.lstrip('=')) for m in meres}] or nes
        cusip, symbole = nes[0]
        naissance = cours.T[cusip].jours[0]
        # une mère a des cours avant la naissance de la nouvelle
        meres = [m for m in meres if px.cle(m.lstrip('=')) != px.cle(symbole) and (x := cours.mere(m)) and x[0][0][0] < naissance - 20]
        if not meres:
            rates.append({'nom': v['nom'], 'meres': [], 'raison': 'mère sans cours avant la naissance', 'document': adresse})
            continue
        r, dites = le_rapport(lus), dates_lues(texte)
        preuve_doc = adresse
        # le dernier projet laisse parfois le rapport en blanc : les dépôts d'avant, puis les 8-K de la mère et de la nouvelle le disent
        # une petite scission se confond avec une séance ordinaire : seule la date la désigne, et les 8-K la disent même quand le document la laisse ouverte
        petite = False
        if r and (x := cours.mere(meres[0])) and (c := prix_a(*nettoyes(cours.T[cusip]), naissance)):
            i = bisect_left(x[0], (naissance,))
            petite = i < len(x[0]) and r[0] * c[1] < 0.12 * x[0][i][1]
        if r is None or petite or not any(naissance - 40 <= n_(d) <= naissance + 30 for d in dites):
            de, a = (hc.jour(naissance) - timedelta(days=60)).isoformat(), (hc.jour(naissance) + timedelta(days=12)).isoformat()
            for c in [noms.base[meres[0]]['cik'], cik] if meres[0] in noms.base else [cik]:
                for t, ad in textes_8k(c, de, a):
                    d8 = [d for d in dates_lues(t) if naissance - 30 <= n_(d) <= naissance + 30]
                    dites = sorted(set(dites) | set(d8))
                    if r is None:
                        l8 = [x for x in rapports_lus(t, v['nom']) if x[3] or (meres[0] in noms.chercher(x[1][:90]))]
                        if (r := le_rapport(l8)):
                            preuve_doc = ad
                    if r and d8 and not petite:
                        break
                else:
                    continue
                break
        if r is None:
            rates.append({'nom': v['nom'], 'meres': meres, 'raison': 'rapport de distribution illisible', 'document': adresse})
            continue
        propositions.append({'cik': cik, 'nom': v['nom'], 'nouvelle': symbole, 'cusip': cusip, 'naissance': naissance, 'meres': meres, 'actions': r[0], 'phrase': r[1],
                             'dates': dites, 'document': preuve_doc})
    for c in COMPLEMENTS:
        textes = [(src.document(c['document'])[0], src.ARCHIVES + c['document'])] if 'document' in c else textes_8k(noms.base[c['mere']]['cik'], c['de'], c['a'])
        if 'document' in c:  # le document d'échange est le dépôt entier, pas sa pièce 99
            textes = [(texte_entier(c['document']), src.ARCHIVES + c['document'])]
        for t, ad in textes:
            if m := re.search('(?i)' + c['motif'].replace('NUM', NUM), nettoyer(t)):
                jour_ = n_(date.fromisoformat(c['de']))
                # le titre qui porte le symbole au jour dit (WBD a d'abord été Wimm-Bill-Dann), sinon celui de la société qui absorbe
                la = [x for _, x in cours.index.get(c['nouvelle'], []) if jour_ - 30 <= cours.T[x].jours[0] <= jour_ + 15]
                if not la:
                    la = [x for _, x in cours.index[c['avant']] if cours.T[x].jours[0] < jour_ <= cours.T[x].jours[-1] + 10]
                propositions.append({'cik': None, 'nom': c['nom'], 'nouvelle': c['nouvelle'], 'cusip': la[0], 'suivant': [x for _, x in cours.index.get(c['nouvelle'], [])],
                                     'naissance': jour_, 'meres': [c['mere']], 'actions': nombre(m['m']) / (nombre(m['n']) if m['n'] else 1), 'phrase': m[0][:320],
                                     'dates': [date.fromisoformat(c['distribution'])], 'tolerance': c.get('tolerance', TOLERANCE), 'document': ad})
                break
        else:
            rates.append({'nom': c['nom'], 'meres': [c['mere']], 'raison': 'complément : rapport introuvable', 'document': ''})
    return propositions, rates


def _iso(j):
    return j if '-' in j else f'{j[:4]}-{j[4:6]}-{j[6:]}'


def nomme(cours, mere, liste):
    """La phrase du rapport nomme-t-elle la mère (son nom d'aujourd'hui ou d'avant, son symbole), ou la dit-elle « Parent » ?"""
    s = mere.lstrip('=')
    connus = {s}
    if not mere.startswith('='):
        noms_ = [m for n in [cours.base[s]['nom']] + cours.anciens(cours.base[s]['cik']) if (m := mots(n))]
        connus |= {m[0] for m in noms_} | {''.join(w[0] for w in m) for m in noms_ if len(m) > 1}  # « BD » : Becton Dickinson
    else:
        connus |= {m[0] for _, c in cours.index[px.cle(s)] for n in cours.T[c].noms if (m := mots(n[2]))}
    for p in liste:
        phrase = set(re.findall(r'[A-Z0-9&]+', p['phrase'].upper().replace("'", '').replace('’', '').replace('-', ' ')))
        dits = {w for x in connus for w in x.split('-')}
        if dits & phrase or {w + 'S' for w in dits} & phrase or 'PARENT' in phrase:
            return True
    return False


def prouver(cours, propositions, noms):
    """(societes, écartées) : les scissions que le cours de la mère confirme."""
    groupes = []  # une mère et ce qu'elle donne le même jour
    for p in sorted(propositions, key=lambda p: p['naissance']):
        for g in groupes:
            if g['meres'][0] == p['meres'][0] and abs(g['liste'][0]['naissance'] - p['naissance']) <= 6:
                if p['cusip'] not in {q['cusip'] for q in g['liste']}:
                    g['liste'].append(p)
                break
        else:
            groupes.append({'meres': p['meres'], 'liste': [p]})
    societes, ecartees = {}, []
    for g in groupes:  # la liste s'allonge : un groupe que le cours dément est repris société par société
        liste, raison, trouve = g['liste'], 'mère sans cours', None
        for mere in g['meres']:
            if not (x := cours.mere(mere)):
                continue
            serie, div = x
            donnes = [(p['cusip'], p['actions']) for p in liste]
            m, raison = dater(cours, serie, div, donnes, liste[0]['naissance'], sorted({d for p in liste for d in p['dates']}), liste[0].get('tolerance', TOLERANCE))
            if m:
                trouve = (mere, m)
                break
        if not trouve:
            if len(liste) > 1:
                groupes.extend({'meres': p['meres'], 'liste': [p]} for p in liste)
                continue
            ecartees.append({'nom': ' + '.join(p['nom'] for p in liste), 'meres': g['meres'], 'raison': raison, 'document': liste[0]['document'],
                             'naissance': hc.jour(liste[0]['naissance']).isoformat()})
            continue
        mere, m = trouve
        symbole = cours.societe_de(mere, m, noms)
        # une petite scission passe devant le cours de n'importe qui : la phrase du rapport doit nommer la mère
        if m['facteur'] > 1 - TOLERANCE and not nomme(cours, mere, liste):
            ecartees.append({'nom': ' + '.join(p['nom'] for p in liste), 'meres': g['meres'], 'document': liste[0]['document'], 'naissance': hc.jour(m['commune']).isoformat(),
                             'raison': f'petite scission dont la phrase du rapport ne nomme pas la mère trouvée ({symbole})'})
            continue
        if symbole in cours.base and cours.base[symbole].get('etranger') and cours.certificat(mere):
            ecartees.append({'nom': ' + '.join(p['nom'] for p in liste), 'meres': g['meres'], 'document': liste[0]['document'], 'naissance': m['commune'] and hc.jour(m['commune']).isoformat(),
                             'raison': 'la mère est un certificat (ADR) : le rapport est dit par action ordinaire'})
            continue
        for p, (_, a), c in zip(liste, m['donnes'], m['nouvelles']):
            ligne = {'date': hc.jour(m['jour']).isoformat(), 'nouvelle': p['nouvelle'], 'nom': p['nom'], 'actions': round(a, 6),
                     'facteur': round(m['mere'] / (m['mere'] + a / m['k'] * c), 3),
                     'preuve': {'document': p['document'], 'phrase': p['phrase'], 'seance_du_facteur': hc.jour(m['commune']).isoformat(),
                                'cours_mere': round(m['mere'], 2), 'cours_nouvelle': round(c, 2),
                                'mere_avant': [hc.jour(m['avant'][0]).isoformat(), round(m['avant'][1], 2)], 'mere_apres': [hc.jour(m['apres'][0]).isoformat(), round(m['apres'][1], 2)],
                                'observe_sans_marche': round(m['observe'], 3), 'regroupement_le_meme_jour': round(m['k'], 4) if m['k'] != 1 else None,
                                'confirmation_faible': m['facteur'] > 1 - TOLERANCE, 'hors_tolerance': round(m['ecart'], 3) if abs(m['ecart']) > TOLERANCE else None}}
            if len(liste) > 1 or m['k'] != 1:
                ligne['facteur_du_jour'] = round(m['facteur'], 3)
            societes.setdefault(symbole, []).append(ligne)
    return {s: sorted(l, key=lambda x: (x['date'], x['nouvelle'])) for s, l in sorted(societes.items())}, ecartees


def par_societe(chemin=FICHIER):
    """{symbole: [(jour, facteur)]} pour historique_cours.ajuster ; deux activités données le même jour n'ont qu'un facteur."""
    if not os.path.exists(chemin):
        return {}
    with open(chemin, encoding='utf-8') as f:
        d = json.load(f)['societes']
    return {s: sorted({x['date']: ((date.fromisoformat(x['date']) - hc.ORIGINE).days, x.get('facteur_du_jour', x['facteur'])) for x in l}.values()) for s, l in d.items()}


def garder(anciennes, nouvelles):
    """Une scission déjà prouvée ne disparaît pas parce que la SEC n'a pas répondu ce jour-là : elle reste telle qu'elle était. Le robot n'en retire
    jamais ; une ligne fausse se retire à la main."""
    res = {s: list(l) for s, l in nouvelles.items()}
    for s, l in anciennes.items():
        connues = {x['nouvelle'] for x in res.get(s, [])}
        res.setdefault(s, []).extend(x for x in l if x['nouvelle'] not in connues)
    return {s: sorted(l, key=lambda x: (x['date'], x['nouvelle'])) for s, l in sorted(res.items())}


def main():
    if sys.argv[1] == '--relecture':
        return relecture(sys.argv[2], sys.argv[3])
    dossier, archive = sys.argv[1], sys.argv[2]
    with open(os.path.join(dossier, 'titres.pickle'), 'rb') as f:
        titres = hc.sans_attente({c: hc.titre(*x) for c, x in pickle.load(f).items()})
    with open(os.path.join(RACINE, 'comptes-us.json'), encoding='utf-8') as f:
        base = json.load(f)['societes']
    cours = Cours(titres, base, archive)
    noms = Noms(base, cours.anciens)
    propositions, rates = chercher(cours, noms, src.declarations())
    societes, ecartees = prouver(cours, propositions, noms)
    if os.path.exists(FICHIER):
        with open(FICHIER, encoding='utf-8') as f:
            societes = garder(json.load(f)['societes'], societes)
    with open(FICHIER + '.tmp', 'w', encoding='utf-8') as f:
        json.dump({'version': 1, 'prepare_le': date.today().isoformat(), 'societes': societes, 'ecartees': ecartees + rates}, f, ensure_ascii=False, indent=1)
    os.replace(FICHIER + '.tmp', FICHIER)
    print(f'{len(propositions)} propositions ; {len(societes)} mères, {sum(map(len, societes.values()))} scissions ; {len(ecartees)} écartées sur les cours, {len(rates)} sans preuve lisible')


if __name__ == '__main__':
    main()
