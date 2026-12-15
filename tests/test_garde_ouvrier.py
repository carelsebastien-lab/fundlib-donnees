"""Tests du garde de l'ouvrier « manques » (données inventées).    python3 -m pytest -q tests/test_garde_ouvrier.py"""
import os, sys

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RACINE, 'outils'))
import garde_ouvrier as g


def test_chemins_permis():
    for c in ['esef/construire_comptes_europe.py', 'esef/societes-europe.csv', 'edgar/codes-google-corriges.tsv',
              'tests/donnees/x.json', 'comptes_communs.py', 'ouvriers/journal-manques.md']:
        assert g.chemin_permis(c), c
    for c in ['.github/workflows/ouvrier-manques.yml', 'ouvriers/manques.md', 'outils/garde_ouvrier.py',
              'comptes-us.json', 'manques-europe.json', 'LISEZMOI.md', '../esef/x.py', 'esef/../outils/x.py',
              '/esef/x.py', '', 'esef']:
        assert not g.chemin_permis(c), c


def test_robots_a_relancer():
    assert g.robots_a_relancer(['esef/a.py', 'tests/t.py']) == ['comptes-europe.yml']
    assert g.robots_a_relancer(['comptes_communs.py']) == ['comptes-europe.yml', 'comptes-us.yml']
    assert g.robots_a_relancer(['monde/m.py', 'edgar/e.py']) == ['comptes-us.yml', 'fiches-monde.yml']
    assert g.robots_a_relancer(['tests/t.py', 'ouvriers/journal-manques.md']) == []
    assert g.robots_a_relancer(['esef/a.py', 'esef/b.py', 'comptes_communs.py']) == ['comptes-europe.yml', 'comptes-us.yml']


def test_renommage_hors_permis_refuse():
    r = g.analyser(['esef/a.py', 'outils/b.py'])
    assert r['accepte'] is False
    assert any('outils/b.py' in m for m in r['refus'])


def test_secret_refuse_sans_valeur():
    secret = 'Nom nom@exemple.fr'
    r = g.analyser(['esef/x.py'], '+++ b/esef/x.py\n+ua = "Nom nom@exemple.fr"\n', [secret])
    assert r['accepte'] is False
    assert r['refus']
    assert not any('nom@exemple.fr' in m for m in r['refus'])
    r = g.analyser(['esef/x.py'], '+cle = "sk-ant-abc"')
    assert r['accepte'] is False
    r = g.analyser(['esef/x.py'], '-ua = "Nom nom@exemple.fr"', [secret])
    assert r['accepte'] is True and r['refus'] == []


def test_secrets_vides_ignores_et_ligne_d_en_tete_ignoree():
    assert g.secrets_dans_le_diff('+ligne\n', ['', '   ']) == []
    entete = 'diff --git a/x b/x\n--- a/x\n+++ b/Nom nom@exemple.fr\n@@ -0,0 +1 @@\n+ligne\n'
    assert g.secrets_dans_le_diff(entete, ['Nom nom@exemple.fr']) == []


def test_rien():
    assert g.analyser([]) == {'rien': True, 'accepte': False, 'refus': [], 'robots': []}


def test_consigne_protegee():
    assert g.analyser(['ouvriers/manques.md', 'esef/a.py'])['accepte'] is False


def test_changement_permis_accepte_et_robots_meme_si_refus():
    r = g.analyser(['esef/a.py'])
    assert r == {'rien': False, 'accepte': True, 'refus': [], 'robots': ['comptes-europe.yml']}
    assert g.analyser(['esef/a.py', '.github/x.yml'])['robots'] == ['comptes-europe.yml']


def test_ligne_ajoutee_commencant_par_plus_plus_est_vue():
    d = 'diff --git a/esef/x.py b/esef/x.py\n--- a/esef/x.py\n+++ b/esef/x.py\n@@ -0,0 +1 @@\n+++Nom nom@exemple.fr\n'
    assert g.secrets_dans_le_diff(d, ['Nom nom@exemple.fr'])
    d2 = d.replace('Nom nom@exemple.fr', 'sk-ant-abc')
    assert g.secrets_dans_le_diff(d2, [])


def test_secret_avec_espaces_ou_saut_de_ligne_final():
    assert g.secrets_dans_le_diff('+ua = "Nom nom@exemple.fr"\n', ['Nom nom@exemple.fr\n'])
    assert g.secrets_dans_le_diff('+b\n', ['a\nb\n'])


def test_dotfiles_refuses():
    for c in ['esef/.gitattributes', '.gitattributes', 'tests/donnees/.x', 'edgar/.hidden/a.py']:
        assert not g.chemin_permis(c), c


def test_chemin_secret_masque_dans_le_refus():
    r = g.analyser(['outils/Nom nom@exemple.fr.py', 'outils/sk-ant-zzz.py'], '', ['Nom nom@exemple.fr'])
    assert r['accepte'] is False
    texte = '\n'.join(r['refus'])
    assert 'nom@exemple.fr' not in texte and 'sk-ant-' not in texte


def test_chemin_long_ou_avec_retour_ligne_nettoye():
    r = g.analyser(['outils/' + 'a' * 500, 'outils/x\n- injecte'])
    for m in r['refus']:
        assert '\n' not in m and len(m) < 200


# --- main() sur un vrai dépôt temporaire ---

import subprocess


def _git(cwd, *a):
    subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@exemple.fr', *a], cwd=cwd, check=True,
                   capture_output=True)


def _depot(tmp_path):
    _git(tmp_path, 'init', '-q')
    (tmp_path / 'esef').mkdir()
    (tmp_path / 'esef' / 'a.py').write_text('x = 1\n' * 20)
    _git(tmp_path, 'add', '-A')
    _git(tmp_path, 'commit', '-q', '-m', 'i')
    return tmp_path


def _lancer(tmp_path, monkeypatch, ua='Nom nom@exemple.fr'):
    sortie = tmp_path / 'sortie.txt'
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('GITHUB_OUTPUT', str(sortie))
    monkeypatch.setenv('EDGAR_UA', ua)
    assert g.main() == 0
    valeurs = dict(l.split('=', 1) for l in sortie.read_text().splitlines())
    refus = (tmp_path / '.ouvrier' / 'refus.md').read_text()
    return valeurs, refus


def test_main_renommage_hors_permis(tmp_path, monkeypatch):
    d = _depot(tmp_path)
    (d / 'outils').mkdir()
    _git(d, 'mv', 'esef/a.py', 'outils/a.py')
    _git(d, 'add', '-A')
    v, refus = _lancer(d, monkeypatch)
    assert v['accepte'] == 'non' and v['rien'] == 'non'
    assert 'outils/a.py' in refus


def test_main_secret_et_gitattributes(tmp_path, monkeypatch):
    d = _depot(tmp_path)
    (d / 'esef' / 'b.py').write_text('ua = "Nom nom@exemple.fr"\n')
    (d / 'esef' / '.gitattributes').write_text('* -diff\n')
    _git(d, 'add', '-A')
    v, refus = _lancer(d, monkeypatch)
    assert v['accepte'] == 'non'
    assert 'nom@exemple.fr' not in refus


def test_main_secret_seul_dans_fichier_binaire_vu(tmp_path, monkeypatch):
    d = _depot(tmp_path)
    (d / 'esef' / 'b.bin').write_bytes(b'\x00\x01Nom nom@exemple.fr\x00\n')
    _git(d, 'add', '-A')
    v, refus = _lancer(d, monkeypatch)
    assert v['accepte'] == 'non' and 'nom@exemple.fr' not in refus


def test_main_accepte_nom_non_ascii(tmp_path, monkeypatch):
    d = _depot(tmp_path)
    (d / 'esef' / 'société.csv').write_text('a;b\n')
    _git(d, 'add', '-A')
    v, refus = _lancer(d, monkeypatch)
    assert v == {'rien': 'non', 'accepte': 'oui', 'robots': 'comptes-europe.yml'}
    assert refus == ''


def test_main_rien(tmp_path, monkeypatch):
    d = _depot(tmp_path)
    v, _ = _lancer(d, monkeypatch)
    assert v['rien'] == 'oui' and v['accepte'] == 'non'


def test_main_erreur_git_refuse_sans_planter(tmp_path, monkeypatch):
    # hors dépôt Git : git échoue
    v, refus = _lancer(tmp_path, monkeypatch)
    assert v['accepte'] == 'non'
    assert 'git' in refus.lower()


def test_main_renommage_depuis_hors_permis_vers_permis(tmp_path, monkeypatch):
    """Sans --no-renames, git ne listerait que le nouveau chemin (permis) : l'ancien doit compter aussi."""
    d = _depot(tmp_path)
    (d / 'outils').mkdir()
    (d / 'outils' / 'a.py').write_text('y = 2\n' * 20)
    _git(d, 'add', '-A')
    _git(d, 'commit', '-q', '-m', 'outil')
    _git(d, 'mv', '-f', 'outils/a.py', 'esef/c.py')
    v, refus = _lancer(d, monkeypatch)
    assert v['accepte'] == 'non'
    assert 'outils/a.py' in refus
