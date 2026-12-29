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
    new_york = pluri.cotees_a_new_york()
    assert not new_york & set(releves) & set(publie['societes'])  # elles restent dans comptes-deux-places.json
    releves = {s: x for s, x in releves.items() if s not in new_york}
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


def cases(doc='d', **plus):
    return {k: {'doc': doc, 'texte': x, 'libelle': k} for k, x in plus.items()}


def test_dilue_avec_dilue_seulement():
    """La dilution ne compare que deux nombres lus sur la même ligne : un dilué et un nombre de base ne se comparent pas."""
    societe = {'loyers': 'compris', 'devise': 'EUR', 'controles': [],
               'exercices': {'2023-12-31': cases(ca='1', actions='100'), '2024-12-31': cases(ca='1', actions='101')}}
    assert pluri.exercices(societe)[1][1]['N-1']['actions'] == 100
    societe['exercices']['2023-12-31']['actions']['libelle'] = 'basic'
    assert 'actions' not in pluri.exercices(societe)[1][1]['N-1']


def test_les_nombres_d_actions_retenus_sont_les_dilues():
    """Règle du reste de la base : le nombre moyen dilué d'abord. Les lignes « de base » de la liste sont celles d'un document qui ne
    donne pas de dilué distinct (dit ici, société par société)."""
    with open(v.RELEVES, encoding='utf-8') as f:
        societes = json.load(f)['societes']
    sans_dilue_dans_le_libelle = {
        'BMW.DE': 'dilué égal au de base', 'RWE.DE': 'un seul nombre, « basic and diluted »', 'MUV2.DE': 'aucun effet dilutif',
        'G1A.DE': 'un seul nombre, bénéfice « basic and diluted »', 'FRA.DE': 'dilué égal au de base', 'CON.DE': 'aucun effet dilutif',
        'FRE.DE': 'aucun effet dilutif', 'SOON.SW': '« Adjusted … » est le nombre du calcul dilué (p. 24)', 'FME.DE': 'aucune action potentiellement dilutive', 'MTX.DE': 'somme avec l\'effet dilutif (actions_bis)'}
    for s, x in societes.items():
        for fin, e in x['exercices'].items():
            if 'actions' in e and s not in sans_dilue_dans_le_libelle:
                assert 'dilut' in e['actions']['libelle'].lower(), (s, fin, e['actions']['libelle'])
    assert all(('actions' in e) == ('actions_bis' in e) for e in societes['MTX.DE']['exercices'].values())


def publiees(societe, colonnes, annees):
    return pluri.ecarter_les_melanges(societe, colonnes, [[f'{a}-12-31'] + [1.0] * (len(colonnes) - 1) for a in annees])


COLONNES = ['fin_exercice', 'marge', 'marge_fcf', 'croissance', 'ca_5', 'piotroski']


def test_aucune_croissance_entre_deux_perimetres():
    societe = {'perimetres': {'X': [2024, 2025]}, 'melanges': {}, 'exercices': {f'{a}-12-31': {} for a in (2023, 2024, 2025)}}
    a, b = publiees(societe, COLONNES, [2024, 2025])
    assert a[3] is None and a[5] is None and b[3] == 1.0
    assert a[1] == 1.0 and b[4] is None  # la marge n'est pas en cause ; 2025 contre 2020 mêle deux périmètres
    assert b[5] is None  # le score de 2025 regarde aussi 2023


def test_marge_vide_quand_le_resultat_comprend_une_activite_absente_des_ventes():
    societe = {'perimetres': {}, 'melanges': {'marge': {'2024': 'r'}, 'marge_fcf': {'2025': 'r'}},
               'exercices': {'2024-12-31': {}, '2025-12-31': {}}}
    a, b = publiees(societe, COLONNES, [2024, 2025])
    assert a[1] is None and a[2] == 1.0 and b[1] == 1.0 and b[2] is None
    assert a[5] == 1.0 and b[3] == 1.0  # un reliquat d'une activité ancienne : le score reste
    societe['perimetres'] = {'X': [2024, 2025]}
    a, b = publiees(societe, COLONNES, [2024, 2025])
    assert a[5] is None and b[5] is None  # activité sortie des ventes, encore dans le résultat de 2024


def test_holcim_sans_croissance_ni_marge_melee():
    with open(os.path.join(RACINE, 'comptes-europe.json'), encoding='utf-8') as f:
        publie = json.load(f)
    lignes = {x[0][:4]: dict(zip(publie['colonnes'], x)) for x in publie['societes']['HOLN.SW']['exercices']}
    assert lignes['2024']['croissance'] is None and lignes['2024']['marge'] is None and lignes['2025']['marge'] is None
    assert lignes['2024']['marge_fcf'] is not None and lignes['2025']['croissance'] is not None


def test_incorporels_deutsche_boerse():
    """Tous les actifs incorporels, pas l'écart d'acquisition seul."""
    with open(v.RELEVES, encoding='utf-8') as f:
        e = json.load(f)['societes']['DB1.DE']['exercices']
    assert [e[f]['incorporels_et_ecart']['texte'] for f in ('2024-12-31', '2025-12-31')] == ['12,643', '12,312']
    assert not any('goodwill' in x for x in e.values())


FONDS = """                     Capital   Retained   Total   Minority   Equity
Balance as of 1 January 2025      10        50        60        5        65
Dividends paid                     -       (59)      (59)      (4)      (63)
Balance as of 31 December 2025    10        40        50        5        55
"""


def test_dividendes_de_la_societe_mere():
    assert v.ligne_de_fonds_propres(FONDS, 'Dividends paid') == ('(59)', 2025)
    assert v.ligne_de_fonds_propres(FONDS.replace('(63)', '(90)'), 'Dividends paid') is None  # les trois colonnes ne s'additionnent pas
    assert v.colonne_texte(FONDS, case('Dividends paid', '(59)', 0, (2025,), fonds_propres=True), [2025])
    assert not v.colonne_texte(FONDS, case('Dividends paid', '(63)', 0, (2025,), fonds_propres=True), [2025])


def test_nombre_dans_une_phrase_et_total_sans_libelle():
    texte = 'the weighted average number of outstanding shares was\n53,785,595 (previous year: 53,778,080 shares).'
    assert v.phrase(texte, 'outstanding shares was') == ['53,785,595', '53,778,080']
    bilan = '                  2025      2024\n                24 076    22 099\nNon-controlling interests   39     66     67\n'
    assert relever.nombres_avant(bilan, 'Non-controlling interests', 2, espace=True) == ['24 076', '22 099']
    assert v.colonne_texte(bilan, case('Non-controlling interests', '22 099', 1, espace=True, avant=True), [2025, 2024])


def test_preuve_5():
    e = cases(net='1,000', actions='100', bpa='10.00')
    e['actions']['unite'] = 1_000_000
    societe = {'exercices': {'2025-12-31': e}}
    assert v.preuve_5(societe) == (1, [], [])
    e['bpa']['texte'] = '10.20'
    assert v.preuve_5(societe)[2]
    societe['bpa'] = {'2025-12-31': 'numérateur différent'}
    assert not v.preuve_5(societe)[2] and v.preuve_5(societe)[1]
    del societe['bpa'], e['bpa']
    assert v.preuve_5(societe)[2]  # un résultat et des actions sans bénéfice par action : il faut dire pourquoi


def test_preuve_5_sur_les_releves():
    with open(v.RELEVES, encoding='utf-8') as f:
        societes = json.load(f)['societes']
    for s, x in societes.items():
        assert not v.preuve_5(x)[2], (s, v.preuve_5(x)[2])


def test_ni_roe_ni_distribution_quand_l_abandon_domine():
    colonnes = ['fin_exercice', 'roe', 'distribution', 'roic']
    for abandon, vide in (('51', True), ('(51)', True), ('50', False)):
        societe = {'exercices': {'2025-12-31': cases(net='100', abandon=abandon)}}
        ligne = pluri.ecarter_quand_l_abandon_domine(societe, colonnes, [['2025-12-31', 1.0, 1.0, 1.0]])[0]
        assert (ligne[1:] == [None, None, 1.0]) is vide, abandon


def test_les_cas_publies_ou_l_abandon_domine():
    """Chaque marge écartée pour une activité abandonnée a son montant relevé ; là où il dépasse la moitié du résultat, ROE et distribution
    sont vides dans le fichier publié."""
    with open(v.RELEVES, encoding='utf-8') as f:
        societes = json.load(f)['societes']
    with open(os.path.join(RACINE, 'comptes-europe.json'), encoding='utf-8') as f:
        publie = json.load(f)
    domines = set()
    new_york = pluri.cotees_a_new_york()
    for s, x in societes.items():
        if s in new_york:
            continue
        for an in x['melanges'].get('marge', {}):
            assert any('abandon' in e for fin, e in x['exercices'].items() if fin[:4] == an), (s, an)
        lignes = {l[0]: dict(zip(publie['colonnes'], l)) for l in publie['societes'][s]['exercices']}
        for fin, e in x['exercices'].items():
            if 'abandon' in e and fin in lignes and abs(pluri.montant('abandon', e['abandon'])) > 0.5 * abs(pluri.montant('net', e['net'])):
                domines.add((s, fin[:4]))
                assert lignes[fin]['roe'] is None and lignes[fin]['distribution'] is None, (s, fin)
    assert domines == {('HOLN.SW', '2024'), ('HOLN.SW', '2025'), ('DTE.DE', '2023'), ('FRE.DE', '2024'), ('CON.DE', '2025'),
                       ('CFR.SW', '2023'), ('CFR.SW', '2024')}


def test_puma_sans_flux_libre_mele():
    with open(os.path.join(RACINE, 'comptes-europe.json'), encoding='utf-8') as f:
        publie = json.load(f)
    for l in publie['societes']['PUM.DE']['exercices']:
        x = dict(zip(publie['colonnes'], l))
        assert x['fcf_m'] is None and x['marge_fcf'] is None
