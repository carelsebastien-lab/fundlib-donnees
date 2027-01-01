"""Un rapport annuel qui écrit ses milliers sans le dire (montants mille fois trop petits) : ses exercices ne sont pas publiés.
Données inventées ; les montants de `rapport_annuel` sont ceux du document, en milliers."""
import os
import sys

import pytest

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(ICI), 'edgar'))
import faits_annuels as fa  # noqa: E402
import faits_trimestriels as ft  # noqa: E402

FLUX = ('Revenues', 'NetIncomeLoss', 'OperatingIncomeLoss', 'IncomeTaxExpenseBenefit', 'CostOfRevenue')
BILAN = ('Assets', 'LiabilitiesAndStockholdersEquity', 'StockholdersEquity', 'AssetsCurrent', 'LiabilitiesCurrent')
TRESORERIE = 'CashAndCashEquivalentsAtCarryingValue'


def montants(an):
    """Dix montants d'un exercice, en milliers, tous différents d'une année à l'autre et sous le million."""
    return {e: (an - 2000) * 1000 + 137 * (10 - i) + 11 for i, e in enumerate(FLUX + BILAN)}


def societe(*rapports, monnaie='USD'):
    """companyfacts inventés. rapports : (numéro, année du dépôt, [années montrées], facteur[, {étiquette: montant} en plus])."""
    faits = {}
    for numero, depot, annees, facteur, *plus in rapports:
        for an in annees:
            for e, v in {**montants(an), **(plus[0] if plus else {})}.items():
                f = {'accn': numero, 'form': '10-K', 'filed': f'{depot}-03-01', 'end': f'{an}-12-31', 'val': v * facteur}
                if e not in (*BILAN, TRESORERIE):
                    f['start'] = f'{an}-01-01'
                faits.setdefault(e, {'units': {monnaie: []}})['units'][monnaie].append(f)
    return {'facts': {'us-gaap': faits}}


def lire(d):
    return [x['fin'][:4] for x in fa.lire_exercices(fa.rapports(d))]


# trois rapports sans échelle, deux justes : les sans échelle sont les plus nombreux, fa.a_l_echelle écarte les justes (le cas réel)
PLUS_NOMBREUX = [('a', 2011, [2009, 2010], 1), ('b', 2012, [2010, 2011], 1), ('c', 2013, [2011, 2012], 1),
                 ('d', 2015, [2012, 2013, 2014], 1000), ('e', 2016, [2014, 2015], 1000)]


def test_les_rapports_sans_echelle_sont_reconnus():
    assert fa.rapports_sans_echelle(societe(*PLUS_NOMBREUX)) == {'a', 'b', 'c'}  # « a » par « b », qu'il redit
    raps = fa.rapports(societe(*PLUS_NOMBREUX))
    assert {n for n, r in raps.items() if r.get('sans_echelle')} == {'a', 'b', 'c'}


def test_l_exercice_lu_dans_un_rapport_sans_echelle_n_est_pas_publie():
    # a_l_echelle écarte « d », juste : sans la règle, 2009 à 2012 seraient publiés mille fois trop petits
    exos = fa.lire_exercices(fa.rapports(societe(*PLUS_NOMBREUX)))
    assert [x['fin'][:4] for x in exos] == ['2014', '2015']
    assert exos[0]['v']['ca'] == montants(2014)['Revenues'] * 1000  # le montant du rapport juste : rien n'est multiplié


def test_un_rapport_ecarte_par_l_echelle_ne_vide_rien():
    # un seul rapport sans échelle contre deux justes : a_l_echelle l'écarte déjà, les rapports justes donnent ses années
    d = societe(('a', 2011, [2009, 2010], 1), ('d', 2012, [2009, 2010], 1000), ('e', 2013, [2010, 2011], 1000))
    assert fa.rapports_sans_echelle(d) == {'a'}
    assert lire(d) == ['2009', '2010', '2011']


def test_sans_temoin_rien_n_est_vide():
    # une société dont tous les rapports sont petits : rien ne dit qu'ils sont en milliers
    assert lire(societe(('a', 2011, [2009, 2010], 1), ('b', 2012, [2010, 2011], 1))) == ['2009', '2010', '2011']


def test_une_coquille_devenue_grande_garde_ses_petites_annees():
    # aucun exercice commun à deux échelles : les petites années sont de vraies petites années
    d = societe(('a', 2011, [2009, 2010], 1), ('d', 2014, [2012, 2013], 1000))
    assert fa.rapports_sans_echelle(d) == set() and lire(d) == ['2009', '2010', '2012', '2013']


def _deux(bruts, justes):
    """Deux rapports sur la même année : {étiquette: montant} de chacun."""
    faits = {}
    for numero, postes in (('a', bruts), ('b', justes)):
        for e, v in postes.items():
            faits.setdefault(e, {'units': {'USD': []}})['units']['USD'].append(
                {'accn': numero, 'form': '10-K', 'filed': '2012-03-01', 'end': '2010-12-31', 'val': v})
    return fa.rapports_sans_echelle({'facts': {'us-gaap': faits}})


def _postes(n, debut=0):
    return {f'E{i}': 111 + i for i in range(debut, debut + n)}


def _mille(p, fois=1000):
    return {e: v * fois for e, v in p.items()}


@pytest.mark.parametrize('ronds, reconnu', [(3, True), (4, False)])  # 15 % de multiples de 1 000 au plus : 3 sur 20
def test_au_plus_15_pour_cent_de_multiples_de_mille(ronds, reconnu):
    p = _postes(20)
    p.update({f'E{i}': 5000 + 1000 * i for i in range(ronds)})
    assert (_deux(p, _mille(p)) == {'a'}) is reconnu


@pytest.mark.parametrize('grands, reconnu', [(2, True), (3, False)])  # 90 % sous le million au moins : 18 sur 20
def test_au_moins_90_pour_cent_sous_un_million(grands, reconnu):
    p = _postes(20)
    p.update({f'E{i}': 2_000_111 + i for i in range(grands)})
    assert (_deux(p, _mille(p)) == {'a'}) is reconnu


@pytest.mark.parametrize('ronds, reconnu', [(17, True), (16, False)])  # le témoin : 85 % de multiples de 1 000 au moins
def test_le_temoin_est_en_milliers(ronds, reconnu):
    p = _postes(20)
    temoin = _mille(p)
    temoin.update({f'E{i}': 111 + i for i in range(ronds, 20)})
    assert (_deux(p, temoin) == {'a'}) is reconnu


@pytest.mark.parametrize('memes, autres, reconnu', [(2, 2, True), (1, 0, False), (2, 3, False)])  # la moitié des communs, deux au moins
def test_la_moitie_des_montants_communs_et_deux_au_moins(memes, autres, reconnu):
    p = _postes(memes + autres)
    temoin = _mille(_postes(memes)) | _mille(_postes(autres, memes), 7000)
    temoin.update(_mille(_postes(30, 50)))  # du remplissage en milliers, sans étiquette commune
    assert (_deux(p, temoin) == {'a'}) is reconnu


@pytest.mark.parametrize('fois, reconnu', [(1000, True), (1004, True), (1010, False), (100, False)])
def test_mille_fois_a_un_demi_pour_cent_pres(fois, reconnu):
    p = _postes(20)
    temoin = _mille(p, fois)
    temoin.update(_mille(_postes(200, 50)))  # pour rester « en milliers » avec un autre facteur
    assert (_deux(p, temoin) == {'a'}) is reconnu


def test_un_montant_venu_du_seul_rapport_sans_echelle_vide_l_exercice():
    # le rapport juste est le plus récent mais ne dit pas la trésorerie : elle viendrait, mille fois trop petite, du rapport sans échelle
    treso = {TRESORERIE: 771}
    raps = fa.rapports(societe(('d', 2012, [2010, 2011], 1000), ('a', 2011, [2009, 2010], 1, treso)))
    raps['a']['sans_echelle'] = True
    recents = sorted(raps.values(), key=lambda r: r['depot'], reverse=True)
    v = {'ca': montants(2010)['Revenues'] * 1000, 'tresorerie': 771}
    assert fa.lu_sans_echelle(v, recents, '2010-12-31')
    assert not fa.lu_sans_echelle({'ca': v['ca']}, recents, '2010-12-31')
    # le même montant dit aussi par un rapport juste : il a son témoin
    assert not fa.lu_sans_echelle({'x': montants(2010)['Revenues'] * 1000}, recents, '2010-12-31')
    # le nombre d'actions n'est pas un montant en dollars
    assert not fa.lu_sans_echelle({'actions': 771}, recents, '2010-12-31')
    assert not fa.lu_sans_echelle(v, recents, '2013-12-31')  # aucun rapport n'en parle


def test_un_exercice_dont_aucun_rapport_n_est_juste_est_retire_meme_sans_montant_recopie():
    # un montant calculé (une somme) ne figure dans aucun rapport : l'exercice sort quand même
    raps = fa.rapports(societe(('a', 2011, [2009, 2010], 1)))
    raps['a']['sans_echelle'] = True
    assert fa.lu_sans_echelle({'ca': 123}, list(raps.values()), '2010-12-31')


def test_un_montant_redit_par_un_rapport_juste_a_son_temoin():
    treso = {TRESORERIE: 771}
    raps = fa.rapports(societe(('a', 2011, [2010], 1, treso), ('d', 2012, [2010], 1000, {TRESORERIE: 0.771})))
    raps['a']['sans_echelle'] = True
    assert raps['d']['dates']['2010-12-31'][TRESORERIE] == 771
    assert not fa.lu_sans_echelle({'tresorerie': 771}, list(raps.values()), '2010-12-31')


def test_dans_la_monnaie_lue_seulement():
    d = societe(*PLUS_NOMBREUX, monnaie='CNY')
    assert fa.rapports_sans_echelle(d) == set()
    assert fa.rapports_sans_echelle(d, 'CNY') == {'a', 'b', 'c'}
    assert {n for n, r in fa.rapports(d, 'CNY').items() if r.get('sans_echelle')} == {'a', 'b', 'c'}


def test_les_trimestres_ne_lisent_pas_un_rapport_annuel_sans_echelle():
    assert ft.rapports_sans_echelle(societe(*PLUS_NOMBREUX)) == {'a', 'b', 'c'}  # la règle annuelle, sans autre témoin


# --- Les trimestres retirés ne font pas remonter les plus anciens --------------------------------------------------------

FINS = {1: ('01-01', '03-31'), 2: ('04-01', '06-30'), 3: ('07-01', '09-30')}


def trimestriels(sans, ans=(2010, 2011, 2012), titres=2_000_000, par_action=True, monnaie='USD'):
    """companyfacts de 10-Q : chacun montre son trimestre et celui d'un an avant. sans : les (année, rang) écrits sans leur échelle."""
    faits, dei = {}, []

    def poser(e, unite, f):
        faits.setdefault(e, {'units': {}})['units'].setdefault(unite, []).append(f)
    for an in ans:
        for rang, (debut, fin) in FINS.items():
            n, facteur = f'q{an}{rang}', 1 if (an, rang) in sans else 1000
            commun = {'accn': n, 'form': '10-Q', 'filed': f'{an}-{rang * 3 + 2:02d}-01'}
            for a in (an - 1, an):
                base = (a - 2000) * 1000 + rang * 100
                periode = {'start': f'{a}-{debut}', 'end': f'{a}-{fin}'}
                for i, e in enumerate(FLUX):
                    poser(e, monnaie, {**commun, **periode, 'val': (base + 137 * (10 - i) + 11) * facteur})
                if par_action:
                    net = (base + 137 * (10 - 1) + 11) * 1000
                    poser('EarningsPerShareBasic', monnaie + '/shares', {**commun, **periode, 'val': round(net / titres, 2)})
            dei.append({**commun, 'end': commun['filed'], 'val': titres})
    return {'facts': {'us-gaap': faits, 'dei': {'EntityCommonStockSharesOutstanding': {'units': {'shares': dei}}}}}


def fins(d, **k):
    return [x['fin'] for x in ft.lire(d, fa.epurer({}, None)[1], **k)]


def test_un_trimestre_retire_laisse_un_trou_et_ne_fait_rien_remonter():
    tous = fins(trimestriels(()), combien=4)
    assert tous == ['2011-09-30', '2012-03-31', '2012-06-30', '2012-09-30']
    assert fins(trimestriels({(2011, 3)}), combien=4) == tous[1:]  # 2011-06-30 ne prend pas sa place


def test_les_trimestres_dans_la_monnaie_lue():
    d = trimestriels({(2011, 3)}, monnaie='CNY')
    assert fins(d, combien=4, monnaie='CNY') == ['2012-03-31', '2012-06-30', '2012-09-30']


# --- Le témoin d'un 10-Q : bénéfice / (bénéfice par action x titres) vaut environ 0,001 -----------------------------------

def test_un_10q_sans_echelle_confirme_par_le_benefice_par_action():
    assert ft.rapports_sans_echelle(trimestriels({(2011, 1)})) == {'q20111'}


def test_sans_benefice_par_action_ou_sans_titres_rien_n_est_retire():
    assert ft.rapports_sans_echelle(trimestriels({(2011, 1)}, par_action=False)) == set()
    d = trimestriels({(2011, 1)})
    del d['facts']['dei']
    assert ft.rapports_sans_echelle(d) == set()
    assert fa.rapports_sans_echelle(d, formes=fa.FORMES | ft.T_FORMES) == {'q20111'}  # la règle des montants seule le prendrait


def test_un_10q_juste_face_a_un_rapport_mille_fois_trop_grand_n_est_pas_retire():
    # le cas inverse : les autres 10-Q sont mille fois trop grands, celui-ci est juste, son bénéfice par action le dit
    d = trimestriels({(2011, 1)})
    for f in d['facts']['us-gaap']['EarningsPerShareBasic']['units']['USD/shares']:
        if f['accn'] == 'q20111':
            f['val'] = f['val'] / 1000  # ses montants sont les vrais : le bénéfice par action les redit (rapport 1)
    assert fa.rapports_sans_echelle(d, formes=fa.FORMES | ft.T_FORMES) == {'q20111'}
    assert ft.rapports_sans_echelle(d) == set()


def test_une_perte_par_action_balisee_sans_son_signe_confirme_quand_meme():
    d = trimestriels({(2011, 1)})
    for f in d['facts']['us-gaap']['EarningsPerShareBasic']['units']['USD/shares']:
        f['val'] = -f['val']
    assert ft.rapports_sans_echelle(d) == {'q20111'}


@pytest.mark.parametrize('fois, confirme', [(0.0004, False), (0.0006, True), (0.0019, True), (0.0025, False), (1, False)])
def test_la_tolerance_du_temoin(fois, confirme):
    d = trimestriels({(2011, 1)})
    for f in d['facts']['us-gaap']['EarningsPerShareBasic']['units']['USD/shares']:
        if f['accn'] == 'q20111':
            net = next(x['val'] for x in d['facts']['us-gaap']['NetIncomeLoss']['units']['USD'] if x['accn'] == 'q20111' and x['end'] == f['end'])
            f['val'] = net / (fois * 2_000_000)
    assert (ft.rapports_sans_echelle(d) == {'q20111'}) is confirme


def test_un_rapport_annuel_peut_servir_de_temoin_a_un_10q():
    # le seul rapport en milliers qui redonne ce trimestre est un 10-K
    d = trimestriels({(2011, 1)}, ans=(2011,))
    for c in d['facts']['us-gaap'].values():
        for unite, liste in c['units'].items():
            if 'shares' not in unite:
                liste += [{**f, 'accn': 'k', 'form': '10-K', 'val': f['val'] * 1000} for f in liste if f['accn'] == 'q20111']
    assert 'q20111' in ft.rapports_sans_echelle(d)


# --- Les lignes de la règle que les essais ne figeaient pas ---------------------------------------------------------------

def test_une_grande_perte_n_est_pas_un_petit_montant():
    p = _postes(20)
    p.update({f'E{i}': -2_000_111 - i for i in range(3)})
    assert _deux(p, _mille(p)) == set()


def test_les_montants_nuls_ne_comptent_pas():
    p = _postes(20)
    temoin = _mille(p)
    assert _deux(p | {f'Z{i}': 0 for i in range(10)}, temoin | {f'Z{i}': 0 for i in range(10)}) == {'a'}


def test_deux_periodes_de_meme_fin_ne_sont_pas_le_meme_montant():
    faits = {}
    for numero, debut, fois in (('a', '2010-01-01', 1), ('b', '2010-10-01', 1000)):
        for e, v in _postes(20).items():
            faits.setdefault(e, {'units': {'USD': []}})['units']['USD'].append(
                {'accn': numero, 'form': '10-K', 'filed': '2012-03-01', 'start': debut, 'end': '2010-12-31', 'val': v * fois})
    assert fa.rapports_sans_echelle({'facts': {'us-gaap': faits}}) == set()


def _marques(*rapports_):
    """Des rapports construits pour lu_sans_echelle : (sans échelle, {fin: postes}, {jour: postes})."""
    return [{'exercices': e, 'dates': d, **({'sans_echelle': True} if s else {})} for s, e, d in rapports_]


@pytest.mark.parametrize('jour_du_bilan, retire', [('2010-12-31', True), ('2011-01-03', True), ('2009-12-31', False)])
def test_le_bilan_compte_a_dix_jours_de_la_cloture(jour_du_bilan, retire):
    raps = _marques((True, {'2010-12-31': {'Revenues': 5}}, {jour_du_bilan: {'Assets': 771}}), (False, {'2010-12-31': {'Revenues': 5000}}, {}))
    assert fa.lu_sans_echelle({'actif_total': 771}, raps, '2010-12-31') is retire


def test_un_montant_de_l_exercice_venu_du_seul_rapport_sans_echelle():
    raps = _marques((True, {'2010-12-31': {'Revenues': 771}}, {}), (False, {'2010-12-31': {'NetIncomeLoss': 5000}}, {}))
    assert fa.lu_sans_echelle({'ca': 771}, raps, '2010-12-31')


def test_la_copie_convertie_d_un_rapport_sans_echelle_est_marquee_aussi():
    d = societe(*PLUS_NOMBREUX, monnaie='CNY')
    for c in d['facts']['us-gaap'].values():
        c['units']['USD'] = [{**f, 'val': f['val'] / 7} for f in c['units']['CNY']]
    raps = fa.rapports(d, 'CNY')
    assert {n for n, r in raps.items() if r['jumeau_de'].get('sans_echelle')} == {'a', 'b', 'c'}


def test_les_societes_etrangeres_ne_lisent_rien_d_un_rapport_sans_echelle():
    import construire_comptes_etrangers as et
    faits = societe(*PLUS_NOMBREUX)['facts']['us-gaap']
    propres = et.sans_les_rapports(faits, {'a', 'b', 'c'})
    assert {f['accn'] for c in propres.values() for l in c['units'].values() for f in l} == {'d', 'e'}
    assert et.annuels(propres, ['Revenues'], 'USD', True) == {f'{an}-12-31': montants(an)['Revenues'] * 1000 for an in range(2012, 2016)}


def test_le_robot_des_societes_etrangeres_ecarte_le_rapport_sans_echelle(tmp_path, monkeypatch):
    import json
    import zipfile
    import construire_comptes_etrangers as et
    faits = {}
    for numero, annees, facteur in (('a', [2016, 2017], 1), ('d', [2016, 2017, 2018], 1000)):
        for an in annees:
            for e, v in (('Revenue', 900_011 + an), ('ProfitLoss', 90_011 + an)):
                faits.setdefault(e, {'units': {'EUR': []}})['units']['EUR'].append(
                    {'accn': numero, 'form': '20-F', 'start': f'{an}-01-01', 'end': f'{an}-12-31', 'val': v * facteur})
    with zipfile.ZipFile(tmp_path / 'a.zip', 'w') as z:
        z.writestr('CIK0000000002.json', json.dumps({'facts': {'ifrs-full': faits}}))
    from construire_comptes_us import COLONNES as colonnes
    (tmp_path / 'comptes-us.json').write_text(json.dumps({'colonnes': colonnes, 'societes': {}}), encoding='utf-8')
    monkeypatch.setattr(et, 'telecharger', lambda url, nom: str(tmp_path / 'a.zip'))
    monkeypatch.setattr(et, 'cotees', lambda: [[2, 'BBB NV', 'BBB', 'NYSE']])
    monkeypatch.setattr(et, 'RACINE', str(tmp_path))
    monkeypatch.setenv('ESSAI', 'BBB')
    et.main()
    lignes = json.loads((tmp_path / 'comptes-etrangers-essai.json').read_text())['societes']['BBB']['exercices']
    assert [l[colonnes.index('ca_m')] for l in lignes] == [902.027, 902.028, 902.029]
