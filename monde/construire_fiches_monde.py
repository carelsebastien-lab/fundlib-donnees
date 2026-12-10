"""Fiches d'identité des sociétés de la base cotées hors des États-Unis (Europe, Japon, Corée, Australie, Canada).

Sources : Wikidata (données libres, CC0). Deux façons de retrouver la société, la plus sûre d'abord :
- son identifiant LEI (propriété P1278), lu dans les rapports ESEF (comptes-europe.json) ;
- sinon son symbole sur sa bourse (P414, qualificatif P249), la bourse étant donnée par le suffixe (.PA, .T, .AX…).
Aucune recherche par le nom : une fiche fausse vaut moins qu'une fiche absente.

Champs, comme fiches-us.json : une phrase de présentation en français, l'année de création, le siège, le nombre de
salariés, le site, le secteur. Sortie : fiches-monde.json. Des faits publics, jamais un avis.

    python3 monde/construire_fiches_monde.py [dossier_cache]
"""
import csv, json, os, re, sys, time, urllib.parse, urllib.request, urllib.error
from datetime import date

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
CACHE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(RACINE, '.cache')
UA = 'Fundlib fundlib-donnees (github.com/carelsebastien-lab/fundlib-donnees)'
PAQUET = 200

# le suffixe du symbole → les bourses de Wikidata où chercher le symbole
BOURSES = {
    'T': ['Q217475', 'Q11249728', 'Q11340130', 'Q1683760', 'Q1188840'],  # Tokyo (et ses marchés), Nagoya
    'AX': ['Q732670'], 'L': ['Q171240'], 'TO': ['Q818723'],
    'KS': ['Q495372', 'Q495364'], 'KQ': ['Q491503'],
    'DE': ['Q151139'], 'PA': ['Q2385849', 'Q842108'], 'AS': ['Q478720', 'Q842108'], 'BR': ['Q1146518', 'Q842108'],
    'LS': ['Q2415561', 'Q842108'], 'IR': ['Q842108'], 'MI': ['Q936563'], 'MC': ['Q617426'], 'SW': ['Q661834'],
    'ST': ['Q1019992'], 'CO': ['Q1019983'], 'HE': ['Q581755'], 'OL': ['Q909158'], 'WA': ['Q59551'],
}


def lire(nom, requete, pause=2):
    chemin = os.path.join(CACHE, nom)
    if not os.path.exists(chemin):
        os.makedirs(CACHE, exist_ok=True)
        corps = urllib.parse.urlencode({'query': requete, 'format': 'json'}).encode()
        req = urllib.request.Request('https://query.wikidata.org/sparql', data=corps, headers={'User-Agent': UA, 'Accept': 'application/json'})
        for essai in range(6):
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    contenu = r.read()
                break
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 504) and essai < 5:
                    print(f'Wikidata : pause de {30 * (essai + 1)} s ({e.code})', flush=True)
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
    return json.load(open(chemin)).get('results', {}).get('bindings', [])


def cle_symbole(s):
    """« 7203 », « BMW », « RMS » ; « BRK-B » et « BRK.B » se valent ; les zéros de tête comptent pour la Corée."""
    return re.sub(r'[^A-Z0-9]', '', s.upper())


def par_lei(leis):
    trouves = {}
    for i in range(0, len(leis), PAQUET):
        paquet = leis[i:i + PAQUET]
        valeurs = ' '.join(f'"{x}"' for x in paquet)
        for b in lire(f'monde-lei-{i}-{len(paquet)}.json', f'SELECT ?lei ?item WHERE {{ VALUES ?lei {{ {valeurs} }} ?item wdt:P1278 ?lei . }}'):
            trouves.setdefault(b['lei']['value'], set()).add(b['item']['value'].rsplit('/', 1)[1])
    # un LEI porté par deux éléments (doublon de Wikidata) : on ne choisit pas
    return {lei: next(iter(items)) for lei, items in trouves.items() if len(items) == 1}


def par_symbole(suffixe):
    valeurs = ' '.join(f'wd:{q}' for q in BOURSES[suffixe])
    idx = {}
    for b in lire(f'monde-bourse-{suffixe}.json', f'SELECT DISTINCT ?item ?t WHERE {{ VALUES ?ex {{ {valeurs} }} ?item p:P414 ?s . ?s ps:P414 ?ex ; pq:P249 ?t . }}'):
        idx.setdefault(cle_symbole(b['t']['value']), set()).add(b['item']['value'].rsplit('/', 1)[1])
    return {k: next(iter(v)) for k, v in idx.items() if len(v) == 1}


REQUETE = """
SELECT ?item (SAMPLE(?d) AS ?desc) (MIN(?c) AS ?creation) (SAMPLE(?s) AS ?siege) (MAX(?e) AS ?salaries)
       (SAMPLE(?w) AS ?site) (GROUP_CONCAT(DISTINCT ?sec; separator="|") AS ?secteurs) WHERE {
  VALUES ?item { %s }
  OPTIONAL { ?item schema:description ?d FILTER(LANG(?d) = "fr") }
  OPTIONAL { ?item wdt:P571 ?c }
  OPTIONAL { ?item wdt:P159 ?lieu . ?lieu rdfs:label ?s FILTER(LANG(?s) = "fr") }
  OPTIONAL { ?item wdt:P1128 ?e }
  OPTIONAL { ?item wdt:P856 ?w }
  OPTIONAL { ?item wdt:P452 ?secteur . ?secteur rdfs:label ?sec FILTER(LANG(?sec) = "fr") }
} GROUP BY ?item
"""


def site_court(url):
    try:
        h = urllib.parse.urlparse(url).hostname or ''
    except ValueError:
        return ''
    return h[4:] if h.startswith('www.') else h


def fiche(v):
    f = {}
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
    return f


def main():
    base = [r['symbole'] for r in csv.DictReader(open(os.path.join(ICI, 'societes-monde.csv')), delimiter=';')]
    europe = json.load(open(os.path.join(RACINE, 'comptes-europe.json')))['societes']
    lei_de = {s: x['lei'] for s, x in europe.items() if x.get('lei')}
    items_lei = par_lei(sorted({lei_de[s] for s in base if s in lei_de}))
    element, comment = {}, {}
    for s in base:
        if s in lei_de and lei_de[s] in items_lei:
            element[s], comment[s] = items_lei[lei_de[s]], 'LEI'
    index = {}
    for s in base:
        if s in element:
            continue
        racine, _, suffixe = s.rpartition('.')
        if suffixe not in BOURSES:
            continue
        if suffixe not in index:
            index[suffixe] = par_symbole(suffixe)
        q = index[suffixe].get(cle_symbole(racine))
        if q:
            element[s], comment[s] = q, 'symbole'
    # un même élément pour deux symboles de bourses différentes est normal (BHP à Londres et à Sydney)
    items = sorted(set(element.values()))
    donnees = {}
    for i in range(0, len(items), PAQUET):
        paquet = items[i:i + PAQUET]
        for b in lire(f'monde-fiches-{paquet[0]}-{len(paquet)}.json', REQUETE % ' '.join(f'wd:{q}' for q in paquet)):
            v = {k: x['value'] for k, x in b.items()}
            donnees[v['item'].rsplit('/', 1)[1]] = v
    sortie = {}
    for s, q in element.items():
        f = fiche(donnees.get(q, {}))
        if f:
            f['source'] = 'Wikidata'
            sortie[s] = f
    resultat = {
        'source': 'Wikidata (CC0), reliée par le LEI des rapports ESEF ou par le symbole sur sa bourse',
        'prepare_le': date.today().isoformat(),
        'societes': dict(sorted(sortie.items())),
    }
    chemin = os.path.join(RACINE, 'fiches-monde.json')
    with open(chemin, 'w') as f:
        json.dump(resultat, f, ensure_ascii=False, separators=(',', ':'))
    nl = sum(1 for s in sortie if comment[s] == 'LEI')
    print(f'{len(base)} sociétés : {len(element)} retrouvées ({nl} par le LEI), {len(sortie)} fiches, {os.path.getsize(chemin) / 1e6:.2f} Mo', flush=True)


if __name__ == '__main__':
    main()
