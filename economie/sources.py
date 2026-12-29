"""Les lectures : Eurostat, OCDE, Banque mondiale, Banque centrale européenne. Au plus une demande toutes les demi-secondes (deux secondes à l'OCDE)."""
import csv
import hashlib
import http.client
import io
import json
import os
import re
import time
import urllib.request

UA = {'User-Agent': 'Fundlib fundlib.patrimoine@gmail.com'}
EUROSTAT = 'https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/'
OCDE = 'https://sdmx.oecd.org/public/rest/'
BCE = 'https://data-api.ecb.europa.eu/service/data/EXR/M.USD.EUR.SP00.A?format=csvdata'
PAGE_BM = 'https://www.worldbank.org/en/research/commodity-markets'
CACHE = None      # un dossier : les réponses y sont gardées et relues (pour la mise au point)


def demander(url, entetes=None):
    garde = CACHE and os.path.join(CACHE, hashlib.sha1(url.encode()).hexdigest())
    if garde and os.path.exists(garde):
        with open(garde, 'rb') as f:
            return f.read()
    for essai in range(3):
        time.sleep(2 if url.startswith(OCDE) else 0.5)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={**UA, **(entetes or {})}), timeout=300) as r:
                contenu = r.read()
            break
        except (OSError, http.client.HTTPException) as e:
            if essai == 2:
                raise SystemExit(f'Lecture impossible ({e}) : {url}')
            time.sleep(30)
    if garde:
        os.makedirs(CACHE, exist_ok=True)
        with open(garde, 'wb') as f:
            f.write(contenu)
    return contenu


# --- Eurostat ------------------------------------------------------------------------------------------------------------

def lire_eurostat(texte):
    """(cellules, date de mise à jour) : cellules = [({dimension: code}, valeur)]."""
    d = json.loads(texte)
    if not d.get('value'):
        raise SystemExit(f'Eurostat : réponse sans valeurs {str(d)[:300]}')
    ids, tailles = d['id'], d['size']
    codes = [sorted(d['dimension'][i]['category']['index'], key=d['dimension'][i]['category']['index'].get) for i in ids]
    res = []
    for n, x in d['value'].items():
        n, place = int(n), []
        for t in reversed(tailles):
            place.append(n % t)
            n //= t
        res.append(({i: c[k] for i, c, k in zip(ids, codes, reversed(place))}, x))
    return res, d.get('updated', '')[:10]


def eurostat(jeu, **filtres):
    q = '&'.join(f'{k}={v}' for k, valeurs in filtres.items() for v in ([valeurs] if isinstance(valeurs, (str, int)) else valeurs))
    return lire_eurostat(demander(f'{EUROSTAT}{jeu}?format=JSON&{q}'))


# --- OCDE ----------------------------------------------------------------------------------------------------------------

def ocde(flux, cle):
    """Les lignes CSV d'un tableau, depuis 1995. Une réponse coupée en route arrête tout."""
    texte = demander(f'{OCDE}data/{flux},/{cle}?startPeriod=1995', {'Accept': 'application/vnd.sdmx.data+csv'}).decode('utf-8-sig')
    lignes = list(csv.DictReader(io.StringIO(texte)))
    if not lignes or 'OBS_VALUE' not in lignes[0] or not texte.endswith('\n') or None in lignes[-1] or None in lignes[-1].values():
        raise SystemExit(f'OCDE : {flux} vide, coupé ou illisible')
    return lignes


def ocde_mise_a_jour(flux, version):
    """La date du dernier chargement des données, telle que l'OCDE la déclare (« validFrom » de la contrainte « Actual ») ; None si elle ne la dit pas."""
    agence, nom = flux.split(',')
    t = demander(f'{OCDE}dataflow/{agence}/{nom}/{version}?references=all&detail=referencepartial').decode('utf-8', 'replace')
    x = re.search(r'validFrom="(\d{4}-\d\d-\d\d)[^>]*type="Actual"', t)
    return x.group(1) if x else None


# --- Banque mondiale et BCE ----------------------------------------------------------------------------------------------

def classeur_banque_mondiale():
    lien = re.search(r'https://thedocs\.worldbank\.org/[^"\s]+/CMO-Historical-Data-Monthly\.xlsx', demander(PAGE_BM).decode('utf-8', 'replace'))
    if not lien:
        raise SystemExit('Banque mondiale : le classeur des prix n’est plus à sa place')
    return demander(lien.group(0))


def euro_dollar(texte):
    """{'1999-01': 1.1608, ...} : la moyenne du mois, en dollars pour un euro."""
    return {l['TIME_PERIOD']: round(float(l['OBS_VALUE']), 4) for l in csv.DictReader(io.StringIO(texte)) if l['OBS_VALUE']}
