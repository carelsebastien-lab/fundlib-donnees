"""Les scissions : lecture du rapport, preuve par le cours, et correction du passé. Sans réseau."""
import os
import sys
import unittest
from array import array
from datetime import date

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ICI, '..', 'edgar'))
sys.path.insert(0, os.path.join(ICI, '..'))
import historique_cours as hc  # noqa: E402
import scissions as sc  # noqa: E402

J = hc.n('2017-01-03')


def serie(*cours):
    return [(J + i, c) for i, c in enumerate(cours)]


class Rapport(unittest.TestCase):
    def lire(self, texte, nom):
        return sc.le_rapport(sc.rapports_lus(texte, nom))[0]

    def test_une_pour_une(self):
        self.assertEqual(1, self.lire('Each Altria shareholder will receive one share of PMI common stock for every share of Altria common stock.', 'Philip Morris'))

    def test_une_pour_trois_avec_parentheses(self):
        self.assertAlmostEqual(1 / 3, self.lire('receive one (1) share of GE HealthCare common stock for every three (3) shares of GE common stock held', 'GE Healthcare'), places=5)

    def test_ordre_inverse(self):
        self.assertEqual(.5, self.lire('For every two shares of ConocoPhillips common stock you hold, you will receive one share of Phillips 66 common stock.', 'Phillips 66'))

    def test_les_actions_de_preference_ne_comptent_pas(self):
        self.assertIsNone(sc.le_rapport(sc.rapports_lus('eight shares of Common Stock for every one share of Preferred Stock', 'X')))


class Ajuster(unittest.TestCase):
    def test_les_cours_d_avant_sont_multiplies(self):
        a, faites, arret = hc.ajuster(serie(100, 101, 31, 32), [], scissions=[(J + 2, 0.3)])
        self.assertIsNone(arret)
        self.assertEqual([(J + 2, 0.3, 'scission')], faites)
        self.assertEqual([30.0, 30.3, 31, 32], [round(c, 2) for _, c in a])

    def test_sans_la_scission_la_serie_s_arrete(self):
        self.assertTrue(hc.ajuster(serie(100, 101, 31, 32), [])[2])

    def test_meme_jour_qu_un_regroupement(self):
        # 1 pour 3 et 30 % de la valeur donnée : 30 devient 30 × 3 × 0,7 = 63
        rapports = [{'depot': d, 'faits': {('WeightedAverageNumberOfDilutedSharesOutstanding', '2015-01-01', '2015-12-31'): v}}
                    for d, v in (('2016-11-01', 900e6), ('2017-02-01', 300e6))]
        a, faites, arret = hc.ajuster(serie(30, 30, 63, 64), rapports, changements=[J + 2], scissions=[(J + 2, 0.7)])
        self.assertIsNone(arret)
        for attendu, (_, c) in zip([63, 63, 63, 64], a):  # le rapport des rapports est arrondi à 0,333
            self.assertAlmostEqual(attendu, c, delta=.1)
        self.assertEqual({'scission', 'rapports'}, {p for _, _, p in faites})


class Chaine(unittest.TestCase):
    def test_un_nouveau_numero_le_jour_d_une_scission(self):
        titres = {'A': hc.titre(array('H', [J - 300, J - 2, J - 1]), array('f', [42, 42, 42]), [(J - 300, 'KFT', 'KRAFT FOODS INC CL-A')]),
                  'B': hc.titre(array('H', [J + 2, J + 3, J + 4]), array('f', [28, 28, 28]), [(J + 2, 'MDLZ', 'MONDELEZ INTL INC')])}
        index, fins = hc.par_symbole(titres), {J - 1: ['A'], J + 4: ['B']}
        noms = ['Mondelez International, Inc.', 'KRAFT FOODS INC']
        self.assertEqual(['B'], [c for c, _, _ in hc.chaine('MDLZ', noms, titres, index, fins)])
        self.assertEqual(['B', 'A'], [c for c, _, _ in hc.chaine('MDLZ', noms, titres, index, fins, [(J, 0.66)])])


class Garder(unittest.TestCase):
    def test_une_scission_prouvee_ne_disparait_pas(self):
        a, b = {'date': '2013-01-02', 'nouvelle': 'ABBV', 'facteur': .477}, {'date': '2024-04-03', 'nouvelle': 'GEV', 'facteur': .809}
        self.assertEqual({'ABT': [a], 'GE': [b]}, sc.garder({'ABT': [a]}, {'GE': [b]}))

    def test_la_nouvelle_lecture_remplace_l_ancienne(self):
        a, b = {'date': '2013-01-02', 'nouvelle': 'ABBV', 'facteur': .477}, {'date': '2013-01-02', 'nouvelle': 'ABBV', 'facteur': .478}
        self.assertEqual({'ABT': [b]}, sc.garder({'ABT': [a]}, {'ABT': [b]}))


class Fichier(unittest.TestCase):
    """Les cas connus, dans le fichier livré."""

    def test_cas_connus(self):
        d = sc.par_societe()
        for s, jour, facteur in (('MO', '2008-04-02', .30), ('ABT', '2013-01-02', .48), ('GE', '2023-01-04', .78), ('GE', '2024-04-03', .81),
                                 ('T', '2022-04-11', .77), ('MMM', '2024-04-08', .85), ('HLT', '2017-01-04', .70), ('COP', '2012-05-01', .78)):
            trouve = [f for j, f in d[s] if abs(j - hc.n(jour)) <= 3]
            self.assertTrue(trouve, f'{s} {jour}')
            self.assertAlmostEqual(facteur, trouve[0], delta=.03, msg=s)

    def test_une_seule_ligne_par_jour(self):
        for s, l in sc.par_societe().items():
            self.assertEqual(len(l), len({j for j, _ in l}), s)


if __name__ == '__main__':
    unittest.main()
