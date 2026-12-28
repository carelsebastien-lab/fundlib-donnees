"""Le répertoire des ETF et la composition des indices : noms, variantes, lecture des dépôts, garde-fous."""
import json, os, sys, unittest
from datetime import date

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(RACINE, 'etf')]
import construire_etf as ce  # noqa: E402
import construire_indices as ci  # noqa: E402
import relier_titres as rt  # noqa: E402
from lire_fonds import lire_nport, lire_rapport, mois_avant  # noqa: E402
from noms import indice_du_nom, nom_etf, nom_societe  # noqa: E402

NPORT = '''<edgarSubmission><seriesName>iShares MSCI World ETF</seriesName><repPdDate>2026-02-28</repPdDate>
<monthlyTotReturns><monthlyTotReturn rtn1="1.00" rtn2="-2.50" rtn3="0.40" classId="C000108746"/></monthlyTotReturns>
<invstOrSecs>
<invstOrSec><name>NVIDIA CORPORATION</name><title>NVIDIA CORP</title><identifiers><isin value="US67066G1040"/></identifiers><pctVal>60.0</pctVal><assetCat>EC</assetCat><invCountry>US</invCountry></invstOrSec>
<invstOrSec><name>ALPHABET INC.</name><title>ALPHABET CL A</title><identifiers><isin value="US02079K3059"/></identifiers><pctVal>20.0</pctVal><assetCat>EC</assetCat><invCountry>US</invCountry></invstOrSec>
<invstOrSec><name>ALPHABET INC.</name><title>ALPHABET CL C</title><identifiers><isin value="US02079K1079"/></identifiers><pctVal>10.0</pctVal><assetCat>EC</assetCat><invCountry>US</invCountry></invstOrSec>
<invstOrSec><name>AT&amp;T INC.</name><title>AT&amp;T</title><identifiers><isin value="US00206R1023"/></identifiers><pctVal>5.0</pctVal><assetCat>EC</assetCat><invCountry>US</invCountry></invstOrSec>
<invstOrSec><name>BlackRock Cash Funds</name><title>x</title><pctVal>4.0</pctVal><assetCat>STIV</assetCat><invCountry>US</invCountry></invstOrSec>
</invstOrSecs></edgarSubmission>'''


class Noms(unittest.TestCase):
    def test_societes(self):
        for brut, attendu in [('NVIDIA CORPORATION', 'NVIDIA'), ('AMAZON.COM, INC.', 'Amazon.com'), ('ELI LILLY AND COMPANY', 'Eli Lilly'), ('Home Depot, Inc. (The)', 'Home Depot'), ('ALPHABET INC. CLASS A', 'Alphabet'),
                              ('AT&T INC.', 'AT&T'), ('JPMORGAN CHASE & CO.', 'JPMorgan Chase'), ("L'AIR LIQUIDE SOCIETE ANONYME POUR L'ETUDE ET L'EXPLOITATION", "L'Air Liquide"), ('GRUPO MEXICO, S.A.B. DE C.V.', 'Grupo Mexico')]:
            self.assertEqual(nom_societe(brut), attendu)

    def test_un_indice_est_exact_ou_absent(self):
        for nom, reste in [('iShares Core MSCI World UCITS ETF', 'msci world'), ('Amundi PEA Monde MSCI World UCITS ETF', 'msci world'), ('Amundi MSCI World Swap II UCITS ETF', 'msci world'), ('BNP Paribas Easy S&P 500 UCITS ETF', 's&p 500'),
                           ('iShares MSCI World ESG Screened UCITS ETF', 'msci world esg screened'), ('Xtrackers S&P 500 2x Leveraged Daily Swap UCITS ETF', 's&p 500 2x leveraged daily'), ('iShares MSCI World Small Cap UCITS ETF', 'msci world small cap')]:
            self.assertEqual(indice_du_nom(nom), reste)
        self.assertEqual((indice_du_nom('iShares Core DAX UCITS ETF DE'), nom_etf('iShares Core DAX UCITS ETF DE')), ('dax', 'iShares Core DAX'))
        self.assertEqual(ce.symboles([{'bloomberg_primary': 'DAXEX GT Equity', 'bats_name': 'EXS1d', 'currency': 'EUR'}, {'bloomberg_primary': 'DAXEX IM Equity', 'bats_name': 'EXS1m', 'currency': 'EUR'}])[0], ['EXS1.DE', 'EXS1.MI'])
        self.assertEqual(nom_etf('iShare MSCI World Swap PEA UCITS ETF'), 'iShares MSCI World Swap PEA')


class Etf(unittest.TestCase):
    def ligne(self, isin, nom, bbg, devise='EUR', genre='ETF'):
        return {'isin': isin, 'company_name': nom, 'bloomberg_primary': bbg, 'currency': devise, 'asset_class': genre}

    def test_variantes(self):
        v = lambda nom, *autres: ce.variante(nom, autres)
        self.assertEqual(v('Amundi PEA Monde MSCI World UCITS ETF'), 'P')
        self.assertEqual(v('Amundi MSCI World Swap UCITS ETF', 'AM MSCI WORLD SP ETF EUR ACC'), 'SA')
        for couvert in ['ISHARES CORE MSCI WLD GBPH D', 'SS SPDR MSCI WORLD UC-EUR HA', 'UBS ETF S&P 500 H CHF A-ACC', 'X S&P 500 1C EUR', 'BNP EASY S&P 500 EH', 'INVESCO NASDAQ 100 EUR HDG', 'LYXOR S&P 500-D-HEDGED', 'ISHARES CORE MSCI EMU-USD HA', 'AMUNDI NAS-100 EUR HE']:
            self.assertIn('C', v('Un ETF', couvert), couvert)
        for non in ['HSBC MSCI WORLD UCITS ETF', 'SPDR MSCI JP UCITS JPY-UNHG', 'X S&P 500 4C', 'X MSCI WORLD 1C', 'ISHARES CORE MSCI EMU EUR-D', 'VANG S&P500 USDA', 'UBS ETF MSCI WORLD USD A-ACC', 'BNP EASY S&P 500 EUR', 'ISHARES MSCI CHINA A']:
            self.assertNotIn('C', v('Un ETF', non), non)
        self.assertIn('L', v('Amundi MSCI USA Daily (2x) Leveraged UCITS ETF'))
        self.assertEqual(ce.variante('Amundi MSCI World Swap UCITS ETF', [], True), 'PS')

    def test_repertoire(self):
        table = [{'cle': 'monde', 'noms': 'msci world'}]
        l = ce.construire([self.ligne('LU1681043599', 'Amundi MSCI World Swap UCITS ETF', 'CW8 IM Equity'), self.ligne('LU1681043599', 'Amundi MSCI World Swap UCITS ETF', 'CW8 FP Equity'),
                           self.ligne('IE00B4ND3602', 'iShares Physical Gold ETC', 'IGLN LN Equity', 'USD', 'ETC'), self.ligne('LU0000000001', 'Un ETF MSCI World 2x Leveraged', 'XX FP Equity')], {}, table)
        par = {x[0]: x for x in l}
        self.assertEqual(par['LU1681043599'], ['LU1681043599', 'Amundi MSCI World Swap', 'CW8.PA|CW8.MI', 'EUR', 'monde', 'S'])
        self.assertEqual(par['IE00B4ND3602'][3:], ['USD', '', 'M'])
        self.assertEqual(par['LU0000000001'][4], '')

    def test_garde_fous(self):
        self.assertTrue(ce.controler([['A', '', '', '', 'monde', '']] * 3, None))
        avant = {'etf': [[str(i), '', '', '', 'monde', ''] for i in range(2000)]}
        self.assertEqual(ce.controler(avant['etf'], avant), [])
        self.assertTrue(ce.controler([x[:4] + ['', ''] for x in avant['etf']], avant))


    def test_part_tranchee(self):
        l = lambda r: ce.construire([self.ligne('FR0010315770', 'Amundi MSCI World Swap II UCITS ETF', 'WLD FP Equity')], {'FR0010315770': ['AM MSCI W SPII ETF EUR H DIS']}, [{'cle': 'monde', 'noms': 'msci world'}], (), r)[0][5]
        self.assertEqual((l(None), l({'FR0010315770': 'C'})), ('SCD', 'SD'))


class Indices(unittest.TestCase):
    def test_nport(self):
        y = lire_nport(NPORT, 'C000108746')
        self.assertEqual((y['date'], len(y['titres']), y['titres'][3]['nom']), ('2026-02-28', 4, 'AT&T INC.'))
        self.assertEqual(y['rendements'], {(2025, 12): 0.01, (2026, 1): -0.025, (2026, 2): 0.004})
        self.assertIsNone(y['euro'])
        self.assertAlmostEqual(lire_nport(NPORT + '<currencyConditional curCd="EUR" exchangeRt="0.88"/>' * 20)['euro'], 1 / 0.88)  # le taux de Londres, 16 h
        self.assertIsNone(lire_nport('<html>refus</html>'))
        self.assertEqual(mois_avant(2026, 1, 1), (2025, 12))

    def test_rapport(self):
        ctx = lambda i, axe, m: f'<context id="{i}"><entity><segment><xbrldi:explicitMember dimension="oef:ClassAxis">blk:C1Member</xbrldi:explicitMember><xbrldi:explicitMember dimension="{axe}">x:{m}</xbrldi:explicitMember></segment></entity><period><instant>2026-08-31</instant></period></context>'
        x = ('<xbrl xmlns="http://www.xbrl.org/2003/instance" xmlns:xbrldi="http://xbrl.org/2006/xbrldi" xmlns:oef="http://xbrl.sec.gov/oef/2024">' + ctx('a', 'oef:IndustrySectorAxis', 'InformationTechnologySectorMember') + ctx('b', 'oef:IndustrySectorAxis', 'FinancialsSectorMember')
             + ctx('c', 'oef:GeographicRegionAxis', 'US') + '<oef:PctOfTotalInv contextRef="a">0.7</oef:PctOfTotalInv><oef:PctOfTotalInv contextRef="b">0.3</oef:PctOfTotalInv><oef:PctOfTotalInv contextRef="c">1</oef:PctOfTotalInv></xbrl>').encode()
        r = lire_rapport(x, 'C1')
        self.assertEqual((r['date'], r['secteurs'], r['pays']), ('2026-08-31', {'Technologie': 0.7, 'Finance': 0.3}, {'US': 1.0}))
        self.assertIsNone(lire_rapport(x, 'C2'))

    def test_en_euros_et_suite(self):
        dollar = {(2025, 11): 1.10, (2025, 12): 1.10, (2026, 1): 1.21, (2026, 3): 1.0}
        e = ci.en_euros({(2025, 12): 0.01, (2026, 1): 0.10, (2026, 2): 0.5}, dollar)
        self.assertAlmostEqual(e[(2025, 12)], 0.01)
        self.assertAlmostEqual(e[(2026, 1)], 0.0)  # 10 % en dollars, mais le dollar perd 10 % : rien en euros
        self.assertNotIn((2026, 2), e)
        self.assertEqual(ci.suite({(2025, 9): 0.5, (2025, 11): 0.1, (2025, 12): 0.2}), ('2025-11', [0.1, 0.2]))

    def test_composer(self):
        ligne = {'cle': 'monde', 'nom': 'MSCI World', 'fonds': 'iShares MSCI World ETF', 'secteurs': 'titres', 'rendement': '1', 'pays': 'siege'}
        y = {'liste': lire_nport(NPORT, 'C000108746'), 'rendements': {(2026, 1): 0.1}, 'rapport': None}
        f = ci.composer({'monde': y}, [ligne], {'US67066G1040': ('NVDA', ''), 'US02079K3059': ('GOOGL', '')}, {'NVDA': 'Technologie', 'GOOGL': 'Communication'})
        i = f['indices']['monde']
        self.assertEqual(i['nombre'], 3)  # Alphabet a deux catégories d'actions : une seule société
        self.assertEqual(sum(i['lignes'][1::2]), 1000000)  # la trésorerie du fonds n'est pas dans l'indice
        self.assertEqual(f['titres'][0], ['NVIDIA', 'NVDA', 'US'])
        self.assertAlmostEqual(dict(map(tuple, i['secteurs']))['Technologie'], 0.6316)
        self.assertEqual((i['pays'], i['pays_du_siege']), ([['US', 1.0]], 1))
        rapport = {'date': '2026-02-28', 'secteurs': {'Finance': 1}, 'pays': {'US': 0.72, 'JP': 0.18}, 'nombre': 4}
        lire = lambda pays, r=None: ci.composer({'monde': {**y, 'rapport': r}}, [{**ligne, 'pays': pays}], {}, {})['indices']['monde']['pays']
        self.assertEqual(lire('rapport', rapport), [['US', 0.72], ['JP', 0.18], ['Autres', 0.1]])  # le fonds ne publie que ses dix premiers pays
        self.assertEqual(lire('CN'), [['CN', 1.0]])  # Tencent est immatriculée aux îles Caïmans, l'indice est chinois

    def test_garde_fous(self):
        bon = {'indices': {'x': {'date': date.today().isoformat(), 'nombre': 100, 'secteurs': [['Finance', 1]], 'pays': [['US', 1]], 'rendements': [0.1] * 20, 'lignes': [0, 200000, 1, 200000, 2, 200000, 3, 200000, 4, 200000]}}}
        self.assertEqual(ci.controler(bon, bon), [])
        for change in ({'nombre': 60}, {'rendements': [0.1] * 5}, {'rendements': [0.9] * 20}, {'secteurs': [['Finance', 0.5]]}, {'date': '2020-01-01'}, {'lignes': [0, 900000]}):
            self.assertTrue(ci.controler({'indices': {'x': {**bon['indices']['x'], **change}}}, bon), change)
        self.assertTrue(ci.controler({'indices': {}}, bon))

    def test_certificats_et_foncieres(self):
        autre = lambda genre: NPORT.replace('</invstOrSecs>', f'<invstOrSec><name>PDD Holdings Inc.</name><title>PINDUODUO INC</title><identifiers><isin value="US7223041028"/></identifiers><pctVal>2.0</pctVal>'
                                            f'<assetConditional assetCat="OTHER" desc="{genre}"/><invCountry>KY</invCountry></invstOrSec></invstOrSecs>')
        for genre in ('ADR', 'UNITS', 'DEPOSITORY RECEIPT', 'GDR'):
            self.assertEqual(lire_nport(autre(genre))['titres'][-1]['isin'], 'US7223041028', genre)
        for genre in ('currency', 'Right', 'RIGHTS'):
            self.assertEqual(len(lire_nport(autre(genre))['titres']), 4, genre)

    def test_communs(self):
        titres = [['Apple', 'AAPL', 'US'], ['ASML', 'ASML.AS', 'NL'], ['Tcs', 'TCS.NS', 'IN']]
        indices = {'a': {'lignes': [0, 600000, 1, 300000]}, 'b': {'lignes': [1, 900000]}, 'c': {'lignes': [2, 1000000]}}
        entiers = {'a': {'Apple': .6, 'ASML': .3, 'Petite': .1}, 'b': {'ASML': .9, 'Petite': .1}, 'c': {'Tcs': 1.0}}
        # « Petite » est coupée des listes publiées : elle compte quand même, sans être montrée
        self.assertEqual(ci.communs(entiers, titres, indices), {'a|b': [400000, 400000, 1000000, 2, [1]]})

    def test_noms_distincts_en_asie(self):
        n = ci.noms_distincts({'JP3436100006': ('SoftBank', '9984.T', 5), 'JP3732000009': ('SoftBank', '9434.T', 1), 'KR7034730002': ('SK', '034730.KS', 3), 'KR7395400005': ('SK', '395400.KS', 1),
                               'KR7005930003': ('Samsung Electronics', '005930.KS', 9), 'KR7005931001': ('Samsung Electronics', '005935.KS', 2)})
        self.assertEqual(list(n.values()), ['SoftBank', 'SoftBank (9434)', 'SK', 'SK (395400)', 'Samsung Electronics', 'Samsung Electronics'])

    def test_noms_distincts(self):
        n = ci.noms_distincts({'US02079K3059': ('Alphabet', 'GOOGL', 5), 'US02079K1079': ('Alphabet', 'GOOG', 4), 'NL0010273215': ('ASML', 'ASML.AS', 3), 'USN070592100': ('ASML', 'ASML|ASML.AS', 1),
                               'FI0009014377': ('Orion', 'ORNBV.HE', 2), 'US68628V3087': ('Orion', 'ORN', 1), 'LU1092234845': ('Orion', 'OEC', 1), 'SE0012853455': ('EQT', 'EQT.ST', 1), 'US26884L1098': ('EQT', 'EQT', 2)})
        self.assertEqual(sorted(set(n.values())), ['ASML', 'Alphabet', 'EQT', 'EQT (SE)', 'Orion', 'Orion (OEC)', 'Orion (ORN)'])
        self.assertEqual(n['FI0009014377'], 'Orion')

    def test_mois_dans_le_desordre(self):
        """Global X dépose ses trois mois du dernier au premier : la somme de l'année est presque juste, chaque mois est faux."""
        euro = [0.05, -0.16, 0.09, 0.02, 0.07, -0.04, 0.03, -0.09, 0.2, 0.01, -0.03, 0.04]
        faux = [x for k in range(0, 12, 3) for x in euro[k:k + 3][::-1]]
        x = lambda r: {'rendements_depuis': '2020-02', 'rendements': r}
        self.assertGreater(ci.accord(x(euro), x(euro)), 0.99)
        self.assertLess(ci.accord(x(faux), x(euro)), 0.85)
        self.assertGreater(ci.accord({'rendements_depuis': '2020-03', 'rendements': euro[1:]}, x(euro)), 0.99)  # deux suites qui ne partent pas du même mois


class Titres(unittest.TestCase):
    def test_symboles(self):
        self.assertEqual(rt.symbole('KYG017191142', 'US', 'BABAF', {'BABA'}), '')  # marché de gré à gré
        self.assertEqual(rt.symbole('US0846707026', 'US', 'BRK/B', {'BRK.B'}), 'BRK.B')
        self.assertEqual(rt.symbole('JP3633400001', 'JT', '7203', set()), '7203.T')
        r = rt.relier(['NL0010273215', 'US0378331005', 'US0846707026', 'LU1778762911', 'TW0002330008'], {'NL0010273215': ['ASML.AS'], 'US0378331005': ['APC.DE'], 'US0846707026': ['BRYN.DE'], 'LU1778762911': ['1SPOT.MI']}, {('US0846707026', 'US'): 'BRK/B', ('LU1778762911', 'US'): 'SPOT', ('NL0010273215', 'US'): 'ASML', ('US0378331005', 'US'): 'AAPL'}, {'ASML', 'AAPL', 'BRK.B', 'SPOT'}, {'TW0002330008': ['TSM']})
        self.assertEqual(r, {'NL0010273215': 'ASML.AS|ASML', 'US0378331005': 'AAPL|APC.DE', 'US0846707026': 'BRK.B|BRYN.DE', 'LU1778762911': 'SPOT|1SPOT.MI', 'TW0002330008': 'TSM'})

    def test_fichiers_publies(self):
        """Les deux fichiers publiés tiennent ensemble : chaque indice nommé par un ETF a sa composition, et ses grandes sociétés un symbole."""
        lire = lambda n: json.load(open(os.path.join(RACINE, n), encoding='utf-8'))
        e, i = lire('etf-europe.json')['etf'], lire('indices-etf.json')
        self.assertLessEqual({x[4] for x in e if x[4]}, set(i['indices']))
        cw8 = next(x for x in e if x[0] == 'LU1681043599')
        self.assertEqual((cw8[2].split('|')[0], cw8[4], 'P' in cw8[5]), ('CW8.PA', 'monde', True))
        for cle in ('monde', 'sp500', 'nasdaq100', 'zone-euro', 'europe', 'eurostoxx50', 'dax', 'japon'):
            l = i['indices'][cle]['lignes']
            self.assertGreater(sum(p for t, p in zip(l[::2], l[1::2]) if i['titres'][t][1]), 0.98e6, cle)


if __name__ == '__main__':
    unittest.main()
