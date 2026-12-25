"""Trois indices par méthode, suivis dans le temps : Fundlib Prudence (Graham), Fundlib Rentabilité (Greenblatt) et Fundlib Redressement (Piotroski).
Les règles, pour un lecteur : indice/METHODE-INDICES.md. La règle de choix, une fois publiée, ne change plus : une nouvelle idée est un nouvel indice.

Le dernier jour de bourse de décembre, dans l'ordre :

    python3 indice/indices_methodes.py choisir                     compte les sociétés de chaque indice, n'écrit rien
    python3 indice/indices_methodes.py figer DOSSIER_PRIVE         écrit chaque liste, avec une clé au hasard, et son fichier d'événements, vide
    python3 indice/indices_methodes.py publier DOSSIER_PRIVE       écrit indices-methodes.json : règles, nombre de sociétés, empreintes
    python3 indice/indices_methodes.py verifier LISTE.json         cette liste est-elle bien celle dont l'empreinte a été publiée ?

Une fois par mois, quand la SEC a publié les clôtures de la dernière séance :

    python3 indice/indices_methodes.py niveau DOSSIER_PRIVE prudence --seance 2027-01-29 --clotures DOSSIER --faits companyfacts.zip
    python3 indice/indices_methodes.py inscrire DOSSIER_PRIVE prudence …      le même calcul, ajouté à indices-methodes.json

Le dossier privé contient toutes les listes de l'indice depuis son départ, chacune avec son fichier d'événements : ce qu'une personne a lu et inscrit (voir
EVENEMENTS). --clotures : les fichiers « Fails-to-Deliver » de la SEC (cnsfails202701a.zip…) depuis le départ de l'indice, à garder. --faits : l'archive des
rapports de la SEC, où se lit le nombre d'actions.

Les listes et les événements restent hors de ce dépôt, qui est public. Ce qui s'écrit ici, et ce que disent choisir, figer, publier, verifier et une
inscription réussie, ne nomme jamais une société. `niveau` et les refus, eux, en nomment : ils se lancent dans le dépôt privé, jamais dans un robot d'ici, dont
le journal est public.
"""
import argparse
import calendar
import functools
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
PART_MAX = 0.10          # par société, au départ et quand la part d'une société sortie se répartit ; ce qui n'y tient pas n'est pas placé et ne varie pas
SEANCES_MAX = 60         # une clôture plus ancienne ne donne pas de niveau. À une fin de mois, 11 % des titres n'en ont pas depuis plus de dix séances
SEANCES_ANCIENNE = 10    # au-delà, la clôture sert, mais elle est comptée à côté du niveau (cloturesAnciennes)

MOIS_D_ATTENTE = 3       # un fichier de la SEC pas encore paru s'attend trois mois après la séance ; ensuite, on fait sans lui
AGE_ANNUAIRE = 200       # jours : comptes-us.json est refait chaque trimestre ; un symbole ou un numéro changé à la fin d'une liste s'y voit au plus tard d'ici là
ACTIONS_CHANGEES = 1.12  # le nombre d'actions d'un rapport à l'autre : au-delà de 12 %, une personne lit pourquoi. 2,5 fois par an environ pour 50 sociétés

_COMMUNES = ['Sociétés cotées à New York qui publient un rapport annuel américain, en dollars ; une ligne par société.',
             f"Capitalisation d'au moins {CAP_MIN_M} millions de dollars, d'après la dernière clôture publiée par la SEC ; comptes de moins de 18 mois.",
             'Une donnée qui manque écarte la société.']
_PARTS = ['Liste refaite une fois par an, le dernier jour de bourse de décembre.',
          f"Parts égales au départ, {PART_MAX * 100:.0f} % au plus par société ; avec moins de dix sociétés, le reste n'est pas placé et ne varie pas.",
          "Une société rachetée ou retirée de la cote sort à son dernier cours connu ; sa part va aux autres, sans en porter une au-dessus de "
          f"{PART_MAX * 100:.0f} %, et le reste n'est plus placé.",
          "Une division d'actions ne change pas le niveau ; après une scission, la valeur des actions reçues s'ajoute à la part de la société d'origine.",
          'Dividendes non comptés.']
_SANS_PER = "Une société bénéficiaire dont le PER ne se calcule pas sûrement est écartée : son cours et ses comptes ne vont peut-être plus ensemble."
_VENTES = f"{TAILLE} sociétés au plus : au-delà, les plus grandes par le chiffre d'affaires."
INDICES = {
    'prudence': {
        'nom': 'Fundlib Prudence',
        'calcule': "Les sociétés qui remplissent sept critères d'après Benjamin Graham, sans celui des vingt ans de dividendes : actif à court terme au moins double "
                   "des dettes à court terme, dix ans sans perte, prix modéré par rapport au bénéfice et aux capitaux propres.",
        'regles': _COMMUNES + ['Liquidité courante de 2 au moins ; fonds de roulement au moins égal à la dette à long terme.',
                               'Aucune perte sur 10 ans ; bénéfice en hausse de 33 % au moins sur 10 ans (moyennes de 3 ans).',
                               'PER de 15 au plus ; PER × cours ÷ capitaux propres de 22,5 au plus.', _VENTES] + _PARTS},
    'rentabilite': {
        'nom': 'Fundlib Rentabilité',
        'calcule': f"Les {TAILLE} premières du classement de Joel Greenblatt : une forte rentabilité du capital et un prix bas par rapport au résultat "
                   "d'exploitation.",
        'regles': _COMMUNES + [_SANS_PER,
                               "Hors finance, immobilier et services aux collectivités, d'après le code d'activité déclaré à la SEC ou le secteur de l'appli.",
                               "Un rang pour la rentabilité du capital (résultat d'exploitation ÷ capital d'exploitation : fonds de roulement d'exploitation et "
                               "immobilisations corporelles), un rang pour le rendement d'exploitation (résultat d'exploitation ÷ capitalisation, dettes "
                               "comprises, trésorerie déduite) ; les deux s'additionnent.",
                               "Les biens corporels publiés sur une autre ligne (puits, mines, matériel loué…) comptent quand le bilan le prouve ; s'il reste un doute sur "
                               "plus d'un cinquième des immobilisations, pas de rang.",
                               "Pas de rang sans résultat d'exploitation positif, ni avec un capital d'exploitation nul ou négatif : le rapport n'a plus de sens.",
                               f"Les {TAILLE} plus petits totaux ; à égalité, le plus grand chiffre d'affaires."] + _PARTS},
    'redressement': {
        'nom': 'Fundlib Redressement',
        'calcule': "Parmi les sociétés les moins chères par rapport à leurs capitaux propres, celles dont les comptes s'améliorent : un score de Joseph "
                   "Piotroski de 8 ou 9.",
        'regles': _COMMUNES + [_SANS_PER, 'Le cinquième des sociétés au cours le plus bas par rapport aux capitaux propres.',
                               'Un score de Piotroski de 8 ou 9 ; un score mesuré sur 8 signaux au lieu de 9 compte tel quel.', _VENTES] + _PARTS},
}
# D'où viennent les clôtures, et à quel rythme : cela peut s'améliorer. Une version de plus s'ajoute à la fin, avec la date où elle commence ; une version publiée
# ne se retouche pas, et aucune ne s'applique au passé.
SUIVI = [{'date': '2026-12-31', 'regles': [
    f"Un niveau par mois, à la dernière séance, avec les clôtures que la SEC publie ; clôture la plus proche d'avant, {SEANCES_MAX} séances au plus.",
    "Un fichier de la SEC pas encore paru trois mois après la séance n'est plus attendu : le niveau se calcule avec les clôtures d'avant.",
    "Un niveau publié ne change jamais. Une erreur trouvée après coup se corrige dans le niveau suivant, recalculé depuis le départ ; la correction, en points, est "
    "écrite à côté.",
    f"À côté de chaque niveau, aussi : le nombre de sociétés, celui des clôtures vieilles de plus de {SEANCES_ANCIENNE} séances, celui des événements inscrits à la "
    "main depuis le départ (sorties, divisions, scissions…), et l'empreinte de leurs fichiers."]}]
A_SAVOIR = ("Des calculs sur des comptes publiés, pas un conseil d'achat ni de vente. La liste de chaque indice n'est pas ici : seule son empreinte (SHA-256 du "
            "fichier exact, clé au hasard comprise) l'est, pour prouver son contenu le jour où elle sera montrée. Le programme et les données sont publics : "
            "l'empreinte ne garde pas un secret.")

# --- Les bornes : un avertissement à lire --------------------------------------------------------------------------------
# Hors de ses bornes, un indice ne se fige pas tant qu'une personne n'a pas lu pourquoi (--passer-outre) ; les autres se figent. Ce ne sont pas des règles des
# indices : elles disent qu'un fichier est peut-être abîmé, ou qu'une règle ne lit plus ce qu'elle croit lire.
# Mesuré le 25/12/2026 : 2 133 sociétés comparées, 791 classées par Greenblatt, 11 pour Prudence et 12 pour Redressement.
COMPAREES = (1400, 3000)     # un tiers de moins : des cours ou des comptes manquent ; un tiers de plus : des lignes en double, ou la taille ne trie plus
CLASSEES = (500, 1200)
CANDIDATES_MAX = 100         # au-delà, un critère ne trie plus
CONNUES = {                  # la part des sociétés comparées dont chaque mesure est connue, ce jour-là ; un tiers de moins : une colonne se vide
    'prudence': {'liquidite': 0.78, 'couverture_fdr': 0.75, 'pertes_10': 0.77, 'benefice_10': 0.57, 'per': 0.73, 'cp_m': 0.99},
    'rentabilite': {'roc_greenblatt': 0.55, 'ebit_m': 0.77, 'dette_fin_m': 0.91, 'treso_m': 0.98, 'per': 0.73},
    'redressement': {'piotroski': 0.77, 'cp_m': 0.99, 'per': 0.73}}
PEU = 5                      # moins de sociétés que cela : dit, mais ne bloque rien (peu_de_societes)
AGE_FICHIER_COMPTES = 130    # jours : comptes-us.json est refait chaque trimestre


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
    """Les fichiers du dépôt, et l'empreinte de chacun (avec celles de ce programme et de la méthode) : une liste dit de quoi elle vient."""
    lus = {}
    for nom in FICHIERS + [PROGRAMME, METHODE]:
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
    return {'symbole': symbole, 'nom': v['nom'], 'cik': v['cik'], **({'ancien_cik': v['ancien_cik']} if v.get('ancien_cik') else {}), 'secteurs': secteurs(d, symbole), 'cours': c['cours'], 'date_cours': c['date'],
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
    connues = {m: sum(x[m] is not None for x in lignes) / max(len(lignes), 1) for l in CONNUES.values() for m in l}
    # la plus ancienne clôture parmi toutes les sociétés comparées, pas dans une liste : le fichier public ne dit rien d'une liste
    return {'jour': jour.isoformat(), 'univers': len(lignes), 'clotures': {'de': min(dates, default=None), 'a': max(dates, default=None)},
            'donnees': d['empreintes'], 'connues': connues, 'ecartees': {**ecartees, **doubles},
            'indices': {'prudence': prudence(lignes), 'rentabilite': rentabilite(lignes), 'redressement': redressement(lignes)}}


def hors_bornes(choix):
    """{indice: [ce qui sort de ses bornes]}, sans les indices où tout est normal. Le nombre de sociétés retenues n'en est pas : voir peu_de_societes."""
    points = {code: [] for code in INDICES}
    def borner(codes, quoi, n, bas, haut):
        if not bas <= n <= haut:
            for code in codes:
                points[code].append(f'{quoi} : {n}, attendu de {bas} à {haut}')
    i = choix['indices']
    borner(INDICES, 'sociétés comparées', choix['univers'], *COMPAREES)
    borner(['prudence'], 'sociétés qui passent les critères', i['prudence']['candidates'], 0, CANDIDATES_MAX)
    borner(['rentabilite'], 'sociétés classées', i['rentabilite']['classees'], *CLASSEES)
    borner(['redressement'], 'sociétés qui ont le score', i['redressement']['candidates'], 0, CANDIDATES_MAX)
    for code, mesures in CONNUES.items():
        for m, part in mesures.items():
            if choix['connues'][m] < part * 2 / 3:
                points[code].append(f"{m} : connu pour {choix['connues'][m]:.0%} des sociétés, au lieu de {part:.0%}")
    return {code: p for code, p in points.items() if p}


def peu_de_societes(n):
    """Une phrase quand il y a très peu de sociétés ; None sinon. Rien n'est bloqué."""
    if n >= PEU:
        return None
    if not n:
        return "aucune société : rien n'est placé, l'indice reste plat"
    return f"moins de cinq : {1 - n * PART_MAX:.0%} de l'indice n'est pas placé"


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


def nom_des_evenements(code, jour):
    return f'{code}-{jour}-evenements.json'


def nouvelle_cle():
    return secrets.token_hex(16)


def en_texte(contenu):
    return (json.dumps(contenu, ensure_ascii=False, indent=1) + '\n').encode()


def figer(choix, dossier, essai=False, aujourdhui=None, cle=nouvelle_cle, passer_outre=()):
    """Écrit la liste datée de chaque indice dans un dossier hors du dépôt public, et à côté le fichier de ses événements, vide ; chacun avec sa clé de 128 bits.
    ({code: (chemin de la liste, empreinte)}, {code: pourquoi il n'a pas été figé}).

    La clé empêche de retrouver la liste en essayant des listes jusqu'à tomber sur l'empreinte. Un indice hors de ses bornes n'empêche pas les autres ; il se fige
    quand son nom est dans `passer_outre`, après lecture. Une liste figée ne se refait pas."""
    if dans_le_depot_public(dossier):
        raise Refus(f'{dossier} est dans le dépôt public : une liste ne s\'y écrit jamais')
    jour = date.fromisoformat(choix['jour'])
    if jour != (aujourdhui or date_du_jour()):
        raise Refus(f'une liste se fige le jour même, pas le {jour}')
    if not essai and jour != derniere_seance_du_mois(jour.replace(month=12), px.fermetures()):
        raise Refus(f'le {jour} n\'est pas le dernier jour de bourse de décembre (--essai pour une répétition)')
    points, figees, refuses = hors_bornes(choix), {}, {}
    for code, i in choix['indices'].items():
        chemin, evenements = (os.path.join(dossier, nom(code, choix['jour'])) for nom in (nom_de_liste, nom_des_evenements))
        if os.path.exists(chemin) or os.path.exists(evenements):
            refuses[code] = f'{os.path.basename(chemin)} existe déjà : une liste figée ne se refait pas'
        elif code in points and code not in passer_outre:
            refuses[code] = 'hors de ses bornes, à lire : ' + ' ; '.join(points[code])
        else:
            tete = {'indice': code, 'nom': INDICES[code]['nom'], 'date': choix['jour'], 'depart': choix['jour'], **({'essai': True} if essai else {})}
            octets = en_texte({**tete, 'cle': cle(), 'calcule': INDICES[code]['calcule'], 'regles': INDICES[code]['regles'], 'clotures': choix['clotures'],
                               'donnees': choix['donnees'], 'univers': choix['univers'], **i})
            os.makedirs(dossier, exist_ok=True)
            for c, o in ((chemin, octets), (evenements, en_texte({**tete, 'cle': cle(), 'evenements': []}))):
                with open(c, 'xb') as f:
                    f.write(o)
            figees[code] = (chemin, empreinte(octets))
    return figees, refuses


FORMAT = 1  # du fichier public, pour l'appli : il change si une colonne ou une clé change de nom ou de sens
# une ligne de « niveaux », dans chaque indice ; correction : de combien de points le niveau d'avant serait différent, recalculé avec ce qu'on sait aujourd'hui (0 le
# plus souvent) ; evenements : ceux inscrits depuis le départ de l'indice, et empreinteEvenements, leurs fichiers exacts, bout à bout dans l'ordre des listes
COLONNES = ['date', 'niveau', 'correction', 'societes', 'cloturesAnciennes', 'evenements', 'empreinteEvenements']
_CLES_PUBLIQUES = set('format a_savoir methode programme colonnes suivi indices code nom calcule regles depart base listes date clotures de a societes empreinte '
                      'empreinte_methode niveaux mois_sans_niveau'.split())
_EMPREINTE = re.compile('[0-9a-f]{64}')
_TEXTE_PUBLIC = re.compile(r'\d{4}-\d\d(-\d\d)?|[0-9a-f]{64}')  # un mois, un jour, une empreinte


def controler_public(publie):
    """Refuse tout ce qui n'est pas prévu : dans le fichier public, un texte est une phrase fixe de ce programme, une date ou une empreinte."""
    fixes = {A_SAVOIR, METHODE, PROGRAMME, *INDICES, *COLONNES} | {t for v in SUIVI for t in v['regles']}
    fixes |= {t for i in INDICES.values() for t in (i['nom'], i['calcule'], *i['regles'])}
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


def en_vigueur(i, jour):
    """Les listes d'un indice (son entrée publiée) avec lesquelles se calcule un jour, de la première à celle en vigueur. Le jour où une liste en remplace une autre se
    calcule encore avec l'ancienne ; la nouvelle part du niveau atteint ce jour-là."""
    return [l for l in i['listes'] if l['date'] < jour or l['date'] == i['depart']]


def controler_fichier(publie):
    """Relit indices-methodes.json en entier : la forme, les règles, l'ordre des dates, le 100 du départ, chaque mois publié ou dit sans niveau ; des
    événements qui ne disparaissent pas ; et, pour une même liste, des sociétés qui ne reviennent pas, sauf correction."""
    def exiger(vrai, quoi):
        if not vrai:
            raise Refus(f'indices-methodes.json : {quoi}')
    entier = lambda x: isinstance(x, int) and not isinstance(x, bool)
    croissantes = lambda dates: dates == sorted(set(dates))
    try:
        exiger(publie['format'] == FORMAT and publie['colonnes'] == COLONNES, 'un autre format que celui de ce programme')
        exiger(publie['suivi'] and publie['suivi'] == SUIVI[:len(publie['suivi'])], 'une version publiée du suivi a changé ; une version de plus s\'ajoute à la fin')
        codes = [i['code'] for i in publie['indices']]
        exiger(codes and codes == [c for c in INDICES if c in codes], 'des indices inconnus, en double ou en désordre')
        for i in publie['indices']:
            textes = INDICES[i['code']]
            nom = textes['nom']
            exiger(all(i[c] == textes[c] for c in textes), f'{nom}, les règles publiées ne sont plus celles du programme ; une nouvelle idée est un nouvel indice')
            dates = [l['date'] for l in i['listes']]
            exiger(dates and croissantes(dates) and dates[0] == i['depart'] and i['base'] == BASE, f'{nom}, listes en désordre ou départ changé')
            exiger(all(_EMPREINTE.fullmatch(l[c]) for l in i['listes'] for c in ('empreinte', 'empreinte_methode'))
                   and all(entier(l['societes']) and 0 <= l['societes'] <= TAILLE for l in i['listes']), f'{nom}, liste illisible')
            lignes, sans, avant = i['niveaux'], i['mois_sans_niveau'], None
            for jour, n, correction, societes, anciennes, evenements, e in lignes:
                exiger(date.fromisoformat(jour) and nombre(n) and n > 0 and nombre(correction) is not None and entier(societes) and entier(anciennes)
                       and 0 <= anciennes <= societes and entier(evenements) and evenements >= 0 and _EMPREINTE.fullmatch(e), f'{nom}, ligne illisible au {jour}')
                liste = en_vigueur(i, jour)[-1]
                exiger(societes <= liste['societes'], f'{nom}, plus de sociétés au {jour} que dans sa liste')
                if avant:
                    exiger(evenements >= avant[2], f'{nom}, un événement disparaît au {jour}')
                    exiger(avant[0] is not liste or societes <= avant[1] or correction, f'{nom}, une société revient au {jour}')
                avant = liste, societes, evenements
            exiger(not lignes and not sans or lignes[0][:3] == [i['depart'], BASE, 0], f'{nom}, la série ne part pas de {BASE} au départ')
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
    if isinstance(publie, dict) and 'a_savoir' in publie:
        publie['a_savoir'] = A_SAVOIR  # un avertissement, pas une règle : celui du programme prend sa place
    controler_fichier(publie)
    return publie


def ecrire_publie(publie, sortie):
    """Écrit le fichier entier à côté, le relit, puis le met à la place de l'ancien : jamais un fichier abîmé ou à moitié écrit. Un niveau par ligne."""
    publie = {**publie, 'suivi': SUIVI}
    controler_fichier(publie)
    texte = json.dumps(publie, ensure_ascii=False, indent=1) + '\n'
    texte = re.sub(r'\[\s+("\d{4}-\d\d-\d\d",[^\[\]{}]+?)\s+\]', lambda m: '[' + re.sub(r'\s+', ' ', m[1]) + ']', texte)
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
    """Ajoute à indices-methodes.json l'empreinte des listes figées ce jour-là. Un indice sans liste ce jour-là n'empêche pas les autres ; ce qui est publié ne se
    réécrit jamais. Rend (le fichier, les indices sans liste)."""
    indices = {i['code']: i for i in lire_publie(sortie)['indices']} if os.path.exists(sortie) else {}
    absents = []
    for code, textes in INDICES.items():
        chemin = os.path.join(dossier, nom_de_liste(code, jour))
        if not os.path.exists(chemin):
            absents.append(code)
            continue
        with open(chemin, 'rb') as f:
            octets = f.read()
        liste = json.loads(octets)
        if liste.get('essai') and dans_le_depot_public(sortie):
            raise Refus('un essai ne se publie pas')
        if (liste['indice'], liste['date']) != (code, jour.isoformat()):
            raise Refus(f'{os.path.basename(chemin)} est la liste {liste["indice"]} du {liste["date"]}')
        i = indices.get(code, {'code': code, **textes, 'depart': liste['depart'], 'base': BASE, 'listes': [], 'niveaux': [], 'mois_sans_niveau': []})
        neuve = {'date': liste['date'], 'clotures': liste['clotures'], 'societes': len(liste['societes']), 'empreinte': empreinte(octets),
                 'empreinte_methode': liste['donnees'][METHODE]}
        deja = next((l for l in i['listes'] if l['date'] == neuve['date']), None)
        if deja and deja != neuve:
            raise Refus(f'{textes["nom"]} : une autre empreinte est déjà publiée pour le {neuve["date"]}')
        indices[code] = {**i, 'listes': i['listes'] + ([] if deja else [neuve])}
    if len(absents) == len(INDICES):
        raise Refus(f'aucune liste du {jour} dans ce dossier')
    publie = {'format': FORMAT, 'a_savoir': A_SAVOIR, 'methode': METHODE, 'programme': PROGRAMME, 'colonnes': COLONNES, 'suivi': SUIVI,
              'indices': [indices[c] for c in INDICES if c in indices]}
    ecrire_publie(publie, sortie)
    return publie, absents


def verifier(octets, publie):
    """(nom de l'indice, date) de la liste publiée qui a cette empreinte ; None si aucune."""
    e = empreinte(octets)
    return next(((i['nom'], l['date']) for i in publie['indices'] for l in i['listes'] if l['empreinte'] == e), None)


# --- Les événements d'une liste -------------------------------------------------------------------------------------------

EVENEMENTS = """Le fichier des événements d'une liste : {"indice", "date", "cle", "evenements": [...]}, créé vide par figer, à côté d'elle. Un événement découvert
après coup s'y ajoute avec sa vraie date, même si une autre liste a pris la suite : le niveau suivant se recalcule depuis le départ. Une erreur s'y corrige ; un
événement inscrit à tort devient « relu », il ne s'efface pas. Chaque événement :
"cik" (le numéro de la société à la SEC, celui de la liste), "type", "date" (AAAA-MM-JJ), "source" (le document lu), et ce que demande son type :
- "sortie" : rachetée ou retirée de la cote ; date : son dernier jour de cotation.
- "symbole" : elle change de symbole ; "nouveau" : le nouveau, à partir de cette date.
- "numero" : elle change de numéro à la SEC après une réorganisation ; "numero" : le nouveau ; date : du jour où il prend la suite, avant son premier rapport.
  "cik" reste celui de la liste.
- "division" : "rapport", le nombre de nouvelles actions pour une ancienne (2 ; 1.2 pour six contre cinq ; 0.5 pour un regroupement de deux en une).
- "scission" : "rapport", le nombre d'actions de la nouvelle société reçues pour une ancienne action (d'avant tout regroupement du même jour, qui
  s'inscrit à part comme une division) ; "nouveau" : le symbole de la nouvelle société.
- "relu" : un vrai mouvement du cours, ou du nombre d'actions (émission, rachat d'actions, fusion), lu et compris ; rien n'est corrigé."""
CHAMPS = {'sortie': [], 'symbole': ['nouveau'], 'numero': ['numero'], 'division': ['rapport'], 'scission': ['rapport', 'nouveau'], 'relu': []}


def lire_evenements(octets, liste):
    """Les événements inscrits à la main pour cette liste. octets : le fichier exact, dont l'empreinte se publie à côté du niveau."""
    f = json.loads(octets)
    if not isinstance(f, dict) or (f.get('indice'), f.get('date')) != (liste['indice'], liste['date']) or not isinstance(f.get('evenements'), list):
        raise Refus('ce n\'est pas le fichier des événements de cette liste')
    noms = {x['cik']: x['symbole'] for x in liste['societes']}
    for e in f['evenements']:
        qui = noms.get(e.get('cik'))
        if qui is None:
            raise Refus(f'événement : le numéro {e.get("cik")} n\'est pas dans la liste')
        if e.get('type') not in CHAMPS:
            raise Refus(f'{qui} : type d\'événement inconnu ({e.get("type")})')
        try:
            date.fromisoformat(e['date'])
        except (KeyError, TypeError, ValueError):
            raise Refus(f'{qui} : date illisible ({e.get("date")})') from None
        if not str(e.get('source') or '').strip():
            raise Refus(f'{qui} : un événement demande sa source')
        if 'nouveau' in CHAMPS[e['type']] and not px.cle(str(e.get('nouveau') or '')):
            raise Refus(f'{qui} : « nouveau » est le symbole à suivre')
        if 'numero' in CHAMPS[e['type']] and not (isinstance(e.get('numero'), int) and e['numero'] > 0 and e['numero'] != e['cik']):
            raise Refus(f'{qui} : « numero » est son nouveau numéro à la SEC, un nombre')
        if 'rapport' in CHAMPS[e['type']] and not (nombre(e.get('rapport')) and e['rapport'] > 0 and (e['type'] == 'scission' or e['rapport'] != 1)):
            raise Refus(f'{qui} : « rapport » est un nombre d\'actions nouvelles pour une ancienne')
    return f['evenements']


# --- Les clôtures de la SEC -----------------------------------------------------------------------------------------------

def fichier_de(seance, fermes):
    """Le fichier de la SEC qui porte la clôture d'une séance. Une ligne donne la clôture de la séance d'avant sa date : celle du 31 décembre est dans le
    premier fichier de janvier, publié à la fin du mois."""
    jour = seance + timedelta(days=1)
    while not ouverte(jour, fermes):
        jour += timedelta(days=1)
    return f'cnsfails{jour:%Y%m}{"a" if jour.day <= 15 else "b"}'


def trois_mois_apres(jour):
    an, mois = jour.year + (jour.month + MOIS_D_ATTENTE - 1) // 12, (jour.month + MOIS_D_ATTENTE - 1) % 12 + 1
    return date(an, mois, min(jour.day, calendar.monthrange(an, mois)[1]))


def lire_clotures(dossier, liste, seance, fermes, evenements=(), non_publies=(), aujourdhui=None):
    """({symbole de la SEC: [px.Cloture]}, les fichiers dont on se passe), depuis les clôtures qui ont servi à la liste.

    Tous les fichiers sont exigés : un fichier oublié donnerait un autre niveau sans que rien ne le dise. On se passe de l'un d'eux si une personne dit que la SEC
    ne l'a pas publié (`non_publies`) et que trois mois ont passé depuis la dernière séance qu'il devait donner. Après une scission, les fichiers d'après la
    séance servent aussi, s'ils sont là : la première clôture de la nouvelle société peut y être."""
    derniere, jour = {}, date.fromisoformat(min([x['date_cours'] for x in liste['societes']], default=liste['depart']))
    while jour <= seance:
        if ouverte(jour, fermes):
            derniere[fichier_de(jour, fermes)] = jour
        jour += timedelta(days=1)
    chemin = lambda n: os.path.join(dossier, f'{n}.zip')
    manquent = [n for n in derniere if not os.path.exists(chemin(n))]
    tot = [n for n in manquent if n not in non_publies or (aujourdhui or date_du_jour()) < trois_mois_apres(derniere[n])]
    if tot:
        raise Refus(' ; '.join(f'{n} : fichier absent, ou pas encore publié par la SEC ; sans lui à partir du {trois_mois_apres(derniere[n])}' for n in tot))
    noms = [n for n in derniere if n not in manquent]
    if any(e['type'] == 'scission' and e['date'] <= seance.isoformat() for e in evenements):
        noms += sorted({n[:-4] for n in os.listdir(dossier) if re.fullmatch(r'cnsfails\d{6}[ab]\.zip', n) and n[:-4] > max(derniere)})
    cles = {px.cle(s) for s in [x['symbole'] for x in liste['societes']] + [e['nouveau'] for e in evenements if 'nouveau' in CHAMPS[e['type']]]}
    try:
        return px.series([chemin(n) for n in noms], cles, fermes), manquent
    except px.FichierIllisible as e:
        raise Refus(str(e)) from e


def serie_de(x, evenements, series, fin):
    """Les clôtures d'une société jusqu'à `fin`, d'un symbole à l'autre quand elle en change."""
    noms = [('', x['symbole'])] + sorted((e['date'], e['nouveau']) for e in evenements if e['type'] == 'symbole')
    suite = []
    for (de, symbole), (a, _) in zip(noms, noms[1:] + [('9999', None)]):
        suite += [c for c in series.get(px.cle(symbole), []) if de <= c.seance < a and c.seance <= fin]
    return px.sans_aberrants(suite)


# --- Ce qu'une personne doit lire -------------------------------------------------------------------------------------------

def rapports_de(x, evenements, rapports):
    """Les rapports d'une société, d'un numéro à l'autre quand elle en change ; rapports(numéro) : na.depots. Chaque numéro ne compte que pour son temps : l'ancien
    peut rester celui d'une filiale qui publie encore, et le nouveau avoir été celui d'une autre entreprise.

    ancien_cik : elle venait d'en changer quand la liste a été faite ; ses anciens rapports comptent jusqu'au premier du nouveau numéro."""
    numeros = [('', x['cik'])] + sorted((e['date'], e['numero']) for e in evenements if e['type'] == 'numero')
    res = {}
    for (de, numero), (a, _) in zip(numeros, numeros[1:] + [('9999', None)]):
        res.update({n: r for n, r in rapports(numero).items() if de <= r['depot'] < a})
    if x.get('ancien_cik'):
        premier = min((r['depot'] for r in res.values() if r['forme'] in na.PERIODIQUES), default='9999')
        res.update({n: r for n, r in rapports(x['ancien_cik']).items() if r['depot'] < premier})
    return res


CROYABLE = (0.7, 1.4)  # le cours d'après une division ou une scission, ramené à l'ancienne action, ÷ celui d'avant : au-delà, ce qui est inscrit n'est pas juste


def division_lue(rapports, serie, depuis, a, b):
    """Le rapport d'une division d'actions entre les clôtures a et b, lu dans les rapports déposés à la SEC (na.depots) ; None si rien ne le prouve. Il est
    proposé à la personne qui lit, jamais appliqué seul.

    Le premier rapport trimestriel d'après republie les trimestres passés à la nouvelle échelle (na.facteur). Un second saut depuis le rapport d'avant : on ne sait
    plus lequel est la division. depuis : la clôture de la liste, avant laquelle le robot des clôtures n'a vu aucun saut depuis le rapport d'avant."""
    compte = lambda x: (na.page_de_garde(x) or na.temoins(x))[0]
    lisibles = sorted((x['depot'], n) for n, x in rapports.items() if x['forme'] in na.PERIODIQUES and na.periode(x) and compte(x))
    avant, apres = [l for l in lisibles if l[0] <= a.seance], [l for l in lisibles if l[0] > b.seance]
    if not avant or not apres or px.rupture(serie, max(avant[-1][0], depuis), a.seance):
        return None
    x, y = avant[-1][1], apres[0][1]
    k = na.facteur(rapports, x, y, compte(rapports[y]) / compte(rapports[x]), False)
    return k if k and k != 1 and CROYABLE[0] <= k * b.cours / a.cours <= CROYABLE[1] else None


def changement_d_actions(x, evenements, rapports, fin):
    """(de, à, rapport) du premier changement de plus de 12 % du nombre d'actions d'un rapport au suivant, depuis le dernier rapport d'avant la liste, qu'aucune
    division inscrite n'explique et qu'aucune lecture ne couvre ; None sans.

    C'est ce que le cours ne montre pas : six actions pour cinq, une scission le jour d'un regroupement. Un changement d'après `fin` ne compte pas encore. Le
    nombre de la page de garde se compare à celui d'une autre page de garde, compté quelques jours avant le dépôt ; à défaut, les nombres moyens."""
    lus = sorted(((r['depot'], na.page_de_garde(r), na.temoins(r)[0]) for r in rapports.values() if r['forme'] in na.PERIODIQUES and na.periode(r)),
                 key=lambda l: l[0])
    debut = max((k for k, l in enumerate(lus) if l[0] <= x['date_cours']), default=0)
    for (da, ga, ma), (db, gb, mb) in zip(lus[debut:], lus[debut + 1:]):
        if ga and gb:
            de, a, r = ga[1], gb[1], gb[0] / ga[0]
        elif ma and mb:
            de, a, r = da, db, mb / ma
        else:
            continue
        ici = [e for e in evenements if de < e['date'] <= a]
        r /= math.prod(e['rapport'] for e in ici if e['type'] == 'division')
        if de < fin and not 1 / ACTIONS_CHANGEES <= r <= ACTIONS_CHANGEES and not any(e['type'] == 'relu' for e in ici):
            return de, a, r
    return None


def controler_les_societes(liste, evenements, seance, rapports, symboles, annuaire=True):
    """Avant le niveau : le nombre d'actions, les rapports, le numéro et le symbole de chaque société encore là. rapports(numéro) : na.depots ; symboles :
    symboles_actuels(). annuaire : faux pour une liste remplacée depuis longtemps, que les symboles et les numéros d'aujourd'hui ne concernent plus."""
    points = []
    for x in liste['societes']:
        siens = [e for e in evenements if e['cik'] == x['cik']]
        fin = min([e['date'] for e in siens if e['type'] == 'sortie'] + [seance.isoformat()])
        r = rapports_de(x, siens, rapports)
        numero = max(((e['date'], e['numero']) for e in siens if e['type'] == 'numero'), default=('', x['cik']))[1]
        aujourdhui, noms = symboles.get(numero, (numero, [])) if annuaire and fin == seance.isoformat() else (numero, [])
        if aujourdhui != numero:
            points.append(f'{x["symbole"]} : la SEC l\'inscrit maintenant sous le numéro {aujourdhui}, changement de numéro à inscrire')
            continue
        depots = [y['depot'] for y in r.values() if y['forme'] in na.PERIODIQUES]
        vie = max(depots + [e['date'] for e in siens if e['type'] == 'relu'], default='')
        if not depots:
            points.append(f'{x["symbole"]} : aucun rapport trimestriel lisible dans l\'archive de la SEC')
        elif change := changement_d_actions(x, siens, r, fin):
            points.append(f'{x["symbole"]} : nombre d\'actions × {change[2]:.2f} entre le {change[0]} et le {change[1]}, à lire et à inscrire (division, scission, '
                          'ou « relu »)')
        elif na.ecart(vie, fin) > na.AGE:
            points.append(f'{x["symbole"]} : son dernier rapport à la SEC est du {max(depots)}, à lire et à inscrire (sortie, numéro, ou « relu » si elle est en retard)')
        connus = {x['symbole'], *(e['nouveau'] for e in siens if e['type'] == 'symbole')}
        if noms and not connus & set(noms):
            points.append(f'{x["symbole"]} : la SEC l\'inscrit maintenant sous {noms[0]}, changement de symbole à inscrire')
    if points:
        raise Refus(' ; '.join(points))


# --- Le niveau ----------------------------------------------------------------------------------------------------------

def suivre(x, serie, depart, evenements, series, rapports):
    """[(séance, facteur)] : ce qu'une ancienne action est devenue, division après division, scission après scission, depuis la clôture de départ. Refus si une
    variation ne s'explique pas."""
    if not any(c.seance == x['date_cours'] and c.cours == x['cours'] for c in serie):
        raise Refus('la clôture de la liste ne se retrouve pas dans les fichiers de la SEC')
    facteurs, suite = [], [c for c in serie if x['date_cours'] <= c.seance]
    for a, b in zip(suite, suite[1:]):
        ici = [e for e in evenements if a.seance < e['date'] <= b.seance and e['type'] != 'sortie']
        if a.cusip != b.cusip and not ici and not px.meme_nom(x['nom'], b.titre, x['symbole']):
            raise Refus(f'depuis le {b.seance}, ce symbole est peut-être celui d\'un autre titre ({b.titre})')
        if a.seance < depart.seance:
            continue
        relu, k = any(e['type'] == 'relu' for e in ici), math.prod(e['rapport'] for e in ici if e['type'] == 'division')
        for e in (e for e in ici if e['type'] == 'scission'):
            premiere = next((c for c in px.sans_aberrants(series.get(px.cle(e['nouveau']), [])) if c.seance >= e['date']), None)
            if premiere is None:
                raise Refus(f'scission du {e["date"]} : {e["nouveau"]} n\'a pas encore de clôture dans les fichiers de la SEC')
            k += e['rapport'] * premiere.cours / b.cours  # les actions reçues, à leur première clôture, comptées en actions de la société d'origine
        if any(e['type'] in ('division', 'scission') for e in ici):
            if not relu and not CROYABLE[0] <= k * b.cours / a.cours <= CROYABLE[1]:
                raise Refus(f'la division ou la scission inscrite ne va pas avec le cours entre le {a.seance} et le {b.seance}')
            facteurs.append((b.seance, k))
        elif not relu and px.rupture([a, b], a.seance, b.seance):
            lue = division_lue(rapports_de(x, evenements, rapports), serie, x['date_cours'], a, b)
            raise Refus(f'variation de {(b.cours / a.cours - 1) * 100:+.0f} % entre le {a.seance} et le {b.seance}, à lire et à inscrire : '
                        + (f'division, {lue:g} action(s) pour une d\'après les rapports à la SEC' if lue else 'division, scission ou vrai mouvement'))
    return facteurs


def repartir(montant, valeurs, plafond):
    """{société: ce qu'elle reçoit} d'un montant réparti selon ce que valent les autres, sans en porter une au-dessus du plafond. Celles qui y sont déjà ne
    reçoivent rien ; ce qui ne tient nulle part n'est pas dans le résultat."""
    recu = dict.fromkeys(valeurs, 0.0)
    while montant > 1e-15:
        ouvertes = {s: v for s, v in valeurs.items() if v + recu[s] < plafond * (1 - 1e-12)}
        if not ouvertes:
            break
        total, donne = sum(ouvertes.values()), 0.0
        for s, v in ouvertes.items():
            x = min(montant * v / total, plafond - v - recu[s])
            recu[s] += x
            donne += x
        montant -= donne
    return recu


def niveau(liste, series, seance, fermes, evenements=(), rapports=lambda cik: {}, base=BASE, sans_fichier=False):
    """Le niveau d'une liste figée à la dernière séance d'un mois : `base` à la clôture du départ, dividendes non comptés. sans_fichier : le fichier de la SEC qui
    devait donner cette séance n'a jamais paru ; toutes les clôtures comptent alors comme anciennes.

    Rien ne dépend des niveaux d'avant : le calcul repart chaque fois du départ. Une sortie se fait au dernier cours connu ; sa valeur va aux autres selon ce
    qu'elles valent ce jour-là (leur clôture la plus proche d'avant, même ancienne : elle ne sert qu'au partage), dans la limite de 10 % chacune. Ce qui n'est pas
    placé ne varie pas. Le niveau n'en bouge pas."""
    depart, jour = date.fromisoformat(liste['depart']), seance.isoformat()
    if seance < depart:
        raise Refus(f'le {seance} est avant le départ ({depart})')
    if seance != derniere_seance_du_mois(seance, fermes):
        raise Refus(f'le {seance} n\'est pas la dernière séance du mois ({derniere_seance_du_mois(seance, fermes)})')
    limites = {j: fenetre(j, fermes)[-1].isoformat() for j in (depart, seance)}
    a_ce_jour = lambda serie, jour: next((c for c in reversed(serie) if c.seance <= jour), None)

    def recente(serie, jour):
        c = a_ce_jour(serie, jour.isoformat())
        if c is None or c.seance < limites[jour]:
            raise Refus(f'aucune clôture le {jour} ni dans les {SEANCES_MAX} séances d\'avant : rachetée ou retirée de la cote (sortie à inscrire), ou nouveau symbole '
                        '(à inscrire)')
        return c

    titres, refus, ages, sorties = {}, [], {}, {}
    for x in liste['societes']:
        s, siens = x['symbole'], [e for e in evenements if e['cik'] == x['cik']]
        sortie = min((e['date'] for e in siens if e['type'] == 'sortie' and e['date'] <= jour), default=None)
        if sortie and sortie <= liste['depart']:
            continue  # partie avant le départ, ou ce jour-là : elle n'entre pas, les autres se partagent sa place
        serie = serie_de(x, siens, series, sortie or jour)
        try:
            premiere = recente(serie, depart)
            if sortie:
                sorties[s] = sortie
            elif (derniere := recente(serie, seance)).seance != jour:
                ages[s] = [j.isoformat() for j in fenetre(seance, fermes)].index(derniere.seance)
            titres[s] = (serie, premiere, suivre(x, serie, premiere, siens, series, rapports))
        except Refus as e:
            refus.append(f'{s} : {e}')
    if refus:
        raise Refus(' ; '.join(refus))

    def vaut(s, jour):
        """Ce que vaut une unité d'une société, 1 au départ."""
        serie, premiere, facteurs = titres[s]
        c = a_ce_jour(serie, jour)
        return c.cours * math.prod(k for le, k in facteurs if le <= c.seance) / premiere.cours

    part = min(1 / len(titres), PART_MAX) if titres else 0
    unites = {s: part for s in sorted(titres)}
    libre = 1 - part * len(titres)  # ce qui n'est pas placé
    for s, le in sorted(sorties.items(), key=lambda e: (e[1], e[0])):
        montant = unites.pop(s) * vaut(s, le)
        valeurs = {o: u * vaut(o, le) for o, u in unites.items()}
        recu = repartir(montant, valeurs, PART_MAX * (montant + sum(valeurs.values()) + libre))
        for o in unites:
            unites[o] *= 1 + recu[o] / valeurs[o]
        libre += montant - sum(recu.values())
    valeurs = {s: u * vaut(s, jour) for s, u in unites.items()}
    total = sum(valeurs.values()) + libre
    return {'indice': liste['indice'], 'seance': jour, 'niveau': round(base * total, 4), 'societes': len(valeurs),
            'clotures_anciennes': len(valeurs) if sans_fichier else sum(n > SEANCES_ANCIENNE for n in ages.values()),
            'evenements': sum(e['date'] <= jour for e in evenements), 'ages': ages, 'poids': {s: v / total for s, v in valeurs.items()}, 'non_place': libre / total,
            'sorties': sorted(sorties), 'facteurs': {s: math.prod(k for _, k in f) for s, (_, _, f) in sorted(titres.items()) if f}}


def chaine(listes, seance, calculer):
    """Le niveau d'une séance, recalculé depuis le départ de l'indice : chaque liste, de sa date à celle de la suivante, part du niveau où la précédente arrive.
    listes : [(liste, ses événements)], dans l'ordre ; calculer(liste, événements, jour, base) : niveau, à ce jour-là. En plus de ce que rend `niveau` pour la
    dernière liste : les événements de toutes, et « maillons », les [date, niveau] où une liste a pris la suite."""
    jour, base, r, evenements, maillons = seance.isoformat(), BASE, None, 0, []
    for k, (liste, siens) in enumerate(listes):
        if k:
            if liste['date'] >= jour:
                break
            maillons.append([liste['date'], base])
        suivante = listes[k + 1][0]['date'] if k + 1 < len(listes) else jour
        r = calculer(liste, siens, date.fromisoformat(min(suivante, jour)), base)
        base, evenements = r['niveau'], evenements + r['evenements']
    return {**r, 'evenements': evenements, 'maillons': maillons}


def inscrire(listes, publie, seance, calculer, sans_niveau=()):
    """Le fichier public avec une ligne de plus pour un indice. listes : [(octets d'une liste, octets de ses événements)], les fichiers exacts de toutes les listes de
    l'indice, de la première à celle en vigueur ; calculer : voir chaine.

    Une date publiée ne se réécrit pas, rien ne s'ajoute avant la dernière, et un mois sauté se dit (`sans_niveau`) : il reste alors sans niveau pour toujours.
    Le niveau se recalcule depuis le départ avec tout ce qui est inscrit aujourd'hui. Si une erreur est corrigée, le dernier niveau publié ne se retrouve plus : il
    reste tel quel, et la différence s'écrit à côté du nouveau (correction)."""
    lues, jour = [json.loads(o) for o, _ in listes], seance.isoformat()
    i = next((i for i in publie['indices'] if i['code'] == lues[-1].get('indice')), None)
    if i is None:
        raise Refus(f'indice inconnu : {lues[-1].get("indice")}')
    lignes = i['niveaux']
    if jour in {l[0] for l in lignes}:
        raise Refus(f'{i["nom"]} : un niveau est déjà publié pour le {jour}, il ne se réécrit pas')
    if lignes and jour < lignes[-1][0]:
        raise Refus(f'{i["nom"]} : le {jour} est avant le dernier niveau publié ({lignes[-1][0]})')
    if not lignes and jour != i['depart']:
        raise Refus(f'{i["nom"]} : le premier niveau est celui du départ ({i["depart"]})')
    vigueur = en_vigueur(i, jour)
    if [empreinte(o) for o, _ in listes] != [l['empreinte'] for l in vigueur]:
        raise Refus(f'{i["nom"]} : ces fichiers ne sont pas les listes publiées ({", ".join(l["date"] for l in vigueur)}), toutes, dans l\'ordre et à l\'octet près')
    sautes = mois_entre(lignes[-1][0], jour)[:-1] if lignes else []
    if sorted(sans_niveau) != sautes:
        raise Refus(f'{i["nom"]} : ' + (f'aucun niveau pour {", ".join(sautes)} ; les publier d\'abord, ou le dire (--sans-niveau, une fois par mois sauté)' if sautes
                                       else 'aucun mois n\'est sauté'))
    listes_lues = [(liste, lire_evenements(e, liste)) for liste, (_, e) in zip(lues, listes)]
    r = chaine(listes_lues, seance, calculer)
    deja = lignes[-1][5] if lignes else 0
    if r['evenements'] < deja:
        raise Refus(f'{i["nom"]} : {r["evenements"]} événements dans les fichiers, alors que {deja} sont déjà publiés : ce ne sont pas les bons, ou il en manque')
    correction = round(chaine(listes_lues, date.fromisoformat(lignes[-1][0]), calculer)['niveau'] - lignes[-1][1], 4) if lignes else 0
    ligne = [jour, r['niveau'], correction or 0, r['societes'], r['clotures_anciennes'], r['evenements'], empreinte(b''.join(e for _, e in listes))]
    plus = {**i, 'niveaux': lignes + [ligne], 'mois_sans_niveau': i['mois_sans_niveau'] + sautes}
    return {**publie, 'indices': [plus if x is i else x for x in publie['indices']]}


def listes_du_dossier(dossier, code, jour, publie=None):
    """[(octets d'une liste, octets de ses événements)] d'un indice dans le dossier privé. publie : le fichier public, qui dit quelles listes il faut, de la première à
    celle en vigueur ce jour-là ; sans lui, toutes celles du dossier (chaine laisse celles d'après)."""
    motif = re.compile(re.escape(code) + r'-(\d{4}-\d\d-\d\d)\.json')
    dates = sorted(m[1] for n in (os.listdir(dossier) if os.path.isdir(dossier) else []) if (m := motif.fullmatch(n)))
    i = next((i for i in publie['indices'] if i['code'] == code), None) if publie else None
    if i:
        dates = [l['date'] for l in en_vigueur(i, jour)]
    if not dates:
        raise Refus(f'{INDICES[code]["nom"]} : aucune liste dans ce dossier')
    chemins = [(os.path.join(dossier, nom_de_liste(code, d)), os.path.join(dossier, nom_des_evenements(code, d))) for d in dates]
    if absents := [os.path.basename(c) for l in chemins for c in l if not os.path.exists(c)]:
        raise Refus(f'{INDICES[code]["nom"]} : fichier absent du dossier : {", ".join(absents)} (chaque liste, et ses événements)')
    return [(lire_octets(l), lire_octets(e)) for l, e in chemins]


def calculateur(clotures, faits, seance, non_publies=()):
    """La fonction que demande chaine, avec les fichiers de la SEC. Le premier jour demandé à une liste est le dernier dont elle a besoin : les clôtures se lisent et
    les sociétés se contrôlent ce jour-là, une fois."""
    fermes, series, vus = px.fermetures(), {}, {}
    outils = functools.cache(lambda: (lecteur_de_rapports(faits, seance), symboles_actuels()))

    def calculer(liste, evenements, jour, base):
        if liste['date'] not in series:
            series[liste['date']] = lire_clotures(clotures, liste, jour, fermes, evenements, non_publies)
            controler_les_societes(liste, evenements, jour, *outils(), annuaire=(seance - jour).days <= AGE_ANNUAIRE)
        if (liste['date'], jour, base) not in vus:
            lues, absents = series[liste['date']]
            vus[liste['date'], jour, base] = niveau(liste, lues, jour, fermes, evenements, outils()[0], base, fichier_de(jour, fermes) in absents)
        return vus[liste['date'], jour, base]
    return calculer


def lecteur_de_rapports(archive, seance):
    """Les rapports d'une société (na.depots) d'après l'archive « companyfacts.zip » de la SEC, refaite chaque nuit. D'avant la séance, elle ne montrerait pas un
    changement du nombre d'actions."""
    with zipfile.ZipFile(archive) as z:
        faite_le = max((date(*i.date_time[:3]) for i in z.infolist()), default=date.min)
    if faite_le < seance:
        raise Refus(f'{os.path.basename(archive)} est du {faite_le}, d\'avant la séance du {seance} : en prendre une récente')
    lus = {}
    def lire(cik):
        if cik not in lus:
            try:
                with zipfile.ZipFile(archive) as z:
                    lus[cik] = na.depots(json.loads(z.read(f'CIK{cik:010d}.json')))
            except KeyError:
                lus[cik] = {}
        return lus[cik]
    return lire


def symboles_actuels():
    """{numéro à la SEC: (son numéro d'aujourd'hui, [ses symboles, le principal d'abord])}, d'après comptes-us.json. Une société qui vient de changer de numéro y est
    sous les deux ; son ancien n'y reste que jusqu'à son premier rapport annuel sous le nouveau, d'où l'événement à inscrire."""
    with open(os.path.join(RACINE, 'comptes-us.json'), encoding='utf-8') as f:
        societes = {v['cik']: (v, [s] + v.get('autres', [])) for s, v in json.load(f)['societes'].items()}
    return {**{v['ancien_cik']: (cik, noms) for cik, (v, noms) in societes.items() if v.get('ancien_cik')}, **{cik: (cik, noms) for cik, (_, noms) in societes.items()}}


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
            p.add_argument('--passer-outre', action='append', default=[], choices=list(INDICES), help='figer cet indice hors de ses bornes, après lecture')
        if nom == 'publier':
            p.add_argument('--sortie', default=SORTIE)
    p = c.add_parser('verifier')
    p.add_argument('liste')
    p.add_argument('--publie', default=SORTIE)
    for nom in ('niveau', 'inscrire'):
        p = c.add_parser(nom, epilog=EVENEMENTS, formatter_class=argparse.RawDescriptionHelpFormatter)
        p.add_argument('dossier', help='le dossier privé : toutes les listes de l\'indice, et le fichier d\'événements de chacune')
        p.add_argument('indice', choices=list(INDICES))
        p.add_argument('--seance', type=date.fromisoformat, required=True, help='la dernière séance d\'un mois')
        p.add_argument('--clotures', required=True, metavar='DOSSIER', help='les fichiers « Fails-to-Deliver » de la SEC, depuis le départ de l\'indice')
        p.add_argument('--faits', required=True, help='companyfacts.zip, l\'archive des rapports de la SEC')
        p.add_argument('--fichier-absent', action='append', default=[], metavar='NOM', help='un fichier que la SEC n\'a pas publié (cnsfails202605a)')
        if nom == 'inscrire':
            p.add_argument('--sans-niveau', action='append', default=[], metavar='AAAA-MM', help='un mois sauté, qui restera sans niveau')
            p.add_argument('--sortie', default=SORTIE)
    return a


def lire_octets(chemin):
    with open(chemin, 'rb') as f:
        return f.read()


def dire_les_societes(nom, n):
    print(f'{nom} : {n} société{"s" if n > 1 else ""}' + (f' ; attention, {peu}' if (peu := peu_de_societes(n)) else ''))


def lancer(o):
    if o.commande in ('choisir', 'figer'):
        choix = choisir(charger(), o.jour or date_du_jour())
        print(f"{choix['univers']} sociétés comparées, clôtures du {choix['clotures']['de']} au {choix['clotures']['a']}")
        for code, i in choix['indices'].items():
            dire_les_societes(INDICES[code]['nom'], len(i['societes']))
            print(f"  {', '.join(f'{k} {v}' for k, v in i.items() if k != 'societes')}, à relire {sum(bool(x['a_relire']) for x in i['societes'])}")
        if o.commande == 'choisir':
            points = hors_bornes(choix)
            print('\n'.join(f"{INDICES[code]['nom']}, hors de ses bornes : {' ; '.join(p)}" for code, p in points.items()) or 'Dans les bornes.')
            return 1 if points else 0
        figees, refuses = figer(choix, o.dossier, o.essai, passer_outre=o.passer_outre)
        for code, (chemin, e) in figees.items():
            print(f'{chemin} : {e}')
        for code, pourquoi in refuses.items():
            print(f"{INDICES[code]['nom']} n'est pas figé : {pourquoi}")
        return 1 if refuses else 0
    if o.commande == 'publier':
        publie, absents = publier(o.dossier, o.jour or date_du_jour(), o.sortie)
        for i in publie['indices']:
            dire_les_societes(i['nom'], i['listes'][-1]['societes'])
            print(f"  {i['listes'][-1]['empreinte']}")
        for code in absents:
            print(f"{INDICES[code]['nom']} : pas de liste ce jour-là dans ce dossier, rien n'est publié pour lui")
        return 1 if absents else 0
    if o.commande == 'verifier':
        with open(o.publie, encoding='utf-8') as g:
            trouvee = verifier(lire_octets(o.liste), json.load(g))
        print(f'Oui : la liste de {trouvee[0]} du {trouvee[1]}, à l\'octet près.' if trouvee else 'Non : aucune empreinte publiée n\'est celle de ce fichier.')
        return 0 if trouvee else 1
    publie = lire_publie(o.sortie) if o.commande == 'inscrire' else None
    listes = listes_du_dossier(o.dossier, o.indice, o.seance.isoformat(), publie)
    calculer = calculateur(o.clotures, o.faits, o.seance, o.fichier_absent)
    if o.commande == 'niveau':
        r = chaine([(liste := json.loads(l), lire_evenements(e, liste)) for l, e in listes], o.seance, calculer)
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        publie = inscrire(listes, publie, o.seance, calculer, o.sans_niveau)
        ecrire_publie(publie, o.sortie)
        i = next(i for i in publie['indices'] if i['code'] == o.indice)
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
