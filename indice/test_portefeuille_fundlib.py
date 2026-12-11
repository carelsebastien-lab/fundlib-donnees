"""Tests du moteur du Portefeuille Fundlib (données inventées).    python3 -m unittest indice/test_portefeuille_fundlib.py"""
import os, sys, unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import portefeuille_fundlib as pf

COL = ['fin_exercice', 'roic', 'marge_fcf', 'dette', 'piotroski', 'ca_5', 'pertes_5', 'net_m', 'ebit_m', 'dette_fin_m', 'treso_m', 'pertes_10', 'marge']


def ex(fin, roic, marge=0.1, dette=0.5, pio=6, ca5=0.05, pertes=0, net=100, ebit=150, dfin=200, treso=50, pertes10=0, mop=0.2):
    return [fin, roic, marge, dette, pio, ca5, pertes, net, ebit, dfin, treso, pertes10, mop]


def cinq_ans(fin_annee, roic, **k):
    """Cinq exercices réguliers, le dernier clos le 31/12 de fin_annee (le dernier ROIC est `roic`)."""
    return [ex(f'{a}-12-31', 0.2, **{x: v for x, v in k.items() if x != 'mops'}) for a in range(fin_annee - 4, fin_annee)] + [ex(f'{fin_annee}-12-31', roic, **{x: v for x, v in k.items() if x != 'mops'})]


class Tests(unittest.TestCase):
    def test_dates_de_revision(self):
        self.assertEqual(pf.date_revision(2027, 1), date(2027, 1, 1))  # vendredi
        self.assertEqual(pf.date_revision(2027, 5 - 1), date(2027, 4, 1))
        self.assertEqual(pf.date_revision(2026, 11), date(2026, 11, 2))  # le 1er est un dimanche
        self.assertTrue(pf.est_jour_de_revision(date(2027, 1, 1)))
        self.assertFalse(pf.est_jour_de_revision(date(2027, 2, 1)))

    def test_mesures_et_exclusions(self):
        j = date(2027, 1, 4)
        ok = pf.mesures(cinq_ans(2025, 0.3), COL, j)
        self.assertAlmostEqual(ok['roic'], (0.2 * 4 + 0.3) / 5)  # moyenne sur 5 ans
        self.assertIsNone(pf.mesures(cinq_ans(2025, 0.3, pertes=1), COL, j))  # une perte sur 5 ans
        self.assertIsNone(pf.mesures(cinq_ans(2025, 0.3, pertes10=1), COL, j))  # une perte sur 10 ans
        self.assertIsNone(pf.mesures([ex('2024-12-31', 0.2), ex('2025-12-31', 0.3)], COL, j))  # moins de 5 exercices
        self.assertIsNone(pf.mesures(cinq_ans(2024, 0.3)[:-1] + [ex('2024-06-30', 0.3)], COL, j))  # comptes trop anciens
        self.assertIsNone(pf.mesures(cinq_ans(2025, 0.3, net=-5), COL, j))
        self.assertIsNone(pf.mesures(cinq_ans(2025, 0.02), COL, j))  # une année sous 5 % de rentabilité
        self.assertIsNone(pf.mesures(cinq_ans(2025, 0.3, dette=1.5), COL, j))  # dette au-dessus de 1 fois les fonds propres
        faible = cinq_ans(2025, 0.3)
        faible[-1][-1] = 0.05
        self.assertIsNone(pf.mesures(faible, COL, j))  # marge nette sous 8 %
        sans_dix_ans = cinq_ans(2025, 0.3, pertes10=None)
        self.assertIsNotNone(pf.mesures(sans_dix_ans, COL, j))  # pas 10 ans d'historique (Europe) : 5 ans sans perte suffisent
        # une marge qui va du simple au double : cyclique, écartée
        cyclique = cinq_ans(2025, 0.3)
        for k, m in enumerate([0.05, 0.25, 0.1, 0.3, 0.2]):
            cyclique[k][-1] = m
        self.assertIsNone(pf.mesures(cyclique, COL, j))
        # des comptes clos il y a moins de trois mois ne sont pas encore publiés : on prend les précédents
        m = pf.mesures(cinq_ans(2025, 0.3) + [ex('2026-12-31', 0.9)], COL, j)
        self.assertAlmostEqual(m['roic'], (0.2 * 4 + 0.3) / 5)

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
        societes = {s: pf.mesures(cinq_ans(2025, r), COL, date(2027, 1, 4)) for s, r in [('A', 0.4), ('B', 0.2), ('C', 0.15)]}
        prix = {'A': {'per': 30, 'cap_md': 50}, 'B': {'per': 10, 'cap_md': 5}, 'C': {'per': 12, 'cap_md': 1}}  # C trop petite
        notes = pf.noter(societes, prix)
        self.assertEqual(set(notes), {'A', 'B'})
        self.assertEqual(notes['A']['qualite'] > notes['B']['qualite'], True)
        self.assertEqual(notes['B']['prix'] > notes['A']['prix'], True)


    def test_traces_avantage(self):
        cols = ['fin_exercice', 'roic', 'marge_brute', 'marge', 'marge_fcf']
        i = {c: k for k, c in enumerate(cols)}
        g = lambda e, c: e[i[c]] if c in i else None
        # 2018, 2019 : marge 20 % ; 2020 : 15 % (crise) ; puis 20 %
        ex = [[f'{a}-12-31', 0.2 if a != 2020 else 0.1, 0.6, 0.15 if a == 2020 else 0.2, 0.18] for a in range(2016, 2026)]
        t = pf.traces_avantage(ex, g)
        self.assertAlmostEqual(t['persistance'], 0.9)  # 9 années sur 10 à 15 % ou plus
        self.assertAlmostEqual(t['marge_brute'], 0.6)
        self.assertAlmostEqual(t['regularite_brute'], 0.0)
        self.assertAlmostEqual(t['resistance'], 0.75)  # 15 % contre 20 % avant
        self.assertAlmostEqual(t['conversion'], 0.9)  # 18 % de flux pour 20 % de bénéfice
        court = pf.traces_avantage(ex[-3:], g)  # moins de 5 ans : pas de persistance, pas de 2020
        self.assertIsNone(court['persistance'])
        self.assertIsNone(court['resistance'])


if __name__ == '__main__':
    unittest.main()


class TestSelectionParSecteur(unittest.TestCase):
    def test_poids_decroissants_et_secteurs_sous_30(self):
        from portefeuille_fundlib import choisir_par_secteur, poids_bruts, plafonner, PLAFOND_SECTEUR
        # 40 sociétés ; les 15 premières toutes en « Tech » : la sélection doit en écarter
        ordre = [f'S{k:02d}' for k in range(40)]
        secteurs = {s: ('Tech' if k < 15 else f'Autre{k % 6}') for k, s in enumerate(ordre)}
        choisies, ecartees = choisir_par_secteur(ordre, [], secteurs)
        self.assertEqual(len(choisies), 20)
        self.assertTrue(ecartees and all(secteurs[s] == 'Tech' for s in ecartees))
        w = plafonner(dict(zip(choisies, poids_bruts(20))), {s: secteurs[s] for s in choisies})
        poids = [w[s] for s in choisies]
        self.assertEqual(poids, sorted(poids, reverse=True))
        tech = sum(w[s] for s in choisies if secteurs[s] == 'Tech')
        self.assertLessEqual(tech, PLAFOND_SECTEUR + 1e-9)
        self.assertEqual(choisies[0], 'S00')
