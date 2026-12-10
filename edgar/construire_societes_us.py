"""La liste des sociétés américaines qui ont des comptes dans comptes-us.json, pour agrandir la base de l'appli :
symbole (forme de l'appli : BRK.B), nom, bourse, code de cours Google, secteur (d'après le code d'activité SIC déclaré
à EDGAR, rangé dans les onze secteurs de l'appli).

Sortie : societes-us.json. À lancer après construire_comptes_us.py.

    python3 edgar/construire_societes_us.py [dossier_cache]
"""
import json, os, re, sys, time, urllib.request, urllib.error

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
CACHE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(RACINE, '.cache')
UA = ' '.join((os.environ.get('EDGAR_UA') or '').split()) or 'Fundlib fundlib-donnees (github.com/carelsebastien-lab/fundlib-donnees)'


def lire(url, nom):
    chemin = os.path.join(CACHE, nom)
    if not os.path.exists(chemin):
        os.makedirs(CACHE, exist_ok=True)
        req = urllib.request.Request(url, headers={'User-Agent': UA})
        contenu = b'{}'
        for essai in range(6):
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    contenu = r.read()
                break
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    break
                if e.code in (429, 503) and essai < 5:
                    time.sleep(30 * (essai + 1))
                    continue
                raise
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                if essai < 5:
                    time.sleep(15 * (essai + 1))
                    continue
                raise
        open(chemin, 'wb').write(contenu)
        time.sleep(0.5)
    return json.load(open(chemin))


# les autres titres d'une même société qui ne sont pas des actions : bons de souscription (W, WS, WT), unités (U),
# droits (R, RT), actions de préférence et obligations cotées (-PA…, P, O, N, L, M, Z après le symbole)
_NON_ACTION_TIRET = re.compile(r'-(P[A-Z]*|W[A-Z]*|U|R[A-Z]*)$')
_NON_ACTION_SUFFIXE = re.compile(r'^(W|WW|WS|U|R|RT|P[A-Z]?|[ONLMZ][A-Z]?|B)$')


def est_action(principal, autre):
    """Vrai si `autre` est une autre catégorie d'actions de la même société (BRK-A, GOOG, FOX, LBTYK), faux pour un bon
    de souscription, une action de préférence, une obligation cotée ou un titre sans lien de symbole."""
    if _NON_ACTION_TIRET.search(autre):
        return False
    if autre.startswith(principal) and len(autre) > len(principal):  # GEF-B, BIO-B, CENTA, MKC-V
        return bool(re.fullmatch(r'-[A-Z]|[ABK]', autre[len(principal):]))
    if principal.startswith(autre):  # GOOG pour GOOGL, FOX pour FOXA, UA pour UAA, BH pour BH-A
        return len(principal) - len(autre) <= 2
    # même racine, seule la lettre de catégorie change (BF-B / BF-A, BELFA / BELFB, BATRA / BATRK)
    return len(autre) == len(principal) and autre[:-1] == principal[:-1] and autre[-1] in 'ABCK' and principal[-1] in 'ABCK'


_PETITS = {'OF', 'AND', 'THE', 'FOR', 'IN', 'ON', 'AT', 'BY', 'TO', 'DE', 'DU', 'LA', 'LE', 'ET', 'DES', 'DEL'}
_SIGLES = {'LLC', 'LP', 'LLP', 'PLC', 'NV', 'SA', 'AG', 'SE', 'AB', 'ASA', 'ADR', 'ADS', 'ETF', 'REIT', 'USA', 'US', 'UK',
           'II', 'III', 'IV', 'VI', 'VII', 'VIII', 'IX', 'XI', 'BDC', 'SPAC', 'FSB', 'NY', 'NA'}
# mots courts qui ne sont pas des sigles
_MOTS = {'INC', 'CO', 'LTD', 'GRP', 'NEW', 'ONE', 'TWO', 'ALL', 'AIR', 'OIL', 'GAS', 'SEA', 'SKY', 'SUN', 'BIO', 'NET',
         'WEB', 'ART', 'CAR', 'BOX', 'BAY', 'BIG', 'TOP', 'RED', 'LAB', 'MED', 'PAY', 'FUN', 'GO', 'MY', 'OUR', 'OLD',
         'KEY', 'ARC', 'ACE', 'SOL', 'TEN', 'FIT', 'HUB', 'JOY', 'LIFE', 'CAP', 'FIN', 'TEL', 'TECH', 'ENERGY', 'BANK',
         'BAN', 'CORP', 'HOME', 'AUTO', 'FOOD', 'GOLD', 'IRON', 'ROCK', 'STAR', 'TRUE', 'WIDE', 'MAX', 'PRO', 'DIGITAL',
         'EYE', 'SOFT', 'POWER', 'WIND', 'PET', 'TOY', 'TOYS', 'ICE', 'FIRE', 'AQUA', 'HAN', 'GEN', 'ERA', 'AGE', 'WAY',
         'MAN', 'MEN', 'NOW', 'SIX', 'TWIN', 'ZOOM', 'WAVE', 'NOVA', 'OPEN', 'BEAR', 'BULL', 'CITY', 'BIOTECH', 'INTL',
         'HLDGS', 'HOLDINGS', 'COM', 'DOT', 'GROUP', 'TRUST', 'FUND', 'CORPORATION', 'COMPANY', 'LIMITED', 'INCORPORATED', 'BANCORP'}
_VOYELLE = re.compile(r'[AEIOUY]')


def nom_lisible(nom, symbole=''):
    """Un nom en capitales (forme EDGAR « 3D SYSTEMS CORP /DE/ ») écrit comme un nom de société : « 3D Systems Corp ».
    Un nom qui a déjà des minuscules garde son écriture ; l'État américain en fin de nom (/DE/, /NEW/) est retiré."""
    nom = ' '.join(nom.split())
    for _ in range(2):
        nom = re.sub(r'\s*[/\\](NEW|[A-Z]{2,3})[/\\]?\s*$', '', nom).strip()
    if not nom or re.search('[a-z]', nom):
        return nom
    sym = re.split(r'[.-]', symbole)[0]
    mots = []
    for i, m in enumerate(nom.split(' ')):
        lettres = re.sub(r'[^A-Z]', '', m)
        if not lettres or '&' in m:
            mots.append(m)
        elif re.match(r'^\d', m):  # 1ST → 1st ; 3D, 8X8 restent
            mots.append(re.sub(r'(\d)(ST|ND|RD|TH)\b', lambda x: x.group(1) + x.group(2).lower(), m))
        elif lettres in _SIGLES or (lettres == sym and (len(lettres) <= 3 or not _VOYELLE.search(lettres))):
            mots.append(m)
        elif i > 0 and lettres in _PETITS:
            mots.append(m.lower())
        elif lettres not in _MOTS and (len(lettres) <= 3 or (len(lettres) == 4 and not _VOYELLE.search(lettres))):
            mots.append(m)  # un sigle : IBM, AMC, CVS
        else:  # PHARMACEUTICALS → Pharmaceuticals ; O'REILLY → O'Reilly ; COCA-COLA → Coca-Cola
            mots.append(re.sub(r"[A-Z]+", lambda x: x.group(0)[0] + x.group(0)[1:].lower(), m).replace("'S", "'s"))
    return ' '.join(mots)


def secteur(sic):
    """Le code d'activité SIC (4 chiffres) rangé dans un des onze secteurs de l'appli ; None si inclassable."""
    try:
        s = int(sic)
    except (TypeError, ValueError):
        return None
    g, g3 = s // 100, s // 10
    # cas particuliers d'abord (3 ou 4 chiffres)
    if g3 in (283, 384, 385) or g == 80 or s == 5122:
        return 'Santé'
    if g3 == 284 or g == 54 or s == 5912 or g3 == 514:
        return 'Consommation de base'
    if g3 in (357, 366, 367, 369, 381, 382) or g3 == 737:
        return 'Technologie'
    if g3 == 363 or g3 == 371 or s == 3751:
        return 'Consommation discrétionnaire'
    if s == 6798 or g == 65:
        return 'Immobilier'
    if g3 in (781, 782, 783, 484, 483, 481, 482, 489) or g == 27:
        return 'Communication'
    if g == 46 or g == 29 or g in (12, 13):
        return 'Énergie / Ressources naturelles'
    # par grand groupe (2 chiffres)
    if 1 <= g <= 2 or g == 9 or g in (20, 21):
        return 'Consommation de base'
    if g in (8, 10, 14, 24, 26, 28, 30, 32, 33):
        return 'Matériaux'
    if g in (15, 16, 17, 34, 35, 37, 40, 41, 42, 44, 45, 47, 50, 51, 73, 87, 38):
        return 'Industrie / Services'
    if g in (22, 23, 25, 31, 39, 52, 53, 55, 56, 57, 58, 59, 70, 72, 75, 79, 82, 83):
        return 'Consommation discrétionnaire'
    if g == 36:
        return 'Technologie'
    if g == 48:
        return 'Communication'
    if g == 49:
        return 'Services publics'
    if 60 <= g <= 67:
        return 'Finance'
    return None


def main():
    comptes = json.load(open(os.path.join(RACINE, 'comptes-us.json')))['societes']
    bourse = lire('https://www.sec.gov/files/company_tickers_exchange.json', 'company_tickers_exchange.json')
    place = {}
    for cik, nom, symbole, ex in bourse['data']:
        place.setdefault(symbole, ex)
    sortie, sans_secteur, retires = {}, 0, 0
    # la place exacte quand « NYSE » ne suffit pas à GOOGLEFINANCE (NYSE American, NYSE Arca), relevée à l'essai
    corriges = dict(l.rstrip('\n').split('\t')[:2] for l in open(os.path.join(ICI, 'codes-google-corriges.tsv')) if l.strip() and not l.startswith('#'))
    for symbole_sec, c in comptes.items():
        cik = c['cik']
        s = lire(f'https://data.sec.gov/submissions/CIK{cik:010d}.json', f'submissions-{cik}.json')
        se = secteur(s.get('sic'))
        if se is None:
            sans_secteur += 1
        ex = place.get(symbole_sec)
        # les autres catégories d'actions (BRK-A, GOOG) ; pas les bons de souscription ni les actions de préférence,
        # qui faisaient paraître une même société jusqu'à dix fois dans la base
        autres = [a for a in c.get('autres', []) if est_action(symbole_sec, a)]
        retires += len(c.get('autres', [])) - len(autres)
        for sym in [symbole_sec] + autres:
            app = sym.replace('-', '.')  # BRK-B à EDGAR, BRK.B dans l'appli
            sortie[app] = {
                'nom': nom_lisible(c['nom'], symbole_sec),
                'bourse': ex,
                'code': corriges.get(app) or f"{'NASDAQ' if ex == 'Nasdaq' else 'NYSE'}:{app}",
                'secteur': se,
                'sic': s.get('sic') or None,
            }
    resultat = {
        'source': 'SEC EDGAR (liste des sociétés cotées, code d’activité SIC)',
        'prepare_le': comptes and json.load(open(os.path.join(RACINE, 'comptes-us.json')))['prepare_le'],
        'societes': dict(sorted(sortie.items())),
    }
    chemin = os.path.join(RACINE, 'societes-us.json')
    with open(chemin, 'w') as f:
        json.dump(resultat, f, ensure_ascii=False, separators=(',', ':'))
    print(f'{len(sortie)} sociétés ({sans_secteur} sans secteur, {retires} titres qui ne sont pas des actions écartés), {os.path.getsize(chemin) / 1e6:.2f} Mo', flush=True)


if __name__ == '__main__':
    main()
