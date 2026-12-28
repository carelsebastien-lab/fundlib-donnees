"""La composition et l'histoire des indices que suivent les ETF (28/12/2026) → indices-etf.json.

Un ETF européen ne publie pas ses titres dans un format libre. Mais un fonds américain qui suit le même indice dépose les siens chez le régulateur, chaque trimestre
(N-PORT) : nom, code ISIN, poids, pays. Le même dépôt donne son rendement de chaque mois, dividendes compris ; son rapport annuel ou semestriel (N-CSR), ses secteurs.
La table indices.tsv dit quel fonds suit quel indice. Deux ETF du même indice ont la même exposition : une composition lue une fois sert à tous.

Ce sont des constats sur un indice, datés : ni un conseil, ni la liste de ce qu'un ETF européen détient (un ETF « swap » ne détient pas ces titres).

    EDGAR_UA="Nom courriel" python3 etf/construire_indices.py
"""
import csv, io, json, os, re, sys, zipfile
from datetime import date

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
from lire_fonds import SECTEURS, depots, lire_nport, lire_rapport, mois_avant, rapport_xbrl, telecharger  # noqa: E402
from noms import nom_societe  # noqa: E402

RACINE = os.path.dirname(ICI)
SORTIE = os.path.join(RACINE, 'indices-etf.json')
# le taux de fin de mois : celui avec lequel ces fonds comptent leurs titres en euros, relevé à 16 h à Londres comme celui des indices ; la BCE relève le sien à 14 h 15
# (jusqu'à un point d'écart sur une année : 31/12/2021, 1,1326 contre 1,1372). Leurs trimestres se suivent d'un mois : à eux trois, ils couvrent toute l'année.
TAUX_DES_FONDS = ('monde-emergents', 'eurostoxx50', 'monde')
BCE = 'https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip'
VISIBLES = 150  # les titres sans symbole au-delà de ce rang ne servent ni à la liste montrée ni au calcul : seul leur nombre est gardé


def lire_table(chemin):
    with open(chemin, encoding='utf-8', newline='') as f:
        return list(csv.DictReader((l for l in f if not l.startswith('#')), delimiter='\t'))


def taux_du_dollar(octets):
    """{(année, mois): dollars pour un euro, dernier taux publié du mois}."""
    z = zipfile.ZipFile(io.BytesIO(octets))
    r = list(csv.reader(io.TextIOWrapper(z.open(z.namelist()[0]), encoding='utf-8')))
    k, res = r[0].index('USD'), {}
    for x in sorted((x for x in r[1:] if x[k] not in ('', 'N/A')), key=lambda x: x[0]):
        res[(int(x[0][:4]), int(x[0][5:7]))] = float(x[k])
    return res


def en_euros(rendements, dollar):
    """Un rendement mensuel en dollars, vu en euros. Un mois sans taux publié s'arrête là : rien n'est deviné."""
    res = {}
    for (a, m), r in rendements.items():
        avant, fin = dollar.get(mois_avant(a, m, 1)), dollar.get((a, m))
        if avant and fin:
            res[(a, m)] = (1 + r) * avant / fin - 1
    return res


def suite(rendements):
    """Les derniers mois qui se suivent sans trou : (« AAAA-MM » du premier, [valeurs])."""
    if not rendements:
        return '', []
    a, m = max(rendements)
    valeurs = []
    while (a, m) in rendements:
        valeurs.append(round(rendements[(a, m)], 5))
        debut = f'{a}-{m:02d}'
        a, m = mois_avant(a, m, 1)
    return debut, valeurs[::-1]


def parts(d, minimum=0.0005):
    """[[nom, part]] de la plus grande à la plus petite, ramenées à 1, « Autres » à la fin."""
    total = sum(d.values())
    autres = d.get('Autres', 0) + sum(v for k, v in d.items() if k != 'Autres' and v / total < minimum)
    l = [[k, round(v / total, 4)] for k, v in sorted(d.items(), key=lambda x: -x[1]) if k != 'Autres' and v / total >= minimum]
    return l + ([['Autres', round(autres / total, 4)]] if autres / total >= minimum else [])


def lire_indice(ligne):
    """Tout ce que les dépôts disent d'un indice ; les rendements y sont encore en dollars."""
    listes = [y for d, u in depots(ligne['serie'], 'NPORT-P') if (y := lire_nport(telecharger(u + '/primary_doc.xml').decode('utf-8', 'replace'), ligne['classe']))]
    if not listes:
        raise ValueError(f"{ligne['cle']} : aucun dépôt lu")
    derniere = max(listes, key=lambda y: y['date'])
    if mots(ligne['fonds']) - mots(derniere['fonds']):
        raise ValueError(f"{ligne['cle']} : la série {ligne['serie']} est maintenant « {derniere['fonds']} »")
    rendements = {}
    for y in sorted(listes, key=lambda y: y['date']):
        mois = sorted(y['rendements'])
        rendements.update(zip(mois, [y['rendements'][m] for m in (mois[::-1] if ligne['rendement'] == 'inverse' else mois)]))
    rapport = None
    if 'rapport' in (ligne['secteurs'], ligne['pays']):
        for d, u in depots(ligne['serie'], 'N-CSR')[:3]:
            x = rapport_xbrl(u)
            rapport = lire_rapport(telecharger(x), ligne['classe']) if x else None
            if rapport and rapport['secteurs']:
                break
    euro = {(int(y['date'][:4]), int(y['date'][5:7])): y['euro'] for y in listes if y['euro']}
    return {'liste': derniere, 'rendements': rendements if ligne['rendement'] != '0' else {}, 'rapport': rapport, 'euro': euro}


def est_isin(x):
    return re.fullmatch(r'[A-Z]{2}[A-Z0-9]{9}\d', x) is not None


def mots(nom):
    return {m for m in nom.lower().replace('(r)', '').replace('state street', '').split() if m not in ('etf', 'core')}


# combien de signes du code ISIN disent l'émetteur : SoftBank Group et SoftBank Corp., SK et une autre SK ne sont pas la même société ; Samsung et son action de préférence, si
EMETTEUR = {'US': 8, 'CA': 8, 'PR': 8, 'KR': 8, 'JP': 12, 'BR': 6, 'IN': 7}


def noms_distincts(par):
    """par : {isin: (nom, symboles, poids)}. {isin: nom} où deux sociétés ne portent jamais le même nom : l'appli réunit par le nom les catégories d'actions d'une
    même société (Alphabet A et C), et réunissait aussi trois banques « First Bancorp », ou l'Orion finlandaise et deux Orion américaines.
    La même société : le même émetteur dans le code ISIN là où il s'y lit (`EMETTEUR`), un symbole commun, ou le même nom dans le même autre pays."""
    groupes = {}
    for i, (nom, *_) in par.items():
        groupes.setdefault(re.sub(r'[^a-z0-9]+', '', nom.lower()), []).append(i)
    res = {i: x[0] for i, x in par.items()}
    for isins in groupes.values():
        if len(isins) < 2:
            continue
        chef = {i: i for i in isins}

        def tete(i):
            while chef[i] != i:
                i = chef[i]
            return i
        for k, a in enumerate(isins):
            for b in isins[k + 1:]:
                emetteur = lambda i: i[:EMETTEUR.get(i[:2], 2)]
                if emetteur(a) == emetteur(b) or set(filter(None, par[a][1].split('|'))) & set(par[b][1].split('|')):
                    chef[tete(b)] = tete(a)
        societes = {}
        for i in isins:
            societes.setdefault(tete(i), []).append(i)
        premiere = max(societes, key=lambda t: max(par[i][2] for i in societes[t]))
        for t, siens in societes.items():
            signe = next((s.split('|')[0].split('.')[0] for i in siens if (s := par[i][1])), siens[0][:2])
            signe = siens[0][:2] if signe.lower() == par[siens[0]][0].lower() else signe  # « EQT (SE) », pas « EQT (EQT) »
            for i in siens:
                res[i] = par[premiere][0] if t == premiere else f'{par[i][0]} ({signe})'
    return res


def composer(lus, table, symboles, secteur_de):
    """Le fichier de l'appli. lus : {cle: lire_indice()} ; symboles : {isin: (symboles, nom)} ; secteur_de : {symbole: secteur}."""
    noms, titres, rang, indices, entiers = {}, [], {}, {}, {}
    # le même titre a un nom par déposant : celui de la table, sinon celui qui n'est pas tout en capitales
    for y in lus.values():
        for t in y['liste']['titres']:
            brut = t['nom'] or t['titre']
            if t['isin'] not in noms or (noms[t['isin']].isupper() and not brut.isupper()):
                noms[t['isin']] = brut
    poids_max = {}
    for y in lus.values():
        for t in y['liste']['titres']:
            poids_max[t['isin'] or t['nom']] = max(poids_max.get(t['isin'] or t['nom'], 0), t['poids'])
    distincts = noms_distincts({i: (symboles.get(i, ('', ''))[1] or nom_societe(noms.get(i, i) if est_isin(i) else i), symboles.get(i, ('', ''))[0], p) for i, p in poids_max.items()})
    for ligne in table:
        y = lus[ligne['cle']]
        par, pays, secteurs = {}, {}, {}
        for t in y['liste']['titres']:
            if t['poids'] > 0:
                x = par.setdefault(t['isin'] or t['nom'], [t, 0])
                x[1] += t['poids']
        total = sum(x[1] for x in par.values())
        tri = sorted(par.values(), key=lambda x: -x[1])
        lignes, societes = [], set()
        entiers[ligne['cle']] = entier = {}
        for i, (t, poids) in enumerate(tri):
            s, nom = symboles.get(t['isin'], ('', ''))[0], distincts[t['isin'] or t['nom']]
            societes.add(nom.lower())
            entier[nom] = entier.get(nom, 0) + poids / total
            pays[t['pays'] or 'Autres'] = pays.get(t['pays'] or 'Autres', 0) + poids
            if ligne['secteurs'] == 'titres':
                q = next((secteur_de[k] for k in s.split('|') if secteur_de.get(k)), 'Autres')
                secteurs[q] = secteurs.get(q, 0) + poids
            if not s and i >= VISIBLES:
                continue
            cle = t['isin'] or nom
            if cle not in rang:
                rang[cle] = len(titres)
                titres.append([nom, s, t['pays']])
            lignes += [rang[cle], round(poids / total * 1e6)]
        r = y['rapport']
        # le pays du dépôt est celui de l'immatriculation (les îles Caïmans pour Tencent) : la répartition que publie le fonds vaut mieux
        if ligne['pays'] == 'rapport':
            pays = {**r['pays'], 'Autres': max(0, 1 - sum(r['pays'].values()))}
        elif ligne['pays'] != 'siege':
            pays = {ligne['pays']: 1}
        debut, valeurs = suite(y['rendements'])
        indices[ligne['cle']] = {
            'nom': ligne['nom'], 'fonds': ligne['fonds'], 'date': y['liste']['date'], 'nombre': len(societes),
            'secteurs': parts(r['secteurs'] if r else secteurs), 'secteurs_le': r['date'] if r else y['liste']['date'], 'pays': parts(pays), 'pays_du_siege': int(ligne['pays'] == 'siege'),
            'rendements_depuis': debut, 'rendements': valeurs, 'lignes': lignes}
    return {'source': "Dépôts N-PORT et N-CSR chez le régulateur américain (SEC, EDGAR) des fonds qui suivent ces indices ; taux de change de fin de mois de ces mêmes fonds, à défaut celui de la BCE",
            'prepare_le': date.today().isoformat(), 'titres': titres, 'indices': indices, 'communs': communs(entiers, titres, indices)}


def communs(entiers, titres, indices, montrees=8):
    """Ce que deux indices ont en commun, calculé sur leurs listes ENTIÈRES (celles du fichier sont coupées : l'Inde n'y serait qu'à 47 % dans les pays émergents).
    {'a|b' : [la somme des plus petits poids, la part de a dans des sociétés de b, celle de b dans des sociétés de a (en millionièmes), le nombre de sociétés communes,
    les rangs dans « titres » des plus grosses]} ; deux indices sans rien en commun n'y sont pas."""
    publies = {k: {titres[i][0] for i in x['lignes'][::2]} for k, x in indices.items()}
    rang = {}
    for i, t in enumerate(titres):
        rang.setdefault(t[0], i)
    res, cles = {}, sorted(entiers)
    for i, a in enumerate(cles):
        for b in cles[i + 1:]:
            A, B = entiers[a], entiers[b]
            deux = [n for n in A if n in B]
            if not deux:
                continue
            gros = sorted((n for n in deux if n in publies[a] and n in publies[b]), key=lambda n: (-A[n] - B[n], n))[:montrees]
            res[f'{a}|{b}'] = [round(1e6 * sum(min(A[n], B[n]) for n in deux)), round(1e6 * sum(A[n] for n in deux)), round(1e6 * sum(B[n] for n in deux)), len(deux), [rang[n] for n in gros]]
    return res


def accord(a, b):
    """La corrélation de deux suites de rendements mensuels sur leurs mois communs (de la fin vers le début ; les deux finissent à quelques mois près)."""
    par = []
    for x in (a, b):
        an, m = map(int, x['rendements_depuis'].split('-'))
        par.append({an * 12 + m + i: r for i, r in enumerate(x['rendements'])})
    mois = sorted(set(par[0]) & set(par[1]))
    u, v = [par[0][k] for k in mois], [par[1][k] for k in mois]
    mu, mv = sum(u) / len(u), sum(v) / len(v)
    return sum((x - mu) * (y - mv) for x, y in zip(u, v)) / (sum((x - mu) ** 2 for x in u) * sum((y - mv) ** 2 for y in v)) ** 0.5


# des mois déposés dans le désordre ne se voient pas dans la somme : un indice bouge avec son voisin, mois après mois
VOISINS = {'dax': ('eurostoxx50', 0.85), 'zone-euro': ('eurostoxx50', 0.95), 'sp500': ('monde', 0.95), 'nasdaq100': ('sp500', 0.8), 'monde-emergents': ('monde', 0.95), 'emergents': ('monde-emergents', 0.4), 'emergents-imi': ('emergents', 0.97),
           'japon': ('monde', 0.4), 'russell2000': ('sp500-egal', 0.75), 'sp500-egal': ('sp500', 0.75), 'pacifique': ('monde', 0.5), 'chine': ('emergents', 0.4), 'inde': ('emergents', 0.2)}


CONTENUS = [('inde', 'emergents'), ('chine', 'emergents'), ('emergents', 'emergents-imi'), ('emergents', 'monde-emergents'), ('japon', 'monde'), ('monde', 'monde-emergents'), ('dax', 'zone-euro'),
            ('zone-euro', 'europe'), ('europe', 'monde'), ('sp500-egal', 'sp500')]


def controler(f, avant=None):
    """Les raisons de ne pas publier ; vide si tout va bien."""
    pb = []
    for cle, x in f['indices'].items():
        poids = x['lignes'][1::2]
        if not 0.5e6 < sum(poids) <= 1.0005e6 or max(poids) > 0.25e6:
            pb.append(f'{cle} : la somme des poids ({sum(poids)}) ou le plus grand ({max(poids)}) est impossible')
        for quoi in ('secteurs', 'pays'):
            if abs(sum(p for _, p in x[quoi]) - 1) > 0.006:
                pb.append(f'{cle} : {quoi}, somme {sum(p for _, p in x[quoi]):.3f}')
        if sum(p for n, p in x['secteurs'] if n == 'Autres') > 0.05:
            pb.append(f'{cle} : trop de secteurs non lus')
        if x['pays'][0][0] == 'Autres' or sum(p for n, p in x['pays'] if n == 'Autres') > 0.15:
            pb.append(f'{cle} : trop de pays non lus')
        if any(not -0.35 < r < 0.35 for r in x['rendements']):
            pb.append(f'{cle} : un rendement mensuel hors de toute mesure')
        if (date.today() - date.fromisoformat(x['date'])).days > 200:
            pb.append(f"{cle} : liste du {x['date']}, trop ancienne")
        y = (avant or {}).get('indices', {}).get(cle)
        if y and (x['date'] < y['date'] or abs(x['nombre'] / y['nombre'] - 1) > 0.15 or len(x['rendements']) < len(y['rendements'])):
            pb.append(f"{cle} : {y['nombre']} sociétés au {y['date']}, puis {x['nombre']} au {x['date']} ; {len(y['rendements'])} mois, puis {len(x['rendements'])}")
    for k, (c, ab, ba, n, gros) in f.get('communs', {}).items():
        if not 0 < c <= min(ab, ba) + 5 or max(ab, ba) > 1_000_010 or n < 1 or not gros:
            pb.append(f'{k} : ce que ces deux indices ont en commun est impossible')
    # un indice contenu dans un autre l'est presque en entier : sinon des noms ne se retrouvent plus d'une liste à l'autre
    for petit, grand in CONTENUS:
        if petit in f['indices'] and grand in f['indices'] and 'communs' in f:
            a, b = sorted((petit, grand))
            x = f['communs'].get(f'{a}|{b}')
            if not x or x[1 if petit == a else 2] < 950_000:
                pb.append(f'{petit} : {x and x[1 if petit == a else 2]} millionièmes seulement dans {grand}, qui le contient')
    for cle, (voisin, seuil) in VOISINS.items():
        if all(f['indices'].get(k, {}).get('rendements') for k in (cle, voisin)) and (c := accord(f['indices'][cle], f['indices'][voisin])) < seuil:
            pb.append(f'{cle} : ses mois ne suivent pas ceux de {voisin} ({c:.2f}) : déposés dans un autre ordre ?')
    for cle in (avant or {}).get('indices', {}):
        if cle not in f['indices']:
            pb.append(f'{cle} : disparu')
    return pb


def lire_symboles(chemin):
    if not os.path.exists(chemin):
        return {}
    return {r['isin']: (r['symboles'], r['nom']) for r in lire_table(chemin)}


def secteurs_connus():
    """{symbole: secteur} de la base de l'appli."""
    return {r['symbole']: r['secteur'] for r in lire_table(os.path.join(ICI, 'secteurs.tsv'))}


def main():
    table = lire_table(os.path.join(ICI, 'indices.tsv'))
    dollar = taux_du_dollar(telecharger(BCE, garder=False))
    lus = {}
    for ligne in table:
        lus[ligne['cle']] = y = lire_indice(ligne)
        print(ligne['cle'], y['liste']['date'], len(y['liste']['titres']), 'titres,', len(y['rendements']), 'mois', flush=True)
    for cle in TAUX_DES_FONDS:
        dollar.update({k: t for k, t in lus[cle]['euro'].items() if abs(t / dollar.get(k, t) - 1) < 0.02})
    for y in lus.values():
        y['rendements'] = en_euros(y['rendements'], dollar)
    f = composer(lus, table, lire_symboles(os.path.join(ICI, 'titres.tsv')), secteurs_connus())
    avant = None
    if os.path.exists(SORTIE):
        with open(SORTIE, encoding='utf-8') as g:
            avant = json.load(g)
    pb = controler(f, avant)
    if pb and os.environ.get('FORCER') != '1':
        sys.exit('Rien n\'est publié :\n- ' + '\n- '.join(pb))
    with open(SORTIE, 'w', encoding='utf-8') as g:
        json.dump(f, g, ensure_ascii=False, separators=(',', ':'))
    print(len(f['indices']), 'indices,', len(f['titres']), 'titres,', os.path.getsize(SORTIE), 'octets')


if __name__ == '__main__':
    main()
