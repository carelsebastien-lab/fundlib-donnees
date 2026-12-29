import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'esef'))
import historique_france as h  # noqa: E402


def page(entete, lignes, unite='(en millions d’euros)'):
    return '\n'.join([unite + ' ' * (60 - len(unite)) + entete] + [a.ljust(60) + b for a, b in lignes])


def lectures(texte, ex=2012, cloture=12):
    return {(l['quoi'], l['annee']): l['v'] for l in h.lire_texte(texte, cloture, ex)}


class Lecture(unittest.TestCase):
    def test_deux_colonnes_et_milliers(self):
        t = page('2012        2011', [('Chiffre d’affaires', '1 234,5     1 100,0'), ('Résultat net part du groupe', '(12,0)        30,5')])
        self.assertEqual(lectures(t), {('ca', 2012): 1234.5, ('ca', 2011): 1100.0, ('net', 2012): -12.0, ('net', 2011): 30.5})

    def test_en_milliers_et_trois_colonnes(self):
        t = page('2012        2011        2010', [('Produit net bancaire', '5 000       4 000       3 000')], '(en milliers d’euros)')
        self.assertEqual(lectures(t), {('ca', 2012): 5.0, ('ca', 2011): 4.0, ('ca', 2010): 3.0})

    def test_exercice_decale(self):
        t = page('2012/13     2011/12', [('Chiffre d’affaires', '    900         800')])
        self.assertEqual(lectures(t, 2013, 3), {('ca', 2013): 900, ('ca', 2012): 800})

    def test_part_du_groupe_sous_le_resultat_net(self):
        t = page('2012        2011', [('Résultat net', '    100          90'), ('dont part du groupe', '     95          85')])
        self.assertEqual(lectures(t)[('net', 2012)], 95)

    def test_le_resultat_global_n_est_pas_le_resultat_net(self):
        t = page('2012        2011', [('Résultat net', '    100          90'), ('Résultat global', '    300         200'),
                                      ('dont part du groupe', '    295         195')])
        self.assertNotIn(('net', 2012), lectures(t))

    def test_tables_a_ecarter(self):
        for entete, unite in (('2012        2011', 'Compte de résultat ajusté (M€)'), ('2012        2011', 'Premier semestre, M€'),
                              ('2012        2012', 'M€'), ('2011        2010', 'M€')):
            self.assertEqual(lectures(page(entete, [('Chiffre d’affaires', '    900         800')], unite)), {}, unite + entete)

    def test_sans_unite_rien(self):
        self.assertEqual(lectures(page('2012        2011', [('Chiffre d’affaires', '    900         800')], 'Chiffres clés')), {})


def doc(ex, valeurs, retraite=False, lignes=1):
    return {'ex': ex, 'date': f'{ex + 1}-03-01', 'url': f'u{ex}', 'lectures': [
        {'annee': a, 'quoi': 'ca', 'v': v, 'devise': 'EUR', 'retraite': retraite and a == ex - 1} for a, v in valeurs.items() for _ in range(lignes)]}


class Confirmation(unittest.TestCase):
    def test_deux_communiques_d_accord(self):
        ok, vides = h.confirmer_serie([doc(2012, {2012: 100.4, 2011: 90}), doc(2013, {2013: 110, 2012: 100})], 'ca')
        self.assertEqual(ok[2012]['v'], 100.4)
        self.assertNotIn(2013, ok)
        self.assertNotIn(2011, ok)
        self.assertIn(2013, vides)

    def test_desaccord_vide(self):
        ok, vides = h.confirmer_serie([doc(2012, {2012: 100}), doc(2013, {2012: 80})], 'ca')
        self.assertEqual(ok, {})
        self.assertIn(2012, vides)

    def test_retraitement_sur(self):
        ok, _ = h.confirmer_serie([doc(2012, {2012: 100}, lignes=2), doc(2013, {2012: 80}, retraite=True, lignes=2)], 'ca')
        self.assertEqual((ok[2012]['v'], ok[2012]['retraite']), (100, 80))

    def test_chiffre_d_affaires_et_produits_differents(self):
        l = {'devise': 'EUR', 'v': 4, 'vrai_ca': True, 'pao': False}
        autre = {'devise': 'EUR', 'v': 8, 'vrai_ca': False, 'pao': True}
        self.assertIsNone(h.valeur_du_document([l, l, autre]))


class Calendrier(unittest.TestCase):
    def test_exercice_d_un_communique(self):
        self.assertEqual(h.exercice_de_publication('2013-02-10', 12), (2012, 2))
        self.assertEqual(h.exercice_de_publication('2013-05-20', 3), (2013, 2))
        self.assertIsNone(h.exercice_de_publication('2013-09-01', 12))
        self.assertEqual(h.date_de_fin(2012, 12), '2012-12-31')
        self.assertEqual(h.date_de_fin(2013, 3), '2013-03-31')


if __name__ == '__main__':
    unittest.main()
