"""Les nombres d'actions ajoutés là où ils manquaient (30/12/2026) : chaque règle de preuve."""
import os, sys

import pytest

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(ICI, '..', 'esef'), os.path.join(ICI, '..')]
import construire_comptes_europe as eu  # noqa: E402
from comptes_communs import per_juste  # noqa: E402
from raccord import actions_prouvees, precis  # noqa: E402

COLONNES = ['fin_exercice', 'dilution', 'actions_m', 'net_m']


def ex(net_parent=None, base=None, net=None, **b):
    g = {'_bpa': dict({} if base is None else {'base': base}, **b)}
    # sauf mention, les bénéfices par action des essais sont écrits avec deux décimales au moins
    g['_bpa'].setdefault('decimales', {k: max(len(repr(float(v)).split('.')[1]), 2) for k, v in g['_bpa'].items() if isinstance(v, float)})
    if net_parent is not None:
        g['net_parent'] = g['net'] = net_parent
    if net is not None:
        g['net'] = net
    return g


def lignes(*l):
    return [[f'{an}-12-31', None, actions, net] for an, actions, net in l]


def completer(l, lus, jugees=()):
    return [x[2] for x in eu.completer_actions(COLONNES, l, lus, jugees)]


def test_per_juste():
    assert per_juste(100, 50, 2.0) and per_juste(100, 50, 2.9) and per_juste(None, 50, 2.0) and per_juste(100, 50, None)
    assert not per_juste(100, 50, -2.0) and not per_juste(100, 50, 3.1) and not per_juste(100, 50, 1.3) and not per_juste(100, 50, 0)


def test_precision_de_l_arrondi():
    assert precis(0.25, 2) and precis(0.0312, 4) and precis(-3.0, 2) and not precis(0.2, 2) and not precis(0, 2) and not precis(7.46, None)
    # ANE.MC 2022 : « 2 » écrit sans décimale n'est pas 2,00 ; « 1.1 » n'est pas 1,10
    assert eu.decimales('2') == 0 and eu.decimales('2.00') == 2 and eu.decimales('1.1') == 1 and eu.decimales('2.00', 1) == 1 and eu.decimales('1.1', 'INF') == 1
    assert not precis(2.0, eu.decimales('2')) and not precis(1.1, eu.decimales('1.1'))
    assert actions_prouvees(ex(759e6, 2.0, decimales={'base': 0})) is None
    faits = eu.faits_du_resume([['ifrs-full:BasicEarningsLossPerShare', '2024-01-01T00:00:00/2025-01-01T00:00:00', 'iso4217:EUR/xbrli:shares', '2', 2],
                                ['ifrs-full:ProfitLoss', '2024-01-01T00:00:00/2025-01-01T00:00:00', 'iso4217:EUR', '10']])
    from datetime import date
    assert eu.par_action_de(faits, date(2025, 1, 1))['decimales'] == {'base': 0}


def test_nombre_prouve():
    assert actions_prouvees(ex(100e6, 2.0)) == (50e6, 2.0, True)
    assert actions_prouvees(dict(ex(100e6, 2.0), actions=49e6)) == (49e6, 2.0, False)
    assert actions_prouvees(ex(100e6, -2.0)) is None and actions_prouvees(ex(1e6, 0.07)) is None and actions_prouvees({'net_parent': 1e8}) is None


def test_comparatif_du_rapport_suivant():
    """L'exercice dont le rapport ne dit rien prend le nombre que le rapport suivant redonne."""
    lus = [('2023-12-31', {'N': ex(), 'N-1': {}}), ('2024-12-31', {'N': ex(110e6, 2.2), 'N-1': ex(100e6, 2.0)})]
    assert completer(lignes((2023, None, 100), (2024, 50.0, 110)), lus) == [50.0, 50.0]


def test_jamais_un_per_faux_ni_une_autre_echelle():
    suivant = ('2024-12-31', {'N': ex(110e6, 2.2), 'N-1': ex(100e6, 2.0)})
    # le bénéfice du rapport de l'année a été retraité depuis : net_m ÷ actions_m ne vaut plus le bénéfice par action
    assert completer(lignes((2023, None, 200), (2024, 50.0, 110)), [suivant]) == [None, 50.0]
    # une division d'actions depuis : le comparatif est à la nouvelle échelle, les exercices voisins à l'ancienne
    assert completer(lignes((2022, 10.0, 90), (2023, None, 100), (2024, 50.0, 110)), [suivant]) == [10.0, None, 50.0]


def test_sans_aucun_nombre_il_faut_un_second():
    un = [('2024-12-31', {'N': ex(110e6, 2.2), 'N-1': {}})]
    assert completer(lignes((2024, None, 110)), un) == [None]
    deux = [('2024-12-31', {'N': ex(110e6, 2.2), 'N-1': ex(100e6, 2.0)})]
    assert completer(lignes((2024, None, 110)), deux) == [50.0]
    # deux nombres sans rapport entre eux : aucun
    assert completer(lignes((2024, None, 110)), [('2024-12-31', {'N': ex(110e6, 2.2), 'N-1': ex(100e6, 0.3)})]) == [None]


def test_centimes_ecrits_pour_des_unites():
    lus = [('2024-12-31', {'N': ex(1100e6, 22.0, devise='GBP'), 'N-1': ex(1000e6, 20.0, devise='GBP')})]
    assert completer(lignes((2024, None, 1100)), lus) == [None]
    # avec un nombre déjà lu, il départage
    assert completer(lignes((2023, 50.0, 1000), (2024, None, 1100)), lus) == [50.0, 50.0]
    # 22 couronnes par action n'ont rien d'étrange
    # une seule année trop grande suffit à douter de toute la société
    chesnara = [('2024-12-31', {'N': ex(3.9e6, 2.5, devise='GBP'), 'N-1': ex(18.6e6, 12.2, devise='GBP')})]
    assert completer(lignes((2024, None, 3.9)), chesnara) == [None]
    nok = [('2024-12-31', {'N': ex(1100e6, 22.0, devise='NOK'), 'N-1': ex(1000e6, 20.0, devise='NOK')})]
    assert completer(lignes((2024, None, 1100)), nok) == [50.0]


def test_balise_sans_benefice_par_action_ni_repere():
    g = lambda: dict(ex(110e6), actions=50e6)
    assert completer(lignes((2024, None, 110)), [('2024-12-31', {'N': g(), 'N-1': g()})]) == [None]


def test_jugements_respectes():
    lus = [('2024-12-31', {'N': ex(110e6, 2.2), 'N-1': ex(100e6, 2.0)})]
    assert completer(lignes((2024, None, 110)), lus, [('2024-12-31', 'valeur:actions', 0.0)]) == [None]
    assert completer(lignes((2024, None, 110)), lus, [('*', 'actions', 1000.0)]) == [None]


def test_la_dilution_suit():
    lus = [('2024-12-31', {'N': ex(1122e5, 2.2), 'N-1': ex(100e6, 2.0)})]
    l = eu.completer_actions(COLONNES, lignes((2024, None, 112.2)), lus)
    assert l[0][2] == 51.0


def test_sans_part_du_groupe_le_benefice_total_quand_aucun_minoritaire():
    assert actions_prouvees(ex(net=100e6, base=2.0, sans_minoritaires=True)) == (50e6, 2.0, True)
    assert actions_prouvees(ex(net=100e6, base=2.0, sans_minoritaires=False)) is None
    assert actions_prouvees(ex(net=100e6, base=2.0)) is None


def test_les_minoritaires_vus_au_rapport():
    from datetime import date
    periode = '2024-01-01T00:00:00/2025-01-01T00:00:00'
    faits = {'_bpa': ({}, {}), '_minoritaires': {}, '_devise': 'EUR'}
    assert eu.par_action_de(faits, date(2025, 1, 1))['sans_minoritaires']
    avec = dict(faits, _minoritaires={'ifrs-full:ProfitLossAttributableToNoncontrollingInterests': {periode: 3e6}})
    assert not eu.par_action_de(avec, date(2025, 1, 1))['sans_minoritaires']
    ecart = dict(faits, **{'ifrs-full:Equity': {'2025-01-01T00:00:00': 110e6}, 'ifrs-full:EquityAttributableToOwnersOfParent': {'2025-01-01T00:00:00': 100e6}})
    assert not eu.par_action_de(ecart, date(2025, 1, 1))['sans_minoritaires']
    # un rapport lu en partie (ancien cache) ne dit rien des minoritaires
    assert 'sans_minoritaires' not in eu.par_action_de({'_bpa': ({}, {}), '_devise': 'EUR'}, date(2025, 1, 1))


def test_dilue_d_abord_puis_une_seule_etiquette():
    assert actions_prouvees(ex(100e6, base=2.5, dilue=2.0)) == (50e6, 2.0, True)
    assert actions_prouvees(ex(100e6, dilue=2.0)) == (50e6, 2.0, True)
    assert actions_prouvees(ex(100e6, les_deux=2.0)) == (50e6, 2.0, True)
    # un dilué mille fois différent du de base : rien
    assert actions_prouvees(ex(100e6, base=6172.4, dilue=6.17)) is None


def test_activites_poursuivies_seulement_sans_abandon():
    assert actions_prouvees(ex(100e6, base_poursuivies=2.0, sans_abandon=True)) == (50e6, 2.0, True)
    assert actions_prouvees(ex(100e6, base_poursuivies=2.0, sans_abandon=False)) is None
    from datetime import date
    periode = '2024-01-01T00:00:00/2025-01-01T00:00:00'

    def sans_abandon(**v):
        noms = {'total': 'ifrs-full:ProfitLoss', 'poursuivies': 'ifrs-full:ProfitLossFromContinuingOperations', 'abandon': 'ifrs-full:ProfitLossFromDiscontinuedOperations'}
        faits = {'_bpa': ({noms[k]: {periode: x} for k, x in v.items()}, {noms[k]: {periode: 'EUR'} for k in v}), '_devise': 'EUR'}
        return eu.par_action_de(faits, date(2025, 1, 1))['sans_abandon']

    assert sans_abandon(total=10e6, poursuivies=10e6) and sans_abandon(abandon=0)
    assert not sans_abandon(total=10e6, poursuivies=8e6) and not sans_abandon(total=10e6) and not sans_abandon(total=10e6, poursuivies=10e6, abandon=2e6)


def test_sans_repere_pas_de_nombre_deduit_sous_cinq_millions():
    lus = [('2024-12-31', {'N': ex(-12e6, -2.9, devise='USD'), 'N-1': ex(-14e6, -3.4, devise='USD')})]
    assert completer(lignes((2024, None, -12)), lus) == [None]


def test_part_du_groupe_total_moins_minoritaires():
    assert actions_prouvees(ex(net=110e6, base=2.0, sans_minoritaires=False, part_du_total=1 - 10 / 110))[0] == 50e6
    from datetime import date
    periode = '2024-01-01T00:00:00/2025-01-01T00:00:00'
    faits = {'_bpa': ({'ifrs-full:ProfitLoss': {periode: 110e6}}, {'ifrs-full:ProfitLoss': {periode: 'EUR'}}), '_devise': 'EUR',
             '_minoritaires': {'ifrs-full:ProfitLossAttributableToNoncontrollingInterests': {periode: 10e6}}}
    assert round(eu.par_action_de(faits, date(2025, 1, 1))['part_du_total'] * 110) == 100


def test_sans_repere_pas_de_nombre_deduit_au_dela_de_cinquante_milliards():
    lus = [('2021-12-31', {'N': ex(12480e6, 0.129, devise='RUB'), 'N-1': ex(16540e6, 0.171, devise='RUB')})]
    assert completer(lignes((2021, None, 12480)), lus) == [None]
    assert completer(lignes((2020, 96000.0, 16540), (2021, None, 12480)), lus) == [96000.0, 96744.186]


def test_des_nombres_deja_lus_en_pence_ne_se_propagent_pas():
    lus = [('2022-12-31', {'N': ex(-20e6, -101.6, devise='GBP'), 'N-1': {}})]
    assert completer(lignes((2022, None, -20), (2023, 0.203, -5)), lus) == [None, 0.203]


def test_le_comparatif_qui_corrige_fait_foi():
    # ALLFG.AS 2021 : 0,2223 au rapport de l'année, 0,1712 au suivant : le suivant seul
    lus = [('2021-12-31', {'N': ex(107.7e6, 0.2223), 'N-1': {}}), ('2022-12-31', {'N': ex(40e6, 0.0636), 'N-1': ex(107.7e6, 0.1712)})]
    assert completer(lignes((2021, None, 107.7), (2022, 629.0, 40)), lus) == [629.089, 629.0]
    # le suivant ne prouve rien (arrondi trop gros) : la case reste vide (ANE.MC 2022, « 2 » redit « 2.3 »)
    lus = [('2022-12-31', {'N': ex(759e6, 2.0), 'N-1': {}}), ('2023-12-31', {'N': ex(524e6, 1.6, decimales={'base': 1}), 'N-1': ex(759e6, 2.3, decimales={'base': 1})})]
    assert completer(lignes((2022, None, 759), (2024, 330.0, 357)), lus) == [None, 330.0]
    assert not eu.redit_autrement({'base': 0.63, 'decimales': {'base': 2}}, {'base': 0.6, 'decimales': {'base': 1}})


def test_titres_perpetuels_la_part_ordinaire_ou_rien():
    # HSBA.L 2022 : 16 035 à la société mère, 14 822 aux actions ordinaires, 0,74 par action
    g = ex(net=16035e6, base=0.74, hybrides=True, ordinaire=14822 / 16035)
    assert round(actions_prouvees(g)[0] / 1e6) == 20030
    assert actions_prouvees(ex(net_parent=16035e6, base=0.74, hybrides=True)) is None
    from raccord import corriger_actions
    x = dict(g, actions=21668.9e6, actions_estime=1)
    corriger_actions(x)
    assert round(x['actions'] / 1e6) == 20030
    x = dict(ex(net_parent=100e6, base=2.0, hybrides=True, hybrides_nommes=True), actions=50e6, actions_estime=1)
    corriger_actions(x)
    assert x['actions'] == 50e6  # sans témoin, le chiffre en ligne reste
    # un nombre balisé reste
    x = dict(ex(net_parent=100e6, base=2.0, hybrides=True), actions=45e6)
    corriger_actions(x)
    assert x['actions'] == 45e6


def test_balises_des_autres_porteurs():
    p, q = '2024-01-01T00:00:00/2025-01-01T00:00:00', '2025-01-01T00:00:00'
    from datetime import date

    def lu(*extra):
        faits = eu.faits_du_resume([['ifrs-full:ProfitLossAttributableToOwnersOfParent', p, 'iso4217:EUR', '1520'], *extra])
        return eu.par_action_de(faits, date(2025, 1, 1))

    assert not lu()['hybrides'] and not lu(['ifrs-full:SubordinatedLiabilities', q, 'iso4217:EUR', '5'])['hybrides']
    for nom in ('jsainsburyplc:PerpetualCapitalSecurities', 'omvag:HybridCapital', 'GJE:InterestPaidOnAdditionalTier1Capital', 'ifrs-full:OtherEquityInterest',
                'stan:DividendsRecognisedAsDistributionsToPreferenceShareHoldersAndAt1Securities'):
        assert lu([nom, q, 'iso4217:EUR', '5'])['hybrides'], nom
    assert not lu(['omvag:HybridCapital', q, 'iso4217:EUR', '0'])['hybrides']
    for nom in ('omvag:ProfitLossThereofAttributableToStockholdersOfTheParentExcludingHybridCapitalOwners', 'sseplc:ProfitLossAttributableToOrdinaryShareholdersOfTheParent',
                'lloydsbankinggroupplc:ProfitAttributableToOrdinaryShareholders', 'ifrs-full:ProfitLossAttributableToOrdinaryEquityHoldersOfParentEntity'):
        assert round(lu([nom, p, 'iso4217:EUR', '1017'])['ordinaire'] * 1520) == 1017, nom


def test_une_ligne_fourre_tout_ne_defait_pas_un_chiffre_en_ligne():
    q = '2025-01-01T00:00:00'
    faits = lambda nom: eu.faits_du_resume([[nom, q, 'iso4217:EUR', '5']])['_hybrides']
    for nom in ('ifrs-full:OtherEquityInterest', 'ifrs-full:PaymentsOfOtherEquityInstruments', 'ifrs-full:ProceedsFromIssuingOtherEquityInstruments'):
        assert faits(nom) is True, nom
    for nom in ('stan:RedemptionOfOtherEquityInstruments', 'omvag:HybridCapital', 'ifrs-full:ProceedsFromIssueOfPreferenceShares'):
        assert faits(nom) == 'nommes', nom
    from raccord import corriger_actions
    x = dict(ex(net_parent=100e6, base=2.0, hybrides=True, hybrides_nommes=False), actions=50e6, actions_estime=1)
    corriger_actions(x)
    assert x['actions'] == 50e6
    assert actions_prouvees(ex(net_parent=100e6, base=2.0, hybrides=True)) is None


def test_le_comparatif_compare_aussi_de_base_et_dilue():
    # ALLFG.AS 2021 : 0,2223 « de base et dilué » au rapport 2021, 0,1712 dilué au rapport 2022
    assert eu.redit_autrement({'les_deux': 0.2223, 'decimales': {'les_deux': 4}}, {'dilue': 0.1712, 'base': 0.1712, 'decimales': {'dilue': 4, 'base': 4}})
    assert not eu.redit_autrement({'les_deux': 0.1712, 'decimales': {'les_deux': 4}}, {'base': 0.1712, 'decimales': {'base': 4}})


def test_activite_abandonnee_il_faut_un_temoin():
    # SNN.L 2020 : 0,111 n'est que le bénéfice par action des activités poursuivies
    lus = [('2020-12-31', {'N': ex(24.846e6, 0.111, abandon_non_nul=True), 'N-1': ex(20e6, 0.09, abandon_non_nul=True)})]
    assert completer(lignes((2020, None, 24.846)), lus) == [None]
    assert completer(lignes((2020, None, 24.846), (2021, 145.0, 10)), lus) == [None, 145.0]
    assert completer(lignes((2020, None, 24.846), (2021, 220.0, 10)), lus) == [223.838, 220.0]


def test_minoritaires_qui_pesent_il_faut_un_temoin():
    # SQRL.MC 2022 : 3,539 à la société mère, 4,648 au total, 0,053 par action (calculé sur le total)
    lus = [('2022-12-31', {'N': ex(3.539e6, 0.053, deux_numerateurs=True), 'N-1': ex(9e6, 0.13, deux_numerateurs=True)})]
    assert completer(lignes((2022, None, 3.539)), lus) == [None]
    assert completer(lignes((2022, None, 3.539), (2023, 89.0, 13)), lus) == [None, 89.0]
    lus[0][1]['N']['actions'] = 66.8e6  # balisé : pas d'ambiguïté
    assert completer(lignes((2022, None, 3.539), (2023, 69.0, 13)), lus) == [66.8, 69.0]
    from datetime import date
    p = '2024-01-01T00:00:00/2025-01-01T00:00:00'
    faits = eu.faits_du_resume([['ifrs-full:ProfitLossAttributableToOwnersOfParent', p, 'iso4217:EUR', '3539'],
                                ['ifrs-full:ProfitLossAttributableToNoncontrollingInterests', p, 'iso4217:EUR', '1109']])
    assert eu.par_action_de(faits, date(2025, 1, 1))['deux_numerateurs']


def test_centimes_prouves_par_le_rapport_voisin():
    from raccord import corriger_centimes, raccorder
    def rep(net, bpa, net0, bpa0):
        g = lambda n, b: dict(ex(n, b, devise='GBP'), bpa=b, actions=n / b, actions_estime=1)
        return {'N': g(net, bpa), 'N-1': g(net0, bpa0)}
    # XP Power : 2022 en livres, le rapport 2023 redit 2022 en pence, et 2024 le suit
    lus = [('2022-12-31', rep(-20e6, -1.02, 22.6e6, 1.158)), ('2023-12-31', rep(-9.2e6, -45.4, -20e6, -102.0)), ('2024-12-31', rep(-9.6e6, -40.5, -9.2e6, -45.4))]
    r, dit = raccorder(lus)
    assert [round(g['N']['actions'] / 1e6, 1) for _, g in r] == [19.6, 20.3, 23.7] and len(dit) == 2
    assert round(lus[1][1]['N']['bpa'], 1) == -45.4  # l'original n'est pas touché
    # un regroupement de cent actions en une, nombres balisés à l'appui : rien
    a, b = rep(1e6, 0.07, 1e6, 0.07), rep(1e6, 7.0, 1e6, 7.0)
    a['N'] = dict(ex(1e6, 0.07), actions=14e6)
    b['N-1'] = dict(ex(1e6, 7.0), actions=0.14e6)
    assert corriger_centimes([('2023-12-31', a), ('2024-12-31', b)]) == []


def test_un_benefice_par_action_cent_fois_trop_petit_ne_defait_pas_les_autres():
    from raccord import corriger_centimes
    def rep(net, bpa, net0, bpa0):
        g = lambda n, b: dict(ex(n, b), bpa=b)
        return {'N': g(net, bpa), 'N-1': g(net0, bpa0)}
    # RAND.AS : le rapport 2021 écrit 0,0413 pour 4,13 ; le rapport 2022 redit 4,13
    lus = [('2021-12-31', rep(768e6, 0.0413, 304e6, 0.0162)), ('2022-12-31', rep(929e6, 5.04, 768e6, 4.13))]
    assert corriger_centimes(lus) == [] and lus[1][1]['N']['bpa'] == 5.04
    # XXL.OL : -1,63 couronne redit -163 après un regroupement de cent actions en une
    def nok(net, bpa, net0, bpa0):
        g = lambda n, b: dict(ex(n, b, devise='NOK'), bpa=b)
        return {'N': g(net, bpa), 'N-1': g(net0, bpa0)}
    assert corriger_centimes([('2022-12-31', nok(-522e6, -1.63, 188e6, 1.74)), ('2023-12-31', nok(-1731e6, -193.0, -522e6, -163.0))]) == []


def test_balises_dementies_par_le_rapport():
    from raccord import corriger_actions

    def corrige(g):
        corriger_actions(g)
        return g.get('actions')

    # NVTK.L 2021 : 3 001,5 balisé pour 3 001,5 millions
    assert corrige(dict(ex(432927e6, les_deux=144.23), actions=3001.5)) == 3001.5e6
    # MOB.ST 2023 : dilué 35,5 millions, de base 15,9 ; seul le second redonne -1,33
    assert corrige(dict(ex(-21.093e6, -1.33, dilue=-1.33, moy_dilue=35520899.0, moy_base=15871799.0), actions=35520899.0)) == 15871799.0
    # INQ.ST 2024 : ni 571,6 ni 331,9 millions ne redonnent -0,15
    assert corrige(dict(ex(-55.781e6, -0.15, dilue=-0.15, moy_dilue=571599431.0, moy_base=331859067.0), actions=571599431.0)) is None
    # STRAP.CO 2025 : 41 712 actions qui ne redonnent pas -49
    assert corrige(dict(ex(-0.859e6, -49.0), actions=41712.0)) is None
    # un petit nombre qui redonne le bénéfice par action reste
    assert corrige(dict(ex(2.9e6, 70.0), actions=41712.0)) == 41712.0
    # CLNX.MC 2024 : déduit de -0,05 alors que le dilué est +0,12
    assert corrige(dict(ex(-28e6, -0.05, dilue=0.12), actions=560.86e6, actions_estime=1)) is None


def test_balise_echelle_jugee_et_annee_douteuse():
    from raccord import corriger_actions
    # APR.OL : 37 971 balisé pour 37 971 000, déjà jugé à la main (× 1 000) : pas deux fois
    x = dict(ex(129e6, 3.4), actions=37971.0)
    corriger_actions(x, True)
    assert x['actions'] == 37971.0
    # INQ.ST 2024 : 571,6 millions dilué, 331,9 de base, ni l'un ni l'autre ne redonne -0,15 : l'année reste vide, comparatif compris
    g = dict(ex(-55.781e6, -0.15, moy_dilue=571599431.0, moy_base=331859067.0), actions=571599431.0)
    corriger_actions(g)
    assert 'actions' not in g and g['_bpa']['actions_douteuses']
    lus = [('2024-12-31', {'N': g, 'N-1': {}}), ('2025-12-31', {'N': {}, 'N-1': dict(ex(-55.781e6, -0.15), actions=331859067.0)})]
    assert completer(lignes((2024, None, -55.781)), lus) == [None]


def test_la_part_ordinaire_balisee_leve_le_doute():
    # HSBA.L 2023 : des minoritaires qui pèsent, mais 22 432 balisés aux actions ordinaires, 1,14 par action, sans autre témoin
    g = lambda: ex(net=24559e6, base=1.14, hybrides=True, deux_numerateurs=True, ordinaire=22432 / 24559)
    lus = [('2023-12-31', {'N': g(), 'N-1': {}}), ('2024-12-31', {'N': ex(net=24999e6, base=1.24, hybrides=True, deux_numerateurs=True, ordinaire=22917 / 24999), 'N-1': g()})]
    assert completer(lignes((2023, None, 24559), (2024, None, 24999)), lus) == [19677.193, 18481.452]


def test_le_meme_chiffre_recopie_n_est_pas_un_second_temoin():
    # ENOG.L : 2023 écrit 0,0105 pour 1,05 et 2024 le recopie ; le rapport 2025 redit 2024 à 0,69
    u = dict(devise='USD', decimales={'base': 4})
    n23 = lambda: ex(184935e3, 0.0105, **u)
    n24 = ex(188072e3, 0.0101, **u)
    r24 = ex(127447e3, 0.69, devise='USD', decimales={'base': 2})
    n25 = ex(-257583e3, -1.4, devise='USD', decimales={'base': 1})
    lus = [('2023-12-31', {'N': n23(), 'N-1': {}}), ('2024-12-31', {'N': n24, 'N-1': n23()}), ('2025-12-31', {'N': n25, 'N-1': r24})]
    l = lignes((2023, None, 184.935), (2024, None, 188.072), (2025, None, -257.583))
    assert completer(l, lus) == [None, 184.706, 183.988]
    # sans le rapport 2025 : la seule copie du même chiffre ne suffit pas
    assert completer(l[:1], lus[:2][:1] + [('2024-12-31', {'N': {}, 'N-1': n23()})]) == [None]


def test_des_pence_au_signe_inverse():
    from raccord import corriger_centimes
    def rep(net, bpa, net0, bpa0):
        g = lambda n, b: dict(ex(n, b, devise='GBP'), bpa=b)
        return {'N': g(net, bpa), 'N-1': g(net0, bpa0)}
    # LSL.L : 2023 en livres (-0,369), le rapport 2024 en pence écrit la perte de 2023 « 36,9 », le rapport 2025 redit 2024 en livres
    lus = [('2023-12-31', rep(-38.001e6, -0.369, -63.209e6, -0.616)), ('2024-12-31', rep(17.363e6, 16.9, -38.001e6, 36.9)),
           ('2025-12-31', rep(16.96e6, 0.166, 17.409e6, 0.17))]
    assert len(corriger_centimes(lus)) == 1
    assert [round(g['N']['bpa'], 3) for _, g in lus] == [-0.369, 0.169, 0.166]


def test_seul_un_temoin_defait_un_chiffre_en_ligne():
    from raccord import corriger_actions
    lu = lambda n, **b: dict(ex(net_parent=100e6, base=2.0, hybrides=True, hybrides_nommes=True, **b), actions=n, actions_estime=1)
    # TRIAN-B.ST 2023 : 129,6 millions déduits, 159,0 balisés
    x = lu(129.6e6, moy_base=159.0e6)
    corriger_actions(x)
    assert x['actions'] == 159.0e6
    x = lu(129.6e6, moy_base=159037.4)  # balisé en milliers, comme au rapport
    corriger_actions(x)
    assert round(x['actions'] / 1e3) == 159037
    # à moins de 2 % : confirmé
    x = lu(191.7e6, moy_base=188.4e6)
    corriger_actions(x)
    assert x['actions'] == 191.7e6
    # le rapport suivant balise la part des actionnaires ordinaires : 90 sur 100
    x = lu(50e6)
    corriger_actions(x, suivant=ex(net=100e6, base=2.0, ordinaire=0.9))
    assert round(x['actions']) == 45e6


def test_fourre_tout_sans_egard_a_la_casse():
    q = '2025-01-01T00:00:00'
    for nom in ('dg:ProceedsFromIssuingOtherEquityInstrumentsAndpaymentsOfShares', 'sinch:OtherEquityInstrumentsINVESTMENT'):
        assert eu.faits_du_resume([[nom, q, 'iso4217:EUR', '5']])['_hybrides'] is True, nom


def test_echelles_du_benefice_par_action():
    from raccord import corriger_echelle_bpa
    def g(n, b, devise):
        return dict(ex(n, b, devise=devise), bpa=b, actions=n / b, actions_estime=1)
    # GAW.L : des pence dans tous les rapports
    lus = [('2023-05-28', {'N': g(134.7e6, 409.7, 'GBP'), 'N-1': g(128.4e6, 391.3, 'GBP')})]
    corriger_echelle_bpa(lus)
    assert [round(x['actions'] / 1e6, 1) for x in lus[0][1].values()] == [32.9, 32.8]
    # ELK.OL : 0,0744 pour 7,44 ; le rapport 2024 (488 millions, 0,77) prouve 634 millions d'actions
    lus = [('2021-12-31', {'N': g(4628e6, 0.0744, 'NOK'), 'N-1': {}}), ('2024-12-31', {'N': g(488e6, 0.77, 'NOK'), 'N-1': {}})]
    corriger_echelle_bpa(lus)
    assert round(lus[0][1]['N']['actions'] / 1e6) == 622
    # sans rapport plus récent pour le prouver : rien
    assert corriger_echelle_bpa(lus[:0] + [('2021-12-31', {'N': g(4628e6, 0.0744, 'NOK'), 'N-1': {}})]) == []


def test_apres_un_refus_un_seul_chiffre_significatif_ne_suffit_pas():
    # OUT1V.HE : -40 millions à -0,09 donnent 444 millions à 5 % près, même si le voisin dit 442
    u = dict(devise='EUR')
    lus = [('2023-12-31', {'N': ex(-1e6, -0.0001, decimales={'base': 4}, **u), 'N-1': {}}),
           ('2024-12-31', {'N': ex(-40e6, -0.09, **u), 'N-1': {}}), ('2025-12-31', {'N': ex(-137e6, -0.31, decimales={'base': 3}, **u), 'N-1': {}})]
    lus[0][1]['N'] = ex(5.5e9, 0.5, **u)  # 11 milliards : plus de dix fois les autres, refusé
    assert completer(lignes((2023, None, 5500), (2024, None, -40), (2025, None, -137)), lus)[1] is None


def test_apres_une_correction_d_echelle_le_seuil_de_deux_pour_cent_vaut_toujours():
    from raccord import multiplier_bpa
    # ELK.OL 2023 : 0,0011 devient 0,11, à 4,5 % près : rien ; 2022 : 0,1509 devient 15,09
    x = dict(ex(72e6, 0.0011, devise='NOK', decimales={'base': 4}), bpa=0.0011, actions=65e9, actions_estime=1)
    multiplier_bpa(x, 100)
    assert 'actions' not in x
    x = dict(ex(9561e6, 0.1509, devise='NOK', decimales={'base': 4}), bpa=0.1509, actions=63e9, actions_estime=1)
    multiplier_bpa(x, 100)
    assert round(x['actions'] / 1e6) == 634
    # et le rapprochement des exercices ne le refait pas
    from raccord import accorder_actions
    g = lambda: dict(ex(72e6, 0.0011, devise='NOK', decimales={'base': 4}), bpa=0.0011)
    x, y = g(), dict(ex(488e6, 0.77, devise='NOK'), bpa=0.77)
    multiplier_bpa(x, 100)
    accorder_actions([x, y])
    assert 'actions' not in x and 'actions' in y


def test_balises_posees_l_une_pour_l_autre():
    """AREIT.PA, rapport 2022, faits réels : le dilué par action porte le nombre d'actions, et le nombre moyen de base le bénéfice par action."""
    from datetime import date
    from raccord import corriger_actions
    n, n1 = '2022-01-01T00:00:00/2023-01-01T00:00:00', '2021-01-01T00:00:00/2022-01-01T00:00:00'
    eur, par, act = 'iso4217:EUR', 'iso4217:EUR/xbrli:shares', 'xbrli:shares'
    faits = eu.faits_du_resume([[c, p, u, v] for c, u, a, b in [
        ('ifrs-full:ProfitLoss', eur, '89300000', '90300000'),
        ('ifrs-full:ProfitLossAttributableToOwnersOfParent', eur, '74400000', '72200000'),
        ('ifrs-full:AdjustedWeightedAverageShares', act, '1748412', '1748440'),
        ('ifrs-full:WeightedAverageShares', act, '42.57', '41.32'),
        ('ifrs-full:BasicEarningsLossPerShare', par, '42.57', '41.32'),
        ('ifrs-full:DilutedEarningsLossPerShare', par, '1748412', '1748440')] for p, v in ((n, a), (n1, b))])
    g = eu.grandeurs(faits, date(2022, 12, 31))
    for rang, nombre in (('N', 1748412), ('N-1', 1748440)):
        x = g[rang]
        assert 'dilue' not in x['_bpa'] and 'moy_base' not in x['_bpa'] and x['actions'] == nombre
        corriger_actions(x)
        assert x['actions'] == nombre  # et non 42,57, publié « 0,000 million »
    # la balise du nombre elle-même porte le montant par action : l'autre, sinon rien
    seul = eu.faits_du_resume([['ifrs-full:ProfitLossAttributableToOwnersOfParent', n, eur, '74400000'],
                               ['ifrs-full:AdjustedWeightedAverageShares', n, act, '42.57'],
                               ['ifrs-full:WeightedAverageShares', n, act, '1748412'],
                               ['ifrs-full:BasicEarningsLossPerShare', n, par, '42.57']])
    assert eu.grandeurs(seul, date(2022, 12, 31))['N']['actions'] == 1748412


@pytest.mark.parametrize('net, base, dilue', [
    (-112696e3, -4.74, 0.36),    # HAVI.OL 2022, redit par le rapport 2023
    (-81732e3, -0.741, 0.741),   # IGD.MI 2023 : la perte diluée écrite en positif
    (-30084e3, -0.273, 0.273),   # IGD.MI 2024
])
def test_un_dilue_de_signe_contraire_au_resultat_ne_vide_pas_le_nombre_du_benefice_de_base(net, base, dilue):
    from raccord import corriger_actions
    g = dict(ex(net, base, dilue=dilue, decimales={'base': len(str(base).split('.')[1]), 'dilue': 3}), actions=net / base, actions_estime=1)
    corriger_actions(g)
    assert g['actions'] == net / base
    # le signe de la base dément le résultat, ou la base est trop arrondie : la case reste vide
    for faux, decimales in ((-base, 3), (base, 0)):
        g = dict(ex(net, faux, dilue=-faux, decimales={'base': decimales}), actions=abs(net / base), actions_estime=1)
        corriger_actions(g)
        assert 'actions' not in g
