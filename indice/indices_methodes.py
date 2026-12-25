"""Trois indices par méthode, suivis dans le temps : Fundlib Prudence (Graham), Fundlib Rentabilité (Greenblatt) et Fundlib Redressement (Piotroski).
Les règles, pour un lecteur : indice/METHODE-INDICES.md. Une fois publiées, elles ne changent plus : une nouvelle idée est un nouvel indice.

Le dernier jour de bourse de décembre, dans l'ordre :

    python3 indice/indices_methodes.py choisir                     compte les sociétés de chaque indice, n'écrit rien
    python3 indice/indices_methodes.py figer DOSSIER_PRIVE         écrit les trois listes, avec une clé au hasard, et dit leur empreinte
    python3 indice/indices_methodes.py publier DOSSIER_PRIVE       écrit indices-methodes.json : règles, nombre de sociétés, empreintes
    python3 indice/indices_methodes.py verifier LISTE.json         cette liste est-elle bien celle dont l'empreinte a été publiée ?

Une fois par mois, quand la SEC a publié les clôtures de la dernière séance :

    python3 indice/indices_methodes.py niveau LISTE.json --seance 2027-01-29 --clotures DOSSIER [--evenements E.json] [--faits companyfacts.zip]
    python3 indice/indices_methodes.py inscrire LISTE.json --seance 2027-01-29 --clotures DOSSIER […]      le même calcul, ajouté à indices-methodes.json

--clotures : les fichiers « Fails-to-Deliver » de la SEC (cnsfails202701a.zip…), déjà téléchargés. --evenements : ce qu'une personne a lu et inscrit,
[{"symbole", "type": "sortie" | "division" | "relu", "date", "source", "raison", "rapport" (nouvelles actions pour une ancienne)}].

Les listes restent hors de ce dépôt, qui est public. Ce qui s'écrit ici, et ce que disent choisir, figer, publier, verifier et une inscription réussie, ne nomme
jamais une société. `niveau` et les refus, eux, en nomment : ils se lancent dans le dépôt privé, jamais dans un robot d'ici, dont le journal est public.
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
# écartés de Rentabilité si l'un des deux classements le dit (secteurs) ; « Services publics » : les services aux collectivités (électricité, gaz, eau)
SECTEURS_EXCLUS = {'Finance', 'Immobilier', 'Services publics'}
PART_MOINS_CHERE = 5     # le cinquième le moins cher
PIOTROSKI_MIN = 8
BASE = 100
SEANCES_MAX = 60         # une clôture plus ancienne ne donne pas de niveau. À une fin de mois, 11 % des titres n'en ont pas depuis plus de dix séances
SEANCES_ANCIENNE = 10    # au-delà, la clôture sert, mais elle est comptée à côté du niveau (cloturesAnciennes)

_COMMUNES = ['Sociétés cotées à New York qui publient un rapport annuel américain, en dollars ; une ligne par société.',
             f"Capitalisation d'au moins {CAP_MIN_M} millions de dollars, d'après la dernière clôture publiée par la SEC ; comptes de moins de 18 mois.",
             'Une donnée qui manque écarte la société.']
_SUIVI = ["Parts égales au départ. Liste refaite une fois par an, le dernier jour de bourse de décembre.",
          "Une société rachetée ou retirée de la cote sort à son dernier cours connu ; sa part est répartie entre les autres.",
          f"Niveau une fois par mois, à la dernière séance ; clôture la plus proche d'avant, {SEANCES_MAX} séances au plus. Dividendes non comptés.",
          f"À côté de chaque niveau : le nombre de sociétés, et le nombre de clôtures vieilles de plus de {SEANCES_ANCIENNE} séances."]
_SANS_PER = "Une société bénéficiaire dont le PER ne se calcule pas sûrement est écartée : son cours et ses comptes ne vont peut-être plus ensemble."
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
        'regles': _COMMUNES + [_SANS_PER,
                               "Hors finance, immobilier et services aux collectivités, d'après le code d'activité déclaré à la SEC ou le secteur de l'appli.",
                               "Un rang pour la rentabilité du capital (résultat d'exploitation ÷ fonds de roulement d'exploitation et immobilisations "
                               "corporelles), un rang pour le rendement d'exploitation (résultat d'exploitation ÷ capitalisation, dettes comprises, trésorerie "
                               "déduite) ; les deux s'additionnent.",
                               f"Les {TAILLE} plus petits totaux ; à égalité, le plus grand chiffre d'affaires."] + _SUIVI},
    'redressement': {
        'nom': 'Fundlib Redressement',
        'calcule': "Parmi les sociétés les moins chères par rapport à leurs capitaux propres, celles dont les comptes s'améliorent : un score de Joseph "
                   "Piotroski de 8 ou 9.",
        'regles': _COMMUNES + [_SANS_PER, 'Le cinquième des sociétés au cours le plus bas par rapport aux capitaux propres.',
                               'Un score de Piotroski de 8 ou 9 ; un score mesuré sur 8 signaux au lieu de 9 compte tel quel.', _VENTES] + _SUIVI},
}
A_SAVOIR = ("Des calculs sur des comptes publiés, pas un conseil d'achat ni de vente. La liste de chaque indice n'est pas ici : seule son empreinte (SHA-256 du "
            "fichier exact, clé au hasard comprise) l'est, pour prouver sa date le jour où elle sera montrée. Le programme et les données sont publics : "
            "l'empreinte ne garde pas un secret.")

# --- Les bornes : au-delà, un fichier est abîmé ou une règle ne lit plus ce qu'elle croit lire, et rien ne s'écrit -----------------------------
# Mesuré le 25/12/2026 : 2 133 sociétés comparées, 664 classées par Greenblatt, 10 pour Prudence et 12 pour Redressement. Avec des cours plus bas de 40 % ou
# doublés, les comptes ne bougeant pas : 1 956 à 2 334 comparées, 627 à 702 classées, 30 à 2 pour Prudence, 12 à 13 pour Redressement.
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


def fenetre(jour, fermes, n=SEANCES_MAX):
    """La séance et les n d'avant : celles dont une clôture peut servir au niveau de ce jour."""
    jours = [jour]
    while len(jours) <= n:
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


def secteurs(d, symbole):
    """(le secteur d'après le code d'activité déclaré à la SEC, celui de la base livrée avec l'appli) ; None quand il n'y est pas.

    Le premier est dans societes-us.json, refait par un robot. Le second dans indice/secteurs-base.tsv, copie du catalogue de l'appli, qui écrit « AB.B » pour AB-B :
    aucun robot ne la refait, elle se compare au catalogue avant chaque liste."""
    base = d['secteurs_base']
    return (d['societes']['societes'].get(symbole) or {}).get('secteur') or None, base.get(symbole) or base.get(symbole.replace('-', '.'))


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
    if per is None and m['net_m'] is None:
        a_relire.append('ni bénéfice ni PER connus')
    if per is not None and c['exercice'] != comptes['fin_exercice']:
        a_relire.append("PER d'un autre exercice que les comptes")
    return {'symbole': symbole, 'nom': v['nom'], 'cik': v['cik'], 'secteurs': secteurs(d, symbole), 'cours': c['cours'], 'date_cours': c['date'],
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


def lien_sur(x):
    """Faux pour une société bénéficiaire sans PER : le robot des clôtures le laisse vide quand il doute que ce cours et ces comptes aillent ensemble (scission,
    grande activité vendue, division d'actions), et parfois pour une raison sans rapport (quelques centimes de bénéfice par action). Une perte n'a jamais de
    PER : son absence n'y dit rien."""
    return x['per'] is not None or not (x['net_m'] or 0) > 0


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
    sures = [x for x in lignes if lien_sur(x)]
    classees = [x for x in sures if any(x['secteurs']) and not SECTEURS_EXCLUS & set(x['secteurs'])
                and (x['roc_greenblatt'] or 0) > 0 and (x['rendement_ebit'] or 0) > 0]
    a, b = rangs(classees, 'roc_greenblatt'), rangs(classees, 'rendement_ebit')
    classees = [{**x, 'rang_rentabilite': a[x['symbole']], 'rang_rendement': b[x['symbole']], 'total_des_rangs': a[x['symbole']] + b[x['symbole']]} for x in classees]
    return {'beneficiaires_sans_per': len(lignes) - len(sures), 'classees': len(classees),
            'societes': sorted(classees, key=lambda x: (x['total_des_rangs'], *par_ventes(x)))[:TAILLE]}


def redressement(lignes):
    sures = [x for x in lignes if lien_sur(x)]
    comparees = sorted((x for x in sures if x['p_cp'] is not None), key=lambda x: (x['p_cp'], *par_ventes(x)))
    moins_cheres = comparees[:len(comparees) // PART_MOINS_CHERE]
    candidates = [x for x in moins_cheres if passe(x['piotroski'], 'min', PIOTROSKI_MIN)]
    return {'beneficiaires_sans_per': len(lignes) - len(sures), 'comparees': len(comparees), 'moins_cheres': len(moins_cheres), 'candidates': len(candidates),
            'societes': trente(candidates)}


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


FORMAT = 1  # du fichier public, pour l'appli : il change si une colonne ou une clé change de nom ou de sens
COLONNES = ['date', 'niveau', 'societes', 'cloturesAnciennes']  # une ligne de « niveaux », dans chaque indice
_CLES_PUBLIQUES = set('format a_savoir methode programme colonnes indices code nom calcule regles depart base listes date clotures de a societes empreinte niveaux '
                      'mois_sans_niveau'.split())
_TEXTE_PUBLIC = re.compile(r'\d{4}-\d\d(-\d\d)?|[0-9a-f]{64}')  # un mois, un jour, une empreinte


def controler_public(publie):
    """Refuse tout ce qui n'est pas prévu : dans le fichier public, un texte est une phrase fixe de ce programme, une date ou une empreinte."""
    fixes = {A_SAVOIR, METHODE, PROGRAMME, *INDICES, *COLONNES} | {t for i in INDICES.values() for t in (i['nom'], i['calcule'], *i['regles'])}
    def permis(x):
        if isinstance(x, dict):
            return set(x) <= _CLES_PUBLIQUES and all(map(permis, x.values()))
        if isinstance(x, list):
            return all(map(permis, x))
        return x in fixes or bool(_TEXTE_PUBLIC.fullmatch(x)) if isinstance(x, str) else nombre(x) is not None
    if not permis(publie):
        raise Refus('le fichier public contiendrait autre chose que des règles, des nombres, des dates et des empreintes')


def mois_entre(de, a):
    """Les mois (AAAA-MM) après `de`, jusqu'à `a` compris."""
    n = lambda mois: int(mois[:4]) * 12 + int(mois[5:7]) - 1
    return [f'{x // 12}-{x % 12 + 1:02}' for x in range(n(de) + 1, n(a) + 1)]


def controler_fichier(publie):
    """Relit indices-methodes.json en entier : la forme, les règles, l'ordre des dates, le 100 du départ, chaque mois publié ou dit sans niveau."""
    def exiger(vrai, quoi):
        if not vrai:
            raise Refus(f'indices-methodes.json : {quoi}')
    entier = lambda x: isinstance(x, int) and not isinstance(x, bool)
    croissantes = lambda dates: dates == sorted(set(dates))
    try:
        exiger(publie['format'] == FORMAT and publie['colonnes'] == COLONNES, 'un autre format que celui de ce programme')
        exiger([i['code'] for i in publie['indices']] == list(INDICES), 'les trois indices n\'y sont pas')
        for i in publie['indices']:
            textes = INDICES[i['code']]
            nom = textes['nom']
            exiger(all(i[c] == textes[c] for c in textes), f'{nom}, les règles publiées ne sont plus celles du programme ; une nouvelle idée est un nouvel indice')
            dates = [l['date'] for l in i['listes']]
            exiger(dates and croissantes(dates) and dates[0] == i['depart'] and i['base'] == BASE, f'{nom}, listes en désordre ou départ changé')
            exiger(all(re.fullmatch('[0-9a-f]{64}', l['empreinte']) and entier(l['societes']) and 0 < l['societes'] <= TAILLE for l in i['listes']),
                   f'{nom}, liste illisible')
            lignes, sans = i['niveaux'], i['mois_sans_niveau']
            for jour, n, societes, anciennes in lignes:
                exiger(date.fromisoformat(jour) and nombre(n) and n > 0 and entier(societes) and 0 < societes <= TAILLE and entier(anciennes)
                       and 0 <= anciennes <= societes, f'{nom}, ligne illisible au {jour}')
            exiger(not lignes and not sans or lignes[0][:2] == [i['depart'], BASE], f'{nom}, la série ne part pas de {BASE} au départ')
            mois = [l[0][:7] for l in lignes]
            exiger(croissantes(mois) and croissantes(sans), f'{nom}, mois en désordre ou en double')
            exiger(not lignes or sorted(mois[1:] + sans) == mois_entre(mois[0], mois[-1]), f'{nom}, un mois manque sans être dit, ou est dit deux fois')
    except (KeyError, TypeError, ValueError, IndexError, AttributeError) as e:
        raise Refus(f'indices-methodes.json : illisible ({type(e).__name__})') from e
    controler_public(publie)


def lire_publie(sortie):
    try:
        with open(sortie, encoding='utf-8') as f:
            publie = json.load(f)
    except FileNotFoundError as e:
        raise Refus(f'{os.path.basename(sortie)} est absent : publier les listes d\'abord') from e
    except ValueError as e:
        raise Refus(f'{os.path.basename(sortie)} : illisible') from e
    controler_fichier(publie)
    return publie


def ecrire_publie(publie, sortie):
    """Écrit le fichier entier à côté, le relit, puis le met à la place de l'ancien : jamais un fichier abîmé ou à moitié écrit. Un niveau par ligne."""
    controler_fichier(publie)
    texte = json.dumps(publie, ensure_ascii=False, indent=1) + '\n'
    texte = re.sub(r'\[\s+("\d{4}-\d\d-\d\d"),\s+([\d.]+),\s+(\d+),\s+(\d+)\s+\]', r'[\1, \2, \3, \4]', texte)
    brouillon = f'{sortie}.tmp'
    with open(brouillon, 'w', encoding='utf-8') as f:
        f.write(texte)
    try:
        if lire_publie(brouillon) != publie:
            raise Refus('le fichier relu n\'est pas celui qui devait être écrit')
        os.replace(brouillon, sortie)
    finally:
        if os.path.exists(brouillon):
            os.remove(brouillon)


def publier(dossier, jour, sortie=SORTIE):
    """Ajoute à indices-methodes.json l'empreinte des trois listes de ce jour. Ce qui est publié ne se réécrit jamais."""
    avant = {i['code']: i for i in lire_publie(sortie)['indices']} if os.path.exists(sortie) else {}
    indices = []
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
        i = avant.get(code, {'code': code, **textes, 'depart': liste['depart'], 'base': BASE, 'listes': [], 'niveaux': [], 'mois_sans_niveau': []})
        neuve = {'date': liste['date'], 'clotures': liste['clotures'], 'societes': len(liste['societes']), 'empreinte': empreinte(octets)}
        deja = next((l for l in i['listes'] if l['date'] == neuve['date']), None)
        if deja and deja != neuve:
            raise Refus(f'{textes["nom"]} : une autre empreinte est déjà publiée pour le {neuve["date"]}')
        indices.append({**i, 'listes': i['listes'] + ([] if deja else [neuve])})
    publie = {'format': FORMAT, 'a_savoir': A_SAVOIR, 'methode': METHODE, 'programme': PROGRAMME, 'colonnes': COLONNES, 'indices': indices}
    ecrire_publie(publie, sortie)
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


def lire_clotures(dossier, liste, seance, fermes, non_publies=()):
    """{symbole de la SEC: [px.Cloture]} depuis les clôtures qui ont servi à la liste. Tous les fichiers sont exigés : un fichier oublié donnerait un autre niveau
    sans que rien ne le dise. Un fichier que la SEC n'a pas publié (`non_publies`) peut manquer, sauf ceux des dix séances qui finissent au départ ou à la
    séance du niveau."""
    proches = {fichier_de(j, fermes) for jour in (date.fromisoformat(liste['depart']), seance) for j in fenetre(jour, fermes, SEANCES_ANCIENNE)}
    jour, noms = date.fromisoformat(min(x['date_cours'] for x in liste['societes'])), set(proches)
    while jour <= seance:
        noms.add(fichier_de(jour, fermes))
        jour += timedelta(days=1)
    chemins = {n: os.path.join(dossier, f'{n}.zip') for n in sorted(noms)}
    absents = [n for n, c in chemins.items() if not os.path.exists(c) and (n in proches or n not in non_publies)]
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

    titres, refus, ages = {}, [], {}
    for x in liste['societes']:
        s = x['symbole']
        if sorties.get(s, '9999') <= liste['depart']:
            continue  # partie avant le départ : elle n'entre pas, les autres se partagent sa place
        serie = px.sans_aberrants(series.get(px.cle(s), []))
        try:
            premiere = recente(serie, depart)
            if s not in sorties and (derniere := recente(serie, seance)).seance != seance.isoformat():
                ages[s] = [j.isoformat() for j in fenetre(seance, fermes)].index(derniere.seance)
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
            'clotures_anciennes': sum(n > SEANCES_ANCIENNE for n in ages.values()), 'ages': ages, 'poids': {s: v / total for s, v in valeurs.items()},
            'sorties': sorted(set(sorties) & {x['symbole'] for x in liste['societes']}),
            'divisions': {s: math.prod(k for _, k in d) for s, (_, _, d) in sorted(titres.items()) if d}}


def inscrire(octets, publie, seance, calculer, sans_niveau=()):
    """Le fichier public avec une ligne de plus pour un indice. octets : le fichier exact de la liste en vigueur ; calculer(liste, base) : son niveau (niveau).

    Une date publiée ne se réécrit pas, rien ne s'ajoute avant la dernière, et un mois sauté se dit (`sans_niveau`) : il reste alors sans niveau pour toujours."""
    liste, jour = json.loads(octets), seance.isoformat()
    i = next((i for i in publie['indices'] if i['code'] == liste.get('indice')), None)
    if i is None:
        raise Refus(f'indice inconnu : {liste.get("indice")}')
    lignes = i['niveaux']
    connus = {l[0]: l[1] for l in lignes}
    if jour in connus:
        raise Refus(f'{i["nom"]} : un niveau est déjà publié pour le {jour}, il ne se réécrit pas')
    if lignes and jour < lignes[-1][0]:
        raise Refus(f'{i["nom"]} : le {jour} est avant le dernier niveau publié ({lignes[-1][0]})')
    if not lignes and jour != i['depart']:
        raise Refus(f'{i["nom"]} : le premier niveau est celui du départ ({i["depart"]})')
    # le jour où une liste en remplace une autre se calcule encore avec l'ancienne ; la nouvelle part du niveau atteint ce jour-là
    en_vigueur = [l for l in i['listes'] if l['date'] < jour or l['date'] == i['depart']][-1]
    if empreinte(octets) != en_vigueur['empreinte']:
        raise Refus(f'{i["nom"]} : ce fichier n\'est pas la liste en vigueur le {jour} (celle du {en_vigueur["date"]}, à l\'octet près)')
    sautes = mois_entre(lignes[-1][0], jour)[:-1] if lignes else []
    if sorted(sans_niveau) != sautes:
        raise Refus(f'{i["nom"]} : ' + (f'aucun niveau pour {", ".join(sautes)} ; les publier d\'abord, ou le dire (--sans-niveau, une fois par mois sauté)' if sautes
                                       else 'aucun mois n\'est sauté'))
    base = BASE if en_vigueur['date'] == i['depart'] else connus.get(en_vigueur['date'])
    if base is None:
        raise Refus(f'{i["nom"]} : la liste part du niveau du {en_vigueur["date"]}, qui n\'est pas publié')
    r = calculer(liste, base)
    ligne = [jour, r['niveau'], r['societes'], r['clotures_anciennes']]
    plus = {**i, 'niveaux': lignes + [ligne], 'mois_sans_niveau': i['mois_sans_niveau'] + sautes}
    return {**publie, 'indices': [plus if x is i else x for x in publie['indices']]}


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
    for nom in ('niveau', 'inscrire'):
        p = c.add_parser(nom)
        p.add_argument('liste')
        p.add_argument('--seance', type=date.fromisoformat, required=True, help='la dernière séance d\'un mois')
        p.add_argument('--clotures', required=True, metavar='DOSSIER', help='les fichiers « Fails-to-Deliver » de la SEC')
        p.add_argument('--fichier-absent', action='append', default=[], metavar='NOM', help='un fichier que la SEC n\'a pas publié (cnsfails202605a)')
        p.add_argument('--evenements', help='les sorties, divisions et mouvements relus (JSON)')
        p.add_argument('--faits', help='companyfacts.zip, pour lire une division dans les rapports')
        if nom == 'niveau':
            p.add_argument('--base', type=float, default=BASE, help='le niveau atteint au départ de cette liste, à partir de la deuxième année')
        else:
            p.add_argument('--sans-niveau', action='append', default=[], metavar='AAAA-MM', help='un mois sauté, qui restera sans niveau')
            p.add_argument('--sortie', default=SORTIE)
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
        with open(o.liste, 'rb') as f:
            octets = f.read()
        def calculer(liste, base):
            fermes = px.fermetures()
            return niveau(liste, lire_clotures(o.clotures, liste, o.seance, fermes, o.fichier_absent), o.seance, fermes,
                          lire_evenements(o.evenements, liste) if o.evenements else (), lecteur_de_rapports(o.faits), base)
        if o.commande == 'niveau':
            print(json.dumps(calculer(json.loads(octets), o.base), ensure_ascii=False, indent=1))
        else:
            publie = inscrire(octets, lire_publie(o.sortie), o.seance, calculer, o.sans_niveau)
            ecrire_publie(publie, o.sortie)
            i = next(i for i in publie['indices'] if i['code'] == json.loads(octets)['indice'])
            print(f"{i['nom']} : " + ', '.join(f'{c} {v}' for c, v in zip(COLONNES, i['niveaux'][-1])))
    return 0


def main(argv=None):
    try:
        return lancer(arguments().parse_args(argv))
    except Refus as e:
        print(f'Refusé : {e}')
        return 1


if __name__ == '__main__':
    sys.exit(main())
