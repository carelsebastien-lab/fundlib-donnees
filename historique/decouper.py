"""L'historique des comptes, rangé pour l'appli : historique-paquets/00.json à 63.json (24/12/2026).

Un paquet porte environ 90 sociétés, avec tous leurs exercices lus. L'appli demande un numéro de paquet, jamais le symbole
de la société affichée : GitHub ne peut pas savoir laquelle est lue (comme analyses-paquets/).

    python3 historique/decouper.py us       # d'après .cache/historique-us.json, écrit par les deux robots d'EDGAR
    python3 historique/decouper.py europe   # d'après comptes-europe.json
    python3 historique/decouper.py deux-places  # d'après comptes-deux-places.json et les paquets d'EDGAR déjà rangés
    python3 historique/decouper.py anciens  # les seuls exercices d'avant les fichiers lisibles, ajoutés à ce qui est publié

Chaque appel ne remplace que ses sociétés : les autres gardent ce qui est publié. À lancer sur la dernière version du dépôt,
juste avant de publier.

Le nombre d'actions et la dilution n'y sont pas : les nombres publiés il y a dix ans ne tiennent pas compte des divisions
d'actions faites depuis, et la courbe serait fausse.
"""
import importlib.util
import json
import os
import sys
from datetime import date

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
from comptes_communs import chemin_historique  # noqa: E402

# le même numéro de paquet que les analyses, donc le même calcul que l'appli ; chargé par son chemin (il a le même nom que celui-ci)
_spec = importlib.util.spec_from_file_location('decouper_analyses', os.path.join(RACINE, 'ia', 'decouper.py'))
_analyses = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_analyses)
PAQUETS, SUR, numero_paquet, ranger = _analyses.PAQUETS, _analyses.SUR, _analyses.numero_paquet, _analyses.ranger

DOSSIER = 'historique-paquets'
VERSION = 1
COLONNES = ['fin_exercice', 'ca_m', 'net_m', 'fcf_m', 'roic', 'roe', 'marge', 'marge_brute', 'marge_ebitda', 'marge_fcf',
            'croissance', 'dette', 'liquidite', 'distribution']
# Au-delà de 2 % de sociétés ou d'exercices en moins qu'à la dernière publication, rien n'est écrit.
TOLERANCE = 0.02


def symboles_de_l_appli(symbole, autres, societes, source):
    """[(symbole lu, symbole de l'appli)] sous lesquels une société est rangée ; societes : les symboles qui ont leur propre société."""
    res = []
    for nom in [symbole] + autres:
        dans_l_appli = nom.replace('-', '.') if source == 'edgar' else nom
        if SUR.match(dans_l_appli) and (nom == symbole or nom not in societes):
            res.append((nom, dans_l_appli))
    return res


def choisir(fichier, source):
    """{symbole: {'source', 'devise', 'exercices'}} : les colonnes de l'historique, une ligne par exercice ; une ligne vide est
    retirée. Une société cotée sous plusieurs symboles (GOOGL, GOOG) est rangée sous chacun.

    Le symbole est celui de l'appli et des analyses (BRK-B à EDGAR, BRK.B dans l'appli) : l'appli demande alors deux fois le
    même numéro de paquet, et deux numéros différents ne disent rien de plus de la société affichée."""
    rang = [fichier['colonnes'].index(c) if c in fichier['colonnes'] else None for c in COLONNES]
    res = {}
    for symbole, s in fichier['societes'].items():
        lignes = [[l[i] if i is not None else None for i in rang] for l in s['exercices']]
        lignes = [l for l in lignes if any(x is not None for x in l[1:])]
        for nom, dans_l_appli in symboles_de_l_appli(symbole, s.get('autres', []), fichier['societes'], source):
            if lignes:
                res[dans_l_appli] = {'source': source, 'devise': s.get('devise'), 'exercices': lignes}
                # les exercices pris dans le rapport de l'année suivante (retraités) : l'appli peut le dire
                if redonnes := [f for f in s.get('redonnes', []) if f in {l[0] for l in lignes}]:
                    res[dans_l_appli]['redonnes'] = redonnes
    return res


def anciens(source):
    """{symbole de l'appli: (devise, {fin d'exercice: (chiffre d'affaires, résultat net)})} : les exercices d'avant les fichiers lisibles par une machine
    (29/12/2026), relevés une fois dans des documents officiels et gardés tels quels. Leurs règles et leurs preuves sont dans les fichiers qui les relèvent."""
    fichiers = {'esef': [('esef', 'historique_france.json'), ('esef', 'historique_pluriannuel.json')], 'edgar': [('edgar', 'historique_ancien.json')]}[source]
    societes = {}
    for morceaux in fichiers:
        chemin = os.path.join(RACINE, *morceaux)
        if os.path.exists(chemin):
            with open(chemin, encoding='utf-8') as f:
                societes.update(json.load(f)['societes'])
    res = {}
    for symbole, lignes in societes.items():
        nom = symbole.replace('-', '.') if source == 'edgar' else symbole
        res[nom] = (lignes[0]['devise'], {x['fin']: (x['ca_m'], x['net_m']) for x in lignes if x['ca_m'] is not None or x['net_m'] is not None})
    return res


def completer(societes, vieux, memes=None):
    """Ajoute à une société déjà dans les paquets ses exercices plus anciens, dans la même monnaie : le chiffre d'affaires et le résultat net, rien d'autre. Un
    exercice déjà lu, à trente jours près, reste seul : le sien a toutes ses colonnes ; seules ses deux cases vides se remplissent. Une société cotée sous
    plusieurs symboles les reçoit sous chacun (memes : {symbole: celui du relevé}). Rend le nombre d'exercices ajoutés."""
    ajoutes = 0
    for nom, s in societes.items():
        devise, exercices = vieux.get(nom) or vieux.get((memes or {}).get(nom)) or (None, {})
        if s['devise'] != devise or not exercices:
            continue
        connus = [date.fromisoformat(l[0]) for l in s['exercices']]
        premier = min(connus)
        neufs = [[fin, ca, net] + [None] * (len(COLONNES) - 3) for fin, (ca, net) in exercices.items()
                 if date.fromisoformat(fin) < premier and all(abs((date.fromisoformat(fin) - x).days) > 30 for x in connus)]
        remplies = [[l[0]] + [v if (v := l[i]) is not None else exercices.get(l[0], (None, None))[i - 1] for i in (1, 2)] + l[3:] for l in s['exercices']]
        s['exercices'] = sorted(neufs + remplies, key=lambda l: l[0])
        ajoutes += len(neufs)
    return ajoutes


def publies(dossier):
    res = {}
    for n in range(PAQUETS):
        chemin = os.path.join(dossier, f'{n:02d}.json')
        if os.path.exists(chemin):
            with open(chemin, encoding='utf-8') as f:
                paquet = json.load(f)
            if paquet.get('version') == VERSION and paquet.get('colonnes') == COLONNES:
                res.update(paquet['societes'])
    return res


def compte(societes, source):
    siennes = [s for s in societes.values() if s['source'] == source]
    return len(siennes), sum(len(s['exercices']) for s in siennes)


def memes(fichier):
    """{autre symbole: le symbole de la société} (GOOG, GOOGL), écrits comme dans l'appli."""
    return {autre.replace('-', '.'): k.replace('-', '.') for k, x in fichier['societes'].items() for autre in x.get('autres', [])}


def ajouter_les_anciens():
    dossier = os.path.join(RACINE, DOSSIER)
    tout = publies(dossier)
    with open(os.path.join(RACINE, 'comptes-us.json'), encoding='utf-8') as f:
        us = memes(json.load(f))
    for source in ('edgar', 'esef'):
        siennes = {k: s for k, s in tout.items() if s['source'] == source}
        print('%s : %d exercices ajoutés à ce qui est publié' % (source, completer(siennes, anciens(source), us if source == 'edgar' else {})))
    ecrire(dossier, tout)


def ecrire(dossier, tout):
    paquets = {f'{n:02d}.json': {'version': VERSION, 'colonnes': COLONNES, 'societes': {}} for n in range(PAQUETS)}
    for k in sorted(tout):  # ordre des symboles : mêmes données, mêmes octets
        paquets[f'{numero_paquet(k):02d}.json']['societes'][k] = tout[k]
    ranger(dossier, paquets)


def ranger_les_deux_places():
    """Les sociétés étrangères cotées aussi à New York, sous leur symbole d'origine : les mêmes exercices que sous leur symbole de New York, tels que rangés.
    Leur source a son propre nom (« new_york ») : une appli d'avant, qui ne la connaît pas, ne lit pas ces paquets-là. À lancer après « us »."""
    dossier = os.path.join(RACINE, DOSSIER)
    avant = publies(dossier)
    with open(os.path.join(RACINE, 'comptes-deux-places.json'), encoding='utf-8') as f:
        lu = json.load(f)['societes']
    tout = {k: s for k, s in avant.items() if s['source'] != 'new_york'}
    nouvelles = {}
    for symbole, s in lu.items():
        d_edgar = avant.get(s['new_york'].replace('-', '.'))
        if symbole not in tout and SUR.match(symbole) and d_edgar and d_edgar['source'] == 'edgar' and d_edgar['devise'] == s['devise']:
            nouvelles[symbole] = {**d_edgar, 'source': 'new_york'}
    tout.update(nouvelles)
    ecrire(dossier, tout)
    print('%s : %d sociétés, %d exercices (new_york)' % (DOSSIER, *compte(nouvelles, 'new_york')))


def main(partie):
    if partie == 'anciens':
        return ajouter_les_anciens()
    if partie == 'deux-places':
        return ranger_les_deux_places()
    source, chemin = {'us': ('edgar', chemin_historique(RACINE)), 'europe': ('esef', os.path.join(RACINE, 'comptes-europe.json'))}[partie]
    with open(chemin, encoding='utf-8') as f:
        lu = json.load(f)
    nouvelles = choisir(lu, source)
    vieux = completer(nouvelles, anciens(source), memes(lu) if source == 'edgar' else {})
    dossier = os.path.join(RACINE, DOSSIER)
    avant = publies(dossier)
    tout = {k: s for k, s in avant.items() if s['source'] != source}
    # un même symbole des deux côtés (« X.PA » : Paris, ou une action de préférence américaine) : la société européenne le garde
    nouvelles = {k: s for k, s in nouvelles.items() if source == 'esef' or k not in tout}
    for quoi, a, b in zip(('sociétés', 'exercices'), compte(avant, source), compte(nouvelles, source)):
        if b < a * (1 - TOLERANCE):
            raise SystemExit(f'{DOSSIER} : {b} {quoi} au lieu de {a}, rien n\'est écrit')
    tout.update(nouvelles)
    ecrire(dossier, tout)
    print('%s : %d sociétés, %d exercices (%s), dont %d d\'avant les fichiers lisibles ; %d sociétés en tout' % (DOSSIER, *compte(nouvelles, source), source, vieux, len(tout)))


if __name__ == '__main__':
    main(sys.argv[1])
