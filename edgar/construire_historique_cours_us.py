"""Prépare le passé du cours des sociétés américaines : cours-paquets/00.json à 63.json (29/12/2026). Source : SEC, Fails-to-Deliver Data.

Une clôture par semaine sur dix ans, une toutes les quatre semaines avant, à l'échelle des actions d'aujourd'hui. Les règles sont dans historique_cours.py.
Refait en entier une fois par mois : une division d'actions change tout le passé d'une société.

    python3 edgar/construire_historique_cours_us.py                       # télécharge les fichiers de la SEC et l'archive des comptes
    python3 edgar/construire_historique_cours_us.py dossier archive.zip   # sans internet, sauf les anciens noms ; journal dans dossier/journal.json
"""
import json
import os
import pickle
import sys
import time
import urllib.error
from collections import Counter
from datetime import date

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
for d in (RACINE, ICI, os.path.join(RACINE, 'ia'), os.path.join(RACINE, 'marches')):
    sys.path.insert(0, d)
ARGUMENTS, sys.argv = sys.argv[1:], sys.argv[:1]  # construire_cours_us lit les siens
import construire_cours_us as cu  # noqa: E402
import crises  # noqa: E402
import historique_cours as hc  # noqa: E402
import nombre_actions as na  # noqa: E402
import prix_sec as px  # noqa: E402
import scissions as sci  # noqa: E402
from construire_societes_us import est_action  # noqa: E402
from decouper import PAQUETS, SUR, numero_paquet, ranger  # noqa: E402

DOSSIER, VERSION = os.path.join(RACINE, 'cours-paquets'), 1
SPY = '78462F103'        # le fonds qui suit le S&P 500, d'où viennent les crises
PREMIER = (2007, 2)      # année, trimestre : avant avril 2007, les fichiers n'ont pas de prix
# deux fichiers republiés par la SEC sous un autre nom
AILLEURS = {'cnsfails201910a': px.ADRESSE + 'cnsfails201910a_0.zip', 'cnsfails202308b': px.ADRESSE.replace('/data/', '/data/other/') + 'cnsfails202308b_0.zip'}
MINIMUM = 26             # semaines : une société cotée depuis moins de six mois n'a pas encore de courbe


def noms_de_fichiers(aujourdhui):
    """Tous les fichiers depuis PREMIER, du plus ancien au plus récent : un par trimestre jusqu'à juin 2009, puis deux par mois."""
    noms = []
    for an in range(PREMIER[0], aujourdhui.year + 1):
        if an == 2009:
            noms += ['cnsp_sec_fails_2009q1', 'cnsp_sec_fails_2009q2']
        if an < 2009:
            noms += [f'cnsp_sec_fails_{an}q{t}' for t in range(PREMIER[1] if an == PREMIER[0] else 1, 5)]
        else:
            noms += [f'cnsfails{an}{m:02d}{x}' for m in range(7 if an == 2009 else 1, 13) for x in 'ab' if (an, m) <= (aujourdhui.year, aujourdhui.month)]
    return noms


def fichiers_de_la_sec(aujourdhui):
    chemins, absents = [], []
    for nom in noms_de_fichiers(aujourdhui):
        c = os.path.join(ARGUMENTS[0], f'{nom}.zip') if ARGUMENTS else cu.fichier(f'{nom}.zip', AILLEURS.get(nom, f'{px.ADRESSE}{nom}.zip'))
        (chemins if c and os.path.exists(c) else absents).append(c if c and os.path.exists(c) else nom)
        if not ARGUMENTS:
            time.sleep(0.25)
    # les deux ou trois derniers ne sont pas encore parus ; un trou au milieu couperait toutes les courbes
    if len(absents) > 4 or [n for n in absents if n[8:14] < f'{aujourdhui.year - (aujourdhui.month < 4)}{(aujourdhui.month - 4) % 12 + 1:02d}']:
        raise SystemExit(f'fichiers de la SEC absents : {absents[:10]}')
    return chemins


def symboles(base):
    """[(symbole d'EDGAR, société)] : chaque catégorie d'actions a son cours (GOOGL et GOOG)."""
    for principal, v in sorted(base.items()):
        for s in [principal] + [x for x in v.get('autres', []) if est_action(principal, x) and x not in base]:
            if not cu.preference(s):
                yield s, v


def noms_connus(v, chercher):
    """Le nom d'aujourd'hui, et ceux que la société a déclarés avant (une demande à la SEC, seulement quand sa série s'arrête sans raison)."""
    if not chercher:
        return [v['nom']]
    try:
        return [v['nom']] + cu.anciens_noms(v['cik'])
    except SystemExit:
        return [v['nom']]


def construire(titres, base, rapports_de, journal, scissions=None):
    """`scissions` : {symbole de la société: [(jour, facteur)]} (scissions.par_societe)."""
    titres = hc.sans_attente(titres)
    index, fins = hc.par_symbole(titres), {}
    for c, t in titres.items():
        fins.setdefault(t.jours[-1], []).append(c)
    tot = min(t.jours[0] for t in titres.values())
    dernier = max(t.jours[-1] for t in titres.values())
    grille, res = hc.Grille(hc.jour(dernier)), {}
    spy = titres.get(SPY)
    grille.crises = crises.crises(list(zip(spy.jours, spy.cours))) if spy else []
    principaux, scissions = {v['cik']: s for s, v in base.items()}, scissions or {}
    for symbole, v in symboles(base):
        donnees = scissions.get(symbole) or scissions.get(principaux.get(v.get('cik')), [])
        suite = hc.chaine(symbole, [v['nom']], titres, index, fins, donnees)
        if suite and suite[-1][1] > tot + 60:  # la série commence après le début des fichiers : un ancien nom, peut-être
            suite = hc.chaine(symbole, noms_connus(v, True), titres, index, fins, donnees)
        if not suite:
            journal[symbole] = {'raison': 'aucun cours'}
            continue
        s = hc.serie(suite, titres)
        if hc.jour(dernier).toordinal() - hc.jour(s[-1][0]).toordinal() > hc.TROU:
            journal[symbole] = {'raison': f'plus de cours depuis le {hc.jour(s[-1][0])}'}
            continue
        # un certificat étranger (ADR) compte autrement ses actions : une division de l'action ne le touche pas, et ses rapports ne disent pas la sienne
        certificat = v.get('etranger') and px.genre(titres[suite[0][0]].noms[-1][2]) == 'certificat'
        ajustee, divisions, arret = hc.ajuster(s, [] if certificat else rapports_de(v), [a for _, a, _ in suite], [x for c, _, _ in suite for x in hc.CONNUES.get(c, [])], donnees)
        x = grille.ecrire(ajustee)
        journal[symbole] = {'titres': [(c, hc.jour(a).isoformat(), hc.jour(b).isoformat()) for c, a, b in suite], 'debut': hc.jour(ajustee[0][0]).isoformat(),
                            'divisions': [(hc.jour(j).isoformat(), round(k, 4), p) for j, k, p in divisions], 'arret': arret, 'points': len(x['c']) if x else 0}
        if x and grille.crises:  # le cours au premier et au dernier jour de chaque crise : la grille n'a, avant dix ans, qu'une semaine sur quatre
            x['k'] = [hc.arrondi(p) if (p := crises.proche(ajustee, j)) else None for crise in grille.crises for j in crise]
        dans_l_appli = symbole.replace('-', '.')
        if x and len(x['c']) >= MINIMUM and SUR.match(dans_l_appli):
            res[dans_l_appli] = x
    return grille, res


def publies(dossier=DOSSIER):
    res = {}
    for n in range(PAQUETS):
        chemin = os.path.join(dossier, f'{n:02d}.json')
        if os.path.exists(chemin):
            with open(chemin, encoding='utf-8') as f:
                res.update(json.load(f)['societes'])
    return res


def verifier(avant, apres):
    """Rien ne se remplace si des sociétés, ou beaucoup de leur passé, disparaissaient d'un mois à l'autre."""
    if not avant or os.environ.get('FORCER'):
        return
    perdues = [s for s in avant if s not in apres]
    courtes = [s for s in avant if s in apres and len(apres[s]['c']) < 0.8 * len(avant[s]['c'])]
    if len(perdues) > max(60, 0.03 * len(avant)) or len(courtes) > 0.03 * len(avant):
        raise SystemExit(f'{len(perdues)} sociétés perdues (ex. {perdues[:8]}), {len(courtes)} raccourcies (ex. {courtes[:8]}) : rien n’est remplacé')


def main():
    aujourdhui = date.today()
    memoire = os.path.join(ARGUMENTS[0] if ARGUMENTS else cu.CACHE, 'titres.pickle')  # marches/construire_marches.py la relit
    if os.path.exists(memoire):
        with open(memoire, 'rb') as f:
            titres = {c: hc.titre(*x) for c, x in pickle.load(f).items()}
    else:
        titres = hc.lire(fichiers_de_la_sec(aujourdhui))
        with open(memoire, 'wb') as f:
            pickle.dump({c: (t.jours, t.cours, t.noms) for c, t in titres.items()}, f)
    print(f'{len(titres)} titres, {sum(len(t.jours) for t in titres.values())} clôtures', flush=True)
    with open(os.path.join(RACINE, 'comptes-us.json')) as f:
        base = json.load(f)['societes']
    archive = ARGUMENTS[1] if ARGUMENTS else cu.archive()
    rapports = {}
    for cik, d in cu.lire_societes(archive, {v['cik']: cu.numeros(v) for v in base.values()}):
        # de chaque rapport, seulement ses nombres d'actions : toute l'archive ne tient pas en mémoire
        rapports[cik] = sorted(({'depot': x['depot'], 'faits': f} for x in d.values() if (f := {k: n for k, n in x['faits'].items() if k[0] in na.MOYEN_DILUE or k[0] == na.AU_BILAN})), key=lambda x: x['depot'])
    journal = {}
    grille, res = construire(titres, base, lambda v: rapports.get(v['cik'], []), journal, sci.par_societe())
    verifier(publies(), res)
    paquets = {f'{n:02d}.json': {'version': VERSION, 'source': 'SEC, Fails-to-Deliver Data', **grille.entete(), 'crises': [[hc.jour(j).isoformat() for j in x] for x in grille.crises], 'societes': {}} for n in range(PAQUETS)}
    for s in sorted(res):
        paquets[f'{numero_paquet(s):02d}.json']['societes'][s] = res[s]
    ranger(DOSSIER, paquets)
    if ARGUMENTS:
        with open(os.path.join(ARGUMENTS[0], 'journal.json'), 'w') as f:
            json.dump(journal, f, ensure_ascii=False)
    arrets = Counter((j.get('arret') or j.get('raison') or 'aucun').split(' du ')[0].split(' avant ')[0].split(' depuis ')[0].lstrip('0123456789 ') for j in journal.values())
    ans = Counter(min(18, len(x['c']) // 52) for x in res.values())
    print(f'{len(res)} cours, {sum(len(x["c"]) for x in res.values())} points, {sum(os.path.getsize(os.path.join(DOSSIER, n)) for n in os.listdir(DOSSIER)) / 1e6:.1f} Mo ; arrêts : {dict(arrets)} ; rangs/52 : {dict(sorted(ans.items()))}')


if __name__ == '__main__':
    main()
