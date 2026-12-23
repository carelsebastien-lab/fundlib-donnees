"""Le niveau de chaque jour du Portefeuille Fundlib, ajouté à portefeuille-fundlib.json (règle : indice/METHODE.md,
« Le niveau de chaque jour »).

    python3 indice/niveau_quotidien.py --feuille                      (le robot du soir : l'adresse est dans FEUILLE_COURS_URL)
    python3 indice/niveau_quotidien.py clotures.csv --jour AAAA-MM-JJ [--source "d'où viennent les clôtures"]
    python3 indice/niveau_quotidien.py clotures.csv --jour AAAA-MM-JJ --corriger "la raison"
    python3 indice/niveau_quotidien.py --verifier                     (relit la série publiée, n'écrit rien)

Le fichier des cours : celui de portefeuille_fundlib.py (symbole;per;cap_md_eur;cours_eur) avec une colonne de plus,
date_cours, la date de la séance du cours. Un symbole peut avoir plusieurs lignes, une par séance : chaque jour prend la
dernière clôture connue ce jour-là. Point-virgule ou virgule, décimales à la française ou à l'anglaise, dates
AAAA-MM-JJ ou JJ/MM/AAAA, suivies ou non de l'heure.

Aucun cours n'est publié ni écrit dans le journal du robot, qui est public : seulement des symboles, des dates et des niveaux.
"""
import argparse, csv, io, json, math, os, re, sys, urllib.request
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import portefeuille_fundlib as pf  # noqa: E402

ADRESSE = 'FEUILLE_COURS_URL'
VARIATION_MAX = 0.15         # d'un jour à l'autre, au-delà : à relire avant de publier
ECART_COURS = (0.55, 1.8)    # cours ÷ cours de la révision : au-delà, une devise, des pence ou une division d'actions
AGE_MAX_JOURS = 7            # le dernier niveau publié, pour le contrôle de la semaine


class Refus(Exception):
    """Le niveau du jour ne se publie pas : la raison, sans aucun cours."""


# ——— Bourses et jours ———

def place(symbole):
    """La bourse d'un symbole : son suffixe (« L », « MI », « ST »…), « US » sans suffixe."""
    m = re.search(r'\.([A-Z]+)$', symbole)
    return m.group(1) if m else 'US'


def lire_fermes():
    return pf.fermetures()['places']


def ouverte(bourse, jour, fermes):
    """Une bourse absente de jours-fermes.json n'est fermée que le week-end : un cours d'avant y est alors refusé."""
    return jour.weekday() < 5 and jour.isoformat() not in fermes.get(bourse, [])


def derniere_seance(bourse, jour, fermes):
    while not ouverte(bourse, jour, fermes):
        jour -= timedelta(days=1)
    return jour


def jour_de_l_indice(composition, jour, fermes):
    """Vrai si au moins une des bourses des sociétés de l'indice a coté ce jour-là."""
    return any(ouverte(b, jour, fermes) for b in {place(x['symbole']) for x in composition})


def maintenant():
    return datetime.now(timezone.utc)


def derniere_cloture(instant):
    """Le dernier jour de semaine dont la séance de New York est finie (16 h, et un quart d'heure pour que le cours arrive)."""
    ny = instant.astimezone(ZoneInfo('America/New_York'))
    jour = ny.date() if (ny.hour, ny.minute) >= (16, 15) else ny.date() - timedelta(days=1)
    while jour.weekday() >= 5:
        jour -= timedelta(days=1)
    return jour


# ——— Lecture des cours ———

def nombre(brut):
    x = re.sub(r'[\s\u00a0\u202f]', '', brut or '')
    if ',' in x and '.' in x:
        return None
    try:
        n = float(x.replace(',', '.'))
    except ValueError:
        return None
    return n if math.isfinite(n) and n > 0 else None


def jour_lu(brut):
    x = re.split(r'[ T]', (brut or '').strip())[0]
    m = re.fullmatch(r'(\d{2})/(\d{2})/(\d{4})', x)
    try:
        return date.fromisoformat(f'{m[3]}-{m[2]}-{m[1]}' if m else x).isoformat()
    except ValueError:
        return None


def lire_cours(texte):
    """{symbole: {date de séance: cours en euros}} ; une ligne sans cours lisible ou sans date est laissée de côté."""
    entete = texte.lstrip('\ufeff').split('\n', 1)[0]
    lignes = csv.DictReader(io.StringIO(texte.lstrip('\ufeff')), delimiter=';' if entete.count(';') >= entete.count(',') else ',')
    manquent = {'symbole', 'cours_eur', 'date_cours'} - set(lignes.fieldnames or [])
    if manquent:
        raise Refus(f'colonnes absentes du fichier des cours : {", ".join(sorted(manquent))}')
    cours = {}
    for l in lignes:
        symbole, c, d = (l['symbole'] or '').strip(), nombre(l['cours_eur']), jour_lu(l['date_cours'])
        if not symbole or c is None or d is None:
            continue
        if cours.setdefault(symbole, {}).setdefault(d, c) != c:
            raise Refus(f'{symbole} : deux cours différents pour la séance du {d}')
    return cours


def telecharger():
    """La feuille de cours ; une panne ne dit jamais l'adresse (le journal est public)."""
    try:
        with urllib.request.urlopen(os.environ[ADRESSE].strip(), timeout=120) as r:
            return r.read().decode('utf-8')
    except Exception as e:  # noqa: BLE001 : le message d'origine peut contenir l'adresse
        raise Refus(f'la feuille de cours ne se lit pas ({type(e).__name__})') from None


# ——— Le niveau d'un jour ———

def revision_du(publie, jour):
    r = [x for x in publie['revisions'] if x['date'] <= jour.isoformat()]
    if not r or jour.isoformat() < publie['lancement']:
        raise Refus(f'le {jour} est avant le lancement ({publie["lancement"]})')
    return r[-1]


def calculer(publie, jour, cours, fermes, accepter=()):
    """Somme des parts × dernière clôture en euros. Le jour d'une révision : le niveau publié avec elle, sans calcul."""
    r = revision_du(publie, jour)
    if r['date'] == jour.isoformat():
        return round(float(r['niveau']), 4)
    total, refus = 0.0, []
    for x in r['composition']:
        s = x['symbole']
        if not x.get('parts'):
            raise Refus(f'{s} : parts pas encore fixées pour la révision du {r["date"]}')
        dates = [d for d in cours.get(s, {}) if d <= jour.isoformat()]
        if not dates:
            refus.append(f'{s} : pas de cours daté')
            continue
        d = max(dates)
        attendue = derniere_seance(place(s), jour, fermes).isoformat()
        if d < attendue:
            refus.append(f'{s} : cours du {d}, sa bourse a coté le {attendue}')
            continue
        c = cours[s][d]
        rapport = c / (x['poids'] * r['niveau'] / x['parts'])  # le cours en euros de la révision se retrouve par ses parts
        if not ECART_COURS[0] <= rapport <= ECART_COURS[1] and s not in accepter:
            refus.append(f'{s} : cours très loin de celui de la révision (devise, pence ou division d\'actions ?), à relire')
            continue
        total += x['parts'] * c
    if refus:
        raise Refus(' ; '.join(refus))
    return round(total, 4)


def ajouter(publie, jour, cours, fermes, corriger=None, accepter=(), le=None):
    """Ajoute le niveau du jour (publie est modifié). Rend « ajouté », « déjà publié », « corrigé » ou « pas de séance »."""
    r = revision_du(publie, jour)
    if not jour_de_l_indice(r['composition'], jour, fermes):
        return 'pas de séance'
    serie = {d: n for d, n in publie.get('niveaux', [])}
    cle = jour.isoformat()
    if cle in serie and not corriger:
        return 'déjà publié'
    niveau = calculer(publie, jour, cours, fermes, accepter)
    if cle in serie:
        if serie[cle] == niveau:
            return 'déjà publié'
        publie.setdefault('corrections', []).append({'date': cle, 'avant': serie[cle], 'apres': niveau, 'raison': corriger, 'corrige_le': (le or maintenant().date()).isoformat()})
    premiere = publie['revisions'][0]
    serie.setdefault(premiere['date'], round(float(premiere['niveau']), 4))
    avant = [n for d, n in sorted(serie.items()) if d < cle]
    if avant and abs(niveau / avant[-1] - 1) > VARIATION_MAX and not accepter:
        raise Refus(f'le niveau bougerait de plus de {VARIATION_MAX:.0%} depuis le jour d\'avant : à relire')
    corrige = cle in serie and serie[cle] != niveau
    serie[cle] = niveau
    publie['niveaux'] = [[d, n] for d, n in sorted(serie.items())]
    return 'corrigé' if corrige else 'ajouté'


# ——— Contrôle de la série publiée ———

def points_niveaux(publie, aujourdhui, fermes):
    """Ce qui cloche dans la série publiée (vide si tout va bien, ou si elle n'a pas commencé)."""
    niveaux = publie.get('niveaux')
    if niveaux is None:
        return []
    nom = '`portefeuille-fundlib.json`, niveaux'
    if not isinstance(niveaux, list) or not niveaux or not all(
            isinstance(x, list) and len(x) == 2 and jour_lu(str(x[0])) == x[0] and isinstance(x[1], (int, float)) and x[1] > 0 for x in niveaux):
        return [f'{nom} : série illisible']
    points = []
    jours = [d for d, _ in niveaux]
    if jours != sorted(set(jours)):
        return [f'{nom} : les jours ne sont pas dans l\'ordre, ou l\'un est en double']
    serie = dict(niveaux)
    if jours[0] != publie['lancement'] or serie[jours[0]] != 100:
        points.append(f'{nom} : la série ne part pas de 100 au lancement ({publie["lancement"]})')
    for r in publie['revisions']:
        if r['date'] in serie and abs(serie[r['date']] - r['niveau']) > 1e-9:
            points.append(f'{nom} : le {r["date"]}, le niveau n\'est pas celui de la révision')
    absents, jour = [], date.fromisoformat(jours[0])
    while jour.isoformat() < jours[-1]:
        if jour.isoformat() not in serie and jour_de_l_indice(revision_du(publie, max(jour, date.fromisoformat(publie['lancement'])))['composition'], jour, fermes):
            absents.append(jour.isoformat())
        jour += timedelta(days=1)
    if absents:
        points.append(f'{nom} : {len(absents)} jour{"s" if len(absents) > 1 else ""} de bourse sans niveau ({", ".join(absents[:10])})')
    if len(niveaux) > 1 and abs(niveaux[-1][1] / niveaux[-2][1] - 1) > VARIATION_MAX:
        points.append(f'{nom} : plus de 15 % d\'écart entre les deux derniers jours')
    age = (aujourdhui - date.fromisoformat(jours[-1])).days
    if age > AGE_MAX_JOURS:
        points.append(f'{nom} : le dernier est du {jours[-1]}, il y a {age} jours')
    return points


def points_fermetures(fermetures, aujourdhui):
    """La liste des jours de fermeture a une fin : le dire un mois avant."""
    reste = (date.fromisoformat(fermetures['jusqu_au']) - aujourdhui).days
    if reste >= 30:
        return []
    return [f'`indice/jours-fermes.json` : la liste s\'arrête le {fermetures["jusqu_au"]} ; relire les calendriers officiels des bourses et ajouter l\'année suivante']


def main(arguments=None):
    a = argparse.ArgumentParser(description='Le niveau de chaque jour du Portefeuille Fundlib')
    a.add_argument('fichier', nargs='?', help='le fichier des clôtures (CSV)')
    a.add_argument('--feuille', action='store_true', help=f'lire les cours à l\'adresse du secret {ADRESSE}')
    a.add_argument('--jour', type=date.fromisoformat, help='par défaut : la dernière séance finie à New York')
    a.add_argument('--source', help='d\'où viennent les clôtures d\'un jour rempli après coup (publié dans le fichier)')
    a.add_argument('--corriger', metavar='RAISON', help='remplacer un niveau déjà publié (la correction est publiée)')
    a.add_argument('--accepter', action='append', default=[], metavar='SYMBOLE', help='un cours très loin de celui de la révision, relu et juste')
    a.add_argument('--verifier', action='store_true', help='relire la série publiée')
    o = a.parse_args(arguments)
    if o.feuille and not os.environ.get(ADRESSE, '').strip():
        print(f'::notice::Le secret {ADRESSE} n\'est pas réglé dans ce dépôt : pas de niveau ce soir.')
        return 0
    try:
        publie, fermes = json.load(open(pf.SORTIE)), lire_fermes()
        if o.verifier:
            points = points_niveaux(publie, maintenant().date(), fermes)
            print('\n'.join(points) or 'Niveaux publiés : tout est en ordre.')
            return 1 if points else 0
        if not o.feuille and not o.fichier:
            a.error('donner un fichier de clôtures, ou --feuille')
        close = derniere_cloture(maintenant())
        jour = o.jour or close
        if jour > close:
            raise Refus('la séance de New York de ce jour n\'est pas finie')
        if jour < close and not (o.source or o.corriger):
            raise Refus('un jour rempli après coup demande --source : d\'où viennent ses clôtures')
        texte = telecharger() if o.feuille else open(o.fichier, encoding='utf-8').read()
        fait = ajouter(publie, jour, lire_cours(texte), fermes, o.corriger, o.accepter)
        if fait == 'ajouté' and (jour < close or o.source):
            passe = publie.setdefault('remplis_apres_coup', [])
            le = maintenant().date().isoformat()
            source = o.source or o.corriger
            meme = next((x for x in passe if x['source'] == source and x['rempli_le'] == le), None)
            if meme:
                meme['jours'] = sorted({*meme['jours'], jour.isoformat()})
            else:
                passe.append({'jours': [jour.isoformat()], 'source': source, 'rempli_le': le})
        if fait in ('ajouté', 'corrigé'):
            pf.ecrire(publie)
    except Refus as e:
        print(f'::error::Niveau refusé : {e}')
        return 1
    print(f'{jour} : {fait}' + (f', niveau {dict(publie["niveaux"])[jour.isoformat()]}' if fait != 'pas de séance' else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
