"""Fiches d'identité des sociétés cotées aux États-Unis (NYSE, Nasdaq).

Sources :
- Wikidata (données libres, CC0), reliées par le numéro EDGAR (propriété P5531) : une phrase de présentation
  en français, l'année de création, le siège, le nombre de salariés, le site, le secteur ;
- EDGAR, pour les sociétés absentes de Wikidata : la ville et l'État du siège.

Sortie : fiches-us.json. Des faits publics, jamais un avis.

    python3 edgar/construire_fiches_us.py [dossier_cache]
"""
import json, os, sys, time, urllib.parse, urllib.request, urllib.error
from datetime import date

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
CACHE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(RACINE, '.cache')
UA = ' '.join((os.environ.get('EDGAR_UA') or '').split()) or 'Fundlib fundlib-donnees (github.com/carelsebastien-lab/fundlib-donnees)'
BOURSES = {'NYSE', 'Nasdaq'}
PAQUET = 250  # numéros par demande à Wikidata


def lire(url, nom, pause=0.5, donnees=None):
    chemin = os.path.join(CACHE, nom)
    if not os.path.exists(chemin):
        os.makedirs(CACHE, exist_ok=True)
        req = urllib.request.Request(url, data=donnees, headers={'User-Agent': UA, 'Accept': 'application/json'})
        for essai in range(6):
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    contenu = r.read()
                break
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    contenu = b'{}'
                    break
                if e.code in (429, 500, 502, 503, 504) and essai < 5:
                    print(f'{url[:40]}… : pause de {30 * (essai + 1)} s ({e.code})', flush=True)
                    time.sleep(30 * (essai + 1))
                    continue
                raise
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if essai < 5:
                    print(f'coupure réseau ({e}), nouvel essai dans {15 * (essai + 1)} s', flush=True)
                    time.sleep(15 * (essai + 1))
                    continue
                raise
        open(chemin, 'wb').write(contenu)
        time.sleep(pause)
    return json.load(open(chemin))


REQUETE = """
SELECT ?cik (SAMPLE(?d) AS ?desc) (MIN(?c) AS ?creation) (SAMPLE(?s) AS ?siege) (MAX(?e) AS ?salaries)
       (SAMPLE(?w) AS ?site) (GROUP_CONCAT(DISTINCT ?sec; separator="|") AS ?secteurs) WHERE {
  VALUES ?cik { %s }
  ?item wdt:P5531 ?cik .
  OPTIONAL { ?item schema:description ?d FILTER(LANG(?d) = "fr") }
  OPTIONAL { ?item wdt:P571 ?c }
  OPTIONAL { ?item wdt:P159 ?lieu . ?lieu rdfs:label ?s FILTER(LANG(?s) = "fr") }
  OPTIONAL { ?item wdt:P1128 ?e }
  OPTIONAL { ?item wdt:P856 ?w }
  OPTIONAL { ?item wdt:P452 ?secteur . ?secteur rdfs:label ?sec FILTER(LANG(?sec) = "fr") }
} GROUP BY ?cik
"""


def wikidata(ciks):
    res = {}
    for i in range(0, len(ciks), PAQUET):
        paquet = ciks[i:i + PAQUET]
        valeurs = ' '.join(f'"{c:010d}"' for c in paquet)
        corps = urllib.parse.urlencode({'query': REQUETE % valeurs, 'format': 'json'}).encode()
        r = lire('https://query.wikidata.org/sparql', f'wikidata-{paquet[0]}-{len(paquet)}.json', pause=2, donnees=corps)
        for b in r.get('results', {}).get('bindings', []):
            v = {k: x['value'] for k, x in b.items()}
            res[int(v['cik'])] = v
        print(f'Wikidata : {min(i + PAQUET, len(ciks))} numéros sur {len(ciks)}', flush=True)
    return res


def site_court(url):
    """« https://www.apple.com/fr/ » → « apple.com » : le nom de domaine suffit."""
    try:
        h = urllib.parse.urlparse(url).hostname or ''
    except ValueError:
        return ''
    return h[4:] if h.startswith('www.') else h


def main():
    bourse = lire('https://www.sec.gov/files/company_tickers_exchange.json', 'company_tickers_exchange.json')
    societes, autres = {}, {}
    for cik, nom, symbole, place in bourse['data']:
        if place not in BOURSES:
            continue
        if cik not in societes:
            societes[cik] = symbole
        elif symbole != societes[cik]:
            autres.setdefault(cik, []).append(symbole)  # autre catégorie d'actions (GOOG pour GOOGL…)
    wd = wikidata(sorted(societes))
    sortie = {}
    sans = 0
    for cik, symbole in societes.items():
        f = {}
        v = wd.get(cik, {})
        if v.get('desc'):
            f['presentation'] = v['desc']
        if v.get('creation', '')[:4].isdigit() and not v['creation'].startswith('-'):
            f['creation'] = int(v['creation'][:4])
        if v.get('siege'):
            f['siege'] = v['siege']
        try:
            if v.get('salaries') and float(v['salaries']) > 0:
                f['salaries'] = int(float(v['salaries']))
        except ValueError:
            pass
        if v.get('site') and site_court(v['site']):
            f['site'] = site_court(v['site'])
        secteurs = [s for s in v.get('secteurs', '').split('|') if s][:2]
        if secteurs:
            f['secteurs'] = secteurs
        if 'siege' not in f:
            # le siège déclaré à EDGAR (ville, État), pour les sociétés que Wikidata ne place pas
            s = lire(f'https://data.sec.gov/submissions/CIK{cik:010d}.json', f'submissions-{cik}.json')
            adr = (s.get('addresses') or {}).get('business') or {}
            ville, etat = (adr.get('city') or '').title(), adr.get('stateOrCountry') or ''
            if ville:
                f['siege'] = f'{ville} ({etat})' if etat else ville
        if f:
            f['source'] = 'Wikidata' if v else 'EDGAR'
            if cik in autres:
                f['autres'] = autres[cik]
            sortie[symbole] = f
        else:
            sans += 1
    resultat = {
        'source': 'Wikidata (CC0) et SEC EDGAR',
        'prepare_le': date.today().isoformat(),
        'societes': dict(sorted(sortie.items())),
    }
    chemin = os.path.join(RACINE, 'fiches-us.json')
    with open(chemin, 'w') as f:
        json.dump(resultat, f, ensure_ascii=False, separators=(',', ':'))
    avec_wd = sum(1 for x in sortie.values() if x['source'] == 'Wikidata')
    print(f'{len(sortie)} fiches ({avec_wd} par Wikidata), {sans} sans rien, {os.path.getsize(chemin) / 1e6:.1f} Mo')


if __name__ == '__main__':
    main()
