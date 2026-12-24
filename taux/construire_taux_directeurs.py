"""Les taux directeurs de la BCE et de la Fed, depuis 1999, pour la petite courbe sous les graphiques de l'appli.

Sources publiques, sans clé :
- BCE : taux de la facilité de dépôt (le taux qui guide les marchés depuis 2015), série FM.D.U2.EUR.4F.KR.DFR.LEV du
  portail de données de la BCE (https://data.ecb.europa.eu) ;
- Fed : objectif du taux des fonds fédéraux, haut de la fourchette depuis le 16/12/2008, lu avec le taux effectif publié
  par la Réserve fédérale de New York (https://markets.newyorkfed.org, EFFR, depuis juillet 2000 ; avant la fourchette,
  le taux effectif du jour) ; à défaut, les séries DFEDTAR et DFEDTARU de la Réserve fédérale de Saint-Louis (FRED).

Écrit taux-directeurs.json : pour chaque taux, ses seuls changements [date, taux en %], du plus ancien au plus récent
(un taux vaut sa dernière valeur jusqu'au changement suivant).
"""
import csv
import io
import json
import os
import time
import urllib.request
from datetime import date

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEBUT = '1999-01-01'
UA = {'User-Agent': 'fundlib-donnees (taux directeurs)'}


ATTENTES = (20, 60, 180)     # secondes avant de réessayer : le 21/12/2026, une panne passagère de la BCE (504) a fait rater le lundi


def lire(url):
    for attente in (*ATTENTES, None):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return r.read().decode('utf-8')
        except OSError as e:  # HTTPError et URLError en sont ; une adresse fausse (4xx) ne se réessaie pas
            if attente is None or 400 <= getattr(e, 'code', 500) < 500 and e.code != 429:
                raise
            time.sleep(attente)


def changements(points):
    """points : [(date, taux)] dans l'ordre ; garde le premier point et chaque changement."""
    res = []
    for d, v in sorted(points):
        v = round(v, 4)
        if not res or res[-1][1] != v:
            res.append([d, v])
    return res


def bce():
    texte = lire('https://data-api.ecb.europa.eu/service/data/FM/D.U2.EUR.4F.KR.DFR.LEV?format=csvdata&startPeriod=' + DEBUT)
    points = []
    for ligne in csv.DictReader(io.StringIO(texte)):
        d, v = ligne.get('TIME_PERIOD', ''), ligne.get('OBS_VALUE', '')
        if len(d) == 10 and v not in ('', 'NaN'):
            points.append((d, float(v)))
    return changements(points)


def fred(serie):
    texte = lire(f'https://fred.stlouisfed.org/graph/fredgraph.csv?id={serie}&cosd={DEBUT}')
    points = []
    for ligne in csv.reader(io.StringIO(texte)):
        if len(ligne) == 2 and len(ligne[0]) == 10 and ligne[0][4] == '-':
            try:
                points.append((ligne[0], float(ligne[1])))
            except ValueError:
                pass  # « . » : pas de valeur ce jour-là
    return points


def new_york():
    """Le haut de la fourchette visée quand elle est publiée, sinon le taux effectif du jour, par tranches de cinq ans."""
    points = []
    for debut in range(2000, date.today().year + 1, 5):
        fin = min(date(debut + 4, 12, 31), date.today())
        url = ('https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json'
               f'?startDate={debut}-01-01&endDate={fin.isoformat()}')
        for r in json.loads(lire(url)).get('refRates', []):
            d = r.get('effectiveDate', '')
            v = r.get('targetRateTo', r.get('percentRate'))
            if len(d) == 10 and isinstance(v, (int, float)):
                points.append((d, float(v)))
    return points


def lisser_avant_fourchette(points):
    """Avant le 16/12/2008, New York ne publie que le taux effectif, qui bouge chaque jour autour de l'objectif : on
    garde la médiane de chaque mois, arrondie au quart de point (l'objectif de l'époque allait par quarts de point)."""
    mois = {}
    for d, v in points:
        if d < '2008-12-16':
            mois.setdefault(d[:7], []).append((d, v))
    lisses = []
    for m, liste in sorted(mois.items()):
        valeurs = sorted(v for _, v in liste)
        mediane = valeurs[len(valeurs) // 2]
        lisses.append((liste[0][0], round(mediane * 4) / 4))
    return lisses + [(d, v) for d, v in points if d >= '2008-12-16']


def fed():
    try:
        points = new_york()
        if len(points) > 1000:
            return changements(lisser_avant_fourchette(points))
        print(f'New York : seulement {len(points)} jours lus, essai avec FRED')
    except Exception as e:  # noqa: BLE001 — une source qui ne répond pas : l'autre
        print(f'New York ne répond pas ({e}), essai avec FRED')
    avant = [(d, v) for d, v in fred('DFEDTAR') if d < '2008-12-16']
    apres = fred('DFEDTARU')
    return changements(avant + apres)


def main():
    series = {'bce_depot': bce(), 'fed_haut': fed()}
    for k, v in series.items():
        if len(v) < 10:
            raise SystemExit(f'{k} : trop peu de changements lus ({len(v)}), rien n’est écrit')
    resultat = {
        'source': 'BCE (portail de données, facilité de dépôt) ; Réserve fédérale de New York (EFFR : haut de la fourchette visée ; avant le 16/12/2008, médiane du mois du taux effectif, arrondie au quart de point)',
        'prepare_le': date.today().isoformat(),
        'unite': '%',
        'series': series,
    }
    chemin = os.path.join(RACINE, 'taux-directeurs.json')
    with open(chemin, 'w') as f:
        json.dump(resultat, f, ensure_ascii=False, separators=(',', ':'))
    for k, v in series.items():
        print(f'{k} : {len(v)} changements, dernier {v[-1]}')


if __name__ == '__main__':
    main()
