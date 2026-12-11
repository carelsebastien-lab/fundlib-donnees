"""Dates des résultats des sociétés cotées aux États-Unis (celles de comptes-us.json).

Source : SEC EDGAR, la liste des dépôts de chaque société (data.sec.gov/submissions) :
- les communiqués de résultats : formulaires 8-K qui portent la rubrique 2.02
  (« Results of Operations and Financial Condition ») ;
- à défaut, les rapports trimestriels et annuels (10-Q, 10-K) ;
- pour les sociétés étrangères, qui ne déposent pas de 8-K : le rapport annuel (20-F, 40-F).

La prochaine date est une estimation : la même publication un an plus tôt, 52 semaines plus tard
(même jour de la semaine). Les sociétés annoncent souvent leur date quelques semaines avant :
l'estimation peut avoir quelques jours d'écart.

Sortie : calendrier-us.json. Des dates publiques, jamais un avis.

    python3 edgar/construire_calendrier_us.py [dossier_cache]
"""
import json, os, sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import construire_fiches_us as fiches  # même lecture d'EDGAR (pauses, nouveaux essais, cache)

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRIMESTRIELS = {'10-Q', '10-K'}
ANNUELS = {'20-F', '40-F'}
RECUL = timedelta(days=3 * 366)  # trois ans de dépôts suffisent


def dates_de(depots, garder):
    """Les dates (sans doublon, de la plus ancienne à la plus récente) des dépôts retenus."""
    return sorted({d for f, d, i in depots if garder(f, i)})


def publications(soumissions, aujourdhui):
    """(dates, base) : les dates des publications de résultats, et d'où elles viennent."""
    r = (soumissions.get('filings') or {}).get('recent') or {}
    depots = [(f, d, i or '') for f, d, i in zip(r.get('form', []), r.get('filingDate', []), r.get('items', []))
              if d and date.fromisoformat(d) >= aujourdhui - RECUL]
    communiques = dates_de(depots, lambda f, i: f == '8-K' and '2.02' in i.split(','))
    if len(communiques) >= 2:
        return communiques, 'communique'
    rapports = dates_de(depots, lambda f, i: f in TRIMESTRIELS)
    if len(rapports) >= 2:
        return rapports, 'trimestriel'
    annuels = dates_de(depots, lambda f, i: f in ANNUELS)
    if annuels:
        return annuels, 'annuel'
    return [], ''


def estimer(dates, aujourdhui):
    """La prochaine date probable : une publication d'il y a 52 semaines, reportée d'un an.

    On écarte une date trop proche de la dernière publication (moins de 45 jours : c'est la même saison)
    et une date déjà passée de plus d'une semaine. Sans un an d'historique : 13 semaines après la dernière."""
    if not dates:
        return None
    ds = [date.fromisoformat(d) for d in dates]
    dernier = ds[-1]
    seuil = aujourdhui - timedelta(days=7)
    candidats = [d + timedelta(weeks=52) for d in ds]
    candidats = [c for c in candidats if c > dernier + timedelta(days=45) and c >= seuil]
    # au-delà de 130 jours après la dernière publication, il manque un trimestre d'historique (société récente)
    if candidats and min(candidats) <= dernier + timedelta(days=130):
        return min(candidats)
    c = dernier + timedelta(weeks=13)
    return c if c >= seuil else None


def main():
    aujourdhui = date.today()
    us = json.load(open(os.path.join(RACINE, 'comptes-us.json')))
    sortie, sans = {}, 0
    societes = sorted(us['societes'].items())
    for n, (symbole, v) in enumerate(societes, 1):
        cik = v.get('cik')
        if not cik:
            sans += 1
            continue
        s = fiches.lire(f'https://data.sec.gov/submissions/CIK{int(cik):010d}.json', f'submissions-{int(cik)}.json', pause=0.12)
        dates, base = publications(s, aujourdhui)
        prochain = estimer(dates, aujourdhui) if base != 'annuel' else None
        if base == 'annuel' and dates:
            # le rapport annuel : un an après le dernier
            p = date.fromisoformat(dates[-1]) + timedelta(weeks=52)
            prochain = p if p >= aujourdhui - timedelta(days=7) else None
        if dates:
            ligne = {'dernier': dates[-1], 'base': base}
            if prochain:
                ligne['prochain'] = prochain.isoformat()
            sortie[symbole] = ligne
            for autre in v.get('autres') or []:  # mêmes dates pour les autres catégories d'actions (GOOG pour GOOGL…)
                sortie.setdefault(autre, ligne)
        else:
            sans += 1
        if n % 500 == 0:
            print(f'{n} sociétés sur {len(societes)}', flush=True)
    resultat = {
        'source': 'SEC EDGAR, liste des dépôts (8-K rubrique 2.02 ; à défaut 10-Q et 10-K ; 20-F et 40-F)',
        'methode': 'prochaine date estimée : la même publication un an plus tôt, 52 semaines plus tard',
        'prepare_le': aujourdhui.isoformat(),
        'societes': sortie,
    }
    chemin = os.path.join(RACINE, 'calendrier-us.json')
    with open(chemin, 'w') as f:
        json.dump(resultat, f, ensure_ascii=False, separators=(',', ':'))
    bases = {}
    for x in sortie.values():
        bases[x['base']] = bases.get(x['base'], 0) + 1
    avec = sum(1 for x in sortie.values() if 'prochain' in x)
    print(f'calendrier-us.json : {len(sortie)} sociétés ({bases}), {avec} avec une prochaine date, {sans} sans rien, '
          f'{os.path.getsize(chemin) / 1e3:.0f} ko', flush=True)


if __name__ == '__main__':
    if len(sys.argv) > 1:
        fiches.CACHE = sys.argv[1]
    main()
