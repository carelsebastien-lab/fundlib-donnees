"""Prépare ce qui se compare à une action ou à un portefeuille : marches.json et pays.json (29/12/2026). Que des sources officielles, réutilisables avec leur nom.

marches.json
- hebdo : la dernière clôture de chaque semaine depuis 2007 de trois fonds cotés à New York : SPY (S&P 500), GLD (or), SLV (argent). Source : SEC,
  Fails-to-Deliver Data, comme les cours des sociétés américaines. Un fonds suit son indice sans être lui : l'appli le dit.
- crises : les baisses d'au moins 15 % du S&P 500 (la règle est dans crises.py), avec le cours des trois fonds au premier et au dernier jour.
- mois : le prix moyen du mois, en dollars, du pétrole (Brent) et du cuivre. Source : Banque mondiale, Commodity Price Data (CC BY 4.0).
- change : combien de chaque monnaie pour un euro, le dernier jour de chaque semaine depuis 1999. Source : Banque centrale européenne.

pays.json : la dette et le solde des administrations publiques de chaque année, en part du PIB. Source : Eurostat pour l'Union européenne et la zone euro ; OCDE,
Perspectives économiques, pour les autres. Une prévision n'est pas un fait : seules les années finies y sont.

    python3 marches/construire_marches.py                 # télécharge tout
    python3 marches/construire_marches.py --titres x.pickle   # les clôtures déjà lues par construire_historique_cours_us.py
"""
import csv
import io
import json
import os
import pickle
import re
import sys
import urllib.request
import zipfile
from datetime import date, timedelta

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [RACINE, os.path.join(RACINE, 'edgar')]
UA = {'User-Agent': 'Fundlib fundlib-donnees (github.com/carelsebastien-lab/fundlib-donnees)'}
# les numéros de titre de chaque fonds, du plus ancien au plus récent (GLD a changé de nom et de numéro en mai 2008), et sa division d'actions
FONDS = {'SP500': (['78462F103'], None), 'GLD': (['863307104', '78463V107'], None), 'SLV': (['46428Q109'], ('2008-07-28', 10))}
MONNAIES = ['USD', 'GBP', 'CHF', 'SEK', 'DKK', 'NOK', 'PLN', 'JPY', 'CAD', 'AUD', 'HKD', 'KRW']
MATIERES = {'BRENT': 'Crude oil, Brent', 'CUIVRE': 'Copper'}
BCE = 'https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip'
PAGE_BM = 'https://www.worldbank.org/en/research/commodity-markets'
EUROSTAT = 'https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/gov_10dd_edpt1?format=JSON&unit=PC_GDP&sector=S13&na_item={}'
OCDE = 'https://sdmx.oecd.org/public/rest/data/OECD.ECO.MAD,DSD_EO@DF_EO,/{}.{}.A?startPeriod=1995'
UNION = {'AT', 'BE', 'BG', 'CY', 'CZ', 'DE', 'DK', 'EE', 'EL', 'ES', 'FI', 'FR', 'HR', 'HU', 'IE', 'IT', 'LT', 'LU', 'LV', 'MT', 'NL', 'PL', 'PT', 'RO', 'SE', 'SI', 'SK'}
ZONE_EURO = 'EA'     # la zone euro telle qu'elle est : EA21 depuis janvier 2026, sinon la plus récente publiée
AILLEURS = {'USA': 'US', 'GBR': 'GB', 'JPN': 'JP', 'CAN': 'CA', 'CHE': 'CH', 'AUS': 'AU', 'KOR': 'KR', 'NOR': 'NO', 'ISR': 'IL'}


def demander(url, entetes=None):
    with urllib.request.urlopen(urllib.request.Request(url, headers={**UA, **(entetes or {})}), timeout=120) as r:
        return r.read()


def cours(x):
    return round(x, 2) if x >= 10 else float(f'{x:.4g}')


# --- marches.json -------------------------------------------------------------------------------------------------------

def hebdo(titres):
    import historique_cours as hc
    series = {}
    for code, (numeros, division) in FONDS.items():
        x = {hc.jour(j): c for n in numeros for j, c in zip(titres[n].jours, titres[n].cours)}
        x = {d: c / division[1] if division and d.isoformat() < division[0] else c for d, c in sorted(x.items())}
        suite = list(x.items())
        sauts = [(a[0].isoformat(), b[0].isoformat()) for a, b in zip(suite, suite[1:]) if not 0.65 < b[1] / a[1] < 1.4]
        if sauts:  # le plus grand à ce jour : l'argent, -31 % du 29/01 au 02/02/2026
            raise SystemExit(f'{code} : un saut que rien n’explique, {sauts}')
        series[code] = x
    dates = {}  # la dernière séance de la semaine que le plus de fonds connaissent : la SEC n'écrit pas chaque fonds chaque jour
    rang = lambda d: (sum(d in s for s in series.values()), d)
    for d in series['SP500']:
        dates[d.isocalendar()[:2]] = max(d, dates.get(d.isocalendar()[:2], d), key=rang)
    jours = sorted(dates.values())
    return {'dates': [d.isoformat() for d in jours], **{c: [cours(s[d]) if d in s else None for d in jours] for c, s in series.items()}}, les_crises(series)


def les_crises(series):
    """[{nom, du, au, SP500: [cours au premier jour, au dernier], ...}] : la règle est dans crises.py ; null sans clôture à cinq jours près."""
    import crises as r
    s = {c: [(d.toordinal(), p) for d, p in sorted(x.items())] for c, x in series.items()}
    return [{'nom': r.nom(date.fromordinal(a)), 'du': date.fromordinal(a).isoformat(), 'au': date.fromordinal(b).isoformat(),
             **{c: [cours(p) if (p := r.proche(x, j)) else None for j in (a, b)] for c, x in s.items()}} for a, b in r.crises(s['SP500'])]


def mois(classeur):
    """{'mois': ['1999-01', ...], 'BRENT': [...]} depuis 1999, comme l'euro."""
    import openpyxl
    feuille = list(openpyxl.load_workbook(io.BytesIO(classeur), read_only=True, data_only=True)['Monthly Prices'].iter_rows(values_only=True))
    haut = next(i for i, l in enumerate(feuille) if 'Crude oil, Brent' in l)
    place = {c: [str(x).strip() for x in feuille[haut]].index(n) for c, n in MATIERES.items()}
    lignes = [l for l in feuille[haut + 2:] if isinstance(l[0], str) and re.fullmatch(r'\d{4}M\d\d', l[0]) and l[0] >= '1999']
    return {'mois': [l[0].replace('M', '-') for l in lignes], **{c: [cours(l[k]) if isinstance(l[k], (int, float)) else None for l in lignes] for c, k in place.items()}}


def change(archive):
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        lignes = list(csv.DictReader(io.TextIOWrapper(z.open(z.namelist()[0]), 'utf-8')))
    semaines = {}
    for l in lignes:
        d = date.fromisoformat(l['Date'])
        if d >= semaines.get(d.isocalendar()[:2], (d,))[0]:
            semaines[d.isocalendar()[:2]] = (d, l)
    suite = sorted(semaines.values(), key=lambda x: x[0])
    lu = lambda v: float(v) if v and v != 'N/A' else None
    return {'dates': [d.isoformat() for d, _ in suite], **{m: [lu(l.get(m)) for _, l in suite] for m in MONNAIES}}


# --- pays.json ----------------------------------------------------------------------------------------------------------

def eurostat(texte, avant):
    """{pays: {année: valeur}}, l'année en cours exclue."""
    d = json.loads(texte)
    n_geo, n_an = d['size'][d['id'].index('geo')], d['size'][d['id'].index('time')]
    if d['id'][-2:] != ['geo', 'time'] or any(x != 1 for x in d['size'][:-2]):
        raise SystemExit(f"Eurostat : dimensions inattendues {d['id']} {d['size']}")
    geo, an = d['dimension']['geo']['category']['index'], d['dimension']['time']['category']['index']
    res = {}
    for g, i in geo.items():
        for a, j in an.items():
            v = d['value'].get(str(i * n_an + j))
            if v is not None and int(a) < avant:
                res.setdefault(g, {})[int(a)] = v
    assert n_geo == len(geo)
    return res


def ocde(texte, avant):
    res = {}
    for l in csv.DictReader(io.StringIO(texte)):
        if l['OBS_VALUE'] and int(l['TIME_PERIOD']) < avant:
            res.setdefault(l['REF_AREA'], {})[int(l['TIME_PERIOD'])] = round(float(l['OBS_VALUE']), 1)
    return res


def pays(aujourdhui):
    avant = aujourdhui.year  # l'année en cours n'est pas finie
    dette, solde = (eurostat(demander(EUROSTAT.format(x)).decode(), avant) for x in ('GD', 'B9'))
    zone = max((g for g in dette if re.fullmatch(r'EA\d\d', g) and g in solde), key=lambda g: int(g[2:]))
    entetes = {'Accept': 'application/vnd.sdmx.data+csv'}
    o = {m: ocde(demander(OCDE.format('+'.join(AILLEURS), m), entetes).decode(), avant) for m in ('GGFLQ', 'GGFLMQ', 'NLGQ')}
    sources = [({'EL': 'GR'}.get(g, g), dette[g], solde.get(g, {}), 'eurostat') for g in sorted(UNION & set(dette))]
    sources.append((ZONE_EURO, dette[zone], solde[zone], 'eurostat'))
    # la dette au sens de Maastricht quand l'OCDE la donne (Royaume-Uni) : la même mesure qu'en Europe
    sources += [(c, o['GGFLMQ'].get(x) or o['GGFLQ'].get(x, {}), o['NLGQ'].get(x, {}), 'ocde') for x, c in AILLEURS.items()]
    res = {}
    for code, d, s, source in sources:
        ans = [a for a in sorted(set(d) | set(s)) if d.get(a) is not None or s.get(a) is not None]
        if len(ans) >= 5:
            res[code] = {'source': source, 'annees': [[a, d.get(a), s.get(a)] for a in ans]}
    return res


def ecrire(nom, contenu, garder):
    """Une source en panne laisse le fichier d'avant : rien ne se remplace par moins."""
    chemin = os.path.join(RACINE, nom)
    if os.path.exists(chemin):
        with open(chemin) as f:
            avant = json.load(f)
        perdu = garder(avant, contenu)
        if perdu:
            raise SystemExit(f'{nom} : {perdu} ; rien n’est remplacé')
        if {**avant, 'prepare_le': ''} == {**contenu, 'prepare_le': ''}:
            print(f'{nom} : rien de nouveau')
            return
    with open(chemin, 'w') as f:
        json.dump(contenu, f, ensure_ascii=False, separators=(',', ':'))
    print(f'{nom} : {os.path.getsize(chemin) / 1e3:.0f} ko')


def main():
    aujourdhui = date.today()
    if '--titres' in sys.argv:
        import historique_cours as hc
        with open(sys.argv[sys.argv.index('--titres') + 1], 'rb') as f:
            semaine, baisses = hebdo({c: hc.titre(*x) for c, x in pickle.load(f).items()})
    else:  # préparé une fois par mois, avec les cours des sociétés ; les autres jours, celui déjà publié
        with open(os.path.join(RACINE, 'marches.json')) as f:
            semaine, baisses = (lu := json.load(f))['hebdo'], lu['crises']
    lien = re.search(r'https://thedocs\.worldbank\.org/[^"\s]+/CMO-Historical-Data-Monthly\.xlsx', demander(PAGE_BM).decode('utf-8', 'replace'))
    if not lien:
        raise SystemExit('Banque mondiale : le classeur des prix n’est plus à sa place')
    marches = {'version': 1, 'prepare_le': aujourdhui.isoformat(), 'hebdo': semaine, 'crises': baisses, 'mois': mois(demander(lien.group(0))), 'change': change(demander(BCE)),
               'sources': {'hebdo': 'SEC, Fails-to-Deliver Data (fonds SPY, GLD et SLV)', 'mois': 'Banque mondiale, Commodity Price Data (CC BY 4.0)', 'change': 'Banque centrale européenne'}}
    if not 0.6 < marches['change']['USD'][-1] < 2:
        raise SystemExit('BCE : un dollar hors de tout ordre de grandeur')
    ecrire('marches.json', marches, lambda a, b: next((f'{k} plus court' for k, x in (('hebdo', 'dates'), ('mois', 'mois'), ('change', 'dates')) if len(b[k][x]) < len(a[k][x])), None))
    ecrire('pays.json', {'version': 1, 'prepare_le': aujourdhui.isoformat(), 'colonnes': ['annee', 'dette', 'solde'], 'unite': '% du PIB',
                         'sources': {'eurostat': 'Eurostat, procédure concernant les déficits excessifs', 'ocde': 'OCDE, Perspectives économiques'}, 'pays': pays(aujourdhui)},
           lambda a, b: next((f'{p} disparaît ou raccourcit' for p in a['pays'] if len(b['pays'].get(p, {'annees': []})['annees']) < len(a['pays'][p]['annees'])), None))


if __name__ == '__main__':
    main()
