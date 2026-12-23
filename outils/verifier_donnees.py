"""Contrôle de la semaine : les fichiers publiés pour l'appli sont-ils frais, assez remplis, et les robots ont-ils réussi ?

Écrit la liste des points à regarder dans controle.md (vide si tout va bien) ; le workflow ouvre alors un ticket
« Contrôle des données : à regarder » (ou le referme quand tout est revenu en ordre).
"""
import json
import os
import subprocess
import sys
from datetime import date

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RACINE, 'indice'))
from niveau_quotidien import avertissements_niveaux, lire_fermes, pf, points_fermetures, points_fermetures_publiees, points_niveaux  # noqa: E402

AUJOURDHUI = date.today()

# fichier : (âge maximal en jours, nombre minimal d'entrées, colonnes obligatoires)
ATTENDUS = {
    'comptes-us.json': (100, 3000, ['net_m', 'cp_m', 'actions_m', 'piotroski']),
    'comptes-europe.json': (100, 800, ['net_m', 'cp_m', 'actions_m']),
    'fiches-us.json': (100, 4000, []),
    'fiches-monde.json': (120, 800, []),
    'societes-us.json': (100, 4000, []),
    'analyses-ia.json': (400, 5000, []),
    'taux-directeurs.json': (10, 0, []),
}
# les robots dont le dernier passage doit avoir réussi
ROBOTS = ['comptes-us.yml', 'comptes-europe.yml', 'fiches-monde.yml', 'taux-directeurs.yml', 'analyses-ia.yml',
          'ouvrier-manques.yml', 'indice-quotidien.yml']


def taille(d):
    for k in ('societes', 'series'):
        if isinstance(d.get(k), (dict, list)):
            return len(d[k])
    return 0


def points_rapports_non_lus(fichier, d):
    """Les sociétés publiées avec leurs comptes précédents, en deux listes : « non_relu » (un rapport n'a pas pu être lu,
    souvent le réseau : relancer le robot) et « sans_ligne » (le dernier rapport est lu mais ne donne aucune ligne : la
    cause est dans le rapport ou dans les règles du lecteur, relancer ne change rien)."""
    def liste(marque):
        return sorted(s for s, x in (d.get('societes') or {}).items() if isinstance(x, dict) and x.get(marque))

    def noms(s):
        return f'{", ".join(s[:10])}{"…" if len(s) > 10 else ""}'

    def compte(n):
        return f'{n} société{"s" if n > 1 else ""} publiée{"s" if n > 1 else ""} avec les comptes précédents'

    points = []
    non_relus, sans_ligne = liste('non_relu'), liste('sans_ligne')
    if non_relus:
        points.append(f'`{fichier}` : {compte(len(non_relus))}, un rapport n\'ayant pas pu être lu ({noms(non_relus)}) : relancer le robot')
    if sans_ligne:
        points.append(f'`{fichier}` : {compte(len(sans_ligne))}, leur dernier rapport ne donnant aucune ligne ({noms(sans_ligne)}) : '
                      f'à regarder dans le rapport ou les règles de lecture (une relance n\'y change rien)')
    return points


def main():
    points = []
    for fichier, (age_max, minimum, colonnes) in ATTENDUS.items():
        chemin = os.path.join(RACINE, fichier)
        if not os.path.exists(chemin):
            points.append(f'`{fichier}` : absent')
            continue
        try:
            d = json.load(open(chemin))
        except ValueError as e:
            points.append(f'`{fichier}` : illisible ({e})')
            continue
        prepare = d.get('prepare_le')
        try:
            age = (AUJOURDHUI - date.fromisoformat(prepare)).days
            if age > age_max:
                points.append(f'`{fichier}` : préparé le {prepare}, il y a {age} jours (au plus {age_max} attendus)')
        except (TypeError, ValueError):
            points.append(f'`{fichier}` : date de préparation absente')
        n = taille(d)
        if n < minimum:
            points.append(f'`{fichier}` : {n} entrées (au moins {minimum} attendues)')
        points += points_rapports_non_lus(fichier, d)
        manquantes = [c for c in colonnes if c not in d.get('colonnes', [])]
        if manquantes:
            points.append(f'`{fichier}` : colonnes absentes {", ".join(manquantes)}')
    indice = os.path.join(RACINE, 'portefeuille-fundlib.json')
    if os.path.exists(indice):
        try:
            publie = json.load(open(indice))
            points += points_niveaux(publie) or avertissements_niveaux(publie, AUJOURDHUI, lire_fermes())
            points += points_fermetures(pf.fermetures(), AUJOURDHUI) + points_fermetures_publiees(publie)
        except (ValueError, KeyError, TypeError) as e:
            points.append(f'`portefeuille-fundlib.json` : illisible ({e})')
    for robot in ROBOTS:
        try:
            sortie = subprocess.run(['gh', 'run', 'list', '--workflow', robot, '--limit', '1', '--json', 'conclusion,status,createdAt,url'],
                                    capture_output=True, text=True, check=True).stdout
            runs = json.loads(sortie)
        except (subprocess.CalledProcessError, ValueError) as e:
            points.append(f'robot `{robot}` : état illisible ({e})')
            continue
        if runs and runs[0].get('status') == 'completed' and runs[0].get('conclusion') not in ('success', 'skipped', 'neutral'):
            r = runs[0]
            points.append(f'robot `{robot}` : dernier passage « {r.get("conclusion")} » le {r.get("createdAt", "")[:10]} ({r.get("url", "")})')
    texte = ''
    if points:
        texte = f'Contrôle du {AUJOURDHUI.isoformat()} :\n\n' + '\n'.join(f'- {p}' for p in points) + '\n'
    open(os.path.join(RACINE, 'controle.md'), 'w').write(texte)
    print(texte or 'Tout est en ordre.')


if __name__ == '__main__':
    main()
