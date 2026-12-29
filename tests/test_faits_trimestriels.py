"""La lecture des trimestres américains (edgar/faits_trimestriels.py). Les montants attendus sont ceux des communiqués et rapports des sociétés, en
millions de dollars ; les données sont celles de la SEC du 28/12/2026, réduites aux étiquettes lues."""
import functools
import gzip
import json
import os
import sys

import pytest

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(ICI), os.path.join(os.path.dirname(ICI), 'edgar')]
import construire_trimestres_us as ct  # noqa: E402
import faits_annuels as fa  # noqa: E402
import faits_trimestriels as ft  # noqa: E402


@functools.lru_cache
def cas():
    with gzip.open(os.path.join(ICI, 'donnees', 'trimestres-cas.json.gz')) as f:
        return json.load(f)


@functools.lru_cache
def lire(symbole):
    d = cas()[symbole]
    return ft.lire(d, fa.epurer(fa.rapports(d), None)[1])


def un(symbole, fin):
    return next(x for x in lire(symbole) if x['fin'] == fin)


@pytest.mark.parametrize('symbole, fin, ventes, net', [
    ('AAPL', '2024-06-29', 85777, 21448),
    ('AAPL', '2024-09-28', 94930, 14736),   # le quatrième : 391 035 pour l'exercice, moins 296 105
    ('COST', '2024-02-18', 58442, 1743),    # trois trimestres de douze semaines
    ('COST', '2024-09-01', 79697, 2354),    # … et un de dix-sept
    ('KO', '2025-12-31', 11822, 2271),
    ('JPM', '2024-12-31', 42768, 14005),    # une banque qui ne nomme pas ses revenus pareil dans l'année et dans le trimestre
    ('CPRT', '2024-07-31', 1069, 323),
])
def test_ventes_et_net(symbole, fin, ventes, net):
    v = un(symbole, fin)['v']
    assert (round(v['ca'] / 1e6), round(v['net'] / 1e6)) == (ventes, net)


def test_methode_changee():
    """Bank of America a changé de méthode fin 2025 et revu ses trois premiers trimestres : l'exercice moins les anciens donnerait 31 180."""
    x = un('BAC', '2025-12-31')
    assert round(x['v']['ca'] / 1e6) == 28367 and x['deduit'] and x['croissance'] is None


def test_activite_vendue():
    """Array Digital a vendu son activité mobile : l'exercice 2024 d'avant la vente ne se compare pas à ses trimestres revus."""
    assert 'ca' not in un('AD', '2024-12-31')['v']
    assert round(un('AD', '2025-12-31')['v']['ca'] / 1e6) == 60


def test_flux_du_trimestre_pas_du_cumul():
    x = un('AAPL', '2024-06-29')['v']
    assert round(x['flux_exploitation'] / 1e6) == 28858 and round(x['investissements'] / 1e6) == 2151


def test_quatre_trimestres_font_l_exercice():
    d = [un('AAPL', f)['v']['ca'] for f in ('2023-12-30', '2024-03-30', '2024-06-29', '2024-09-28')]
    assert sum(d) == 391035e6


def test_douze_mois():
    l = lire('AAPL')
    assert ft.douze_mois(l, 'ca') == sum(x['v']['ca'] for x in l[-4:])
    assert ft.douze_mois(l[:-4] + l[-3:], 'ca') is None  # un trimestre manque : rien, plutôt qu'une somme fausse


def test_croissance_du_meme_rapport():
    assert round(un('AAPL', '2024-03-30')['croissance'], 3) == -0.043


def test_ligne_publiee():
    l = ct.ligne(un('AAPL', '2024-09-28'))
    assert l == ['2024-09-28', '2024-11-01', 94930.0, 14736.0, 29591.0, 43879.0, 23903.0, 0.0607, 1]


def test_rien_ne_se_perd():
    t = lambda fin: {'trimestres': [[fin]]}
    plein = {f'S{i}': t('2026-09-30') for i in range(400)}
    ct.verifier({}, plein)
    ct.verifier(plein, dict(list(plein.items())[5:]))
    with pytest.raises(SystemExit):
        ct.verifier(plein, dict(list(plein.items())[60:]))
    with pytest.raises(SystemExit):
        ct.verifier(plein, {s: t('2026-06-30') for s in plein})


def test_paquets_et_nouveautes(tmp_path):
    from datetime import date
    soc = {s: {'devise': 'USD', 'trimestres': [ct.ligne(x) for x in lire(s)]} for s in ('AAPL', 'COST', 'CPRT')}
    paquets = ct.en_paquets(soc)
    assert len(paquets) == 64 and sum(len(p['societes']) for p in paquets.values()) == 3
    ct.ranger(str(tmp_path), paquets)
    assert ct.publies(str(tmp_path)) == soc
    # au 28/12/2026 : Costco (16/12) et Copart (09/12) viennent de publier, Apple (03/11) non
    assert ct.nouveautes(soc, date(2026, 12, 28)) == {'COST': ['2026-11-22', '2026-12-16'], 'CPRT': ['2026-10-31', '2026-12-09']}
