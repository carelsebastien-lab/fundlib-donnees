import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'edgar'))
import historique_ancien as h  # noqa: E402

TEXTE = """
                              SELECTED FINANCIAL DATA
                                       Year Ended December 31,
                                  2004      2003      2002      2001      2000
                                  (in thousands, except per share data)
Net sales (1)...............   $ 500,000  $400,000  $300,000  $200,000  $100,000
Income from continuing ops..      60,000    50,000    40,000    30,000    20,000
Net income (loss)...........      50,000    40,000   (30,000)   20,000        --
Net income per share........        5.00      4.00     (3.00)     2.00      1.00
"""

PAGE = """<table><tr><td>(in millions)</td><td>2000</td><td>2001</td><td>2002</td></tr>
<tr><td><p>Total
revenues</p></td><td>$</td><td>1,000</td><td>$</td><td>1,100</td><td>$</td><td>1,200</td></tr>
<tr><td>Net loss</td><td></td><td>(10</td><td>)</td><td>(20</td><td>)</td><td>30</td></tr></table>"""


class Essais(unittest.TestCase):
    def test_entete(self):
        self.assertEqual(h.entete('  2004  2003  2002'), [2004, 2003, 2002])
        self.assertEqual(h.entete('Dec. 31, 2000   Dec. 31, 2001   Dec. 31, 2002'), [2000, 2001, 2002])
        self.assertIsNone(h.entete('2004 2003 2004'))
        self.assertIsNone(h.entete('We opened stores in 2002, 2003 and 2004, which added a great deal to our sales across all of the regions we serve today.'))

    def test_texte(self):
        r = {(x[1], x[3]): x[4] for x in h.rangees(TEXTE)}
        self.assertEqual(r['ca', 'net sales'], [500000, 400000, 300000, 200000, 100000])
        self.assertEqual(r['net', 'net income (loss)'], [50000, 40000, -30000, 20000, None])
        self.assertEqual(len(r), 2)  # ni les activités poursuivies, ni le bénéfice par action

    def test_html(self):
        r = {x[1]: x[4] for x in h.rangees(PAGE)}
        self.assertEqual(r['ca'], [1000, 1100, 1200])
        self.assertEqual(r['net'], [-10, -20, 30])

    def test_preuve_et_unite(self):
        rangee = ([2004, 2003, 2002], 'ca', 1, 'net sales', [500000, 400000, 300000])
        met, neufs, communs, k = h.prouver(rangee, {'ca': {2004: 500.2}, 'net': {}}, 2004)
        self.assertEqual((neufs, k), ({2003: 400.0, 2002: 300.0}, 0.001))
        # un seul exercice commun en désaccord suffit à refuser
        self.assertEqual(h.prouver(rangee, {'ca': {2004: 500, 2003: 450}, 'net': {}}, 2004)[0], 'desaccord')
        self.assertIsNone(h.prouver(rangee, {'ca': {2010: 1}, 'net': {}}, 2004))

    def test_exercice_decale(self):
        # un distributeur : clos en janvier 2005, l'exercice « 2004 » est celui de rang 2005 - 15 jours
        rangee = ([2004, 2003], 'ca', 1, 'net sales', [500, 400])
        self.assertEqual(h.prouver(rangee, {'ca': {2005: 500}, 'net': {}}, 2005)[1], {2004: 400})

    def test_deux_lignes_qui_different(self):
        a = ([2004, 2003], 'ca', 1, 'net sales', [500, 400])
        b = ([2004, 2003], 'ca', 2, 'total revenues', [500, 420])
        cases, _, conflits = h.apports([a, b], {'ca': {2004: 500}, 'net': {}}, 2004)
        self.assertEqual((cases, conflits), ({}, 1))

    def test_remonter(self):
        raps = [{'an': 2005, 'accn': 'a', 'depot': '2006-03-01'}, {'an': 2003, 'accn': 'b', 'depot': '2004-03-01'}]
        docs = {'a': [('u', [([2005, 2004, 2003], 'ca', 1, 'sales', [30, 20, 15])], '2005-12-31')],
                'b': [('v', [([2003, 2002, 2001], 'ca', 1, 'sales', [15, 12, 11])], '2003-12-31')]}
        neufs, _ = h.remonter({'ca': {2005: 30, 2004: 20}, 'net': {}}, raps, lambda r: docs[r['accn']])
        self.assertEqual({a: x['v'] for (_, a), x in neufs.items()}, {2003: 15, 2002: 12, 2001: 11})

    def test_dates(self):
        self.assertEqual(h.decaler('2005-12-31', 3), '2002-12-31')
        self.assertEqual(h.decaler('2005-02-28', 1), '2004-02-29')
        self.assertEqual(h.decaler('2005-09-30', 2), '2003-09-30')

    def test_date_de_cloture(self):
        fins = ['2007-12-31', '2008-12-31', '2009-12-31']
        self.assertTrue(h.mois_habituel('2004-12-31', fins))
        self.assertTrue(h.mois_habituel('2005-01-02', fins))
        self.assertFalse(h.mois_habituel('2005-02-22', fins))

    def test_date_de_depot_prise_pour_cloture(self):
        url = 'https://www.sec.gov/Archives/edgar/data/1/000000000107000001/ex_13.htm'
        raps = [{'accn': '0000000001-07-000001', 'fin': '2006-12-31', 'depot': '2007-02-23'},
                {'accn': '0000000001-05-000001', 'fin': '2005-02-22', 'depot': '2005-02-22'}]
        e = {'fin': '2005-02-22', 'ca_m': 5.0, 'net_m': None, 'ca_doc': url, 'ca_libelle': 'sales', 'ca_communs': [2007]}
        r = h.finaliser({'exercices': [e]}, raps, ['2007-12-31'], h.collections.Counter())
        self.assertEqual(r[0]['fin'], '2005-12-31')


if __name__ == '__main__':
    unittest.main()
