"""Toutes les sociétés publiées, passées une par une à des règles que des comptes justes respectent toujours (28/12/2026).

Un contrôle à la main compare six sociétés par semaine : il lui faudrait des années pour en faire le tour. Ces règles-ci les voient toutes à chaque passage.
Ce qu'elles trouvent va dans a-verifier.json, avec la date où on l'a vu pour la première fois : rien n'y reste plus de sept jours sans être corrigé, ou
jugé juste et noté dans outils/anomalies-jugees.tsv avec sa raison. Le contrôle du jour (verifier_donnees.py) signale ce qui dépasse.

    python3 outils/verifier_comptes.py        écrit a-verifier.json
"""
import csv
import json
import os
import sys
from datetime import date

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
FICHIERS = ('comptes-us.json', 'comptes-europe.json')
SORTIE, JUGEES = os.path.join(RACINE, 'a-verifier.json'), os.path.join(ICI, 'anomalies-jugees.tsv')
SAUT = 300  # d'un exercice à l'autre : au-delà, sur deux grandeurs à la fois, un rapport à la mauvaise échelle (à juger une fois)
RETARD = 7  # jours

REGLES = {
    'echelle': 'deux montants au moins multipliés, ou divisés, par plus de 300 en un an',
    'dette': 'une dette financière plus grande que toutes les dettes',
    'jumelles': 'les mêmes comptes sous deux sociétés',
}


def anomalies(ex):
    """[(règle, exercice, détail)] pour une société : ex, ses exercices ({colonne: valeur}) du plus ancien au plus récent."""
    res = []
    for avant, e in zip(ex, ex[1:]):
        r = {k: e[k] / avant[k] for k in ('ca_m', 'cp_m', 'dettes_m') if avant.get(k) and e.get(k) and avant[k] > 0 and e[k] > 0}
        for sens in ([k for k, x in r.items() if x > SAUT], [k for k, x in r.items() if x < 1 / SAUT]):
            if len(sens) > 1:
                res.append(('echelle', e['fin_exercice'], ' ; '.join(f'{k} : {avant[k]} puis {e[k]}' for k in sens)))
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
    points = tenir(chercher(fichiers), avant, lire_jugees(), date.today().isoformat())
    with open(SORTIE, 'w', encoding='utf-8') as f:
        json.dump({'regles': REGLES, 'societes_verifiees': sum(len(d['societes']) for d in fichiers), 'points': points}, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print(f'{sum(len(d["societes"]) for d in fichiers)} sociétés vérifiées, {len(points)} points à regarder')


if __name__ == '__main__':
    sys.exit(main())
