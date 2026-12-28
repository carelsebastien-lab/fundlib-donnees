"""Le répertoire des actions européennes : la forme des deux listes officielles, et ce que le robot en fait (28/12/2026)."""
import io, os, sys
from datetime import date

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(ICI, '..', 'esef'), os.path.join(ICI, '..')]
import construire_comptes_europe as eu  # noqa: E402
import repertoire as r  # noqa: E402

CBOE = '''"Symbols Traded","2026-12-28"
company_name,isin,currency,mic,bloomberg_primary,asset_class,reference_adt_eur
AddLife AB,SE0014401378,SEK,XSTO,ALIFB SS Equity,EQTY,5000000
Atlas Copco AB,SE0017486889,SEK,XSTO,ATCOA SS Equity,EQTY,90000000
Atlas Copco AB,SE0017486897,SEK,XSTO,ATCOB SS Equity,EQTY,20000000
Telia Co AB,SE0000667925,SEK,XSTO,TELIA SS Equity,EQTY,9
BT Group PLC,GB0030913577,GBX,XLON,BT/A LN Equity,EQTY,9
iShares Core MSCI World,IE00B4L5Y983,EUR,XAMS,IWDA NA Equity,ETF,9
Ailleurs,FR0000120073,EUR,XXXX,AI FP Equity,EQTY,9
Nacon SA,FR0013482791,EUR,XPAR,NACON FP Equity,EQTY,abc
'''
GLEIF = 'LEI,ISIN\n"5493005T3M7CD7XWE013","SE0014401378"\n213800T8PC8Q4FYJZR07,SE0017486889\n213800T8PC8Q4FYJZR07,SE0017486897\n969500A4R8HLXMZQDT80,FR0013482791\npas-un-lei,GB0030913577\n'


def lignes():
    t = r.symboles(r.lignes_cboe(CBOE))
    return t, r.table(t, r.lei_par_isin(io.StringIO(GLEIF), set(t)))


def test_table():
    t, x = lignes()
    assert {i: s[0] for i, s in t.items()} == {'SE0014401378': 'ALIF-B.ST', 'SE0017486889': 'ATCO-A.ST', 'SE0017486897': 'ATCO-B.ST', 'SE0000667925': 'TELIA.ST', 'GB0030913577': 'BT-A.L',
                                                'FR0013482791': 'NACON.PA'}
    assert [(l[0], l[2][:6], l[-1]) for l in x] == [('ALIF-B.ST', '549300', '1'), ('ATCO-A.ST', '213800', '1'), ('ATCO-B.ST', '213800', '0'), ('NACON.PA', '969500', '1')]


def rapports(pays, fin='2026-03-31', nom='X'):
    return {'nom': nom, 'pays': set(pays), 'rapports': [{'fin': fin}]}


TABLE = {s: {'symbole': s, 'isin': i, 'lei': l, 'nom': n, 'devise': 'EUR', 'principale': p} for s, i, l, n, p in [
    ('NESN.SW', 'CH0038863350', 'NESTLE-SA', 'Nestle SA', '1'), ('SKF-B.ST', 'SE0000108227', 'SKF-AB', 'SKF AB', '1'), ('NACON.PA', 'FR0013482791', 'NACON-SA', 'Nacon SA', '1'),
    ('ACAD.ST', 'SE0007897079', 'ACADEMEDIA', 'AcadeMedia AB', '1'), ('ACAD-A.ST', 'SE0007897080', 'ACADEMEDIA', 'AcadeMedia AB', '0'), ('VIEUX.PA', 'FR0000000001', 'VIEUX', 'Vieux SA', '1'),
    ('AAL.MI', 'US02376R1023', 'AMERICAN', 'American Airlines', '1')]}


def test_relier_par_isin(monkeypatch):
    monkeypatch.setattr(eu, 'wikidata_tickers', lambda: {})
    juge = eu.liens_juges()['SKF-B.ST']
    lei = {'FILIALE': rapports(['LU'], nom='Nestle Holdings, Inc.'), juge: rapports(['SE'], nom='SKF Group')}
    base = [('NESN.SW', 'Nestlé', 'Switzerland'), ('SKF-B.ST', 'SKF', 'Sweden')]
    assert eu.relier(base, lei)['NESN.SW'] == 'FILIALE'  # sans la table : le nom mène à la filiale américaine
    assert eu.relier(base, lei, TABLE) == {'SKF-B.ST': juge}
    assert eu.relier(base, {**lei, 'NESTLE-SA': rapports(['LU'])}, TABLE)['NESN.SW'] == 'NESTLE-SA'


def test_societes_ajoutees(monkeypatch):
    monkeypatch.setattr(eu, 'WIKIDATA_PAR_LEI', {'BIGBEN': [('NACON', 'FR', 'Bigben Interactive')]})
    lei = {'BIGBEN': rapports(['FR']), 'NACON-SA': rapports(['FR']), 'ACADEMEDIA': rapports(['SE']), 'VIEUX': rapports(['FR'], '2021-12-31'), 'AMERICAN': rapports(['FR'])}
    assert eu.societes_ajoutees(lei, {}, set())['NACON.PA']['lei'] == 'BIGBEN'  # Wikidata donne à la maison mère le symbole de sa filiale
    a = eu.societes_ajoutees(lei, {}, set(), TABLE, date(2026, 12, 28))
    assert {s: x['lei'] for s, x in a.items()} == {'NACON.PA': 'NACON-SA', 'ACAD.ST': 'ACADEMEDIA'}
    assert a['ACAD.ST'] == {'nom': 'AcadeMedia AB', 'lei': 'ACADEMEDIA', 'code': 'STO:ACAD', 'devise': 'SEK', 'pea': True, 'pays': 'SE'}
    assert 'ACAD.ST' not in eu.societes_ajoutees(lei, {'ACAD-B.ST': 'ACADEMEDIA'}, {'ACAD-B.ST'}, TABLE, date(2026, 12, 28))


def test_table_livree():
    t = r.lire_table()
    assert len(t) > r.MINIMUM and t['NESN.SW']['isin'] == 'CH0038863350' and t['NACON.PA']['nom'] == 'Nacon SA'
    assert all(set(x) == set(r.COLONNES) and s.rsplit('.', 1)[1] in eu.PAYS_SUFFIXE for s, x in t.items())
    assert not [s for s in eu.liens_juges() if s not in t]


def test_bourse_d_origine():
    """Un même titre a une ligne par bourse : celle de son pays l'emporte, dans n'importe quel ordre de lecture (BBVA était cotée à Londres, ABB à Stockholm)."""
    l = [('Bbva', 'ES0113211835', 'XMAD', 'BBVA SQ'), ('Bbva', 'ES0113211835', 'XLON', 'BVA LN'), ('ABB', 'CH0012221716', 'MTAA', '1ABB IM'), ('ABB', 'CH0012221716', 'XSWX', 'ABBN SE'),
         ('ABB', 'CH0012221716', 'XSTO', 'ABB SS'), ('Airbus', 'NL0000235190', 'XETR', 'AIR GY'), ('Airbus', 'NL0000235190', 'XPAR', 'AIR FP'), ('Nokia', 'FI0009000681', 'XSTO', 'NOKIASEK SS'),
         ('Nvidia', 'US67066G1040', 'MTAA', '1NVDA IM'), ('Nvidia', 'US67066G1040', 'XETR', 'NVD GY')]
    d = [{'company_name': n, 'isin': i, 'mic': m, 'bloomberg_primary': f'{b} Equity', 'currency': 'EUR', 'reference_adt_eur': '1'} for n, i, m, b in l]
    attendu = {'ES0113211835': 'BBVA.MC', 'CH0012221716': 'ABBN.SW', 'NL0000235190': 'AIR.PA', 'FI0009000681': 'NOKIASEK.ST', 'US67066G1040': 'NVD.DE'}
    d += [{'company_name': 'Kerry', 'isin': 'IE0004906560', 'mic': m, 'bloomberg_primary': f'KYGA {b} Equity', 'bats_name': c, 'currency': 'EUR', 'reference_adt_eur': '1'} for m, b, c in [('XDUB', 'ID', 'KRZi'), ('XLON', 'LN', 'KYGAl')]]
    d += [{'company_name': 'Genmab', 'isin': 'DK0010272202', 'mic': 'XCSE', 'bloomberg_primary': 'GMAB DC Equity', 'currency': 'DKK', 'reference_adt_eur': '1'}]
    attendu |= {'IE0004906560': 'KRZ.IR', 'DK0010272202': 'GMAB.CO'}
    for x in (d, d[::-1]):
        assert {i: s[0] for i, s in r.symboles(x).items()} == attendu
