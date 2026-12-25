"""Trois indices par méthode, suivis dans le temps : Fundlib Prudence (Graham), Fundlib Rentabilité (Greenblatt) et Fundlib Redressement (Piotroski).
Les règles, pour un lecteur : indice/METHODE-INDICES.md. Une fois publiées, elles ne changent plus : une nouvelle idée est un nouvel indice.

Le dernier jour de bourse de décembre, dans l'ordre :

    python3 indice/indices_methodes.py choisir                     compte les sociétés de chaque indice, n'écrit rien
    python3 indice/indices_methodes.py figer DOSSIER_PRIVE         écrit les trois listes, avec une clé au hasard, et dit leur empreinte
    python3 indice/indices_methodes.py publier DOSSIER_PRIVE       écrit indices-methodes.json : règles, nombre de sociétés, empreintes
    python3 indice/indices_methodes.py verifier LISTE.json         cette liste est-elle bien celle dont l'empreinte a été publiée ?

Une fois par mois, quand la SEC a publié les clôtures de la dernière séance :

    python3 indice/indices_methodes.py niveau LISTE.json --seance 2027-01-29 --clotures DOSSIER [--evenements E.json] [--faits companyfacts.zip]

--clotures : les fichiers « Fails-to-Deliver » de la SEC (cnsfails202701a.zip…), déjà téléchargés. --evenements : ce qu'une personne a lu et inscrit,
[{"symbole", "type": "sortie" | "division" | "relu", "date", "source", "raison", "rapport" (nouvelles actions pour une ancienne)}].

Les listes restent hors de ce dépôt, qui est public. Avant la publication, les commandes ne disent que des nombres ; `niveau`, lui, nomme des sociétés :
il se lance dans le dépôt privé, jamais dans un robot d'ici, dont le journal est public.
"""
import argparse
import calendar
import hashlib
import json
import math
import os
import re
import secrets
import sys
import zipfile
from datetime import date, timedelta

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path[:0] = [os.path.join(RACINE, 'edgar'), RACINE]
import nombre_actions as na  # noqa: E402
import prix_sec as px  # noqa: E402

FICHIERS = ['comptes-us.json', 'cours-us.json', 'societes-us.json', 'indice/secteurs-base.tsv']
PROGRAMME, METHODE = 'indice/indices_methodes.py', 'indice/METHODE-INDICES.md'
SORTIE = os.path.join(RACINE, 'indices-methodes.json')

# --- Les règles (figées au 31/12/2026) ------------------------------------------------------------------------------------
CAP_MIN_M = 300          # capitalisation, en millions de dollars
AGE_MAX_COMPTES = 548    # jours, de la fin de l'exercice au jour de la liste : dix-huit mois
AGE_MAX_CLOTURE = 60     # jours, comme dans l'appli (AGE_MAX_COURS_US) : les clôtures de la SEC ont deux à cinq semaines de retard
TAILLE = 30              # sociétés au plus
# (mesure, sens, seuil) : le modèle « graham_defensif » de l'appli (src/noyau/modeles.ts) ; le septième critère est la taille, CAP_MIN_M
CRITERES_PRUDENCE = [('liquidite', 'min', 2), ('couverture_fdr', 'min', 1), ('pertes_10', 'max', 0), ('benefice_10', 'min', 0.33),
                     ('per', 'max', 15), ('per_pcp', 'max', 22.5)]
TOLERANCE = 1e-9         # celle de l'appli : un seuil exact passe
SECTEURS_EXCLUS = {'Finance', 'Immobilier', 'Services publics'}  # « Services publics » : les services aux collectivités (électricité, gaz, eau)
PART_MOINS_CHERE = 5     # le cinquième le moins cher
PIOTROSKI_MIN = 8
BASE = 100
SEANCES_MAX = 10         # une clôture plus ancienne ne donne pas de niveau

_COMMUNES = ['Sociétés cotées à New York qui publient un rapport annuel américain, en dollars ; une ligne par société.',
             f"Capitalisation d'au moins {CAP_MIN_M} millions de dollars, d'après la dernière clôture publiée par la SEC ; comptes de moins de 18 mois.",
             'Une donnée qui manque écarte la société.']
_SUIVI = ["Parts égales au départ. Liste refaite une fois par an, le dernier jour de bourse de décembre.",
          "Une société rachetée ou retirée de la cote sort à son dernier cours connu ; sa part est répartie entre les autres.",
          f"Niveau une fois par mois, à la dernière séance ; clôture la plus proche d'avant, {SEANCES_MAX} séances au plus. Dividendes non comptés."]
_VENTES = f"{TAILLE} sociétés au plus : au-delà, les plus grandes par le chiffre d'affaires."
INDICES = {
    'prudence': {
        'nom': 'Fundlib Prudence',
        'calcule': "Les sociétés qui remplissent sept critères de Benjamin Graham pour l'investisseur défensif : solides, sans perte depuis dix ans, à un "
                   "prix modéré.",
        'regles': _COMMUNES + ['Liquidité courante de 2 au moins ; fonds de roulement au moins égal à la dette à long terme.',
                               'Aucune perte sur 10 ans ; bénéfice en hausse de 33 % au moins sur 10 ans (moyennes de 3 ans).',
                               'PER de 15 au plus ; PER × cours ÷ capitaux propres de 22,5 au plus.', _VENTES] + _SUIVI},
    'rentabilite': {
        'nom': 'Fundlib Rentabilité',
        'calcule': f"Les {TAILLE} premières du classement de Joel Greenblatt : une forte rentabilité du capital et un prix bas par rapport au résultat "
                   "d'exploitation.",
        'regles': _COMMUNES + ['Hors finance, immobilier et services aux collectivités.',
                               "Un rang pour la rentabilité du capital (résultat d'exploitation ÷ fonds de roulement d'exploitation et immobilisations "
                               "corporelles), un rang pour le rendement d'exploitation (résultat d'exploitation ÷ capitalisation, dettes comprises, trésorerie "
                               "déduite) ; les deux s'additionnent.",
                               f"Les {TAILLE} plus petits totaux ; à égalité, le plus grand chiffre d'affaires."] + _SUIVI},
    'redressement': {
        'nom': 'Fundlib Redressement',
        'calcule': "Parmi les sociétés les moins chères par rapport à leurs capitaux propres, celles dont les comptes s'améliorent : un score de Joseph "
                   "Piotroski de 8 ou 9.",
        'regles': _COMMUNES + ['Le cinquième des sociétés au cours le plus bas par rapport aux capitaux propres.',
                               'Un score de Piotroski de 8 ou 9 ; un score mesuré sur 8 signaux au lieu de 9 compte tel quel.', _VENTES] + _SUIVI},
}
A_SAVOIR = ("Des calculs sur des comptes publiés, pas un conseil d'achat ni de vente. La liste de chaque indice n'est pas ici : seule son empreinte (SHA-256 du "
            "fichier exact, clé au hasard comprise) l'est, pour prouver sa date le jour où elle sera montrée. Le programme et les données sont publics : "
            "l'empreinte ne garde pas un secret.")

# --- Les bornes : au-delà, un fichier est abîmé ou une règle ne lit plus ce qu'elle croit lire, et rien ne s'écrit -----------------------------
# Mesuré le 25/12/2026 : 2 133 sociétés comparées, 702 classées par Greenblatt, 10 pour Prudence et 15 pour Redressement. Avec des cours plus bas de 40 % ou
# doublés, les comptes ne bougeant pas : 1 954 à 2 332 comparées, 664 à 744 classées, 30 à 2 pour Prudence, 13 à 16 pour Redressement.
COMPAREES = (1400, 3000)     # un tiers de moins : des cours ou des comptes manquent ; un tiers de plus : des lignes sont en double, ou la taille ne trie plus
CLASSEES = (400, 1200)
CANDIDATES = (5, 100)        # moins de 5 : chaque société pèserait plus de 20 %, ce n'est plus un indice ; plus de 100 : un critère ne trie plus
AGE_FICHIER_COMPTES = 130    # jours : comptes-us.json est refait chaque trimestre
# Un seuil atteint pour de bon se relit, puis se change ici dans un commit daté : ces bornes gardent le programme, elles ne sont pas une règle des indices.


class Refus(Exception):
    """Rien n'est écrit : la raison."""


def date_du_jour():
    return date.today()


def empreinte(octets):
    return hashlib.sha256(octets).hexdigest()


# --- Les jours de bourse ------------------------------------------------------------------------------------------------

def ouverte(jour, fermes):
    if jour.isoformat() > fermes[1]:
        raise Refus(f"indice/jours-fermes.json s'arrête le {fermes[1]} : les séances d'après ne sont pas sûres")
    return jour.weekday() < 5 and jour.isoformat() not in fermes[0]


def derniere_seance_du_mois(jour, fermes):
    jour = jour.replace(day=calendar.monthrange(jour.year, jour.month)[1])
    while not ouverte(jour, fermes):
        jour -= timedelta(days=1)
    return jour


def fenetre(jour, fermes):
    """La séance et les dix d'avant : celles dont une clôture peut servir au niveau de ce jour."""
    jours = [jour]
    while len(jours) <= SEANCES_MAX:
        jours.append(px.seance_avant(jours[-1], fermes))
    return jours


# --- Les sociétés comparées ---------------------------------------------------------------------------------------------

def charger(racine=RACINE):
    """Les fichiers du dépôt, et l'empreinte de chacun (avec celle de ce programme) : une liste dit de quoi elle vient."""
    lus = {}
    for nom in FICHIERS + [PROGRAMME]:
        with open(os.path.join(racine, nom), 'rb') as f:
            lus[nom] = f.read()
    base = dict(l.split('\t', 1) for l in lus['indice/secteurs-base.tsv'].decode().splitlines() if '\t' in l)
    return {'comptes': json.loads(lus['comptes-us.json']), 'cours': json.loads(lus['cours-us.json']), 'societes': json.loads(lus['societes-us.json']),
            'secteurs_base': base, 'empreintes': {nom: empreinte(x) for nom, x in lus.items()}}


def nombre(x):
    """Un nombre fini, ou None."""
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else None


def secteur(d, symbole):
    """Le secteur d'après le code d'activité déclaré à la SEC (societes-us.json) ; à défaut celui de la base de l'appli, qui écrit « AB.B » pour AB-B."""
    return (d['societes']['societes'].get(symbole) or {}).get('secteur') or d['secteurs_base'].get(symbole) or d['secteurs_base'].get(symbole.replace('-', '.'))


def societe(d, jour, symbole, v):
    """Les mesures d'une société, ou la raison (un texte) pour laquelle elle n'est pas comparée. Une mesure qui manque vaut None."""
    if v.get('devise') != 'USD' or v.get('etranger'):
        return 'comptes étrangers (20-F, 40-F) ou dans une autre monnaie que le dollar'
    exercices = [dict(zip(d['comptes']['colonnes'], e)) for e in v['exercices']]
    exercices = [e for e in exercices if e['fin_exercice'] <= jour.isoformat()]
    if not exercices or (jour - date.fromisoformat(exercices[-1]['fin_exercice'])).days > AGE_MAX_COMPTES:
        return 'comptes de 18 mois ou plus'
    comptes = exercices[-1]
    if symbole not in d['cours']['societes']:
        return 'pas de clôture publiée par la SEC'
    c = dict(zip(d['cours']['colonnes'], d['cours']['societes'][symbole]))
    if not 0 <= (jour - date.fromisoformat(c['date'])).days <= AGE_MAX_CLOTURE:
        return f'clôture de plus de {AGE_MAX_CLOTURE} jours'
    cap, per = nombre(c['capitalisation_m']), nombre(c['per'])
    if cap is None:
        return 'pas de capitalisation sûre'
    if cap < CAP_MIN_M:
        return f'capitalisation de moins de {CAP_MIN_M} millions de dollars'
    m = {k: nombre(comptes.get(k)) for k in ('liquidite', 'couverture_fdr', 'pertes_10', 'benefice_10', 'cp_m', 'ebit_m', 'dette_fin_m', 'treso_m', 'roc_greenblatt',
                                             'piotroski', 'piotroski_sur', 'net_m', 'ca_m')}
    p_cp = cap / m['cp_m'] if m['cp_m'] is not None and m['cp_m'] > 0 else None
    valeur = cap + m['dette_fin_m'] - m['treso_m'] if m['dette_fin_m'] is not None and m['treso_m'] is not None else None
    a_relire = []
    if per is None and m['net_m'] is not None and m['net_m'] > 0:
        a_relire.append('bénéfice sans PER : le robot des clôtures doute du lien entre ce cours et ces comptes (scission, activité vendue, bénéfice de '
                        'quelques centimes…)')
    if per is not None and c['exercice'] != comptes['fin_exercice']:
        a_relire.append("PER d'un autre exercice que les comptes")
    return {'symbole': symbole, 'nom': v['nom'], 'cik': v['cik'], 'secteur': secteur(d, symbole), 'cours': c['cours'], 'date_cours': c['date'],
            'capitalisation_m': cap, 'per': per, 'fin_exercice': comptes['fin_exercice'], **m, 'p_cp': p_cp,
            'per_pcp': per * p_cp if per is not None and per > 0 and p_cp is not None else None,
            'rendement_ebit': m['ebit_m'] / valeur if m['ebit_m'] is not None and valeur is not None and valeur > 0 else None, 'a_relire': a_relire}


def une_par_societe(lignes):
    """(une ligne par société, {symbole écarté: raison}).

    comptes-us.json n'a déjà qu'une ligne par numéro de la SEC, au symbole que la SEC cite en premier ; ses autres catégories d'actions (GOOG pour GOOGL)
    sont dans « autres » et ne sont pas lues ici. Aucun fichier du dépôt ne donne les volumes échangés : « la plus échangée » ne se mesure pas. Si une
    société avait quand même deux lignes, sous le même numéro ou avec exactement les mêmes comptes, la plus grande capitalisation reste ; à égalité, le
    premier symbole par ordre alphabétique."""
    gardees, ecartees, vues = [], {}, {}
    for x in sorted(lignes, key=lambda x: (-x['capitalisation_m'], x['symbole'])):
        comptes = tuple(x[k] for k in ('fin_exercice', 'ca_m', 'net_m', 'ebit_m'))
        cles = [x['cik']] + ([comptes] if all(comptes) else [])
        deja = next((vues[c] for c in cles if c in vues), None)
        if deja:
            ecartees[x['symbole']] = f'même société que {deja}'
            continue
        gardees.append(x)
        vues.update({c: x['symbole'] for c in cles})
    return gardees, ecartees


# --- Les trois méthodes -------------------------------------------------------------------------------------------------

def par_ventes(x):
    """L'ordre qui départage : le plus grand chiffre d'affaires, puis le symbole ; sans chiffre d'affaires, à la fin."""
    return x['ca_m'] is None, -(x['ca_m'] or 0), x['symbole']


def passe(valeur, sens, seuil):
    """Le filtre de l'appli (passeLeFiltre) ; sans valeur, la société ne passe pas."""
    return valeur is not None and (valeur + TOLERANCE >= seuil if sens == 'min' else valeur - TOLERANCE <= seuil)


def trente(candidates):
    """Trente au plus : les plus grandes par ventes. S'il faut choisir, une société sans chiffre d'affaires est écartée."""
    if len(candidates) > TAILLE:
        candidates = [x for x in candidates if x['ca_m'] is not None]
    return sorted(candidates, key=par_ventes)[:TAILLE]


def prudence(lignes):
    candidates = [x for x in lignes if all(passe(x[m], sens, seuil) for m, sens, seuil in CRITERES_PRUDENCE)]
    return {'candidates': len(candidates), 'societes': trente(candidates)}


def rangs(lignes, mesure):
    """{symbole: rang}, 1 pour la plus forte valeur ; à valeur égale le même rang, et le suivant saute, comme dans l'appli (rangsGreenblatt)."""
    r = {}
    ordre = sorted(lignes, key=lambda x: -x[mesure])
    for i, x in enumerate(ordre):
        r[x['symbole']] = r[ordre[i - 1]['symbole']] if i and ordre[i - 1][mesure] == x[mesure] else i + 1
    return r


def rentabilite(lignes):
    classees = [x for x in lignes if x['secteur'] and x['secteur'] not in SECTEURS_EXCLUS and (x['roc_greenblatt'] or 0) > 0 and (x['rendement_ebit'] or 0) > 0]
    a, b = rangs(classees, 'roc_greenblatt'), rangs(classees, 'rendement_ebit')
    classees = [{**x, 'rang_rentabilite': a[x['symbole']], 'rang_rendement': b[x['symbole']], 'total_des_rangs': a[x['symbole']] + b[x['symbole']]} for x in classees]
    return {'classees': len(classees), 'societes': sorted(classees, key=lambda x: (x['total_des_rangs'], *par_ventes(x)))[:TAILLE]}


def redressement(lignes):
    comparees = sorted((x for x in lignes if x['p_cp'] is not None), key=lambda x: (x['p_cp'], *par_ventes(x)))
    moins_cheres = comparees[:len(comparees) // PART_MOINS_CHERE]
    candidates = [x for x in moins_cheres if passe(x['piotroski'], 'min', PIOTROSKI_MIN)]
    return {'comparees': len(comparees), 'moins_cheres': len(moins_cheres), 'candidates': len(candidates), 'societes': trente(candidates)}


def choisir(d, jour):
    """Les trois listes d'après les fichiers du dépôt. d : charger(). Les mêmes fichiers et le même jour donnent toujours les mêmes listes."""
    for nom, x in (('comptes-us.json', d['comptes']), ('cours-us.json', d['cours'])):
        if jour.isoformat() < x['prepare_le']:
            raise Refus(f"{nom} a été préparé le {x['prepare_le']}, après le {jour} : jamais de passé reconstitué")
    if (jour - date.fromisoformat(d['comptes']['prepare_le'])).days > AGE_FICHIER_COMPTES:
        raise Refus(f"les comptes datent du {d['comptes']['prepare_le']} : relancer leur robot d'abord")
    if (jour - date.fromisoformat(d['cours']['seance'])).days > AGE_MAX_CLOTURE:
        raise Refus(f"les clôtures s'arrêtent au {d['cours']['seance']} : relancer leur robot d'abord")
    lignes, ecartees = [], {}
    for symbole, v in d['comptes']['societes'].items():
        x = societe(d, jour, symbole, v)
        if isinstance(x, str):
            ecartees[symbole] = x
        else:
            lignes.append(x)
    lignes, doubles = une_par_societe(lignes)
    dates = [x['date_cours'] for x in lignes]
    # la plus ancienne clôture parmi toutes les sociétés comparées, pas dans une liste : le fichier public ne dit rien d'une liste
    return {'jour': jour.isoformat(), 'univers': len(lignes), 'clotures': {'de': min(dates, default=None), 'a': max(dates, default=None)}, 'donnees': d['empreintes'],
            'ecartees': {**ecartees, **doubles}, 'indices': {'prudence': prudence(lignes), 'rentabilite': rentabilite(lignes), 'redressement': redressement(lignes)}}


def hors_bornes(choix):
    """Ce qui empêche d'écrire ; vide si tout est normal."""
    points = []
    def verifier_borne(quoi, n, bornes):
        if not bornes[0] <= n <= bornes[1]:
            points.append(f'{quoi} : {n}, attendu de {bornes[0]} à {bornes[1]}')
    i = choix['indices']
    verifier_borne('sociétés comparées', choix['univers'], COMPAREES)
    verifier_borne('Fundlib Prudence, sociétés qui passent les critères', i['prudence']['candidates'], CANDIDATES)
    verifier_borne('Fundlib Rentabilité, sociétés classées', i['rentabilite']['classees'], CLASSEES)
    verifier_borne('Fundlib Rentabilité, sociétés retenues', len(i['rentabilite']['societes']), (TAILLE, TAILLE))
    verifier_borne('Fundlib Redressement, sociétés qui ont le score', i['redressement']['candidates'], CANDIDATES)
    return points


# --- Figer, publier, vérifier ---------------------------------------------------------------------------------------------

def dans_le_depot_public(chemin):
    """Vrai si ce chemin est dans ce dépôt, ou dans une autre copie (comptes-us.json et le dossier indice/ côte à côte)."""
    chemin = os.path.realpath(chemin)
    while True:
        if chemin == os.path.realpath(RACINE) or os.path.exists(os.path.join(chemin, 'comptes-us.json')) and os.path.isdir(os.path.join(chemin, 'indice')):
            return True
        if os.path.dirname(chemin) == chemin:
            return False
        chemin = os.path.dirname(chemin)


def nom_de_liste(code, jour):
    return f'{code}-{jour}.json'


def figer(choix, dossier, essai=False, aujourdhui=None, cle=lambda: secrets.token_hex(16)):
    """Écrit la liste datée de chaque indice dans un dossier hors du dépôt public, chacune avec sa clé de 128 bits. {code: (chemin, empreinte)}.

    La clé empêche de retrouver la liste en essayant des listes jusqu'à tomber sur l'empreinte. Les trois sont écrites, ou aucune."""
    points = hors_bornes(choix)
    if points:
        raise Refus('hors des bornes, rien n\'est écrit. ' + ' ; '.join(points))
    if dans_le_depot_public(dossier):
        raise Refus(f'{dossier} est dans le dépôt public : une liste ne s\'y écrit jamais')
    jour = date.fromisoformat(choix['jour'])
    if jour != (aujourdhui or date_du_jour()):
        raise Refus(f'une liste se fige le jour même, pas le {jour}')
    if not essai and jour != derniere_seance_du_mois(jour.replace(month=12), px.fermetures()):
        raise Refus(f'le {jour} n\'est pas le dernier jour de bourse de décembre (--essai pour une répétition)')
    listes = {}
    for code, i in choix['indices'].items():
        contenu = {'indice': code, 'nom': INDICES[code]['nom'], 'date': choix['jour'], 'depart': choix['jour'], **({'essai': True} if essai else {}),
                   'cle': cle(), 'calcule': INDICES[code]['calcule'], 'regles': INDICES[code]['regles'], 'clotures': choix['clotures'],
                   'donnees': choix['donnees'], 'univers': choix['univers'], **i}
        listes[code] = (os.path.join(dossier, nom_de_liste(code, choix['jour'])), (json.dumps(contenu, ensure_ascii=False, indent=1) + '\n').encode())
    deja = [os.path.basename(chemin) for chemin, _ in listes.values() if os.path.exists(chemin)]
    if deja:
        raise Refus(f'{", ".join(deja)} existe déjà : une liste figée ne se refait pas')
    os.makedirs(dossier, exist_ok=True)
    for chemin, octets in listes.values():
        with open(chemin, 'xb') as f:
            f.write(octets)
    return {code: (chemin, empreinte(octets)) for code, (chemin, octets) in listes.items()}


_CLES_PUBLIQUES = set('a_savoir methode programme indices code nom calcule regles depart base listes date clotures de a societes empreinte'.split())


def controler_public(publie):
    """Refuse tout ce qui n'est pas prévu : dans le fichier public, un texte est une phrase fixe de ce programme, une date ou une empreinte."""
    fixes = {A_SAVOIR, METHODE, PROGRAMME, *INDICES} | {t for i in INDICES.values() for t in (i['nom'], i['calcule'], *i['regles'])}
    def permis(x):
        if isinstance(x, dict):
            return set(x) <= _CLES_PUBLIQUES and all(map(permis, x.values()))
        if isinstance(x, list):
            return all(map(permis, x))
        return isinstance(x, int) or isinstance(x, str) and (x in fixes or bool(re.fullmatch(r'\d{4}-\d\d-\d\d|[0-9a-f]{64}', x)))
    if not permis(publie):
        raise Refus('le fichier public contiendrait autre chose que des règles, des nombres, des dates et des empreintes')


def publier(dossier, jour, sortie=SORTIE):
    """Ajoute à indices-methodes.json l'empreinte des trois listes de ce jour. Ce qui est publié ne se réécrit jamais."""
    publie = {'indices': []}
    if os.path.exists(sortie):
        with open(sortie, encoding='utf-8') as f:
            publie = json.load(f)
    avant, indices = {i['code']: i for i in publie['indices']}, []
    for code, textes in INDICES.items():
        chemin = os.path.join(dossier, nom_de_liste(code, jour))
        if not os.path.exists(chemin):
            raise Refus(f'{os.path.basename(chemin)} manque : les trois indices se publient ensemble')
        with open(chemin, 'rb') as f:
            octets = f.read()
        liste = json.loads(octets)
        if liste.get('essai') and dans_le_depot_public(sortie):
            raise Refus('un essai ne se publie pas')
        if (liste['indice'], liste['date']) != (code, jour.isoformat()):
            raise Refus(f'{os.path.basename(chemin)} est la liste {liste["indice"]} du {liste["date"]}')
        i = avant.get(code, {'code': code, **textes, 'depart': liste['depart'], 'base': BASE, 'listes': []})
        if any(i[c] != textes[c] for c in textes):
            raise Refus(f'{textes["nom"]} : les règles publiées ne sont plus celles du programme ; une nouvelle idée est un nouvel indice')
        neuve = {'date': liste['date'], 'clotures': liste['clotures'], 'societes': len(liste['societes']), 'empreinte': empreinte(octets)}
        deja = next((l for l in i['listes'] if l['date'] == neuve['date']), None)
        if deja and deja != neuve:
            raise Refus(f'{textes["nom"]} : une autre empreinte est déjà publiée pour le {neuve["date"]}')
        indices.append({**i, 'listes': i['listes'] + ([] if deja else [neuve])})
    publie = {'a_savoir': A_SAVOIR, 'methode': METHODE, 'programme': PROGRAMME, 'indices': indices}
    controler_public(publie)
    with open(sortie, 'w', encoding='utf-8') as f:
        f.write(json.dumps(publie, ensure_ascii=False, indent=1) + '\n')
    return publie


def verifier(octets, publie):
    """(nom de l'indice, date) de la liste publiée qui a cette empreinte ; None si aucune."""
    e = empreinte(octets)
    return next(((i['nom'], l['date']) for i in publie['indices'] for l in i['listes'] if l['empreinte'] == e), None)


# --- Le niveau ----------------------------------------------------------------------------------------------------------

DIVISION_CROYABLE = (0.7, 1.4)  # le cours d'après une division, ramené à l'ancienne échelle, ÷ celui d'avant : au-delà, le rapport n'est pas le bon


def fichier_de(seance, fermes):
    """Le fichier de la SEC qui porte la clôture d'une séance. Une ligne donne la clôture de la séance d'avant sa date : celle du 31 décembre est dans le
    premier fichier de janvier, publié à la fin du mois."""
    jour = seance + timedelta(days=1)
    while not ouverte(jour, fermes):
        jour += timedelta(days=1)
    return f'cnsfails{jour:%Y%m}{"a" if jour.day <= 15 else "b"}'


def lire_clotures(dossier, liste, seance, fermes):
    """{symbole de la SEC: [px.Cloture]} depuis les clôtures qui ont servi à la liste. Les fichiers des deux fenêtres (le départ, la séance) sont exigés :
    sans eux, chaque titre prendrait une clôture d'avant sans que rien ne le dise. Un autre fichier peut manquer : un saut se voit quand même."""
    exiges = {fichier_de(j, fermes) for jour in (date.fromisoformat(liste['depart']), seance) for j in fenetre(jour, fermes)}
    jour, noms = date.fromisoformat(min(x['date_cours'] for x in liste['societes'])), set(exiges)
    while jour <= seance:
        noms.add(fichier_de(jour, fermes))
        jour += timedelta(days=1)
    chemins = {n: os.path.join(dossier, f'{n}.zip') for n in sorted(noms)}
    absents = [n for n in sorted(exiges) if not os.path.exists(chemins[n])]
    if absents:
        raise Refus(f'{", ".join(absents)} : fichier absent, ou pas encore publié par la SEC')
    try:
        return px.series([c for c in chemins.values() if os.path.exists(c)], {px.cle(x['symbole']) for x in liste['societes']}, fermes)
    except px.FichierIllisible as e:
        raise Refus(str(e)) from e


def lire_evenements(chemin, liste):
    """Les sorties, divisions et vrais mouvements lus par une personne, chacun avec sa source."""
    with open(chemin, encoding='utf-8') as f:
        evenements = json.load(f)
    connus = {x['symbole'] for x in liste['societes']}
    for e in evenements:
        qui = e.get('symbole')
        if qui not in connus:
            raise Refus(f'événement : {qui} n\'est pas dans la liste')
        if e.get('type') not in ('sortie', 'division', 'relu'):
            raise Refus(f'{qui} : type d\'événement inconnu ({e.get("type")})')
        if not re.fullmatch(r'\d{4}-\d\d-\d\d', str(e.get('date'))):
            raise Refus(f'{qui} : date illisible ({e.get("date")})')
        if not str(e.get('source') or '').strip():
            raise Refus(f'{qui} : un événement demande sa source')
        if e['type'] == 'division' and not (nombre(e.get('rapport')) and e['rapport'] > 0 and e['rapport'] != 1):
            raise Refus(f'{qui} : le rapport est le nombre de nouvelles actions pour une ancienne')
    return evenements


def division_prouvee(rapports, serie, depuis, a, b):
    """Le rapport d'une division d'actions entre les clôtures a et b, lu dans les rapports déposés à la SEC (na.depots) ; None si rien ne le prouve.

    Le premier rapport trimestriel d'après republie les trimestres passés à la nouvelle échelle (na.facteur) : le rapport est lu, jamais déduit du cours ; le
    cours doit seulement aller avec. Un second saut depuis le rapport d'avant : on ne sait plus lequel est la division. depuis : la clôture de la liste, avant
    laquelle le robot des clôtures n'a vu aucun saut depuis le rapport d'avant (sinon, pas de capitalisation)."""
    compte = lambda x: (na.page_de_garde(x) or na.temoins(x))[0]
    lisibles = sorted((x['depot'], n) for n, x in rapports.items() if x['forme'] in na.PERIODIQUES and na.periode(x) and compte(x))
    avant, apres = [l for l in lisibles if l[0] <= a.seance], [l for l in lisibles if l[0] > b.seance]
    if not avant or not apres or px.rupture(serie, max(avant[-1][0], depuis), a.seance):
        return None
    x, y = avant[-1][1], apres[0][1]
    k = na.facteur(rapports, x, y, compte(rapports[y]) / compte(rapports[x]), False)
    return k if k and k != 1 and DIVISION_CROYABLE[0] <= k * b.cours / a.cours <= DIVISION_CROYABLE[1] else None


def suivre(x, serie, depart, fin, evenements, rapports):
    """[(séance, rapport)] des divisions d'une société entre sa clôture de départ et `fin` ; Refus si une variation ne s'explique pas."""
    if not any(c.seance == x['date_cours'] and c.cours == x['cours'] for c in serie):
        raise Refus('la clôture de la liste ne se retrouve pas dans les fichiers de la SEC')
    siens, divisions = [e for e in evenements if e['symbole'] == x['symbole'] and e['type'] != 'sortie'], []
    suite = [c for c in serie if x['date_cours'] <= c.seance <= fin]
    for a, b in zip(suite, suite[1:]):
        ici = [e for e in siens if a.seance < e['date'] <= b.seance]
        if a.cusip != b.cusip and not ici and not px.meme_nom(x['nom'], b.titre, x['symbole']):
            raise Refus(f'depuis le {b.seance}, ce symbole est peut-être celui d\'un autre titre ({b.titre})')
        if a.seance < depart.seance:
            continue
        inscrites, relu = [e['rapport'] for e in ici if e['type'] == 'division'], any(e['type'] == 'relu' for e in ici)
        if inscrites:
            k = math.prod(inscrites)
            if not relu and not DIVISION_CROYABLE[0] <= k * b.cours / a.cours <= DIVISION_CROYABLE[1]:
                raise Refus(f'la division inscrite ne va pas avec le cours entre le {a.seance} et le {b.seance}')
            divisions.append((b.seance, k))
        elif not relu and px.rupture([a, b], a.seance, b.seance):
            k = division_prouvee(rapports(x['cik']), serie, x['date_cours'], a, b)
            if k is None:
                raise Refus(f'variation de {(b.cours / a.cours - 1) * 100:+.0f} % entre le {a.seance} et le {b.seance}, inexpliquée : division, scission ou vrai '
                            'mouvement, à lire et à inscrire')
            divisions.append((b.seance, k))
    return divisions


def niveau(liste, series, seance, fermes, evenements=(), rapports=lambda cik: {}, base=BASE):
    """Le niveau d'une liste figée à la dernière séance d'un mois : `base` à la clôture du départ, parts égales ce jour-là, dividendes non comptés.

    Rien ne dépend des niveaux d'avant : le calcul repart chaque fois du départ. Une sortie se fait au dernier cours connu ; sa valeur va aux autres, au
    prorata de ce qu'elles valent ce jour-là (leur clôture la plus proche d'avant, même ancienne : elle ne sert qu'au partage). Le niveau n'en bouge pas."""
    depart = date.fromisoformat(liste['depart'])
    if seance < depart:
        raise Refus(f'le {seance} est avant le départ ({depart})')
    if seance != derniere_seance_du_mois(seance, fermes):
        raise Refus(f'le {seance} n\'est pas la dernière séance du mois ({derniere_seance_du_mois(seance, fermes)})')
    sorties = {e['symbole']: e['date'] for e in evenements if e['type'] == 'sortie' and e['date'] <= seance.isoformat()}
    limites = {j: fenetre(j, fermes)[-1].isoformat() for j in (depart, seance)}
    a_ce_jour = lambda serie, jour: next((c for c in reversed(serie) if c.seance <= jour), None)

    def recente(serie, jour):
        c = a_ce_jour(serie, jour.isoformat())
        if c is None or c.seance < limites[jour]:
            raise Refus(f'aucune clôture le {jour} ni dans les {SEANCES_MAX} séances d\'avant : pas de niveau, sauf si elle a été rachetée ou retirée de la cote '
                        '(sortie à inscrire)')
        return c

    titres, refus, anciennes = {}, [], {}
    for x in liste['societes']:
        s = x['symbole']
        if sorties.get(s, '9999') <= liste['depart']:
            continue  # partie avant le départ : elle n'entre pas, les autres se partagent sa place
        serie = px.sans_aberrants(series.get(px.cle(s), []))
        try:
            premiere = recente(serie, depart)
            if s not in sorties and (derniere := recente(serie, seance)).seance != seance.isoformat():
                anciennes[s] = [j.isoformat() for j in fenetre(seance, fermes)].index(derniere.seance)
            titres[s] = (serie, premiere, suivre(x, serie, premiere, sorties.get(s, seance.isoformat()), evenements, rapports))
        except Refus as e:
            refus.append(f'{s} : {e}')
    if refus:
        raise Refus(' ; '.join(refus))

    def valeur(s, jour):
        """Ce que vaut la part d'une société, 1 au départ."""
        serie, premiere, divisions = titres[s]
        c = a_ce_jour(serie, jour)
        return c.cours * math.prod(k for le, k in divisions if le <= c.seance) / premiere.cours

    restent, gonflees = set(titres), 1.0
    for s, jour in sorted(sorties.items(), key=lambda e: (e[1], e[0])):
        if s in restent:
            restent.remove(s)
            autres = sum(valeur(o, jour) for o in sorted(restent))
            gonflees *= (valeur(s, jour) + autres) / autres if autres else 0
    if not restent:
        raise Refus('il ne reste plus aucune société')
    valeurs = {s: gonflees * valeur(s, seance.isoformat()) for s in sorted(restent)}
    total = sum(valeurs.values())
    return {'indice': liste['indice'], 'seance': seance.isoformat(), 'niveau': round(base * total / len(titres), 4), 'societes': len(restent),
            'poids': {s: v / total for s, v in valeurs.items()}, 'anciennes': anciennes, 'sorties': sorted(set(sorties) & {x['symbole'] for x in liste['societes']}),
            'divisions': {s: math.prod(k for _, k in d) for s, (_, _, d) in sorted(titres.items()) if d}}


def lecteur_de_rapports(archive):
    """Les rapports d'une société d'après l'archive « companyfacts.zip » de la SEC ; sans archive, aucun."""
    def lire(cik):
        if not archive:
            return {}
        try:
            with zipfile.ZipFile(archive) as z:
                return na.depots(json.loads(z.read(f'CIK{cik:010d}.json')))
        except KeyError:
            return {}
    return lire


# --- La ligne de commande -------------------------------------------------------------------------------------------------

def arguments():
    a = argparse.ArgumentParser(description='Les trois indices par méthode')
    c = a.add_subparsers(dest='commande', required=True)
    for nom in ('choisir', 'figer', 'publier'):
        p = c.add_parser(nom)
        if nom != 'choisir':
            p.add_argument('dossier', help='le dossier des listes, hors de ce dépôt')
        p.add_argument('--jour', type=date.fromisoformat, help='par défaut : aujourd\'hui')
        if nom == 'figer':
            p.add_argument('--essai', action='store_true', help='une répétition, n\'importe quel jour ; ne se publie pas')
        if nom == 'publier':
            p.add_argument('--sortie', default=SORTIE)
    p = c.add_parser('verifier')
    p.add_argument('liste')
    p.add_argument('--publie', default=SORTIE)
    p = c.add_parser('niveau')
    p.add_argument('liste')
    p.add_argument('--seance', type=date.fromisoformat, required=True, help='la dernière séance d\'un mois')
    p.add_argument('--clotures', required=True, metavar='DOSSIER', help='les fichiers « Fails-to-Deliver » de la SEC')
    p.add_argument('--evenements', help='les sorties, divisions et mouvements relus (JSON)')
    p.add_argument('--faits', help='companyfacts.zip, pour lire une division dans les rapports')
    p.add_argument('--base', type=float, default=BASE, help='le niveau atteint au départ de cette liste, à partir de la deuxième année')
    return a


def lancer(o):
    if o.commande in ('choisir', 'figer'):
        choix = choisir(charger(), o.jour or date_du_jour())
        print(f"{choix['univers']} sociétés comparées, clôtures du {choix['clotures']['de']} au {choix['clotures']['a']}")
        for code, i in choix['indices'].items():
            print(f"{INDICES[code]['nom']} : {len(i['societes'])} sociétés ({', '.join(f'{k} {v}' for k, v in i.items() if k != 'societes')}), "
                  f"dont {sum(bool(x['a_relire']) for x in i['societes'])} à relire")
        if o.commande == 'choisir':
            points = hors_bornes(choix)
            print('\n'.join(points) or 'Dans les bornes.')
            return 1 if points else 0
        for code, (chemin, e) in figer(choix, o.dossier, o.essai).items():
            print(f'{chemin} : {e}')
    elif o.commande == 'publier':
        for i in publier(o.dossier, o.jour or date_du_jour(), o.sortie)['indices']:
            print(f"{i['nom']} : {i['listes'][-1]['societes']} sociétés, {i['listes'][-1]['empreinte']}")
    elif o.commande == 'verifier':
        with open(o.liste, 'rb') as f, open(o.publie, encoding='utf-8') as g:
            trouvee = verifier(f.read(), json.load(g))
        print(f'Oui : la liste de {trouvee[0]} du {trouvee[1]}, à l\'octet près.' if trouvee else 'Non : aucune empreinte publiée n\'est celle de ce fichier.')
        return 0 if trouvee else 1
    else:
        with open(o.liste, encoding='utf-8') as f:
            liste = json.load(f)
        fermes = px.fermetures()
        r = niveau(liste, lire_clotures(o.clotures, liste, o.seance, fermes), o.seance, fermes, lire_evenements(o.evenements, liste) if o.evenements else (),
                   lecteur_de_rapports(o.faits), o.base)
        print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0


def main(argv=None):
    try:
        return lancer(arguments().parse_args(argv))
    except Refus as e:
        print(f'Refusé : {e}')
        return 1


if __name__ == '__main__':
    sys.exit(main())
