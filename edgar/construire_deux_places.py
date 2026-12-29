"""Les sociétés étrangères qui déposent leurs comptes à la SEC, rangées sous leur symbole d'origine (29/12/2026) : comptes-deux-places.json.

SAP, Novartis, Toyota ou la Banque Royale du Canada sont dans comptes-us.json sous leur symbole de New York (SAP, NVS, TM, RY). Dans l'appli, on les
tient ou on les cherche sous celui de leur place (SAP.DE, NOVN.SW, 7203.T, RY.TO). Ce fichier fait le lien, sans rien recalculer.

La table edgar/deux-places.tsv est relue à la main, une société par ligne : même société, jamais un nom qui ressemble (Merck KGaA n'est pas Merck & Co.,
Orion (Corée) n'est pas Orion S.A., UBS Group est UBS et non AMUB). Le lien tient au numéro CIK : un symbole de New York peut changer.

Une société que comptes-europe.json donne déjà n'est pas prise ici : ses comptes viennent de son rapport européen.

    python3 edgar/construire_deux_places.py        # après construire_comptes_us.py et construire_comptes_etrangers.py
"""
import csv
import json
import os

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
FICHIER = 'comptes-deux-places.json'
SOURCE = 'SEC EDGAR, comptes annuels publics de sociétés étrangères cotées aussi à New York (20-F, 40-F, 10-K), rangés sous leur symbole d\'origine'
PERTE = 0.02  # au-delà de 2 % de sociétés en moins, rien n'est écrit


def lire_table(chemin):
    with open(chemin, encoding='utf-8', newline='') as f:
        lignes = list(csv.DictReader(f, delimiter='\t'))
    for champ in ('symbole', 'cik'):
        vus = [l[champ] for l in lignes]
        if doubles := sorted({x for x in vus if vus.count(x) > 1}):
            raise SystemExit(f'deux-places.tsv : {champ} écrit deux fois ({", ".join(doubles)})')
    return lignes


def construire(us, europe, table):
    """({symbole d'origine: ses comptes}, [ce qui n'a pas pu l'être])"""
    par_cik = {s['cik']: (symbole, s) for symbole, s in us['societes'].items() if s.get('cik')}
    sortie, absentes = {}, []
    for l in table:
        if l['symbole'] in europe:
            continue
        if not (trouvee := par_cik.get(int(l['cik']))):
            absentes.append(l['symbole'])
            continue
        symbole, s = trouvee
        sortie[l['symbole']] = {'nom': l['nom'], 'cik': s['cik'], 'new_york': symbole, 'devise': s['devise'], 'exercices': s['exercices']}
    return dict(sorted(sortie.items())), absentes


def main():
    def lire(nom):
        chemin = os.path.join(RACINE, nom)
        if not os.path.exists(chemin):
            return {'societes': {}}
        with open(chemin, encoding='utf-8') as f:
            return json.load(f)
    us, europe, avant = lire('comptes-us.json'), lire('comptes-europe.json')['societes'], lire(FICHIER)['societes']
    sortie, absentes = construire(us, europe, lire_table(os.path.join(RACINE, 'edgar', 'deux-places.tsv')))
    attendues = [s for s in avant if s not in europe]  # passée dans le fichier européen, elle n'est pas perdue
    if len(sortie) < len(attendues) * (1 - PERTE):
        raise SystemExit(f'{FICHIER} : {len(sortie)} sociétés au lieu de {len(attendues)}, rien n\'est écrit')
    with open(os.path.join(RACINE, FICHIER), 'w', encoding='utf-8') as f:
        json.dump({'source': SOURCE, 'prepare_le': us['prepare_le'], 'colonnes': us['colonnes'], 'societes': sortie}, f, ensure_ascii=False, separators=(',', ':'))
    print(f'{FICHIER} : {len(sortie)} sociétés' + (f' ; sans comptes à New York : {", ".join(absentes)}' if absentes else ''))


if __name__ == '__main__':
    main()
