"""Les « comptes en lignes » (edgar/construire_lignes_us.py). Chaque essai fait tourner le programme : sur une petite archive tirée de la vraie
(tests/donnees/companyfacts-lignes.json.gz : des sociétés réduites à leurs étiquettes lues et à quelques années de rapports), ou sur des
sociétés construites pour une règle. Les montants publiés sont revérifiés ici, sans les fonctions du programme."""
import glob
import gzip
import hashlib
import json
import os
import sys
import zipfile
from datetime import date

import pytest

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, RACINE)
sys.path.insert(0, os.path.join(RACINE, 'edgar'))
sys.path.insert(0, ICI)
import construire_lignes_us as lg  # noqa: E402
import faits_annuels as fa  # noqa: E402
from test_comptes_us import CAS, M, societe  # noqa: E402

CODES = lg.CODES
COLONNES = ['fin', 'depot_resultat', 'depot_bilan', 'depot_flux'] + CODES
with gzip.open(os.path.join(ICI, 'donnees', 'companyfacts-lignes.json.gz')) as _f:
    ESSAI = json.load(_f)
AVANT, HORS = lg.AVANT_IMPOT, lg.AVANT_IMPOT_HORS


@pytest.fixture(autouse=True)
def sans_reseau(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError('aucune demande au réseau')
    monkeypatch.setattr(lg.us.urllib.request, 'urlopen', refuse)


def paquets(dossier):
    res = {}
    for chemin in sorted(glob.glob(os.path.join(dossier, '*.json'))):
        with open(chemin, encoding='utf-8') as f:
            res[os.path.basename(chemin)] = json.load(f)
    return res


def toutes(dossier):
    return {s: v for p in paquets(dossier).values() for s, v in p['societes'].items()}


def empreintes(dossier):
    res = {}
    for d, _, noms in os.walk(dossier):
        for n in noms:
            with open(os.path.join(d, n), 'rb') as f:
                res[os.path.relpath(os.path.join(d, n), dossier)] = hashlib.sha256(f.read()).hexdigest()
    return res


ETRANGERE = {'ZZZ': {'etranger': True, 'cik': 999999}}


def preparer(tmp_path, societes, bourse, comptes=None):
    with zipfile.ZipFile(tmp_path / 'companyfacts.zip', 'w') as z:
        for cik, d in societes.items():
            z.writestr(f'CIK{cik:010d}.json', json.dumps(d))
    (tmp_path / 'company_tickers_exchange.json').write_text(json.dumps({'data': bourse}))
    os.makedirs(tmp_path / 'sortie', exist_ok=True)
    if comptes is not False:
        (tmp_path / 'sortie' / 'comptes-us.json').write_text(json.dumps({'societes': ETRANGERE if comptes is None else comptes}))


def lancer(tmp_path, monkeypatch, societes, bourse, comptes=None):
    """societes : {cik: companyfacts} ; bourse : [[cik, nom, symbole, place]]. Renvoie {symbole: société} telle qu'écrite."""
    preparer(tmp_path, societes, bourse, comptes)
    monkeypatch.setattr(lg, 'RACINE', str(tmp_path / 'sortie'))
    lg.main(str(tmp_path / 'companyfacts.zip'))
    return toutes(tmp_path / 'sortie' / lg.DOSSIER)


def une(tmp_path, monkeypatch, annees, **plus):
    """La société construite « ES », seule."""
    return lancer(tmp_path, monkeypatch, {7: societe('Essai', annees)}, [[7, 'Essai Inc.', 'ES', 'NYSE']], **plus)['ES']


def ligne(s, fin):
    return dict(zip(COLONNES, next(l for l in s['exercices'] if l[0] == fin)))


def etiquette(s, code, fin):
    e = s['etiquettes'].get(code)
    return [t for f, t in e if f <= fin][-1] if isinstance(e, list) else e


def ajouter(d, etiquette_, depot, valeur, fin, debut=None, forme='10-K', filed='2026-02-15', unite='USD'):
    f = {'end': fin, 'val': valeur, 'accn': depot, 'form': forme, 'filed': filed, **({'start': debut} if debut else {})}
    d['facts']['us-gaap'].setdefault(etiquette_, {'units': {}})['units'].setdefault(unite, []).append(f)


# --- La petite archive tirée de la vraie ------------------------------------------------------------------------------------

@pytest.fixture(scope='module')
def essai(tmp_path_factory):
    """(paquets écrits, mesures, sortie) du programme lancé une fois sur la petite archive."""
    tmp = tmp_path_factory.mktemp('essai')
    preparer(tmp, {d['bourse'][0]: d['companyfacts'] for d in ESSAI.values()}, [d['bourse'] for d in ESSAI.values()])
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(lg, 'RACINE', str(tmp / 'sortie'))
        mp.setattr(lg.us, 'JOUR', date(2020, 12, 31))
        lg.main(str(tmp / 'companyfacts.zip'), None, str(tmp / 'mesures.json'))
    return toutes(tmp / 'sortie' / lg.DOSSIER), json.loads((tmp / 'mesures.json').read_text()), tmp / 'sortie'


def faits_bruts(symbole, bilan):
    """[(étiquette, montant en millions, fin, dépôt, jour du dépôt)] des rapports annuels : des soldes, ou des durées d'un an."""
    res = []
    for e, c in ESSAI[symbole]['companyfacts']['facts']['us-gaap'].items():
        for f in c['units'].get('USD', []):
            an = f.get('start') and 350 <= (fa.jour(f['end']) - fa.jour(f['start'])).days <= 380
            if f['form'] in fa.FORMES and (not f.get('start') if bilan else an):
                res.append((e, round(f['val'] / 1e6, 3), f['end'], f['accn'], f['filed']))
    return res


def test_chaque_montant_publie_est_ecrit_dans_un_rapport_ou_calcule(essai):
    societes, _, _ = essai
    assert set(societes) == set(ESSAI) - {'NIO'}
    lus = calcules = depots = 0
    for symbole, s in societes.items():
        sources = {True: faits_bruts(symbole, True), False: faits_bruts(symbole, False)}
        for l in s['exercices']:
            x = dict(zip(COLONNES, l))
            fin = fa.jour(x['fin'])
            for numero, etat in enumerate(lg.ETATS):
                porteurs, attendus = {}, []
                for code in lg.LIGNES[etat]:
                    if x[code] is None:
                        continue
                    e = etiquette(s, code, x['fin'])
                    if e.startswith('calcul : '):
                        a, signe, b = e[len('calcul : '):].split()
                        assert abs(x[a] + (x[b] if signe == '+' else -x[b]) - x[code]) < 0.0025, (symbole, x['fin'], code)
                        calcules += 1
                        continue
                    assert e in lg.ADMISES[code], (symbole, code, e)
                    trouves = {(a, j) for t, v, f, a, j in sources[etat == 'bilan']
                               if t == e and v == x[code] and abs((fa.jour(f) - fin).days) <= 10}
                    assert trouves, (symbole, x['fin'], code, e, x[code])
                    lus += 1
                    attendus.append(code)
                    for a, j in trouves:
                        porteurs.setdefault((j, a), set()).add(code)
                entiers = [k for k, codes in porteurs.items() if len(codes) == len(attendus)]
                depot = x[COLONNES[1 + numero]]
                # le dernier déposé des rapports qui portent tous les montants lus de l'état ; vide s'il n'y en a pas
                assert depot == (max(entiers)[1] if entiers else ''), (symbole, x['fin'], etat)
                depots += bool(depot)
    assert lus > 700 and calcules > 30 and depots > 60


def test_sommes_et_montants_d_un_autre_sens_restent_vides(essai):
    societes, mesures, _ = essai
    # AMRC : les immobilisations de la lecture ajoutent des biens publiés à part : pas une ligne du rapport
    assert all(ligne(societes['AMRC'], l[0])['immobilisations'] is None for l in societes['AMRC']['exercices'])
    assert sum(mesures['vides']['immobilisations'].values()) >= 3
    # ICE : la trésorerie avec les dépôts des clients porte le nom qui le dit
    l = ligne(societes['ICE'], '2021-12-31')
    assert (l['tresorerie'], l['tresorerie_et_sommes_bloquees']) == (None, 147976)
    # une banque : les ventes calculées le disent
    f = societes['FFIN']
    assert etiquette(f, 'ca', '2025-12-31') == 'calcul : interets_nets + hors_interets' and ligne(f, '2025-12-31')['ca'] == 631.603
    # YETI : les immobilisations avec le crédit-bail, sous leur nom
    y = ligne(societes['YETI'], '2026-01-03')
    assert (y['immobilisations'], y['immobilisations_et_bail']) == (None, 142.105)
    assert not {'net', 'dette_ct', 'dette_lt', 'dette_totale'} & set(CODES)


def test_total_depasse_on_vide(essai):
    societes, mesures, _ = essai
    l = ligne(societes['CPOP'], '2022-06-30')
    assert (l['actif_total'], l['dette_longue'], l['dette_longue_part_courante']) == (64.368, None, None)
    assert ['PW', '2013-12-31', 'dette_longue_hors_part_courante'] in mesures['depasse']
    for s in societes.values():
        for x in (dict(zip(COLONNES, l)) for l in s['exercices']):
            assert all(x[c] is None or x['actif_total'] is None or x[c] <= x['actif_total'] * 1.005 + 0.0015 for c in lg.ACTIF)


def test_deux_entites_ou_changement_de_date_sont_signales(essai):
    societes, _, _ = essai
    for symbole, a, b, apres in (('MDIA', '2019-02-28', '2019-12-31', '2021-12-31'), ('CHPT', '2020-01-31', '2020-12-31', '2022-01-31')):
        dits = societes[symbole]['signalements']
        assert 'chevauche' in dits[a] and 'chevauche' in dits[b] and 'chevauche' not in dits.get(apres, [])
    # YETI : la ligne « dette à long terme » (90) n'est pas 22,5 + 71,741 ; rien de chevauché
    assert all(d == ['dette_longue'] for d in societes['YETI']['signalements'].values())
    assert ligne(societes['YETI'], '2022-12-31')['dette_longue'] == 90


def test_bmy_une_des_deux_lectures_tombe_juste(essai):
    s = essai[0]['BMY']
    l = ligne(s, '2011-12-31')
    assert (l['avant_impot_hors_equivalences'], l['impot'], l['mises_en_equivalence'], l['net_total']) == (6981, 1721, 281, 5260)
    assert 'resultat_net' not in s.get('signalements', {}).get('2011-12-31', [])


def test_dollars_de_conversion_retires(essai):
    societes, mesures, _ = essai
    assert 'NIO' not in societes and mesures['converties'] == {'NIO': ['CNY']}
    assert lg.fa.autres_monnaies(ESSAI['YETI']['companyfacts'], {'2026-01-03'}) == set()


def test_en_tete_des_paquets(essai):
    p = paquets(essai[2] / lg.DOSSIER)
    assert sorted(p) == [f'{n:02d}.json' for n in range(64)]
    for nom, paquet in p.items():
        assert (paquet['version'], paquet['lignes'], paquet['libelles'], paquet['signalements']) == (4, lg.LIGNES, lg.LIBELLES, lg.SIGNALEMENTS)
        for symbole, s in paquet['societes'].items():
            assert nom == f'{lg.historique.numero_paquet(symbole):02d}.json'
            fins = [l[0] for l in s['exercices']]
            assert fins == sorted(set(fins)) and all(len(l) == len(COLONNES) for l in s['exercices'])
        assert paquet['voisins'] == lg.VOISINS
    assert lg.VOISINS['capitaux_totaux'] == {'capitaux_propres': lg.LIBELLES['capitaux_propres']}
    assert 'tresorerie_et_sommes_bloquees' in lg.VOISINS['tresorerie'] and set(lg.VOISINS) == set(CODES)
    assert lg.LIBELLES['dette_longue'] == 'Dette à long terme (ligne du rapport)'
    assert set(lg.LIBELLES) == set(CODES) and len(CODES) == len(set(CODES)) and len(set(lg.LIBELLES.values())) == len(CODES)


# --- Une règle à la fois -------------------------------------------------------------------------------------------------

def test_montants_depots_et_flux_libre(tmp_path, monkeypatch):
    annee = {'Revenues': 1000, 'NetIncomeLoss': 100, 'NetCashProvidedByUsedInOperatingActivities': 150,
             'PaymentsToAcquirePropertyPlantAndEquipment': 40}
    s = lancer(tmp_path, monkeypatch, {7: societe('Essai', {2024: annee, 2025: annee})}, [[7, 'Essai Inc.', 'ES-B', 'NYSE']])['ES.B']
    l = ligne(s, '2025-12-31')
    assert (l['depot_resultat'], l['depot_bilan'], l['depot_flux']) == ('Essai-2025', '', 'Essai-2025')
    assert (l['ca'], l['net_groupe'], l['flux_libre'], l['brut']) == (1000, 100, 110, None)
    assert s['etiquettes']['flux_libre'] == 'calcul : flux_exploitation - investissements' and s['cik'] == 7 and 'signalements' not in s


def test_flux_libre_vide_quand_un_terme_n_est_pas_publie(tmp_path, monkeypatch):
    s = une(tmp_path, monkeypatch, {2025: {'Revenues': 1000, 'NetIncomeLoss': 100, 'NetCashProvidedByUsedInOperatingActivities': 150,
                                           'PaymentsForCapitalImprovements': 40}})
    l = ligne(s, '2025-12-31')
    assert (l['flux_exploitation'], l['investissements'], l['flux_libre']) == (150, None, None)


@pytest.mark.parametrize('postes, attendu, calcul', [
    ({'InterestIncomeExpenseNet': 60, 'NoninterestIncome': 40}, 100, 'calcul : interets_nets + hors_interets'),
    ({'GrossProfit': 40, 'CostOfRevenue': 60}, 100, 'calcul : brut + cout_ventes'),
    ({'GrossProfit': 40, 'CostOfServices': 60}, None, None),  # le coût des seuls services n'est pas publié
])
def test_ventes_calculees(postes, attendu, calcul):
    ex = {'fin': '2025-12-31', 'v': {'ca': 100 * M}, 'etiquettes': {'ca': 'intérêts nets + autres produits' if 'NoninterestIncome' in postes
                                                                    else 'marge brute + coût des ventes'}}
    cles = {'InterestIncomeExpenseNet': 'interets_nets', 'NoninterestIncome': 'hors_interets', 'GrossProfit': 'brut',
            'CostOfRevenue': 'cout_ventes', 'CostOfServices': 'cout_ventes'}
    for e, v in postes.items():
        ex['v'][cles[e]], ex['etiquettes'][cles[e]] = v * M, e
    res = lg.en_lignes(ex, {}, [{'resultat': {e: v * M for e, v in postes.items()}, 'bilan': {}, 'flux': {}}])
    assert (res['v'].get('ca'), res['etiquettes'].get('ca')) == ((attendu * M if attendu else None), calcul)
    assert ('ca' in res['vides']) == (attendu is None)


@pytest.mark.parametrize('charges, ecrit', [(900, 'calcul : ca - charges_totales'), (901, None)])
def test_exploitation_calculee_seulement_si_elle_tombe_juste(charges, ecrit):
    v = {'ca': 1000 * M, 'charges_totales': charges * M, 'exploitation': 100 * M}
    e = {'ca': 'Revenues', 'charges_totales': 'CostsAndExpenses', 'exploitation': 'ventes - CostsAndExpenses'}
    res = lg.en_lignes({'fin': '2025-12-31', 'v': v, 'etiquettes': e}, {},
                       [{'resultat': {'Revenues': 1000 * M, 'CostsAndExpenses': charges * M}, 'bilan': {}, 'flux': {}}])
    assert res['etiquettes'].get('exploitation') == ecrit


def test_un_montant_qui_n_est_pas_sous_son_etiquette_reste_vide():
    ex = {'fin': '2025-12-31', 'v': {'goodwill': 5 * M, 'capitaux_propres': 9 * M},
          'etiquettes': {'goodwill': 'Goodwill', 'capitaux_propres': 'StockholdersEquity'}}
    res = lg.en_lignes(ex, {}, [{'resultat': {}, 'bilan': {'Goodwill': 5 * M, 'StockholdersEquity': 8 * M}, 'flux': {}}])
    assert res['v'] == {'goodwill': 5 * M} and 'capitaux_propres' in res['vides']
    with pytest.raises(SystemExit):
        lg.en_lignes({'fin': '2025-12-31', 'v': {'inconnue': 1}, 'etiquettes': {}}, {}, [])


def test_interets(tmp_path, monkeypatch):
    base = {'Revenues': 1000, 'NetIncomeLoss': 100}
    for e, v, code, attendu in (('InterestExpense', 5, 'charge_interets', 5), ('InterestExpense', -5, 'charge_interets', None),
                                ('InterestExpenseDebt', 5, 'charge_interets', None), ('InterestPaid', 5, 'interets_verses', 5),
                                ('InterestPaidNet', -5, 'interets_verses', None)):
        s = une(tmp_path, monkeypatch, {2025: {**base, e: v}})
        assert ligne(s, '2025-12-31')[code] == attendu, (e, v)


def test_un_trimestriel_ne_fait_pas_foi(tmp_path, monkeypatch):
    d = societe('Essai', {2025: {'Revenues': 1000, 'NetIncomeLoss': 100}})
    for e, depot, forme, v in (('Goodwill', 'Essai-2025', '10-K', 50), ('Goodwill', 'T', '10-Q', 50), ('IntangibleAssetsNetExcludingGoodwill', 'T', '10-Q', 7)):
        ajouter(d, e, depot, v * M, '2025-12-31', forme=forme, filed='2026-05-01' if forme == '10-Q' else '2026-02-15')
    l = ligne(lancer(tmp_path, monkeypatch, {7: d}, [[7, 'Essai Inc.', 'ES', 'NYSE']])['ES'], '2025-12-31')
    assert (l['incorporels'], l['goodwill'], l['depot_bilan']) == (None, 50, 'Essai-2025')
    assert lg.en_lignes({'fin': '2025-12-31', 'v': {'incorporels': 7}, 'etiquettes': {'incorporels': 'IntangibleAssetsNetExcludingGoodwill'}}, {},
                        [], {'IntangibleAssetsNetExcludingGoodwill': 7})['vides']['incorporels'] == 'seulement dans un rapport trimestriel'


def test_passif_plus_grand_que_l_actif_admis_si_les_capitaux_sont_negatifs(tmp_path, monkeypatch):
    d = societe('Essai', {2025: {'Revenues': 1000, 'NetIncomeLoss': 100}})
    for e, v in (('Assets', 100), ('Liabilities', 130), ('StockholdersEquity', -30), ('LiabilitiesAndStockholdersEquity', 100),
                 ('Goodwill', 101), ('LongTermDebt', 140)):
        ajouter(d, e, 'Essai-2025', v * M, '2025-12-31')
    l = ligne(lancer(tmp_path, monkeypatch, {7: d}, [[7, 'Essai Inc.', 'ES', 'NYSE']])['ES'], '2025-12-31')
    assert (l['dettes_totales'], l['goodwill'], l['dette_longue'], l['capitaux_propres']) == (130, None, None, -30)


@pytest.mark.parametrize('postes, attendu', [
    ({'Assets': 100, 'LiabilitiesAndStockholdersEquity': 101}, ['actif_passif']),
    ({'Assets': 100, 'LiabilitiesAndStockholdersEquity': 100.2}, []),
    ({'GrossProfit': 300, 'CostOfRevenue': 600}, ['brut']),
    ({'GrossProfit': 400, 'CostOfRevenue': 600}, []),
])
def test_signalements_du_bilan_et_de_la_marge(tmp_path, monkeypatch, postes, attendu):
    d = societe('Essai', {2025: {'Revenues': 1000, 'NetIncomeLoss': 100, **{e: v for e, v in postes.items() if 'Profit' in e or 'Cost' in e}}})
    for e, v in postes.items():
        if 'Assets' in e or 'Liabilities' in e:
            ajouter(d, e, 'Essai-2025', int(v * M), '2025-12-31')
    s = lancer(tmp_path, monkeypatch, {7: d}, [[7, 'Essai Inc.', 'ES', 'NYSE']])['ES']
    assert s.get('signalements', {}).get('2025-12-31', []) == attendu


GROUPE = 'IncomeLossFromDiscontinuedOperationsNetOfTaxAttributableToReportingEntity'
ABANDON = 'IncomeLossFromDiscontinuedOperationsNetOfTax'
MEE = 'IncomeLossFromEquityMethodInvestments'
MINO = 'NetIncomeLossAttributableToNoncontrollingInterest'


@pytest.mark.parametrize('postes, faux', [
    ({AVANT: 100, 'ProfitLoss': 75}, False), ({AVANT: 100, 'ProfitLoss': 85, MEE: 10}, False),  # avec les mises en équivalence
    ({HORS: 100, 'ProfitLoss': 75, MEE: 10}, False), ({HORS: 100, 'ProfitLoss': 85, MEE: 10}, False),  # l'une ou l'autre lecture
    ({AVANT: 100, 'ProfitLoss': 80, MEE: 10}, True),
    ({AVANT: 100, 'ProfitLoss': 90, ABANDON: 15}, False),
    # la part du groupe des activités abandonnées, face au résultat du groupe : 100 - 25 + 15 - 5 = 85
    ({AVANT: 100, 'NetIncomeLoss': 85, 'ProfitLoss': 999, MINO: 5, GROUPE: 15}, False),
    ({AVANT: 100, 'NetIncomeLoss': 90, MINO: 5, GROUPE: 15}, True),
    # sans résultat net total : le groupe plus les minoritaires
    ({AVANT: 100, 'NetIncomeLoss': 70, MINO: 5}, False), ({AVANT: 100, 'NetIncomeLoss': 75, MINO: 5}, True),
])
def test_identite_du_resultat_net(tmp_path, monkeypatch, postes, faux):
    s = une(tmp_path, monkeypatch, {2025: {'Revenues': 1000, 'NetIncomeLoss': 70, 'IncomeTaxExpenseBenefit': 25, **postes}})
    assert ('resultat_net' in s.get('signalements', {}).get('2025-12-31', [])) == faux


def test_les_deux_formes_des_activites_abandonnees(tmp_path, monkeypatch):
    l = ligne(une(tmp_path, monkeypatch, {2025: {'Revenues': 1000, 'NetIncomeLoss': 70, AVANT: 100, ABANDON: 3, GROUPE: 2, MEE: 1}}), '2025-12-31')
    assert (l['activites_abandonnees'], l['activites_abandonnees_groupe'], l['mises_en_equivalence']) == (3, 2, 1)


def test_les_lignes_ajoutees_sont_des_annees_du_rapport_de_l_avant_impot(tmp_path, monkeypatch):
    d = societe('Essai', {2024: {'Revenues': 900, 'NetIncomeLoss': 90, AVANT: 120, MEE: 10}, 2025: {'Revenues': 1000, 'NetIncomeLoss': 100}})
    for e, v in (('Revenues', 900), ('NetIncomeLoss', 90), (AVANT, 120)):  # redonnés en 2025, sans les mises en équivalence
        ajouter(d, e, 'Essai-2025', v * M, '2024-12-31', '2024-01-01')
    ajouter(d, ABANDON, 'Essai-2025', 4 * M, '2024-12-31', '2024-10-01')  # un trimestre
    l = ligne(lancer(tmp_path, monkeypatch, {7: d}, [[7, 'Essai Inc.', 'ES', 'NYSE']])['ES'], '2024-12-31')
    assert (l['avant_impot'], l['mises_en_equivalence'], l['activites_abandonnees']) == (120, None, None)


def test_chaque_etat_a_son_depot(tmp_path, monkeypatch):
    d = societe('Essai', {2024: {'Revenues': 900, 'NetIncomeLoss': 90, 'GrossProfit': 500, 'NetCashProvidedByUsedInOperatingActivities': 30},
                          2025: {'Revenues': 1000, 'NetIncomeLoss': 100}})
    for e, v in (('Revenues', 800), ('NetIncomeLoss', 90)):  # redonnés en 2025 avec d'autres ventes, sans la marge brute
        ajouter(d, e, 'Essai-2025', v * M, '2024-12-31', '2024-01-01')
    l = ligne(lancer(tmp_path, monkeypatch, {7: d}, [[7, 'Essai Inc.', 'ES', 'NYSE']])['ES'], '2024-12-31')
    assert (l['ca'], l['brut'], l['depot_resultat'], l['depot_flux']) == (800, 500, '', 'Essai-2024')


@pytest.mark.parametrize('autres, retiree', [
    ([('Revenues', 7000), ('NetIncomeLoss', 700), ('Assets', 3500)], True),
    ([('Revenues', 7000), ('NetIncomeLoss', 700)], False),  # deux totaux : des montants isolés
    ([('Revenues', 1000), ('NetIncomeLoss', 100), ('Assets', 500)], False),  # le même nombre : une étiquette d'unité erronée
    ([('Revenues', 7000, 'T'), ('NetIncomeLoss', 700), ('Assets', 3500)], False),  # pas dans le même rapport
    ([('Revenues', 7000, 'T'), ('NetIncomeLoss', 700, 'T'), ('Assets', 3500, 'T')], False),  # les dollars sont dans un autre rapport
    ([('Revenues', 7000, None, '2019'), ('NetIncomeLoss', 700), ('Assets', 3500)], False),  # pas le même exercice
])
def test_une_societe_convertie(tmp_path, monkeypatch, autres, retiree):
    d = societe('Essai', {2025: {'Revenues': 1000, 'NetIncomeLoss': 100}})
    ajouter(d, 'Assets', 'Essai-2025', 500 * M, '2025-12-31')
    for e, v, *plus in autres:
        depot, an = (plus + [None, None])[:2]
        an = an or '2025'
        ajouter(d, e, depot or 'Essai-2025', v * M, f'{an}-12-31', None if e == 'Assets' else f'{an}-01-01', unite='CNY')
    preparer(tmp_path, {7: d}, [[7, 'Essai Inc.', 'ES', 'NYSE']])
    monkeypatch.setattr(lg, 'RACINE', str(tmp_path / 'sortie'))
    lg.main(str(tmp_path / 'companyfacts.zip'))
    assert list(toutes(tmp_path / 'sortie' / lg.DOSSIER)) == ([] if retiree else ['ES'])


def bilan(tmp_path, monkeypatch, postes, annee=None):
    d = societe('Essai', {2025: {'Revenues': 1000, 'NetIncomeLoss': 100, **(annee or {})}})
    for e, v in postes.items():
        ajouter(d, e, 'Essai-2025', int(v * M), '2025-12-31')
    return lancer(tmp_path, monkeypatch, {7: d}, [[7, 'Essai Inc.', 'ES', 'NYSE']])['ES']


@pytest.mark.parametrize('capitaux', ['StockholdersEquity', 'StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest',
                                      'MembersEquity', 'PartnersCapital', 'MembersCapital',
                                      'PartnersCapitalIncludingPortionAttributableToNoncontrollingInterest'])
def test_capitaux_negatifs_sous_chacun_de_leurs_noms(tmp_path, monkeypatch, capitaux):
    l = ligne(bilan(tmp_path, monkeypatch, {'Assets': 100, capitaux: -30, 'Liabilities': 130, 'LongTermDebt': 140}), '2025-12-31')
    assert (l['dettes_totales'], l['dette_longue']) == (130, None)


@pytest.mark.parametrize('postes, attendu', [
    ({'Assets': 100, 'Liabilities': 130}, 130), ({'Assets': 100, 'Liabilities': 1011}, None),  # sans capitaux lisibles : dix fois l'actif
    ({'Assets': 100, 'Liabilities': 130, 'StockholdersEquity': 40}, None),
    # l'actif et le passif se contredisent : rien n'est vidé
    ({'Assets': 100, 'LiabilitiesAndStockholdersEquity': 200, 'Liabilities': 130, 'StockholdersEquity': 40, 'Goodwill': 150}, 130),
])
def test_garde_fou_du_passif(tmp_path, monkeypatch, postes, attendu):
    s = bilan(tmp_path, monkeypatch, postes)
    l = ligne(s, '2025-12-31')
    assert l['dettes_totales'] == attendu
    if 'Goodwill' in postes:
        assert l['goodwill'] == 150 and 'actif_passif' in s['signalements']['2025-12-31']


@pytest.mark.parametrize('total, signale', [(100, False), (80, True), (70, True), (100.4, False)])
def test_dette_longue_qui_n_est_pas_la_somme_de_ses_parts(tmp_path, monkeypatch, total, signale):
    s = bilan(tmp_path, monkeypatch, {'Assets': 500, 'LongTermDebt': total, 'LongTermDebtCurrent': 20, 'LongTermDebtNoncurrent': 80})
    l = ligne(s, '2025-12-31')
    assert (l['dette_longue'], l['dette_longue_part_courante'], l['dette_longue_hors_part_courante']) == (total, 20, 80)
    assert ('dette_longue' in s.get('signalements', {}).get('2025-12-31', [])) == signale


@pytest.mark.parametrize('annee, charge, paye', [
    ({'InterestExpense': 9, 'InterestPaid': 7}, 9, 7), ({'InterestExpense': 9, 'InterestPaidNet': 6, 'InterestPaid': 7}, 9, 6),
    ({'InterestPaid': 7}, None, 7), ({'InterestExpense': 9}, 9, None),
])
def test_la_charge_et_le_paiement_sont_deux_lignes(tmp_path, monkeypatch, annee, charge, paye):
    l = ligne(bilan(tmp_path, monkeypatch, {}, annee), '2025-12-31')
    assert (l['charge_interets'], l['interets_verses']) == (charge, paye)


def test_une_societe_lue_comme_etrangere_n_est_pas_ecrite(tmp_path, monkeypatch):
    annee = {2025: {'Revenues': 1000, 'NetIncomeLoss': 100}}
    s = lancer(tmp_path, monkeypatch, {7: societe('Essai', annee), 8: societe('Autre', annee)},
               [[7, 'Essai Inc.', 'ES', 'NYSE'], [8, 'Autre Inc.', 'AU', 'NYSE']],
               comptes={'ES': {'etranger': True, 'cik': 7}, 'AU': {'cik': 8}})
    assert list(s) == ['AU']


@pytest.mark.parametrize('comptes', [False, {}, {'ES': {'cik': 7}}])
def test_sans_societe_etrangere_marquee_le_programme_s_arrete(tmp_path, monkeypatch, comptes):
    with pytest.raises(SystemExit, match='etranger'):
        une(tmp_path, monkeypatch, {2025: {'Revenues': 1000, 'NetIncomeLoss': 100}}, comptes=comptes)
    assert not (tmp_path / 'sortie' / lg.DOSSIER).exists()


def test_etiquette_qui_change(tmp_path, monkeypatch):
    s = une(tmp_path, monkeypatch, {2024: {'SalesRevenueNet': 900, 'NetIncomeLoss': 90}, 2025: {'Revenues': 1000, 'NetIncomeLoss': 100}})
    assert s['etiquettes']['ca'] == [['2024-12-31', 'SalesRevenueNet'], ['2025-12-31', 'Revenues']]


def test_anciens_numeros_deux_symboles_et_aucun_fichier_modifie(tmp_path, monkeypatch):
    sortie = tmp_path / 'sortie'
    os.makedirs(sortie / 'historique-paquets')
    (sortie / 'historique-paquets' / '00.json').write_text('{}')
    preparer(tmp_path, {}, [])
    avant = empreintes(sortie)
    monkeypatch.setattr(lg.us, 'JOUR', date(2018, 12, 31))
    s = lancer(tmp_path, monkeypatch, {1652044: CAS['GOOGL'], 1288776: CAS['GOOGLE']},
               [[1652044, 'Alphabet Inc.', 'GOOGL', 'Nasdaq'], [1652044, 'Alphabet Inc.', 'GOOG', 'Nasdaq']])
    assert {k: v for k, v in empreintes(sortie).items() if not k.startswith(lg.DOSSIER)} == avant
    assert s['GOOG'] == s['GOOGL']
    g = s['GOOGL']
    assert [l[0][:4] for l in g['exercices']] == [str(a) for a in range(2009, 2018)]
    assert g['cik'] == 1652044 and set(g.get('depots_cik', {}).values()) == {1288776}
    assert ligne(g, '2009-12-31')['ca'] == 23651


def test_un_symbole_europeen_reste_a_la_societe_europeenne(tmp_path, monkeypatch):
    os.makedirs(tmp_path / 'sortie')
    (tmp_path / 'sortie' / 'comptes-europe.json').write_text('{"societes":{"AUB.PA":{}}}')
    s = lancer(tmp_path, monkeypatch, {7: societe('Essai', {2025: {'Revenues': 1000, 'NetIncomeLoss': 100}})},
               [[7, 'Essai Inc.', 'AUB', 'NYSE'], [7, 'Essai Inc.', 'AUB-PA', 'NYSE']])
    assert list(s) == ['AUB']


def test_la_raison_d_un_vide_n_est_pas_comptee_quand_le_montant_est_publie_sous_son_nom():
    ex = {'fin': '2025-12-31', 'v': {'capitaux_propres': 9 * M, 'capitaux_totaux': 9 * M},
          'etiquettes': {'capitaux_propres': 'StockholdersEquity', 'capitaux_totaux': 'StockholdersEquity'}}
    res = lg.en_lignes(ex, {}, [{'resultat': {}, 'bilan': {'StockholdersEquity': 9 * M}, 'flux': {}}])
    assert res['v'] == {'capitaux_propres': 9 * M} and res['vides'] == {}


def test_la_part_du_groupe_peut_depasser_l_actif_avec_des_minoritaires_negatifs(tmp_path, monkeypatch):
    d = societe('Essai', {2025: {'Revenues': 1000, 'NetIncomeLoss': 100}})
    for e, v in (('Assets', 99), ('StockholdersEquity', 110), ('MinorityInterest', -28),
                 ('StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest', 82)):
        ajouter(d, e, 'Essai-2025', v * M, '2025-12-31')
    l = ligne(lancer(tmp_path, monkeypatch, {7: d}, [[7, 'Essai Inc.', 'ES', 'NYSE']])['ES'], '2025-12-31')
    assert (l['capitaux_propres'], l['minoritaires_bilan'], l['capitaux_totaux']) == (110, -28, 82)
