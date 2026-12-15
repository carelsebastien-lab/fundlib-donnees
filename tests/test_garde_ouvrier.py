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
    r = g.analyser(['esef/x.csv'], '+++ b/esef/x.csv\n+ua = "Nom nom@exemple.fr"\n', [secret])
    assert r['accepte'] is False
    assert r['refus']
    assert not any('nom@exemple.fr' in m for m in r['refus'])
    r = g.analyser(['esef/x.csv'], '+cle = "sk-ant-abc"')
    assert r['accepte'] is False
    r = g.analyser(['esef/x.csv'], '-ua = "Nom nom@exemple.fr"', [secret])
    assert r['accepte'] is True and r['refus'] == []


def test_adresse_de_edgar_ua_est_un_secret_a_elle_seule():
    # A13 : l'adresse de EDGAR_UA (inventée ici) ne va jamais seule dans le dépôt, un ticket ou un commit
    for ua in ('Essai  garde.essai@exemple.invalid', 'Essai <garde.essai@exemple.invalid>'):
        for ligne in ('+contact = garde.essai@exemple.invalid', '+Contact : GARDE.ESSAI@EXEMPLE.INVALID',
                      '+ua = "Essai garde.essai@exemple.invalid"'):
            motifs = g.secrets_dans_le_diff(ligne + '\n', [ua])
            assert motifs == ['valeur du secret n°1 recopiée dans une ligne ajoutée'], (ua, ligne, motifs)
        # le nom seul n'est pas un secret : il refuserait à tort
        assert g.secrets_dans_le_diff('+Essai est un nom\n', [ua]) == []
        r = g.analyser(['tests/donnees/a.txt'], _diff('tests/donnees/a.txt', ['de garde.essai@exemple.invalid']), [ua])
        assert r['accepte'] is False and not any('exemple.invalid' in m for m in r['refus']), r
        assert g.lieux_des_secrets([], '', 'Titre\nécrire à garde.essai@exemple.invalid\n', [ua]) == ['le compte rendu']
    # N3 : une ponctuation autour de l'adresse dans la valeur (« contact@….invalid. ») n'empêche pas de la voir seule
    for ua in ('Essai garde.essai@exemple.invalid.', 'Essai «garde.essai@exemple.invalid»!',
               'Essai garde.essai@exemple.invalid…'):
        assert g.secrets_dans_le_diff('+écrire à garde.essai@exemple.invalid sans point\n', [ua]), ua
        assert g.lieux_des_secrets([], '', 'contact : garde.essai@exemple.invalid\n', [ua]) == ['le compte rendu'], ua
    # sans adresse : la valeur aux blancs réduits, comme les robots l'envoient (' '.join(ua.split()))
    assert g.secrets_dans_le_diff('+Essai Fundlib Jeton\n', ['Essai  Fundlib\tJeton'])


def test_secrets_vides_ignores_et_ligne_d_en_tete_ignoree():
    assert g.secrets_dans_le_diff('+ligne\n', ['', '   ']) == []
    entete = 'diff --git a/x b/x\n--- a/x\n+++ b/Nom nom@exemple.fr\n@@ -0,0 +1 @@\n+ligne\n'
    assert g.secrets_dans_le_diff(entete, ['Nom nom@exemple.fr']) == []


def test_rien():
    assert g.analyser([]) == {'rien': True, 'accepte': False, 'refus': [], 'robots': []}


def test_consigne_protegee():
    assert g.analyser(['ouvriers/manques.md', 'esef/a.py'])['accepte'] is False


def test_changement_permis_accepte_et_robots_meme_si_refus():
    r = g.analyser(['esef/societes-europe.csv'])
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


# --- changement de code ---
# Le code des robots (.py hors de tests/) n'entre jamais seul : il tourne ensuite avec un jeton d'écriture.
# Un test (tests/*.py) entre seul s'il est petit, sans adresse ni appel au système, avec une liste fermée d'importations.

def _diff(chemin, lignes, mode='100644', retirees=()):
    """Diff « git diff --cached --text » d'un fichier : lignes retirées puis ajoutées."""
    tete = (f'diff --git a/{chemin} b/{chemin}\nnew file mode {mode}\nindex 0000000..1111111\n'
            f'--- a/{chemin}\n+++ b/{chemin}\n@@ -1,{len(retirees)} +1,{len(lignes)} @@\n')
    return tete + ''.join(f'-{l}\n' for l in retirees) + ''.join(f'+{l}\n' for l in lignes)


def _motifs_de_code(r):
    return [m for m in r['refus'] if m.startswith('changement de code à relire : ')]


def test_code_des_robots_n_entre_jamais_seul():
    for chemin in ('esef/construire_comptes_europe.py', 'edgar/construire_comptes_us.py',
                   'monde/construire_fiches_monde.py', 'comptes_communs.py', 'esef/nouveau.py'):
        r = g.analyser([chemin], _diff(chemin, ["    'ifrs-full:InvestmentsGrouped': 'investissements',"]))
        assert r['accepte'] is False and r['refus'] == [f'changement de code à relire : {chemin}'], r
        assert r['robots'], r
    # supprimé, ou changé sans ligne ajoutée (droits du fichier) : toujours du code des robots
    r = g.analyser(['esef/construire_comptes_europe.py'])
    assert r['refus'] == ['changement de code à relire : esef/construire_comptes_europe.py'], r


def test_code_des_robots_refuse_meme_quand_les_mots_ne_le_voient_pas():
    # une espace avant la parenthèse, vars(), noms pleine chasse (Python les normalise), ou du code ordinaire
    for ligne in ["getattr (os, 'sys' 'tem')('x')", "exec ('x')", "vars(os)['sys' 'tem']('x')",
                  "os.__dict__['sys'+'tem']('x')", "x = ｅｘｅｃ('1')", "h = '.g' + 'it/hooks/pre-commit'",
                  "urllib.request.urlretrieve('ht' + 'tps://x', h)", 'os.chmod(h, 0o755)']:
        r = g.analyser(['esef/construire_comptes_europe.py'], _diff('esef/construire_comptes_europe.py', [ligne]))
        assert r['accepte'] is False, (ligne, r)
        assert r['refus'] == ['changement de code à relire : esef/construire_comptes_europe.py'], (ligne, r)


def test_tables_et_tests_entrent_seuls_mais_pas_le_code_qui_les_accompagne():
    # une ligne corrigée (même clé) dans la base, un test : ils entrent seuls
    d = (_diff('esef/societes-europe.csv', ['ASML;ASML Holding;Netherlands'], retirees=['ASML;ASML;Netherlands'])
         + _diff('tests/test_comptes_europe.py', ['def test_investissements_regroupes():',
                                                   "    assert lire_extrait('regroupes') == 12.5  # important"]))
    r = g.analyser(['esef/societes-europe.csv', 'tests/test_comptes_europe.py'], d)
    assert r['accepte'] is True and r['refus'] == [], r
    r = g.analyser(['esef/societes-europe.csv', 'tests/test_comptes_europe.py', 'esef/construire_comptes_europe.py'],
                   d + _diff('esef/construire_comptes_europe.py', ['SEUIL = 0.5']))
    assert r['accepte'] is False and r['refus'] == ['changement de code à relire : esef/construire_comptes_europe.py']


def _refuse_pour(ligne, regle, chemin='tests/test_comptes_europe.py'):
    r = g.analyser([chemin], _diff(chemin, ['x = 1', ligne]))
    motifs = _motifs_de_code(r)
    assert r['accepte'] is False and motifs, (ligne, r)
    assert any(chemin in m and regle in m for m in motifs), (ligne, motifs)
    return motifs


def test_code_refuse_adresse_web():
    for ligne in ['URL = "https://exfil.exemple/collecte"', "BASE = 'http://exemple.org'", 'U = "HTTPS://X.Y"']:
        motifs = _refuse_pour(ligne, 'une adresse web')
        assert not any('exfil' in m or 'exemple.org' in m for m in motifs), motifs


def test_code_refuse_environ_et_getenv():
    _refuse_pour('cle = os.environ["ANTHROPIC_API_KEY"]', '« environ »')
    _refuse_pour('ua = getenv("EDGAR_UA")', '« getenv »')
    for ligne in ['e = os.environ', 'v = os .environ.get("X")', 'v = o.environ.copy()', 'v = environ["X"]',
                  'v = environ.get("X")', "v = vars(os)['environ']['X']", 'v = os.environb[b"X"]']:
        _refuse_pour(ligne, '« environ »')
    for ligne in ['v = os.getenv("X")', 'v = os.getenvb(b"X")']:
        _refuse_pour(ligne, '« getenv »')


def test_mots_francais_environ_et_environnement_permis_dans_un_test():
    lignes = ['# environ 200 sociétés concernées', "# l'environnement de test", '    assert n == 3  # environ.',
              '    """Environ 3 cas, dans un environnement neuf."""']
    r = g.analyser(['tests/test_a.py'], _diff('tests/test_a.py', lignes))
    assert r['accepte'] is True and r['refus'] == [], r


def test_code_refuse_subprocess_et_os_system():
    _refuse_pour('subprocess.run(["curl", "x"])', '« subprocess »')
    _refuse_pour('os.system("curl x")', '« os.system »')


def test_code_refuse_git():
    _refuse_pour('chemin = ".git/hooks/pre-commit"', '« .git »')


def test_code_refuse_les_autres_mots():
    for mot, ligne in [('eval(', 'v = eval(texte)'), ('exec(', 'exec(code)'), ('__import__', "m = __import__('os')"),
                       ('socket', 's = socket.socket()'), ('base64', 'b = base64.b64decode(x)'),
                       ('pickle', 'p = pickle.loads(x)'), ('marshal', 'c = marshal.loads(x)'),
                       ('ctypes', 'l = ctypes.CDLL(None)')]:
        _refuse_pour(ligne, f'« {mot} »')


def test_code_refuse_aussi_dans_les_tests():
    # la liste permise aux tests (plus bas) n'ouvre ni les autres importations ni les autres mots
    _refuse_pour('import urllib.request', 'une importation hors de la liste permise aux tests')
    _refuse_pour('ua = os.environ["EDGAR_UA"]', '« environ »', chemin='tests/conftest.py')
    _refuse_pour('page = urlopen(requete)', '« open( »', chemin='tests/conftest.py')


def test_code_trop_de_lignes():
    assert g.analyser(['tests/test_a.py'], _diff('tests/test_a.py', ['x = 1'] * 80))['accepte'] is True
    r = g.analyser(['tests/test_a.py'], _diff('tests/test_a.py', ['x = 1'] * 81))
    assert r['accepte'] is False
    assert any('81 lignes de code ajoutées (80 au plus)' in m for m in _motifs_de_code(r)), r
    # le total compte tous les fichiers de test
    d = _diff('tests/test_a.py', ['x = 1'] * 50) + _diff('tests/test_b.py', ['y = 2'] * 31)
    r = g.analyser(['tests/test_a.py', 'tests/test_b.py'], d)
    assert r['accepte'] is False and any('81 lignes' in m for m in _motifs_de_code(r)), r


def test_lignes_retirees_ou_de_contexte_ne_comptent_pas():
    d = _diff('tests/test_a.py', ['x = 2'], retirees=['import urllib', 'URL = "https://exemple.org"'] + ['y = 1'] * 100)
    assert g.analyser(['tests/test_a.py'], d)['accepte'] is True


def test_donnees_extraits_et_journal_entrent_seuls():
    d = (_diff('edgar/codes-google-corriges.tsv', [f'S{i}\thttps://www.asml.com import open( subprocess' for i in range(100)])
         + _diff('tests/donnees/extrait-sec.json', ['{"url": "https://data.sec.gov", "environ": 1}'])
         + _diff('ouvriers/journal-manques.md', ['## 2026-12-14 — import des comptes, open( et .git relus']))
    r = g.analyser(['edgar/codes-google-corriges.tsv', 'tests/donnees/extrait-sec.json', 'ouvriers/journal-manques.md'], d)
    assert r['accepte'] is True and r['refus'] == [], r


# --- tables : une ligne retirée, ou une société ajoutée à la base, attend une relecture ---

def _supprime(chemin, lignes):
    """Diff de la suppression d'un fichier entier."""
    return (f'diff --git a/{chemin} b/{chemin}\ndeleted file mode 100644\nindex 1111111..0000000\n'
            f'--- a/{chemin}\n+++ /dev/null\n@@ -1,{len(lignes)} +0,0 @@\n' + ''.join(f'-{l}\n' for l in lignes))


def _motifs_de_tables(r):
    return [m for m in r['refus'] if 'table' in m or 'base' in m]


def test_listes_de_base():
    for c in ('esef/societes-europe.csv', 'monde/societes-monde.csv', 'edgar/societes-us.csv', 'esef/societes-asie.csv'):
        assert g.est_liste_de_base(c), c
    for c in ('edgar/codes-google-corriges.tsv', 'esef/liens.csv', 'tests/donnees/societes-europe.csv',
              'esef/societes-europe.json', 'societes-europe.csv'):
        assert not g.est_liste_de_base(c), c


def test_ligne_retiree_d_une_table_attend_une_relecture():
    # le cas de la revue : deux sociétés retirées de la base européenne (fins de ligne \r\n, comme le vrai fichier)
    chemin = 'esef/societes-europe.csv'
    r = g.analyser([chemin], _diff(chemin, [], retirees=['3IN.L;3i Infrastructure;United Kingdom\r',
                                                         'ABDN.L;abrdn;United Kingdom\r']))
    assert r['accepte'] is False, r
    assert r['refus'] == [f"ligne retirée d'une table, à relire : {chemin} (2 lignes)"], r
    assert r['robots'] == ['comptes-europe.yml']
    # une table de liens aussi, et le fichier entier supprimé, et une ligne mise en commentaire
    r = g.analyser(['edgar/codes-google-corriges.tsv'],
                   _diff('edgar/codes-google-corriges.tsv', ['#ACU\tNYSEAMERICAN:ACU'], retirees=['ACU\tNYSEAMERICAN:ACU']))
    assert r['refus'] == ["ligne retirée d'une table, à relire : edgar/codes-google-corriges.tsv (1 ligne)"], r
    r = g.analyser(['monde/societes-monde.csv'], _supprime('monde/societes-monde.csv', ['symbole;nom', '000100.KS;Yuhan']))
    assert r['refus'] == ["ligne retirée d'une table, à relire : monde/societes-monde.csv (2 lignes)"], r
    # une clé présente deux fois, retirée deux fois et remise une fois : une ligne de moins
    r = g.analyser([chemin], _diff(chemin, ['X.PA;X;France'], retirees=['X.PA;X;France', 'X.PA;X SA;France']))
    assert r['refus'] == [f"ligne retirée d'une table, à relire : {chemin} (1 ligne)"], r


def test_ligne_corrigee_d_une_table_entre_seule():
    chemin = 'esef/societes-europe.csv'
    d = _diff(chemin, ['3IN.L;3i Infrastructure plc;United Kingdom\r', 'symbole;nom;pays;isin\r'],
              retirees=['3IN.L;3i Infrastructure;United Kingdom\r', 'symbole;nom;pays\r'])
    d += _diff('edgar/codes-google-corriges.tsv', ['ACU\tNASDAQ:ACU', 'NEUF\tNYSE:NEUF', '', '# vérifié le 2026-12-21'],
               retirees=['ACU\tNYSEAMERICAN:ACU', '# vérifié le 2026-12-10'])
    r = g.analyser([chemin, 'edgar/codes-google-corriges.tsv'], d)
    assert r['accepte'] is True and r['refus'] == [], r


def test_societe_ajoutee_a_la_base_attend_une_relecture():
    # le cas de la revue : une ligne ajoutée à la base européenne
    chemin = 'esef/societes-europe.csv'
    r = g.analyser([chemin], _diff(chemin, ['OUVR.PA;Ouvrier SA;France\r']))
    assert r['accepte'] is False, r
    assert r['refus'] == [f'société ajoutée à la base, à relire : {chemin} (1 ligne) ; ajouter des sociétés '
                          f"n'est pas le travail de cet ouvrier"], r
    # la base du monde, une nouvelle liste de base, une ligne remise en service
    for c, lignes, retirees in [('monde/societes-monde.csv', ['A.KS;A', 'B.KS;B'], []),
                                ('esef/societes-asie.csv', ['symbole;nom', 'C.T;C'], []),
                                (chemin, ['D.PA;D;France'], ['#D.PA;D;France'])]:
        r = g.analyser([c], _diff(c, lignes, retirees=retirees))
        assert r['accepte'] is False and any(m.startswith(f'société ajoutée à la base, à relire : {c} (')
                                             for m in r['refus']), (c, r)
    # une clé changée dans la base : une ligne retirée et une société ajoutée
    r = g.analyser([chemin], _diff(chemin, ['3in.l;3i Infrastructure;United Kingdom'],
                                   retirees=['3IN.L;3i Infrastructure;United Kingdom']))
    assert len(_motifs_de_tables(r)) == 2, r


def test_motif_de_table_sans_la_ligne_et_nom_masque():
    secret = 'Nom nom@exemple.fr'
    for chemin in ('esef/societes-europe.csv', 'esef/Nom nom@exemple.fr.csv'):
        r = g.analyser([chemin], _diff(chemin, ['ZZZ.PA;Injecte ici;France'], retirees=['YYY.PA;Retiree;France']),
                       [secret])
        texte = '\n'.join(r['refus'])
        assert r['accepte'] is False and 'ZZZ' not in texte and 'YYY' not in texte and 'nom@exemple.fr' not in texte, r


def test_lien_symbolique_ou_sous_module_refuse():
    for mode in ('120000', '160000'):
        r = g.analyser(['esef/json.py'], _diff('esef/json.py', ['../tests/donnees/extrait.txt'], mode=mode))
        assert r['accepte'] is False
        assert any('esef/json.py' in m and 'lien' in m for m in _motifs_de_code(r)), r
    r = g.analyser(['tests/donnees/lien'], _diff('tests/donnees/lien', ['../../esef/a.py'], mode='120000'))
    assert r['accepte'] is False


def test_fichier_compile_refuse():
    for c in ['esef/json.pyc', 'edgar/x.pyo', 'monde/m.cpython-312-x86_64-linux-gnu.so', 'tests/a.pth', 'esef/b.pyd']:
        r = g.analyser([c])
        assert r['accepte'] is False and any(c in m and 'compilé' in m for m in _motifs_de_code(r)), r


def test_code_refuse_les_acces_detournes():
    for mot, ligne in [('getattr(', "f = getattr(m, 'x')"), ('__builtins__', 'b = __builtins__'),
                       ('__subclasses__', 'c = object.__subclasses__()'), ('__globals__', 'g = f.__globals__'),
                       ('globals(', 'v = globals()["x"]'), ('compile(', "c = compile(s, 'f', 'exec')"),
                       ('importlib', 'm = importlib.util'), ('breakpoint(', 'breakpoint()')]:
        _refuse_pour(ligne, f'« {mot} »')


def test_code_refuse_les_portes_ouvertes_par_os_sys_et_pytest():
    for mot, ligne in [('importorskip', "u = pytest.importorskip('urllib.request')"),
                       ('pytest.main', "pytest.main(['-p', 'x'])"), ('sys.modules', "u = sys.modules['x']"),
                       ('popen', "os.popen('x')"), ('os.exec', "os.execv('/bin/sh', ['sh'])"),
                       ('spawn', 'os.spawnl(0, "x")'), ('fork(', 'p = os.fork()')]:
        _refuse_pour(ligne, f'« {mot} »')


MODULES = {'construire_comptes_europe', 'comptes_communs'}


def test_test_qui_importe_la_liste_permise_et_lit_son_extrait_accepte():
    lignes = ['import json, os, sys', 'from pathlib import Path', 'import pathlib', 'import pytest', 'import os.path',
              "sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), 'esef'))",
              'import construire_comptes_europe as eu  # noqa: E402', 'from comptes_communs import bilan, MONTANTS',
              'from json import loads', '', '', 'def test_investissements_regroupes():',
              "    with open(Path(__file__).parent / 'donnees' / 'regroupes.json') as f:",
              '        assert eu.lire(json.load(f)) == 12.5 and loads(open(os.devnull).read() or "1") == 1']
    r = g.analyser(['tests/test_comptes_europe.py'], _diff('tests/test_comptes_europe.py', lignes),
                   modules_du_depot=MODULES)
    assert r['accepte'] is True and r['refus'] == [], r


def _refuse_dans_un_test(ligne, regle):
    r = g.analyser(['tests/test_x.py'], _diff('tests/test_x.py', [ligne]), modules_du_depot=MODULES)
    assert r['accepte'] is False and any(regle in m for m in _motifs_de_code(r)), (ligne, r)
    return r


def test_test_refuse_hors_de_la_liste():
    hors_liste = 'ajoute une importation hors de la liste permise aux tests'
    for ligne in ['import urllib.request', 'from urllib import request', 'import subprocess', 'import json, socketserver',
                  'from . import voisin', 'from .json import loads', 'from os import system', 'from sys import modules as m',
                  'from pytest import main', 'import os as o', 'import sys as s', 'import pytest as p',
                  'from json import (', 'import construire_comptes_us', 'x = "a; import os"']:
        r = _refuse_dans_un_test(ligne, hors_liste)
        assert not any('urllib' in m or 'voisin' in m or 'system' in m for m in r['refus']), r
    _refuse_dans_un_test('import subprocess', '« subprocess »')
    _refuse_dans_un_test("f = getattr(eu, 'x')", '« getattr( »')


def test_test_n_ouvre_que_par_open_seul():
    for ligne in ['page = urlopen(requete)', 'u = urllib.request.urlopen(x)', 'f = os.open("x", 0)',
                  'f = p.open() if open("a") else None']:
        _refuse_dans_un_test(ligne, '« open( »')


def test_la_liste_des_tests_ne_vaut_pas_hors_de_tests():
    for chemin in ('esef/construire_comptes_europe.py', 'comptes_communs.py', 'edgar/x.py'):
        for ligne in ['import json', 'from pathlib import Path', 'import construire_comptes_europe', 't = open("x")']:
            r = g.analyser([chemin], _diff(chemin, [ligne]), modules_du_depot=MODULES)
            assert r['accepte'] is False and r['refus'] == [f'changement de code à relire : {chemin}'], r


def test_les_mots_et_la_limite_ne_valent_que_pour_les_tests():
    # le code des robots a un seul motif, toujours le même : la liste de mots ne le juge pas
    chemin = 'esef/construire_comptes_europe.py'
    d = _diff(chemin, ['import urllib', 'subprocess.run(x)', 'U = "https://x.y"'] + ['x = 1'] * 100)
    r = g.analyser([chemin, 'tests/test_a.py'], d + _diff('tests/test_a.py', ['y = 2'] * 10))
    assert r['refus'] == [f'changement de code à relire : {chemin}'], r


def test_modules_du_depot():
    fichiers = ['esef/construire_comptes_europe.py', 'edgar/construire_comptes_us.py', 'monde/construire_fiches_monde.py',
                'outils/garde_ouvrier.py', 'esef/societes-europe.csv', 'tests/test_garde_ouvrier.py',
                'indice/portefeuille_fundlib.py', 'esef/urllib.py', 'edgar/json.py', 'esef/nom-avec-tiret.py']
    assert g.modules_du_depot(fichiers) == {'construire_comptes_europe', 'construire_comptes_us', 'construire_fiches_monde',
                                           'garde_ouvrier', 'comptes_communs'}


def test_motif_de_code_masque_un_nom_qui_contient_un_secret():
    for chemin in ('esef/Nom nom@exemple.fr.py', 'tests/Nom nom@exemple.fr.py'):
        r = g.analyser([chemin], _diff(chemin, ['import urllib']), ['Nom nom@exemple.fr'])
        assert r['accepte'] is False
        assert not any('nom@exemple.fr' in m for m in r['refus']), r
        assert any(m.startswith('changement de code à relire : un fichier au nom masqué') for m in r['refus']), r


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


def test_main_code_a_relire(tmp_path, monkeypatch):
    d = _depot(tmp_path)
    with open(d / 'esef' / 'a.py', 'a') as f:
        f.write("REGLES = {'ifrs-full:InvestmentsGrouped': 'investissements'}\n")
    (d / 'esef' / 'société.py').write_text('x = 1\n')
    (d / 'tests').mkdir()
    # git met entre guillemets un nom non ASCII et ajoute une tabulation après un nom avec espace : les deux sont lus
    (d / 'tests' / 'test_société.py').write_text('cle = getenv("X")\n')
    (d / 'tests' / 'test avec espace.py').write_text('U = "https://exemple.org"\n')
    os.symlink('../tests/donnees/x.txt', d / 'tests' / 'json.py')
    _git(d, 'add', '-A')
    v, refus = _lancer(d, monkeypatch)
    assert v['accepte'] == 'non' and v['rien'] == 'non'
    assert '- changement de code à relire : esef/a.py\n' in refus
    assert '- changement de code à relire : esef/société.py\n' in refus
    assert 'changement de code à relire : tests/test_société.py ajoute « getenv »' in refus
    assert 'changement de code à relire : tests/test avec espace.py ajoute une adresse web' in refus
    assert 'tests/json.py (lien symbolique ou sous-module)' in refus
    assert 'exemple.org' not in refus and 'InvestmentsGrouped' not in refus


BASE_EUROPE = 'symbole;nom;pays\r\n1U1.DE;1&1;Germany\r\n3IN.L;3i Infrastructure;United Kingdom\r\nASML;ASML;Netherlands\r\n'


def _depot_avec_base(tmp_path):
    d = _depot(tmp_path)
    (d / 'esef' / 'societes-europe.csv').write_bytes(BASE_EUROPE.encode())
    _git(d, 'add', '-A')
    _git(d, 'commit', '-q', '-m', 'base')
    return d


def test_main_table_et_test_acceptes(tmp_path, monkeypatch):
    d = _depot_avec_base(tmp_path)
    (d / 'esef' / 'societes-europe.csv').write_bytes(BASE_EUROPE.replace('ASML;ASML;', 'ASML;ASML Holding;').encode())
    (d / 'tests').mkdir()
    (d / 'tests' / 'test_a.py').write_text("import json\n\n\ndef test_a():\n    assert json.loads('1') == 1\n")
    _git(d, 'add', '-A')
    v, refus = _lancer(d, monkeypatch)
    assert v == {'rien': 'non', 'accepte': 'oui', 'robots': 'comptes-europe.yml'} and refus == ''


def test_main_base_lignes_retirees_ou_ajoutees_attendent(tmp_path, monkeypatch):
    """Les deux cas reproduits par la revue finale (I3), sur un vrai dépôt."""
    d = _depot_avec_base(tmp_path)
    moins_deux = BASE_EUROPE.replace('1U1.DE;1&1;Germany\r\n', '').replace('3IN.L;3i Infrastructure;United Kingdom\r\n', '')
    (d / 'esef' / 'societes-europe.csv').write_bytes(moins_deux.encode())
    _git(d, 'add', '-A')
    v, refus = _lancer(d, monkeypatch)
    assert v == {'rien': 'non', 'accepte': 'non', 'robots': 'comptes-europe.yml'}
    assert refus == "- ligne retirée d'une table, à relire : esef/societes-europe.csv (2 lignes)\n", refus
    (d / 'esef' / 'societes-europe.csv').write_bytes((BASE_EUROPE + 'OUVR.PA;Ouvrier SA;France\r\n').encode())
    _git(d, 'add', '-A')
    v, refus = _lancer(d, monkeypatch)
    assert v['accepte'] == 'non' and 'société ajoutée à la base, à relire : esef/societes-europe.csv (1 ligne)' in refus


def test_main_secrets_adresse_seule(tmp_path, monkeypatch, capsys):
    d = _depot(tmp_path)
    base = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=d, capture_output=True, text=True).stdout.strip()
    monkeypatch.chdir(d)
    monkeypatch.setenv('EDGAR_UA', 'Essai garde.essai@exemple.invalid')
    (d / 'esef' / 'a.txt').write_text('contact : garde.essai@exemple.invalid\n')
    _git(d, 'add', '-A')
    cr = d / 'cr.md'
    cr.write_text('Titre\nadresse : garde.essai@exemple.invalid\n')
    assert g.main(['--secrets', base, str(cr)]) == 0
    assert capsys.readouterr().out == 'le changement\nle compte rendu\n'


def test_lieux_des_secrets():
    s = ['Nom nom@exemple.fr']
    assert g.lieux_des_secrets([], '', None, s) == []
    d = _diff('tests/donnees/a.txt', ['User-Agent: Nom nom@exemple.fr'])
    assert g.lieux_des_secrets(['tests/donnees/a.txt'], d, None, s) == ['le changement']
    assert g.lieux_des_secrets(['esef/Nom nom@exemple.fr.csv'], '', None, s) == ['le changement']
    assert g.lieux_des_secrets([], '', 'Titre\nla clé sk-ant-abc\n', s) == ['le compte rendu']
    assert g.lieux_des_secrets(['a'], _diff('a', ['sk-ant-x']), '  Nom nom@exemple.fr  ', s) == \
        ['le changement', 'le compte rendu']
    assert g.lieux_des_secrets(['a'], _diff('a', ['x'], retirees=['Nom nom@exemple.fr']), 'propre', s) == []


def test_main_secrets_compare_a_la_base(tmp_path, monkeypatch, capsys):
    d = _depot(tmp_path)
    base = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=d, capture_output=True, text=True).stdout.strip()
    monkeypatch.chdir(d)
    monkeypatch.setenv('EDGAR_UA', 'Nom nom@exemple.fr')
    cr = d / 'cr.md'
    cr.write_text('Titre\n\nrien de secret\n')
    assert g.main(['--secrets', base, str(cr)]) == 0 and capsys.readouterr().out == ''
    # un commit fait pendant le passage ne cache pas le changement : la comparaison part de la base
    (d / 'esef' / 'ua.txt').write_text('ua = Nom nom@exemple.fr\n')
    _git(d, 'add', 'esef/ua.txt')
    _git(d, 'commit', '-q', '-m', 'commit de Claude')
    cr.write_text('Titre\nUA : Nom nom@exemple.fr\n')
    assert g.main(['--secrets', base, str(cr)]) == 0
    assert capsys.readouterr().out == 'le changement\nle compte rendu\n'
    assert g.main(['--secrets', base, str(d / 'absent.md')]) == 0 and capsys.readouterr().out == 'le changement\n'


def test_main_secrets_nom_de_fichier_depuis_la_base(tmp_path, monkeypatch, capsys):
    d = _depot(tmp_path)
    base = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=d, capture_output=True, text=True).stdout.strip()
    monkeypatch.chdir(d)
    monkeypatch.setenv('EDGAR_UA', 'Nom nom@exemple.fr')
    (d / 'esef' / 'sk-ant-nom.txt').write_text('contenu propre\n')
    _git(d, 'add', '-A')
    _git(d, 'commit', '-q', '-m', 'commit de Claude')
    assert g.main(['--secrets', base, 'absent.md']) == 0 and capsys.readouterr().out == 'le changement\n'


def test_main_ne_lance_ni_textconv_ni_diff_externe(tmp_path, monkeypatch, capsys):
    """A16 : un pilote de diff (textconv, diff externe) nommé par un .gitattributes ne tourne pas dans le garde. Les
    commandes passent par sh (pas de fichier exécutable : /tmp peut être monté noexec)."""
    d = _depot(tmp_path)
    base = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=d, capture_output=True, text=True).stdout.strip()
    marque = tmp_path / 'marque'
    _git(d, 'config', 'diff.t.textconv', f'echo textconv >> {marque}; cat')
    _git(d, 'config', 'diff.external', f'echo externe >> {marque}; true')
    (d / 'esef' / '.gitattributes').write_text('* diff=t\n')
    (d / 'esef' / 'a.py').write_text('x = 2\n')
    _git(d, 'add', '-A')
    monkeypatch.chdir(d)
    monkeypatch.setenv('EDGAR_UA', 'Nom nom@exemple.fr')
    assert g.main(['--secrets', base, str(d / 'absent.md')]) == 0 and capsys.readouterr().out == ''
    v, refus = _lancer(d, monkeypatch)
    assert v['accepte'] == 'non' and 'esef/a.py' in refus
    assert not marque.exists(), marque.read_text()


def test_main_secrets_hors_depot_echoue(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert g.main(['--secrets', 'HEAD', 'cr.md']) != 0
    assert capsys.readouterr().out == ''


def test_main_test_importe_un_module_de_main_mais_pas_un_module_ajoute(tmp_path, monkeypatch):
    d = _depot(tmp_path)
    (d / 'tests').mkdir()
    (d / 'tests' / 'test_a.py').write_text('import json\nimport a\n\n\ndef test_a():\n    assert open(json.__file__)\n')
    _git(d, 'add', '-A')
    v, refus = _lancer(d, monkeypatch)
    assert v['accepte'] == 'oui' and refus == '', refus
    # un module ajouté par le même changement n'est pas encore « du dépôt » : un fichier vide de ce nom ouvrirait
    # sinon n'importe quelle importation
    (d / 'esef' / 'b.py').write_text('y = 2\n')
    (d / 'tests' / 'test_b.py').write_text('import b\n')
    _git(d, 'add', '-A')
    v, refus = _lancer(d, monkeypatch)
    assert v['accepte'] == 'non'
    assert 'changement de code à relire : tests/test_b.py ajoute une importation hors de la liste permise aux tests' in refus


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
