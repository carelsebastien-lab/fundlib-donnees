"""Les rapports successifs d'une société, vérifiés l'un par l'autre : des cas réels (28/12/2026)."""
import os, sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(ICI, '..', 'esef'), os.path.join(ICI, '..')]
import raccord as R  # noqa: E402
from raccord import accorder_actions, echelle, raccorder  # noqa: E402


def ex(ca, cp, net, **x):
    return {'ca': ca, 'capitaux_propres': cp, 'net': net, **x}


def test_moury_rapports_en_milliers():
    lus = [('2022-12-31', {'N': ex(155351, 83359, 15000), 'N-1': ex(134822, 69399, 12000)}),
           ('2023-12-31', {'N': ex(194027, 104778, 24000, dette={'lt': 5, 'ct': None, 'totale': 5, 'loyers_compris': False}), 'N-1': ex(155351, 83359, 15000)}),
           ('2024-12-31', {'N': ex(186340000.0, 124740000.0, 24422000.0), 'N-1': ex(194027000.0, 104779000.0, 24000000.0)})]
    r, dit = raccorder(lus)
    assert [g['N']['ca'] for _, g in r] == [155351000, 194027000, 186340000] and r[1][1]['N']['dette'] == {'lt': 5000, 'ct': None, 'totale': 5000, 'loyers_compris': False}
    assert len(dit) == 2 and lus[0][1]['N']['ca'] == 155351  # l'original n'est pas touché


def test_ageas_dernier_rapport_en_millions():
    lus = [('2021-12-31', {'N': ex(13772e6, 11914e6, 845e6), 'N-1': ex(12370e6, 11555e6, 1141e6)}), ('2022-12-31', {'N': ex(10383, 7582, 1011), 'N-1': ex(13772, 11914, 845)})]
    assert raccorder(lus)[0][1][1]['N']['capitaux_propres'] == 7582e6


def test_cucinelli_une_seule_grandeur_fausse():
    lus = [('2024-12-31', {'N': ex(1278.5e6, 489.9e6, 128e6, actif_total=1.7e9), 'N-1': ex(1139e6, 441.8e6, 114e6, actif_total=1.5e9)}),
           ('2025-12-31', {'N': ex(188000, 564e6, 142e6, actif_total=1.9e9), 'N-1': ex(188000, 489.9e6, 128e6, actif_total=1.7e9)})]
    r, dit = raccorder(lus)
    assert 'ca' not in r[1][1]['N'] and 'ca' not in r[1][1]['N-1'] and r[0][1]['N']['ca'] == 1278.5e6 and 'ca' in dit[0]


def test_retraitement_ordinaire_laisse():
    a, b = ex(100e6, 50e6, 5e6), ex(90e6, 50e6, 4e6)
    assert echelle(a, b) == 1
    lus = [('2024-12-31', {'N': a, 'N-1': ex(95e6, 45e6, 6e6)}), ('2025-12-31', {'N': ex(110e6, 55e6, 7e6), 'N-1': b})]
    assert raccorder(lus) == (lus, [])


def test_annee_manquante_pas_de_comparaison():
    lus = [('2021-12-31', {'N': ex(1e6, 2e6, 3e6), 'N-1': {}}), ('2023-12-31', {'N': ex(1e9, 2e9, 3e9), 'N-1': ex(1e9, 2e9, 3e9)})]
    assert raccorder(lus)[1] == []


def nombres(xs):
    accorder_actions(xs)
    return [round(x['actions'] / 1e6, 1) if 'actions' in x else None for x in xs]


def test_actions():
    # Renault : publié en milliers, sauf la dernière année ; le bénéfice par action donne le bon
    assert nombres([{'actions': 0.275e6, 'bpa': 8.11, 'net_parent': 2198e6}, {'actions': 0.277e6, 'bpa': 2.76, 'net_parent': 752e6}, {'actions': 273.4e6, 'bpa': -40, 'net_parent': -10931e6}]) == [271.0, 272.5, 273.4]
    # Capgemini : multiplié par un million
    assert nombres([{'actions': 173.9e6}, {'actions': 1.76e14, 'bpa': 9.76, 'net_parent': 1663e6}, {'actions': 176.4e6, 'bpa': 9.82, 'net_parent': 1671e6}]) == [173.9, 170.4, 176.4]
    # Autoliv : le bénéfice par action est faux, pas le nombre d'actions
    assert nombres([{'actions': 85.2e6, 'bpa': 0.05, 'net_parent': 425e6}, {'actions': 80.4e6, 'bpa': 8.04, 'net_parent': 646e6}, {'actions': 76.9e6, 'bpa': 9.55, 'net_parent': 735e6}]) == [85.2, 80.4, 76.9]
    # Unicaja : un bénéfice par action en centimes, aucun nombre publié cette année-là
    assert nombres([{'bpa': 0.1, 'net_parent': 272e6}, {'bpa': 10, 'net_parent': 27.3e6}, {'bpa': 0.2, 'net_parent': 528e6}]) == [2720.0, None, 2640.0]
    # Viridien : cent actions regroupées en une, publié et confirmé par le bénéfice par action
    assert nombres([{'actions': 711e6}, {'actions': 714e6}, {'actions': 717e6}, {'actions': 717e6}, {'actions': 7.2e6, 'bpa': 7, 'net_parent': 50.4e6}]) == [711.0, 714.0, 717.0, 717.0, 7.2]
    # deux avis qui se valent : aucun
    assert nombres([{'actions': 0.186e6}, {'actions': 0.183e6}, {'bpa': 0.1, 'net_parent': 18.4e6}]) == [None, None, None]
    assert nombres([{'ca': 1}]) == [None]


def test_actions_en_centimes():
    # Thungela : le bénéfice par action est en centimes, le nombre publié est le bon
    assert nombres([{'actions': 137.06e6, 'bpa': 3766, 'net_parent': 5162e6}, {'actions': 134.24e6, 'bpa': 2676, 'net_parent': 3592e6}, {'actions': 129.66e6, 'bpa': -5464, 'net_parent': -7085e6}]) == [137.1, 134.2, 129.7]


def test_echelle_des_bilans():
    g = lambda a: {'N': {'actif_total': a, 'ca': a / 2, 'bpa': 1.0}, 'N-1': {}}
    # Newcap : l'annuel mille fois trop grand entre deux semestres ; Netcompany : mille fois trop petit avant deux trimestres
    assert R.echelle_des_bilans([('2025-12-31', g(28130e6))], [('2025-06-30', 12.4e6), ('2025-12-31', 28130e6), ('2026-06-30', 27.9e6)]) == {'2025-12-31': 1e-3}
    assert R.echelle_des_bilans([('2025-12-31', g(9.9e6))], [('2026-03-31', 10214e6), ('2026-06-30', 10883e6)]) == {'2025-12-31': 1e3}
    # un seul voisin, un voisin qui ressemble, une croissance forte : rien
    assert R.echelle_des_bilans([('2025-12-31', g(9.9e6))], [('2026-06-30', 10883e6)]) == {}
    assert R.echelle_des_bilans([('2025-12-31', g(9.9e6))], [('2024-12-31', 9e6), ('2026-03-31', 10214e6), ('2026-06-30', 10883e6)]) == {}
    assert R.echelle_des_bilans([('2025-12-31', g(9.9e6))], [('2024-12-31', 0.5e6), ('2026-06-30', 90e6)]) == {}
    lus, dit = R.raccorder([('2025-12-31', g(9.9e6))], [('2026-03-31', 10214e6), ('2026-06-30', 10883e6)])
    assert lus[0][1]['N'] == {'actif_total': 9.9e9, 'ca': 4.95e9, 'bpa': 1.0} and len(dit) == 1


def test_echelles_jugees():
    lus = [('2024-12-31', {'N': {'ca': 920e6, 'actions': 1.2e6}, 'N-1': {'ca': 93e6}}), ('2025-12-31', {'N': {'ca': 938e6, 'actions': 1.24e6}, 'N-1': {'ca': 920e6}})]
    r, _ = R.raccorder(lus, (), [('2025-12-31', 'tout', 0.1), ('2025-12-31', 'actions', 100.0), ('2024-12-31', 'actions', 0.0)])
    assert [round(x[1]['N']['ca'] / 1e6) for x in r] == [920, 94] and r[1][1]['N']['actions'] == 124e6 and 'actions' not in r[0][1]['N']
    juges = R.lire_jugees()
    assert juges and all(len(k) == 20 and q in ('tout', 'actions') and f >= 0 for k, l in juges.items() for _, q, f in l)
