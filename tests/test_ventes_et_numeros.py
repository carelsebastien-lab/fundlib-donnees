"""Le chiffre d'affaires d'un exercice (edgar/construire_comptes_us.py) : corrigé ou retrouvé seulement sur preuve ; et les années
d'avant un changement de numéro EDGAR, reprises seulement sur preuve. Les cas nommés sont ceux des données de la SEC du 24/12/2026."""
import json
import os
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(ICI), 'edgar'))
import construire_comptes_us as us  # noqa: E402

M = 1_000_000


def an(annee, candidats=None, **postes):
    """Les grandeurs d'un exercice, en millions ; `candidats` : les étiquettes de vente publiées, la plus prioritaire d'abord."""
    fin = f'{annee}-12-31'
    b = {g: (v * M, g, fin) for g, v in postes.items()}
    if candidats:
        b['candidats'] = {e: (v * M, e, fin) for e, v in candidats.items()}
        b['ca'] = next(iter(b['candidats'].values()))
    return b


def suite(*exercices):
    return {a: e for a, e in exercices}


# --- ventes_verifiees : un chiffre publié, démenti par le compte de résultat -------------------------------------------

def test_l_etiquette_egale_au_compte_de_resultat_remplace_le_sous_total():
    # QuinStreet, exercice clos en juin 2026 : une ligne « Revenues » très en dessous des ventes de l'année
    annees = {2026: an(2026, {'Revenues': 100, 'RevenueFromContract': 1200}, brut=120, cout_ventes=1080)}
    assert us.ventes_verifiees(annees)[2026][:2] == (1200 * M, 'RevenueFromContract')


def test_un_ecart_de_moins_de_vingt_pour_cent_ne_change_rien():
    # Lazard : revenus bruts et revenus nets d'intérêts, deux chiffres justes
    annees = {2024: an(2024, {'Revenues': 3140, 'RevenuesNetOfInterestExpense': 3052}, exploitation=400, charges_totales=2652)}
    assert us.ventes_verifiees(annees) == {}


def test_un_ecart_sans_autre_etiquette_et_sans_saut_ne_change_rien():
    # le coût des ventes publié peut n'être qu'une partie du coût : l'écart seul ne prouve pas que les ventes sont fausses
    annees = suite((2023, an(2023, {'Revenues': 166})), (2024, an(2024, {'Revenues': 174}, brut=10, cout_ventes=21)), (2025, an(2025, {'Revenues': 180})))
    assert us.ventes_verifiees(annees) == {}


def test_une_erreur_d_echelle_prend_le_total_du_compte_de_resultat():
    # RPC, exercice 2015 : 41 919 millions publiés, 1 264 au compte de résultat
    annees = suite((2014, an(2014, {'Revenues': 2337})), (2015, an(2015, {'Revenues': 41919}, brut=280, cout_ventes=984)), (2016, an(2016, {'Revenues': 729})))
    assert us.ventes_verifiees(annees) == {2015: (1264 * M, 'compte de résultat', '2015-12-31')}


def test_sans_compte_de_resultat_une_autre_etiquette_proche_des_deux_annees_voisines():
    # Xerox 2018 : 117 (Revenues) et 9 662 ; IonQ 2022 : 1 235 et 11,131
    for avant, faux, juste, apres in ((9991, 117, 9662, 9066), (2.099, 1235, 11.131, 22.042)):
        annees = suite((2017, an(2017, {'R': avant})), (2018, an(2018, {'Revenues': faux, 'R': juste})), (2019, an(2019, {'R': apres})))
        assert us.ventes_verifiees(annees)[2018][0] == juste * M
        del annees[2019]  # une seule année voisine : pas de preuve
        assert us.ventes_verifiees(annees) == {}


def test_un_vrai_pic_reste():
    # CRISPR Therapeutics : 0,7 puis 915 puis 1,2 millions, c'est vrai ; aucune autre étiquette ne dit autre chose
    annees = suite((2020, an(2020, {'Revenues': 0.719})), (2021, an(2021, {'Revenues': 914.963})), (2022, an(2022, {'Revenues': 1.198})))
    assert us.ventes_verifiees(annees) == {}


# --- ventes_prouvees : les ventes totales balisées sous le nom d'un métier ---------------------------------------------

BIENS, SERVICES = 'ventes:SalesRevenueGoodsNet', 'ventes:SalesRevenueServicesNet'


def test_ventes_de_biens_egales_au_compte_de_resultat():
    annees = {2010: an(2010, **{BIENS: 35119, 'brut': 22426, 'cout_ventes': 12693})}
    assert us.ventes_prouvees(annees)[2010][0] == 35119 * M
    # Constellation Brands : ventes avant droits d'accise, 24 % au-dessus du compte de résultat
    assert us.ventes_prouvees({2010: an(2010, **{BIENS: 4097, 'brut': 1200, 'cout_ventes': 2132})}) == {}


def test_biens_et_services_ensemble():
    annees = {2012: an(2012, **{BIENS: 60, SERVICES: 40, 'brut': 30, 'cout_ventes': 70})}
    assert us.ventes_prouvees(annees)[2012][0] == 100 * M
    # sans compte de résultat, deux morceaux ne disent pas s'il en manque un troisième
    assert us.ventes_prouvees({2012: an(2012, **{BIENS: 60, SERVICES: 40})}) == {}


def test_sans_compte_de_resultat_l_etiquette_doit_avoir_toujours_ete_le_total():
    vieux, commun = an(2010, **{BIENS: 90}), an(2016, {'Revenues': 100}, **{BIENS: 100})
    assert us.ventes_prouvees({2010: vieux, 2016: commun})[2010][0] == 90 * M
    assert us.ventes_prouvees({2010: vieux}) == {}  # rien à comparer
    assert us.ventes_prouvees({2010: vieux, 2016: commun, 2017: an(2017, {'Revenues': 120}, **{BIENS: 80})}) == {}  # une année, elle n'était qu'une partie


# --- ancien_numero ------------------------------------------------------------------------------------------------------

def publie(**ventes_et_net):
    return {int(a[1:]): an(int(a[1:]), {'Revenues': ca}, net=net) for a, (ca, net) in ventes_et_net.items()}


def test_ancien_numero_prouve_par_deux_annees_identiques():
    nouveau = publie(a2022=(17873, 5178), a2023=(17859, 5502), a2024=(20407, 6369))
    ancien = publie(a2020=(16205, 4932), a2021=(19374, 5901), a2022=(17873, 5178), a2023=(17859, 5502))
    assert us.ancien_numero(nouveau, {7: ancien}, lambda c: False) == 7
    assert us.ancien_numero(nouveau, {7: publie(a2021=(19374, 5901), a2023=(17859, 5502))}, lambda c: False) is None  # une seule année
    assert us.ancien_numero(nouveau, {7: publie(a2021=(19374, 5901), a2023=(17859, 5502))}, lambda c: True) == 7  # … et le même nom


def test_un_ancien_numero_d_une_autre_activite_n_est_pas_repris():
    # Turning Point Brands et Standard Diversified, un ancien laboratoire dix fois plus petit devenu sa société de tête
    nouveau = publie(a2014=(200, 10), a2015=(197, 9))
    assert us.ancien_numero(nouveau, {7: publie(a2013=(20, -1), a2014=(200, 10), a2015=(197, 9))}, lambda c: False) is None


def test_un_ancien_numero_sans_annee_de_plus_ne_sert_a_rien():
    nouveau = publie(a2014=(200, 10), a2015=(197, 9))
    assert us.ancien_numero(nouveau, {7: nouveau}, lambda c: True) is None


# --- le robot entier ----------------------------------------------------------------------------------------------------

def lancer(tmp_path, monkeypatch, faits, tickers):
    """faits : {cik: {année: {étiquette: millions}}}."""
    def frame(e, unite, periode):
        a = int(periode[2:6])
        return [] if periode.endswith('I') else [{'cik': c, 'val': f[a][e] * M, 'end': f'{a}-12-31', 'entityName': f'NOM {c}'} for c, f in faits.items() if e in f.get(a, {})]
    monkeypatch.setattr(us, 'frame', frame)
    monkeypatch.setattr(us, 'lire', lambda url, nom: {'data': tickers})
    monkeypatch.setattr(us, 'RACINE', str(tmp_path))
    monkeypatch.setattr(us, 'AN', 2026)
    monkeypatch.setattr(us, 'ANNEES', list(range(2008, 2027)))
    us.main()
    publie_, tout = json.load(open(tmp_path / 'comptes-us.json')), json.load(open(tmp_path / '.cache' / 'historique-us.json'))
    i = publie_['colonnes'].index('ca_m')
    return [{s: [(l[0][:4], l[i]) for l in v['exercices']] for s, v in f['societes'].items()} for f in (publie_, tout)]


def test_de_l_ancien_numero_a_l_historique(tmp_path, monkeypatch):
    v = lambda ca, net: {'Revenues': ca, 'NetIncomeLoss': net}
    faits = {1: {a: v(100 + a, a) for a in range(2022, 2026)}, 2: {a: v(100 + a, a) for a in range(2012, 2024)}}
    p, t = lancer(tmp_path, monkeypatch, faits, [[1, 'AAA Inc', 'AAA', 'NYSE']])
    assert t['AAA'] == [(str(a), 100.0 + a) for a in range(2012, 2026)] and p['AAA'] == t['AAA'][-6:]


def test_un_exercice_sans_ventes_va_dans_l_historique_seulement(tmp_path, monkeypatch):
    faits = {1: {2022: {'NetIncomeLoss': -30}, 2023: {'Revenues': 5, 'NetIncomeLoss': -20}, 2024: {'NetIncomeLoss': -10}}}
    p, t = lancer(tmp_path, monkeypatch, faits, [[1, 'AAA Inc', 'AAA', 'NYSE']])
    assert p['AAA'] == [('2023', 5.0)] and t['AAA'] == [('2022', None), ('2023', 5.0), ('2024', None)]


def test_des_comptes_anciens_ne_se_presentent_pas_comme_les_derniers(tmp_path, monkeypatch):
    faits = {1: {a: {'Revenues': 5, 'NetIncomeLoss': 1} for a in range(2010, 2014)}, 2: {2025: {'Revenues': 7}}}
    p, t = lancer(tmp_path, monkeypatch, faits, [[1, 'AAA Inc', 'AAA', 'NYSE'], [2, 'BBB Inc', 'BBB', 'NYSE']])
    assert set(p) == set(t) == {'BBB'}
