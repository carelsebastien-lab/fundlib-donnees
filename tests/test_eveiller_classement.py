"""Le robot qui lit le classement des portefeuilles chaque jour, pour que la base gratuite ne soit pas mise en pause."""
import os, re, sys

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RACINE, 'outils'))
import eveiller_classement as e  # noqa: E402
import verifier_donnees as v  # noqa: E402


def test_une_reponse_suffit_sans_attendre():
    pauses = []
    assert e.eveiller(lire=lambda: 200, attendre=pauses.append) == (True, [200])
    assert pauses == []


def test_un_echec_passager_est_reessaye():
    codes = iter([0, 200])
    pauses = []
    assert e.eveiller(lire=lambda: next(codes), attendre=pauses.append) == (True, [0, 200])
    assert pauses == [e.PAUSE_S]


def test_trois_echecs_et_le_robot_le_dit():
    pauses = []
    assert e.eveiller(lire=lambda: 540, attendre=pauses.append) == (False, [540, 540, 540])
    assert len(pauses) == 2


def test_la_lecture_demande_une_date_et_rien_d_autre():
    """Dépôt public : la demande ne ramène ni pseudonyme ni performance, et le corps de la réponse n'est jamais gardé."""
    vues = []

    class Reponse:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): raise AssertionError('le corps de la réponse ne doit pas être lu')

    def ouvrir(demande, timeout):
        vues.append((demande.full_url, dict(demande.header_items()), timeout))
        return Reponse()

    assert e.lire(ouvrir) == 200
    adresse, entetes, delai = vues[0]
    assert adresse == e.ADRESSE + '/rest/v1/classement?select=maj&limit=1'
    assert entetes['Apikey'] == e.CLE_PUBLIQUE and e.CLE_PUBLIQUE.startswith('sb_publishable_')
    assert delai == e.DELAI_S


def test_une_base_muette_donne_zero_et_un_refus_son_code():
    import urllib.error

    def coupee(demande, timeout):
        raise urllib.error.URLError('pas de réponse')

    def refusee(demande, timeout):
        raise urllib.error.HTTPError(demande.full_url, 540, 'en pause', {}, None)

    assert e.lire(coupee) == 0
    assert e.lire(refusee) == 540


def test_le_message_d_echec_dit_quoi_faire(capsys):
    assert e.main(lire=lambda: 540, attendre=lambda s: None) == 1
    sortie = capsys.readouterr().out
    assert '::error::' in sortie and '540' in sortie and 'Resume project' in sortie


def test_le_message_de_reussite_ne_dit_que_le_necessaire(capsys):
    assert e.main(lire=lambda: 200, attendre=lambda s: None) == 0
    assert capsys.readouterr().out.strip() == 'La base du classement a répondu.'


def test_le_robot_tourne_chaque_jour_et_le_controle_le_surveille():
    texte = open(os.path.join(RACINE, '.github', 'workflows', 'eveil-classement.yml'), encoding='utf-8').read()
    crons = re.findall(r"cron: '([^']+)'", texte)
    assert crons and all(c.split()[2:] == ['*', '*', '*'] for c in crons)
    assert 'workflow_dispatch' in texte and 'python3 outils/eveiller_classement.py' in texte
    assert 'contents: read' in texte and 'secrets.' not in texte
    assert 'eveil-classement.yml' in v.ROBOTS
