"""Tests du moteur du Portefeuille Fundlib (données inventées).    python3 -m unittest indice/test_portefeuille_fundlib.py"""
import os, sys, unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import portefeuille_fundlib as pf

COL = ['fin_exercice', 'roic', 'marge_fcf', 'dette', 'piotroski', 'ca_5', 'pertes_5', 'net_m', 'ebit_m', 'dette_fin_m', 'treso_m']


def ex(fin, roic, marge=0.1, dette=0.5, pio=6, ca5=0.05, pertes=0, net=100, ebit=150, dfin=200, treso=50):
    return [fin, roic, marge, dette, pio, ca5, pertes, net, ebit, dfin, treso]


class Tests(unittest.TestCase):
    def test_dates_de_revision(self):
        self.assertEqual(pf.date_revision(2027, 1), date(2027, 1, 1))  # vendredi
        self.assertEqual(pf.date_revision(2027, 5 - 1), date(2027, 4, 1))
        self.assertEqual(pf.date_revision(2026, 11), date(2026, 11, 2))  # le 1er est un dimanche
        self.assertTrue(pf.est_jour_de_revision(date(2027, 1, 1)))
        self.assertFalse(pf.est_jour_de_revision(date(2027, 2, 1)))

    def test_mesures_et_exclusions(self):
        j = date(2027, 1, 4)
        ok = pf.mesures([ex('2024-12-31', 0.2), ex('2025-12-31', 0.3)], COL, j)
        self.assertAlmostEqual(ok['roic'], 0.25)
        self.assertIsNone(pf.mesures([ex('2025-12-31', 0.3, pertes=1)], COL, j))  # une perte sur 5 ans
        self.assertIsNone(pf.mesures([ex('2024-06-30', 0.3)], COL, j))  # comptes trop anciens
        self.assertIsNone(pf.mesures([ex('2025-12-31', 0.3, net=-5)], COL, j))
        # des comptes clos il y a moins de trois mois ne sont pas encore publiés : on prend les précédents
        m = pf.mesures([ex('2025-12-31', 0.3), ex('2026-12-31', 0.9)], COL, j)
        self.assertAlmostEqual(m['roic'], 0.3)

    def test_rendement(self):
        m = {'net_m': 100, 'ebit_m': 150, 'dette_fin_m': 200, 'treso_m': 50}
        self.assertAlmostEqual(pf.rendement(m, 15), 150 / (1500 + 150))
        self.assertAlmostEqual(pf.rendement({**m, 'dette_fin_m': None}, 20), 0.05)

    def test_choix_avec_marge(self):
        ordre = [f'S{k:02d}' for k in range(1, 41)]
        self.assertEqual(pf.choisir(ordre, []), ordre[:20])
        # S22 et S25 étaient dedans : elles restent ; S30 sort ; deux nouvelles places pour S01…S15 d'abord
        avant = ordre[:18] + ['S22', 'S25', 'S30'][:2]
        apres = pf.choisir(ordre, avant + ['S30'])
        self.assertIn('S22', apres)
        self.assertIn('S25', apres)
        self.assertNotIn('S30', apres)
        self.assertEqual(len(apres), 20)
        # une nouvelle classée 18ᵉ n'entre pas tant que des gardées occupent les places
        avant2 = ordre[:17] + ['S21', 'S23', 'S24']
        apres2 = pf.choisir(ordre, avant2)
        self.assertNotIn('S18', apres2)
        self.assertEqual(sorted(apres2), sorted(avant2))

    def test_poids_et_plafonds(self):
        b = pf.poids_bruts(20)
        self.assertAlmostEqual(sum(b), 1)
        self.assertAlmostEqual(b[0] / b[-1], 29 / 10)
        # 8 sociétés du même secteur en tête : le secteur est ramené à 30 %
        noms = [f'S{k:02d}' for k in range(20)]
        secteurs = {s: ('Technologie' if k < 8 else f'Autre{k % 4}') for k, s in enumerate(noms)}
        w = pf.plafonner(dict(zip(noms, b)), secteurs)
        self.assertAlmostEqual(sum(w.values()), 1)
        self.assertLessEqual(sum(x for s, x in w.items() if secteurs[s] == 'Technologie'), 0.30 + 1e-9)
        self.assertTrue(all(x <= 0.10 + 1e-9 for x in w.values()))
        # l'ordre des poids suit encore le classement dans un même secteur
        self.assertGreater(w['S00'], w['S07'])

    def test_note_qualite_et_prix(self):
        societes = {s: pf.mesures([ex('2025-12-31', r)], COL, date(2027, 1, 4)) for s, r in [('A', 0.4), ('B', 0.2), ('C', 0.1)]}
        prix = {'A': {'per': 30, 'cap_md': 50}, 'B': {'per': 10, 'cap_md': 5}, 'C': {'per': 12, 'cap_md': 1}}  # C trop petite
        notes = pf.noter(societes, prix)
        self.assertEqual(set(notes), {'A', 'B'})
        self.assertEqual(notes['A']['qualite'] > notes['B']['qualite'], True)
        self.assertEqual(notes['B']['prix'] > notes['A']['prix'], True)


if __name__ == '__main__':
    unittest.main()
