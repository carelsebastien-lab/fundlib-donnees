"""La dernière clôture publiée par la SEC, la capitalisation et le PER des sociétés américaines de comptes-us.json.

Source : les fichiers « Fails-to-Deliver » de la SEC (prix_sec.py), deux par mois, gratuits, avec deux à cinq semaines de retard ; et pour le
nombre d'actions et le bénéfice par action, l'archive « companyfacts.zip » du robot des comptes (nombre_actions.py).

Sortie : cours-us.json, une ligne par société : [date de la séance, cours en dollars, capitalisation en millions de dollars, PER, fin
de l'exercice du PER]. Un cours
faux est pire qu'une case vide : la capitalisation et le PER restent vides au premier doute, et une société sans cours sûr n'a pas de ligne.
- Le bon titre : même symbole, et le nom de la SEC reconnaît la société (son nom, un ancien nom déclaré à la SEC, ou un titre relu à la main
  dans titres-relus.tsv) ; jamais une action de préférence, un bon, une dette cotée.
- Les autres catégories d'actions (GOOG, HEI-A) ont leur ligne, avec leur propre cours.
- Certificats (ADR, ADS), comptes en devise ou aux normes étrangères : le cours seul.
- Le nombre d'actions est celui du dernier rapport, confirmé par un second chemin ; voir nombre_actions.py.
- Une division d'actions depuis les comptes se lit dans les rapports ; après le compte d'actions, un saut du cours vide les deux cases.
- Pas de capitalisation après une fusion payée en actions que ce compte ne contient pas (evenements_sec.py : index trimestriels et liste des
  dépôts de la SEC), ni quand plus d'un quart de la société est hors des actions cotées. Sans réponse de la SEC, rien n'est remplacé.

    python3 edgar/construire_cours_us.py                  # télécharge ce qui manque dans .cache/
    python3 edgar/construire_cours_us.py dossier_cache    # sans internet : seulement les fichiers de ce dossier
    python3 edgar/construire_cours_us.py --attendue       # dit seulement s'il y a une séance à publier, sans rien demander
    REFAIRE=1 python3 edgar/construire_cours_us.py        # refait une séance déjà publiée
    FORCER=1 python3 edgar/construire_cours_us.py         # la refait, et passe outre le garde-fou (après lecture du message)
"""
import json
import os
import re
import sys
import time
import urllib.error
import zipfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)
import construire_comptes_us as us  # noqa: E402  (l'archive et les téléchargements)
import evenements_sec as ev  # noqa: E402
import nombre_actions as na  # noqa: E402
import prix_sec as px  # noqa: E402
from construire_societes_us import est_action  # noqa: E402

CACHE, HORS_LIGNE = us.CACHE, len(sys.argv) > 1
COLONNES = ['date', 'cours', 'capitalisation_m', 'per', 'exercice']
FICHIERS = 38           # dix-neuf mois : jusqu'à la clôture du plus vieil exercice qui peut servir (nombre_actions.EXERCICE), pour y voir une division
AGE_MAX = 45            # jours, d'une clôture au jour de la préparation
PER = (1, 1000)
BPA_MINIMUM = 0.05      # dollars : au-dessous, l'arrondi au centime décide du PER
DROITS = 1.5            # entre les mêmes cours ; au-delà, les deux actions n'ont pas les mêmes droits (Berkshire, Biglari, Donegal)
CATEGORIES = 0.05       # entre les cours de deux catégories d'actions ; au-delà, un seul cours ne donne pas la capitalisation
FLOTTANT = (1 / 20, 20)  # capitalisation ÷ valeur en bourse déclarée dans le rapport annuel (à peu près un an plus tôt)


# --- Les fichiers -------------------------------------------------------------------------------------------------------

def fichier(nom, adresse):
    """Le chemin d'un fichier de la SEC, téléchargé s'il le faut ; None s'il n'est pas publié, ou absent du dossier sans internet."""
    chemin = os.path.join(CACHE, nom)
    if os.path.exists(chemin) or HORS_LIGNE:
        return chemin if os.path.exists(chemin) else None
    try:
        return us.telecharger(adresse, nom)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def obtenir(nom):
    return fichier(f'{nom}.zip', f'{px.ADRESSE}{nom}.zip')


def lisible(chemin):
    """Vrai si le fichier se lit en entier ; sinon il est effacé de ce qui a été téléchargé, pour être redemandé."""
    try:
        px.lire_fichier(chemin)
        return True
    except px.FichierIllisible as e:
        print(e, flush=True)
        if not HORS_LIGNE:
            os.remove(chemin)
        return False


def archive():
    return fichier('companyfacts.zip', us.ARCHIVE)


def lire_relus():
    """{(symbole, numéro du titre): constat} des titres relus à la main."""
    with open(os.path.join(ICI, 'titres-relus.tsv'), encoding='utf-8') as f:
        lignes = [l.rstrip('\n').split('\t') for l in f if l.strip() and not l.startswith('#')]
    return {(l[0], l[1]): l[2] for l in lignes}


def soumissions(cik):
    """La liste des dépôts d'une société à la SEC, avec ses anciens noms. Sans réponse, le robot s'arrête : sans ce contrôle, des chiffres faux
    passeraient, ou des sociétés disparaîtraient sans bruit."""
    if cik not in _SOUMISSIONS:
        nom = f'submissions-{cik}.json'
        neuf = not os.path.exists(os.path.join(CACHE, nom))
        try:
            with open(fichier(nom, f'https://data.sec.gov/submissions/CIK{cik:010d}.json') or os.path.join(CACHE, nom)) as f:
                _SOUMISSIONS[cik] = json.load(f)
        except (OSError, ValueError) as e:
            raise SystemExit(f"{nom} : la SEC n'a pas répondu ({e}) ; cours-us.json n'est pas remplacé") from e
        if neuf:
            time.sleep(0.2)  # cinq demandes par seconde au plus
    return _SOUMISSIONS[cik]


_SOUMISSIONS = {}


def anciens_noms(cik):
    """Les noms que la société a déclarés à la SEC avant celui d'aujourd'hui : ses fichiers de cours gardent l'ancien des mois, parfois des années."""
    return [x.get('name') or '' for x in soumissions(cik).get('formerNames') or []]


def deposants_de_fusion(ciks, seance):
    """Les sociétés qui ont offert des actions en paiement d'une fusion dans les deux ans d'avant la séance."""
    depuis = f'{int(seance[:4]) - 2}{seance[4:]}'
    trouves = set()
    for an, trimestre in ev.trimestres(depuis, seance):
        nom = f'form-{an}-QTR{trimestre}.gz'
        try:
            with open(fichier(nom, ev.INDEX.format(an=an, trimestre=trimestre)) or os.path.join(CACHE, nom), 'rb') as f:
                trouves |= ev.deposants([f.read()], ciks, depuis)
        except (OSError, ev.IndexIllisible) as e:
            raise SystemExit(f"{nom} : la SEC n'a pas répondu ({e}) ; cours-us.json n'est pas remplacé") from e
    return trouves


# --- Le cours d'une société ---------------------------------------------------------------------------------------------

def titre_de(symbole, societe, serie, relus):
    """(la série sous le bon titre, None), ou (None, raison) ; `titre` y devient « certificat », « action » (le nom le dit) ou « titre ».
    Une clôture sous un titre que rien ne relie à la société n'est pas la sienne ; les autres clôtures du symbole restent dans la série complète, pour y voir une division."""
    if preference(symbole):
        return None, 'action de préférence ou bon'
    bons, genres = [], set()
    par_cusip = {}
    for x in serie:
        par_cusip.setdefault(x.cusip, set()).add(x.titre)
    for cusip, titres in par_cusip.items():
        constat = relus.get((symbole, cusip))
        sortes = {px.genre(t) for t in titres}
        # DUKB, une dette de Duke Energy : une lettre collée au symbole n'est une catégorie d'actions que si le nom le dit
        colle = symbole != societe['symbole'] and re.fullmatch(re.escape(societe['symbole']) + '[A-Z]', symbole) and not any(map(px.dit_action, titres))
        if constat is None:
            if sortes == {'autre'} or colle:
                genres.add('autre')
                continue
            if not any(px.meme_nom(societe['nom'], t, symbole) for t in titres):
                # une demande à la SEC, seulement pour le titre d'aujourd'hui : un ancien porteur du symbole (BNY, un fonds jusqu'en janvier) n'en vaut pas la peine
                if cusip != serie[-1].cusip or not any(px.meme_nom(n, t) for n in anciens_noms(societe['cik']) for t in titres):
                    continue
        genre = 'certificat' if constat == 'certificat' or 'certificat' in sortes else 'action' if any(map(px.dit_action, titres)) else 'titre'
        bons += [x._replace(titre=genre) for x in serie if x.cusip == cusip]
    if not bons:
        return None, 'dette ou action de préférence cotée' if genres else 'le nom de la SEC ne reconnaît pas la société'
    return sorted(bons), None


def preference(symbole):
    """« AHL-PD » : une société dont seules les actions de préférence sont cotées."""
    return '-' in symbole and len(symbole.split('-')[1]) > 1 or symbole.endswith('-P')


def certificat(cloture, d):
    """Un certificat étranger : le nom de la SEC le dit ; ou, pour une société dont le dernier rapport annuel est un 20-F ou un 40-F, le numéro du
    titre commence par un chiffre (il est américain ou canadien), et rien ne dit que c'est l'action elle-même."""
    annuels = [(x['depot'], x['forme']) for x in d.values() if x['forme'] in na.FORMES]
    return cloture.titre == 'certificat' or bool(annuels and cloture.titre == 'titre' and max(annuels)[1][:2] in ('20', '40') and cloture.cusip[0].isdigit())


def jour_decale(jour, n):
    return (date.fromisoformat(jour) + timedelta(days=n)).isoformat()


def borner(per):
    return round(per, 2) if per is not None and PER[0] <= per <= PER[1] else None


def capitalisation(d, cloture, serie, voisines, fusions=lambda de, a: []):
    """(capitalisation en dollars, None), ou (None, raison). d : na.depots ; serie : toutes les clôtures du symbole ; voisines : les cours des
    autres catégories d'actions ; fusions(de, a) : les fusions payées en actions achevées entre deux jours."""
    numero = na.dernier(d, cloture.seance)
    n, le, raison = na.nombre(d, numero, cloture.seance)
    if n is None:
        return None, raison
    if px.rupture(serie, le, cloture.seance):
        return None, 'saut du cours depuis le dernier rapport'
    if serie[-1].seance > cloture.seance:
        return None, 'un cours plus récent, pas encore confirmé, dément celui-ci'
    if px.nouveau_titre(serie, d[numero]['depot']):
        return None, 'titre ou symbole changé depuis le dernier rapport'
    if any(abs(v / cloture.cours - 1) > CATEGORIES for v in voisines):
        return None, "catégories d'actions à des cours différents"
    if hors_flottant(d, n * cloture.cours):
        return None, 'loin de la valeur en bourse du rapport annuel'
    if fusions(le, cloture.seance):
        return None, "fusion payée en actions, achevée depuis le compte d'actions"
    return n * cloture.cours, None


def hors_flottant(d, cap):
    """La seule vérification où le cours compte : la valeur en bourse des actions du public, déclarée en page de garde du rapport annuel."""
    declares = [(x['depot'], v) for x in d.values() for (e, _, _), v in x['faits'].items() if e == na.FLOTTANT and v > 0]
    if not declares:
        return False
    r = cap / max(declares)[1]
    return not any(FLOTTANT[0] <= r * k <= FLOTTANT[1] for k in (1, 1e3, 1e-3))  # beaucoup se trompent d'un facteur mille dans cette case


def per(d, societe, cloture, serie, voisines=(), achevees=lambda de, a: []):
    """(PER, None), ou (None, raison) : cours ÷ bénéfice dilué par action du dernier exercice de comptes-us.json. Une fusion payée en actions ne
    le change pas. achevees(de, a) : les acquisitions et cessions achevées entre deux jours."""
    fin, net = societe['fin'], societe['net']
    par_action, a = na.bpa(d, fin)
    if not 0 <= na.ecart(fin, cloture.seance) <= na.EXERCICE:
        return None, 'comptes trop anciens'
    if net is not None and net <= 0 or par_action is not None and par_action <= 0:
        return None, 'perte'
    if par_action is None:
        return None, 'bénéfice dilué par action non lu'
    if par_action < BPA_MINIMUM:
        return None, 'bénéfice de quelques centimes par action'
    if net is None or not na.bpa_confirme(d[a], par_action, net, fin):
        return None, 'bénéfice par action démenti par les comptes'
    if any(not 1 / DROITS <= v / cloture.cours <= DROITS for v in voisines):
        return None, "catégories d'actions aux droits différents"
    nombre = lambda x: (na.page_de_garde(d[x]) or na.temoins(d[x]))[0]
    b = na.dernier(d, cloture.seance)
    if b is None or d[b]['depot'] < d[a]['depot']:
        # des comptes déposés après la séance comptent peut-être une division que le cours ne connaît pas
        if d[a]['depot'] > cloture.seance and (b is None or na.facteur(d, b, a, nombre(a) / nombre(b) if nombre(a) and nombre(b) else None, True) != 1):
            return None, "division d'actions possible depuis la séance"
        b = a
    # une division depuis le compte d'actions du dernier rapport : le cours seul la montre
    if px.rupture(serie, na.date_du_nombre(d[b]), cloture.seance):
        return None, 'saut du cours depuis le dernier rapport'
    # entre la fin de sa période et ce compte, une division se voit dans le compte ; une scission (Corteva, 77,65 puis 12,57 $), dans un 8-K
    saut = px.rupture(serie, na.periode(d[b])[1], cloture.seance)
    if saut and not na.garde_confirmee(d[b]):
        return None, "division d'actions possible depuis les comptes"
    if saut and achevees(jour_decale(saut[0], -10), jour_decale(saut[1], 5)):
        return None, 'saut du cours et acquisition ou cession achevée au même moment'
    if serie[-1].seance > cloture.seance:
        return None, 'un cours plus récent, pas encore confirmé, dément celui-ci'
    avant, apres = na.nombre_annuel(d[a], fin), nombre(b)
    k = na.facteur(d, a, b, apres / avant if avant and apres else None, px.rupture(serie, d[a]['depot'], d[b]['depot']) is None)
    if k is None:
        return None, "division d'actions possible depuis les comptes"
    if na.perimetre_change(d, a, b):
        return None, 'grande activité vendue ou séparée depuis les comptes'
    x = borner(cloture.cours * k / par_action)
    return x, None if x is not None else 'PER hors des bornes'


# --- Toutes les sociétés ------------------------------------------------------------------------------------------------

def numeros(v):
    """Les numéros d'une société à la SEC : celui d'aujourd'hui, et l'ancien où sont encore ses comptes (Enviri, ExxonMobil)."""
    return [n for n in (v['cik'], v.get('ancien_cik')) if n]


_DEPOSANT = re.compile(rb'"accn": ?"(\d{10})-')


def _ouvrir(chemin, voulus=()):
    global _ZIP, _VOULUS
    _ZIP, _VOULUS = zipfile.ZipFile(chemin), voulus


def _deposants(nom):
    """(numéro de ce fichier de l'archive, les autres sociétés voulues qui ont déposé un des rapports qu'il porte)."""
    cik = int(nom[3:13])
    return cik, {int(x) for x in set(_DEPOSANT.findall(_ZIP.read(nom)))} & _VOULUS - {cik}


def _lire(demande):
    """(société, rapports) : ceux de ses numéros, puis ceux qu'elle a déposés et que l'archive range sous une autre, preuve à l'appui."""
    cik, siens, ailleurs = demande
    d = {}
    for n in siens + ailleurs:
        try:
            lus = na.depots(json.loads(_ZIP.read(f'CIK{n:010d}.json')))
        except KeyError:
            continue
        if n not in siens:
            lus = {a: x for a, x in lus.items() if int(a[:10]) in siens and na.meme_societe(d, x)}
        d = {**lus, **d}
    return cik, d


def lire_societes(chemin, demandes):
    """(société, na.depots de tous ses rapports) pour chacune. demandes : {société: ses numéros}.

    Un rapport commun à une société et à ses filiales n'est rangé que sous l'une d'elles : ceux de NextEra de juillet et d'octobre 2026 sont chez
    Florida Power & Light. Le début du numéro d'un rapport dit souvent qui l'a déposé : toute l'archive est donc parcourue (une minute)."""
    voulus, ailleurs = frozenset(n for l in demandes.values() for n in l), {}
    noms = [n for n in zipfile.ZipFile(chemin).namelist() if re.fullmatch(r'CIK\d{10}\.json', n)]
    with ProcessPoolExecutor(initializer=_ouvrir, initargs=(chemin, voulus)) as ex:
        for cik, trouves in ex.map(_deposants, noms, chunksize=100):
            for x in trouves:
                ailleurs.setdefault(x, set()).add(cik)
        lots = [(c, l, sorted({x for n in l for x in ailleurs.get(n, ())} - set(l))) for c, l in sorted(demandes.items())]
        yield from ex.map(_lire, lots, chunksize=50)


def cours_des_societes(comptes, series, aujourdhui, relus):
    """({symbole: (société, clôture, série)}, {symbole: raison}, {société: {symbole: dernier cours}}) : une clôture sûre par symbole, de 45 jours
    au plus ; et le dernier cours connu, même plus vieux, de chaque catégorie d'actions d'une société."""
    limite = (aujourdhui - timedelta(days=AGE_MAX)).isoformat()
    trouves, sans, categories = {}, {}, {}
    i_fin, i_net = comptes['colonnes'].index('fin_exercice'), comptes['colonnes'].index('net_m')
    for principal, v in comptes['societes'].items():
        derniere = v['exercices'][-1]
        societe = {'symbole': principal, 'nom': v['nom'], 'cik': v['cik'], 'numeros': numeros(v), 'etranger': v.get('etranger') or v['devise'] != 'USD',
                   'fin': derniere[i_fin], 'net': derniere[i_net] * 1e6 if derniere[i_net] is not None else None}
        for symbole in [principal] + [x for x in v.get('autres', []) if est_action(principal, x)]:
            serie = px.sans_aberrants(series.get(px.cle(symbole), []))
            if not serie:
                sans[symbole] = 'aucune ligne en dix-neuf mois'
                continue
            bons, raison = titre_de(symbole, societe, serie, relus)
            if bons is None:
                sans[symbole] = raison
                continue
            cloture = px.dernier_cours(bons)
            categories.setdefault(principal, {})[symbole] = (cloture or bons[-1]).cours
            if cloture is None:
                sans[symbole] = 'un cours que rien ne confirme'
            elif cloture.seance < limite:
                sans[symbole] = f'dernier cours de plus de {AGE_MAX} jours'
            else:
                trouves[symbole] = (societe, cloture, serie)
    return trouves, {s: r for s, r in sans.items() if s in comptes['societes']}, categories


def publies(chemin):
    """cours-us.json tel que publié ; None s'il n'y en a pas. Abîmé, il arrête le robot, sauf avec FORCER=1, qui le refait."""
    if not os.path.exists(chemin):
        return None
    try:
        with open(chemin) as f:
            d = json.load(f)
        if isinstance(d['seance'], str) and isinstance(d['societes'], dict):
            return d
    except (ValueError, KeyError, TypeError):
        pass
    print('cours-us.json est abîmé', flush=True)
    if os.environ.get('FORCER') != '1':
        raise SystemExit("cours-us.json est abîmé (FORCER=1 pour le refaire)")
    return None


def seance_publiee(sortie):
    """La séance du fichier déjà publié ; vide s'il n'y en a pas, ou s'il faut la refaire."""
    if '1' in (os.environ.get('FORCER'), os.environ.get('REFAIRE')):
        return ''
    return (publies(sortie) or {'seance': ''})['seance']


def attendue(aujourdhui=None):
    """Vrai si la dernière quinzaine que la SEC doit avoir publiée n'est pas encore dans cours-us.json."""
    nom, = px.fichiers(aujourdhui or date.today(), 1)
    return seance_publiee(os.path.join(RACINE, 'cours-us.json')) < px.premiere_seance(nom, px.fermetures())


def main(aujourdhui=None):
    aujourdhui = aujourdhui or date.today()
    fermes, sortie = px.fermetures(), os.path.join(RACINE, 'cours-us.json')
    publiee = seance_publiee(sortie)
    _SOUMISSIONS.clear()
    chemins = []
    for i, nom in enumerate(px.fichiers(aujourdhui, FICHIERS)):
        if not chemins and publiee >= px.premiere_seance(nom, fermes):
            print(f'{nom} : séance du {publiee} déjà publiée, rien à refaire')
            return
        chemin = obtenir(nom)
        if chemin is None:
            print(f'{nom} : ' + (('absent du dossier' if HORS_LIGNE else 'absent de la SEC') if chemins else 'pas encore publié'), flush=True)
        elif lisible(chemin):
            chemins.append(chemin)
        elif not chemins:
            raise SystemExit(f"{nom} est illisible : cours-us.json n'est pas remplacé, à redemander demain")
        if i >= 3 and not chemins:
            raise SystemExit('aucun fichier récent de la SEC : les adresses ont peut-être changé')
    with open(os.path.join(RACINE, 'comptes-us.json')) as f:
        comptes = json.load(f)
    voulus = {px.cle(s) for p, v in comptes['societes'].items() for s in [p] + v.get('autres', [])}
    series = px.series(chemins, voulus, fermes)
    seance = max(x[-1].seance for x in px.series(chemins[:1], voulus, fermes).values())
    trouves, sans_cours, categories = cours_des_societes(comptes, series, aujourdhui, lire_relus())
    print(f'séance du {seance} : {len(trouves)} cours, {len(chemins)} fichiers lus', flush=True)

    par_cik = {}
    for symbole, (societe, _, _) in trouves.items():
        if not societe['etranger']:
            par_cik.setdefault(societe['cik'], []).append(symbole)
    resultat = {s: [c.seance, c.cours, None, None, None] for s, (_, c, _) in trouves.items()}
    sans_cap, sans_per = ({s: 'comptes étrangers (20-F, 40-F)' for s, (x, _, _) in trouves.items() if x['etranger']} for _ in range(2))
    if par_cik:
        demandes = {c: trouves[l[0]][0]['numeros'] for c, l in par_cik.items()}
        offreurs = deposants_de_fusion({n for l in demandes.values() for n in l}, seance)
        for cik, d in lire_societes(archive(), demandes):
            achevees = lambda de, a: ev.acquisitions(soumissions(cik), de, a)
            fusions = achevees if offreurs & set(demandes[cik]) else lambda de, a: []
            for symbole in par_cik[cik]:
                societe, cloture, serie = trouves[symbole]
                if certificat(cloture, d):
                    sans_cap[symbole] = sans_per[symbole] = 'certificat étranger (ADR, ADS)'
                    continue
                voisines = [c for s, c in categories[societe['symbole']].items() if s != symbole]
                cap, raison = capitalisation(d, cloture, serie, voisines, fusions)
                if raison:
                    sans_cap[symbole] = raison
                else:
                    resultat[symbole][2] = round(cap / 1e6, 1 if cap >= 1e8 else 3)
                resultat[symbole][3], raison = per(d, societe, cloture, serie, voisines, achevees)
                if raison:
                    sans_per[symbole] = raison
                else:
                    resultat[symbole][4] = societe['fin']
    resultat = memes_capitalisations(resultat, trouves)
    journal(comptes, resultat, sans_cours, sans_cap, sans_per)
    verifier(sortie, resultat)
    with open(sortie, 'w') as f:
        json.dump({'source': 'SEC, Fails-to-Deliver Data', 'prepare_le': aujourdhui.isoformat(), 'seance': seance, 'colonnes': COLONNES,
                   'societes': dict(sorted(resultat.items()))}, f, ensure_ascii=False, separators=(',', ':'))
    print(f'cours-us.json : {len(resultat)} lignes, {os.path.getsize(sortie) / 1e3:.0f} ko')


def memes_capitalisations(resultat, trouves):
    """GOOG a la capitalisation de GOOGL : c'est la même société, comptée au cours de son titre principal."""
    for symbole, (societe, _, _) in trouves.items():
        principal = resultat.get(societe['symbole'])
        if symbole != societe['symbole'] and principal:
            resultat[symbole][2] = principal[2] if resultat[symbole][2] is not None else None
    return resultat


def journal(comptes, resultat, sans_cours, sans_cap, sans_per):
    """Combien de sociétés ont chaque chiffre, et pourquoi les autres ne l'ont pas ; les plus grandes sont nommées, pour être relues."""
    i_ca = comptes['colonnes'].index('ca_m')
    ventes = {s: v['exercices'][-1][i_ca] or 0 for s, v in comptes['societes'].items() if v['devise'] == 'USD'}
    societes = [l for s, l in resultat.items() if s in comptes['societes']]
    for quoi, n, raisons in (('un cours', len(societes), sans_cours), ('une capitalisation', sum(l[2] is not None for l in societes), sans_cap),
                             ('un PER', sum(l[3] is not None for l in societes), sans_per)):
        print(f'{n} sociétés sur {len(comptes["societes"])} ont {quoi}')
        raisons = {s: r for s, r in raisons.items() if s in comptes['societes']}
        for raison, combien in Counter(raisons.values()).most_common():
            grandes = sorted((s for s, r in raisons.items() if r == raison), key=lambda s: -ventes.get(s, 0))[:12]
            print(f'  sans {quoi[3:].strip()}, {raison} : {combien} ({", ".join(grandes)})')


def verifier(chemin, resultat):
    """Arrête le robot si le fichier se vide ou change trop par rapport à celui publié : moins de 90 % des sociétés, des capitalisations ou des
    PER, ou la moitié des capitalisations changées de plus de 40 %. FORCER=1 passe outre, après lecture du message."""
    avant = publies(chemin)
    if avant is None:
        return
    avant, alertes = avant['societes'], []
    if len(resultat) < 0.9 * len(avant):
        alertes.append(f'{len(resultat)} sociétés au lieu de {len(avant)}')
    remplis = lambda x, i: {s: l[i] for s, l in x.items() if l[i] is not None}
    a, b = remplis(avant, 2), remplis(resultat, 2)
    if len(b) < 0.9 * len(a):
        alertes.append(f'{len(b)} capitalisations au lieu de {len(a)}')
    if len(remplis(resultat, 3)) < 0.9 * len(remplis(avant, 3)):
        alertes.append(f'{len(remplis(resultat, 3))} PER au lieu de {len(remplis(avant, 3))}')
    communes = [b[s] / a[s] for s in a if s in b]
    changees = sum(not 0.6 <= r <= 1.4 for r in communes)
    if communes and changees >= len(communes) / 2:
        alertes.append(f'{changees} capitalisations sur {len(communes)} changées de plus de 40 %')
    if alertes:
        print('Les cours changent trop : ' + ' ; '.join(alertes), flush=True)
        if os.environ.get('FORCER') != '1':
            raise SystemExit("cours-us.json n'est pas remplacé (FORCER=1 pour passer outre)")


if __name__ == '__main__':
    if sys.argv[1:] == ['--attendue']:
        print('attendue=' + ('oui' if attendue() else 'non'))
    else:
        main()
