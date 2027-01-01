"""La monnaie des comptes (faits_annuels.monnaie_des_comptes) : une société qui tient ses comptes en yuans, en dollars de Hong Kong ou de
Singapour et recopie la dernière année en dollars « pour la commodité du lecteur » est lue dans sa monnaie, pour tous ses exercices.

Cas figés (donnees/companyfacts-devises.json.gz), tirés de l'archive de la SEC du 24/12/2026 : BABA, PDD (yuan), FUTU (dollar de Hong
Kong), RYDE (dollar de Singapour), HTLM (comptes en dollars, recopiés en dollar de Singapour), JOYY (passée du yuan au dollar), AAPL et KO
(témoins, sans seconde monnaie)."""
import gzip
import json
import os
import zipfile
from datetime import date

import pytest

from test_comptes_us import ICI, M, lancer, us

with gzip.open(os.path.join(ICI, 'donnees', 'companyfacts-devises.json.gz')) as _f:
    DEV = json.load(_f)

# (monnaie, clôture, chiffre d'affaires en millions, clôture d'avant, son chiffre d'affaires, bénéfice par action de base)
COMPTES = {'BABA': ('CNY', '2026-03-31', 1023670.0, '2023-03-31', 868687.0, 5.7),
           'PDD': ('CNY', '2025-12-31', 431845.713, '2022-12-31', 130557.589, 17.5),
           'FUTU': ('HKD', '2025-12-31', 22846.898, '2022-12-31', 7614.027, 10.17),
           'RYDE': ('SGD', '2025-12-31', 12.506, '2022-12-31', 8.825, -0.4)}


def publier(tmp_path, monkeypatch, symboles):
    """(publié, historique, fiches de comptes-us.json, manques) des cas figés demandés."""
    cas = [DEV[s] for s in symboles]
    p, h = lancer(tmp_path, monkeypatch, {x['cik']: x['companyfacts'] for x in cas},
                  [[x['cik'], x['nom'], s, x['place']] for s, x in zip(symboles, cas)])
    lu = lambda n: json.loads((tmp_path / n).read_text())['societes']
    return p, h, lu('comptes-us.json'), lu('manques-us.json')


def lecteur(tmp_path, symbole):
    with zipfile.ZipFile(tmp_path / 'a.zip', 'w') as z:
        z.writestr(f'CIK{DEV[symbole]["cik"]:010d}.json', json.dumps(DEV[symbole]['companyfacts']))
    return us.Archive(str(tmp_path / 'a.zip')).societe(DEV[symbole]['cik'])[1]


@pytest.mark.parametrize('symbole', COMPTES)
def test_les_comptes_dans_leur_monnaie(tmp_path, monkeypatch, symbole):
    monnaie, fin, ca, avant, ca_avant, _ = COMPTES[symbole]
    p, h, fiches, _ = publier(tmp_path, monkeypatch, [symbole])
    assert fiches[symbole]['devise'] == monnaie
    assert (p[symbole][fin]['ca_m'], p[symbole][avant]['ca_m']) == (ca, ca_avant)
    assert (h[symbole][fin]['ca_m'], h[symbole][avant]['ca_m']) == (ca, ca_avant)


@pytest.mark.parametrize('symbole', COMPTES)
def test_les_montants_par_action_suivent(tmp_path, symbole):
    _, fin, *_, bpa = COMPTES[symbole]
    raps = sorted(lecteur(tmp_path, symbole).values(), key=lambda r: r['depot'])
    lus = [r['exercices'][fin] for r in raps if fin in r['exercices']]
    assert lus[-1]['EarningsPerShareBasic'] == bpa
    assert lus[-1]['WeightedAverageNumberOfDilutedSharesOutstanding'] > 1e6  # un nombre d'actions n'a pas de monnaie : toujours lu


def test_des_comptes_en_dollars_recopies_dans_une_autre_monnaie_restent_en_dollars(tmp_path, monkeypatch):
    assert us.fa.autres_monnaies(DEV['HTLM']['companyfacts']) == {'SGD'}
    assert us.fa.monnaie_des_comptes(DEV['HTLM']['companyfacts'])[0] == 'USD'
    p, _, fiches, _ = publier(tmp_path, monkeypatch, ['HTLM'])
    assert fiches['HTLM']['devise'] == 'USD' and p['HTLM']['2025-12-31']['ca_m'] == 377.876


def test_apres_un_changement_de_monnaie_les_comptes_d_avant_ne_sont_pas_lus(tmp_path):
    # JOYY : des comptes en yuans jusqu'au rapport 2020, en dollars depuis ; le rapport en yuans recopiait 2020 en dollars
    monnaie, seulement = us.fa.monnaie_des_comptes(DEV['JOYY']['companyfacts'])
    tous = us.fa.rapports(DEV['JOYY']['companyfacts'])
    assert monnaie == 'USD' and min(r['depot'] for n, r in tous.items() if n in seulement) > '2022'
    assert set(lecteur(tmp_path, 'JOYY')) == set(tous) & seulement and len(set(tous) - seulement) >= 1


def test_temoins_sans_seconde_monnaie(tmp_path, monkeypatch):
    for s in ('AAPL', 'KO'):
        assert us.fa.monnaie_des_comptes(DEV[s]['companyfacts']) == ('USD', None)
    p, _, fiches, _ = publier(tmp_path, monkeypatch, ['AAPL', 'KO'])
    assert [fiches[s]['devise'] for s in ('AAPL', 'KO')] == ['USD', 'USD']
    assert (p['AAPL']['2025-09-27']['ca_m'], p['KO']['2025-12-31']['ca_m']) == (416161.0, 47941.0)


def en_deux_monnaies(nom, annees, converties=(), annuel='10-K'):
    """{année: {étiquette: millions de yuans}}, un rapport par année ; `converties` : les années recopiées en dollars (7 yuans pour un)."""
    faits = {}
    for a, postes in annees.items():
        for e, v in postes.items():
            for monnaie, x in [('CNY', v)] + ([('USD', v / 7)] if a in converties else []):
                faits.setdefault(e, {'units': {}})['units'].setdefault(monnaie, []).append(
                    {'start': f'{a}-01-01', 'end': f'{a}-12-31', 'val': round(x * M), 'accn': f'{nom}-{a}', 'form': annuel, 'filed': f'{a + 1}-02-15'})
    return {'entityName': nom, 'facts': {'us-gaap': faits}}


def postes(a):
    return {'Revenues': 700 + 7 * a % 100, 'NetIncomeLoss': 70 + a % 100, 'ProfitLoss': 70 + a % 100, 'StockholdersEquity': 1400 + a % 100}


def test_deux_monnaies_aussi_presentes_l_une_que_l_autre(tmp_path, monkeypatch):
    # laquelle est la conversion ne se voit pas : rien n'est publié, et la raison est écrite
    d = en_deux_monnaies('AAA', {a: postes(a) for a in (2024, 2025)}, converties=(2024, 2025))
    p, _ = lancer(tmp_path, monkeypatch, {1: d}, [[1, 'AAA Inc', 'AAA', 'NYSE']])
    manques = json.loads((tmp_path / 'manques-us.json').read_text())['societes']
    assert p == {} and manques['AAA']['raison'] == 'illisible' and 'monnaie' in manques['AAA']['detail']


def plein(d, monnaie='CNY'):
    """Des montants de plus dans le dernier rapport, tenus dans la monnaie des comptes seulement : la conversion ne recopie pas tout."""
    dernier = max((f for x in d['facts']['us-gaap'].values() for f in x['units'].get(monnaie, [])), key=lambda f: f['end'])
    for i, e in enumerate(('OperatingIncomeLoss', 'Assets', 'Liabilities', 'AssetsCurrent', 'LiabilitiesCurrent', 'Goodwill')):
        d['facts']['us-gaap'].setdefault(e, {'units': {}})['units'].setdefault(monnaie, []).append(
            {**{k: v for k, v in dernier.items() if k not in ('start', 'val')}, 'val': (i + 1) * M,
             **({'start': dernier['start']} if e == 'OperatingIncomeLoss' else {})})
    return d


def test_l_ancien_numero_est_lu_dans_la_meme_monnaie(tmp_path, monkeypatch):
    nouveau = plein(en_deux_monnaies('AAA', {a: postes(a) for a in range(2023, 2026)}, converties=(2025,)))
    ancien = plein(en_deux_monnaies('VIEUX', {a: postes(a) for a in range(2016, 2025)}, converties=(2024,)))
    p, t = lancer(tmp_path, monkeypatch, {1: nouveau, 2: ancien}, [[1, 'AAA Inc', 'AAA', 'NYSE']])
    assert {a[:4]: l['ca_m'] for a, l in t['AAA'].items()} == {str(a): float(postes(a)['Revenues']) for a in range(2016, 2026)}


def test_les_trimestres_dans_la_monnaie_des_comptes(tmp_path, monkeypatch):
    import construire_trimestres_us as ct
    monkeypatch.setattr(ct, '_zip', None)  # l'archive ouverte par un essai d'avant
    d = plein(en_deux_monnaies('AAA', {2025: postes(2025)}, converties=(2025,)))
    for monnaie, x in (('CNY', 210), ('USD', 30)):
        for e in ('Revenues', 'NetIncomeLoss', 'ProfitLoss'):
            d['facts']['us-gaap'][e]['units'][monnaie].append(
                {'start': '2026-01-01', 'end': '2026-03-31', 'val': x * M, 'accn': 'AAA-T1', 'form': '10-Q', 'filed': '2026-05-01'})
    d['facts']['us-gaap']['OperatingIncomeLoss']['units']['CNY'].append(
        {'start': '2026-01-01', 'end': '2026-03-31', 'val': 7 * M, 'accn': 'AAA-T1', 'form': '10-Q', 'filed': '2026-05-01'})
    with zipfile.ZipFile(tmp_path / 't.zip', 'w') as z:
        z.writestr('CIK0000000001.json', json.dumps(d))
    _, monnaie, lignes = ct.societe((str(tmp_path / 't.zip'), 'AAA', 1, 'CNY'))
    assert monnaie == 'CNY' and dict(zip(ct.COLONNES, lignes[-1]))['ca_m'] == 210.0


# --- Ce que la relecture du 30/12 a trouvé : une lecture hors des dollars ordinaires est plus stricte ---------------------------------

FLUX = ('Revenues', 'NetIncomeLoss', 'ProfitLoss', 'OperatingIncomeLoss', 'NetCashProvidedByUsedInOperatingActivities',
        'PaymentsToAcquirePropertyPlantAndEquipment', 'WeightedAverageNumberOfSharesOutstandingBasic', 'WeightedAverageNumberOfDilutedSharesOutstanding', 'InterestPaidNet')


def bilan(**plus):
    """Un exercice : ses ventes, ses flux et un bilan complet, en millions de yuans."""
    return {'Revenues': 700, 'NetIncomeLoss': 70, 'ProfitLoss': 70, 'OperatingIncomeLoss': 90,
            'NetCashProvidedByUsedInOperatingActivities': 120, 'PaymentsToAcquirePropertyPlantAndEquipment': 20,
            'Assets': 5000, 'LiabilitiesAndStockholdersEquity': 5000, 'Liabilities': 3000, 'StockholdersEquity': 2000,
            'AssetsCurrent': 2500, 'LiabilitiesCurrent': 1500, 'CashAndCashEquivalentsAtCarryingValue': 800, **plus}


def sans(postes_, *etiquettes):
    return {e: v for e, v in postes_.items() if e not in etiquettes}


def deposer(*rapports):
    """rapports : (année du dépôt, formulaire, {exercice: {étiquette: millions de yuans}}). Le dernier exercice de chaque rapport est
    recopié en dollars (7 yuans pour un)."""
    faits = {}
    for depot, forme, exercices in rapports:
        for a, p in exercices.items():
            for e, v in p.items():
                actions = e.startswith('WeightedAverage')
                unites = [('shares', v)] if actions else [('CNY', v)] + ([('USD', v / 7)] if a == max(exercices) else [])
                for unite, x in unites:
                    faits.setdefault(e, {'units': {}})['units'].setdefault(unite, []).append(
                        {**({'start': f'{a}-01-01'} if e in FLUX else {}), 'end': f'{a}-12-31', 'val': round(x * M),
                         'accn': f'R-{depot}-{forme}', 'form': forme, 'filed': f'{depot}-04-15'})
    d = {'entityName': 'AAA', 'facts': {'us-gaap': faits}}
    # la conversion ne recopie pas tout : des montants de plus, tenus dans la monnaie des comptes seulement
    for i, e in enumerate(('DepreciationDepletionAndAmortization', 'IncomeTaxExpenseBenefit', 'InterestExpense', 'ResearchAndDevelopmentExpense',
                           'SellingGeneralAndAdministrativeExpense', 'CostOfRevenue', 'GrossProfit')):
        for depot, forme, exercices in rapports:
            a = max(exercices)
            d['facts']['us-gaap'].setdefault(e, {'units': {}})['units'].setdefault('CNY', []).append(
                {'start': f'{a}-01-01', 'end': f'{a}-12-31', 'val': (i + 1) * M, 'accn': f'R-{depot}-{forme}', 'form': forme,
                 'filed': f'{depot}-04-15'})
    return d


def publie(tmp_path, monkeypatch, d, fin='2025-12-31'):
    """(fiche, ligne d'historique) de l'exercice `fin` de la société de `d`."""
    p, h = lancer(tmp_path, monkeypatch, {1: d}, [[1, 'AAA Inc', 'AAA', 'NYSE']])
    assert json.loads((tmp_path / 'comptes-us.json').read_text())['societes']['AAA']['devise'] == 'CNY'
    return p['AAA'][fin], h['AAA'].get(fin)


def trois_ans(dernier, **avant):
    return deposer(*[(a + 1, '20-F', {a: bilan(**avant)}) for a in (2023, 2024)], (2026, '20-F', {2025: dernier}))


def test_un_zero_dette_se_prouve_par_un_bilan(tmp_path, monkeypatch):
    f, _ = publie(tmp_path, monkeypatch, trois_ans(bilan()))  # un bilan sans aucune dette : zéro prouvé
    assert f['dette_fin_m'] == 0.0


def test_pas_de_zero_dette_sans_bilan(tmp_path, monkeypatch):
    # AMBO 2021, HOLO 2021 : des ventes et des capitaux propres, aucun total du bilan
    f, _ = publie(tmp_path, monkeypatch, trois_ans(sans(bilan(), 'Assets', 'LiabilitiesAndStockholdersEquity', 'Liabilities')))
    assert f['dette_fin_m'] is None


def test_pas_de_zero_dette_quand_une_dette_n_est_pas_lue(tmp_path, monkeypatch):
    # CANG 2023 : le bilan porte un emprunt sous un nom que le calcul ne lit pas
    f, _ = publie(tmp_path, monkeypatch, trois_ans(bilan(LoansPayableToBankCurrent=50)))
    assert f['dette_fin_m'] is None


def test_pas_de_zero_dette_quand_un_autre_depot_de_la_date_en_porte_une(tmp_path, monkeypatch):
    # 2022 n'est convertie par aucun rapport : l'année est lue dans le dernier dépôt, qui ne dit plus la dette du premier
    d = deposer((2024, '20-F', {2022: bilan(ShortTermBorrowings=110), 2023: bilan()}),
                (2026, '20-F', {2022: bilan(Assets=4900, LiabilitiesAndStockholdersEquity=4900), 2025: bilan()}))
    _, h = publie(tmp_path, monkeypatch, d, '2022-12-31')
    assert h['dette_fin_m'] is None


def test_un_credit_bail_balise_au_dela_de_son_total_vide_la_dette(tmp_path, monkeypatch):
    # WDH 2021 : des loyers d'exploitation balisés comme du crédit-bail, à côté d'un total de crédit-bail de 0,264
    f, _ = publie(tmp_path, monkeypatch, trois_ans(bilan(FinanceLeaseLiability=1, FinanceLeaseLiabilityCurrent=44,
                                                         FinanceLeaseLiabilityNoncurrent=14)))
    assert (f['dette_fin_m'], f['dette']) == (None, None)


def test_un_total_de_loyers_dementi_par_ses_parts_et_les_biens_loues(tmp_path, monkeypatch):
    # AIFU 2021 : OperatingLeaseLiability à 0,7 à côté de 87 et 128, et de 225 de biens loués
    f, _ = publie(tmp_path, monkeypatch, trois_ans(bilan(OperatingLeaseLiability=1, OperatingLeaseLiabilityCurrent=87,
                                                         OperatingLeaseLiabilityNoncurrent=128, OperatingLeaseRightOfUseAsset=225)))
    assert f['dette'] == round(215 / 2000, 4)


def test_les_incorporels_d_un_seul_depot(tmp_path, monkeypatch):
    # AIFU 2021 : le rapport d'après balise l'écart d'acquisition comme « incorporels hors écart d'acquisition » : compté deux fois
    d = deposer((2024, '20-F', {2023: bilan()}), (2025, '20-F', {2024: bilan(Goodwill=110)}),
                (2026, '20-F', {2024: sans(bilan(IntangibleAssetsNetExcludingGoodwill=110), 'CashAndCashEquivalentsAtCarryingValue'),
                                2025: bilan()}))
    _, h = publie(tmp_path, monkeypatch, d, '2024-12-31')
    assert h['incorporels_m'] == 110.0


def au_temoin(monkeypatch, millions):
    """Ces essais jugent la lecture d'une année que rien ne convertit : on lui donne le témoin, que la règle de publication exige."""
    monkeypatch.setattr(us, 'temoins_de_dette', lambda archive, numeros, exos, devise: [x.update(temoins_dette=[millions]) for x in exos])


def test_la_dette_d_un_seul_depot(tmp_path, monkeypatch):
    # UXIN 2023, LX 2021 : un emprunt du premier rapport ajouté à la part courante retraitée du suivant
    d = deposer((2024, '20-F', {2022: bilan(LongTermDebtNoncurrent=290, ShortTermBorrowings=20), 2023: bilan()}),
                (2026, '20-F', {2022: bilan(LongTermDebtNoncurrent=290, LongTermDebtCurrent=160), 2025: bilan()}))
    au_temoin(monkeypatch, 450)
    _, h = publie(tmp_path, monkeypatch, d, '2022-12-31')
    assert h['dette_fin_m'] == 450.0


def test_le_total_de_la_dette_longue_couvre_son_detail(tmp_path, monkeypatch):
    # Jinko 2023 : le rapport suivant détaille la dette longue sous d'autres noms, sans en redonner le total
    d = deposer((2024, '20-F', {2022: bilan(LongTermDebt=1400, LongTermNotesPayable=240), 2023: bilan()}),
                (2026, '20-F', {2022: bilan(LongTermNotesPayable=240, LongTermLoansPayable=1120), 2025: bilan()}))
    au_temoin(monkeypatch, 1400)
    _, h = publie(tmp_path, monkeypatch, d, '2022-12-31')
    assert h['dette_fin_m'] == 1400.0


def test_les_flux_d_un_seul_depot(tmp_path, monkeypatch):
    d = deposer((2024, '20-F', {2022: bilan(), 2023: bilan()}),
                (2026, '20-F', {2022: sans(bilan(), 'PaymentsToAcquirePropertyPlantAndEquipment') | {'NetCashProvidedByUsedInOperatingActivities': 500},
                                2025: bilan()}))
    _, h = publie(tmp_path, monkeypatch, d, '2022-12-31')
    assert h['fcf_m'] in (None, 500.0)  # jamais 500 moins les 20 d'un autre dépôt


def test_une_valeur_isolee_que_deux_depots_dementent(tmp_path, monkeypatch):
    # SEED 2016 : la trésorerie des seules activités poursuivies, redonnée entière par les rapports d'avant et d'après. 2022 n'est convertie par
    # aucun rapport : c'est la règle des dépôts qui joue
    d = deposer((2024, '20-F', {2022: bilan(CashAndCashEquivalentsAtCarryingValue=545), 2023: bilan()}),
                (2025, '20-F', {2022: bilan(CashAndCashEquivalentsAtCarryingValue=36), 2024: bilan()}),
                (2026, '20-F', {2022: {'CashAndCashEquivalentsAtCarryingValue': 545}, 2025: bilan()}))
    _, h = publie(tmp_path, monkeypatch, d, '2022-12-31')
    assert h['treso_m'] == 545.0


def test_un_nombre_d_actions_incroyable_n_est_pas_publie(tmp_path, monkeypatch):
    # FXHO : 721 actions après des regroupements mal reportés
    petit = {'WeightedAverageNumberOfSharesOutstandingBasic': 721 / M, 'WeightedAverageNumberOfDilutedSharesOutstanding': 721 / M}
    f, h = publie(tmp_path, monkeypatch, trois_ans(bilan(**petit)))
    assert f['actions_m'] is None


def test_le_rectificatif_remplace_l_exercice_qu_il_retraite(tmp_path, monkeypatch):
    # CCM 2025 : le 20-F/A change le résultat et ne redonne pas de ventes ; les ventes du premier dépôt ne valent plus
    d = deposer((2024, '20-F', {2023: bilan()}), (2025, '20-F', {2024: bilan()}), (2026, '20-F', {2025: bilan(Revenues=460)}),
                (2027, '20-F/A', {2025: sans(bilan(NetIncomeLoss=-1530, ProfitLoss=-1530), 'Revenues')}))
    f, _ = publie(tmp_path, monkeypatch, d)
    assert (f['ca_m'], f['net_m']) == (None, -1530.0)


def test_un_bilan_d_un_autre_total_ne_complete_pas_et_ne_fait_pas_un_zero(tmp_path, monkeypatch):
    # CCM 2025 : le rectificatif redonne les seuls totaux d'un autre périmètre ; les incorporels et la dette du premier dépôt n'y vont pas
    d = deposer((2025, '20-F', {2024: bilan()}), (2026, '20-F', {2025: bilan(Goodwill=570, ShortTermBorrowings=110)}),
                (2027, '20-F/A', {2025: bilan(Assets=1000, LiabilitiesAndStockholdersEquity=1000, Liabilities=900, StockholdersEquity=100)}))
    f, _ = publie(tmp_path, monkeypatch, d)
    assert (f['incorporels_m'], f['dette_fin_m']) == (None, None)


# --- Le témoin de conversion : une année convertie vaut ce que la lecture en dollars publiait, au cours du rapport -----------------

def en_dollars_seulement(d, depot, etiquette, millions, annee):
    d['facts']['us-gaap'].setdefault(etiquette, {'units': {}})['units'].setdefault('USD', []).append(
        {'end': f'{annee}-12-31', 'val': round(millions * M), 'accn': f'R-{depot}-20-F', 'form': '20-F', 'filed': f'{depot}-04-15'})
    return d


def note(d, depot, etiquette, millions, annee):
    """Une ligne de note : dans la monnaie des comptes seulement."""
    d['facts']['us-gaap'].setdefault(etiquette, {'units': {}})['units'].setdefault('CNY', []).append(
        {'end': f'{annee}-12-31', 'val': round(millions * M), 'accn': f'R-{depot}-20-F', 'form': '20-F', 'filed': f'{depot}-04-15'})
    return d


def test_un_rapport_suivant_qui_redit_une_partie_ne_remplace_pas_l_annee_convertie(tmp_path, monkeypatch):
    # AIFU 2024, GHG 2021 : le rapport suivant redit la dette longue sous d'autres noms, une trésorerie des seules activités poursuivies,
    # et ni les placements ni les emprunts
    d = deposer((2024, '20-F', {2023: bilan()}), (2025, '20-F', {2024: bilan(ShortTermInvestments=600, ShortTermBorrowings=350, LongTermDebt=352)}),
                (2026, '20-F', {2024: bilan(LongTermDebt=352, LongTermDebtNoncurrent=300, LongTermDebtCurrent=52,
                                            CashAndCashEquivalentsAtCarryingValue=500), 2025: bilan()}))
    _, h = publie(tmp_path, monkeypatch, d, '2024-12-31')
    assert (h['treso_m'], h['dette_fin_m']) == (1400.0, 702.0)


def test_un_rapport_converti_ecarte_plus_tard_donne_quand_meme_son_annee(tmp_path, monkeypatch):
    # YRD 2017 : le rapport suivant redonne l'année après un regroupement (ventes doublées, capitaux propres négatifs, sans bilan) ; le
    # contrôle « autre entreprise » écarte alors le rapport converti
    refait = {'Revenues': 2500, 'NetIncomeLoss': -188, 'ProfitLoss': -188, 'StockholdersEquity': -7889}
    d = deposer((2024, '20-F', {2022: bilan(), 2023: bilan()}), (2025, '20-F', {2023: bilan(), 2024: bilan()}),
                (2026, '20-F', {2023: refait, 2024: refait, 2025: bilan(Revenues=1500, StockholdersEquity=-7800)}))
    _, h = publie(tmp_path, monkeypatch, d, '2024-12-31')
    assert (h['cp_m'], h['ca_m']) == (2000.0, 700.0)


def test_une_dette_ecrite_en_dollars_seulement_vide_la_dette(tmp_path, monkeypatch):
    # FXHO 2024 : le crédit-bail n'est balisé qu'en dollars ; les emprunts seuls seraient une dette partielle
    d = deposer((2024, '20-F', {2023: bilan()}), (2025, '20-F', {2024: bilan()}), (2026, '20-F', {2025: bilan(ShortTermBorrowings=56)}))
    f, _ = publie(tmp_path, monkeypatch, en_dollars_seulement(d, 2026, 'FinanceLeaseLiabilityNoncurrent', 3, 2025))
    assert f['dette_fin_m'] is None


def test_deux_depots_discordants_le_plus_recent_en_entier(tmp_path, monkeypatch):
    # BEKE 2024, VIOT 2023 : une dette juste était vidée parce qu'un autre dépôt disait autre chose
    d = deposer((2024, '20-F', {2022: bilan(LongTermDebtNoncurrent=90, ShortTermBorrowings=20), 2023: bilan()}),
                (2026, '20-F', {2022: bilan(LongTermDebtNoncurrent=100, LongTermDebtCurrent=30), 2025: bilan()}))
    au_temoin(monkeypatch, 130)
    _, h = publie(tmp_path, monkeypatch, d, '2022-12-31')
    assert h['dette_fin_m'] == 130.0


@pytest.mark.parametrize('bpa, attendu', [(2000.0, 0.05), (900.0, None)])
def test_un_petit_nombre_d_actions_confirme_par_le_resultat_par_action(tmp_path, monkeypatch, bpa, attendu):
    # SUGP : 46 000 actions que résultat ÷ bénéfice par action redonne ; FXHO 2023 : 54 000 que rien ne confirme
    petit = {'WeightedAverageNumberOfSharesOutstandingBasic': 0.05, 'WeightedAverageNumberOfDilutedSharesOutstanding': 0.05,
             'NetIncomeLoss': 100, 'ProfitLoss': 100}
    d = trois_ans(bilan(**petit))
    d['facts']['us-gaap']['EarningsPerShareBasic'] = {'units': {'CNY/shares': [
        {'start': '2025-01-01', 'end': '2025-12-31', 'val': bpa, 'accn': 'R-2026-20-F', 'form': '20-F', 'filed': '2026-04-15'}]}}
    f, _ = publie(tmp_path, monkeypatch, d)
    assert f['actions_m'] == attendu


def test_un_ecart_d_acquisition_que_la_conversion_ne_recopie_pas_est_lu(tmp_path, monkeypatch):
    # NTES : l'écart d'acquisition d'une note, dans la monnaie des comptes seulement
    d = deposer((2024, '20-F', {2023: bilan()}), (2025, '20-F', {2024: bilan()}), (2026, '20-F', {2025: bilan()}))
    f, _ = publie(tmp_path, monkeypatch, note(d, 2026, 'Goodwill', 320, 2025))
    assert f['incorporels_m'] == 320.0


# --- Quatrième passage : ni zéro ni partie quand un autre dépôt de la date, dans n'importe quelle monnaie, en porte plus -------------

def ailleurs(d, etiquette, millions, annee, monnaie='USD'):
    """Un montant d'un dépôt d'avant, tenu dans une autre monnaie que les comptes : il n'est pas lu."""
    d['facts']['us-gaap'].setdefault(etiquette, {'units': {}})['units'].setdefault(monnaie, []).append(
        {'end': f'{annee}-12-31', 'val': round(millions * M), 'accn': 'R-AVANT', 'form': '10-K', 'filed': f'{annee + 1}-03-01'})
    return d


def simple():
    return deposer((2024, '20-F', {2023: bilan()}), (2025, '20-F', {2024: bilan()}), (2026, '20-F', {2025: bilan()}))


def test_pas_de_zero_incorporel_quand_un_autre_depot_en_porte(tmp_path, monkeypatch):
    # AMBO 2021, NBIS 2022 : l'écart d'acquisition n'est que dans le dépôt d'avant le changement de monnaie
    f, _ = publie(tmp_path, monkeypatch, ailleurs(simple(), 'Goodwill', 8, 2025))
    assert f['incorporels_m'] is None


def test_pas_de_zero_dette_quand_un_depot_d_une_autre_monnaie_en_porte(tmp_path, monkeypatch):
    f, _ = publie(tmp_path, monkeypatch, ailleurs(simple(), 'ShortTermBorrowings', 4, 2025))
    assert f['dette_fin_m'] is None


def test_pas_de_zero_dette_meme_au_temoin_si_une_troisieme_monnaie_en_porte(tmp_path, monkeypatch):
    f, _ = publie(tmp_path, monkeypatch, ailleurs(simple(), 'ShortTermBorrowings', 4, 2025, 'EUR'))
    assert f['dette_fin_m'] is None


def test_pas_de_tresorerie_sans_les_placements_d_un_autre_depot(tmp_path, monkeypatch):
    # CANG 2023, COE 2021, VIPS 2013 : le rapport lu ne redit que la caisse
    f, _ = publie(tmp_path, monkeypatch, ailleurs(simple(), 'ShortTermInvestments', 130, 2025))
    assert f['treso_m'] is None


def test_la_caisse_redite_a_l_identique_reste_quand_un_depot_ajoute_des_placements(tmp_path, monkeypatch):
    # BABA 2025, LI 2023 : un rapport suivant ajoute une colonne de placements à côté de la même caisse ; la case vaut la lecture en dollars
    d = simple()
    caisse = [f for f in d['facts']['us-gaap']['CashAndCashEquivalentsAtCarryingValue']['units']['CNY'] if f['end'] == '2025-12-31'][0]
    d['facts']['us-gaap']['ShortTermInvestments'] = {'units': {'CNY': [{**caisse, 'val': 90 * M, 'accn': 'R-APRES', 'form': '6-K', 'filed': '2027-03-01'}]}}
    d['facts']['us-gaap']['CashAndCashEquivalentsAtCarryingValue']['units']['CNY'].append({**caisse, 'accn': 'R-APRES', 'form': '6-K', 'filed': '2027-03-01'})
    f, _ = publie(tmp_path, monkeypatch, d)
    assert f['treso_m'] == caisse['val'] / M


def test_pas_d_incorporels_partiels_sans_bilan(tmp_path, monkeypatch):
    # JOYY 2019 : l'écart d'acquisition est redit seul, sans bilan, les autres incorporels non
    seul = sans(bilan(Goodwill=185), 'Assets', 'LiabilitiesAndStockholdersEquity', 'Liabilities')
    d = deposer((2024, '20-F', {2023: bilan()}), (2025, '20-F', {2024: bilan()}), (2026, '20-F', {2025: seul}))
    f, _ = publie(tmp_path, monkeypatch, ailleurs(d, 'IntangibleAssetsNetExcludingGoodwill', 45, 2025))
    assert f['incorporels_m'] is None


def test_une_dette_a_cote_d_un_credit_bail_n_est_pas_oubliee_au_cours(tmp_path, monkeypatch):
    # UXIN 2025 : le crédit-bail seul, sans les emprunts : « notable » au cours du yuan les laissait passer
    d = trois_ans(bilan(FinanceLeaseLiability=500, LoansPayable=18, InterestPaidNet=40))
    f, _ = publie(tmp_path, monkeypatch, d)
    assert f['dette_fin_m'] is None


def test_un_pret_publie_plus_grand_que_la_dette_lue(tmp_path, monkeypatch):
    # WIMI 2023, TC 2017
    d = trois_ans(bilan(LoansPayable=14, LongTermLoansPayable=36))
    f, _ = publie(tmp_path, monkeypatch, d)
    assert f['dette_fin_m'] is None


def test_un_montant_en_dollars_seulement_vide_la_dette_sans_total(tmp_path, monkeypatch):
    # FXHO 2026, SPHL 2025 : sans un total de toute la dette, rien ne dit que ce qui est lu est complet
    d = deposer((2024, '20-F', {2023: bilan()}), (2025, '20-F', {2024: bilan()}), (2026, '20-F', {2025: bilan(ShortTermBorrowings=56)}))
    f, _ = publie(tmp_path, monkeypatch, en_dollars_seulement(d, 2026, 'SecuredDebt', 900, 2025))
    assert f['dette_fin_m'] is None


def test_un_total_de_toute_la_dette_couvre_un_montant_en_dollars(tmp_path, monkeypatch):
    # LI 2022 : « DebtLongtermAndShorttermCombinedAmount », une ligne de crédit balisée en dollars à côté
    total = bilan(LongTermDebtNoncurrent=900, DebtCurrent=40, DebtLongtermAndShorttermCombinedAmount=940)
    d = deposer((2024, '20-F', {2023: bilan()}), (2025, '20-F', {2024: bilan()}), (2026, '20-F', {2025: total}))
    f, _ = publie(tmp_path, monkeypatch, en_dollars_seulement(d, 2026, 'LineOfCredit', 0.6, 2025))
    assert f['dette_fin_m'] == 940.0


def test_un_regroupement_d_actions_redit_par_le_rapport_suivant(tmp_path, monkeypatch):
    # JDZG 2024, WETO 2025 : le rapport converti compte les actions d'avant le regroupement, les années voisines celles d'après
    def actions(n):
        return {'WeightedAverageNumberOfSharesOutstandingBasic': n / M, 'WeightedAverageNumberOfDilutedSharesOutstanding': n / M}
    d = deposer((2024, '20-F', {2023: bilan(**actions(200_000))}), (2025, '20-F', {2024: bilan(**actions(24_000_000))}),
                (2026, '20-F', {2024: bilan(**actions(120_000)), 2025: bilan(**actions(270_000))}))
    _, h = publie(tmp_path, monkeypatch, d, '2024-12-31')
    assert h['actions_m'] == 0.12


def test_un_rectificatif_qui_ne_recopie_pas_les_dollars_remplace_quand_meme(tmp_path, monkeypatch):
    d = deposer((2024, '20-F', {2023: bilan()}), (2025, '20-F', {2024: bilan()}), (2026, '20-F', {2025: bilan(Revenues=460)}),
                (2027, '20-F/A', {2025: sans(bilan(NetIncomeLoss=-1530, ProfitLoss=-1530), 'Revenues')}))
    for x in d['facts']['us-gaap'].values():
        for unite, faits in x['units'].items():
            x['units'][unite] = [f for f in faits if not (unite == 'USD' and f['accn'].endswith('/A'))]
    f, _ = publie(tmp_path, monkeypatch, d)
    assert (f['ca_m'], f['net_m']) == (None, -1530.0)


# --- Cinquième passage : une seule base d'actions par société, pas de dette partielle -------------------------------------------------

def actions_publiees(tmp_path, monkeypatch, *millions, en_dollars=False):
    """Une année et un rapport par nombre d'actions, les derniers en 2025 ; {année: actions_m publié}."""
    def actions(n):
        return {'WeightedAverageNumberOfSharesOutstandingBasic': n, 'WeightedAverageNumberOfDilutedSharesOutstanding': n}
    premier = 2026 - len(millions)
    d = deposer(*[(premier + i + 1, '20-F', {premier + i: bilan(**actions(n))}) for i, n in enumerate(millions)])
    if en_dollars:  # une société ordinaire : des comptes en dollars, sans conversion
        for x in d['facts']['us-gaap'].values():
            x['units'] = {('shares' if u == 'shares' else 'USD'): l for u, l in x['units'].items() if u != 'USD'}
    _, h = lancer(tmp_path, monkeypatch, {1: d}, [[1, 'AAA Inc', 'AAA', 'NYSE']])
    return {int(f[:4]): l['actions_m'] for f, l in h['AAA'].items()}


def test_une_seule_base_d_actions_la_plus_recente(tmp_path, monkeypatch):
    # JDZG, UCAR, WETO : les années d'avant un regroupement, sur l'ancienne base
    a = actions_publiees(tmp_path, monkeypatch, 22.0, 22.2, 0.111, 0.123, 0.275)
    assert a == {2021: None, 2022: None, 2023: 0.111, 2024: 0.123, 2025: 0.275}


def test_un_exercice_isole_sur_l_autre_base_est_vide_seul(tmp_path, monkeypatch):
    # CRE 2023 : 22,5 / 1,875 / 22,5 ; UK 2019 : les voisines diffèrent entre elles de moins de 5
    a = actions_publiees(tmp_path, monkeypatch, 43.4, 2.5, 65.1, 66.0)
    assert a == {2022: 43.4, 2023: None, 2024: 65.1, 2025: 66.0}


def test_un_facteur_cinq_coupe_la_serie_un_facteur_moindre_non(tmp_path, monkeypatch):
    a = actions_publiees(tmp_path, monkeypatch, 1.0, 5.0, 24.0)
    assert a == {2023: None, 2024: 5.0, 2025: 24.0}


def test_les_actions_d_une_societe_en_dollars_ne_bougent_pas(tmp_path, monkeypatch):
    a = actions_publiees(tmp_path, monkeypatch, 22.0, 22.2, 0.111, 0.123, en_dollars=True)
    assert a == {2022: 22.0, 2023: 22.2, 2024: 0.111, 2025: 0.123}


# --- Sixième passage : une dette financière convertie se publie au témoin, ou sous un total de toute la dette, sinon pas ----------------

def annee_non_convertie(**dettes_):
    """2024 n'est redit qu'en yuans (aucune lecture en dollars ne le publie) ; 2025, lui, est converti."""
    return deposer((2024, '20-F', {2023: bilan()}), (2026, '20-F', {2024: bilan(**dettes_), 2025: bilan()}))


def test_sans_temoin_ni_total_la_dette_est_vide(tmp_path, monkeypatch):
    # NIU 2017, HUIZ 2018, UCAR 2021 : rien ne dit que les postes lus sont toute la dette
    _, h = publie(tmp_path, monkeypatch, annee_non_convertie(ShortTermBorrowings=56), '2024-12-31')
    assert (h['dette_fin_m'], h['dette']) == (None, None)


def test_au_temoin_la_dette_est_gardee(tmp_path, monkeypatch):
    f, _ = publie(tmp_path, monkeypatch, trois_ans(bilan(ShortTermBorrowings=56)))
    assert f['dette_fin_m'] == 56.0


def test_loin_du_temoin_la_dette_est_vide(tmp_path, monkeypatch):
    d = trois_ans(bilan(ShortTermBorrowings=56))
    for x in d['facts']['us-gaap']['ShortTermBorrowings']['units']['USD']:
        x['val'] = 12 * M  # la lecture en dollars publie 12, pas 56 ÷ 7
    f, _ = publie(tmp_path, monkeypatch, d)
    assert f['dette_fin_m'] is None


def test_un_total_de_toute_la_dette_lu_est_garde_sans_temoin(tmp_path, monkeypatch):
    # LI 2022
    total = dict(LongTermDebtNoncurrent=900, DebtCurrent=40, DebtLongtermAndShorttermCombinedAmount=940)
    _, h = publie(tmp_path, monkeypatch, annee_non_convertie(**total), '2024-12-31')
    assert h['dette_fin_m'] == 940.0


def test_le_meme_pret_compte_deux_fois_vide_meme_au_temoin(tmp_path, monkeypatch):
    # SPHL 2024 : « ShortTermBorrowings » redit « LongTermDebt » ; la lecture en dollars double aussi
    d = trois_ans(bilan(ShortTermBorrowings=100, LongTermDebt=100, LongTermDebtNoncurrent=60, LongTermDebtCurrent=40))
    f, _ = publie(tmp_path, monkeypatch, d)
    assert f['dette_fin_m'] is None


# --- Les règles du premier passage que rien ne vérifiait (mutations 6, 7, 8, 9, 12, 13 de la relecture) -----------------------------

def fait(monnaie, val, accn, fin, debut=None, forme='20-F', depot=None):
    return monnaie, {**({'start': debut} if debut else {}), 'end': fin, 'val': val, 'accn': accn, 'form': forme,
                     'filed': depot or f'{int(fin[:4]) + 1}-02-15'}


def balises(*faits):
    res = {}
    for e, (monnaie, f) in faits:
        res.setdefault(e, {'units': {}})['units'].setdefault(monnaie, []).append(f)
    return {'entityName': 'AAA', 'facts': {'us-gaap': res}}


def test_une_seconde_monnaie_aux_quatre_cinquiemes(tmp_path):
    d = en_deux_monnaies('AAA', {2025: postes(2025)}, converties=(2025,))
    d['facts']['us-gaap']['Assets'] = {'units': {'CNY': [{'end': '2025-12-31', 'val': M, 'accn': 'AAA-2025', 'form': '10-K',
                                                          'filed': '2026-02-15'}]}}
    assert us.fa.monnaie_des_comptes(d) == (None, set())


def test_un_dernier_rapport_de_quelques_montants_ne_donne_pas_la_monnaie():
    totaux = ('Assets', 'StockholdersEquity', 'CashAndCashEquivalentsAtCarryingValue')
    plein_ = [(f'Poste{i}', fait('CNY', i + 1, 'A', '2024-12-31')) for i in range(us.fa.ASSEZ_DE_MONTANTS)]
    copies = [(e, fait(m, 7 if m == 'CNY' else 1, 'A', '2024-12-31')) for e in totaux for m in ('CNY', 'USD')]
    court = [(e, fait('USD', 1, 'B', '2025-12-31', forme='20-F/A')) for e in totaux]
    assert us.fa.monnaie_des_comptes(balises(*plein_, *copies, *court))[0] == 'CNY'


def test_un_ancien_numero_sans_conversion_est_lu_dans_la_monnaie_du_nouveau(tmp_path, monkeypatch):
    # seul, il n'a que des yuans : rien n'y dit que les dollars ne sont pas sa monnaie ; la succession désignée le lit comme le nouveau
    nouveau = plein(en_deux_monnaies('AAA', {a: postes(a) for a in range(2023, 2026)}, converties=(2025,)))
    ancien = en_deux_monnaies('VIEUX', {a: postes(a) for a in range(2016, 2025)})
    monkeypatch.setattr(us, 'SUCCESSIONS', {1: 2})
    _, t = lancer(tmp_path, monkeypatch, {1: nouveau, 2: ancien}, [[1, 'AAA Inc', 'AAA', 'NYSE']])
    assert min(t['AAA'])[:4] == '2016'


def test_des_comptes_en_yuans_trop_vieux_laissent_la_lecture_en_dollars(tmp_path, monkeypatch):
    d = en_deux_monnaies('AAA', {a: postes(a) for a in (2016, 2017)}, converties=(2016, 2017))
    with zipfile.ZipFile(tmp_path / 'a.zip', 'w') as z:
        z.writestr('CIK0000000001.json', json.dumps(plein(d)))
    monkeypatch.setattr(us, 'JOUR', date(2026, 12, 31))
    assert us.Archive(str(tmp_path / 'a.zip')).lire(1)[2] == 'USD'


def test_un_trimestriel_tenu_en_dollars_n_est_pas_lu_en_yuans(tmp_path, monkeypatch):
    import construire_trimestres_us as ct
    monkeypatch.setattr(ct, '_zip', None)  # l'archive ouverte par un essai d'avant
    d = plein(en_deux_monnaies('AAA', {2025: postes(2025)}, converties=(2025,)))
    ventes_et_resultat = ('Revenues', 'NetIncomeLoss', 'ProfitLoss')
    # T1 : en yuans ; T2 : surtout en dollars (quatre montants), trois autres en yuans
    for accn, debut, fin, x in (('T1', '2026-01-01', '2026-03-31', 210), ('T2', '2026-04-01', '2026-06-30', 215)):
        montants = [('CNY', e, x) for e in ventes_et_resultat]
        if accn == 'T2':
            montants += [('USD', e, 30) for e in ventes_et_resultat + ('OperatingIncomeLoss',)]
        for monnaie, e, v in montants:
            d['facts']['us-gaap'][e]['units'].setdefault(monnaie, []).append(
                {'start': debut, 'end': fin, 'val': v * M, 'accn': f'AAA-{accn}', 'form': '10-Q', 'filed': '2026-08-01'})
    with zipfile.ZipFile(tmp_path / 't.zip', 'w') as z:
        z.writestr('CIK0000000001.json', json.dumps(d))
    _, _, lignes = ct.societe((str(tmp_path / 't.zip'), 'AAA', 1, 'CNY'))
    assert [l[0] for l in lignes if l[0].startswith('2026')] == ['2026-03-31']


def test_les_incorporels_d_un_trimestriel_dans_la_monnaie_des_comptes():
    total, ecart = us.fa.INSTANT['incorporels'][0], us.fa.INSTANT['goodwill'][0]
    d = balises((ecart, fait('CNY', 100, 'A', '2025-12-31')), (ecart, fait('CNY', 100, 'Q', '2025-12-31', forme='10-Q', depot='2026-05-01')),
                (total, fait('CNY', 130, 'Q', '2025-12-31', forme='10-Q', depot='2026-05-01')))
    r, = us.fa.rapports(d, 'CNY', {'A', 'Q'}).values()
    assert r['dates']['2025-12-31'][total] == 130
