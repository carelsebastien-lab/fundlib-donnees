"""Tests du lecteur des comptes européens (ESEF), sur de petits extraits réels des sources (tests/donnees/).

    python3 -m pytest tests/test_comptes_europe.py

Chaque correspondance ajoutée a son cas, et au moins un cas où le chiffre doit rester vide : un chiffre absent n'est
jamais deviné.
"""
import json, os, sys
from datetime import date

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, RACINE)
sys.path.insert(0, os.path.join(RACINE, 'esef'))
import construire_comptes_europe as eu  # noqa: E402

DONNEES = os.path.join(ICI, 'donnees')


def charger(nom):
    with open(os.path.join(DONNEES, nom)) as f:
        return json.load(f)


# --- ESEF : relier une société de la base à son LEI ---------------------------------------------------------------

def liens_fixture():
    d = charger('esef_liens.json')
    lei = {k: {'nom': v['nom'], 'pays': set(v['pays']), 'rapports': [{'fin': f} for f in v['fins']]} for k, v in d['lei'].items()}
    tickers = {}
    for t, pays, ident in d['tickers']:
        tickers.setdefault((t, pays), set()).add(ident)
    return tickers, lei


def test_lien_par_la_bourse_du_suffixe():
    tickers, lei = liens_fixture()
    # Grafton : immatriculée en Irlande, cotée à Londres, rapports déposés au Royaume-Uni
    assert eu.lien_par_bourse('GFTU.L', tickers, lei, an=2026) == ('635400BE9SBAG61DJ963', 'bourse')


def test_lien_sans_la_lettre_de_categorie():
    tickers, lei = liens_fixture()
    assert eu.lien_par_bourse('ATCO-A.ST', tickers, lei, an=2026) == ('213800T8PC8Q4FYJZR07', 'categorie')
    # hors des bourses nordiques, la lettre fait partie du symbole
    assert eu.lien_par_bourse('ATCO-A.L', tickers, lei, an=2026) == (None, None)


def test_pas_de_lien_douteux():
    tickers, lei = liens_fixture()
    assert eu.lien_par_bourse('FER.MC', tickers, lei, an=2026) == (None, None)  # dernier rapport en 2022 (avant la fusion)
    assert eu.lien_par_bourse('RR.L', tickers, lei, an=2026) == (None, None)  # deux LEI pour un symbole
    assert eu.lien_par_bourse('BAKKA.OL', tickers, lei, an=2026) == (None, None)  # symbole connu sur une autre bourse seulement


# --- ESEF : les grandeurs d'un rapport ----------------------------------------------------------------------------

def test_ifrs_sans_capitaux_propres_pas_de_roic():
    n = {'ca': 1000.0, 'net': 50.0, 'exploitation': 80.0, 'emprunts': 200.0, 'tresorerie': 30.0}
    r = dict(zip([c for c, _, _ in eu.CODES], eu.ratios(n, {})))
    assert r['roic'] is None and r['marge'] == 0.05
    n['capitaux_propres'] = 400.0
    r = dict(zip([c for c, _, _ in eu.CODES], eu.ratios(n, {})))
    assert r['roic'] == round(80 * 0.75 / (400 + 200 - 30), 4)


def test_total_des_dettes_par_les_dettes_courantes_et_non_courantes():
    # BT Group, exercice clos le 31/03/2026 : ni Liabilities ni Assets balisés ; dettes courantes + non courantes
    d = charger('esef_bt_2026.json')['faits']
    g = eu.grandeurs(d, date(2026, 3, 31))['N']
    _, montants = eu.bilan_ifrs(g)
    m = dict(zip(eu.MONTANTS, montants))
    assert m['dettes_m'] == round((8409000000 + 29003000000) / 1e6, 3)
    # le nombre d'actions reste vide : BPA balisé, mais pas le résultat part du groupe (rien n'est deviné)
    assert m['actions_m'] is None


def test_total_des_dettes_par_le_total_du_passif():
    n = {'capitaux_totaux': 400.0, 'actif_total': 1000.0}
    assert dict(zip(eu.MONTANTS, eu.bilan_ifrs(n)[1]))['dettes_m'] == round(600 / 1e6, 3)
    # sans aucun total : vide
    assert dict(zip(eu.MONTANTS, eu.bilan_ifrs({'passif_ct': 300.0, 'capitaux_totaux': 400.0})[1]))['dettes_m'] is None


def test_total_du_bilan_par_le_total_du_passif_et_des_capitaux_propres():
    faits = {'ifrs-full:EquityAndLiabilities': {'2026-01-01T00:00:00': 1000.0}, 'ifrs-full:Equity': {'2026-01-01T00:00:00': 400.0}}
    g = eu.grandeurs(faits, date(2025, 12, 31))['N']
    assert g['actif_total'] == 1000.0
    assert dict(zip(eu.MONTANTS, eu.bilan_ifrs(g)[1]))['dettes_m'] == round(600 / 1e6, 3)
