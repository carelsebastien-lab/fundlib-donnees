"""Le Portefeuille Fundlib tel qu'il est publié. Ces tests lisent le vrai fichier : ils ne sont pas dans le passage du soir
(.github/workflows/indice-quotidien.yml), qu'une révision ou une division d'actions ne doit jamais arrêter."""
import json, os, re, shutil, subprocess, sys
from datetime import date

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(RACINE, 'indice'), os.path.join(RACINE, 'outils')]
import niveau_quotidien as nq  # noqa: E402
import portefeuille_fundlib as pf  # noqa: E402
import verifier_donnees as v  # noqa: E402


def test_le_fichier_publie_et_les_jours_fermes_du_depot():
    p = json.load(open(os.path.join(RACINE, 'portefeuille-fundlib.json')))
    fermes = nq.lire_fermes()
    assert {nq.place(x['symbole']) for x in p['revisions'][-1]['composition']} <= set(fermes)
    for jours in fermes.values():
        assert jours == sorted(set(jours)) and all(date.fromisoformat(j).weekday() < 5 for j in jours)
    assert v.points_niveaux(p) == []


def test_une_revision_une_division_ou_une_nouvelle_liste_n_arretent_pas_le_passage_du_soir(tmp_path):
    for d in ('ia', 'indice', 'tests', 'outils'):
        shutil.copytree(os.path.join(RACINE, d), tmp_path / d, ignore=shutil.ignore_patterns('__pycache__'))
    # janvier : une seconde révision, une division inscrite depuis, et une liste de fermetures renouvelée, sans 2026
    p = json.load(open(os.path.join(RACINE, 'portefeuille-fundlib.json')))
    composition = [{**x, 'poids': 0.05, 'parts': (x['parts'] or 1) * 1.1} for x in p['revisions'][-1]['composition']]
    p['revisions'].append({**p['revisions'][-1], 'date': '2027-01-04', 'niveau': 104.0, 'composition': composition})
    nq.diviser(p, composition[0]['symbole'], 2, date(2027, 1, 12))
    p['niveaux'] = [['2026-12-11', 100.0], ['2027-01-04', 104.0]]
    fermes = json.load(open(pf.FERMES))
    for x in fermes['places'].values():
        x['jours'] = [j for j in x['jours'] if j >= '2027-02']
    (tmp_path / 'indice' / 'jours-fermes.json').write_text(json.dumps(fermes))
    (tmp_path / 'portefeuille-fundlib.json').write_text(json.dumps(p))
    # la commande de l'étape « Tester la règle avant de s'en servir »
    chemin = os.path.join(RACINE, '.github', 'workflows', 'indice-quotidien.yml')
    if not os.path.exists(chemin):
        pytest.skip('les workflows ne sont pas dans cette copie du dépôt')
    workflow = open(chemin, encoding='utf-8').read()
    fichiers = re.search(r'python3 -m pytest -q -p no:cacheprovider (.+)', workflow)[1].split()
    r = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', *fichiers], cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-1500:]
