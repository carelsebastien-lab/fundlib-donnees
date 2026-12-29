"""Chiffre d'affaires et résultat net d'avant les fichiers balisés (avant 2009), lus dans les rapports annuels déposés à la SEC (29/12/2026).

Un 10-K montre cinq exercices (« Selected Financial Data »). On part des exercices que l'on a déjà et on remonte : une ligne d'un tableau
n'est gardée que si TOUS ses exercices déjà connus sont d'accord à 1 % avec ce que l'on a (au moins un), à la même unité sur toute la ligne.
Ses exercices plus anciens sont alors ajoutés, et servent à leur tour de preuve pour le rapport précédent. Au moindre doute (désaccord,
deux lignes prouvées qui ne disent pas la même chose) la case reste vide. Aucun chiffre n'est calculé ni estimé.

Sortie : edgar/historique_ancien.json, symbole -> {cik, arret, exercices: [{fin, ca_m, net_m, ca_doc, net_doc, ...}]}.

    python3 edgar/historique_ancien.py --cache DOSSIER [--echantillon 60] [--graine 29122026] [--masquer 2012] [--sortie F]

--masquer AN : essai à l'aveugle ; les exercices connus avant AN sont cachés, puis comparés à ce que le programme retrouve.
"""
import argparse
import collections
import gzip
import html
import http.client
import json
import os
import random
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = 'Fundlib fundlib.patrimoine@gmail.com'
FORMES = {'10-K', '10-K405', '10-KT'}
METRIQUES = ('ca', 'net')
TOLERANCE = 0.01
PLUS_ANCIEN = 1993


# --- Télécharger ----------------------------------------------------------------------------------------------------------

_verrou, _prochain = threading.Lock(), [0.0]


def _tour(intervalle=0.34):
    """3 demandes par seconde au plus, tous fils confondus."""
    with _verrou:
        t = max(time.monotonic(), _prochain[0])
        _prochain[0] = t + intervalle
    time.sleep(max(0, t - time.monotonic()))


class Refus(Exception):
    pass


def demander(url):
    for essai in range(5):
        _tour()
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Encoding': 'gzip'})
            with urllib.request.urlopen(req, timeout=90) as r:
                d = r.read()
                return gzip.decompress(d) if r.headers.get('Content-Encoding') == 'gzip' else d
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return b''
            if e.code == 403:
                raise Refus(url)
            if essai == 4:
                raise
        except (OSError, http.client.HTTPException, EOFError):
            if essai == 4:
                raise
        time.sleep(5 * (essai + 1))


def utiles(brut):
    """D'un dépôt complet (.txt), l'en-tête et les seuls documents 10-K, EX-13 et EX-27."""
    morceaux = brut.split(b'<DOCUMENT>')
    gardes = [morceaux[0][:3000]]
    for m in morceaux[1:]:
        t = re.match(rb'\s*<TYPE>([^\s<]+)', m)
        if t and re.match(rb'(10-K|EX-13|EX-27|EX-99\.?13)', t.group(1)):
            gardes.append(m)
    return b'<DOCUMENT>'.join(gardes) if len(morceaux) > 1 else brut


class Cache:
    def __init__(self, dossier, hors_ligne=False):
        self.dossier, self.hors_ligne = dossier, hors_ligne
        os.makedirs(dossier, exist_ok=True)

    def lire(self, nom, url, filtre=None):
        chemin = os.path.join(self.dossier, nom + '.gz')
        if os.path.exists(chemin):
            with gzip.open(chemin, 'rb') as f:
                return f.read()
        if self.hors_ligne:
            raise FileNotFoundError(nom)
        d = demander(url)
        if filtre:
            d = filtre(d)
        tmp = f'{chemin}.{threading.get_ident()}.partiel'
        with gzip.open(tmp, 'wb', compresslevel=4) as f:
            f.write(d)
        os.replace(tmp, chemin)
        return d


# --- La liste des rapports annuels -----------------------------------------------------------------------------------------

def rang(fin):
    return (date.fromisoformat(fin) - timedelta(days=15)).year


def rapports_annuels(cache, cik):
    d = json.loads(cache.lire(f'sub-{cik}', f'https://data.sec.gov/submissions/CIK{cik:010d}.json') or b'{}')
    if not d:
        return []
    paquets = [d['filings']['recent']]
    for f in d['filings'].get('files', []):
        if f['filingFrom'] < '2015-01-01':
            paquets.append(json.loads(cache.lire(f['name'][:-5], 'https://data.sec.gov/submissions/' + f['name'])))
    res = []
    for p in paquets:
        for i, forme in enumerate(p['form']):
            if forme in FORMES and p['filingDate'][i] < '2015-01-01':
                fin = p['reportDate'][i]
                if not fin:  # sans date de clôture : repère pour choisir le document ; la vraie est lue dans son en-tête
                    fin = (date.fromisoformat(p['filingDate'][i]) - timedelta(days=90)).isoformat()
                res.append({'cik': cik, 'accn': p['accessionNumber'][i], 'fin': fin, 'sure': bool(p['reportDate'][i]),
                            'depot': p['filingDate'][i], 'doc': p['primaryDocument'][i], 'taille': p['size'][i], 'an': rang(fin)})
    return res


def documents(cache, r):
    """Rend, un à un, (adresse, texte) des pièces d'un rapport : le 10-K d'abord, l'annexe 13 (rapport aux actionnaires) ensuite."""
    base = f"https://www.sec.gov/Archives/edgar/data/{r['cik']}/{r['accn'].replace('-', '')}/"
    if r['taille'] < 3_000_000 or not r['doc']:
        url = f"https://www.sec.gov/Archives/edgar/data/{r['cik']}/{r['accn']}.txt"
        yield url, cache.lire(f"{r['accn']}", url, utiles).decode('utf-8', 'replace')
        return
    url = base + r['doc']
    yield url, cache.lire(f"{r['accn']}-principal", url).decode('utf-8', 'replace')
    index = cache.lire(f"{r['accn']}-index", base + r['accn'] + '-index.htm').decode('utf-8', 'replace')
    for ligne in re.findall(r'<tr[^>]*>(.*?)</tr>', index, re.S):
        if re.search(r'>\s*EX-13[.\d]*\s*<', ligne):
            lien = re.search(r'href="([^"]+\.(?:htm|txt))"', ligne)
            if lien:
                u = 'https://www.sec.gov' + lien.group(1).replace('/ix?doc=', '')
                yield u, cache.lire(f"{r['accn']}-ex13-{lien.group(1).rsplit('/', 1)[-1]}", u).decode('utf-8', 'replace')


# --- Lire les tableaux ----------------------------------------------------------------------------------------------------

def lignes_de(texte):
    """Le document en lignes, une par rangée de tableau ; les cellules séparées par deux espaces."""
    if re.search(r'<tr[\s>]', texte, re.I):
        t = re.sub(r'\s+', ' ', texte)
        t = re.sub(r'</tr\s*>|<table[^>]*>|</table\s*>', '\n', t, flags=re.I)
        t = re.sub(r'</t[dh]\s*>', '  ', t, flags=re.I)
        # hors des tableaux, un paragraphe fait une ligne ; dans une rangée il ne coupe pas
        morceaux = t.split('\n')
        t = '\n'.join(m if re.search(r'<t[dh][\s>]', m, re.I) else re.sub(r'</p\s*>|<br[^>]*>|</div\s*>', '\n', m, flags=re.I)
                      for m in morceaux)
    else:
        t = texte
    t = re.sub(r'<[^>\n]*>', '', t)
    t = html.unescape(t)
    t = t.replace('\xa0', ' ').replace('\u200b', '').replace('\x97', '—').replace('\x96', '—').replace('–', '—').replace('−', '-')
    return [l.rstrip() for l in t.split('\n') if l.strip()]


_MOIS = r'(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec)\.?'
_AN = r'(?<![\d,.$/])(19[89]\d|20[01]\d)(?![\d,]|\.\d)'


def entete(ligne):
    """Les années d'un en-tête de colonnes (au moins trois, qui se suivent, dans un sens ou dans l'autre) ; None sinon."""
    l = re.sub(_MOIS + r'\s*\d{1,2}\s*,?', ' ', ligne, flags=re.I)
    l = re.sub(r'\b\d{1,2}/\d{1,2}/(\d\d)\b', lambda m: (' 19' if m.group(1) > '50' else ' 20') + m.group(1) + ' ', l)
    l = re.sub(r'\(\s*[0-9a-z]{1,2}\s*\)', ' ', l)
    ans = [int(x) for x in re.findall(_AN, l)]
    if len(ans) < 3:
        return None
    pas = ans[1] - ans[0]
    if abs(pas) != 1 or any(b - a != pas for a, b in zip(ans, ans[1:])):
        return None
    reste = re.sub(_AN, ' ', l)
    if len(' '.join(reste.split())) > 90:
        return None
    return ans


_NOMBRE = re.compile(r'\(\s*\$?\s*(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s*\)?|-?\s?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\)?|(?<![\w-])(?:—+|--+|-(?=\s|$)|N/?A\b|NM\b)')


def decouper_ligne(ligne, n):
    """(libellé, [n valeurs ou None]) d'une rangée ; None si elle n'a pas exactement n colonnes de nombres."""
    l = re.sub(r'\.{2,}|(?:\. ){2,}|_{2,}', '  ', ligne)
    l = re.sub(r'\$', ' ', l)
    m = re.search(r'(?:^|\s)(\(?\s*-?\d|—|--|-\s|N/A)', l)
    if not m:
        return None
    libelle, reste = l[:m.start()], l[m.start():]
    if '%' in reste:
        return None
    trouves = list(_NOMBRE.finditer(reste))
    if len(' '.join(_NOMBRE.sub(' ', reste).replace(')', ' ').replace('*', ' ').split())) > 12:
        return None  # du texte entre les nombres : une phrase
    mots = [t.group() for t in trouves]
    # les renvois de note « (1) » collés au libellé ou aux nombres
    while len(mots) > n and re.fullmatch(r'\(\s*\d\s*\)', mots[0]):
        mots.pop(0)
    if len(mots) > n:
        sans = [x for x in mots if not re.fullmatch(r'\(\s*\d\s*\)', x)]
        if len(sans) == n:
            mots = sans
    if len(mots) != n:
        return None
    valeurs = []
    for x in mots:
        if not re.search(r'\d', x):
            valeurs.append(None)
            continue
        v = float(re.sub(r'[^\d.]', '', x))
        valeurs.append(-v if x.lstrip().startswith(('(', '-')) else v)
    return libelle, valeurs


def net_libelle(s):
    return ' '.join(re.sub(r'\(\s*(?:[0-9]{1,2}|[a-z])\s*\)|\*|:', ' ', s.lower()).replace(',', ' ').split())


_RESULTAT = r'(?:income|earnings|loss|income \(loss\)|earnings \(loss\)|\(loss\) income|\(loss\) earnings|loss \(income\)|\(loss\)/income|income/\(loss\)|income \(losses\))'
_NET = re.compile(r'^(?:consolidated )?net ' + _RESULTAT + r'(?: \(loss\))?(?: for the (?:year|period))?(?P<a> attributable to .{2,60})?$')
_CA = re.compile(r'^(?P<t>total )?(?:consolidated )?(?:net )?(?:operating )?(?:revenues?|sales)(?: net)?'
                 r'(?:(?: and| &) (?:other )?(?:net )?(?:operating |service )?(?:revenues?|sales|income))?'
                 r'(?: from (?:services|operations))?(?: net of interest expense)?(?: net)?$')


def metrique(libelle):
    """('ca' | 'net', priorité) d'un libellé de rangée ; None s'il ne dit ni l'un ni l'autre sans ambiguïté."""
    s = net_libelle(libelle)
    m = _NET.match(s)
    if m:
        if re.search(r'per |non-?controlling|minority|before|continuing|discontinued|pro ?forma|common|share', m.group('a') or ''):
            return None
        return 'net', 2 if m.group('a') else 1
    m = _CA.match(s)
    if m:
        return 'ca', 2 if m.group('t') else 1
    return None


def rangees(texte):
    """[(années, métrique, priorité, libellé, valeurs)] de tous les tableaux à en-tête d'années du document."""
    lignes = lignes_de(texte)
    res, ans, depuis, avant = [], None, 0, ''
    for l in lignes:
        a = entete(l)
        if a:
            ans, depuis, avant = a, 0, ''
            continue
        if ans is None:
            continue
        depuis += 1
        if depuis > 45 or re.search(r'pro ?forma|quarter|unaudited pro', l, re.I) and not re.search(r'\d{2}', l):
            ans = None
            continue
        d = decouper_ligne(l, len(ans))
        if d is None:
            avant = l.strip() if len(l.strip()) < 70 and not re.search(r'\d{3}', l) else ''
            continue
        libelle = d[0]
        m = metrique(libelle)
        if m is None and avant and not avant.endswith(':'):  # un libellé sur deux lignes
            libelle = avant + ' ' + libelle
            m = metrique(libelle)
        avant = ''
        if m:
            res.append((ans, m[0], m[1], net_libelle(libelle), d[1]))
    return res


# --- Prouver et remonter ---------------------------------------------------------------------------------------------------

def accord(x, y, part=TOLERANCE):
    return abs(x - y) <= part * abs(y)


def prouver(rangee, connus, an_rapport):
    """Une rangée d'un rapport dont le dernier exercice est `an_rapport`, contre {métrique: {an: valeur en millions}}.

    Renvoie (métrique, {an nouveau: valeur en millions}, {an commun: (valeur lue, connue)}, multiplicateur) si tous les exercices
    communs sont d'accord à la même unité ; ('desaccord', …) sinon ; None si rien ne permet de juger."""
    ans, met, _, _, valeurs = rangee
    decalage = max(ans) - an_rapport
    if decalage not in (0, -1):
        return None
    serie = {a - decalage: v for a, v in zip(ans, valeurs) if v is not None}
    communs = [a for a in serie if a in connus[met] and abs(connus[met][a]) >= 0.1]
    if not communs:
        return None
    # unité : unités, milliers ou millions de dollars -> millions
    for k in (1e-6, 1e-3, 1.0):
        if all(accord(serie[a] * k, connus[met][a]) for a in communs):
            if any(len(re.sub(r'\D', '', f'{serie[a]:.0f}')) < 2 for a in communs):
                return None  # un seul chiffre : trop peu pour prouver quoi que ce soit
            return (met, {a: serie[a] * k for a in serie if a not in connus[met]},
                    {a: (serie[a] * k, connus[met][a]) for a in communs}, k)
    return 'desaccord', met, communs


def apports(rs, connus, an_rapport):
    """Ce qu'un document ajoute : ({(métrique, an): (valeur, libellé, communs)}, métriques en désaccord, conflits)."""
    preuves, desaccords = [], set()
    for r in rs:
        p = prouver(r, connus, an_rapport)
        if p is None:
            continue
        if p[0] == 'desaccord':
            desaccords.add(p[1])
        else:
            preuves.append((r, p))
    cases = {}
    for r, (met, neufs, communs, _) in preuves:
        for a, v in neufs.items():
            cases.setdefault((met, a), []).append((v, r[3], sorted(communs), len(communs), r[2]))
    res, conflits = {}, 0
    for cle, l in cases.items():
        l.sort(key=lambda x: (-x[3], -x[4]))
        if all(accord(x[0], l[0][0]) for x in l):
            res[cle] = (l[0][0], l[0][1], l[0][2])
        else:
            conflits += 1
    return res, desaccords - {r[1] for r, _ in preuves}, conflits


def decaler(fin, k):
    """La même date k années plus tôt (fin de mois gardée)."""
    d = date.fromisoformat(fin)
    fin_de_mois = (d + timedelta(days=1)).month != d.month
    if fin_de_mois:
        return (date(d.year - k, d.month % 12 + 1, 1) + timedelta(days=-1)).replace(year=d.year - k).isoformat() if d.month < 12 \
            else date(d.year - k, 12, 31).isoformat()
    return date(d.year - k, d.month, min(d.day, 28) if d.month == 2 else d.day).isoformat()


def remonter(connus, raps, lire):
    """connus : {métrique: {an: valeur}} ; raps : rapports annuels ; lire(rapport) rend des (adresse, rangées, date de clôture)."""
    connus = {m: dict(connus[m]) for m in METRIQUES}
    nouveaux, essayes, journal = {}, set(), {'desaccords': set(), 'conflits': 0, 'documents': 0}
    while True:
        bases = [min(connus[m]) for m in METRIQUES if connus[m]]
        if not bases:
            break
        gagne = False
        for base in sorted(set(bases)):
            if base <= PLUS_ANCIEN:
                continue
            for ecart in (1, 2, 0, 3):
                for r in [r for r in raps if r['an'] == base + ecart and r['accn'] not in essayes]:
                    essayes.add(r['accn'])
                    for url, rs, fin in lire(r):
                        journal['documents'] += 1
                        cases, des, conf = apports(rs, connus, rang(fin))
                        journal['desaccords'] |= des
                        journal['conflits'] += conf
                        for (met, a), (v, libelle, communs) in cases.items():
                            # seulement en remontant : un trou entre deux exercices connus n'est pas notre affaire
                            if a < PLUS_ANCIEN or a >= min(connus[met]) or a in connus[met]:
                                continue
                            connus[met][a] = v
                            nouveaux[met, a] = {'v': round(v, 3), 'doc': url, 'depot': r['depot'], 'libelle': libelle,
                                                'communs': communs, 'fin_doc': fin}
                            gagne = True
                        if gagne:
                            break
                    if gagne:
                        break
                if gagne:
                    break
            if gagne:
                break
        if not gagne:
            break
    return nouveaux, journal


def fin_du_document(texte, r):
    m = re.search(r'CONFORMED PERIOD OF REPORT:\s*(\d{4})(\d\d)(\d\d)', texte[:3000])
    if m and not r['sure']:
        return '-'.join(m.groups())
    return r['fin']


def exercices(nouveaux, raps, fins_connues=()):
    """Les nouveaux exercices, du plus ancien au plus récent. La date de clôture est celle du rapport de cet exercice ; à défaut,
    celle du rapport lu, ramenée à l'année voulue (marquée « fin_deduite »)."""
    par_an = {}
    for r in sorted(raps, key=lambda r: r['depot']):
        if r['sure']:
            par_an.setdefault(r['an'], r['fin'])
    existantes = {rang(f): f for f in fins_connues}
    res = []
    for a in sorted({a for _, a in nouveaux}):
        e = {}
        cases = {m: nouveaux.get((m, a)) for m in METRIQUES}
        c = cases['ca'] or cases['net']
        fin = existantes.get(a)
        if fin:
            e['ligne_existante'] = True  # nous avons déjà l'exercice, sans ce chiffre
        else:
            fin = par_an.get(a)
        if not fin:
            fin = decaler(c['fin_doc'], rang(c['fin_doc']) - a)
            e['fin_deduite'] = True
        e['fin'] = fin
        for m in METRIQUES:
            x = cases[m]
            e[m + '_m'] = x['v'] if x else None
            if x:
                e[m + '_doc'], e[m + '_libelle'], e[m + '_communs'] = x['doc'], x['libelle'], x['communs']
        res.append(e)
    return res


# --- Les dates de clôture -------------------------------------------------------------------------------------------------

def date_impossible(r):
    """La SEC donne parfois la date du dépôt pour celle de la clôture (Caterpillar 2005) : aucun 10-K n'est déposé dans les 15 jours."""
    return (date.fromisoformat(r['depot']) - date.fromisoformat(r['fin'])).days < 15


def mois_habituel(fin, fins_connues):
    """La date retombe, à dix jours près, sur le jour de clôture le plus fréquent des exercices déjà connus."""
    if not fins_connues:
        return False
    jours = [date.fromisoformat(f).timetuple().tm_yday for f in fins_connues]
    ecart = lambda a, b: min(abs(a - b), 365 - abs(a - b))
    habituel = max(jours, key=lambda j: sum(ecart(j, k) <= 10 for k in jours))
    return ecart(date.fromisoformat(fin).timetuple().tm_yday, habituel) <= 10


def finaliser(res, raps, fins_connues, compte):
    """Les exercices d'une société au format publié : [{fin, devise, ca_m, net_m, preuve}]. Aucun téléchargement.

    - une valeur lue dans un rapport dont la SEC donne une date impossible est retirée (l'année n'est pas sûre) ;
    - une date impossible est remplacée par celle déduite du rapport lu ;
    - une date déduite qui ne retombe pas sur le mois de clôture habituel fait retirer l'exercice."""
    par_accn = {r['accn'].replace('-', ''): r for r in raps}

    def rapport(url):
        p = url.split('/')
        return par_accn.get(p[-1][:-4].replace('-', '') if re.fullmatch(r'\d{10}-\d\d-\d{6}\.txt', p[-1]) else p[-2])

    fausses = {r['fin'] for r in raps if date_impossible(r)}
    sortie = []
    for e in res['exercices']:
        preuve, valeurs = {}, {}
        for m in METRIQUES:
            valeurs[m] = e[m + '_m']
            if valeurs[m] is None:
                continue
            r = rapport(e[m + '_doc'])
            if r is None or date_impossible(r):
                valeurs[m] = None
                compte['valeurs d\'un rapport à date impossible'] += 1
                continue
            preuve[m] = {'doc': e[m + '_doc'], 'libelle': e[m + '_libelle'], 'communs': e[m + '_communs']}
        if not preuve:
            compte['exercices vidés'] += 1
            continue
        fin, deduite = e['fin'], e.get('fin_deduite', False)
        if fin in fausses and not e.get('ligne_existante'):
            r = rapport(next(iter(preuve.values()))['doc'])
            fin, deduite = decaler(r['fin'], rang(r['fin']) - rang(fin)), True
            compte['dates de la SEC impossibles, redéduites'] += 1
        if deduite:
            compte['dates déduites'] += 1
            if not mois_habituel(fin, fins_connues):
                compte['dates déduites retirées (mois de clôture)'] += 1
                continue
            preuve['fin_deduite'] = True
        if sortie and (date.fromisoformat(fin) - date.fromisoformat(sortie[-1]['fin'])).days < 300:
            compte['exercices trop proches du précédent, retirés'] += 1
            continue
        if e.get('ligne_existante'):
            preuve['ligne_existante'] = True
        sortie.append({'fin': fin, 'devise': 'USD', 'ca_m': valeurs['ca'], 'net_m': valeurs['net'], 'preuve': preuve})
    return sortie


def ecrire(chemin, cache, toutes, res):
    """Écrit la sortie à partir des résultats de la lecture ; ne lit que ce qui est en cache."""
    hors_ligne = Cache(cache.dossier, hors_ligne=True)
    compte, sortie = collections.Counter(), {}
    for n, r in sorted(res.items()):
        if not r['exercices']:
            continue
        s = toutes[n]
        raps = [x for cik in (s['cik'], s['ancien']) if cik for x in rapports_annuels(hors_ligne, cik)]
        ex = finaliser(r, raps, s['fins'], compte)
        if ex:
            sortie[n] = ex
    with open(chemin, 'w') as f:
        json.dump({'source': 'SEC EDGAR, rapports annuels (10-K), tableaux pluriannuels', 'prepare_le': date.today().isoformat(),
                   'societes': sortie}, f, ensure_ascii=False, separators=(',', ':'))
    ex = [e for l in sortie.values() for e in l]
    print('sociétés gagnantes %d, exercices %d, ca %d, net %d' % (
        len(sortie), len(ex), sum(e['ca_m'] is not None for e in ex), sum(e['net_m'] is not None for e in ex)))
    print(dict(compte))


# --- Les sociétés ----------------------------------------------------------------------------------------------------------

def societes():
    """{symbole: {cik, anciens, connus, premiere_fin}} : les sociétés dont le premier exercice est clos de 2007 à 2010."""
    with open(os.path.join(RACINE, 'comptes-us.json')) as f:
        comptes = json.load(f)['societes']
    histo = {}
    dossier = os.path.join(RACINE, 'historique-paquets')
    for n in sorted(os.listdir(dossier)):
        with open(os.path.join(dossier, n)) as f:
            p = json.load(f)
        col = p['colonnes']
        for k, s in p['societes'].items():
            if s['source'] == 'edgar':
                histo[k] = [dict(zip(col, l)) for l in s['exercices']]
    res = {}
    for symbole, s in sorted(comptes.items()):
        l = histo.get(symbole.replace('-', '.'))
        if not l or not 2007 <= int(l[0]['fin_exercice'][:4]) <= 2010:
            continue
        connus = {m: {rang(x['fin_exercice']): x[m + '_m'] for x in l if x.get(m + '_m') is not None} for m in METRIQUES}
        res[symbole] = {'cik': s['cik'], 'ancien': s.get('ancien_cik'), 'connus': connus, 'fins': [x['fin_exercice'] for x in l]}
    return res


def traiter(cache, s, masquer=None):
    connus = s['connus']
    if masquer:
        connus = {m: {a: v for a, v in connus[m].items() if a >= masquer} for m in METRIQUES}
    raps = []
    for cik in [s['cik'], s['ancien']]:
        if cik:
            raps += rapports_annuels(cache, cik)

    def lire(r):
        for url, texte in documents(cache, r):
            yield url, rangees(texte), fin_du_document(texte, r)

    nouveaux, journal = remonter(connus, raps, lire)
    ex = exercices(nouveaux, raps, () if masquer else s['fins'])
    plus_vieux = min((r['an'] for r in raps), default=None)
    res = {'cik': s['cik'], 'documents': journal['documents'], 'rapports': len(raps), 'premier_rapport': plus_vieux,
           'conflits': journal['conflits'], 'desaccords': sorted(journal['desaccords']), 'exercices': ex}
    if masquer:
        res['essai'] = [(m, a, x['v'], s['connus'][m][a]) for (m, a), x in sorted(nouveaux.items()) if a in s['connus'][m]]
        res['essai_docs'] = [nouveaux[m, a]['doc'] for (m, a) in sorted(nouveaux) if a in s['connus'][m]]
    return res


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--cache', required=True)
    p.add_argument('--echantillon', type=int)
    p.add_argument('--graine', type=int, default=29122026)
    p.add_argument('--masquer', type=int)
    p.add_argument('--fils', type=int, default=6)
    p.add_argument('--minutes', type=float, default=8.5, help='au-delà, on s\'arrête proprement ; relancer pour reprendre')
    p.add_argument('--sortie', default=os.path.join(RACINE, 'edgar', 'historique_ancien.json'))
    p.add_argument('--finaliser', action='store_true', help='ne rien télécharger : écrire la sortie d\'après les résultats déjà là')
    p.add_argument('--refaire', action='store_true', help='relire les documents déjà en cache (le programme a changé)')
    a = p.parse_args()
    toutes = societes()
    noms = sorted(toutes)
    if a.echantillon:
        noms = sorted(random.Random(a.graine).sample(noms, a.echantillon))
    cache = Cache(a.cache)
    dres = os.path.join(a.cache, f'res-{a.masquer or "plein"}')
    os.makedirs(dres, exist_ok=True)
    chemin = lambda n: os.path.join(dres, n + '.json')
    afaire = [] if a.finaliser else [n for n in noms if a.refaire or not os.path.exists(chemin(n))]
    print(f'{len(toutes)} sociétés visées, {len(noms)} demandées, {len(afaire)} à faire', flush=True)
    fin, stop = time.monotonic() + a.minutes * 60, threading.Event()

    def une(n):
        if stop.is_set() or time.monotonic() > fin:
            return
        try:
            r = traiter(cache, toutes[n], a.masquer)
        except Refus as e:
            stop.set()
            print('REFUS de la SEC, arrêt :', e, flush=True)
            return
        except Exception as e:  # une société illisible ne doit pas arrêter les autres ; elle sera reprise
            print(f'{n} : {type(e).__name__} {e}', flush=True)
            return
        with open(chemin(n), 'w') as f:
            json.dump(r, f, ensure_ascii=False)

    with ThreadPoolExecutor(a.fils) as ex:
        for i, _ in enumerate(as_completed([ex.submit(une, n) for n in afaire])):
            if i % 100 == 99:
                print(f'{i + 1}/{len(afaire)}', flush=True)
    res = {}
    for n in noms:
        if os.path.exists(chemin(n)):
            with open(chemin(n)) as f:
                res[n] = json.load(f)
    print(f'{len(res)}/{len(noms)} traitées')
    ecrire(a.sortie, cache, toutes, res)
    if a.masquer:
        t = [x for r in res.values() for x in r['essai']]
        for m in METRIQUES:
            s = [x for x in t if x[0] == m]
            print(f'essai aveugle {m} : {len(s)} comparés, {sum(accord(x[2], x[3]) for x in s)} d\'accord à 1 %')


if __name__ == '__main__':
    main()
