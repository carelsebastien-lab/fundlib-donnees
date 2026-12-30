"""Les sociétés étrangères qui déposent leurs comptes à la SEC, rangées sous leur symbole d'origine (29/12/2026) : comptes-deux-places.json.

SAP, Novartis, Toyota ou la Banque Royale du Canada sont dans comptes-us.json sous leur symbole de New York (SAP, NVS, TM, RY). Dans l'appli, on les
tient ou on les cherche sous celui de leur place (SAP.DE, NOVN.SW, 7203.T, RY.TO). Ce fichier fait le lien ; les comptes sont recopiés tels quels, sauf le nombre d'actions (`actions_m`), vide sous le
symbole de New York et rempli ici en actions d'origine, prouvé année par année (actions_deux_places.py, 30/12/2026).

La table edgar/deux-places.tsv est relue à la main, une société par ligne : même société, jamais un nom qui ressemble (Merck KGaA n'est pas Merck & Co.,
Orion (Corée) n'est pas Orion S.A., UBS Group est UBS et non AMUB). Le lien tient au numéro CIK : un symbole de New York peut changer.

Une société que comptes-europe.json donne déjà n'est pas prise ici : ses comptes viennent de son rapport européen.

    python3 edgar/construire_deux_places.py        # après construire_comptes_us.py et construire_comptes_etrangers.py
"""
import csv
import json
import os
import sys
import zipfile
from datetime import date

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, ICI)
import actions_deux_places as actions  # noqa: E402
from construire_comptes_us import ARCHIVE, telecharger  # noqa: E402
FICHIER = 'comptes-deux-places.json'
SOURCE = 'SEC EDGAR, comptes annuels publics de sociétés étrangères cotées aussi à New York (20-F, 40-F, 10-K), rangés sous leur symbole d\'origine'
PERTE = 0.02  # au-delà de 2 % de sociétés en moins (ou de sociétés avec actions), rien n'est écrit
PERTE_CASES = 0.05  # ni au-delà de 5 % d'exercices avec actions en moins


def lire_table(chemin):
    with open(chemin, encoding='utf-8', newline='') as f:
        lignes = list(csv.DictReader(f, delimiter='\t'))
    for champ in ('symbole', 'cik'):
        vus = [l[champ] for l in lignes]
        if doubles := sorted({x for x in vus if vus.count(x) > 1}):
            raise SystemExit(f'deux-places.tsv : {champ} écrit deux fois ({", ".join(doubles)})')
    return lignes


def archive_des_faits():
    """cik -> ses « companyfacts », dans l'archive que le robot vient de télécharger pour les comptes américains."""
    archive = zipfile.ZipFile(telecharger(ARCHIVE, 'companyfacts.zip'))

    def lire(cik):
        try:
            return json.loads(archive.read(f'CIK{cik:010d}.json'))
        except KeyError:
            return {}
    return lire


def construire(us, europe, table, faits=None, spec=None):
    """({symbole d'origine: ses comptes}, [ce qui n'a pas pu l'être]). `faits` : cik -> companyfacts, pour le nombre d'actions ; sans lui, vide."""
    par_cik = {s['cik']: (symbole, s) for symbole, s in us['societes'].items() if s.get('cik')}
    i = us.get('colonnes', []).index('actions_m') if 'actions_m' in us.get('colonnes', []) else None
    i_net = us.get('colonnes', []).index('net_m') if 'net_m' in us.get('colonnes', []) else None
    sortie, absentes, non_datees, per_faux = {}, [], [], []
    for l in table:
        if l['symbole'] in europe:
            continue
        if not (trouvee := par_cik.get(int(l['cik']))):
            absentes.append(l['symbole'])
            continue
        symbole, s = trouvee
        exercices = [list(e) for e in s['exercices']]
        lignes = (spec or {}).get(l['symbole'], ())
        if faits and i is not None:
            nombres, details, vues = actions.actions_societe(faits(s['cik']), s['cik'], s['devise'], [e[0] for e in exercices], lignes)
            # une division que les rapports montrent sans qu'une ligne en donne le jour : à lire, elle n'est pas publiée
            connues = [x['date'] for x in actions.divisions_publiees(lignes)]
            non_datees += [f'{l["symbole"]} (x{k:g}, rapport du {d})' for d, k in vues if d >= exercices[0][0] and not any(0 <= (date.fromisoformat(d) - date.fromisoformat(j[:7] + '-01')).days <= 550 for j in connues)]
            for e, n, x in zip(exercices, nombres, details):
                if n is not None and i_net is not None and not actions.per_juste(e[i_net], n, x['par_action']):
                    per_faux.append(f'{l["symbole"]} {e[0]}')
                    n = None
                e[i] = n
        sortie[l['symbole']] = {'nom': l['nom'], 'cik': s['cik'], 'new_york': symbole, 'devise': s['devise'], 'exercices': exercices}
        if divisions := actions.divisions_publiees(lignes):
            sortie[l['symbole']]['divisions'] = divisions
    if non_datees:
        print(f'divisions vues dans les rapports, sans ligne « division » : {", ".join(non_datees)}')
    if per_faux:
        print(f'nombre d\'actions vidé, le PER serait faux (net_m loin du bénéfice par action publié) : {", ".join(per_faux)}')
    return dict(sorted(sortie.items())), absentes


def avec_actions(societes, colonnes):
    """(sociétés qui ont au moins un nombre d'actions, cases remplies)."""
    if 'actions_m' not in colonnes:
        return 0, 0
    i = colonnes.index('actions_m')
    cases = [sum(e[i] is not None for e in s.get('exercices', [])) for s in societes.values()]
    return sum(c > 0 for c in cases), sum(cases)


def main():
    def lire(nom):
        chemin = os.path.join(RACINE, nom)
        if not os.path.exists(chemin):
            return {'societes': {}}
        with open(chemin, encoding='utf-8') as f:
            return json.load(f)
    us, europe, publie = lire('comptes-us.json'), lire('comptes-europe.json')['societes'], lire(FICHIER)
    avant = publie['societes']
    spec = actions.lire_specifications(os.path.join(RACINE, 'edgar', 'deux-places-actions.tsv'))
    sortie, absentes = construire(us, europe, lire_table(os.path.join(RACINE, 'edgar', 'deux-places.tsv')), archive_des_faits(), spec)
    attendues = [s for s in avant if s not in europe]  # passée dans le fichier européen, elle n'est pas perdue
    if len(sortie) < len(attendues) * (1 - PERTE):
        raise SystemExit(f'{FICHIER} : {len(sortie)} sociétés au lieu de {len(attendues)}, rien n\'est écrit')
    restees = {s: v for s, v in avant.items() if s not in europe}
    (soc_avant, cases_avant), (soc, cases) = avec_actions(restees, publie.get('colonnes', [])), avec_actions(sortie, us['colonnes'])
    if soc < soc_avant * (1 - PERTE) or cases < cases_avant * (1 - PERTE_CASES):
        raise SystemExit(f'{FICHIER} : nombre d\'actions pour {soc} sociétés ({cases} exercices) au lieu de {soc_avant} ({cases_avant}), rien n\'est écrit')
    with open(os.path.join(RACINE, FICHIER), 'w', encoding='utf-8') as f:
        json.dump({'source': SOURCE, 'prepare_le': us['prepare_le'], 'colonnes': us['colonnes'], 'societes': sortie}, f, ensure_ascii=False, separators=(',', ':'))
    print(f'{FICHIER} : {len(sortie)} sociétés, dont {soc} avec un nombre d\'actions ({cases} exercices)'
          + (f' ; sans comptes à New York : {", ".join(absentes)}' if absentes else ''))


if __name__ == '__main__':
    main()
