"""Le robot des comptes américains (edgar/construire_comptes_us.py) : de l'archive de la SEC aux fichiers publiés. La lecture des
rapports a ses propres essais (test_faits_annuels.py), sur les mêmes cas figés."""
import gzip
import http.client
import io
import json
import os
import ssl
import sys
import urllib.error
import zipfile
from datetime import date

import pytest

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(ICI), 'edgar'))
import construire_comptes_us as us  # noqa: E402

M = 1_000_000
with gzip.open(os.path.join(ICI, 'donnees', 'companyfacts-cas.json.gz')) as _f:
    CAS = json.load(_f)


def societe(nom, annees, **anciens):
    """Des « companyfacts » construits : {année: {étiquette: millions}}, un rapport par année."""
    faits = {}
    for a, postes in annees.items():
        for e, v in postes.items():
            if v is None:
                continue
            faits.setdefault(e, {'units': {'USD': []}})['units']['USD'].append(
                {'start': f'{a}-01-01', 'end': f'{a}-12-31', 'val': v * M, 'accn': f'{nom}-{a}', 'form': '10-K', 'filed': f'{a + 1}-02-15'})
    return {'entityName': nom, 'facts': {'us-gaap': faits}}


def lancer(tmp_path, monkeypatch, societes, bourse, an=2026):
    """societes : {cik: companyfacts} ; bourse : [[cik, nom, symbole, place]]. Renvoie (publié, historique), {symbole: {clôture: {colonne: valeur}}}."""
    cache = tmp_path / 'cache'
    cache.mkdir()
    with zipfile.ZipFile(cache / 'companyfacts.zip', 'w') as z:
        for cik, d in societes.items():
            z.writestr(f'CIK{cik:010d}.json', json.dumps(d))
    (cache / 'company_tickers_exchange.json').write_text(json.dumps({'data': bourse}))
    monkeypatch.setattr(us, 'CACHE', str(cache))
    monkeypatch.setattr(us, 'RACINE', str(tmp_path))
    if an:  # None : le jour déjà réglé
        monkeypatch.setattr(us, 'JOUR', date(an, 12, 31))
    us.main()
    res = []
    for ch in (tmp_path / 'comptes-us.json', tmp_path / '.cache' / 'historique-us.json'):
        d = json.loads(ch.read_text())
        res.append({s: {l[0]: dict(zip(d['colonnes'], l)) for l in v['exercices']} for s, v in d['societes'].items()})
    return res


def ventes(societe_):
    return {f[:4]: l['ca_m'] for f, l in societe_.items()}


def test_yeti_du_bilan_aux_ratios(tmp_path, monkeypatch):
    p, _ = lancer(tmp_path, monkeypatch, {1670592: CAS['YETI']}, [[1670592, 'YETI Holdings, Inc.', 'YETI', 'NYSE']])
    l = p['YETI']['2026-01-03']
    assert l['actif_ct_m'] == 660.326 and l['cp_m'] == 650.276 and l['liquidite'] == round(660326000 / 334339000, 4)
    # ROIC : résultat d'exploitation après impôt ÷ (capitaux propres + dettes − trésorerie)
    capital = 650276000 + (68301000 + 4219000) - 188342000
    assert l['roic'] == round(213557000 * (1 - 54894000 / 220281000) / capital, 4)
    assert l['croissance'] == round(1868494 / 1829873 - 1, 4)


def test_sans_capitaux_propres_pas_de_roic(tmp_path, monkeypatch):
    p, _ = lancer(tmp_path, monkeypatch, {1086600: CAS['ARLP']}, [[1086600, 'ALLIANCE RESOURCE PARTNERS LP', 'ARLP', 'Nasdaq']])
    l = p['ARLP']['2025-12-31']
    assert (l['cp_m'], l['roic'], l['dette'], l['ca_m']) == (None, None, None, 2194.811) and l['marge'] is not None


def test_alphabet_reprend_les_annees_de_google(tmp_path, monkeypatch):
    p, t = lancer(tmp_path, monkeypatch, {1652044: CAS['GOOGL'], 1288776: CAS['GOOGLE']},
                  [[1652044, 'Alphabet Inc.', 'GOOGL', 'Nasdaq'], [1652044, 'Alphabet Inc.', 'GOOG', 'Nasdaq']], an=2018)
    assert ventes(t['GOOGL']) == {'2009': 23651, '2010': 29321, '2011': 37905, '2012': 46039, '2013': 55519, '2014': 66001, '2015': 74989, '2016': 90272, '2017': 110855}
    assert json.loads((tmp_path / 'comptes-us.json').read_text())['societes']['GOOGL']['autres'] == ['GOOG']
    assert [f[:4] for f in p['GOOGL']] == ['2012', '2013', '2014', '2015', '2016', '2017']


def test_six_exercices_publies_et_tous_dans_l_historique(tmp_path, monkeypatch):
    v = lambda a: {'Revenues': 100 + a - 2008, 'NetIncomeLoss': 10, 'NetCashProvidedByUsedInOperatingActivities': 20, 'PaymentsToAcquirePropertyPlantAndEquipment': 5}
    p, t = lancer(tmp_path, monkeypatch, {1: societe('AAA', {a: v(a) for a in range(2008, 2026)})}, [[1, 'AAA Inc', 'AAA', 'NYSE']])
    assert [f[:4] for f in p['AAA']] == ['2020', '2021', '2022', '2023', '2024', '2025']
    assert [f[:4] for f in t['AAA']] == [str(a) for a in range(2008, 2026)]
    l = t['AAA']['2008-12-31']
    assert (l['ca_m'], l['fcf_m'], l['net_m']) == (100.0, 15.0, 10.0)


def test_de_l_ancien_numero_a_l_historique(tmp_path, monkeypatch):
    v = lambda a: {'Revenues': 100 + a, 'NetIncomeLoss': a}
    nouveau, ancien = societe('AAA', {a: v(a) for a in range(2022, 2026)}), societe('VIEUX NOM', {a: v(a) for a in range(2012, 2024)})
    p, t = lancer(tmp_path, monkeypatch, {1: nouveau, 2: ancien}, [[1, 'AAA Inc', 'AAA', 'NYSE']])
    assert ventes(t['AAA']) == {str(a): 100.0 + a for a in range(2012, 2026)} and set(p) == {'AAA'} and len(p['AAA']) == 6


def test_une_annee_sans_ventes_reste_dans_la_suite(tmp_path, monkeypatch):
    # un laboratoire : une seule année de ventes ; les autres exercices sont publiés aussi, case vide
    faits = {2022: {'NetIncomeLoss': -30}, 2023: {'Revenues': 5, 'NetIncomeLoss': -20}, 2024: {'NetIncomeLoss': -10}}
    p, t = lancer(tmp_path, monkeypatch, {1: societe('AAA', faits)}, [[1, 'AAA Inc', 'AAA', 'NYSE']])
    assert ventes(p['AAA']) == ventes(t['AAA']) == {'2022': None, '2023': 5.0, '2024': None}


def test_ni_comptes_trop_anciens_ni_fonds_ni_coquille(tmp_path, monkeypatch):
    v = {'Revenues': 5, 'NetIncomeLoss': 1}
    societes = {1: societe('A', {a: v for a in range(2010, 2014)}), 2: societe('B', {2025: v}), 3: societe('C', {2025: v}), 4: societe('D', {2025: {'NetIncomeLoss': -1}}),
                5: societe('E', {2025: v}), 6: societe('F', {2025: v})}
    bourse = [[1, 'AAA Inc', 'AAA', 'NYSE'], [2, 'BBB Inc', 'BBB', 'NYSE'], [3, 'iShares Gold Trust', 'IAU', 'NYSE'], [4, 'Coquille Corp', 'DDD', 'Nasdaq'],
              [5, 'Hors bourse Inc', 'EEE', 'OTC'], [6, 'Realty Income Trust', 'FFF', 'NYSE']]
    p, t = lancer(tmp_path, monkeypatch, societes, bourse)
    assert set(p) == set(t) == {'BBB', 'FFF'}
    manques = json.loads((tmp_path / 'manques-us.json').read_text())['societes']
    assert {s for s, m in manques.items() if m['raison'] == 'sans_comptes'} == {'AAA', 'IAU', 'DDD'}


def test_la_dette_totale_quand_la_part_a_long_terme_n_est_pas_balisee(tmp_path, monkeypatch):
    # Exelon 2025 : seule la part à moins d'un an est balisée à côté du total ; la dette n'est pas cette part
    p, _ = lancer(tmp_path, monkeypatch, {1109357: CAS['EXC']}, [[1109357, 'EXELON CORP', 'EXC', 'Nasdaq']])
    assert p['EXC']['2025-12-31']['dette_fin_m'] > 49000 and p['EXC']['2025-12-31']['dette'] > 1.5


@pytest.mark.parametrize('symbole, fin, dette', [
    ('PYPL', '2025-12-31', 11476.0),     # PayPal : la part à moins d'un an n'est que dans le total
    ('NFLX', '2019-12-31', 14759.26),    # Netflix : le total comprend les intérêts à venir (20 723)
    ('NFLX', '2020-12-31', 16308.973),
    ('TSLA', '2025-12-31', 8376.0),      # Tesla : « LongTermDebt » n'est que la part à plus d'un an
    ('GGG', '2025-12-26', None),         # Graco : seule la part à moins d'un an est balisée (1,6)
    ('PPC', '2021-12-26', 3247.358),     # Pilgrim's Pride : le total, crédit-bail compris, sous une étiquette moins courante
    ('NNN', '2025-12-31', 4472.324),     # NNN REIT : une étiquette moins courante, NotesPayable
    ('AVA', '2025-12-31', 3183.0),       # Avista : une étiquette moins courante (2 759), les emprunts à court terme en plus (388), le crédit-bail (36)
    ('OPRT', '2025-12-31', None),        # Oportun : la dette lue (268) n'explique pas les intérêts payés (195)
    ('JPM', '2025-12-31', 499982.0),     # JPMorgan : 435 206 à plus d'un an, et 64 776 à court terme
    ('GM', '2025-12-31', 131574.0),
    ('GS2023', '2023-12-31', 317822.0),  # Goldman Sachs : le total comprend déjà le court terme (393 767 en le comptant deux fois)
    ('LLY', '2024-12-31', 33644.2),      # Eli Lilly : « DebtCurrent » comprend déjà les billets de trésorerie (37 982)
    ('NDAQ', '2025-12-31', 9004.0),
    ('IBM', '2025-12-31', 62413.0),      # IBM : le même montant (6 424) sous deux étiquettes, dont une comprend le crédit-bail (1 153, à part)
    ('JNJ', '2025-12-28', 47933.0),      # Johnson & Johnson : les emprunts à court terme (8 495) comprennent la part à moins d'un an (2 000)
    ('AMD', '2025-12-27', 3222.0),
    ('D', '2025-12-31', 48941.0),        # Dominion : là, ils s'ajoutent
    ('CVX', '2025-12-31', 40758.0),      # Chevron : la dette à long terme du bilan comprend ses échéances
    ('DUK', '2025-12-31', 89836.0),      # Duke Energy : le crédit-bail déjà compris
    ('RKT', '2025-12-31', None),         # Rocket : deux dettes qui s'ajoutent
    ('DBX', '2025-12-31', None),         # Dropbox : une ligne de crédit et des convertibles
    ('CL', '2025-12-31', 7986.0),        # Colgate : ses « emprunts bancaires à court terme » sont la part à moins d'un an
    ('HST', '2025-12-31', 5077.0),       # Host Hotels : 1 274 sous une étiquette, 5 077 en tout sous une autre
    ('SEAT', '2025-12-31', 383.431),     # Vivid Seats : la dette lue (33) n'explique pas les intérêts, le total si
    ('XYZ', '2025-12-31', None),         # Block : une ligne de crédit (898), et 5 716 d'autres emprunts
    ('DE', '2026-11-01', None),          # Deere : seulement la dette à moins d'un an (15 102), 2 849 d'intérêts
    ('BRK-B', '2025-12-31', None),       # Berkshire Hathaway : des intérêts payés, aucune dette balisée ; ce n'est pas zéro
    ('TXT', '2026-01-03', None),         # Textron : des intérêts nets négatifs disent la même chose
    ('WSFS', '2025-12-31', None),        # une banque dont les emprunts ne sont pas lus
    ('LSTR', '2025-12-27', 76.822),      # Landstar : le crédit-bail explique les intérêts
    ('CHWY', '2026-02-01', 0.0),         # Chewy : des intérêts sans importance
    ('RS', '2022-12-31', 1659.6),        # Reliance : le total de tous les emprunts (1 139 à plus d'un an)
    ('VSTM', '2017-12-31', 14.828),      # Verastem : 15 000 millions au total, une erreur d'échelle
    ('TNL', '2014-12-31', 5053.0),       # Wyndham : les obligations seules, 2 423
    ('ANET', '2025-12-31', 0.0),         # Arista : ni dette ni intérêts
])
def test_la_dette_lue_entiere_ou_laissee_vide(symbole, fin, dette):
    lignes = us.lignes_societe(us.fa.lire_exercices(us.fa.rapports(CAS[symbole])))
    l = next(dict(zip(us.COLONNES, l)) for l in lignes if l[0] == fin)
    assert l['dette_fin_m'] == dette
    if dette is None:
        assert l['dette'] is l['roic'] is l['roc_greenblatt'] is l[us.COUVERTURE[0]] is None
        assert not l['piotroski_mesures'] or not int(l['piotroski_mesures']) >> 4 & 1  # le signal de la dette n'est pas mesuré


def test_la_couverture_d_une_dette_publiee_sous_un_autre_nom():
    # Dick's Sporting Goods : la ligne de crédit est à zéro, les obligations (1 905) sont ailleurs ; « 50 » voudrait dire « pas de dette »
    l = dict(zip(us.COLONNES, us.lignes_societe(us.fa.lire_exercices(us.fa.rapports(CAS['DKS'])))[-1]))
    assert round(l['couverture_fdr'], 2) == 1.29


def test_la_caisse_d_une_chambre_de_compensation_n_est_pas_sa_tresorerie():
    # Intercontinental Exchange : en 2021, seule la trésorerie avec les dépôts de garantie de ses clients est balisée
    lignes = [dict(zip(us.COLONNES, l)) for l in us.lignes_societe(us.fa.lire_exercices(us.fa.rapports(CAS['ICE'])))]
    assert {l['fin_exercice'][:4]: l['treso_m'] for l in lignes}['2021'] is None and lignes[-1]['treso_m'] == 837.0


def test_une_ligne_de_credit_n_est_qu_une_partie_de_la_dette():
    x = {'fin': '2025-12-31', 'rang': 2025, 'croissance': None, 'actions_avant': None, 'preuve_ca': 3,
         'v': {'ca': 100 * M, 'net': 5 * M, 'dette_lt': 10 * M, 'dette_totale': 60 * M, 'emprunts_ct': 2 * M},
         'etiquettes': {'dette_lt': 'LongTermLineOfCredit', 'dette_totale': 'LongTermDebt'}}
    dette = lambda **v: dict(zip(us.COLONNES, us.lignes_societe([{**x, 'v': {**x['v'], **{k: n * M for k, n in v.items()}}}])[0]))['dette_fin_m']
    assert dette() == 62.0
    # une dette publiée à part, plus grande que tout ce qui est lu : la nôtre est incomplète ; à peu près la même : c'est elle
    assert dette(SubordinatedDebt=90) is None and dette(SubordinatedDebt=64) == 62.0
    assert dette(NotesPayable=90) == 92.0 and dette(LoansPayable=90) == 90.0 and dette(DebtAndCapitalLeaseObligations=90) == 90.0
    # … sauf si elle dépasse le total des dettes (une erreur d'échelle)
    assert dette(NotesPayable=9000, dettes_totales=300) == 62.0


def test_la_croissance_sur_cinq_ans_ne_melange_pas_deux_perimetres(tmp_path, monkeypatch):
    # une activité vendue en 2023 : 2022 republié à 60 ; chaque croissance se mesure dans un seul rapport (+10 % par an)
    v = lambda ca: {'Revenues': ca, 'NetIncomeLoss': 5}
    d = societe('AAA', {})
    faits = d['facts']['us-gaap']
    ventes_ = {a: 100 * 1.1 ** (a - 2020) for a in range(2020, 2026)}
    for depot in range(2021, 2026):
        for a in (depot - 1, depot):
            for e, x in v(ventes_[a] * (0.6 if depot >= 2023 else 1)).items():
                faits.setdefault(e, {'units': {'USD': []}})['units']['USD'].append(
                    {'start': f'{a}-01-01', 'end': f'{a}-12-31', 'val': round(x * M), 'accn': f'r{depot}', 'form': '10-K', 'filed': f'{depot + 1}-02-15'})
    p, _ = lancer(tmp_path, monkeypatch, {1: d}, [[1, 'AAA Inc', 'AAA', 'NYSE']])
    assert p['AAA']['2025-12-31']['ca_5'] == 0.1


def test_des_comptes_qui_se_vident_ne_remplacent_rien(tmp_path, monkeypatch, capsys):
    v = {'Revenues': 5, 'NetIncomeLoss': 1, 'StockholdersEquity': 3}
    bourse = [[i, f'S{i} Inc', f'S{i}', 'NYSE'] for i in range(1, 11)]
    lancer(tmp_path, monkeypatch, {i: societe(f'S{i}', {2025: v}) for i in range(1, 11)}, bourse)
    avant = (tmp_path / 'comptes-us.json').read_bytes()
    with zipfile.ZipFile(tmp_path / 'cache' / 'companyfacts.zip', 'w') as z:
        for i in range(1, 10):
            z.writestr(f'CIK{i:010d}.json', json.dumps(societe(f'S{i}', {2025: v})))
    with pytest.raises(SystemExit):
        us.main()
    assert (tmp_path / 'comptes-us.json').read_bytes() == avant and '9 sociétés au lieu de 10' in capsys.readouterr().out
    # autant de sociétés, mais le résultat net d'une sur dix en moins
    with zipfile.ZipFile(tmp_path / 'cache' / 'companyfacts.zip', 'w') as z:
        for i in range(1, 11):
            z.writestr(f'CIK{i:010d}.json', json.dumps(societe(f'S{i}', {2025: {**v, 'NetIncomeLoss': None} if i == 1 else v})))
    with pytest.raises(SystemExit):
        us.main()
    assert (tmp_path / 'comptes-us.json').read_bytes() == avant and 'net_m rempli à 90% au lieu de 100%' in capsys.readouterr().out
    with zipfile.ZipFile(tmp_path / 'cache' / 'companyfacts.zip', 'w') as z:
        for i in range(1, 10):
            z.writestr(f'CIK{i:010d}.json', json.dumps(societe(f'S{i}', {2025: v})))
    monkeypatch.setenv('FORCER', '1')
    us.main()
    assert len(json.loads((tmp_path / 'comptes-us.json').read_text())['societes']) == 9


# --- Le téléchargement ----------------------------------------------------------------------------------------------------

class Reponse(io.BytesIO):
    def __init__(self, corps, annonce=None):
        super().__init__(corps)
        self.headers = {'Content-Length': str(annonce if annonce is not None else len(corps))}


def test_une_coupure_ou_une_panne_passagere_se_reessaie(tmp_path, monkeypatch):
    panne = urllib.error.HTTPError('u', 503, 'occupé', {}, None)
    suite = [panne, Reponse(b'moi', annonce=6), http.client.IncompleteRead(b''), ssl.SSLError('coupure'), Reponse(b'entier')]

    def urlopen(req, timeout):
        r = suite.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(us.urllib.request, 'urlopen', urlopen)
    monkeypatch.setattr(us.time, 'sleep', lambda s: None)
    monkeypatch.setattr(us, 'CACHE', str(tmp_path))
    chemin = us.telecharger('https://exemple/x', 'x.zip')
    assert open(chemin, 'rb').read() == b'entier' and suite == [] and os.listdir(tmp_path) == ['x.zip']
    assert us.telecharger('https://exemple/x', 'x.zip') == chemin  # déjà là : aucune demande


def test_un_refus_arrete_le_robot(tmp_path, monkeypatch):
    def urlopen(req, timeout):
        raise urllib.error.HTTPError('u', 403, 'refusé', {}, None)
    monkeypatch.setattr(us.urllib.request, 'urlopen', urlopen)
    monkeypatch.setattr(us, 'CACHE', str(tmp_path))
    with pytest.raises(urllib.error.HTTPError):
        us.telecharger('https://exemple/x', 'x.zip')
    assert os.listdir(tmp_path) == []


def test_deux_clotures_la_meme_annee_chacune_garde_ses_montants():
    """Un changement de date de clôture met deux exercices dans la même année (31 janvier puis 31 décembre 2024) : le premier gardait le flux
    libre du second, et les croissances sur cinq ans se mesuraient jusqu'au second."""
    faits = {}

    def rapport(debut, fin, depot, **postes):
        for e, v in postes.items():
            faits.setdefault(e, {'units': {'USD': []}})['units']['USD'].append(
                {'start': debut, 'end': fin, 'val': v * M, 'accn': fin, 'form': '10-K', 'filed': depot})

    def exercice(debut, fin, depot, ventes, flux):
        rapport(debut, fin, depot, Revenues=ventes, NetIncomeLoss=10, NetCashProvidedByUsedInOperatingActivities=flux,
                PaymentsToAcquirePropertyPlantAndEquipment=10)

    for a in range(2019, 2025):
        exercice(f'{a - 1}-02-01', f'{a}-01-31', f'{a}-03-15', 1000 if a < 2024 else 2000, 110 if a < 2024 else 210)
    exercice('2024-01-01', '2024-12-31', '2025-02-15', 3000, 510)
    exos = us.fa.lire_exercices(us.fa.rapports({'facts': {'us-gaap': faits}}))
    l = {x[0]: dict(zip(us.COLONNES, x)) for x in us.lignes_societe(exos)}
    premier, second = l['2024-01-31'], l['2024-12-31']
    assert (premier['ca_m'], premier['fcf_m'], premier['marge_fcf']) == (2000, 200, 0.1)
    assert (second['ca_m'], second['fcf_m'], second['marge_fcf']) == (3000, 500, round(500 / 3000, 4))
    assert premier['fcf_5'] == round(2 ** (1 / 5) - 1, 4) and second['fcf_5'] == round(5 ** (1 / 5) - 1, 4)
    assert premier['ca_5'] != second['ca_5']
