"""La liste des sociétés américaines qui ont des comptes dans comptes-us.json, pour agrandir la base de l'appli :
symbole (forme de l'appli : BRK.B), nom, bourse, code de cours Google, secteur (d'après le code d'activité SIC déclaré
à EDGAR, rangé dans les onze secteurs de l'appli).

Sortie : societes-us.json. À lancer après construire_comptes_us.py.

    python3 edgar/construire_societes_us.py [dossier_cache]
"""
import json, os, sys, time, urllib.request, urllib.error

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
    sortie, sans_secteur = {}, 0
    for symbole_sec, c in comptes.items():
        cik = c['cik']
        s = lire(f'https://data.sec.gov/submissions/CIK{cik:010d}.json', f'submissions-{cik}.json')
        se = secteur(s.get('sic'))
        if se is None:
            sans_secteur += 1
        ex = place.get(symbole_sec)
        for sym in [symbole_sec] + c.get('autres', []):
            app = sym.replace('-', '.')  # BRK-B à EDGAR, BRK.B dans l'appli
            sortie[app] = {
                'nom': c['nom'],
                'bourse': ex,
                'code': f"{'NASDAQ' if ex == 'Nasdaq' else 'NYSE'}:{app}",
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
    print(f'{len(sortie)} sociétés ({sans_secteur} sans secteur), {os.path.getsize(chemin) / 1e6:.2f} Mo', flush=True)


if __name__ == '__main__':
    main()
