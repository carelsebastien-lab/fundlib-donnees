#!/usr/bin/env python3
"""Prépare les comptes trimestriels des sociétés américaines : trimestres-us.json (29/12/2026).

Source : « companyfacts.zip », l'archive que la SEC refait chaque nuit ; les rapports trimestriels (10-Q) et annuels (10-K) déposés la veille y
sont déjà. Le passage est donc court et peut être quotidien : une société qui publie un soir est lue le lendemain matin, sans personne.

    EDGAR_UA="Fundlib adresse@exemple" python3 edgar/construire_trimestres_us.py [dossier du cache]

Montants en millions de dollars. `deduit` = 1 : un quatrième trimestre, que la société ne publie pas à part (l'exercice moins les neuf mois).
Les sociétés étrangères cotées à New York (20-F, 40-F) publient leurs trimestres en texte seulement : elles n'y sont pas."""
import json
import os
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from datetime import date

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [RACINE, os.path.join(RACINE, 'edgar')]
import faits_annuels as fa  # noqa: E402
import faits_trimestriels as ft  # noqa: E402

SORTIE = os.path.join(RACINE, 'trimestres-us.json')
COMBIEN = 12
RECENT = 230  # jours : au-delà, la société ne publie plus de trimestres
COLONNES = ['fin', 'depot', 'ca_m', 'net_m', 'ebit_m', 'brut_m', 'fcf_m', 'croissance', 'deduit']
_zip = None


def ligne(x):
    v = x['v'].get
    m = lambda n: None if n is None else round(n / 1e6, 3 if abs(n) < 1e8 else 1)
    fcf = v('flux_exploitation') - v('investissements') if v('flux_exploitation') is not None and v('investissements') is not None else None
    g = x['croissance']
    return [x['fin'], x['depot'], m(v('ca')), m(v('net')), m(v('exploitation')), m(v('brut')), m(fcf),
            round(g, 4) if g is not None and -1 <= g <= 10 else None, int(x['deduit'])]


def societe(arguments):
    global _zip
    chemin, symbole, cik = arguments
    _zip = _zip or zipfile.ZipFile(chemin)
    try:
        faits = json.loads(_zip.read(f'CIK{cik:010d}.json'))
    except KeyError:
        return symbole, []
    return symbole, [ligne(x) for x in ft.lire(faits, fa.epurer(fa.rapports(faits), None)[1], COMBIEN)]


def verifier(avant, apres):
    """Un passage ne remplace le fichier que s'il n'a rien perdu : une archive tronquée viderait les sociétés sans bruit."""
    if not avant:
        return
    perdues = [s for s in avant if s not in apres]
    if len(perdues) > max(20, 0.03 * len(avant)):
        raise SystemExit(f'{len(perdues)} sociétés perdraient leurs trimestres (ex. {perdues[:8]}) : fichier non remplacé')
    recul = [s for s in avant if s in apres and apres[s]['trimestres'][-1][0] < avant[s]['trimestres'][-1][0]]
    if len(recul) > 20:
        raise SystemExit(f'{len(recul)} sociétés reculeraient dans le temps (ex. {recul[:8]}) : fichier non remplacé')


def main():
    from construire_comptes_us import ARCHIVE, telecharger
    chemin = telecharger(ARCHIVE, 'companyfacts.zip')
    with open(os.path.join(RACINE, 'comptes-us.json')) as f:
        base = json.load(f)['societes']
    travaux = [(chemin, s, x.get('ancien_cik', x['cik'])) for s, x in sorted(base.items())]
    aujourdhui, res = date.today(), {}
    with ProcessPoolExecutor() as ex:
        for s, lignes in ex.map(societe, travaux, chunksize=40):
            if lignes and (aujourdhui - date.fromisoformat(lignes[-1][0])).days <= RECENT:
                res[s] = {'trimestres': lignes}
    avant = {}
    if os.path.exists(SORTIE):
        with open(SORTIE) as f:
            avant = json.load(f)['societes']
    verifier(avant, res)
    with open(SORTIE, 'w') as f:
        json.dump({'source': 'SEC EDGAR, rapports trimestriels (10-Q) et annuels (10-K), companyfacts XBRL', 'prepare_le': aujourdhui.isoformat(),
                   'colonnes': COLONNES, 'societes': res}, f, ensure_ascii=False, separators=(',', ':'))
    nouveaux = sum(1 for s, x in res.items() if s not in avant or avant[s]['trimestres'][-1][0] < x['trimestres'][-1][0])
    print(f'{len(res)} sociétés, {sum(len(x["trimestres"]) for x in res.values())} trimestres, {nouveaux} sociétés avec un nouveau trimestre, '
          f'{os.path.getsize(SORTIE) / 1e6:.1f} Mo')


if __name__ == '__main__':
    main()
