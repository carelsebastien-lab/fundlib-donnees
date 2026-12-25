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
