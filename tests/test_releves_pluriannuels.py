import json
import os
import sys

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [RACINE, os.path.join(RACINE, 'esef'), os.path.join(RACINE, 'historique')]
import comptes_pluriannuels as pluri  # noqa: E402
import relever  # noqa: E402
import verifier_releves as v  # noqa: E402

PAGE = """Consolidated income statement
                                        Note        2025        2024
Sales 2, 3                                        61,516      60,495
Financial liabilities                      36       – 520         310
"""
DIVISIONS = """                                  Pharma       Corporate        Group
Sales                             47,669              –       61,516
"""


def case(libelle, texte, rang, annees=(2025, 2024), **plus):
    return dict({'libelle': libelle, 'texte': texte, 'rang': rang, 'annees': list(annees)}, **plus)


def test_valeur():
    assert v.valeur('1,234') == 1234 and v.valeur('(1,234)') == -1234 and v.valeur('– 9,952') == -9952 and v.valeur('-391') == -391
    assert v.valeur('−') is None and v.valeur('27.69') == 27.69


def test_le_nombre_doit_etre_sous_son_annee():
    assert v.colonne_texte(PAGE, case('Sales', '61,516', 0), [2025, 2024])
    assert not v.colonne_texte(PAGE, case('Sales', '61,516', 1), [2025, 2024])
    assert not v.colonne_texte(PAGE, case('Sales', '61,515', 0), [2025, 2024])
    assert not v.colonne_texte(PAGE, case('Revenue', '61,516', 0), [2025, 2024])
    assert v.colonne_texte(PAGE, case('Financial liabilities', '– 520', 0), [2025, 2024])


def test_un_tiret_de_colonne_n_est_pas_un_signe():
    assert relever.nombres_apres(DIVISIONS, 'Sales', 3) == ['47,669', '–', '61,516']
    assert relever.nombres_apres(PAGE, 'Sales', 2) == ['61,516', '60,495']
    assert relever.nombres_apres(PAGE, 'Liabilities', 2) is None


def test_releves_publies_coherents():
    """Les relevés du dépôt : aucune case sans texte, les écarts dans un même document interdits, un bilan possible."""
    with open(v.RELEVES, encoding='utf-8') as f:
        societes = json.load(f)['societes']
    for s, x in societes.items():
        assert not v.preuve_2(x)[1], s
        assert all('saut' in a[1] and 'expliqué' in a[1] for a in v.preuve_3(x)), (s, v.preuve_3(x))
        assert all(v.valeur(c['texte']) is not None for e in x['exercices'].values() for c in e.values()), s


def test_croissance_dans_un_meme_document():
    c = lambda doc, texte: {'doc': doc, 'texte': texte}
    societe = {'loyers': 'compris', 'devise': 'EUR', 'controles': [dict(c('neuf', '200'), fin='2023-12-31', cle='ca')],
               'exercices': {'2023-12-31': {'ca': c('vieux', '300'), 'net': c('vieux', '1')}, '2024-12-31': {'ca': c('neuf', '220'), 'net': c('neuf', '2')}}}
    fin, g = pluri.exercices(societe)[1]
    assert fin == '2024-12-31' and g['N']['ca'] == 220e6 and g['N-1']['ca'] == 200e6
    societe['controles'] = []
    assert 'ca' not in pluri.exercices(societe)[1][1]['N-1']


def test_le_robot_europeen_garde_ces_societes():
    with open(os.path.join(RACINE, 'comptes-europe.json'), encoding='utf-8') as f:
        publie = json.load(f)
    with open(v.RELEVES, encoding='utf-8') as f:
        releves = json.load(f)['societes']
    for s in releves:
        x = publie['societes'][s]
        assert x['source'] == 'site' and len(x['exercices']) <= 6
    sortie, manques = {}, {s: {'nom': s, 'raison': 'non_relie'} for s in releves}
    pluri.europe.garder_les_sites(sortie, manques, {s: publie['societes'][s] for s in releves}, publie['colonnes'], publie['colonnes'])
    assert set(sortie) == set(releves)


def test_les_anciens_vont_a_l_historique():
    import importlib.util
    spec = importlib.util.spec_from_file_location('decouper_historique', os.path.join(RACINE, 'historique', 'decouper.py'))
    d = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(d)
    vieux = d.anciens('esef')
    with open(pluri.ANCIENS, encoding='utf-8') as f:
        nouveaux = json.load(f)['societes']
    assert set(nouveaux) <= set(vieux)


def test_milliers_et_millions_le_meme_montant():
    k = {'texte': '1,827,036', 'milliers': True}
    assert v.memes('exploitation', k, {'texte': '1,827'}) and v.memes('exploitation', {'texte': '1,827'}, k)
    assert not v.memes('exploitation', k, {'texte': '1,826'})
    assert not v.memes('exploitation', k, {'texte': '1,827,000', 'milliers': True})


def test_alertes_en_millions():
    x = {'exercices': {'2025-12-31': {'ca': {'texte': '19,628'}, 'net': {'texte': '978,367', 'milliers': True}}}}
    assert not v.preuve_3(x)


def test_entetes_reecrits(tmp_path):
    """« Prev. year », exercice « 2025/26 » et séparateurs perdus par la police : réécrits sur la même largeur."""
    pdf = tmp_path / 'a.pdf'
    pdf.write_bytes(b'')
    (tmp_path / 'a.pdf.layout').write_text('Notes   2025  Prev. year\nNotes  2025/26  2024/25\nSales  60\ufffd412  47\ufffd15\n', encoding='utf-8')
    a, b, c = v.pages(str(pdf))[0].split('\n')[:3]
    assert a.split()[1:] == ['2025', '2024'] and b.split()[1:] == ['2026', '2025']
    assert c.split() == ['Sales', '60,412', '47.15']
