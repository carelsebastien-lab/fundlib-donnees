"""Le contrôle de la semaine signale les sociétés européennes publiées avec leurs comptes précédents (rapport non lu)."""
import os, sys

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
    (tmp_path / 'analyses' / 'AAPL.json').write_text('{}')
    assert v.points_paquets() == []
    (tmp_path / 'analyses' / 'MSFT.json').write_text('{}')
    assert v.points_paquets() == ['`analyses-paquets/` : 1 analyse(s) rangée(s), 2 petit(s) fichier(s) dans `analyses/`']
    (tmp_path / 'analyses' / 'MSFT.json').unlink()
    (dossier / f'{(numero + 1) % 64:02d}.json').write_text('{"version":1,"societes":{"AAPL":{}}}')
    (dossier / f'{(numero + 2) % 64:02d}.json').write_text('{abîmé')
    (dossier / f'{(numero + 3) % 64:02d}.json').unlink()
    points = '\n'.join(v.points_paquets())
    assert '1 paquet(s) absent(s) ou illisible(s)' not in points and '2 paquet(s) absent(s) ou illisible(s)' in points
    assert '1 analyse(s) dans le mauvais paquet' in points
