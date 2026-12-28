"""Toutes les sociétés publiées, passées une par une à des règles que des comptes justes respectent toujours (28/12/2026).

Un contrôle à la main compare six sociétés par semaine : il lui faudrait des années pour en faire le tour. Ces règles-ci les voient toutes à chaque passage.
Ce qu'elles trouvent va dans a-verifier.json, avec la date où on l'a vu pour la première fois : rien n'y reste plus de sept jours sans être corrigé, ou
jugé juste et noté dans outils/anomalies-jugees.tsv avec sa raison. Le contrôle du jour (verifier_donnees.py) signale ce qui dépasse.

    python3 outils/verifier_comptes.py        écrit a-verifier.json
"""
import csv
import http.client
import io
import json
import os
import sys
import urllib.request
from datetime import date

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
FICHIERS = ('comptes-us.json', 'comptes-europe.json')
SORTIE, JUGEES = os.path.join(RACINE, 'a-verifier.json'), os.path.join(ICI, 'anomalies-jugees.tsv')
SAUT = 300  # d'un exercice à l'autre : au-delà, sur deux grandeurs à la fois, un rapport à la mauvaise échelle (à juger une fois)
ENSEMBLE = 7  # les trois grandeurs ensemble, dans la même proportion : une couronne danoise fait 7,46 pour un euro ; une société ne grandit pas ainsi
RETARD = 7  # jours

REGLES = {
    'echelle': 'deux montants au moins multipliés, ou divisés, par plus de 300 en un an, ou tous les trois par le même nombre',
    'dette': 'une dette financière plus grande que toutes les dettes',
    'jumelles': 'les mêmes comptes sous deux sociétés',
    'marche': 'des comptes, ou un nombre d\'actions, sans rapport avec ce que la société pèse et échange en bourse',
}


def anomalies(ex):
    """[(règle, exercice, détail)] pour une société : ex, ses exercices ({colonne: valeur}) du plus ancien au plus récent."""
    res = []
    for avant, e in zip(ex, ex[1:]):
        r = {k: e[k] / avant[k] for k in ('ca_m', 'cp_m', 'dettes_m') if avant.get(k) and e.get(k) and avant[k] > 0 and e[k] > 0}
        for sens in ([k for k, x in r.items() if x > SAUT], [k for k, x in r.items() if x < 1 / SAUT]):
            if len(sens) > 1:
                res.append(('echelle', e['fin_exercice'], ' ; '.join(f'{k} : {avant[k]} puis {e[k]}' for k in sens)))
                break
        else:
            # ventes, capitaux propres et dettes multipliés ensemble par le même nombre : dix fois trop (New Wave 2022), ou une autre monnaie (Essity, de l'euro à la couronne)
            if len(r) == 3 and (min(r.values()) > ENSEMBLE or max(r.values()) < 1 / ENSEMBLE) and max(r.values()) <= 1.8 * min(r.values()):
                res.append(('echelle', e['fin_exercice'], ' ; '.join(f'{k} : {avant[k]} puis {e[k]}' for k in r)))
    for e in ex:
        if e.get('dette_fin_m') and e.get('dettes_m') is not None and e['dette_fin_m'] > 1.05 * e['dettes_m'] + 1:
            res.append(('dette', e['fin_exercice'], f'{e["dette_fin_m"]} pour {e["dettes_m"]} de dettes'))
    return res


def jumelles(derniers):
    """Deux sociétés de noms différents aux mêmes comptes : l'une est reliée aux rapports de l'autre. derniers : {symbole: (nom, exercice)}."""
    vus, res = {}, []
    for s, (nom, e) in sorted(derniers.items()):
        cle = tuple(e.get(k) for k in ('fin_exercice', 'cp_m', 'net_m', 'ca_m'))
        if any(x is None or x == 0 for x in cle):
            continue
        autre = vus.setdefault(cle, (s, nom))
        if autre[0] != s and autre[1] != nom:
            res.append((s, ('jumelles', e['fin_exercice'], f'comme {autre[0]}')))
    return res


# Ce que vaut une unité de chaque monnaie en euros, à la louche : une erreur d'échelle se voit à un facteur cent près
EN_EUROS = {'EUR': 1, 'SEK': .092, 'DKK': .134, 'NOK': .086, 'GBP': 1.15, 'GBX': .0115, 'PLN': .235, 'CHF': 1.07, 'USD': .87, 'ZAR': .048, 'HUF': .0026, 'CZK': .041, 'AUD': .57, 'CAD': .62, 'KRW': .0006, 'JPY': .0055, 'RUB': .011,
            'GEL': .32, 'EGP': .018, 'NGN': .0006, 'KZT': .0018, 'INR': .0097, 'CNY': .122, 'TWD': .028, 'HKD': .111, 'BRL': .16, 'TRY': .02, 'ISK': .007, 'RON': .2}
CBOE = 'https://www.cboe.com/europe/equities/market_statistics/symbols_traded/csv/?mkt={}'
TITRES_AU_MOINS = 1500  # environ 3 200 un jour ordinaire
SANS_ECHANGE = 25000  # la valeur que Cboe met quand elle n'a rien vu passer


def lire_marche(textes):
    """{code ISIN: (cours en euros, euros échangés par jour)} d'après les listes du jour de Cboe Europe. Rien n'en est publié : elles ne servent qu'à la comparaison."""
    res = {}
    for texte in textes:
        lignes = list(csv.reader(io.StringIO(texte)))
        for x in lignes[2:]:
            d = dict(zip(lignes[1], x))
            try:
                cours, echange = float(d['reference_price']) * EN_EUROS[d['currency']], float(d['reference_adt_eur'])
            except (KeyError, ValueError):
                continue
            if d.get('asset_class') == 'EQTY' and cours > 0 and echange > 0 and echange != SANS_ECHANGE and echange > res.get(d['isin'], (0, 0))[1]:
                res[d['isin']] = (cours, echange)
    return res


def face_au_marche(e, monnaie, cours, echange):
    """Pourquoi le dernier exercice ne va pas avec la bourse, ou None. Une société qui ne s'échange presque pas, ou que le marché a condamnée, passe aussi : elle se juge une fois."""
    t = EN_EUROS.get(monnaie)
    if not t:
        return None
    cp, bilan = (e.get('cp_m') or 0) * t * 1e6, ((e.get('cp_m') or 0) + (e.get('dettes_m') or 0)) * t * 1e6
    capitalisation = (e.get('actions_m') or 0) * 1e6 * cours
    if bilan > 3e8 and bilan > 60000 * echange or bilan and 0 < bilan < 1.5 * echange:
        return 'le total du bilan est sans rapport avec les échanges en bourse'
    if capitalisation and (capitalisation < 8 * echange or capitalisation > 3e8 and capitalisation > 300000 * echange):
        return 'le nombre d\'actions est sans rapport avec les échanges en bourse'
    if capitalisation and cp > 0 and not .03 <= capitalisation / cp <= 150:
        return 'la capitalisation est sans rapport avec les capitaux propres'
    return None


def points_du_marche(d, table, marche):
    """[(symbole, (règle, exercice, détail))] pour un fichier de comptes. table : {symbole: code ISIN}."""
    res = []
    for s, x in d['societes'].items():
        if x['exercices'] and table.get(s) in marche:
            e = dict(zip(d['colonnes'], x['exercices'][-1]))
            if t := face_au_marche(e, x.get('devise'), *marche[table[s]]):
                res.append((s, ('marche', e['fin_exercice'], t)))
    return res


def telecharger_marche():
    textes = []
    for m in ('dxe', 'cxe'):
        with urllib.request.urlopen(urllib.request.Request(CBOE.format(m), headers={'User-Agent': 'fundlib-donnees'}), timeout=120) as r:
            textes.append(r.read().decode('utf-8', 'replace'))
    return marche_ou_rien(textes)


def marche_ou_rien(textes):
    """Une liste vide, coupée, ou une page d'erreur à sa place ne doit pas passer pour un marché sans problème : OSError, comme un site qui ne répond pas."""
    try:
        res = lire_marche(textes)
    except (csv.Error, IndexError) as e:
        raise OSError(f'liste illisible : {type(e).__name__}') from e
    if len(res) < TITRES_AU_MOINS:
        raise OSError(f'{len(res)} titres seulement')
    return res


def lire_jugees(chemin=JUGEES):
    """{(symbole, règle, exercice)} jugées justes ; « * » : toutes les années."""
    if not os.path.exists(chemin):
        return set()
    with open(chemin, encoding='utf-8') as f:
        return {(r['symbole'], r['regle'], r['exercice']) for r in csv.DictReader((l for l in f if not l.startswith('#')), delimiter='\t')}


def chercher(fichiers):
    """{symbole: [(règle, exercice, détail)]} sur tous les fichiers de comptes. Une société cotée à New York et dans son pays est dans les deux fichiers :
    ses jumelles ne se cherchent que dans un même fichier."""
    res = {}
    for d in fichiers:
        derniers = {}
        for s, x in d['societes'].items():
            ex = [dict(zip(d['colonnes'], l)) for l in x['exercices']]
            if ex:
                derniers[s] = (x.get('nom') or s, ex[-1])
            if a := anomalies(ex):
                res[s] = a
        for s, a in jumelles(derniers):
            res.setdefault(s, []).append(a)
    return res


def tenir(trouvees, avant, jugees, aujourd_hui):
    """Le nouveau a-verifier.json : ce qui est trouvé aujourd'hui et pas jugé juste, chaque point avec la date où on l'a vu la première fois."""
    vus = {(p['symbole'], p['regle'], p['exercice']): p['vu_le'] for p in avant}
    points = [{'symbole': s, 'regle': r, 'exercice': e, 'detail': t, 'vu_le': vus.get((s, r, e), aujourd_hui)}
              for s, liste in sorted(trouvees.items()) for r, e, t in liste if not {(s, r, e), (s, r, '*')} & jugees]
    return sorted(points, key=lambda p: (p['vu_le'], p['symbole'], p['exercice']))


def en_retard(points, aujourd_hui):
    return [p for p in points if (date.fromisoformat(aujourd_hui) - date.fromisoformat(p['vu_le'])).days > RETARD]


def main():
    fichiers = []
    for f in FICHIERS:
        with open(os.path.join(RACINE, f), encoding='utf-8') as x:
            fichiers.append(json.load(x))
    avant = []
    if os.path.exists(SORTIE):
        with open(SORTIE, encoding='utf-8') as f:
            avant = json.load(f)['points']
    trouvees = chercher(fichiers)
    try:
        marche = telecharger_marche()
        with open(os.path.join(RACINE, 'esef', 'cotations-europe.tsv'), encoding='utf-8') as f:
            table = {r['symbole']: r['isin'] for r in csv.DictReader((l for l in f if not l.startswith('#')), delimiter='\t')}
        for s, a in points_du_marche(fichiers[1], table, marche):
            trouvees.setdefault(s, []).append(a)
    except (OSError, http.client.HTTPException) as e:
        # la bourse ne répond pas : ses points d'hier restent, pour ne pas perdre la date où ils ont été vus
        print(f'liste de Cboe injoignable ({e}) : la comparaison avec la bourse attend demain')
        for p in avant:
            if p['regle'] == 'marche':
                trouvees.setdefault(p['symbole'], []).append(('marche', p['exercice'], p['detail']))
    points = tenir(trouvees, avant, lire_jugees(), date.today().isoformat())
    with open(SORTIE, 'w', encoding='utf-8') as f:
        json.dump({'regles': REGLES, 'societes_verifiees': sum(len(d['societes']) for d in fichiers), 'points': points}, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print(f'{sum(len(d["societes"]) for d in fichiers)} sociétés vérifiées, {len(points)} points à regarder')


if __name__ == '__main__':
    sys.exit(main())
