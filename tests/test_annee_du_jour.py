"""Le 1er janvier ne doit rien changer (edgar/construire_comptes_us.py et construire_comptes_etrangers.py) : la même archive, lue la veille
et le lendemain, donne les mêmes sociétés et les mêmes exercices ; les limites d'âge se comptent depuis le jour du passage."""
import importlib
import json
import zipfile

import pytest

from test_comptes_us import lancer as lancer_us, societe, us
from test_devises_us import en_deux_monnaies, plein, postes
import comptes_communs as communs
import construire_comptes_etrangers as etr

VEILLE, LENDEMAIN = '2026-12-31', '2027-01-01'
VENTES = {'Revenues': 100, 'NetIncomeLoss': 10}


@pytest.fixture
def au():
    """au('2027-01-01') : les programmes sont rechargés à cette date, par AUJOURDHUI."""
    with pytest.MonkeyPatch.context() as mp:
        def regler(jour):
            mp.setenv('AUJOURDHUI', jour)
            importlib.reload(us)
            importlib.reload(etr)
        yield regler
    importlib.reload(us)
    importlib.reload(etr)


def publie(tmp_path, au, jour, societes, bourse):
    au(jour)
    dossier = tmp_path / jour
    dossier.mkdir()
    with pytest.MonkeyPatch.context() as mp:
        p, _ = lancer_us(dossier, mp, societes, bourse, an=us.AN)
    return p


def test_un_numero_tout_neuf_garde_les_comptes_de_l_ancien(tmp_path, au):
    # ExxonMobil, 2026 : un nouveau numéro sans rapport annuel ; les comptes sont ceux de l'ancien, sans symbole, dernier exercice 2025
    societes = {2: {'entityName': 'ExxonMobil Holdings Corp', 'facts': {}}, 1: societe('Exxon Mobil Corp', {a: VENTES for a in range(2020, 2026)})}
    bourse = [[2, 'ExxonMobil Holdings Corp', 'XOM', 'NYSE']]
    for jour in (VEILLE, LENDEMAIN, '2027-12-31'):
        assert list(publie(tmp_path, au, jour, societes, bourse)) == ['XOM'], jour
    # deux ans sans un nouveau rapport annuel : les comptes ne sont plus ceux d'une société qui publie
    assert publie(tmp_path, au, '2028-01-01', societes, bourse) == {}


def test_les_exercices_publies_ne_changent_pas_avec_l_annee(tmp_path, au):
    societes = {1: societe('A', {a: VENTES for a in range(2019, 2025)}), 2: societe('B', {a: VENTES for a in range(2016, 2020)})}
    bourse = [[1, 'AAA Inc', 'AAA', 'NYSE'], [2, 'BBB Inc', 'BBB', 'NYSE']]
    veille, lendemain = publie(tmp_path, au, VEILLE, societes, bourse), publie(tmp_path, au, LENDEMAIN, societes, bourse)
    assert veille == lendemain and set(veille) == {'AAA', 'BBB'} and min(veille['AAA']) == '2019-12-31'
    # huit ans après la clôture de 2019, l'exercice et la société arrêtée là sortent
    tard = publie(tmp_path, au, '2028-02-01', societes, bourse)
    assert set(tard) == {'AAA'} and min(tard['AAA']) == '2020-12-31'


def test_des_ventes_anciennes_ne_font_pas_changer_de_numero_avec_l_annee(tmp_path, au):
    # les dernières ventes datent de 2015, les comptes continuent : un autre numéro du même nom ne prend pas leur place au 1er janvier
    annees = {a: {'NetIncomeLoss': -1} for a in range(2016, 2026)} | {2015: VENTES}
    societes = {1: societe('AAA', annees), 2: societe('AAA', {2026: {'Revenues': 7, 'NetIncomeLoss': 2}})}
    bourse = [[1, 'AAA Inc', 'AAA', 'NYSE']]
    assert publie(tmp_path, au, VEILLE, societes, bourse) == publie(tmp_path, au, LENDEMAIN, societes, bourse)


def test_la_monnaie_des_comptes_ne_change_pas_avec_l_annee(tmp_path, au):
    d = plein(en_deux_monnaies('AAA', {a: postes(a) for a in (2022, 2023, 2024)}, converties=(2022, 2023, 2024)))
    with zipfile.ZipFile(tmp_path / 'a.zip', 'w') as z:
        z.writestr('CIK0000000001.json', json.dumps(d))
    lues = []
    for jour in (VEILLE, LENDEMAIN, '2028-02-01'):
        au(jour)
        lues.append(us.Archive(str(tmp_path / 'a.zip')).lire(1)[2])
    assert lues[0] == lues[1] != 'USD' and lues[2] == 'USD'


@pytest.mark.parametrize('jour, relue', [(VEILLE, False), (LENDEMAIN, False), ('2027-12-31', True)])
def test_une_societe_n_est_relue_comme_etrangere_qu_apres_trois_ans(tmp_path, au, jour, relue):
    au(jour)
    faits = {e: {'units': {'EUR': [{'form': '20-F', 'start': f'{a}-01-01', 'end': f'{a}-12-31', 'val': v * 1e6} for a in range(2016, 2026)]}}
             for e, v in (('Revenue', 100), ('ProfitLoss', 10))}
    with zipfile.ZipFile(tmp_path / 'companyfacts.zip', 'w') as z:
        z.writestr('CIK0000000004.json', json.dumps({'facts': {'ifrs-full': faits}}))
    colonnes = us.COLONNES
    lu = {'DDD': {'nom': 'X', 'cik': 4, 'devise': 'USD', 'exercices': [['2024-12-31'] + [None] * (len(colonnes) - 1)]}}
    (tmp_path / 'comptes-us.json').write_text(json.dumps({'colonnes': colonnes, 'societes': lu}))
    communs.ecrire_historique(str(tmp_path), colonnes, lu)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(etr, 'telecharger', lambda url, nom: str(tmp_path / 'companyfacts.zip'))
        mp.setattr(etr, 'cotees', lambda: [[4, 'DDD SA', 'DDD', 'NYSE']])
        mp.setattr(etr, 'RACINE', str(tmp_path))
        mp.delenv('ESSAI', raising=False)
        etr.main()
    assert (json.loads((tmp_path / 'comptes-us.json').read_text())['societes']['DDD']['devise'] == 'EUR') == relue
