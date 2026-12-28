"""Le répertoire des ETF cotés en Europe → etf-europe.json : code ISIN, nom, symboles, monnaie, et l'indice suivi quand sa composition est connue (28/12/2026).

Cboe Europe publie chaque jour la liste des titres qui se négocient chez elle. Elle donne le nom de chaque ETF, mais pas ce qui distingue ses parts : une part couverte contre
le change porte souvent le même nom que les autres. OpenFIGI, la table libre des codes d'instruments, garde ces noms-là (« ISHARES CORE MSCI WLD GBPH D ») : elle est
demandée une fois par ETF, et ses réponses restent dans autres-noms.tsv.

Un indice n'est donné que si le nom de l'ETF, sans sa maison ni sa forme, est exactement le sien : « MSCI World ESG » ou « S&P 500 2x Leveraged » n'en ont pas.

    python3 etf/construire_etf.py
"""
import collections, csv, io, json, os, re, sys, time, urllib.error, urllib.request
from datetime import date

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path[:0] = [ICI, os.path.join(RACINE, 'esef')]
from construire_indices import lire_table  # noqa: E402
from noms import indice_du_nom, nom_etf  # noqa: E402
from repertoire import CBOE, lire_url  # noqa: E402

SORTIE = os.path.join(RACINE, 'etf-europe.json')
AUTRES_NOMS = os.path.join(ICI, 'autres-noms.tsv')
GENRES = {'ETF': '', 'ETC': 'M'}  # ETC : une matière première (l'or le plus souvent) ; les ETN (cryptomonnaies, titres de dette d'une banque) n'y sont pas
# la bourse et la fin du symbole dans l'appli, dans l'ordre où un épargnant français les rencontre
BOURSES = {'FP': 'PA', 'NA': 'AS', 'GT': 'DE', 'GY': 'DE', 'IM': 'MI', 'BB': 'BR', 'SM': 'MC', 'LN': 'L', 'SE': 'SW', 'SW': 'SW', 'DC': 'CO', 'SS': 'ST', 'FH': 'HE', 'NO': 'OL'}
MINIMUM = 1500
M = r'(?:eur|usd|gbp|chf|jpy)'
# « HEDGED », « HDG », « EUR-H », « GBPH », « H. CHF », « EUR H ACC », « -EUR HA » ; chez Xtrackers, la monnaie à la fin du nom (« X S&P 500 1C EUR ») ; chez BNP, « EH »
COUVERT = re.compile(rf'hedged|(?<!un)\bhdgd?\b|\bhedg\b|hegd?|\b{M}[- ]?h\b|\bh\.? ?{M}\b|\b{M}[- ]h[ade]\b|[- ](?:[eug]?hd|[eucg]hega?|hdea|euh|dh-{M})\b|-(?:cb-)?uhd$|\beh$|^(?:x|dbx|xtrackers?|xworld)\b.* {M}$', re.I)
LEVIER = re.compile(r'\b(?:leveraged|lev|short|inverse|bear|bull|[-−]?[1-5]x|2x|ultra ?short(?! income| bond))\b|levdax|shortdax', re.I)


def titres(texte):
    """Les ETF et matières premières d'une liste de Cboe (première ligne : la date ; deuxième : les titres des colonnes)."""
    r = list(csv.reader(io.StringIO(texte)))
    return [d for x in r[2:] if (d := dict(zip(r[1], x))).get('asset_class') in GENRES and re.fullmatch(r'[A-Z]{2}[A-Z0-9]{9}\d', d.get('isin') or '')]


def symboles(cotations):
    """['CW8.PA', 'CW8.MI', …] : les cotations en euros d'abord, puis dans l'ordre de BOURSES."""
    rang, vus = list(BOURSES), {}
    for d in cotations:
        m = re.fullmatch(r'([A-Z0-9]{1,12})\s+([A-Z]{2})(?:\s+EQUITY)?', (d.get('bloomberg_primary') or '').strip().upper())
        if m and m[2] in BOURSES:
            # à Francfort, le code de la bourse est celui de Cboe sans sa dernière lettre (« EXS1d ») ; Bloomberg a le sien (« DAXEX »)
            # (à Milan et à Zurich aussi, où il s'arrête à cinq signes)
            chez_cboe = {'DE': re.compile(r'([A-Z0-9]{2,6})d'), 'MI': re.compile(r'([A-Z0-9]{2,4})m'), 'SW': re.compile(r'([A-Z0-9]{2,4})z')}.get(BOURSES[m[2]], re.compile('(?!)')).fullmatch(d.get('bats_name') or '')
            s = f'{chez_cboe[1] if chez_cboe else m[1]}.{BOURSES[m[2]]}'
            cle = (d['currency'] != 'EUR', rang.index(m[2]), s)
            if s not in vus or cle < vus[s][0]:
                vus[s] = (cle, d['currency'])
    tri = sorted(vus, key=lambda s: vus[s][0])
    return tri, (vus[tri[0]][1] if tri else '')


def variante(nom, autres, pea=False):
    """Les lettres qui disent ce qu'est cette part : P (« PEA » dans le nom, ou vérifié dans pea.tsv), S (« swap »), C (couverte contre le change), L (levier ou inverse), A (dividendes gardés), D (versés)."""
    tous = [nom, *autres]
    v = ''
    if pea or re.search(r'\bPEA\b', nom):
        v += 'P'
    if re.search(r'\bswap\b', nom, re.I):
        v += 'S'
    if any(COUVERT.search(x) for x in tous):
        v += 'C'
    if any(LEVIER.search(x) for x in tous):
        v += 'L'
    garde, verse = any(re.search(r'\bacc\b', x, re.I) for x in tous), any(re.search(r'\bdist?d?\b', x, re.I) for x in tous)
    if garde != verse:
        v += 'A' if garde else 'D'
    return v


def construire(listes, autres_noms, indices, pea=(), retirer=None):
    """retirer : {isin: lettres fausses} (variantes-jugees.tsv). [[isin, nom, 'SYM.PA|SYM.DE', devise, clé de l'indice, variante]]"""
    alias = {n: r['cle'] for r in indices for n in r['noms'].split('|')}
    par = {}
    for d in listes:
        par.setdefault(d['isin'], []).append(d)
    lignes = []
    for isin, l in sorted(par.items()):
        brut = collections.Counter(d['company_name'].strip() for d in l).most_common(1)[0][0]
        s, devise = symboles(l)
        if not s:
            continue
        v = GENRES[l[0]['asset_class']] + variante(brut, autres_noms.get(isin, []), isin in pea)
        v = ''.join(x for x in v if x not in (retirer or {}).get(isin, ''))
        cle = '' if 'L' in v or 'M' in v else alias.get(indice_du_nom(brut), '')
        lignes.append([isin, nom_etf(brut), '|'.join(s[:6]), devise, cle, v])
    return lignes


def lire_autres_noms():
    if not os.path.exists(AUTRES_NOMS):
        return {}
    return {r['isin']: [x for x in r['noms'].split('|') if x] for r in lire_table(AUTRES_NOMS)}


def demander_noms(isins, pause=2.5):
    """{isin: [noms, du plus fréquent au plus rare]} chez OpenFIGI."""
    res, k = {}, 0
    while k < len(isins):
        lot = isins[k:k + 10]
        corps = json.dumps([{'idType': 'ID_ISIN', 'idValue': i} for i in lot]).encode()
        try:
            with urllib.request.urlopen(urllib.request.Request('https://api.openfigi.com/v3/mapping', corps, {'Content-Type': 'application/json'}), timeout=60) as r:
                for i, a in zip(lot, json.load(r)):
                    res[i] = [n for n, _ in collections.Counter(d['name'] for d in a.get('data', [])).most_common(4)]
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            time.sleep(20)
            continue
        k += 10
        time.sleep(pause)
    return res


def ecrire_autres_noms(noms):
    with open(AUTRES_NOMS, 'w', encoding='utf-8', newline='') as f:
        f.write('# Les noms qu’OpenFIGI donne à chaque ETF (table libre) : ils disent si une part est couverte contre le change, garde ou verse ses dividendes. Tenu par etf/construire_etf.py.\n')
        f.write('isin\tnoms\n')
        for i in sorted(noms):
            f.write(f"{i}\t{'|'.join(x.replace(chr(9), ' ').replace('|', ' ') for x in noms[i])}\n")


def controler(lignes, avant):
    pb = []
    if len(lignes) < MINIMUM:
        pb.append(f'{len(lignes)} ETF seulement')
    if len({x[0] for x in lignes}) != len(lignes):
        pb.append('un code ISIN en double')
    if avant and len(lignes) < 0.9 * len(avant['etf']):
        pb.append(f"{len(avant['etf'])} ETF, puis {len(lignes)}")
    n = lambda l: sum(1 for x in l if x[4])
    if avant and n(lignes) < 0.9 * n(avant['etf']):
        pb.append(f"{n(avant['etf'])} ETF avec un indice, puis {n(lignes)}")
    return pb


def main():
    dossier = os.environ.get('CBOE')  # un dossier où les deux listes sont déjà
    lire = lambda m: open(os.path.join(dossier, m + '.csv'), encoding='utf-8').read() if dossier else lire_url(CBOE.format(m)).decode('utf-8', 'replace')
    listes = [d for m in ('dxe', 'cxe') for d in titres(lire(m))]
    noms = lire_autres_noms()
    nouveaux = sorted({d['isin'] for d in listes} - set(noms))
    if nouveaux:
        noms.update(demander_noms(nouveaux))
        ecrire_autres_noms(noms)
    lignes = construire(listes, noms, lire_table(os.path.join(ICI, 'indices.tsv')), {r['isin'] for r in lire_table(os.path.join(ICI, 'pea.tsv'))},
                        {r['isin']: r['retirer'] for r in lire_table(os.path.join(ICI, 'variantes-jugees.tsv'))})
    avant = None
    if os.path.exists(SORTIE):
        with open(SORTIE, encoding='utf-8') as f:
            avant = json.load(f)
    pb = controler(lignes, avant)
    if pb and os.environ.get('FORCER') != '1':
        sys.exit("Rien n'est publié :\n- " + '\n- '.join(pb))
    with open(SORTIE, 'w', encoding='utf-8') as f:
        json.dump({'source': 'Cboe Europe (liste des titres négociés) et OpenFIGI', 'prepare_le': date.today().isoformat(), 'etf': lignes}, f, ensure_ascii=False, separators=(',', ':'))
    print(len(lignes), 'ETF,', sum(1 for x in lignes if x[4]), 'avec un indice connu,', len(nouveaux), 'nouveaux')


if __name__ == '__main__':
    main()
