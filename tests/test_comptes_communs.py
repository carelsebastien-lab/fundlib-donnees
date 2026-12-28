"""Les calculs communs aux comptes américains et européens (comptes_communs.py) : les bornes."""
import os
import sys

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
import comptes_communs as cc  # noqa: E402

M = 1_000_000
ROC = cc.METHODES.index('roc_greenblatt')


def couverture(actif_ct, passif_ct, dette_lt):
    return cc.bilan(None, None, None, actif_ct, passif_ct, None, None, None, dette_lt, None)[0]


@pytest.mark.parametrize('dette_lt, attendu', [
    (100 * M, 5.0), (10 * M, 50.0), (9.9 * M, 50.0), (1000, 50.0),  # 1 000 $ de dette : couverte un demi-million de fois, pas une donnée qui manque
    (0, 50.0), (None, 50.0)])                                       # aucune dette à long terme
def test_couverture_au_moins_50(dette_lt, attendu):
    assert couverture(600 * M, 100 * M, dette_lt) == attendu


def test_couverture_tres_negative_reste_vide():
    """Au-dessous de -50, la case reste vide : le critère n'est pas tenu, vide ou non."""
    assert couverture(100 * M, 600 * M, 100 * M) == -5.0 and couverture(100 * M, 600 * M, 1 * M) is None and couverture(100 * M, 600 * M, None) is None


def roc(ebit, capital):
    """Un capital d'exploitation donné : tout en immobilisations."""
    return cc.methodes({'ebit': ebit, 'actif_ct': 0, 'passif_ct': 0, 'immo': capital}, None, None)[ROC]


@pytest.mark.parametrize('ebit, capital, attendu', [
    (50 * M, 100 * M, 0.5), (100 * M, 1 * M, 100), (101 * M, 1 * M, 100), (200 * M, 1 * M, 100),  # au-delà de 100 : « au moins 100 »
    (50 * M, 0, None), (50 * M, -10 * M, None),                                                   # sans capital, le rapport n'a plus de sens
    (-5 * M, 1 * M, -5.0), (-50 * M, 1 * M, None)])
def test_rentabilite_du_capital_au_plus_100(ebit, capital, attendu):
    assert roc(ebit, capital) == attendu


# --- La liquidité et la hausse du bénéfice en dix ans : au-delà de la borne, « au moins » ----------------------------------

def hausse(debut, fin):
    """La colonne benefice_10 : le bénéfice des trois dernières années face à celui des trois premières de dix ans."""
    serie = {2016 + i: {'net': debut if i < 3 else fin, 'ca': 1.0 if i < 3 else 1e6, 'fcf': None} for i in range(10)}
    return dict(zip([c for c, _, _ in cc.HISTORIQUE], cc.historique(serie, 2025)))


@pytest.mark.parametrize('debut, fin, attendu', [
    (10, 20, 1.0), (10, 510, 50.0), (10, 511, 50.0), (0.001, 900, 50.0),  # d'un bénéfice presque nul à un gros : la hausse la plus forte, pas une donnée qui manque
    (0, 20, None), (-5, 20, None), (10, -20, None)])                      # un départ nul ou négatif : pas de pourcentage qui ait un sens
def test_la_hausse_du_benefice_au_moins_50(debut, fin, attendu):
    assert hausse(debut, fin)['benefice_10'] == attendu


def test_les_autres_colonnes_de_l_historique_restent_vides_au_dela_de_leur_borne():
    assert hausse(10, 20)['ca_10'] is None  # un chiffre d'affaires multiplié par un million en dix ans : une erreur, pas une croissance


@pytest.mark.parametrize('x, attendu', [(2.0, 2.0), (50, 50.0), (50.1, 50.0), (4000, 50.0), (None, None)])
def test_la_liquidite_au_moins_50(x, attendu):
    assert cc.dans_ses_bornes('liquidite', x, 0, 50) == attendu


@pytest.mark.parametrize('code', ['dette', 'roic', 'marge', 'croissance', 'distribution'])
def test_les_autres_ratios_restent_vides_au_dela_de_leur_borne(code):
    assert cc.dans_ses_bornes(code, 51, 0, 50) is None and cc.dans_ses_bornes(code, 49, 0, 50) == 49


def test_la_liquidite_des_deux_robots():
    sys.path[:0] = [os.path.join(RACINE, d) for d in ('edgar', 'esef')]
    import construire_comptes_europe as eu
    import construire_comptes_us as us
    exo = {'fin': '2025-12-31', 'rang': 2025, 'v': {'net': 5 * M, 'ca': 50 * M, 'actif_ct': 90 * M, 'passif_ct': 1 * M}, 'etiquettes': {}, 'preuve_ca': 3,
           'croissance': None, 'actions_avant': None}
    assert dict(zip(us.COLONNES, us.lignes_societe([exo])[0]))['liquidite'] == 50.0
    r = dict(zip([c for c, _, _ in eu.CODES], eu.ratios({'actif_ct': 90 * M, 'passif_ct': 1 * M, 'ca': 50 * M, 'net': 900 * M}, {})))
    assert r['liquidite'] == 50.0 and r['marge'] is None


def ligne(fin, **x):
    c = ['fin_exercice', 'roic', 'dette', 'cp_m', 'actif_ct_m', 'dettes_m', 'dette_fin_m', 'actions_m']
    return c, [fin] + [x.get(k) for k in c[1:]]


def ecartees(*xs):
    c = ligne('')[0]
    return [dict(zip(c, l)) for l in cc.ecarter(c, [ligne(str(2020 + i), **x)[1] for i, x in enumerate(xs)])]


def test_ecarter_un_nombre_d_actions_isole():
    assert [x['actions_m'] for x in ecartees({'actions_m': 83.3}, {'actions_m': 110671.7}, {'actions_m': 90.0})] == [83.3, None, 90.0]  # Repay
    assert [x['actions_m'] for x in ecartees({'actions_m': 717}, {'actions_m': 7.2}, {'actions_m': 7.3})] == [717, 7.2, 7.3]  # un regroupement dure
    assert [x['actions_m'] for x in ecartees({'actions_m': 80}, {'actions_m': 300}, {'actions_m': 320})] == [80, 300, 320]


def test_ecarter_une_dette_plus_grande_que_les_dettes():
    fausse = ecartees({'cp_m': 230, 'actif_ct_m': 25, 'dettes_m': 3.2, 'dette_fin_m': 996, 'dette': 4.3, 'roic': -0.01})[0]  # ioneer 2025
    assert (fausse['dettes_m'], fausse['dette_fin_m'], fausse['dette'], fausse['roic']) == (3.2, None, None, None)
    partielles = ecartees({'cp_m': 9913, 'actif_ct_m': 23386, 'dettes_m': 344, 'dette_fin_m': 35370, 'dette': 3.6, 'roic': 0.1})[0]  # CSN 2020
    assert (partielles['dettes_m'], partielles['dette_fin_m'], partielles['roic']) == (None, 35370, 0.1)
    assert ecartees({'cp_m': 275, 'actif_ct_m': 104, 'dettes_m': 0, 'dette_fin_m': 123})[0]['dettes_m'] is None  # Johnson Service 2025
    juste = {'cp_m': 100, 'actif_ct_m': 50, 'dettes_m': 200, 'dette_fin_m': 150, 'dette': 1.5}
    assert ecartees(juste)[0]['dette_fin_m'] == 150
