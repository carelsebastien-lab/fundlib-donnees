"""Portefeuille Fundlib : un indice public, calculé par des règles écrites d'avance (indice/METHODE.md).

Chaque trimestre (premier jour de bourse de janvier, avril, juillet, octobre) :
1. une note automatique « qualité et prix » pour chaque société de la base, à partir des comptes publiés
   (comptes-us.json, comptes-europe.json) et du PER ;
2. les 20 premières, avec une marge (une société déjà dedans reste tant qu'elle est dans les 25 premières ;
   une nouvelle entre si elle est dans les 15 premières) ;
3. des poids décroissants selon le rang, plafonnés à 10 % par société et 30 % par secteur.

Aucun argent, aucun conseil : une liste et des poids, publiés le jour de la révision.

    python3 indice/portefeuille_fundlib.py AAAA-MM-JJ prix.csv     (prix.csv : symbole;per;cap_md_eur)
"""
import csv, json, os, re, sys
from datetime import date, timedelta

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
SORTIE = os.path.join(RACINE, 'portefeuille-fundlib.json')
FERMES = os.path.join(ICI, 'jours-fermes.json')
VERSION_METHODE = 4

TAILLE = 20            # nombre de sociétés
GARDER_JUSQU_A = 25    # une société déjà dedans reste tant qu'elle est dans les 25 premières
ENTRER_DES = 15        # une nouvelle entre si elle est dans les 15 premières
PLAFOND_SOCIETE = 0.10
PLAFOND_SECTEUR = 0.30
CAP_MIN_MD = 2.0       # capitalisation minimale, en milliards d'euros
AGE_MAX_JOURS = 548    # derniers comptes publiés depuis moins de 18 mois
PER_MAX = 100
MOIS_REVISION = (1, 4, 7, 10)
LANCEMENT = '2026-12-11'
EXCLUS = {'Finance', 'Immobilier'}
# version 2 (11/12/2026) : durabilité, et les seuils de « Ma sélection » de l'éditeur (ceux de son rapport qualité et prix)
ROIC_MOYEN_MIN = 0.15      # rentabilité du capital investi : 15 % en moyenne sur 5 ans…
ROIC_ANNEE_MIN = 0.05      # … et jamais sous 5 % une année
VARIATION_MARGE_MAX = 0.6  # écart entre la meilleure et la moins bonne marge sur 5 ans : au plus 60 % de la marge moyenne
MARGE_NETTE_MIN = 0.08     # marge nette du dernier exercice : au moins 8 %
DILUTION_MAX = 0.005       # nombre d'actions : au plus + 0,5 % sur l'année
DETTE_MAX = 1.0            # dettes financières et loyers ÷ fonds propres : au plus 1  # banques, assurances, foncières : rentabilité du capital et dette sans le même sens


# ——— Dates ———

def date_revision(annee, mois):
    """Le premier jour ouvré (lundi à vendredi) du mois."""
    d = date(annee, mois, 1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def est_jour_de_revision(jour):
    return jour.month in MOIS_REVISION and jour == date_revision(jour.year, jour.month)


# ——— Note automatique ———

def _moyenne(valeurs):
    v = [x for x in valeurs if x is not None]
    return sum(v) / len(v) if v else None


def mesures(exercices, colonnes, jour):
    """Les mesures d'une société d'après ses derniers exercices publiés (avant le jour), ou None si elle est hors base :
    comptes trop anciens, moins de 5 ans d'historique, une perte sur 5 ans, bénéfice ou résultat d'exploitation négatif."""
    i = {c: k for k, c in enumerate(colonnes)}
    publies = [e for e in exercices if e[i['fin_exercice']] and date.fromisoformat(e[i['fin_exercice']]) + timedelta(days=90) <= jour]
    if not publies:
        return None
    dernier = publies[-1]
    g = lambda e, c: e[i[c]] if c in i and i[c] < len(e) else None
    if (jour - date.fromisoformat(g(dernier, 'fin_exercice'))).days > AGE_MAX_JOURS:
        return None
    if g(dernier, 'ca_5') is None or g(dernier, 'pertes_5') not in (0, 0.0):
        return None
    net, ebit = g(dernier, 'net_m'), g(dernier, 'ebit_m')
    if not net or net <= 0 or not ebit or ebit <= 0:
        return None
    # version 2 : la durabilité (écarte les sociétés qui ne brillent qu'en haut de cycle)
    if g(dernier, 'pertes_10') not in (0, 0.0, None):  # 10 ans sans perte (sans 10 ans d'historique : les 5 ans suffisent)
        return None
    marge_nette, dilution, dette = g(dernier, 'marge'), g(dernier, 'dilution'), g(dernier, 'dette')
    if marge_nette is None or marge_nette < MARGE_NETTE_MIN:
        return None
    if dilution is not None and dilution > DILUTION_MAX:
        return None
    if dette is None or dette > DETTE_MAX:
        return None
    cinq = publies[-5:]
    roics = [g(e, 'roic') for e in cinq]
    marges = [g(e, 'marge') for e in cinq]
    if len(cinq) < 5 or any(x is None for x in roics + marges):
        return None
    if sum(roics) / 5 < ROIC_MOYEN_MIN or min(roics) < ROIC_ANNEE_MIN:  # une rentabilité régulière
        return None
    moyenne_marge = sum(marges) / 5
    if moyenne_marge <= 0:
        return None
    variation = (max(marges) - min(marges)) / moyenne_marge
    if variation > VARIATION_MARGE_MAX:  # une marge qui varie peu
        return None
    trois = publies[-3:]
    return {
        **traces_avantage(publies, g),
        'stabilite': variation,
        'roic': sum(roics) / 5,
        'marge': marge_nette,
        'marge_fcf': _moyenne([g(e, 'marge_fcf') for e in trois]),
        'dilution': dilution,
        'dette': dette,
        'piotroski': g(dernier, 'piotroski'),
        'croissance': g(dernier, 'ca_5'),
        'net_m': net, 'ebit_m': ebit,
        'dette_fin_m': g(dernier, 'dette_fin_m'), 'treso_m': g(dernier, 'treso_m'),
    }


def traces_avantage(publies, g):
    """Version 3 : les traces chiffrées d'un avantage durable (pas l'avantage lui-même, qui est un jugement).
    - persistance : part des 10 derniers exercices (5 au moins) avec une rentabilité du capital investi d'au moins 15 % ;
    - marge brute (dernier exercice) et sa régularité sur 5 ans : un prix que la société peut fixer ;
    - résistance : la marge nette de l'exercice clos entre avril 2020 et mars 2021, rapportée à la moyenne des deux
      exercices d'avant (une société protégée souffre moins dans une crise) ;
    - conversion : le flux de trésorerie disponible rapporté au bénéfice, en moyenne sur 3 ans (plafonné à 2)."""
    dix = publies[-10:]
    roics = [g(e, 'roic') for e in dix if g(e, 'roic') is not None]
    persistance = sum(1 for r in roics if r >= ROIC_MOYEN_MIN) / len(roics) if len(roics) >= 5 else None
    brutes = [g(e, 'marge_brute') for e in publies[-5:]]
    marge_brute = brutes[-1] if brutes and brutes[-1] is not None and 0 < brutes[-1] <= 1 else None
    regularite_brute = None
    if len(brutes) == 5 and all(x is not None and x > 0 for x in brutes):
        regularite_brute = (max(brutes) - min(brutes)) / (sum(brutes) / 5)
    resistance = None
    for k, e in enumerate(publies):
        fin = g(e, 'fin_exercice') or ''
        if '2020-04-01' <= fin < '2021-04-01' and k >= 2:
            avant = [g(publies[k - 1], 'marge'), g(publies[k - 2], 'marge')]
            m = g(e, 'marge')
            if m is not None and all(x is not None for x in avant) and sum(avant) > 0:
                resistance = m / (sum(avant) / 2)
            break
    conversions = []
    for e in publies[-3:]:
        mf, mn = g(e, 'marge_fcf'), g(e, 'marge')
        if mf is not None and mn and mn > 0:
            conversions.append(min(mf / mn, 2.0))
    conversion = sum(conversions) / len(conversions) if conversions else None
    return {'persistance': persistance, 'marge_brute': marge_brute, 'regularite_brute': regularite_brute,
            'resistance': resistance, 'conversion': conversion}


def rendement(m, per):
    """Rendement du résultat d'exploitation sur la valeur d'entreprise, dans la devise des comptes :
    capitalisation = PER × bénéfice ; valeur d'entreprise = capitalisation + dettes financières − trésorerie.
    Sans dette ni trésorerie connues : l'inverse du PER."""
    if m['dette_fin_m'] is None or m['treso_m'] is None:
        return 1 / per
    ve = per * m['net_m'] + m['dette_fin_m'] - m['treso_m']
    return m['ebit_m'] / ve if ve > 0 else None


def rangs_centiles(valeurs, plus_haut_mieux=True):
    """{clé: valeur} → {clé: centile de 0 à 1} (1 = le meilleur) ; les valeurs absentes n'ont pas de centile."""
    connues = sorted((v, k) for k, v in valeurs.items() if v is not None)
    n = len(connues)
    if n == 0:
        return {}
    # à valeur égale, même centile (la place moyenne des ex aequo)
    places = {}
    for pos, (v, _) in enumerate(connues):
        places.setdefault(v, []).append(pos)
    res = {}
    for v, k in connues:
        pos = sum(places[v]) / len(places[v])
        c = pos / (n - 1) if n > 1 else 1.0
        res[k] = c if plus_haut_mieux else 1 - c
    return res


def noter(societes, prix):
    """societes : {symbole: mesures} ; prix : {symbole: {'per', 'cap_md'}}.
    Renvoie {symbole: {'note', 'qualite', 'prix'}} pour les sociétés notables (au moins 3 mesures de qualité et un prix)."""
    retenues = {s: m for s, m in societes.items()
                if s in prix and prix[s]['per'] and 0 < prix[s]['per'] <= PER_MAX and (prix[s]['cap_md'] or 0) >= CAP_MIN_MD
                and prix[s].get('cours', 1)}  # un cours en euros est nécessaire pour compter les parts
    criteres = [('roic', True), ('marge', True), ('marge_fcf', True), ('dilution', False), ('dette', False), ('piotroski', True), ('croissance', True), ('stabilite', False)]
    avantage = [('persistance', True), ('marge_brute', True), ('regularite_brute', False), ('resistance', True), ('conversion', True)]
    centiles = {c: rangs_centiles({s: m.get(c) for s, m in retenues.items()}, haut) for c, haut in criteres + avantage}
    rend = rangs_centiles({s: rendement(m, prix[s]['per']) for s, m in retenues.items()})
    # prix sur flux de trésorerie disponible = PER × marge nette ÷ marge de flux disponible (moins, c'est mieux)
    pfcf = rangs_centiles({s: prix[s]['per'] * m['marge'] / m['marge_fcf'] if m.get('marge_fcf') and m['marge_fcf'] > 0 and m.get('marge') else None for s, m in retenues.items()}, False)
    prix_c = {s: (rend[s] + pfcf[s]) / 2 if s in pfcf else rend[s] for s in rend}
    notes = {}
    for s in retenues:
        q = [centiles[c][s] for c, _ in criteres if s in centiles[c]]
        a = [centiles[c][s] for c, _ in avantage if s in centiles[c]]
        if len(q) < 5 or s not in prix_c:
            continue
        # la qualité : moitié solidité financière, moitié traces d'avantage durable (si au moins 2 traces se mesurent)
        financiere = sum(q) / len(q)
        trace = sum(a) / len(a) if len(a) >= 2 else None
        qualite = (financiere + trace) / 2 if trace is not None else financiere
        notes[s] = {'note': round((qualite + prix_c[s]) / 2, 4), 'qualite': round(qualite, 4), 'prix': round(prix_c[s], 4),
                    'avantage': round(trace, 4) if trace is not None else None}
    return notes


def classement(notes):
    """Les symboles du meilleur au moins bon (à note égale : ordre alphabétique)."""
    return sorted(notes, key=lambda s: (-notes[s]['note'], s))


# ——— Choix et poids ———

def choisir(ordre, precedents):
    """Les sociétés retenues, dans l'ordre du classement, avec la marge d'entrée et de sortie."""
    rang = {s: k + 1 for k, s in enumerate(ordre)}
    gardees = [s for s in precedents if rang.get(s, 10 ** 9) <= GARDER_JUSQU_A]
    gardees = sorted(gardees, key=lambda s: rang[s])[:TAILLE]
    choisies = list(gardees)
    for seuil in (ENTRER_DES, len(ordre)):  # d'abord les nouvelles bien classées, puis on complète dans l'ordre
        for s in ordre:
            if len(choisies) >= TAILLE:
                break
            if s not in choisies and rang[s] <= seuil:
                choisies.append(s)
    return sorted(choisies, key=lambda s: rang[s])


def choisir_par_secteur(ordre, precedents, secteurs):
    """Version 4 : le plafond de 30 % par secteur tenu par la sélection, pas par les poids. Tant qu'un secteur dépasse 30 %
    avec les poids selon la place, sa société la moins bien classée cède sa place à la suivante de la file (mêmes marges
    d'entrée et de sortie que choisir). Les poids restent ainsi décroissants avec le rang.
    Rend (choisies dans l'ordre du classement, écartées pour le plafond de secteur)."""
    rang = {s: k + 1 for k, s in enumerate(ordre)}
    sect = {s: secteurs.get(s) or f'_seul_{s}' for s in ordre}

    def priorite(s):
        if s in precedents and rang[s] <= GARDER_JUSQU_A:
            return (0, rang[s])
        return (1 if rang[s] <= ENTRER_DES else 2, rang[s])

    file = sorted(ordre, key=priorite)
    choisies = choisir(ordre, precedents)
    ecartees = []
    for _ in range(len(ordre)):
        w = dict(zip(choisies, poids_bruts(len(choisies))))
        totaux = {}
        for s in choisies:
            totaux[sect[s]] = totaux.get(sect[s], 0) + w[s]
        trop = [nom for nom, t in totaux.items() if t > PLAFOND_SECTEUR + 1e-12]
        if not trop:
            break
        nom = max(trop, key=lambda n: (totaux[n], n))
        derniere = max((s for s in choisies if sect[s] == nom), key=lambda s: rang[s])
        ecartees.append(derniere)
        suivante = next((s for s in file if s not in choisies and s not in ecartees), None)
        if suivante is None:
            break  # plus personne : le plafond par les poids (plafonner) prend le relais
        choisies = sorted([s for s in choisies if s != derniere] + [suivante], key=lambda s: rang[s])
    return choisies, sorted(ecartees, key=lambda s: rang[s])


def poids_bruts(n):
    """Poids décroissants selon la place : la 1ʳᵉ pèse environ trois fois la dernière (n − place + n/2)."""
    b = [n - (k + 1) + n / 2 for k in range(n)]
    t = sum(b)
    return [x / t for x in b]


def plafonner(poids, secteurs):
    """Plafonds de 10 % par société et 30 % par secteur ; ce qui dépasse va aux autres, au prorata de leur poids.
    poids : {symbole: poids} (somme 1) ; secteurs : {symbole: secteur ou None (chacun le sien)}."""
    w = dict(poids)
    sect = {s: secteurs.get(s) or f'_seul_{s}' for s in w}
    if len(set(sect.values())) * PLAFOND_SECTEUR < 1 - 1e-9:
        sect = {s: f'_seul_{s}' for s in w}  # trop peu de secteurs : le plafond de secteur ne peut pas tenir
    for _ in range(100):
        bloques, surplus = set(), 0.0
        for s, x in w.items():
            if x > PLAFOND_SOCIETE + 1e-12:
                surplus += x - PLAFOND_SOCIETE
                w[s] = PLAFOND_SOCIETE
                bloques.add(s)
        totaux = {}
        for s, x in w.items():
            totaux[sect[s]] = totaux.get(sect[s], 0) + x
        for nom, t in totaux.items():
            if t > PLAFOND_SECTEUR + 1e-12:
                f = PLAFOND_SECTEUR / t
                for s in w:
                    if sect[s] == nom:
                        surplus += w[s] * (1 - f)
                        w[s] *= f
                        bloques.add(s)
        if surplus < 1e-12:
            break
        # les sociétés d'un secteur plein ou au plafond ne reçoivent rien
        pleins = {nom for nom, t in totaux.items() if t >= PLAFOND_SECTEUR - 1e-12}
        libres = [s for s in w if s not in bloques and sect[s] not in pleins and w[s] < PLAFOND_SOCIETE - 1e-12]
        base = sum(w[s] for s in libres)
        if base <= 0:
            break
        for s in libres:
            w[s] += surplus * w[s] / base
    t = sum(w.values())
    return {s: x / t for s, x in w.items()}


def parts(composition, prix, niveau):
    """Le nombre de parts de chaque société : poids × valeur de l'indice ÷ cours en euros."""
    return {x['symbole']: round(x['poids'] * niveau / prix[x['symbole']]['cours'], 8) for x in composition}


def niveau_du_jour(parts_avant, prix):
    """La valeur de l'indice avec les cours du jour : somme des parts × cours en euros (None si un cours manque)."""
    total = 0.0
    for s, n in parts_avant.items():
        c = prix.get(s, {}).get('cours')
        if not c:
            return None
        total += n * c
    return total


def niveau_de_revision(publie, jour, prix):
    """La valeur de l'indice à une révision : 100 au lancement ; sinon le niveau de ce jour s'il est déjà publié (jamais deux
    valeurs pour un même jour) ; sinon les parts de la révision d'avant aux cours du jour (None si un cours manque)."""
    if not publie['revisions']:
        return 100.0
    deja = dict(publie.get('niveaux', [])).get(jour.isoformat())
    if deja is not None:
        return deja
    return niveau_du_jour({x['symbole']: x['parts'] for x in publie['revisions'][-1]['composition']}, prix)


def exclue(symbole, secteurs, sics):
    """Banques, assurances, foncières : d'après le code d'activité américain (SIC) quand il existe, sinon le secteur."""
    sic = sics.get(symbole)
    if sic:
        return 6000 <= sic <= 6411 or 6500 <= sic <= 6799
    return secteurs.get(symbole) in EXCLUS


def revision(jour, comptes, prix, secteurs, noms, precedents, sics=None):
    """La composition du jour : [{'symbole', 'nom', 'rang', 'poids', 'secteur', 'note', 'qualite', 'prix'}]."""
    sics = sics or {}
    societes = {}
    for colonnes, liste in comptes:
        for s, v in liste.items():
            m = mesures(v['exercices'], colonnes, jour)
            if m and not exclue(s, secteurs, sics):
                societes[s] = m
    notes = noter(societes, prix)
    ordre = classement(notes)
    choisies, _ = choisir_par_secteur(ordre, precedents, {s: secteurs.get(s) for s in ordre})
    w = plafonner(dict(zip(choisies, poids_bruts(len(choisies)))), {s: secteurs.get(s) for s in choisies})
    rang = {s: k + 1 for k, s in enumerate(ordre)}
    return [{'symbole': s, 'nom': noms.get(s, s), 'rang': rang[s], 'poids': round(w[s], 4), 'secteur': secteurs.get(s) or '',
             **notes[s]} for s in choisies], len(notes)


# ——— Lecture des fichiers et publication ———

def lire_prix(chemin):
    prix = {}
    with open(chemin, newline='') as f:
        for ligne in csv.DictReader(f, delimiter=';'):
            try:
                prix[ligne['symbole']] = {'per': float(ligne['per'].replace(',', '.')) if ligne['per'] else None,
                                          'cap_md': float(ligne['cap_md_eur'].replace(',', '.')) if ligne['cap_md_eur'] else None,
                                          'cours': float(ligne['cours_eur'].replace(',', '.')) if ligne.get('cours_eur') else None}
            except (KeyError, ValueError):
                continue
    return prix


def fermetures():
    """Les jours de fermeture des bourses, tels que l'appli les lit : la date de lecture, la fin de la liste, les jours par bourse."""
    f = json.load(open(FERMES))
    return {'lu_le': f['lu_le'], 'jusqu_au': f['jusqu_au'], 'places': {p: x['jours'] for p, x in f['places'].items()}}


def ecrire(publie, chemin=None):
    """Le fichier publié, avec les jours de fermeture du moment ; un niveau par ligne, une bourse par ligne (un ajout se relit
    d'un coup d'œil)."""
    texte = json.dumps({**publie, 'fermetures': fermetures()}, ensure_ascii=False, indent=1)
    texte = re.sub(r'\[\s+("\d{4}-\d{2}-\d{2}"(?:,\s+"\d{4}-\d{2}-\d{2}")*)\s+\]', lambda m: '[' + re.sub(r'\s+', ' ', m[1]) + ']', texte)
    texte = re.sub(r'\[\n\s+("\d{4}-\d{2}-\d{2}"),\n\s+([\d.]+)\n\s+\]', r'[\1, \2]', texte)
    with open(chemin or SORTIE, 'w') as f:
        f.write(texte)


def main():
    jour = date.fromisoformat(sys.argv[1])
    prix = lire_prix(sys.argv[2])
    comptes, noms, secteurs = [], {}, {}
    for nom in ('comptes-us.json', 'comptes-europe.json'):
        c = json.load(open(os.path.join(RACINE, nom)))
        comptes.append((c['colonnes'], c['societes']))
        noms.update({s: v['nom'] for s, v in c['societes'].items()})
    for l in open(os.path.join(ICI, 'secteurs-base.tsv')):
        if '\t' in l:
            s, se = l.rstrip('\n').split('\t', 1)
            secteurs[s] = se
    us = json.load(open(os.path.join(RACINE, 'societes-us.json')))['societes']
    # le secteur de la base de l'appli d'abord (celui que l'utilisateur voit), celui de la liste américaine à défaut
    for s, v in us.items():
        if v.get('secteur') and s not in secteurs:
            secteurs[s] = v['secteur']
    sics = {s: int(v['sic']) for s, v in us.items() if str(v.get('sic', '')).isdigit()}
    noms.update({s: v['nom'] for s, v in us.items()})
    publie = json.load(open(SORTIE)) if os.path.exists(SORTIE) else {'revisions': []}
    if any(r['date'] == jour.isoformat() for r in publie['revisions']):
        print('révision déjà publiée pour ce jour : rien ne change')
        return
    precedents = [x['symbole'] for x in publie['revisions'][-1]['composition']] if publie['revisions'] else []
    # la valeur de l'indice à la révision : 100 au lancement, puis les parts de la révision d'avant aux cours du jour
    niveau = niveau_de_revision(publie, jour, prix)
    if niveau is None:
        sys.exit('un cours manque pour une société de la composition en cours : révision impossible')
    composition, notables = revision(jour, comptes, prix, secteurs, noms, precedents, sics)
    for x in composition:
        x['parts'] = parts([x], prix, niveau)[x['symbole']]
    entrees = [x['symbole'] for x in composition if x['symbole'] not in precedents]
    sorties = [s for s in precedents if s not in {x['symbole'] for x in composition}]
    publie.update({'nom': 'Portefeuille Fundlib', 'version_methode': VERSION_METHODE, 'methode': 'indice/METHODE.md', 'lancement': LANCEMENT})
    publie['revisions'].append({'date': jour.isoformat(), 'niveau': round(niveau, 4), 'societes_notees': notables, 'composition': composition,
                                'entrees': entrees if precedents else [], 'sorties': sorties})
    ecrire(publie)
    print(f'révision du {jour} : {notables} sociétés notées, {len(composition)} retenues, '
          f'{len(entrees) if precedents else 0} entrée(s), {len(sorties)} sortie(s)')


def fixer_parts(jour, chemin_prix):
    """Fixe les parts d'une révision publiée sans elles (composition publiée dans la journée, parts aux cours de clôture)."""
    publie = json.load(open(SORTIE))
    r = next(x for x in publie['revisions'] if x['date'] == jour.isoformat())
    if all(x.get('parts') for x in r['composition']):
        print('parts déjà fixées : rien ne change')
        return
    prix = lire_prix(chemin_prix)
    manquants = [x['symbole'] for x in r['composition'] if not prix.get(x['symbole'], {}).get('cours')]
    if manquants:
        sys.exit(f'cours manquants : {manquants}')
    for x in r['composition']:
        x['parts'] = parts([x], prix, r['niveau'])[x['symbole']]
    r['cours_de_reference'] = f'clôture du {jour.isoformat()}'
    ecrire(publie)
    print(f'parts fixées pour la révision du {jour}')


if __name__ == '__main__':
    if sys.argv[1] == 'parts':
        fixer_parts(date.fromisoformat(sys.argv[2]), sys.argv[3])
    else:
        main()
