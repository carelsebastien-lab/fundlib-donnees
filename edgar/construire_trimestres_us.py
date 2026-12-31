#!/usr/bin/env python3
"""Prépare les comptes trimestriels des sociétés américaines : trimestres-paquets/00.json à 63.json, et nouveautes.json (29/12/2026).

Source : « companyfacts.zip », l'archive que la SEC refait chaque nuit ; les rapports trimestriels (10-Q) et annuels (10-K) déposés la veille y
sont déjà. Le passage est donc court et peut être quotidien : une société qui publie un soir est lue le lendemain matin, sans personne.

    EDGAR_UA="Fundlib adresse@exemple" python3 edgar/construire_trimestres_us.py [dossier du cache]

Les paquets sont rangés comme ceux de l'historique : l'appli demande un numéro, jamais le symbole affiché. nouveautes.json dit quelles sociétés ont publié
dans les trois dernières semaines : l'appli le lit chaque jour, et ne demande un paquet que s'il apporte quelque chose.

Montants en millions de dollars. `deduit` = 1 : un quatrième trimestre, que la société ne publie pas à part (l'exercice moins les neuf mois).
Les sociétés étrangères cotées à New York (20-F, 40-F) publient leurs trimestres en texte seulement : elles n'y sont pas."""
import json
import os
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [RACINE, os.path.join(RACINE, 'edgar'), os.path.join(RACINE, 'ia')]
import faits_annuels as fa  # noqa: E402
import faits_trimestriels as ft  # noqa: E402
from decouper import PAQUETS, SUR, ecrire_si_change, numero_paquet, ranger  # noqa: E402  (ia/decouper.py)

DOSSIER = os.path.join(RACINE, 'trimestres-paquets')
NOUVEAUTES = os.path.join(RACINE, 'nouveautes.json')
VERSION = 1
FRAICHEUR = 21  # jours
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
    chemin, symbole, cik, devise = arguments
    _zip = _zip or zipfile.ZipFile(chemin)
    try:
        faits = json.loads(_zip.read(f'CIK{cik:010d}.json'))
    except KeyError:
        return symbole, devise or 'USD', []
    # la monnaie des comptes annuels (comptes-us.json) ; devise None : une société étrangère (20-F, 40-F), lue en dollars
    monnaie, seulement = fa.monnaie_des_comptes(faits, devise) if devise else ('USD', None)
    usages = fa.epurer(fa.rapports(faits, monnaie, seulement), None)[1]
    return symbole, monnaie, [ligne(x) for x in ft.lire(faits, usages, COMBIEN, monnaie, seulement)]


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


def publies(dossier=DOSSIER):
    res = {}
    for n in range(PAQUETS):
        chemin = os.path.join(dossier, f'{n:02d}.json')
        if os.path.exists(chemin):
            with open(chemin, encoding='utf-8') as f:
                paquet = json.load(f)
            if paquet.get('version') == VERSION and paquet.get('colonnes') == COLONNES:
                res.update(paquet['societes'])
    return res


def en_paquets(societes):
    paquets = {f'{n:02d}.json': {'version': VERSION, 'colonnes': COLONNES, 'societes': {}} for n in range(PAQUETS)}
    for s in sorted(societes):  # ordre des symboles : mêmes données, mêmes octets
        paquets[f'{numero_paquet(s):02d}.json']['societes'][s] = societes[s]
    return paquets


def nouveautes(societes, aujourdhui):
    """{symbole: [fin du dernier trimestre, date du dépôt]} des sociétés qui ont publié depuis FRAICHEUR jours."""
    depuis = (aujourdhui - timedelta(days=FRAICHEUR)).isoformat()
    return {s: x['trimestres'][-1][:2] for s, x in sorted(societes.items()) if x['trimestres'][-1][1] >= depuis}


def main():
    from construire_comptes_us import ARCHIVE, telecharger
    chemin = telecharger(ARCHIVE, 'companyfacts.zip')
    with open(os.path.join(RACINE, 'comptes-us.json')) as f:
        base = json.load(f)['societes']
    travaux = [(chemin, s, x.get('ancien_cik', x['cik']), None if x.get('etranger') else x['devise']) for s, x in sorted(base.items())]
    aujourdhui, res = date.today(), {}
    with ProcessPoolExecutor() as ex:
        for s, monnaie, lignes in ex.map(societe, travaux, chunksize=40):
            if not lignes or (aujourdhui - date.fromisoformat(lignes[-1][0])).days > RECENT:
                continue
            for nom in [s] + base[s].get('autres', []):  # GOOGL et GOOG ; BRK-B à EDGAR, BRK.B dans l'appli
                dans_l_appli = nom.replace('-', '.')
                if SUR.match(dans_l_appli) and (nom == s or nom not in base):
                    res[dans_l_appli] = {'devise': monnaie, 'trimestres': lignes}
    avant = publies()
    verifier(avant, res)
    ranger(DOSSIER, en_paquets(res))
    neuves = nouveautes(res, aujourdhui)
    ecrire_si_change(NOUVEAUTES, json.dumps({'version': VERSION, 'prepare_le': aujourdhui.isoformat(), 'trimestres': neuves}, ensure_ascii=False, separators=(',', ':')))
    apparus = sum(1 for s, x in res.items() if s not in avant or avant[s]['trimestres'][-1][0] < x['trimestres'][-1][0])
    print(f'{len(res)} sociétés, {sum(len(x["trimestres"]) for x in res.values())} trimestres, {apparus} avec un nouveau trimestre, {len(neuves)} publiés depuis {FRAICHEUR} jours, '
          f'{sum(os.path.getsize(os.path.join(DOSSIER, n)) for n in os.listdir(DOSSIER)) / 1e6:.1f} Mo')


if __name__ == '__main__':
    main()
