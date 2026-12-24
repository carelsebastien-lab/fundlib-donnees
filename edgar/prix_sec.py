"""Les clôtures américaines que la SEC publie deux fois par mois dans ses fichiers « Fails-to-Deliver » (un fichier par quinzaine).

Une ligne : la date de livraison, le numéro du titre (CUSIP), le symbole, une quantité, le nom du titre coupé à 30 lettres, un prix.
- Le prix est la clôture de la séance d'AVANT la date de la ligne (vérifié contre une autre source, 24/12/2026).
- Un titre n'a une ligne que les jours où des livraisons ont manqué : presque tous les jours pour une grande société, parfois un ou deux
  jours par quinzaine pour une petite.
- La première quinzaine paraît à la fin du mois, la seconde vers le 15 du mois suivant.
"""
import json
import os
import re
import zipfile
import zlib
from collections import namedtuple
from datetime import date, timedelta
from difflib import SequenceMatcher

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADRESSE = 'https://www.sec.gov/files/data/fails-deliver-data/'
EN_TETE = 'SETTLEMENT DATE|CUSIP|SYMBOL|QUANTITY (FAILS)|DESCRIPTION|PRICE'
# Les jours fermés de New York d'avant la liste d'indice/jours-fermes.json, qui commence le 25/12/2026 (l'appli lit aussi cette liste :
# elle reste comme elle est). Le 11 novembre et le 2e lundi d'octobre, la bourse est ouverte ; seules les livraisons s'arrêtent.
FERMES_AVANT = ['2025-05-26', '2025-06-19', '2025-07-04', '2025-09-01', '2025-11-27', '2025-12-25', '2026-01-01', '2026-01-19', '2026-02-16',
                '2026-04-03', '2026-05-25', '2026-06-19', '2026-07-03', '2026-09-07', '2026-11-26']
ECART = 1.5  # d'une clôture à la suivante ; au-delà, un seul jour ne prouve rien

Cloture = namedtuple('Cloture', 'seance cours cusip titre')


class FichierIllisible(ValueError):
    """Fichier coupé, page d'erreur à la place du zip, colonnes changées : rien n'en est lu."""


# --- Les jours ----------------------------------------------------------------------------------------------------------

def fermetures():
    """(jours fermés de New York, dernier jour connu de la liste)."""
    with open(os.path.join(RACINE, 'indice', 'jours-fermes.json')) as f:
        d = json.load(f)
    return set(FERMES_AVANT) | set(d['places']['US']['jours']), d['jusqu_au']


def seance_avant(jour, fermes):
    """La dernière séance de New York avant ce jour."""
    jours, jusqu_au = fermes
    if jour.isoformat() > jusqu_au:
        raise ValueError(f"indice/jours-fermes.json s'arrête le {jusqu_au} : la séance d'avant le {jour} n'est pas sûre")
    jour -= timedelta(days=1)
    while jour.weekday() > 4 or jour.isoformat() in jours:
        jour -= timedelta(days=1)
    return jour


def fichiers(aujourdhui, combien):
    """Les noms des derniers fichiers qui doivent être parus, le plus récent d'abord : la première quinzaine d'un mois (a) à partir du 2
    du mois suivant, la seconde (b) à partir du 17."""
    an, mois, lettre = aujourdhui.year, aujourdhui.month - 1, 'b' if aujourdhui.day >= 17 else 'a'
    if aujourdhui.day < 2:
        mois, lettre = mois - 1, 'b'
    noms = []
    while len(noms) < combien:
        a, m = an + (mois - 1) // 12, (mois - 1) % 12 + 1
        noms.append(f'cnsfails{a}{m:02d}{lettre}')
        mois, lettre = (mois, 'a') if lettre == 'b' else (mois - 1, 'b')
    return noms


def premiere_seance(nom, fermes):
    """La plus ancienne clôture qu'un fichier peut porter ; le fichier d'avant s'arrête toujours plus tôt."""
    jour = date(int(nom[8:12]), int(nom[12:14]), 1 if nom[14] == 'a' else 16)
    while jour.weekday() > 4 or jour.isoformat() in fermes[0]:
        jour += timedelta(days=1)
    return seance_avant(jour, fermes).isoformat()


# --- Le fichier ---------------------------------------------------------------------------------------------------------

def lire_fichier(chemin):
    """Les lignes du fichier, chacune en six morceaux. Le fichier dit lui-même combien il en a : il est lu en entier, ou refusé."""
    try:
        with zipfile.ZipFile(chemin) as z:
            nom, = z.namelist()
            texte = z.read(nom).decode('latin-1').splitlines()
    except (zipfile.BadZipFile, zlib.error, NotImplementedError, ValueError, EOFError, OSError) as e:
        raise FichierIllisible(f"{os.path.basename(chemin)} n'est pas un fichier de la SEC entier ({e})") from e
    if not texte or texte[0].strip() != EN_TETE:
        raise FichierIllisible(f'{os.path.basename(chemin)} : les colonnes ont changé ({texte[0][:80] if texte else "vide"})')
    lignes = [m for l in texte[1:] if len(m := l.split('|')) == 6]
    compte = next((int(m.group(1)) for l in texte[-3:] if (m := re.match(r'Trailer record count (\d+)', l))), None)
    if compte is None or compte != len(lignes):
        raise FichierIllisible(f'{os.path.basename(chemin)} : {len(lignes)} lignes lues, {compte} annoncées')
    return lignes


def cle(symbole):
    """La forme de la SEC dans ces fichiers : BRK-B y est BRKB."""
    return re.sub(r'[^A-Z0-9]', '', symbole.upper())


def series(chemins, cles, fermes):
    """{symbole: [Cloture]}, par ordre de date, pour les symboles demandés. Un prix absent (« . ») ou nul n'est pas un prix."""
    par_symbole, seances = {}, {}
    for chemin in chemins:
        for jour, cusip, symbole, _, titre, prix in lire_fichier(chemin):
            if symbole not in cles or not re.fullmatch(r'\d*\.?\d+', prix) or float(prix) <= 0:
                continue
            if jour not in seances:
                seances[jour] = seance_avant(date(int(jour[:4]), int(jour[4:6]), int(jour[6:])), fermes).isoformat()
            par_symbole.setdefault(symbole, {})[seances[jour]] = Cloture(seances[jour], float(prix), cusip, titre.strip())
    return {s: [par_jour[j] for j in sorted(par_jour)] for s, par_jour in par_symbole.items()}


# --- La série d'une société ---------------------------------------------------------------------------------------------

def _proches(a, b):
    return 1 / ECART <= a.cours / b.cours <= ECART


def sans_aberrants(serie):
    """Sans les clôtures d'un seul jour qui ne ressemblent ni à celle d'avant ni à celle d'après, alors que ces deux-là se ressemblent."""
    seul = lambda a, x, b: not _proches(a, x) and not _proches(x, b) and _proches(a, b)
    return [x for i, x in enumerate(serie) if not (0 < i < len(serie) - 1 and seul(serie[i - 1], x, serie[i + 1]))]


def dernier_cours(serie):
    """La dernière clôture qu'une voisine confirme, sous le même numéro de titre ; None s'il n'y en a pas. Celle d'un dernier jour qui saute
    attend la quinzaine suivante : la précédente, vraie et datée, prend sa place."""
    for i in range(len(serie) - 1, 0, -1):
        for x, voisine in ((serie[i], serie[i - 1]), (serie[i - 1], serie[i])):
            if x.cusip == voisine.cusip and _proches(x, voisine):
                return x
    return None


def rupture(serie, depuis, jusqu_a='9999'):
    """Les deux séances entre lesquelles le cours a peut-être connu une division d'actions, un regroupement ou une scission après `depuis` ; None
    s'il n'y en a pas.

    Un cours qui perd 30 % d'une ligne à la suivante peut être une division (3 pour 2 et au-delà) ; un regroupement change toujours le numéro du
    titre. Le cours seul ne dit pas le rapport : Sandisk est passée de 755,16 à 79,24 $, presque 10 pour 1 ; c'était 8 pour 1. Un vrai krach
    laisse donc aussi les cases vides, jusqu'au rapport suivant. Une division plus petite (5 pour 4) ne se voit pas ici."""
    avant = [x for x in serie if x.seance <= depuis]
    apres = [x for x in serie if depuis < x.seance <= jusqu_a]
    if not avant and apres and (date.fromisoformat(apres[0].seance) - date.fromisoformat(depuis)).days > 20:
        return depuis, apres[0].seance
    suite = avant[-1:] + apres
    for a, b in zip(suite, suite[1:]):
        r = b.cours / a.cours
        if r <= 0.7 or r >= 1.8 or (a.cusip != b.cusip and not 0.75 <= r <= 1.4):
            return a.seance, b.seance
    return None


def nouveau_titre(serie, depuis):
    """Vrai si le symbole n'a aucune clôture jusqu'à `depuis`, ou si le numéro du titre a changé ensuite : fusion, nouvelle société de tête. Le
    nombre d'actions compté avant n'est plus sûr (Bright Horizon, née de Black Hills et de NorthWestern)."""
    avant = [x for x in serie if x.seance <= depuis]
    return not avant or any(x.cusip != avant[-1].cusip for x in serie if x.seance > depuis)


# --- Le bon titre -------------------------------------------------------------------------------------------------------

# des mots qui ne nomment pas la société : forme juridique, catégorie d'actions, État
_VIDES = set('inc incorporated corp corporation co company companies ltd limited public plc llc lp sa nv ag se ab asa na holdings holding hldgs hldg hld group grp the '
             'new com comm common stock stk cap cl cla class ser series sub vtg ord ordinary shs sh share shares hs adr ads spon sponsored sponsor and of de md oh pa va '
             'tx par no pub usd del reit trust tr'.split())
# les abréviations de la SEC dont les lettres ne se suivent pas dans le mot, ou trop courtes pour être reconnues seules
_ABREGES = {'pptys': 'properties', 'ppty': 'property', 'cmntys': 'communities', 'cmnty': 'community', 'bk': 'bank', 'banco': 'bank', 'pt': 'point', 'ld': 'land',
            'bd': 'bond', 'svc': 'service', 'mtg': 'mortgage', 'pete': 'petroleum', 'engr': 'engineering', '1st': 'first'}


def mots(nom):
    """Les mots qui nomment la société, en minuscules et sans abréviation connue. Les lettres isolées qui se suivent font un mot : F N B, A.A.R."""
    nom = re.sub(r'\([A-Z ]{1,3}(\)|$)|[/\\][A-Z]{2,3}(?![A-Za-z])[/\\]?', ' ', nom).lower()  # (DE), /NEW/, \DE\
    nom = re.sub(r'[^a-z0-9]+', ' ', re.sub(r"['’]", '', nom))
    nom = re.sub(r'\bunited (states|st)\b', 'us', nom)
    nom = re.sub(r'\b[a-z0-9](?: [a-z0-9])+\b', lambda m: m.group(0).replace(' ', ''), nom)
    tous = [_ABREGES.get(m, m) for m in nom.split() if m not in _VIDES and (len(m) > 1 or m.isdigit())]
    return [m for m in tous if not m.isdigit()] or tous


def _meme_mot(m, n):
    """« hathwy » pour hathaway, « intl » pour international (les lettres dans l'ordre, la première et la dernière à leur place) ;
    un mot coupé ; property et properties ; une faute de frappe de la SEC dans un mot assez long (CHIPOLTE)."""
    court, long = sorted((m, n), key=len)
    if court == long or (len(court) >= 2 and long.startswith(court)) or (len(court) >= 6 and court[:6] == long[:6]):
        return True
    suite = iter(long)
    if len(court) >= 3 and court[0] == long[0] and all(c in suite for c in court) and (court[-1] == long[-1] or len(court) >= 5):
        return True
    return len(long) >= 5 and SequenceMatcher(None, court, long).ratio() >= 0.85


def meme_nom(nom, titre, symbole=''):
    """Le nom coupé et abrégé de la SEC est-il celui de la société ? Plus de la moitié des mots du plus court, dont un premier mot ; ou un
    premier mot commun qui est aussi le symbole (FTAI)."""
    a, b = mots(nom), mots(titre)
    if not a or not b:
        return False
    if a[0] == b[0] == symbole.lower() and len(a[0]) >= 3:
        return True
    x, y = sorted((''.join(a), ''.join(b)), key=len)  # D-Wave et DWAVE, TheRealReal : les mots collés
    if x == y or (len(x) >= 4 and y.startswith(x)) or (len(x) >= 8 and x in y):
        return True
    court, long = sorted((a, b), key=len)
    trouves = sum(any(_meme_mot(m, n) for n in long) for m in court)
    return trouves > len(court) / 2 and (any(_meme_mot(a[0], n) for n in b) or any(_meme_mot(b[0], n) for n in a))


_CERTIFICAT = re.compile(r'\b(ADR|ADRS|ADS|ADSS|SPON|SPONS|SPONSO|SPONSOR|SPONSORE|SPONSORED|SPONSORER|DEPOSITARY|DEP RE?CP?T?S?)\b|\bAMERICAN( D[A-Z]*)?$')
_PAS_UNE_ACTION = re.compile(r'\b(PFD|PREF|PREFERRED|WTS?|WARRANTS?|RTS?|RIGHTS?|DEB|DEBS|NOTES?|NTS|BONDS|ETN|DEP SHS?|JR SUB)\b|%'
                             r'|(?<!\bOF )\bNT\b|(?<!\bCOM )(?<!\bL\.P\. )(?<!\bLP )(?<!\bLLC )\bUNITS? (1|\d|EX)')


_ACTION = re.compile(r'\b(COM|COMMON|ORD|ORDINARY|SUB|CLA?|CLASS|SER)\b(?! (INC|LTD|LIMITED|GROUP|CORP)\b)')


def dit_action(titre):
    """Le nom de la SEC dit-il que c'est l'action elle-même (COM, ORD, CL B) ? Beaucoup ne le disent pas, ou sont coupés avant."""
    return genre(titre) == 'action' and bool(_ACTION.search(titre.upper()))


def genre(titre):
    """« action », « certificat » (ADR, ADS : une part ou plusieurs actions étrangères) ou « autre » (préférence, bon, droit, dette)."""
    t = ' '.join(titre.upper().split())
    m = _CERTIFICAT.search(t)
    if m and not t.startswith(m.group(0)):
        return 'certificat'
    return 'autre' if _PAS_UNE_ACTION.search(t) else 'action'

