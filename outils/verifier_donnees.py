"""Contrôle du jour : les fichiers publiés pour l'appli sont-ils frais, assez remplis, et les robots ont-ils réussi ?

Écrit la liste des points à regarder dans controle.md (vide si tout va bien) ; le workflow ouvre alors un ticket
« Contrôle des données : à regarder » (ou le referme quand tout est revenu en ordre).
"""
import json
import os
import subprocess
import sys
from datetime import date

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RACINE, 'ia'))
from decouper import PAQUETS, numero_paquet  # noqa: E402
sys.path.insert(0, os.path.join(RACINE, 'indice'))
import verifier_comptes  # noqa: E402
from niveau_quotidien import avertissements_niveaux, lire_fermes, pf, points_fermetures, points_fermetures_publiees, points_niveaux  # noqa: E402

AUJOURDHUI = date.today()

# fichier : (âge maximal en jours, nombre minimal d'entrées, colonnes obligatoires)
ATTENDUS = {
    'comptes-us.json': (100, 3000, ['net_m', 'cp_m', 'actions_m', 'piotroski']),
    'comptes-europe.json': (100, 800, ['net_m', 'cp_m', 'actions_m']),
    'comptes-deux-places.json': (100, 70, ['net_m', 'cp_m', 'ca_m']),  # refait avec comptes-us.json
    'fiches-us.json': (100, 4000, []),
    'fiches-monde.json': (120, 800, []),
    'societes-us.json': (100, 4000, []),
    'analyses-ia.json': (400, 5000, []),
    'taux-directeurs.json': (10, 0, []),
    'nouveautes.json': (6, 0, []),  # refait du mardi au samedi
    'marches.json': (10, 0, []),  # refait chaque lundi
    'pays.json': (200, 0, []),  # réécrit seulement quand un chiffre change : deux fois par an au moins
    'cours-us.json': (45, 4000, ['date', 'cours', 'capitalisation_m', 'per', 'exercice']),
}
# les robots dont le dernier passage doit avoir réussi
ROBOTS = ['comptes-us.yml', 'comptes-europe.yml', 'fiches-monde.yml', 'taux-directeurs.yml', 'analyses-ia.yml',
          'indice-quotidien.yml', 'cours-us.yml', 'calendrier-us.yml', 'trimestres-us.yml', 'historique-cours.yml', 'economie.yml',
          'eveil-classement.yml']
# budgets et matières premières (economie/) : les fichiers ne sont réécrits que si un chiffre change, c'est donc au dernier passage réussi du robot
# (chaque mercredi) et au dernier mois de prix qu'on voit leur âge
MATIERES = ['BRENT', 'GAZ', 'OR', 'ARGENT', 'CUIVRE', 'BLE', 'CAFE', 'EURUSD']
PAYS_ECONOMIE, RETARD_PRIX, RETARD_ROBOT = 38, 70, 10
PAYS_PAR_CHAMP = {'dette': 31, 'pib': 38, 'habitants': 38}      # pays qui ont le chiffre pour une des trois dernières années
# cours-us.json : une clôture a 45 jours au plus le jour de la préparation, et la dernière séance 45 jours au plus le jour du contrôle (la SEC
# publie deux fois par mois, avec deux à cinq semaines de retard) ; bornes d'un cours (dollars), d'une capitalisation (millions), d'un PER ;
# nombre minimal de capitalisations et de PER ; âge de l'exercice d'un PER, en jours
AGE_SEANCE = 45
BORNES_COURS = [(0.0001, 2e6), (0.001, 2e7), (1, 1000)]
REMPLIS = [('capitalisation', 2, 2000), ('PER', 3, 1200)]
AGE_EXERCICE = 550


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


def points_cours(d, aujourdhui):
    """Les clôtures américaines : la forme, les dates, les bornes et l'âge de la séance."""
    if d.get('colonnes') != ATTENDUS['cours-us.json'][2]:
        return [f'`cours-us.json` : colonnes {d.get("colonnes")}, l\'appli attend {ATTENDUS["cours-us.json"][2]}']
    points, nombre = [], lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
    try:
        seance, prepare = date.fromisoformat(d['seance']), date.fromisoformat(d['prepare_le'])
    except (KeyError, TypeError, ValueError):
        return ['`cours-us.json` : séance ou date de préparation absente']
    if (aujourdhui - seance).days > AGE_SEANCE:
        points.append(f'`cours-us.json` : séance du {seance}, il y a {(aujourdhui - seance).days} jours (au plus {AGE_SEANCE}) : la SEC a-t-elle publié la suite ?')

    def bonne(l):
        try:
            jour, exercice = date.fromisoformat(l[0]), date.fromisoformat(l[4]) if l[4] is not None else None
        except (TypeError, ValueError, IndexError):
            return False
        if (exercice is None) != (l[3] is None) or exercice and not 0 <= (jour - exercice).days <= AGE_EXERCICE:
            return False
        return (len(l) == 5 and jour <= seance <= prepare and (prepare - jour).days <= AGE_SEANCE and nombre(l[1])
                and all(x is None or nombre(x) and bas <= x <= haut for x, (bas, haut) in zip(l[1:4], BORNES_COURS)))
    fausses = sorted(s for s, l in d['societes'].items() if not isinstance(l, list) or not bonne(l))
    if fausses:
        points.append(f'`cours-us.json` : {len(fausses)} ligne(s) hors de la forme ou des bornes ({", ".join(fausses[:10])}{"…" if len(fausses) > 10 else ""})')
    for nom, i, minimum in REMPLIS:
        n = sum(isinstance(l, list) and len(l) == 5 and l[i] is not None for l in d['societes'].values())
        if n < minimum:
            points.append(f'`cours-us.json` : {n} {nom}(s) (au moins {minimum} attendus)')
    return points


def points_paquets():
    """Les analyses rangées par paquet (analyses-paquets/) : l'appli ne lit qu'elles. Tous les paquets sont là et lisibles,
    chaque analyse est dans le sien, et ce sont celles des petits fichiers (gardés pour les anciennes versions) : même
    nombre, mêmes textes. Un paquet oublié par le robot garderait sinon son vieux texte sans rien dire."""
    dossier = os.path.join(RACINE, 'analyses-paquets')
    if not os.path.isdir(dossier):
        return ['`analyses-paquets/` : absent (relancer `python3 ia/decouper.py`)']
    petits = os.path.join(RACINE, 'analyses')

    def petit(symbole):
        try:
            with open(os.path.join(petits, f'{symbole}.json'), encoding='utf-8') as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    points, abimes, mal_ranges, rangees, differentes = [], 0, 0, 0, 0
    for n in range(PAQUETS):
        try:
            with open(os.path.join(dossier, f'{n:02d}.json'), encoding='utf-8') as f:
                societes = json.load(f)['societes']
            mal_ranges += sum(1 for s in societes if numero_paquet(s) != n)
            rangees += len(societes)
            differentes += sum(1 for s, analyse in societes.items() if petit(s) != analyse)
        except (OSError, ValueError, KeyError, TypeError):
            abimes += 1
    attendues = sum(1 for n in os.listdir(petits) if n.endswith('.json')) if os.path.isdir(petits) else 0
    if abimes:
        points.append(f'`analyses-paquets/` : {abimes} paquet(s) absent(s) ou illisible(s)')
    if mal_ranges:
        points.append(f'`analyses-paquets/` : {mal_ranges} analyse(s) dans le mauvais paquet')
    if not abimes and rangees != attendues:
        points.append(f'`analyses-paquets/` : {rangees} analyse(s) rangée(s), {attendues} petit(s) fichier(s) dans `analyses/`')
    if differentes:
        points.append(f'`analyses-paquets/` : {differentes} analyse(s) différente(s) de leur petit fichier dans `analyses/` '
                      '(relancer `python3 ia/decouper.py`)')
    return points


def lire_json(nom):
    with open(os.path.join(RACINE, nom), encoding='utf-8') as f:
        return json.load(f)


def points_budgets(aujourdhui):
    """budgets.json et les fiches de budgets-details/ : la forme, le nombre de pays, la dernière année des trois pays témoins."""
    try:
        budgets = lire_json('budgets.json')
        pays = budgets['pays']
        for code, p in pays.items():
            for axe in ('depenses', 'recettes'):
                if axe in p or axe == 'depenses':
                    n = len(p[axe]['parts'])
                    if not p['monnaie'] or not p[axe]['annees'] or any(len(v) != n or a not in p['totaux'] for a, v in p[axe]['annees'].items()):
                        raise ValueError(f'{code}, {axe}')
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        return [f'`budgets.json` : absent, illisible ou d’une autre forme ({e})']
    points = []
    for champ, par_qui in budgets.get('gardees', {}).items():
        n = sum(len(x) for x in par_qui.values())
        points.append(f'`budgets.json` : {champ}, {n} valeur(s) gardée(s) d’un passage précédent, la source ne les donne plus ({", ".join(sorted(par_qui)[:10])})')
    if len(pays) < PAYS_ECONOMIE:
        points.append(f'`budgets.json` : {len(pays)} pays (au moins {PAYS_ECONOMIE} attendus)')
    for code in ('FR', 'DE', 'US'):       # l'année d'avant paraît dans l'année : trois ans de retard au plus
        for axe in ('depenses', 'recettes'):
            dernier = max((pays.get(code, {}).get(axe) or {}).get('annees') or ['0'])
            if int(dernier) < aujourdhui.year - 3:
                points.append(f'`budgets.json` : {code}, {axe} : dernière année {dernier} (au moins {aujourdhui.year - 3} attendue)')
    for champ, minimum in PAYS_PAR_CHAMP.items():
        ont = {code for code, p in pays.items() if any(int(a) >= aujourdhui.year - 3 and champ in t for a, t in p['totaux'].items())}
        if len(ont) < minimum:
            points.append(f'`budgets.json` : {champ} récente pour {len(ont)} pays (au moins {minimum} attendus)')
        for code in sorted({'FR', 'DE', 'US'} - ont):
            points.append(f'`budgets.json` : {code}, aucune {champ} depuis {aujourdhui.year - 3}')
    dossier = os.path.join(RACINE, 'budgets-details')
    fiches = sorted(n for n in os.listdir(dossier) if n.endswith('.json')) if os.path.isdir(dossier) else []
    mauvaises = []
    for nom in fiches:
        try:
            d = lire_json(os.path.join('budgets-details', nom))
            if d['pays'] + '.json' != nom or d['pays'] not in pays or not d['details']:
                mauvaises.append(nom)
        except (OSError, ValueError, KeyError, TypeError):
            mauvaises.append(nom)
    if not fiches:
        points.append('`budgets-details/` : absent ou vide')
    if mauvaises:
        points.append(f'`budgets-details/` : fiche(s) illisible(s) ou sans pays dans `budgets.json` ({", ".join(mauvaises[:10])})')
    return points


def points_matieres(aujourdhui):
    """matieres.json : chaque série est là, et son dernier mois n'a pas plus de 70 jours de retard (compté depuis la fin de ce mois)."""
    try:
        d, derniers = lire_json('matieres.json'), {}
        for code in MATIERES:
            a, m = map(int, d[code]['debut'].split('-'))
            rang = max(i for i, v in enumerate(d[code]['valeurs']) if v is not None)
            a, m = divmod(a * 12 + m - 1 + rang + 1, 12)       # le mois qui suit le dernier prix
            derniers[code] = date(a, m + 1, 1).toordinal() - 1
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        return [f'`matieres.json` : absent, illisible ou d’une autre forme ({e})']
    return [f'`matieres.json` : {code}, dernier prix de {date.fromordinal(fin):%Y-%m}, {aujourdhui.toordinal() - fin} jours après la fin de ce mois '
            f'(au plus {RETARD_PRIX})' for code, fin in derniers.items() if aujourdhui.toordinal() - fin > RETARD_PRIX]


def points_economie(aujourdhui, reussi_le):
    """`reussi_le` : le jour du dernier passage réussi du robot, ou None. Avant sa première publication, un fichier absent n'est pas un défaut."""
    points = []
    if reussi_le and (aujourdhui - reussi_le).days > RETARD_ROBOT:
        points.append(f'robot `economie.yml` : aucun passage réussi depuis le {reussi_le} (au plus {RETARD_ROBOT} jours)')
    for nom, controle in (('budgets.json', points_budgets), ('matieres.json', points_matieres)):
        if reussi_le or os.path.exists(os.path.join(RACINE, nom)):
            points += controle(aujourdhui)
    return points


def dernier_succes(robot):
    """Le jour du dernier passage réussi, ou None (jamais, ou état illisible : la boucle des robots le dit déjà)."""
    try:
        sortie = subprocess.run(['gh', 'run', 'list', '--workflow', robot, '--status', 'success', '--limit', '1', '--json', 'createdAt'],
                                capture_output=True, text=True, check=True).stdout
        return date.fromisoformat(json.loads(sortie)[0]['createdAt'][:10])
    except (subprocess.CalledProcessError, ValueError, KeyError, IndexError, TypeError):
        return None


def points_a_verifier(aujourdhui):
    """Les chiffres publiés que les règles de verifier_comptes.py refusent, et qui attendent depuis plus de sept jours : c'est à eux qu'on voit qu'un
    contrôle ne sert à rien si personne ne le ramasse."""
    if not os.path.exists(verifier_comptes.SORTIE):
        return ['`a-verifier.json` : absent (relancer `python3 outils/verifier_comptes.py`)']
    with open(verifier_comptes.SORTIE, encoding='utf-8') as f:
        tard = verifier_comptes.en_retard(json.load(f)['points'], aujourdhui.isoformat())
    if not tard:
        return []
    noms = sorted({p['symbole'] for p in tard})
    return [f'`a-verifier.json` : {len(tard)} point(s) sans suite depuis plus de {verifier_comptes.RETARD} jours ({", ".join(noms[:20])}{"…" if len(noms) > 20 else ""}) : '
            'à corriger, ou à juger dans `outils/anomalies-jugees.tsv`']


def main():
    points = points_a_verifier(AUJOURDHUI)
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
        elif fichier == 'cours-us.json':
            points += points_cours(d, AUJOURDHUI)
    points += points_paquets()
    points += points_economie(AUJOURDHUI, dernier_succes('economie.yml'))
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
