"""Le contrôle de la semaine signale les sociétés européennes publiées avec leurs comptes précédents (rapport non lu)."""
import json, os, sys
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'outils'))
import verifier_donnees as v  # noqa: E402


def test_societes_gardees_signalees():
    d = {'societes': {'TSCO.L': {'non_relu': ['2026-02-28'], 'exercices': []}, 'WPP.L': {'exercices': []}}}
    points = v.points_rapports_non_lus('comptes-europe.json', d)
    assert len(points) == 1 and 'TSCO.L' in points[0] and '1 société' in points[0]
    assert v.points_rapports_non_lus('comptes-europe.json', {'societes': {'WPP.L': {'exercices': []}}}) == []


def test_controle_du_lundi_branche_sur_non_relu(tmp_path, monkeypatch):
    (tmp_path / 'comptes-europe.json').write_text(
        '{"prepare_le": "2026-12-12", "colonnes": [], "societes": {"TSCO.L": {"non_relu": ["2026-02-28"], "exercices": []}}}')
    monkeypatch.setattr(v, 'RACINE', str(tmp_path))
    monkeypatch.setattr(v.subprocess, 'run', lambda *a, **k: type('R', (), {'stdout': '[]'})())
    v.main()
    assert 'TSCO.L' in (tmp_path / 'controle.md').read_text()


def test_sans_ligne_signale_comme_probleme_de_lecture_pas_de_relance():
    d = {'societes': {'ULVR.L': {'sans_ligne': ['2026-02-12'], 'exercices': []}, 'TSCO.L': {'non_relu': ['2026-02-28'], 'exercices': []}}}
    points = v.points_rapports_non_lus('comptes-europe.json', d)
    relance = [p for p in points if 'relancer le robot' in p]
    lecture = [p for p in points if 'règles de lecture' in p]
    assert len(relance) == 1 and 'TSCO.L' in relance[0] and 'ULVR.L' not in relance[0]
    assert len(lecture) == 1 and 'ULVR.L' in lecture[0] and 'TSCO.L' not in lecture[0]


def test_paquets_d_analyses_controles(tmp_path, monkeypatch):
    monkeypatch.setattr(v, 'RACINE', str(tmp_path))
    dossier = tmp_path / 'analyses-paquets'
    (tmp_path / 'analyses').mkdir()
    assert v.points_paquets() == ['`analyses-paquets/` : absent (relancer `python3 ia/decouper.py`)']
    dossier.mkdir()
    for n in range(v.PAQUETS):
        (dossier / f'{n:02d}.json').write_text('{"version":1,"societes":{}}')
    numero = v.numero_paquet('AAPL')
    (dossier / f'{numero:02d}.json').write_text('{"version":1,"societes":{"AAPL":{"fait":"Des téléphones."}}}')
    petit = tmp_path / 'analyses' / 'AAPL.json'
    petit.write_text('{"fait":"Des téléphones."}')
    assert v.points_paquets() == []
    # un paquet resté à l'ancien texte : autant d'analyses des deux côtés, et pourtant l'appli lirait le vieux
    petit.write_text('{"fait":"Des téléphones et des services."}')
    assert v.points_paquets() == ['`analyses-paquets/` : 1 analyse(s) différente(s) de leur petit fichier dans `analyses/` (relancer `python3 ia/decouper.py`)']
    petit.write_text('{abîmé')
    assert '1 analyse(s) différente(s)' in v.points_paquets()[0]
    petit.write_text('{"fait":"Des téléphones."}')
    (tmp_path / 'analyses' / 'MSFT.json').write_text('{}')
    assert v.points_paquets() == ['`analyses-paquets/` : 1 analyse(s) rangée(s), 2 petit(s) fichier(s) dans `analyses/`']
    (tmp_path / 'analyses' / 'MSFT.json').unlink()
    (dossier / f'{(numero + 1) % 64:02d}.json').write_text('{"version":1,"societes":{"AAPL":{}}}')
    (dossier / f'{(numero + 2) % 64:02d}.json').write_text('{abîmé')
    (dossier / f'{(numero + 3) % 64:02d}.json').unlink()
    points = '\n'.join(v.points_paquets())
    assert '1 paquet(s) absent(s) ou illisible(s)' not in points and '2 paquet(s) absent(s) ou illisible(s)' in points
    assert '1 analyse(s) dans le mauvais paquet' in points


def test_une_analyse_remplacee_par_une_autre_se_voit(tmp_path, monkeypatch):
    monkeypatch.setattr(v, 'RACINE', str(tmp_path))
    (tmp_path / 'analyses').mkdir()
    (tmp_path / 'analyses-paquets').mkdir()
    for n in range(v.PAQUETS):
        (tmp_path / 'analyses-paquets' / f'{n:02d}.json').write_text('{"version":1,"societes":{}}')
    (tmp_path / 'analyses-paquets' / f'{v.numero_paquet("AAPL"):02d}.json').write_text('{"version":1,"societes":{"AAPL":{}}}')
    (tmp_path / 'analyses' / 'MSFT.json').write_text('{}')
    assert '1 analyse(s) différente(s)' in '\n'.join(v.points_paquets())


def cours(**autres):
    lignes = {f'S{i}': ['2026-11-27', 10.0, 1000.0 if i % 2 else None, 15.0 if i % 3 == 0 else None, '2025-12-31' if i % 3 == 0 else None] for i in range(4500)}
    return dict({'prepare_le': '2026-12-24', 'seance': '2026-11-27', 'colonnes': ['date', 'cours', 'capitalisation_m', 'per', 'exercice'], 'societes': lignes}, **autres)


def test_clotures_americaines_controlees():
    jour = date(2026, 12, 28)
    assert v.points_cours(cours(), jour) == []
    faux = {'A': ['2026-11-30', 10.0, None, None, None],     # après la séance du fichier
            'B': ['2026-10-01', 10.0, None, None, None],     # plus de 45 jours avant la préparation
            'C': ['2026-11-27', 0, None, None, None], 'D': ['2026-11-27', 10.0, -5, None, None], 'E': ['2026-11-27', 10.0, 1e8, None, None],
            'F': ['2026-11-27', 10.0, None, 0.5, '2025-12-31'], 'G': ['2026-11-27', 10.0, None, None], 'H': ['27/11/2026', 10.0, None, None, None],
            'I': ['2026-11-27', '10', None, None, None],
            'J': ['2026-11-27', 10.0, None, 15.0, None],            # un PER sans son exercice
            'K': ['2026-11-27', 10.0, None, None, '2025-12-31'],    # un exercice sans PER
            'L': ['2026-11-27', 10.0, None, 15.0, '2026-12-31'],    # clos après la séance
            'M': ['2026-11-27', 10.0, None, 15.0, '2024-12-31'],    # trop ancien
            'N': ['2026-11-27', 10.0, None, 15.0, '2025']}
    point, = v.points_cours(cours(societes=dict(cours()['societes'], **faux)), jour)
    assert '14 ligne(s)' in point and 'A, B, C' in point
    assert 'colonnes' in v.points_cours(cours(colonnes=['date', 'cours']), jour)[0]
    assert 'il y a 46 jours' in v.points_cours(cours(), date(2027, 1, 12))[0]  # la SEC n'a rien publié, ou le robot ne passe plus
    vides = {s: l[:2] + [None, None, None] for s, l in cours()['societes'].items()}
    assert '0 capitalisation' in v.points_cours(cours(societes=vides), jour)[0]
    assert 'séance' in v.points_cours(cours(seance=None), jour)[0]


def test_controle_du_lundi_branche_sur_les_clotures(tmp_path, monkeypatch):
    (tmp_path / 'cours-us.json').write_text(json.dumps(cours(seance='2026-01-02')))
    monkeypatch.setattr(v, 'RACINE', str(tmp_path))
    monkeypatch.setattr(v.subprocess, 'run', lambda *a, **k: type('R', (), {'stdout': '[]'})())
    v.main()
    texte = (tmp_path / 'controle.md').read_text()
    assert '`cours-us.json` : séance du 2026-01-02' in texte and 'cours-us.yml' in v.ROBOTS


def test_points_a_verifier_en_retard(tmp_path, monkeypatch):
    fichier = tmp_path / 'a-verifier.json'
    monkeypatch.setattr(v.verifier_comptes, 'SORTIE', str(fichier))
    assert 'absent' in v.points_a_verifier(date(2026, 12, 28))[0]
    fichier.write_text(json.dumps({'points': [{'symbole': 'A', 'vu_le': '2026-12-21'}, {'symbole': 'B', 'vu_le': '2026-12-20'}]}))
    assert v.points_a_verifier(date(2026, 12, 27)) == []
    points = v.points_a_verifier(date(2026, 12, 28))
    assert len(points) == 1 and '1 point' in points[0] and '(B)' in points[0]


def economie(dossier, pays=40, annee='2025', mois_de_prix=('2026-10', 2)):
    """Des budgets et des prix d'exemple, de la bonne forme."""
    un = {'monnaie': 'EUR', 'totaux': {annee: {'dette': 1, 'pib': 1, 'habitants': 1}}, **{x: {'parts': ['a', 'b'], 'annees': {annee: [1, 2]}} for x in ('depenses', 'recettes')}}
    codes = ['FR', 'DE', 'US'] + [f'X{i}' for i in range(pays - 3)]
    (dossier / 'budgets.json').write_text(json.dumps({'pays': {c: un for c in codes}}))
    (dossier / 'budgets-details').mkdir(exist_ok=True)
    (dossier / 'budgets-details' / 'FR.json').write_text('{"pays":"FR","details":{"a":{}}}')
    debut, n = mois_de_prix
    (dossier / 'matieres.json').write_text(json.dumps({c: {'debut': debut, 'valeurs': [1.0] * n + [None]} for c in v.MATIERES}))


def test_budgets_et_matieres_controles(tmp_path, monkeypatch):
    monkeypatch.setattr(v, 'RACINE', str(tmp_path))
    jour = date(2026, 12, 29)
    assert v.points_economie(jour, None) == []                                        # rien encore publié : pas de défaut
    assert len(v.points_economie(jour, date(2026, 12, 23))) == 2                      # le robot a réussi : les deux fichiers doivent être là
    economie(tmp_path)
    assert v.points_economie(jour, date(2026, 12, 23)) == []
    assert 'aucun passage réussi' in v.points_economie(jour, date(2026, 12, 18))[0]
    assert v.points_matieres(date(2027, 2, 8)) == []                                  # dernier prix : novembre ; 70 jours après le 30/11
    assert len(v.points_matieres(date(2027, 2, 9))) == len(v.MATIERES) and '2026-11' in v.points_matieres(date(2027, 2, 9))[0]
    economie(tmp_path, pays=37, annee='2022')
    texte = '\n'.join(v.points_budgets(jour))
    assert '37 pays' in texte and 'FR, depenses : dernière année 2022' in texte and 'US, recettes' in texte
    economie(tmp_path)
    d = json.loads((tmp_path / 'budgets.json').read_text())
    for p in d['pays'].values():
        p['totaux'] = {'2025': {'pib': 1, 'habitants': 1}}
    (tmp_path / 'budgets.json').write_text(json.dumps(d))
    texte = '\n'.join(v.points_budgets(jour))
    assert 'dette récente pour 0 pays' in texte and 'FR, aucune dette' in texte and 'pib' not in texte
    economie(tmp_path)
    d = json.loads((tmp_path / 'budgets.json').read_text())
    d['gardees'] = {'totaux.pib': {'FR': ['2024', '2025']}}
    (tmp_path / 'budgets.json').write_text(json.dumps(d))
    point, = v.points_budgets(jour)
    assert 'totaux.pib, 2 valeur(s) gardée(s)' in point and 'FR' in point
    economie(tmp_path)
    (tmp_path / 'budgets-details' / 'ZZ.json').write_text('{"pays":"ZZ","details":{}}')
    assert 'ZZ.json' in v.points_budgets(jour)[0]
    (tmp_path / 'budgets.json').write_text('{"pays":{"FR":{}}}')
    assert 'autre forme' in v.points_budgets(jour)[0]
    (tmp_path / 'matieres.json').write_text('{abîmé')
    assert 'illisible' in v.points_matieres(jour)[0]


def test_controle_du_jour_branche_sur_l_economie(tmp_path, monkeypatch):
    economie(tmp_path, pays=10)
    monkeypatch.setattr(v, 'RACINE', str(tmp_path))
    monkeypatch.setattr(v.subprocess, 'run', lambda *a, **k: type('R', (), {'stdout': '[]'})())
    v.main()
    assert '10 pays' in (tmp_path / 'controle.md').read_text() and 'economie.yml' in v.ROBOTS


def test_les_fichiers_d_economie_publies_passent_le_controle():
    if not os.path.exists(os.path.join(v.RACINE, 'budgets.json')):     # une copie du dépôt sans ces fichiers (essai du passage du soir)
        return
    jour = date(2026, 12, 29)
    assert v.points_budgets(jour) == [] and v.points_matieres(jour) == []
