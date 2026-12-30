"""La lecture des comptes annuels américains, rapport par rapport (edgar/faits_annuels.py).

Les cas nommés viennent des données de la SEC du 24/12/2026 (tests/donnees/companyfacts-cas.json.gz : rapports annuels et circulaires
d'assemblée d'une soixantaine de sociétés, réduits aux étiquettes lues) ; les montants attendus sont ceux de leurs rapports, en millions de dollars."""
import functools
import gzip
import json
import os
import sys

import pytest

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(ICI), 'edgar'))
import faits_annuels as fa  # noqa: E402

M = 1_000_000


@functools.lru_cache
def cas():
    with gzip.open(os.path.join(ICI, 'donnees', 'companyfacts-cas.json.gz')) as f:
        return json.load(f)


@functools.lru_cache
def lire(symbole, *anciens):
    """{date de clôture: exercice} d'une société figée."""
    r = [fa.rapports(cas()[s]) for s in (symbole, *anciens)]
    return {x['fin']: x for x in fa.lire_exercices(*r)}


def rapport(depot, exercices, dates=None):
    """Un rapport construit, montants en millions : exercices {fin: {étiquette: montant}}, dates {jour: {étiquette: montant}}."""
    m = lambda d: {f: {e: v * M for e, v in p.items()} for f, p in (d or {}).items()}
    return {'depot': depot, 'exercices': m(exercices), 'dates': m(dates)}


def ventes_de(raps):
    return {x['fin'][:4]: x['v'].get('ca', 0) / M if 'ca' in x['v'] else None for x in fa.lire_exercices(raps)}


# --- Le chiffre d'affaires et le résultat net de vraies sociétés ----------------------------------------------------------

@pytest.mark.parametrize('symbole, fin, ventes, net', [
    ('ANET', '2025-12-31', 9005.7, 3511.4),   # une circulaire d'assemblée redonne ce résultat net un million de fois trop petit
    ('ANET', '2023-12-31', 5860.2, 2087.3),
    ('GIS', '2020-05-31', 17626.6, 2181.2),   # General Mills : l'étiquette de vente change en 2019
    ('GIS', '2016-05-29', 16563.1, 1697.4),
    ('TAP', '2014-12-31', 4146.3, 514.0),     # Molson Coors : l'étiquette porte les ventes avant droits d'accise (5 928)
    ('MTB', '2024-12-31', 9279.0, 2588.0),    # une banque : intérêts nets (6 852) + autres produits (2 427)
    ('AXP', '2024-12-31', 65949.0, 10129.0),  # American Express : « Revenues » n'est qu'une partie
    ('HUM', '2025-12-31', 129664.0, 1188.0),  # Humana : résultat avant impôt + charges oublie des produits (128 398)
    ('PLD', '2024-12-31', 8201.6, 3731.6),    # Prologis : résultat d'exploitation + charges d'exploitation donne 2 312
    ('SNX', '2016-11-30', 14061.8, 234.9),    # Synnex : marge brute + une partie du coût donne 2 246
    ('RDNT', '2012-12-31', 647.2, 59.8),      # RadNet : 85 sous « Revenues » dans un rapport, 647 prouvés dans les autres
    ('IONQ', '2022-12-31', 11.1, -48.5),
    ('TEVA', '2009-12-31', 13899.0, 2000.0),  # le rapport de 2012 donne aussi à 2009 les ventes de 2010
    ('VST', '2021-12-31', 12077.0, -1274.0),  # Vistra : les contrats avant pertes de couverture (17 700) dépassent le total
    ('GATX', '2025-12-31', 1740.4, 333.3),    # « avant impôt + charges » oublie des produits (1 485)
    ('RIG', '2014-12-31', 9185.0, -1839.0),   # Transocean : un coût dont le nom contient « Revenue » n'est pas un témoin
    ('CWEN', '2022-12-31', 1190.0, 582.0),    # Clearway : une plus-value de 1 292 dans le résultat d'exploitation
    ('MO', '2019-12-31', 19796.0, -1293.0),   # Altria, sans les droits d'accise…
    ('MO', '2021-12-31', 21111.0, 2475.0),    # … y compris les années où leur montant n'est pas balisé
    ('FCX', '2025-12-31', 25915.0, 2204.0),   # Freeport : 4 152 avec les minoritaires
    ('IBKR', '2025-12-31', 6205.0, 984.0),    # Interactive Brokers : 4 357 avec les minoritaires
    ('ARES', '2025-12-31', 5601.5, 527.4),    # Ares : avant impôt + charges - produits hors exploitation ; « Revenues » n'en est qu'une partie
    ('BKV', '2025-12-31', 1530.6, 179.2),     # deux totaux d'accord, contre une étiquette démentie les autres années (1 140,8)
    ('PM', '2014-12-31', 29767.0, 7493.0),    # Philip Morris : 80 106 avec les droits d'accise
    ('ALLY', '2015-12-31', 4861.0, 1289.0),   # Ally : le résultat des actions ordinaires est négatif, le résultat net ne l'est pas
    ('FCX2019', '2019-12-31', 14402.0, -239.0),  # Freeport : les minoritaires balisés avec le signe contraire
    ('SEAT', '2025-12-31', 450.5, -292.2),    # Vivid Seats : +806 sous l'étiquette du groupe, pour une perte de 721 au total
])
def test_les_ventes_et_le_resultat_net_du_rapport(symbole, fin, ventes, net):
    v = lire(symbole)[fin]['v']
    assert (round(v['ca'] / M, 1), round(v['net'] / M, 1)) == (ventes, net)


def test_sans_ventes_publiees_rien_n_est_devine():
    # Omeros n'a plus de ventes ; un rapport qui n'en parle pas laisse la case vide, et le reste est lu
    x = lire('OMER')['2024-12-31']
    assert 'ca' not in x['v'] and round(x['v']['net'] / M, 1) == -156.8


def test_une_erreur_d_echelle_ne_se_propage_pas():
    # Universe Pharmaceuticals : un rapport multiplie tout par mille
    assert {f[:4]: round(x['v']['ca'] / M, 1) for f, x in lire('UPC').items()} == {'2019': 33.2, '2020': 30.7, '2021': 48.0, '2022': 40.1, '2023': 32.3, '2024': 23.0}
    # Nebius : 8 921 millions en 2023, puis 9,8 une fois Yandex sorti ; ce n'est pas une erreur d'échelle
    assert round(lire('NBIS')['2023-12-31']['v']['ca'] / M, 1) == 9.8 and '2025-12-31' in lire('NBIS')


# --- Le choix de l'étiquette, sur des rapports construits -----------------------------------------------------------------

def test_l_etiquette_egale_au_compte_de_resultat_l_emporte():
    r = rapport('2026-02-01', {'2025-12-31': {'Revenues': 100, 'RevenueFromContractWithCustomerExcludingAssessedTax': 1200, 'GrossProfit': 120, 'CostOfRevenue': 1080}})
    assert ventes_de({'a': r}) == {'2025': 1200}


def test_une_etiquette_de_metier_seule_ne_dit_pas_si_c_est_un_total():
    assert ventes_de({'a': rapport('2013-02-01', {'2012-12-31': {'SalesRevenueGoodsNet': 60, 'NetIncomeLoss': 5}})}) == {'2012': None}
    total = {'SalesRevenueGoodsNet': 60, 'GrossProfit': 20, 'CostOfRevenue': 40, 'NetIncomeLoss': 5}
    assert ventes_de({'a': rapport('2013-02-01', {'2012-12-31': total})}) == {'2012': 60}
    # prouvée une année, elle sert pour l'année d'avant du même rapport
    assert ventes_de({'a': rapport('2013-02-01', {'2011-12-31': {'SalesRevenueGoodsNet': 55, 'NetIncomeLoss': 4}, '2012-12-31': total})}) == {'2011': 55, '2012': 60}


def test_un_benefice_plus_grand_que_des_ventes_sans_preuve():
    assert ventes_de({'a': rapport('2013-02-01', {'2012-12-31': {'Revenues': 3, 'NetIncomeLoss': 50}})}) == {'2012': None}


def test_les_charges_d_exploitation_ne_font_un_total_que_si_rien_ne_l_a_dementi():
    # la même façon de recalculer tombe juste trois ans, puis se trompe : l'étiquette publiée, toujours confirmée, l'emporte
    an = lambda ca, expl, charges: {'Revenues': ca, 'OperatingIncomeLoss': expl, 'OperatingExpenses': charges, 'NetIncomeLoss': 1}
    raps = {str(a): rapport(f'{a + 1}-02-01', {f'{a}-12-31': an(100, 10, 90)}) for a in range(2010, 2014)}
    raps['2014'] = rapport('2015-02-01', {'2014-12-31': an(110, 10, 30)})
    assert ventes_de(raps)['2014'] == 110


# --- Quel rapport parle ---------------------------------------------------------------------------------------------------

def test_seuls_les_rapports_annuels_et_les_exercices_finis_comptent():
    f = lambda form, val, filed='2025-02-01', end='2024-12-31', start='2024-01-01': {'form': form, 'val': val, 'filed': filed, 'accn': form + filed, 'end': end, 'start': start}
    faits = {'facts': {'us-gaap': {'NetIncomeLoss': {'units': {'USD': [
        f('10-K', 5 * M), f('DEF 14A', 5), f('10-Q', 6 * M), f('8-K', 7 * M), f('10-K', 8 * M, end='2024-09-30', start='2024-07-01'),
        f('10-K', 9 * M, end='2025-12-31', start='2025-01-01')]}}}}}  # un exercice clos après le dépôt : une date fausse
    assert [(x['fin'], x['v']['net']) for x in fa.lire_exercices(fa.rapports(faits))] == [('2024-12-31', 5 * M)]


def test_le_dernier_rapport_l_emporte_et_la_croissance_se_mesure_dans_un_seul():
    p = lambda ca, brut: {'Revenues': ca, 'GrossProfit': brut, 'CostOfRevenue': ca - brut, 'NetIncomeLoss': 10}
    raps = {'a': rapport('2024-02-01', {'2022-12-31': p(200, 80), '2023-12-31': p(210, 84)}),
            'b': rapport('2025-02-01', {'2023-12-31': p(105, 42), '2024-12-31': p(126, 50)})}  # une activité vendue, 2023 retraité
    x = {y['fin'][:4]: y for y in fa.lire_exercices(raps)}
    assert [x[a]['v']['ca'] / M for a in ('2022', '2023', '2024')] == [200, 105, 126]
    assert x['2023']['croissance'] == 1.05 and x['2024']['croissance'] == 1.2 and x['2022']['croissance'] is None


def test_un_changement_de_date_de_cloture_garde_les_deux_comptes():
    p = {'Revenues': 100, 'NetIncomeLoss': 10}
    raps = {'a': rapport('2023-08-01', {'2022-06-30': p, '2023-06-30': p}), 'b': rapport('2025-02-01', {'2024-12-31': p})}
    assert [x['fin'] for x in fa.lire_exercices(raps)] == ['2022-06-30', '2023-06-30', '2024-12-31']


def test_le_chiffre_d_une_annee_date_aussi_de_l_annee_d_avant():
    # Teva 2009 : le rapport de 2012 redonne 16 121, les ventes de 2010 ; les trois rapports d'avant disent 13 899
    p = lambda ca, net: {'Revenues': ca, 'NetIncomeLoss': net}
    raps = {'a': rapport('2011-02-15', {'2009-12-31': p(13899, 2000), '2010-12-31': p(16121, 3331)}),
            'b': rapport('2013-02-12', {'2009-12-31': p(16121, 2000), '2010-12-31': p(16121, 3331), '2011-12-31': p(18312, 2759)})}
    assert ventes_de(raps) == {'2009': 13899, '2010': 16121, '2011': 18312}
    # Hertz : 8 803 en 2016 comme en 2017, dans tous les rapports
    vrai = {'a': rapport('2017-02-15', {'2016-12-31': p(8803, -491)}), 'b': rapport('2018-02-15', {'2016-12-31': p(8803, -491), '2017-12-31': p(8803, 327)})}
    assert ventes_de(vrai) == {'2016': 8803, '2017': 8803}


def test_un_tableau_depuis_la_creation_n_est_pas_un_historique_de_comptes():
    faits = {'facts': {'us-gaap': {'NetIncomeLoss': {'units': {'USD': [
        {'form': '10-K', 'accn': 'a', 'filed': '2011-02-15', 'start': f'{a}-01-01', 'end': f'{a}-12-31', 'val': -a} for a in range(1995, 2011)]}}}}}
    assert [x['fin'][:4] for x in fa.lire_exercices(fa.rapports(faits))] == ['2007', '2008', '2009', '2010']


# --- Une autre entreprise sous le même numéro -----------------------------------------------------------------------------

@pytest.mark.parametrize('symbole, premier, ventes', [
    ('TLRY', '2019-05-31', 179.3),  # Aphria prend la place de Tilray en 2021 : ses comptes à elle, clos en mai
    ('KNX', '2015-12-31', 1183.0),  # Knight prend celle de Swift (4 229 en 2015)
    ('HLMN', '2019-12-28', 1214.4),  # Hillman, introduite en bourse par une société d'acquisition
])
def test_apres_une_fusion_seuls_restent_les_comptes_de_l_entreprise_qui_continue(symbole, premier, ventes):
    x = lire(symbole)
    assert min(x) == premier and round(x[premier]['v']['ca'] / M, 1) == ventes


def test_une_scission_ou_un_changement_de_methode_ne_coupe_rien():
    x = lire('GE')  # GE Vernova sort en 2024 : 2022 et 2023 republiés sans elle, les années d'avant restent
    assert [round(x[f'{a}-12-31']['v']['ca'] / M) for a in (2021, 2022, 2023, 2024)] == [56469, 29139, 35348, 38702]


def test_les_comptes_d_une_filiale_joints_a_part_sont_ecartes():
    # RadNet dépose chaque année les comptes d'une coentreprise, dans un 10-K/A : 12 millions de résultat, pas de ventes
    x = lire('RDNT')
    assert [round(x[f'{a}-12-31']['v']['net'] / M, 1) for a in (2013, 2014)] == [2.1, 1.4]
    assert round(x['2014-12-31']['v']['capitaux_propres'] / M, 1) == 5.4


def test_des_comptes_corriges_ne_sont_pas_une_autre_entreprise():
    # CytomX a refait ses comptes de 2019 à 2021 (57,5 de ventes devenus 26,9) : 2018, inchangé, prouve que c'est la même société
    x = lire('CTMX')
    assert min(x)[:4] == '2013' and round(x['2018-12-31']['v']['ca'] / M, 1) == 59.5


def test_un_exercice_date_apres_le_depot_ne_fait_pas_croire_a_une_autre_entreprise():
    assert [f[:4] for f in lire('LAKE')] == ['2021', '2022', '2023', '2024', '2025', '2026']


# --- Le bilan -------------------------------------------------------------------------------------------------------------

def test_un_bilan_date_de_deux_jours_voisins_dans_un_meme_rapport():
    # YETI, exercice clos le 3/1/2026 : dettes et loyers datés du 3/1, actif courant et capitaux propres du 2/1
    v = lire('YETI')['2026-01-03']['v']
    assert (v['actif_ct'], v['passif_ct'], v['capitaux_propres']) == (660326000, 334339000, 650276000)
    assert (v['dette_lt'], v['dette_ct'], v['loyers']) == (68301000, 4219000, 154989000)


def test_le_bilan_de_la_societe_d_acquisition_n_est_pas_celui_de_l_entreprise():
    # Hillman, clos le 26/12/2020 ; la société d'acquisition, le 31/12 : 1 million en caisse, 5 millions de capitaux propres
    v = lire('HLMN')['2020-12-26']['v']
    assert (v['tresorerie'], v['capitaux_propres'], v['actif_total']) == (21520000, 364587000, 2468618000)


def test_un_poste_absent_reste_vide():
    # Alliance Resource Partners (commandite) publie le capital des associés, pas de StockholdersEquity
    v = lire('ARLP')['2025-12-31']['v']
    assert 'capitaux_propres' not in v and v['ca'] == 2194811000


def test_un_groupe_de_postes_vient_d_un_seul_bilan():
    p = {'Revenues': 100, 'NetIncomeLoss': 10}
    lu = lambda total: fa.lire_exercices({
        'a': rapport('2024-02-01', {'2023-12-31': p}, {'2023-12-31': {'Assets': 50, 'LongTermDebtNoncurrent': 20, 'LongTermDebtCurrent': 3, 'Goodwill': 4}}),
        'b': rapport('2025-02-01', {'2023-12-31': p, '2024-12-31': p}, {'2023-12-31': {'Assets': total, 'LongTermDebtNoncurrent': 18}})})[0]['v']
    # un bilan retraité (un autre total) : sa dette ne se complète pas avec celle de l'ancien ; un groupe absent en vient
    v = lu(60)
    assert v['dette_lt'] == 18 * M and 'dette_ct' not in v and v['goodwill'] == 4 * M
    # le même bilan, moins détaillé : l'ancien rapport le complète
    v = lu(50)
    assert v['dette_lt'] == 18 * M and v['dette_ct'] == 3 * M


def test_le_bilan_vient_d_un_rapport_qui_porte_ce_bilan():
    # le rapport de 2024 redonne les capitaux propres et la trésorerie de 2022 dans d'autres tableaux, sans les placements ni les dettes
    v = lire('ALPHABET')['2022-12-31']['v']
    assert (v['tresorerie'] + v['placements']) / M == 113762 and v['passif_total'] - v['capitaux_totaux'] == 109120 * M
    # Walmart : 83 754 avec les minoritaires
    assert lire('WMT')['2023-01-31']['v']['capitaux_propres'] == 76693 * M
    # NVIDIA : le rapport suivant garde le même total, mais ne balise plus les placements
    v = lire('NVDA')['2025-01-26']['v']
    assert (v['tresorerie'] + v['placements']) / M == 43210


    # Marsh : une note sectorielle d'un rapport plus récent n'a que l'actif, sur un autre périmètre
    v = lire('MRSH')['2021-12-31']['v']
    assert (v['goodwill'] + v['incorporels']) / M == 19127 and v['passif_total'] == 34388 * M


def test_la_tresorerie_et_les_placements_publies_a_part():
    assert lire('F')['2014-12-31']['v']['treso_et_placements'] == 31150 * M  # Ford : les deux ensemble, dans un rapport plus récent
    v = lire('MMM')['2020-12-31']['v']  # 3M : un rapport plus récent n'a que les placements
    assert (v['tresorerie'] + v['placements']) / M == 5038


def test_des_placements_sans_duree_comptent_seulement_sur_preuve():
    # Copart, bilan du 31/07/2026 (10-K du 29/09/2026), en milliers : les placements sont dans l'actif circulant, sous une étiquette qui ne le dit pas
    copart = {'tresorerie': 1907901, 'placements_echeance': 2581901, 'actif_ct': 5568194, 'actif_total': 10027810, 'immobilisations': 3733220,
              'biens_loues': 83728, 'incorporels': 50477, 'goodwill': 511297, 'autres_actifs_lt': 80894}
    assert fa.placements_courants(copart) == 2581901
    assert fa.placements_courants(copart | {'placements': 12}) == 12  # une étiquette courante passe d'abord
    assert fa.placements_courants(copart | {'placements_echeance_lt': 5}) is None  # une part à long terme existe : on ne sait plus laquelle
    assert fa.placements_courants(copart | {'actif_ct': 5568194 - 2581901}) is None  # l'actif à long terme aurait un trou de leur taille
    assert fa.placements_courants({k: x for k, x in copart.items() if k != 'goodwill'}) is None  # un poste non nommé : pas de preuve
    assert fa.placements_courants({'tresorerie': 5}) is None


def test_des_capitaux_propres_negatifs_sans_minoritaires():
    assert lire('QUAD')['2025-12-31']['v']['capitaux_propres'] == 128600000  # Quad : -59,5 sous l'étiquette du groupe
    assert lire('MAS')['2025-12-31']['v']['capitaux_propres'] == -185 * M    # Masco : de vrais minoritaires, donc bien négatifs
    assert round(lire('STEP')['2026-03-31']['v']['capitaux_propres'] / M, 1) == -413.6  # StepStone : seuls les deux résultats nets le montrent


def test_le_nombre_d_actions_a_la_bonne_echelle():
    # McDonald's balise 716,4 au lieu de 716 400 000 ; le bénéfice par action le montre
    assert round(lire('MCD')['2025-12-31']['v']['actions'] / M, 1) == 716.4
    postes = lambda actions: {'EarningsPerShareBasic': 2.0, 'WeightedAverageNumberOfSharesOutstandingBasic': actions}
    assert fa.nombre_d_actions(postes(50000), 100 * M) == 50 * M
    assert fa.nombre_d_actions(postes(35000), 100 * M) == 35000  # 1 429 fois : ce n'est pas une affaire d'échelle


# --- La même société sous un ancien numéro --------------------------------------------------------------------------------

def exercices(**ventes_et_net):
    return [{'fin': f'{a[1:]}-12-31', 'rang': int(a[1:]), 'v': {'ca': ca * M, 'net': net * M, **({'capitaux_propres': cp[0] * M} if cp else {})}} for a, (ca, net, *cp) in ventes_et_net.items()]


def test_ancien_numero_prouve_par_deux_annees_identiques():
    nouveau = exercices(a2022=(17873, 5178), a2023=(17859, 5502), a2024=(20407, 6369))
    ancien = exercices(a2020=(16205, 4932), a2021=(19374, 5901), a2022=(17873, 5178), a2023=(17859, 5502))
    assert fa.suite_de(nouveau, ancien, False)
    une_seule = exercices(a2021=(19374, 5901), a2023=(17859, 5502))
    assert not fa.suite_de(nouveau, une_seule, False) and fa.suite_de(nouveau, une_seule, True)  # … sauf si le nom est le même


def test_ancien_numero_reconnu_par_les_capitaux_propres_apres_une_scission():
    # Ashland : 2015 republié sans Valvoline, au même résultat net et aux mêmes capitaux propres
    nouveau = exercices(a2014=(3900, 233, 3583), a2015=(3420, 309, 3037), a2016=(3019, -29, 3165))
    assert fa.suite_de(nouveau, exercices(a2013=(6091, 683, 4553), a2014=(6121, 233, 3583), a2015=(5387, 309, 3037)), False)


def test_un_ancien_numero_d_une_autre_activite_ou_sans_annee_de_plus_n_est_pas_repris():
    # Turning Point Brands et Standard Diversified, un ancien laboratoire dix fois plus petit devenu sa société de tête
    nouveau = exercices(a2014=(200, 10), a2015=(197, 9))
    assert not fa.suite_de(nouveau, exercices(a2013=(20, -1), a2014=(200, 10), a2015=(197, 9)), False)
    assert not fa.suite_de(nouveau, nouveau, True)
    # Kraft Heinz et Kraft : deux années identiques, mais le premier exercice commun est celui d'une autre entreprise
    kraft_heinz = exercices(a2014=(10922, 657, 7336), a2015=(18338, 634, 57871), a2016=(26300, 3596, 57460))
    assert not fa.suite_de(kraft_heinz, exercices(a2013=(18218, 2715, 5187), a2014=(18205, 1043, 4365), a2015=(18338, 634, 57871), a2016=(26300, 3596, 57460)), False)


def test_une_filiale_qui_publie_encore_ne_remplace_pas_sa_mere():
    # Norwegian Cruise Line et sa filiale NCL Corporation (623,7 en 2025, -122,7 en 2023)
    x = lire('NCLH', 'NCL')
    assert [round(x[f'{a}-12-31']['v']['net'] / M, 1) for a in (2023, 2024, 2025)] == [166.2, 910.3, 423.2]


def test_bunge_continue_sous_un_nouveau_numero():
    nouveau, ancien = lire('BG'), lire('BUNGE')
    assert fa.suite_de(list(nouveau.values()), list(ancien.values()), False)
    x = lire('BG', 'BUNGE')
    assert [f[:4] for f in x] == [str(a) for a in range(2017, 2025)] and min(nouveau) == '2021-12-31'
    assert x['2020-12-31']['v']['ca'] == 41404 * M and x['2024-12-31']['v']['ca'] == 53108 * M


# --- Les immobilisations sous leur nom de 2019 ----------------------------------------------------------------------------

@functools.lru_cache
def cas_immobilisations():
    with gzip.open(os.path.join(ICI, 'donnees', 'immobilisations-cas.json.gz')) as f:
        return json.load(f)


@pytest.mark.parametrize('symbole, fin, montant', [
    ('GOOGL', '2025-12-31', 246597.0),  # Alphabet change d'étiquette dans son rapport de 2025 ; 2024 porte les deux, au même montant
    ('GOOGL', '2023-12-31', 134345.0),
    ('META', '2025-12-31', 176400.0),   # Meta : jamais les deux à une même date ; brut - amortissements redonne le montant
    ('HD', '2026-02-01', 28021.0),
    ('MPC', '2019-12-31', 40870.0),     # Marathon Petroleum met d'abord sous ce nom ses seuls biens loués (525) : l'autre étiquette passe devant…
    ('MPC', '2025-12-31', 37397.0),     # … puis toute la ligne du bilan
    ('ALIT', '2023-12-31', 371.0),      # Alight : 21 sous ce nom dans le même rapport
    ('ALIT', '2025-12-31', 378.0),
    ('DAL', '2025-12-31', None),        # Delta : ni date commune, ni compte brut - amortissements : rien ne le prouve
    ('GM', '2025-12-31', None)])        # General Motors : encore un autre nom, qui ne compte pas les voitures louées
def test_immobilisations_avec_les_biens_loues(symbole, fin, montant):
    x = next(x for x in fa.lire_exercices(fa.rapports(cas_immobilisations()[symbole])) if x['fin'] == fin)
    assert x['v'].get('immobilisations') == (None if montant is None else montant * M)


NET, REUNIES = 'PropertyPlantAndEquipmentNet', 'PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization'
BRUTES, AMORTIES = REUNIES.replace('After', 'Before'), REUNIES.replace('AfterAccumulated', 'Accumulated')


@pytest.mark.parametrize('postes, avant, lu', [
    ({REUNIES: 80, BRUTES: 100, AMORTIES: 20}, {}, 80),
    ({REUNIES: 80, BRUTES: 100, AMORTIES: 30}, {}, None),                                  # le compte ne tombe pas juste
    ({REUNIES: 80}, {}, None),
    ({REUNIES: 80}, {NET: 70, REUNIES: 70}, 80),                                           # les deux noms donnaient le même montant l'an passé
    ({REUNIES: 80, BRUTES: 100, AMORTIES: 20}, {NET: 900, REUNIES: 70}, None),             # l'an passé, ce nom ne portait qu'une petite partie
    ({REUNIES: 80, BRUTES: 100, AMORTIES: 20, 'FinanceLeaseRightOfUseAsset': 80}, {}, None),  # les seuls biens loués
    ({REUNIES: 80, BRUTES: 100, AMORTIES: 20, 'Assets': 150, 'AssetsCurrent': 100}, {}, None),  # plus que tout l'actif à long terme
    ({NET: 60, REUNIES: 80, BRUTES: 100, AMORTIES: 20}, {}, 60)])                          # l'étiquette ordinaire passe toujours devant
def test_immobilisations_sur_preuve(postes, avant, lu):
    bilan = {'LiabilitiesAndStockholdersEquity': 500}
    raps = {'a': rapport('2025-02-01', {'2024-12-31': {'NetIncomeLoss': 5, 'Revenues': 50}}, {'2024-12-31': {**bilan, **avant}}),
            'b': rapport('2026-02-01', {'2025-12-31': {'NetIncomeLoss': 6, 'Revenues': 55}}, {'2025-12-31': {**bilan, **postes}})}
    x = fa.lire_exercices(raps)[-1]
    assert x['v'].get('immobilisations') == (None if lu is None else lu * M)


# --- Les biens publiés sur une autre ligne que les immobilisations ----------------------------------------------------------

@functools.lru_cache
def cas_biens_a_part():
    with gzip.open(os.path.join(ICI, 'donnees', 'biens-a-part-cas.json.gz')) as f:
        return json.load(f)


@pytest.mark.parametrize('symbole, montant', [
    ('PR', 57.1 + 16249.4),    # Permian Resources : ses puits sont sur une autre ligne, trois cents fois plus grande
    ('WSC', 390.2 + 3093.3),   # WillScot : ses bâtiments modulaires, donnés en location
    ('OTTR', 171.4 + 2705.3),  # Otter Tail : son réseau électrique
    ('TROX', 2007.0 + 608.0),  # Tronox : ses mines, plus petites que ses usines ; le compte de l'actif tombe juste avec elles
    ('HPE', None),             # Hewlett Packard Enterprise : 2 972 de matériel loué ; dedans ou à part, rien ne le dit
    ('NC', None),              # NACCO : ses puits, 22 % de ses immobilisations, même doute
    ('TPL', None),             # Texas Pacific Land : la note sur le pétrole porte cinq fois plus que les immobilisations lues
    ('DUK', 129959.0),         # Duke : la même ligne sous deux noms
    ('AWK', 30576.0),          # American Water : 37 955 avant amortissements, plus que tout l'actif à long terme : autre chose
    ('XOM', 299373.0),         # ExxonMobil : tout est sur la ligne ordinaire
    ('SAH', 1562.9 + 328.4),   # Sonic Automotive : ses concessions prises en location-financement ; le compte tombe juste avec elles
    ('AUPH', 2.1 + 73.9),      # Aurinia : son usine, prise en location-financement, trente fois plus que le reste
    ('USFD', None),            # US Foods : 575 de biens en location-financement, un cinquième du reste ; dedans ou à part, rien ne le dit
    ('FISV', 3084.0),          # Fiserv : les deux noms des immobilisations portent le même montant, donc les biens loués sont dedans
    ('WCC', 466.8)])           # Wesco : le compte tombe juste sans eux
def test_les_biens_publies_a_part(symbole, montant):
    x = fa.lire_exercices(fa.rapports(cas_biens_a_part()[symbole]))[-1]
    lu = x['v'].get('immobilisations')
    assert lu is None if montant is None else abs(lu / M - montant) < 0.1


BAIL = 'FinanceLeaseRightOfUseAsset'


@pytest.mark.parametrize('postes, lu', [
    # l'actif à long terme fait 1 000, les immobilisations 100
    ({'MineralPropertiesNet': 300}, 400),                                                  # plus grand que les immobilisations, et tient avec elles dans l'actif
    ({'MineralPropertiesNet': 300, 'Goodwill': 700}, None),                                # ne tient plus avec les écarts d'acquisition : quelque chose est compté deux fois
    ({'MineralPropertiesNet': 950}, None),                                                 # tient dans l'actif, mais pas avec les immobilisations : elles sont peut-être dedans
    ({'MineralPropertiesNet': 1100}, 100),                                                 # plus que tout l'actif à long terme : un montant avant amortissements
    ({'MineralPropertiesNet': 101}, 100),                                                  # la même ligne sous deux noms
    ({'MineralPropertiesNet': 60}, None),                                                  # plus petit : dedans ou à part, on ne sait pas
    ({'MineralPropertiesNet': 19}, 100),                                                   # même doute, mais trop petit pour fausser un rang
    ({'MineralPropertiesNet': 60, 'Goodwill': 890}, 100),                                  # pas la place pour les deux : les mines sont déjà dans les immobilisations
    ({'MineralPropertiesNet': 60, 'Goodwill': 700, 'OtherAssetsNoncurrent': 140}, 160),    # avec les mines, le compte de l'actif tombe juste
    ({'MineralPropertiesNet': 60, 'Goodwill': 700, 'OtherAssetsNoncurrent': 137}, None),   # à trois près : ce n'est pas juste
    ({'MineralPropertiesNet': 60, 'Goodwill': 700, 'OtherAssetsNoncurrent': 200}, 100),    # il tombe juste sans elles : elles sont dedans
    ({'MineralPropertiesNet': 15, 'Goodwill': 700, 'OtherAssetsNoncurrent': 185}, 115),    # petite, mais prouvée
    ({'MineralPropertiesNet': 300, 'RealEstateInvestmentPropertyNet': 400}, 800),          # deux lignes à part
    ({'MineralPropertiesNet': 500, 'RealEstateInvestmentPropertyNet': 450}, None),         # chacune tient, pas les deux
    ({'MineralPropertiesNet': 15, 'RealEstateInvestmentPropertyNet': 16}, None),           # deux petits doutes en font un grand
    ({'OilAndGasPropertyFullCostMethodNet': 300, 'OilAndGasPropertySuccessfulEffortMethodNet': 300}, 400),  # les deux méthodes de compte du pétrole : la même ligne
    ({'PropertyPlantAndEquipmentOtherNet': 300}, 400),
    ({'PropertyPlantAndEquipmentOtherNet': 60}, 100),                                      # « autres immobilisations » : une partie de la ligne
    ({'CapitalizedCostsOilAndGasProducingActivitiesNet': 119}, 100),
    ({'CapitalizedCostsOilAndGasProducingActivitiesNet': 130}, None),                      # la note du pétrole dit qu'il manque des puits
    ({'CapitalizedCostsOilAndGasProducingActivitiesNet': 300, 'OilAndGasPropertyFullCostMethodNet': 280}, 380),
    ({'MineralPropertiesNet': -300}, 100),
    ({BAIL: 300}, 400), ({BAIL: 60}, None),                                                # les biens pris en location-financement : la même règle…
    ({BAIL: 60, REUNIES: 160}, 160),                                                       # … et le nom de 2019, qui les compte toujours, peut trancher : à part
    ({BAIL: 60, REUNIES: 100}, 100),                                                       # dedans
    ({BAIL: 90, REUNIES: 100, BRUTES: 120, AMORTIES: 20, NET: None}, 100)])                # lues sous ce nom : ils y sont déjà
def test_les_biens_a_part_sur_preuve(postes, lu):
    bilan = {'LiabilitiesAndStockholdersEquity': 1500, 'Assets': 1500, 'AssetsCurrent': 500, NET: 100}
    postes = {e: x for e, x in {**bilan, **postes}.items() if x is not None}
    raps = {'a': rapport('2026-02-01', {'2025-12-31': {'NetIncomeLoss': 6, 'Revenues': 55}}, {'2025-12-31': postes})}
    assert fa.lire_exercices(raps)[-1]['v'].get('immobilisations') == (None if lu is None else lu * M)


def test_des_biens_a_part_sans_le_total_de_l_actif():
    raps = {'a': rapport('2026-02-01', {'2025-12-31': {'NetIncomeLoss': 6, 'Revenues': 55}}, {'2025-12-31': {NET: 100, 'MineralPropertiesNet': 300}})}
    assert 'immobilisations' not in fa.lire_exercices(raps)[-1]['v']


def test_des_biens_a_part_sans_immobilisations_ne_les_remplacent_pas():
    bilan = {'LiabilitiesAndStockholdersEquity': 1500, 'Assets': 1500, 'AssetsCurrent': 500, 'MineralPropertiesNet': 300}
    raps = {'a': rapport('2026-02-01', {'2025-12-31': {'NetIncomeLoss': 6, 'Revenues': 55}}, {'2025-12-31': bilan})}
    assert 'immobilisations' not in fa.lire_exercices(raps)[-1]['v']


# --- Les cases complétées sur preuve (29/12/2026) -------------------------------------------------------------------------

AI = 'IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest'
HORS, INTERETS = 'NonoperatingIncomeExpense', 'InterestExpense'


def resultat(**postes):
    base = {'Revenues': 1000, 'NetIncomeLoss': 80, 'CostsAndExpenses': 850, HORS: -50, AI: 100}
    base.update(postes)
    return {k: v for k, v in base.items() if v is not None}


def exploitation(*exercices):
    raps = {f'r{i}': rapport(f'{int(fin[:4]) + 1}-02-01', {fin: p}) for i, (fin, p) in enumerate(exercices)}
    return {x['fin'][:4]: x['v'].get('exploitation', 0) / M if 'exploitation' in x['v'] else None for x in fa.lire_exercices(raps)}


def test_le_resultat_d_exploitation_se_recompose_quand_le_compte_de_resultat_le_prouve():
    assert exploitation(('2024-12-31', resultat())) == {'2024': 150}
    assert exploitation(('2024-12-31', resultat(CostsAndExpenses=None, OperatingExpenses=850))) == {'2024': 150}


def test_pas_de_recomposition_sans_preuve():
    assert exploitation(('2024-12-31', resultat(**{HORS: None}))) == {'2024': None}  # les intérêts peuvent être dans les charges
    assert exploitation(('2024-12-31', resultat(**{AI: 120}))) == {'2024': None}  # le compte ne tombe pas juste
    assert exploitation(('2024-12-31', resultat(**{INTERETS: 70}))) == {'2024': None}  # des intérêts plus grands que le hors exploitation


def test_pas_de_recomposition_quand_une_autre_annee_la_dement():
    dementie = resultat(OperatingIncomeLoss=190)
    assert exploitation(('2023-12-31', dementie), ('2024-12-31', resultat())) == {'2023': 190, '2024': None}
    confirmee = resultat(OperatingIncomeLoss=150)
    assert exploitation(('2023-12-31', confirmee), ('2024-12-31', resultat())) == {'2023': 150, '2024': 150}


def capitaux(dates):
    x = fa.lire_exercices({'r': rapport('2025-02-01', {'2024-12-31': {'Revenues': 100, 'NetIncomeLoss': 5}}, {'2024-12-31': dates})})[0]
    return x['v'].get('capitaux_propres', 0) / M if 'capitaux_propres' in x['v'] else None


def test_les_capitaux_des_associes_quand_ils_bouclent_le_bilan():
    bilan = {'LiabilitiesAndStockholdersEquity': 500, 'Liabilities': 300}
    assert capitaux({**bilan, 'PartnersCapital': 200}) == 200
    assert capitaux({**bilan, 'MembersEquity': 200}) == 200
    # la part du groupe, les minoritaires bouclant le bilan
    assert capitaux({**bilan, 'PartnersCapital': 150, 'PartnersCapitalIncludingPortionAttributableToNoncontrollingInterest': 200}) == 150
    assert capitaux({**bilan, 'PartnersCapital': 90}) is None  # une partie seulement
    assert capitaux({'PartnersCapital': 200}) is None  # sans bilan, pas de preuve


def _bilan_usd(valeurs):
    return {'units': {'USD': [{'end': '2025-12-31', 'val': v, 'form': f, 'accn': a, 'filed': d} for v, f, a, d in valeurs]}}


@pytest.mark.parametrize('ecart_10q, annuel_balise, attendu', [
    (33380, False, 1283),  # Alphabet 2025 : le même écart d'acquisition, les incorporels ne sont qu'au trimestriel
    (33000, False, None),  # un autre écart d'acquisition : ce n'est pas le même bilan
    (33380, True, None),   # le rapport annuel dit déjà ses incorporels : rien n'est ajouté
])
def test_les_incorporels_donnes_seulement_par_les_trimestriels(ecart_10q, annuel_balise, attendu):
    annuel = ('10-K', 'k', '2026-02-05')
    suivant = ('10-Q', 'q', '2026-04-30')
    faits = {'Goodwill': _bilan_usd([(33380,) + annuel, (ecart_10q,) + suivant]),
             'IntangibleAssetsNetExcludingGoodwill': _bilan_usd([(1283,) + suivant])}
    if annuel_balise:
        faits['FiniteLivedIntangibleAssetsNet'] = _bilan_usd([(900,) + annuel])
    postes = fa.rapports({'facts': {'us-gaap': faits}})['k']['dates']['2025-12-31']
    assert postes.get('IntangibleAssetsNetExcludingGoodwill') == attendu
