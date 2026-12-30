"""Les compléments de lecture et les exercices d'avant (29/12/2026) : un essai par règle."""
import pytest
import importlib.util
import os
import sys
from datetime import date

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [RACINE, os.path.join(RACINE, 'esef')]
import complements as K  # noqa: E402
import construire_comptes_europe as eu  # noqa: E402

I = 'ifrs-full:'
COLONNES = ['fin_exercice'] + [c for c, _, _ in eu.CODES] + [eu.COUVERTURE[0]] + [c for c, _, _ in eu.HISTORIQUE] + eu.MONTANTS + eu.METHODES + eu.RESULTATS


def completer(g, v):
    K.completer(g, v)
    return g


def test_ventes_prouvees_par_la_marge_brute():
    base = {'brut': 40.0, 'cout_ventes': -60.0}
    assert completer(dict(base), {I + 'RevenueFromSaleOfGoods': 100.0})['ca'] == 100.0
    assert 'ca' not in completer(dict(base), {I + 'RevenueFromSaleOfGoods': 90.0})  # ne fait pas le compte de résultat : case vide
    assert completer(dict(base), {I + 'RevenueFromSaleOfGoods': 70.0, I + 'RevenueFromRenderingOfServices': 30.0})['ca'] == 100.0
    assert completer(dict(base), {K.garder('x:NetSales'): 100.0})['ca'] == 100.0
    assert 'ca' not in completer({'brut': 40.0}, {I + 'RevenueFromSaleOfGoods': 100.0})  # sans coût des ventes, pas de preuve
    assert completer(dict(base, ca=5.0), {I + 'RevenueFromSaleOfGoods': 100.0})['ca'] == 5.0


def test_amortissements():
    assert completer({}, {K.AMORTIS: 7.0})['amortissements'] == 7.0
    assert 'amortissements' not in completer({}, {I + 'AdjustmentsForDepreciationExpense': 3.0, I + 'AdjustmentsForAmortisationExpense': 4.0})


def test_achats_sous_un_nom_propre_a_la_societe():
    tout = K.garder('abc:PurchaseOfPropertyPlantAndEquipmentAndIntangibleAssets')
    assert completer({}, {tout: 9.0})['invest_corporels'] == 9.0
    assert 'invest_corporels' not in completer({'invest_incorporels': 1.0}, {tout: 9.0})  # une étiquette IFRS est là : rien n'est ajouté
    assert 'invest_corporels' not in completer({}, {K.garder('abc:InvestmentsInIntangibleAssets'): 2.0})  # les corporels manquent
    deux = {K.garder('abc:InvestmentsInIntangibleAssets'): 2.0, K.garder('abc:InvestmentsInPropertyPlantandEquipmentAssets'): 5.0}
    assert completer({}, deux)['invest_corporels'] == 7.0
    assert K.garder('abc:ProceedsFromSalesOfPropertyPlantAndEquipment') is None


def test_benefice_par_action_de_base_et_dilue():
    assert completer({}, {K.BPA: 1.5})['bpa'] == 1.5


def test_les_complements_ne_changent_pas_un_chiffre_deja_lu():
    avant = [['2024-12-31', 1.0, None]]
    apres = [['2024-12-31', 2.0, 3.0], ['2023-12-31', 4.0, None]]
    assert eu.fusionner(['fin_exercice', 'a', 'b'], avant, apres) == [['2023-12-31', 4.0, None], ['2024-12-31', 1.0, 3.0]]


def rapport(annee, ca, ca_avant, fin='-12-31'):
    faits = {I + 'Revenue': {}, I + 'ProfitLoss': {}}
    for a, x in ((annee, ca), (annee - 1, ca_avant)):
        periode = f'{a}-01-01T00:00:00/{a + 1}-01-01T00:00:00'
        faits[I + 'Revenue'][periode] = x
        faits[I + 'ProfitLoss'][periode] = x / 10
    return faits


def assembler(rapports):
    sortie, _ = eu.assembler([('X.PA', 'L', 'X', False)], lambda _: [(f, f) for f in sorted(rapports)], rapports.get, {}, COLONNES)
    return [(l[0], l[COLONNES.index('ca_m')]) for l in sortie['X.PA']['exercices']]


def test_le_premier_rapport_donne_aussi_l_annee_d_avant():
    assert assembler({'2021-12-31': rapport(2021, 2e8, 1e8)}) == [('2020-12-31', 100.0), ('2021-12-31', 200.0)]


def test_une_annee_sautee_vient_du_rapport_suivant():
    lignes = assembler({'2021-12-31': rapport(2021, 2e8, 1e8), '2023-12-31': rapport(2023, 4e8, 3e8)})
    assert [f[:4] for f, _ in lignes] == ['2020', '2021', '2022', '2023']


def test_les_annees_redonnees_sont_marquees():
    def sortie(rapports):
        return eu.assembler([('X.PA', 'L', 'X', False)], lambda _: [(f, f) for f in sorted(rapports)], rapports.get, {}, COLONNES)[0]['X.PA']
    assert sortie({'2021-12-31': rapport(2021, 2e8, 1e8)})['redonnes'] == ['2020-12-31']
    sans = rapport(2021, 2e8, 1e8)
    for c in (I + 'Revenue', I + 'ProfitLoss'):
        sans[c].pop('2020-01-01T00:00:00/2021-01-01T00:00:00')
    assert 'redonnes' not in sortie({'2021-12-31': sans})


def test_l_historique_garde_la_marque():
    spec = importlib.util.spec_from_file_location('decouper_historique', os.path.join(RACINE, 'historique', 'decouper.py'))
    h = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(h)
    fichier = {'colonnes': ['fin_exercice', 'ca_m'], 'societes': {
        'A.PA': {'exercices': [['2020-12-31', 1.0], ['2021-12-31', 2.0]], 'redonnes': ['2020-12-31']},
        'B.PA': {'exercices': [['2021-12-31', 2.0]]}}}
    res = h.choisir(fichier, 'esef')
    assert res['A.PA']['redonnes'] == ['2020-12-31'] and 'redonnes' not in res['B.PA']


def test_pas_d_annee_d_avant_quand_les_echelles_different():
    faits = rapport(2021, 2e8, 2e5)
    for c, cle in ((I + 'Assets', 'a'), (I + 'CurrentAssets', 'b'), (I + 'Equity', 'c')):
        faits[c] = {'2022-01-01T00:00:00': 9e8, '2021-01-01T00:00:00': 9e5}
    assert [f for f, _ in assembler({'2021-12-31': faits})] == ['2021-12-31']


def test_pas_plus_de_six_lignes():
    lignes = assembler({f'{a}-12-31': rapport(a, 1e8, 1e8) for a in range(2020, 2026)})
    assert len(lignes) == 6 and lignes[0][0] == '2020-12-31'


def test_date_de_l_exercice_d_avant_telle_que_le_rapport_l_ecrit():
    faits = {I + 'Revenue': {'2021-01-03T00:00:00/2022-01-02T00:00:00': 1.0}}
    assert eu.fin_precedente(faits, '2023-01-01') == '2022-01-01'
    assert eu.fin_precedente({}, '2023-01-01') is None


def test_nombre_d_actions_ajoute_trop_different():
    colonnes = ['fin_exercice', 'actions_m', 'dilution']
    avant = [['2023-12-31', 100.0, None]]
    lignes = [['2022-12-31', 30.0, 0.1], ['2023-12-31', 100.0, None]]
    assert eu.ecarter_actions_douteuses(colonnes, lignes, avant)[0] == ['2022-12-31', None, None]
    lignes[0][1] = 95.0
    assert eu.ecarter_actions_douteuses(colonnes, lignes, avant)[0][1] == 95.0


def test_zero_de_la_part_du_groupe_sans_minoritaires():
    bilan, avant = '2025-01-01T00:00:00', '2024-01-01T00:00:00'

    def cp(groupe, total, minoritaires=()):
        resume = [[I + 'EquityAttributableToOwnersOfParent', bilan, 'iso4217:GBP', groupe], [I + 'Equity', bilan, 'iso4217:GBP', total]]
        resume += [[I + 'NoncontrollingInterests', d, 'iso4217:GBP', x] for d, x in minoritaires]
        return eu.grandeurs(eu.faits_du_resume(resume), date(2024, 12, 31))['N']['capitaux_propres']
    assert cp(0, 167.0) == 167.0
    assert cp(0, 167.0, [(bilan, 167.0)]) == 0  # tout est aux minoritaires
    assert cp(0, 167.0, [(avant, 5.0)]) == 167.0  # des minoritaires d'un autre exercice ne comptent pas
    assert cp(100.0, 167.0) == 100.0
    # des faits qui ne viennent pas d'un rapport lu en entier : on ne sait pas s'il y a des minoritaires
    faits = {I + 'EquityAttributableToOwnersOfParent': {bilan: 0.0}, I + 'Equity': {bilan: 167.0}}
    assert eu.grandeurs(faits, date(2024, 12, 31))['N']['capitaux_propres'] == 0


def test_courant_avec_ce_qui_est_destine_a_la_vente():
    # Pernod Ricard, 30/06/2025 (millions) : 12 292 d'actif courant et 65 destinés à la vente, pour 37 080 d'actif dont 24 722 non courant
    vente, hors = K.COURANTS[0][2][1], K.COURANTS[0][1]
    g = {'actif_total': 37080.0, 'capitaux_totaux': 16226.0}
    v = {hors: 12292.0, vente: 65.0, K.COURANTS[0][3]: 24722.0, K.COURANTS[1][1]: 6442.0, K.COURANTS[1][3]: 14405.0}
    K.completer(g, v)
    assert g['actif_ct'] == 12357.0 and 'passif_ct' not in g  # 20 854 de dettes, 14 405 non courantes, 6 442 courantes : il en manque 7, rien n'est pris
    K.completer(g, dict(v, **{K.COURANTS[1][2][0]: 7.0}))  # les 7 destinés à la vente
    assert g['passif_ct'] == 6449.0
    # sans preuve (pas de total non courant), rien
    assert K.courants({'actif_total': 37080.0}, {hors: 12292.0}) == {}


def bilan_complete(actif, capitaux, anc, hors, vente, pnc, pct=None, vente_passif=None, **plus):
    """Les lignes d'un bilan rangé « courant hors vente » + « destiné à la vente », passées au lecteur."""
    (_, h, (va, _), na), (_, hp, (vp,), np_) = K.COURANTS
    g = dict({'actif_total': actif, 'capitaux_totaux': capitaux}, **plus)
    if pct is not None:
        g['passif_ct'] = pct
    v = {h: hors, va: vente, na: anc, np_: pnc}
    if vente_passif is not None:
        v[vp] = vente_passif
    return completer(g, v)


def test_passif_courant_balise_partiellement():
    # Wienerberger, 31/12/2022 (millions) : 14,76 de « passif courant » balisé, quand le bilan en demande 5 199,257 - 2 450,422 - 1 538,377 = 1 210,458
    g = bilan_complete(5199.257e6, 2450.422e6, 3259.121e6, 1917.005e6, 23.131e6, 1538.377e6, pct=14.76e6)
    assert g['actif_ct'] == 1940.136e6 and 'passif_ct' not in g  # rien ne le remplace : vide, et la liquidité avec lui
    assert eu.ratios(g, {})[[c for c, _, _ in eu.CODES].index('liquidite')] is None


def test_passif_courant_sans_ce_qui_est_destine_a_la_vente():
    # Kemira, 31/12/2023 (millions) : 884,9 publiés comme passif courant, sans les 104,8 liés aux actifs destinés à la vente
    g = bilan_complete(3489.3e6, 1684.2e6, 2050.9e6, 1182.7e6, 255.6e6, 815.4e6, pct=884.9e6, vente_passif=104.8e6)
    assert g['actif_ct'] == 1438.3e6 and round(g['passif_ct'] / 1e6, 1) == 989.7


def test_bilan_coherent_reste_rempli():
    g = bilan_complete(1000.0, 400.0, 600.0, 380.0, 20.0, 250.0, pct=350.0, vente_passif=7.0)
    assert g['actif_ct'] == 400.0 and g['passif_ct'] == 350.0  # le passif publié ferme le bilan : la part « à vendre » y est déjà
    # publié en millions : un arrondi d'une unité ferme encore le bilan (DOF 2025 : 2 044 + 1 514 + 591 pour 4 150)
    g = bilan_complete(4150e6, 2044e6, 3079e6, 1071e6, 0.0, 1514e6, pct=591e6)
    assert g['passif_ct'] == 591e6
    # sans total des capitaux propres, la part du groupe ne sert que si elle ferme le bilan (Arjo 2025, sans minoritaires)
    g = bilan_complete(14977e6, None, 10654e6, 4204e6, 119e6, 3757e6, pct=3762e6, capitaux_propres=7457e6)
    assert g['passif_ct'] == 3762e6
    assert 'passif_ct' not in bilan_complete(14977e6, None, 10654e6, 4204e6, 119e6, 3757e6, pct=3762e6, capitaux_propres=7000e6)


def test_actif_courant_qui_ne_ferme_pas_le_bilan():
    g = bilan_complete(1000.0, 400.0, 600.0, 380.0, 0.0, 250.0, pct=350.0)  # 380 pour 400 : l'actif courant est refusé, le passif lu reste tel quel
    assert 'actif_ct' not in g and g['passif_ct'] == 350.0


@pytest.mark.parametrize('actif, capitaux, anc, lu, hors, vente_passif, pnc, vente, actif_ct, liquidite', [
    # Clariane, 31/12/2023 : 1 977 d'actif courant balisé sans les 521 destinés à la vente
    (15180.911, 3937.47, 12682.413, 1977.035, 3118.73, 267.12, 7857.591, 521.463, 2498.498, 0.7379),
    # Tele2, 31/12/2025 : 6 395 d'actif courant balisé, quand le total moins le non courant en fait 7 512
    (62880.0, 22267.0, 55368.0, 6395.0, 12692.0, 499.0, 27423.0, None, 7512.0, 0.5695),
], ids=['Clariane', 'Tele2'])
def test_passif_courant_complete_et_actif_courant_sans_ce_qui_est_a_vendre(actif, capitaux, anc, lu, hors, vente_passif, pnc, vente, actif_ct, liquidite):
    (_, _, (va, _), na), (_, hp, (vp,), np_) = K.COURANTS
    g = {'actif_total': actif * 1e6, 'capitaux_totaux': capitaux * 1e6, 'actif_ct': lu * 1e6}
    v = {na: anc * 1e6, np_: pnc * 1e6, hp: hors * 1e6, vp: vente_passif * 1e6}
    if vente:
        v[va] = vente * 1e6
    K.completer(g, v)
    assert round(g['actif_ct'] / 1e6, 3) == actif_ct
    assert round(g['actif_ct'] / g['passif_ct'], 4) == liquidite


def test_passif_courant_complete_sans_actif_de_la_meme_famille():
    (_, _, (va, _), na), (_, hp, (vp,), np_) = K.COURANTS
    g = {'actif_total': 1000e6, 'capitaux_totaux': 400e6, 'actif_ct': 300e6}
    K.completer(g, {hp: 200e6, vp: 50e6, np_: 350e6, va: 40e6})  # pas de total non courant de l'actif : rien ne dit ce que compte l'actif courant
    assert 'passif_ct' not in g and g['actif_ct'] == 300e6


def test_la_colonne_de_l_actif_courant_est_celle_que_compte_la_liquidite():
    colonnes = ['fin_exercice', 'liquidite', 'actif_ct_m']
    avant = [['2024-12-31', 1.2, 100.0], ['2025-12-31', None, 6395.0]]
    apres = [['2024-12-31', 1.3, 110.0], ['2025-12-31', 0.5695, 7512.0]]
    assert eu.fusionner(colonnes, avant, apres) == [['2024-12-31', 1.2, 100.0], ['2025-12-31', 0.5695, 7512.0]]
