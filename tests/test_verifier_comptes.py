"""Le contrôle de toutes les sociétés publiées (28/12/2026)."""
import os, sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ICI, '..', 'outils'))
import verifier_comptes as v  # noqa: E402

COLONNES = ['fin_exercice', 'ca_m', 'cp_m', 'dettes_m', 'dette_fin_m', 'net_m']


def fichier(**societes):
    return {'colonnes': COLONNES, 'societes': {s: {'nom': n, 'exercices': ex} for s, (n, ex) in societes.items()}}


def test_echelle_dette_jumelles():
    f = fichier(MOURY=('Moury', [['2023', 0.194, 0.105, 0.085, None, 0.02], ['2024', 186.3, 124.7, 82.4, 2, 24.4]]),
                PHARMA=('Une vente après des années de recherche', [['2023', 0.03, 500, 60, 0, -100], ['2024', 85, 505, 61, 0, -90]]),
                DETTE=('Dette', [['2024', 10, 5, 3, 30, 1]]), A=('Alpha', [['2024', 7, 8, 9, 1, 2]]), B=('Bêta', [['2024', 7, 8, 9, 1, 2]]), C=('Alpha', [['2024', 7, 8, 9, 1, 2]]))
    r = v.chercher([f, fichier(NY=('Alpha à New York', [['2024', 7, 8, 9, 1, 2]]))])
    assert {s: [x[0] for x in l] for s, l in r.items()} == {'MOURY': ['echelle'], 'DETTE': ['dette'], 'B': ['jumelles']}


def test_la_date_reste_et_le_juge_efface():
    trouvees = {'X': [('dette', '2024', 'a')], 'Y': [('dette', '2023', 'b')], 'Z': [('echelle', '2022', 'c')]}
    avant = [{'symbole': 'X', 'regle': 'dette', 'exercice': '2024', 'detail': 'vieux', 'vu_le': '2026-12-01'}, {'symbole': 'PARTI', 'regle': 'dette', 'exercice': '2020', 'detail': '', 'vu_le': '2026-11-01'}]
    p = v.tenir(trouvees, avant, {('Z', 'echelle', '*')}, '2026-12-10')
    assert [(x['symbole'], x['vu_le'], x['detail']) for x in p] == [('X', '2026-12-01', 'a'), ('Y', '2026-12-10', 'b')]
    assert [x['symbole'] for x in v.en_retard(p, '2026-12-10')] == ['X'] and v.en_retard(p, '2026-12-08') == []


def test_comptes_publies():
    """Les règles tournent sur les vrais fichiers, et les jugements visent des règles qui existent."""
    assert all(r in v.REGLES for _, r, _ in v.lire_jugees())


def test_face_au_marche():
    liste = lambda px, adt: 'x\nisin,currency,asset_class,reference_price,reference_adt_eur\n' + '\n'.join(f'{i},{m},{c},{p},{a}' for i, m, c, p, a in
                                                                                                          [('A', 'EUR', 'EQTY', px, adt), ('B', 'GBX', 'EQTY', 1000, 1e6), ('C', 'EUR', 'ETF', 5, 1e6), ('D', 'EUR', 'EQTY', 5, 25000), ('E', 'EUR', 'EQTY', 0, 1e6)])
    m = v.lire_marche([liste(10, 1e6), liste(11, 2e6)])
    assert m == {'A': (11.0, 2e6), 'B': (11.5, 1e6)}
    f = lambda **x: v.face_au_marche({'cp_m': 500, 'dettes_m': 500, 'actions_m': 100, **x}, 'EUR', 11.0, 2e6)
    assert f() is None and f(actions_m=None) is None and f(cp_m=None, dettes_m=None) is None
    assert 'actions' in f(actions_m=0.1) and 'bilan' in f(cp_m=0.5, dettes_m=0.5) and 'bilan' in f(cp_m=5e5) and 'capitaux' in f(cp_m=5) and 'capitaux' in f(actions_m=1.6, cp_m=600)
    assert v.face_au_marche({'cp_m': 1}, 'INCONNUE', 1, 1) is None


def test_tout_multiplie_ensemble():
    col = lambda *l: [dict(zip(('fin_exercice', 'ca_m', 'cp_m', 'dettes_m'), x)) for x in l]
    assert [x[1] for x in v.anomalies(col(('2021', 6719, 4567, 3093), ('2022', 88436, 58894, 50531), ('2024', 9529, 7216, 4110)))] == ['2022', '2024']  # New Wave
    assert [x[1] for x in v.anomalies(col(('2023', 12837, 6408, 11951), ('2024', 145546, 88314, 96970)))] == ['2024']  # Essity, de l'euro à la couronne
    assert v.anomalies(col(('2023', 10, 10, 10), ('2024', 45, 12, 60))) == [] and v.anomalies(col(('2023', 10, 10, 10), ('2024', 30, 31, 32))) == []


def test_liste_de_cboe_vide_ou_coupee():
    import pytest
    for textes in (['', ''], ['<html>erreur</html>', ''], ['x'], ['x\nisin,currency\nA,EUR']):
        with pytest.raises(OSError):
            v.marche_ou_rien(textes)
    entete = 'x\nisin,currency,asset_class,reference_price,reference_adt_eur\n'
    assert len(v.marche_ou_rien([entete + '\n'.join(f'I{i},EUR,EQTY,10,1000' for i in range(2000))])) == 2000
