"""Les analyses rangées par paquet : l'appli demande un numéro de paquet, jamais le symbole de la société affichée.

Le numéro d'un paquet se calcule deux fois, ici et dans l'appli (src/modules/analyseIA.ts, `numeroPaquet`) : la même liste
(tests/donnees/numeros-paquets.json) est vérifiée des deux côtés. Changer le calcul d'un côté seulement cacherait des analyses.
"""
import json
import os
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, os.path.join(RACINE, 'ia'))
import decouper as d  # noqa: E402


def analyse(texte, **plus):
    return {'fait': texte, 'paie': 'Des clients.', 'date': '2026-12-10', **plus}


def preparer(tmp_path, monkeypatch, societes):
    (tmp_path / 'analyses-ia.json').write_text(json.dumps({'modele': 'claude-x', 'source': 'IA', 'societes': societes}), encoding='utf-8')
    monkeypatch.setattr(d, 'RACINE', str(tmp_path))
    monkeypatch.setattr(d, 'DOSSIER', str(tmp_path / 'analyses'))
    monkeypatch.setattr(d, 'DOSSIER_PAQUETS', str(tmp_path / 'analyses-paquets'))


def octets(dossier):
    return {n: open(os.path.join(dossier, n), 'rb').read() for n in sorted(os.listdir(dossier))}


def test_numero_du_paquet_meme_liste_que_l_appli():
    with open(os.path.join(ICI, 'donnees', 'numeros-paquets.json'), encoding='utf-8') as f:
        liste = json.load(f)
    assert len(liste) >= 15
    assert {s: d.numero_paquet(s) for s in liste} == liste
    assert all(0 <= n < d.PAQUETS for n in liste.values())


def test_les_64_paquets_portent_toutes_les_analyses(tmp_path, monkeypatch):
    noms = ['AAPL', 'BRK-B', '7203.T', '000100.KS', 'AI.PA', 'aapl']
    preparer(tmp_path, monkeypatch, {**{s: analyse(f'Texte de {s}.') for s in noms}, 'RIEN': {'inconnue': True}, '../x': analyse('Non.')})
    d.main()
    paquets = octets(tmp_path / 'analyses-paquets')
    assert list(paquets) == [f'{n:02d}.json' for n in range(64)]  # un paquet vide est écrit aussi : son absence ne dit rien
    trouves = {}
    for nom, brut in paquets.items():
        p = json.loads(brut)
        assert set(p) == {'version', 'societes'} and p['version'] == 1
        for s, a in p['societes'].items():
            assert nom == f'{d.numero_paquet(s):02d}.json'
            trouves[s] = a
    assert sorted(trouves) == sorted(noms)
    for s in noms:  # la même analyse que le petit fichier, que lisent les versions déjà installées
        assert trouves[s] == json.loads((tmp_path / 'analyses' / f'{s}.json').read_text(encoding='utf-8'))


def test_memes_donnees_memes_octets_quel_que_soit_l_ordre(tmp_path, monkeypatch):
    noms = [f'S{i}.PA' for i in range(300)]
    preparer(tmp_path, monkeypatch, {s: analyse(f'Texte de {s}.') for s in noms})
    d.main()
    avant = octets(tmp_path / 'analyses-paquets')
    dates = {n: os.stat(tmp_path / 'analyses-paquets' / n).st_mtime_ns for n in avant}
    preparer(tmp_path, monkeypatch, {s: analyse(f'Texte de {s}.') for s in reversed(noms)})
    d.main()
    assert octets(tmp_path / 'analyses-paquets') == avant
    assert {n: os.stat(tmp_path / 'analyses-paquets' / n).st_mtime_ns for n in avant} == dates  # rien n'est réécrit


def test_une_societe_retiree_quitte_son_paquet_et_un_vieux_fichier_disparait(tmp_path, monkeypatch):
    preparer(tmp_path, monkeypatch, {'AAPL': analyse('Un.'), 'MSFT': analyse('Deux.')})
    d.main()
    (tmp_path / 'analyses-paquets' / '64.json').write_text('{}')
    preparer(tmp_path, monkeypatch, {'MSFT': analyse('Deux.')})
    d.main()
    paquets = octets(tmp_path / 'analyses-paquets')
    assert len(paquets) == 64 and '64.json' not in paquets
    assert json.loads(paquets[f'{d.numero_paquet("AAPL"):02d}.json'])['societes'].get('AAPL') is None
    assert not (tmp_path / 'analyses' / 'AAPL.json').exists()


def test_les_paquets_du_depot_disent_la_meme_chose_que_les_petits_fichiers():
    """Les fichiers publiés : chaque analyse est dans son paquet, une seule fois, mot pour mot."""
    petits = {n[:-5] for n in os.listdir(os.path.join(RACINE, 'analyses')) if n.endswith('.json')}
    vus = set()
    for n in range(d.PAQUETS):
        with open(os.path.join(RACINE, 'analyses-paquets', f'{n:02d}.json'), encoding='utf-8') as f:
            societes = json.load(f)['societes']
        for s, a in societes.items():
            assert d.numero_paquet(s) == n and s not in vus
            vus.add(s)
            with open(os.path.join(RACINE, 'analyses', f'{s}.json'), encoding='utf-8') as f:
                assert json.load(f) == a
    assert vus == petits


def test_le_robot_publie_les_paquets():
    with open(os.path.join(RACINE, '.github', 'workflows', 'analyses-ia.yml'), encoding='utf-8') as f:
        ligne = next(x for x in f if 'git add -A' in x)
    assert 'analyses-paquets' in ligne.split() and 'analyses' in ligne.split()
