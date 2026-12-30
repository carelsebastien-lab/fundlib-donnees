"""Les rapports successifs d'une société, vérifiés l'un par l'autre : des cas réels (28/12/2026)."""
import pytest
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
    # un rapport plus grand que tous les autres, ou autant de grands que de petits : rien ne dit qui a raison, sauf un jugement (echelles-jugees.tsv)
    for k in (2, 3):
        assert raccorder(lus[-k:])[0] == [] and 'rien ne dit' in raccorder(lus[-k:])[1][0]
    lus.append(('2025-12-31', {'N': ex(190e6, 130e6, 25e6), 'N-1': ex(186340000.0, 124740000.0, 24422000.0)}))
    assert raccorder(lus)[0] == []
    lus.append(('2026-12-31', {'N': ex(200e6, 140e6, 26e6), 'N-1': ex(190e6, 130e6, 25e6)}))
    r, dit = raccorder(lus)
    assert [g['N']['ca'] for _, g in r] == [155351000, 194027000, 186340000, 190e6, 200e6] and r[1][1]['N']['dette'] == {'lt': 5000, 'ct': None, 'totale': 5000, 'loyers_compris': False}
    assert len(dit) == 2 and lus[0][1]['N']['ca'] == 155351  # l'original n'est pas touché


def test_ageas_dernier_rapport_en_millions():
    lus = [('2020-12-31', {'N': ex(12370e6, 11555e6, 1141e6), 'N-1': ex(12000e6, 11000e6, 979e6)}),
           ('2021-12-31', {'N': ex(13772e6, 11914e6, 845e6), 'N-1': ex(12370e6, 11555e6, 1141e6)}), ('2022-12-31', {'N': ex(10383, 7582, 1011), 'N-1': ex(13772, 11914, 845)})]
    assert raccorder(lus)[0][2][1]['N']['capitaux_propres'] == 7582e6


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
    lus, dit = R.remettre_a_l_echelle([('2025-12-31', g(9.9e6))], [('2026-03-31', 10214e6), ('2026-06-30', 10883e6)])
    assert lus[0][1]['N'] == {'actif_total': 9.9e9, 'ca': 4.95e9, 'bpa': 1.0} and len(dit) == 1


def test_echelles_jugees():
    lus = [('2024-12-31', {'N': {'ca': 920e6, 'actions': 1.2e6}, 'N-1': {'ca': 93e6}}), ('2025-12-31', {'N': {'ca': 938e6, 'actions': 1.24e6}, 'N-1': {'ca': 920e6}})]
    jugees = [('2025-12-31', 'tout', 0.1), ('2025-12-31', 'actions', 100.0), ('2024-12-31', 'actions', 0.0)]
    r, _ = R.raccorder(R.remettre_a_l_echelle(lus, (), jugees)[0], jugees)
    assert [round(x[1]['N']['ca'] / 1e6) for x in r] == [920, 94] and r[1][1]['N']['actions'] == 124e6 and 'actions' not in r[0][1]['N']
    juges = R.lire_jugees()
    assert juges and all(len(k) == 20 and (q in ('tout', 'actions') and f >= 0 or q.startswith('valeur:') and f >= 0 or q == 'monnaie' and len(f) == 3) for k, l in juges.items() for _, q, f in l)
    # un rapport écarté en entier
    assert [fin for fin, _ in R.remettre_a_l_echelle(lus, (), [('2024-12-31', 'tout', 0.0)])[0]] == ['2025-12-31']


def test_derniere_monnaie():
    g = lambda f, ca=100e6: {'ca': ca * f, 'capitaux_propres': 50e6 * f, 'actif_total': 200e6 * f, 'net': 5e6 * f}
    trois = lambda f2, f3: [('2023-12-31', {'N': g(1), 'N-1': g(1)}), ('2024-12-31', {'N': g(f2, 110e6), 'N-1': g(f2)}), ('2025-12-31', {'N': g(f3, 120e6), 'N-1': g(f3, 110e6)})]
    fins = lambda r: ([f[:4] for f, _ in r[0]], r[1])
    # Tomra : de la couronne à l'euro en 2024
    assert fins(R.derniere_monnaie(trois(1 / 11, 1 / 11), {'2023-12-31': 'NOK', '2024-12-31': 'EUR', '2025-12-31': 'EUR'})) == (['2024', '2025'], 'EUR')
    # Essity : la même étiquette, tout multiplié par onze ; Diageo : de la livre au dollar, à 1,2 près
    assert fins(R.derniere_monnaie(trois(11, 11), {'2023-12-31': 'SEK', '2024-12-31': 'SEK', '2025-12-31': 'SEK'})) == (['2024', '2025'], 'SEK')
    assert fins(R.derniere_monnaie(trois(1.2, 1.2), {'2023-12-31': 'GBP', '2024-12-31': 'USD', '2025-12-31': 'USD'})) == (['2024', '2025'], 'USD')
    # Manner : une étiquette fausse, les mêmes chiffres ; et une société qui n'a jamais changé
    assert fins(R.derniere_monnaie(trois(1, 1), {'2023-12-31': 'EUR', '2024-12-31': 'EUR', '2025-12-31': 'FJD'})) == (['2023', '2024', '2025'], 'EUR')
    assert fins(R.derniere_monnaie(trois(1, 1), {'2023-12-31': 'EUR', '2024-12-31': None, '2025-12-31': 'EUR'})) == (['2023', '2024', '2025'], 'EUR')
    # des retraitements ordinaires, ou mille fois trop : ce n'est pas une monnaie
    assert len(R.derniere_monnaie(trois(0.9, 0.9), {})[0]) == 3 and len(R.derniere_monnaie(trois(1e3, 1e3), {})[0]) == 3
    assert R.derniere_monnaie([], {}) == ([], None)


def test_benefice_dementi_par_le_benefice_par_action():
    # Vopak 2021 : 29 millions dans un rapport (la part des minoritaires), 214 dans le suivant, le même bénéfice par action
    m = lambda n, b: {'net': n * 1e6, 'net_parent': n * 1e6, 'bpa': b}
    lus = [('2021-12-31', {'N': m(29.0, 1.71), 'N-1': m(29.6, 2.33)}), ('2022-12-31', {'N': m(168.4, 1.34), 'N-1': m(214.2, 1.71)}), ('2023-12-31', {'N': m(455.7, 3.63), 'N-1': m(168.4, 1.34)})]
    r, dit = raccorder(lus)
    assert r[0][1]['N']['net'] == 214.2e6 and round(r[0][1]['N']['actions'] / 1e6) == 125 and len(dit) == 1
    # le même bénéfice par action et le même bénéfice : rien
    assert raccorder([('2021-12-31', {'N': m(214.2, 1.71), 'N-1': {}}), lus[1]])[1] == []


def test_action_isolee_tiree_d_un_tout_petit_benefice():
    # Telefónica 2024 : une perte de 0,06 € par action donne 817 millions d'actions, les autres années plus de 5 000
    m = lambda n, b: {'net_parent': n * 1e6, 'bpa': b}
    lus = [('2023-12-31', {'N': m(-892, -0.2), 'N-1': m(2011, 0.31)}), ('2024-12-31', {'N': m(-49, -0.06), 'N-1': m(-892, -0.2)}), ('2025-12-31', {'N': m(-4318, -0.81), 'N-1': m(-49, -0.06)})]
    assert [round(g['N']['actions'] / 1e6) if g['N'].get('actions') else None for _, g in raccorder(lus)[0]] == [4460, None, 5331]
    # une division des actions par cinq (Kongsberg 2025) n'est pas une erreur
    lus = [('2024-12-31', {'N': m(5000, 28.4), 'N-1': {}}), ('2025-12-31', {'N': m(7000, 8.0), 'N-1': m(5000, 28.4)})]
    assert [round(g['N']['actions'] / 1e6) for _, g in raccorder(lus)[0]] == [176, 875]


def test_echelles_jugees_du_30_decembre():
    """Ebro, Eurogroup, Iren : nombres d'actions lus dans les rapports, à l'unité près. Zest : tous les montants mille fois trop grands."""
    juges = R.lire_jugees()
    for lei, attendus in (('959800NW6DLQT89M3240', {2023: 153865000, 2024: 153865000, 2025: 153865000}),
                          ('8156004FC8565D73AE78', {2022: 122238800, 2023: 162456384, 2024: 163057224, 2025: 162662545}),
                          ('8156001EBD33FD474E60', {2023: 1283076000, 2024: 1283076000, 2025: 1283076000})):
        lus = [(f'{a}-12-31', {'N': {'actions': 1.0}, 'N-1': {}}) for a in attendus]
        lus, _ = R.raccorder(lus, juges[lei])
        assert [g['N']['actions'] for _, g in lus] == list(attendus.values())
    lus = [('2024-12-31', {'N': {'capitaux_propres': 49825687e3, 'ca': 8343513e3}, 'N-1': {}}),
           ('2025-12-31', {'N': {'capitaux_propres': 45403917e3, 'ca': 11230307e3}, 'N-1': {}})]
    lus, _ = R.remettre_a_l_echelle(lus, (), juges['8156001F4745B0CB0760'])
    assert [round(g['N']['capitaux_propres']) for _, g in lus] == [49825687, 45403917]


def test_valeur_lue_a_la_main():
    """« valeur:<grandeur> » : le montant exact passe après tout le reste, sur son exercice, qu'il vienne de son rapport ou de la redite du suivant ; 0 : vide."""
    lus = [('2024-12-31', {'N': {'ca': 100.0, 'actions': 154.0, 'actions_estime': 1, 'brut': 120.0}, 'N-1': {'actions': 0.154}}),
           ('2025-12-31', {'N': {'ca': 110.0, 'actions': 0.154}, 'N-1': {'actions': 154.0, 'brut': 120.0}})]
    jugees = [('2024-12-31', 'valeur:actions', 153865000.0), ('2023-12-31', 'valeur:actions', 0.0), ('2024-12-31', 'valeur:brut', 0.0)]
    res, _ = R.raccorder(lus, jugees)
    assert res[0][1]['N']['actions'] == 153865000.0 and res[1][1]['N-1']['actions'] == 153865000.0
    assert 'actions_estime' not in res[0][1]['N'] and 'brut' not in res[0][1]['N'] and 'brut' not in res[1][1]['N-1']
    assert 'actions' not in res[0][1]['N-1']  # 2023 : vide


def test_la_reconstruction_garde_la_valeur_lue_a_la_main():
    """Le robot relit des rapports faux (actions mille fois trop petites) : ce qu'il publie reste la valeur de echelles-jugees.tsv (Iren)."""
    import construire_comptes_europe as eu
    colonnes = ['fin_exercice'] + [c for c, _, _ in eu.CODES] + [eu.COUVERTURE[0]] + [c for c, _, _ in eu.HISTORIQUE] + eu.MONTANTS + eu.METHODES + eu.RESULTATS

    def rapport(annee):
        faits = {'ifrs-full:Revenue': {}, 'ifrs-full:ProfitLossAttributableToOwnersOfParent': {}, 'ifrs-full:BasicEarningsLossPerShare': {}}
        for a in (annee, annee - 1):
            periode = f'{a}-01-01T00:00:00/{a + 1}-01-01T00:00:00'
            faits['ifrs-full:Revenue'][periode] = 6e9
            faits['ifrs-full:ProfitLossAttributableToOwnersOfParent'][periode] = 260e6
            faits['ifrs-full:BasicEarningsLossPerShare'][periode] = 200.0  # en millièmes d'euro : 1,3 million d'actions au lieu de 1 283 millions
        return faits
    rapports = {f'{a}-12-31': rapport(a) for a in (2023, 2024, 2025)}
    sortie, _ = eu.assembler([('IRE.MI', '8156001EBD33FD474E60', 'Iren', False)], lambda _: [(f, f) for f in sorted(rapports)], rapports.get, {}, colonnes)
    lignes = {l[0]: dict(zip(colonnes, l)) for l in sortie['IRE.MI']['exercices']}
    for an in (2023, 2024, 2025):
        assert lignes[f'{an}-12-31']['actions_m'] == 1283.076
    assert lignes['2025-12-31']['dilution'] == 0


@pytest.mark.parametrize('bpa_2026', [200.0, 0.2], ids=['encore en millièmes', 'juste'])
def test_un_exercice_nouveau_apres_les_valeurs_lues_a_la_main(bpa_2026):
    """Le rapport 2026 d'Iren, qu'aucune ligne de echelles-jugees.tsv ne vise encore : le même nombre d'actions, qu'il répète l'erreur ou non."""
    import construire_comptes_europe as eu
    colonnes = ['fin_exercice'] + [c for c, _, _ in eu.CODES] + [eu.COUVERTURE[0]] + [c for c, _, _ in eu.HISTORIQUE] + eu.MONTANTS + eu.METHODES + eu.RESULTATS

    def rapport(annee, bpa):
        faits = {'ifrs-full:Revenue': {}, 'ifrs-full:ProfitLossAttributableToOwnersOfParent': {}, 'ifrs-full:BasicEarningsLossPerShare': {}}
        for a in (annee, annee - 1):
            periode = f'{a}-01-01T00:00:00/{a + 1}-01-01T00:00:00'
            faits['ifrs-full:Revenue'][periode] = 6e9
            faits['ifrs-full:ProfitLossAttributableToOwnersOfParent'][periode] = 260e6
            faits['ifrs-full:BasicEarningsLossPerShare'][periode] = bpa
        return faits
    rapports = {f'{a}-12-31': rapport(a, 200.0) for a in (2023, 2024, 2025)}
    rapports['2026-12-31'] = rapport(2026, bpa_2026)
    sortie, _ = eu.assembler([('IRE.MI', '8156001EBD33FD474E60', 'Iren', False)], lambda _: [(f, f) for f in sorted(rapports)], rapports.get, {}, colonnes)
    lignes = {l[0]: dict(zip(colonnes, l)) for l in sortie['IRE.MI']['exercices']}
    assert lignes['2025-12-31']['actions_m'] == 1283.076
    assert lignes['2026-12-31']['actions_m'] == 1300  # 260 M€ de bénéfice pour 0,20 € par action
    assert lignes['2026-12-31']['dilution'] == pytest.approx(1300 / 1283.076 - 1, abs=1e-4)
