"""Les raisons des cases vides (edgar/raisons.py)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'edgar'))
import raisons as r  # noqa: E402


def test_une_raison_connue_pour_chaque_case_vide():
    colonnes = ['roic', 'marge', 'marge_brute', 'liquidite', 'dette', 'distribution', 'fcf_m', 'ca_10', 'treso_m']
    v = {'net': 5, 'flux_exploitation': 3, 'capitaux_propres': -1}
    lu = r.raisons_des_vides(colonnes, [None] * len(colonnes), v)
    assert lu == {'roic': 'exploitation_non_lue', 'marge': 'sans_ventes', 'marge_brute': 'sans_ventes', 'liquidite': 'bilan_sans_court_terme',
                  'dette': 'capitaux_negatifs', 'distribution': 'sans_dividende_lu', 'fcf_m': 'investissements_non_lus', 'ca_10': 'historique',
                  'treso_m': 'non_lu'}
    assert set(lu.values()) <= set(r.RAISONS)


def test_une_case_remplie_n_a_pas_de_raison():
    assert r.raisons_des_vides(['roic', 'marge'], [0.1, None], {'ca': 10, 'net': 30}) == {'marge': 'hors_bornes'}
