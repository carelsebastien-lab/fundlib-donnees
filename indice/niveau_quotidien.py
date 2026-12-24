"""Le niveau de chaque jour du Portefeuille Fundlib, ajouté à portefeuille-fundlib.json (règle : indice/METHODE.md,
« Le niveau de chaque jour »).

    python3 indice/niveau_quotidien.py --feuille                      (le robot du soir : l'adresse est dans FEUILLE_COURS_URL)
    python3 indice/niveau_quotidien.py clotures.csv --jour AAAA-MM-JJ [--source "d'où viennent les clôtures"]
    python3 indice/niveau_quotidien.py clotures.csv --jour AAAA-MM-JJ --corriger "la raison"
    python3 indice/niveau_quotidien.py clotures.csv --jour AAAA-MM-JJ --accepter DECK --accepter niveau --raison "la raison"
    python3 indice/niveau_quotidien.py --division DECK 6 --jour AAAA-MM-JJ      (6 actions pour 1, à partir de ce jour)
    python3 indice/niveau_quotidien.py --verifier                     (relit la série publiée, n'écrit rien)

Le fichier des cours, une ligne par société :
    symbole;cours;cours_veille;devise;cours_eur;date_cours
cours et devise : le cours dans la devise de sa bourse (en livres à Londres, pas en pence) ; cours_veille : la clôture de la séance
d'avant, dans la même unité, ajustée d'une division (facultatif) ; cours_eur : le cours en euros, au taux de change du soir du
niveau, y compris pour une bourse fermée ce jour-là ; date_cours : la date de la séance du cours, pas celle de la lecture. Les colonnes per et cap_md_eur de portefeuille_fundlib.py peuvent rester. Un symbole peut avoir une
ligne par séance : chaque jour prend la sienne. Point-virgule ou virgule, décimales à la française ou à l'anglaise, dates
AAAA-MM-JJ ou JJ/MM/AAAA, suivies ou non de l'heure.

Aucun cours n'est publié ni écrit dans le journal du robot, qui est public : seulement des symboles, des dates, des niveaux et,
pour repérer une division d'actions, l'écart de chaque société depuis la révision, arrondi à 5 % pour ne pas redonner son cours.
"""
import argparse, csv, io, json, math, os, re, sys, urllib.request
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import portefeuille_fundlib as pf  # noqa: E402

ADRESSE = 'FEUILLE_COURS_URL'
ADRESSE_BCE = 'https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml'
VARIATION_MAX = 0.05         # le niveau, en une séance ; × racine du nombre de séances depuis le dernier publié (variation_max)
DESACCORD = 0.12             # une société : son repère face à la variation du jour que donne la feuille ; au-delà, une division ou une devise
BORNES_SANS_VEILLE = (0.70, 1.40)  # une société depuis son repère, sans cours de la veille ou après des jours manqués
# Google dit ajuster la clôture de la veille d'une division ; personne ne l'a encore vu. Tant que c'est False, un cours divisé ou
# multiplié par deux ou plus en une séance se relit à la main, même si la feuille dit la même chose. À la première division : si le
# refus dit que le cours « ne suit pas le dernier connu », Google l'ajuste, mettre True ; s'il parle de « la veille », non.
VEILLE_AJUSTEE_VERIFIEE = False
SEANCE_CROYABLE = (0.55, 1.85)
PAS_DES_REPERES = 0.05       # publiés avec les parts, des repères plus précis redonneraient les cours
ECART_TAUX = 0.04            # cours en euros face au cours et au taux de la BCE (relevé à 14 h 15, le cours l'est le soir)
AGE_TAUX = 7                 # le dernier taux de la BCE avant ce jour (week-end, fériés)
# la devise attendue à chaque bourse
DEVISES = {'US': 'USD', 'L': 'GBP', 'ST': 'SEK', 'SW': 'CHF', 'CO': 'DKK', 'OL': 'NOK', 'T': 'JPY', 'WA': 'PLN',
           'TO': 'CAD', 'V': 'CAD', 'AX': 'AUD', 'HK': 'HKD', 'KS': 'KRW', 'KQ': 'KRW',
           **{p: 'EUR' for p in ('PA', 'AS', 'BR', 'LS', 'MC', 'DE', 'F', 'MI', 'HE', 'VI', 'IR')}}
AGE_MAX_JOURS = 7            # le dernier niveau publié, pour le contrôle de la semaine


class Refus(Exception):
    """Le niveau du jour ne se publie pas : la raison, sans aucun cours. `prouves` : les repères des sociétés dont le cours de ce
    soir, lui, est sûr ; gardés, ils évitent qu'un soir refusé fasse refuser les suivants."""
    def __init__(self, raison, prouves=None):
        super().__init__(raison)
        self.prouves = prouves or {}


# ——— Bourses et jours ———

def place(symbole):
    """La bourse d'un symbole : son suffixe s'il est celui d'une bourse connue (« L », « MI », « ST »…), sinon New York (« BRK.B » est
    une catégorie d'actions)."""
    m = re.search(r'\.([A-Z]+)$', symbole)
    return m.group(1) if m and m.group(1) in DEVISES else 'US'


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


def seances(publie, de, a, fermes):
    """Les jours de l'indice après `de`, jusqu'à `a` compris."""
    jours, jour = [], de + timedelta(days=1)
    while jour <= a:
        if jour_de_l_indice(revision_du(publie, jour)['composition'], jour, fermes):
            jours.append(jour)
        jour += timedelta(days=1)
    return jours


def variation_max(publie, de, a, fermes):
    """Ce dont le niveau peut bouger entre deux jours publiés sans être relu : 5 % × racine du nombre de séances."""
    return VARIATION_MAX * math.sqrt(max(1, len(seances(publie, de, a, fermes))))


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


def symboles(publie):
    """Les sociétés de l'indice, à toutes ses révisions : les seules lignes de la feuille que le robot lit."""
    return {x['symbole'] for r in publie['revisions'] for x in r['composition']}


def lire_cours(texte, indice):
    """{symbole: {date de séance: (cours en euros, cours, devise, cours de la veille)}} pour les sociétés de l'indice ; une ligne sans cours en euros
    lisible ou sans date est laissée de côté, une ligne d'une autre société aussi."""
    entete = texte.lstrip('\ufeff').split('\n', 1)[0]
    lignes = csv.DictReader(io.StringIO(texte.lstrip('\ufeff')), delimiter=';' if entete.count(';') >= entete.count(',') else ',')
    manquent = {'symbole', 'cours_eur', 'date_cours'} - set(lignes.fieldnames or [])
    if manquent:
        raise Refus(f'colonnes absentes du fichier des cours : {", ".join(sorted(manquent))}')
    cours = {}
    for l in lignes:
        symbole, eur, d = (l['symbole'] or '').strip(), nombre(l['cours_eur']), jour_lu(l['date_cours'])
        if symbole not in indice or eur is None or d is None:
            continue
        c = (eur, nombre(l.get('cours')), (l.get('devise') or '').strip().upper(), nombre(l.get('cours_veille')))
        if cours.setdefault(symbole, {}).setdefault(d, c) != c:
            raise Refus(f'{symbole} : deux cours différents pour la séance du {d}')
    return cours


def taux_bce():
    """{jour: {devise: unités pour 1 euro}} sur 90 jours, d'après la BCE ; vide si elle ne répond pas (le niveau est alors refusé)."""
    try:
        with urllib.request.urlopen(ADRESSE_BCE, timeout=60) as r:
            xml = r.read().decode('utf-8')
    except OSError:
        return {}
    return {jour: {d: float(t) for d, t in re.findall(r"currency=['\"]([A-Z]{3})['\"] rate=['\"]([\d.]+)['\"]", bloc)}
            for jour, bloc in re.findall(r"<Cube time=['\"](\d{4}-\d{2}-\d{2})['\"]>(.*?)</Cube>", xml, re.S)}


def devise_fausse(symbole, cours, jour, taux):
    """(ce qui ne va pas dans la conversion d'un cours, vrai si elle est fausse et non seulement invérifiable), ou None : la devise
    n'est pas celle de la bourse, ou le cours en euros n'est pas ce cours au taux de la BCE (des dollars ou des livres pris pour des euros)."""
    eur, brut, devise, _ = cours
    attendue = DEVISES.get(place(symbole))
    if brut is None or not devise:
        return 'pas de cours ni de devise dans le fichier : la conversion en euros ne se vérifie pas', False
    if attendue is None or devise != attendue:
        return f'devise {devise}, sa bourse cote en {attendue or "devise inconnue"}', True
    if devise == 'EUR':
        change = 1.0
    else:
        jours = [d for d in taux if d <= jour.isoformat() and (jour - date.fromisoformat(d)).days <= AGE_TAUX and devise in taux[d]]
        if not jours:
            return f'pas de taux de la BCE en {devise} : la conversion en euros ne se vérifie pas', False
        change = taux[max(jours)][devise]
    if abs(eur * change / brut - 1) > ECART_TAUX:
        return f'cours en euros loin du cours converti au taux de la BCE (devise {devise} mal convertie ?)', True
    return None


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


def parts_du_jour(publie, r, ligne, jour):
    """Les parts d'une société ce jour-là : celles publiées, ramenées à avant les divisions d'actions qui l'ont suivi."""
    parts = ligne['parts']
    for d in publie.get('divisions', []):
        if d['symbole'] == ligne['symbole'] and d['date'] > jour.isoformat() and revision_du(publie, date.fromisoformat(d['date'])) is r:
            parts /= d['rapport']
    return parts


def diviser(publie, symbole, rapport, jour):
    """Inscrit une division d'actions (rapport : nouvelles actions pour une ancienne) : les parts de la société sont multipliées
    d'autant à partir de ce jour, le niveau ne bouge pas, et la division est publiée."""
    r = publie['revisions'][-1]
    ligne = next((x for x in r['composition'] if x['symbole'] == symbole), None)
    if ligne is None or not ligne.get('parts') or jour.isoformat() <= r['date']:
        raise Refus(f'{symbole} : pas de parts à diviser après la révision du {r["date"]}')
    if not rapport > 0 or rapport == 1:
        raise Refus('le rapport est le nombre de nouvelles actions pour une ancienne (2 pour une division par deux)')
    if any(d['symbole'] == symbole and d['date'] == jour.isoformat() for d in publie.get('divisions', [])):
        raise Refus(f'{symbole} : division du {jour} déjà inscrite')
    ligne['parts'] = round(ligne['parts'] * rapport, 8)
    publie.setdefault('divisions', []).append({'symbole': symbole, 'date': jour.isoformat(), 'rapport': float(rapport)})


def suivre(publie, r, jour, rapport, cours, repere, ferme, fermes):
    """(le cours d'une société suit-il son repère ?, est-ce prouvé ?). `repere` : (jour, rapport au cours de la révision), arrondi.
    Quand le repère est de la séance d'avant, ce qui a bougé depuis doit être ce que dit la feuille entre la veille et ce soir : le
    cours de la veille y est ajusté d'une division, le repère non. Sinon, des bornes larges, qui ne prouvent rien."""
    x, le = rapport / repere[1], date.fromisoformat(repere[0])
    attendu = None
    if len(seances(publie, le, jour, fermes)) == 1:
        if ferme:
            attendu = 1.0  # sa bourse n'a pas coté depuis le repère
        elif cours[1] and cours[3]:
            attendu = cours[1] / cours[3]
    if attendu is None:
        return BORNES_SANS_VEILLE[0] <= x <= BORNES_SANS_VEILLE[1], False
    suit = abs(x / attendu - 1) <= DESACCORD
    return suit, suit


def seance_incroyable(cours, ferme):
    """Vrai si la feuille dit un cours divisé ou multiplié par deux environ, ou plus, depuis la veille."""
    return not ferme and bool(cours[1] and cours[3]) and not SEANCE_CROYABLE[0] < cours[1] / cours[3] < SEANCE_CROYABLE[1]


def calculer(publie, jour, cours, fermes, taux, accepter=()):
    """(niveau, rapport de chaque société à son cours de la révision, écarts acceptés) : somme des parts × dernière clôture en
    euros. Le jour d'une révision : le niveau publié avec elle, sans calcul. `taux` None : conversions relues à la main."""
    r = revision_du(publie, jour)
    if r['date'] == jour.isoformat():
        return round(float(r['niveau']), 4), {x['symbole']: 1.0 for x in r['composition']}, []
    reperes = {s: x for s, x in publie.get('reperes', {}).items() if x[0] > r['date']}  # celui du jour de la révision peut dater d'avant elle : elle repart de 1
    total, rapports, acceptes, refus, prouves = 0.0, {}, [], [], {}
    for x in r['composition']:
        s = x['symbole']
        if not x.get('parts'):
            raise Refus(f'{s} : parts pas encore fixées pour la révision du {r["date"]}')
        dates_de = cours.get(s, {})
        dates = [d for d in dates_de if d <= jour.isoformat()]
        if not dates:
            refus.append(f'{s} : pas de cours daté')
            continue
        d = max(dates)
        attendue = derniere_seance(place(s), jour, fermes).isoformat()
        if d < attendue:
            refus.append(f'{s} : cours du {d}, sa bourse a coté le {attendue}')
            continue
        if d < jour.isoformat() and len(dates_de) > 1:
            refus.append(f'{s} : sa bourse était fermée le {jour} ; donner les cours de ce seul jour dans un fichier à part, en euros au taux de change de ce soir-là')
            continue
        parts, eur = parts_du_jour(publie, r, x, jour), dates_de[d][0]
        rapports[s] = eur * parts / (x['poids'] * r['niveau'])  # le cours en euros de la révision se retrouve par ses parts
        suit, prouve = suivre(publie, r, jour, rapports[s], dates_de[d], reperes.get(s, (r['date'], 1.0)), d < jour.isoformat(), fermes)
        fausse = None if taux is None else devise_fausse(s, dates_de[d], jour, taux)
        incroyable = suit and not VEILLE_AJUSTEE_VERIFIEE and seance_incroyable(dates_de[d], d < jour.isoformat())
        if prouve and not incroyable and not (fausse and fausse[1]):
            prouves[s] = [jour.isoformat(), arrondi(rapports[s])]
        if fausse:
            refus.append(f'{s} : {fausse[0]}')
            continue
        if incroyable and s not in accepter:
            refus.append(f'{s} : la feuille dit elle-même un cours divisé ou multiplié d\'autant depuis la veille : vrai mouvement, ou division que Google n\'ajuste pas ; à relire')
            continue
        if incroyable:
            acceptes.append(s)
        if not suit:
            if s not in accepter:
                refus.append(f'{s} : son cours ne suit pas le dernier connu (division d\'actions, pence ou devise ?), à relire')
                continue
            acceptes.append(s)
        total += parts * eur
    if refus:
        raise Refus(' ; '.join(refus), prouves)
    return round(total, 4), rapports, acceptes


def arrondi(rapport):
    return round(round(rapport / PAS_DES_REPERES) * PAS_DES_REPERES, 2)


def garder_les_reperes(publie, reperes):
    """Garde le repère de chaque société, sauf s'il est plus ancien que le sien. Rend vrai si quelque chose a changé."""
    connus = publie.get('reperes', {})
    neufs = {s: x for s, x in reperes.items() if x != connus.get(s) and x[0] >= connus.get(s, [''])[0]}
    if neufs:
        publie['reperes'] = {**connus, **neufs}
    return bool(neufs)


def ajouter(publie, jour, cours, fermes, taux, corriger=None, accepter=(), raison=None, le=None):
    """Ajoute le niveau du jour (publie est modifié). Rend « ajouté », « déjà publié », « corrigé » ou « pas de séance ».
    `accepter` : les sociétés, ou « niveau », dont l'écart a été relu à la main, avec la raison (publiée)."""
    if accepter and not raison:
        raise Refus('un écart accepté demande sa raison (--raison)')
    r = revision_du(publie, jour)
    if not jour_de_l_indice(r['composition'], jour, fermes):
        return 'pas de séance'
    serie = {d: n for d, n in publie.get('niveaux', [])}
    cle = jour.isoformat()
    if cle in serie and not corriger:
        return 'déjà publié'
    niveau, rapports, acceptes = calculer(publie, jour, cours, fermes, taux, accepter)
    if serie.get(cle) == niveau:
        return 'déjà publié'
    premiere = publie['revisions'][0]
    serie.setdefault(premiere['date'], round(float(premiere['niveau']), 4))
    reperes = {s: [cle, arrondi(x)] for s, x in rapports.items()}
    avant = [(d, n) for d, n in sorted(serie.items()) if d < cle]
    limite = variation_max(publie, date.fromisoformat(avant[-1][0]), jour, fermes) if avant else 0
    if avant and r['date'] != cle and abs(niveau / avant[-1][1] - 1) > limite:
        if 'niveau' not in accepter:
            raise Refus(f'le niveau bougerait de plus de {en_pour_cent(limite)} depuis le {avant[-1][0]} : à relire', reperes)
        acceptes.append('niveau')
    aujourdhui = (le or maintenant().date()).isoformat()
    corrige = cle in serie
    if corrige:
        publie.setdefault('corrections', []).append({'date': cle, 'avant': serie[cle], 'apres': niveau, 'raison': corriger, 'corrige_le': aujourdhui})
    if acceptes:
        publie.setdefault('ecarts_relus', []).append({'date': cle, 'ecarts': acceptes, 'raison': raison, 'relu_le': aujourdhui})
    serie[cle] = niveau
    publie['niveaux'] = [[d, n] for d, n in sorted(serie.items())]
    garder_les_reperes(publie, reperes)
    return 'corrigé' if corrige else 'ajouté'


# ——— Contrôle de la série publiée ———

NOM = '`portefeuille-fundlib.json`, niveaux'


def en_pour_cent(x):
    return f'{x * 100:.1f}'.replace('.', ',').replace(',0', '') + ' %'


def points_niveaux(publie):
    """Ce qui interdit de publier la série : illisible, désordre, base, révision, saut (vide si tout va bien, ou si elle n'a pas
    commencé). Un jour qui manque n'en est pas : `avertissements_niveaux`."""
    niveaux = publie.get('niveaux')
    if niveaux is None:
        return []
    if not isinstance(niveaux, list) or not niveaux or not all(
            isinstance(x, list) and len(x) == 2 and jour_lu(str(x[0])) == x[0] and isinstance(x[1], (int, float)) and x[1] > 0 for x in niveaux):
        return [f'{NOM} : série illisible']
    points = []
    jours = [d for d, _ in niveaux]
    if jours != sorted(set(jours)):
        return [f'{NOM} : les jours ne sont pas dans l\'ordre, ou l\'un est en double']
    serie = dict(niveaux)
    if jours[0] != publie['lancement'] or serie[jours[0]] != 100:
        points.append(f'{NOM} : la série ne part pas de 100 au lancement ({publie["lancement"]})')
    for r in publie['revisions']:
        if r['date'] in serie and abs(serie[r['date']] - r['niveau']) > 1e-9:
            points.append(f'{NOM} : le {r["date"]}, le niveau n\'est pas celui de la révision')
    relus = {x['date'] for x in publie.get('ecarts_relus', []) if 'niveau' in x['ecarts']} | {r['date'] for r in publie['revisions']}
    if len(niveaux) > 1 and jours[-1] not in relus:
        limite = variation_max(publie, date.fromisoformat(jours[-2]), date.fromisoformat(jours[-1]), lire_fermes())
        if abs(niveaux[-1][1] / niveaux[-2][1] - 1) > limite:
            points.append(f'{NOM} : plus de {en_pour_cent(limite)} d\'écart entre les deux derniers jours publiés')
    return points


def avertissements_niveaux(publie, aujourdhui, fermes):
    """Ce qu'il faut regarder sans arrêter le robot : des jours de bourse sans niveau (à remplir à la main), un dernier niveau
    trop vieux. Seulement pour une série qui se lit (points_niveaux)."""
    jours = [d for d, _ in publie.get('niveaux') or []]
    if not jours:
        return []
    points, absents, jour = [], [], date.fromisoformat(publie['lancement'])
    while jour.isoformat() < jours[-1]:
        if jour.isoformat() not in jours and jour_de_l_indice(revision_du(publie, jour)['composition'], jour, fermes):
            absents.append(jour.isoformat())
        jour += timedelta(days=1)
    if absents:
        points.append(f'{NOM} : {len(absents)} jour{"s" if len(absents) > 1 else ""} de bourse sans niveau, à remplir à la main ({", ".join(absents[:10])})')
    age = (aujourdhui - date.fromisoformat(jours[-1])).days
    if age > AGE_MAX_JOURS:
        points.append(f'{NOM} : le dernier est du {jours[-1]}, il y a {age} jours')
    return points


def points_fermetures(fermetures, aujourdhui):
    """La liste des jours de fermeture a une fin : le dire un mois avant."""
    reste = (date.fromisoformat(fermetures['jusqu_au']) - aujourdhui).days
    if reste >= 30:
        return []
    return [f'`indice/jours-fermes.json` : la liste s\'arrête le {fermetures["jusqu_au"]} ; relire les calendriers officiels des bourses et ajouter l\'année suivante']


def points_fermetures_publiees(publie):
    """Pour le contrôle de la semaine seulement : le robot du soir réécrit la liste, il ne s'arrête pas pour elle."""
    if publie.get('fermetures') == pf.fermetures():
        return []
    return ['`portefeuille-fundlib.json`, fermetures : ce n\'est pas la liste de `indice/jours-fermes.json` ; le robot du soir la réécrit à son prochain passage']


def main(arguments=None):
    a = argparse.ArgumentParser(description='Le niveau de chaque jour du Portefeuille Fundlib')
    a.add_argument('fichier', nargs='?', help='le fichier des clôtures (CSV)')
    a.add_argument('--feuille', action='store_true', help=f'lire les cours à l\'adresse du secret {ADRESSE}')
    a.add_argument('--jour', type=date.fromisoformat, help='par défaut : la dernière séance finie à New York')
    a.add_argument('--source', help='d\'où viennent les clôtures d\'un jour rempli après coup (publié dans le fichier)')
    a.add_argument('--corriger', metavar='RAISON', help='remplacer un niveau déjà publié (la correction est publiée)')
    a.add_argument('--accepter', action='append', default=[], metavar='SYMBOLE', help='un cours très loin du dernier connu, relu et juste ; « niveau » pour le niveau lui-même')
    a.add_argument('--raison', help='la raison des écarts acceptés (publiée)')
    a.add_argument('--devises-relues', action='store_true', help='un fichier sans cours ni devise : les conversions en euros ont été relues à la main')
    a.add_argument('--division', nargs=2, metavar=('SYMBOLE', 'RAPPORT'), help='inscrire une division d\'actions, à partir de --jour')
    a.add_argument('--verifier', action='store_true', help='relire la série publiée')
    o = a.parse_args(arguments)
    if o.feuille and not os.environ.get(ADRESSE, '').strip():
        print(f'::notice::Le secret {ADRESSE} n\'est pas réglé dans ce dépôt : pas de niveau ce soir.')
        return 0
    try:
        publie, fermes = json.load(open(pf.SORTIE)), lire_fermes()
        if o.verifier:
            points = points_niveaux(publie)
            avertis = [] if points else avertissements_niveaux(publie, maintenant().date(), fermes) + points_fermetures(pf.fermetures(), maintenant().date())
            print('\n'.join([f'::error::{x}' for x in points] + [f'::warning::{x}' for x in avertis]) or 'Niveaux publiés : tout est en ordre.')
            return 1 if points else 0
        if o.division:
            if not o.jour or nombre(o.division[1]) is None:
                a.error('--division SYMBOLE RAPPORT demande --jour et un nombre')
            diviser(publie, o.division[0], nombre(o.division[1]), o.jour)
            pf.ecrire(publie)
            print(f'{o.division[0]} : division inscrite au {o.jour}, parts multipliées par {o.division[1]}')
            return 0
        if not o.feuille and not o.fichier:
            a.error('donner un fichier de clôtures, ou --feuille')
        close = derniere_cloture(maintenant())
        jour = o.jour or close
        if jour > close:
            raise Refus('la séance de New York de ce jour n\'est pas finie')
        if jour < close and not (o.source or o.corriger):
            raise Refus('un jour rempli après coup demande --source : d\'où viennent ses clôtures')
        texte = telecharger() if o.feuille else open(o.fichier, encoding='utf-8').read()
        taux = None if o.devises_relues and not o.feuille else taux_bce()
        fait = ajouter(publie, jour, lire_cours(texte, symboles(publie)), fermes, taux, o.corriger, o.accepter, o.raison)
        if fait == 'ajouté' and (jour < close or o.source):
            passe = publie.setdefault('remplis_apres_coup', [])
            le = maintenant().date().isoformat()
            source = o.source or o.corriger
            meme = next((x for x in passe if x['source'] == source and x['rempli_le'] == le), None)
            if meme:
                meme['jours'] = sorted({*meme['jours'], jour.isoformat()})
            else:
                passe.append({'jours': [jour.isoformat()], 'source': source, 'rempli_le': le})
        if fait in ('ajouté', 'corrigé') or (o.feuille and points_fermetures_publiees(publie)):
            pf.ecrire(publie)
    except Refus as e:
        # le robot garde quand même ce qui est sûr : les repères prouvés ce soir, et la liste des jours de fermeture
        if o.feuille and (garder_les_reperes(publie, e.prouves) or points_fermetures_publiees(publie)):
            pf.ecrire(publie)
        print(f'::error::Niveau refusé : {e}')
        return 1
    print(f'{jour} : {fait}' + (f', niveau {dict(publie["niveaux"])[jour.isoformat()]}' if fait != 'pas de séance' else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
