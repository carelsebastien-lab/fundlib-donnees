"""Les budgets des pays et les prix des matières premières (economie/)."""
import io
import json
import os
import sys

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RACINE, 'economie'))
import construire_economie as c  # noqa: E402
import regles as r  # noqa: E402

PLEIN, SOCIAL, ADMIN = r.schemas_depenses()[0], r.schemas_depenses()[1], r.schemas_depenses()[3]


def fonctions(**en_plus):
    f = {'GF01': 100, 'GF02': 30, 'GF03': 20, 'GF04': 60, 'GF05': 10, 'GF06': 10, 'GF07': 150, 'GF08': 10, 'GF09': 90, 'GF10': 420,
         'GF0107': 40, 'GF1002': 230, 'GF1003': 20, 'TOTAL': 900}
    f.update(en_plus)
    return {k: v for k, v in f.items() if v is not None}


def lire(nom):
    with open(os.path.join(RACINE, nom), encoding='utf-8') as f:
        return json.load(f)


# --- les règles ----------------------------------------------------------------------------------------------------------

def test_le_rangement_des_depenses():
    v, remarques, raison = r.depenses_de_l_annee(fonctions(), PLEIN)
    assert raison is None and remarques == []
    assert dict(zip(PLEIN, v)) == {'retraites': 250, 'sante': 150, 'aides': 170, 'ecole': 90, 'economie': 60, 'securite': 50, 'dette': 40, 'reste': 90}
    assert sum(v) == 900


def test_sans_second_niveau_une_part_social_et_une_part_administration():
    f = fonctions(GF0107=None, GF1002=None, GF1003=None)
    assert r.depenses_de_l_annee(f, PLEIN)[2].startswith('fonctions non publiées')
    v, _, raison = r.depenses_de_l_annee(f, ADMIN)
    x = dict(zip(ADMIN, v))
    assert raison is None and x['social'] == 420 and x['administration'] == 100 and x['reste'] == 30 and 'dette' not in x
    x = dict(zip(SOCIAL, r.depenses_de_l_annee(fonctions(GF1002=None), SOCIAL)[0]))
    assert x['social'] == 420 and x['dette'] == 40 and x['reste'] == 90


def test_controle_1_somme_et_parts_negatives():
    assert 'ne fait pas le total' in r.depenses_de_l_annee(fonctions(TOTAL=950), PLEIN)[2]
    assert 'négative par différence' in r.depenses_de_l_annee(fonctions(GF1002=500), PLEIN)[2]
    v, remarques, raison = r.depenses_de_l_annee(fonctions(GF04=-5, TOTAL=835), PLEIN)     # une année de reprise
    assert raison is None and dict(zip(PLEIN, v))['economie'] == -5 and 'gardée' in remarques[0]


def test_controle_2_face_aux_comptes():
    assert r.controle_comptes(900, {'TE': 905}) is None
    assert r.controle_comptes(900, {'TE': 911}) is None                                       # -1,2 %, le cas du Luxembourg
    assert '-2.2 %' in r.controle_comptes(900, {'TE': 920})
    assert 'pas de contrôle' in r.controle_comptes(900, {})


COMPTES = {'TR': 1000, 'TE': 1100, 'B9': -100, 'D61': 300, 'D2': 280, 'D211': 180, 'D29': 40, 'D5': 320, 'D51': 290, 'D51M': 200, 'D51O': 80, 'D91': 10}


def test_le_rangement_des_recettes():
    (parts, besoin), *_ = r.schemas_recettes(set(COMPTES))
    v, _, raison = r.recettes_de_l_annee(COMPTES, parts, besoin)
    assert raison is None and dict(zip(parts, v)) == {'cotisations': 300, 'revenu': 200, 'tva': 180, 'production': 40, 'consommation': 60,
                                                      'societes': 80, 'patrimoine': 50, 'autres': 90}


def test_une_part_impots_quand_menages_et_societes_ne_sont_pas_separes():
    sans = {k: v for k, v in COMPTES.items() if k not in ('D51M', 'D51O')}
    (parts, besoin), *_ = r.schemas_recettes(set(sans))
    x = dict(zip(parts, r.recettes_de_l_annee(sans, parts, besoin)[0]))
    assert x['impots'] == 290 and x['patrimoine'] == 40 and 'revenu' not in x and 'societes' not in x and sum(x.values()) == 1000


def test_sans_tva_publiee_une_part_indirects_et_sans_cotisations_pas_de_part():
    publies = {'TR', 'TE', 'B9', 'D2', 'D5'}
    (parts, besoin), *autres = r.schemas_recettes(publies)
    assert parts == ['impots', 'indirects', 'autres'] and not autres
    assert r.recettes_de_l_annee(COMPTES, parts, besoin)[0] == [320, 280, 400]


def test_controle_3_le_solde():
    (parts, besoin), *_ = r.schemas_recettes(set(COMPTES))
    assert 'solde publié' in r.recettes_de_l_annee({**COMPTES, 'B9': -110}, parts, besoin)[2]
    assert r.recettes_de_l_annee({**COMPTES, 'B9': -101}, parts, besoin)[2] is None
    assert 'autres' in r.recettes_de_l_annee({**COMPTES, 'D61': 500}, parts, besoin)[2]      # le reste serait négatif


def test_controle_4_les_sauts():
    assert r.sauts({2000: [50, 50], 2001: [59, 41], 2003: [10, 90]}, ['a', 'b']) == [(2001, 'a', 9.0), (2001, 'b', -9.0)]


def test_le_choix_du_rangement():
    ok, non = ([1], [], None), (None, [], 'x')
    fin = ('fin', {a: ok if a >= 2001 else non for a in range(1995, 2025)})
    gros = ('gros', {a: ok for a in range(1995, 2025)})
    assert r.choisir([fin, gros])[0] == 'fin'                                                # 24 années sur 30 : le détail l'emporte
    assert r.choisir([('fin', {a: ok if a >= 2010 else non for a in range(1995, 2025)}), gros])[0] == 'gros'
    assert r.choisir([('fin', {a: ok if a < 2024 else non for a in range(1995, 2025)}), gros])[0] == 'gros'


def test_les_montants():
    assert r.montant(1671794.4) == 1671794 and isinstance(r.montant(1671794.4), int) and r.montant(999.44) == 999.4


def test_un_detail_a_zero_n_est_pas_publie():
    """La Colombie de 2009 à 2017 : l'OCDE écrit 0 dans toutes les fonctions de second niveau."""
    f = fonctions(GF0107=0, GF1002=0, GF1003=0, GF0701=0, GF0702=0)
    propre, ecartees = r.sans_faux_detail(f)
    assert ecartees == ['GF01', 'GF07', 'GF10'] and not {k for k in propre if len(k) == 6} and propre['GF07'] == 150
    assert r.depenses_de_l_annee(propre, PLEIN)[2].startswith('fonctions non publiées')
    assert r.depenses_de_l_annee(propre, ADMIN)[0] is not None
    # à 4 % de la division : gardé ; à 6 % : écarté ; une division vraiment nulle reste
    assert r.sans_faux_detail({'GF07': 100, 'GF0701': 96})[1] == []
    assert r.sans_faux_detail({'GF07': 100, 'GF0701': 94})[1] == ['GF07']
    assert r.sans_faux_detail({'GF02': 0, 'GF0201': 0})[1] == []


def budget(annees=30, source='eurostat', parts=('retraites', 'sante'), champs=('depenses', 'habitants', 'pib', 'dette'), codes=('FR', 'DE', 'IT')):
    ans = [str(2025 - i) for i in range(annees)]
    un = {'source': source, 'monnaie': 'USD', 'depenses': {'parts': list(parts), 'annees': {a: [1, 1] for a in ans}},
          'totaux': {a: {k: 1 for k in champs} for a in ans}}
    return {'pays': {c: json.loads(json.dumps(un)) for c in codes}, 'change': {'USD': {a: 1 for a in ans}}}


def test_controle_5_ne_jamais_publier_moins():
    a = budget()
    assert r.perte(a, a) is None and r.perte(a, budget(31)) is None
    assert 'DE' in r.perte(a, budget(codes=('FR', 'IT', 'US')))                     # autant de pays, mais pas les mêmes
    assert 'totaux.dette' in r.perte(a, budget(champs=('depenses', 'habitants', 'pib')))
    assert 'parts des depenses' in r.perte(a, budget(29))
    assert 'change' in r.perte(a, {**budget(), 'change': {}})
    assert "s'appauvrit" in r.perte(a, budget(parts=('social', 'sante')))
    assert r.perte(budget(parts=('social', 'sante')), a) is None                    # s'enrichir est permis
    assert 'source' in r.perte(a, budget(source='ocde'))
    b = budget()
    del b['pays']['FR']['totaux']['1996']['pib']
    assert 'totaux.pib : 1 valeurs' in r.perte(a, b)                                # une seule suffit
    b['change']['USD'].pop('1996')
    assert 'change : 1 valeurs' in r.perte(a, b)
    for t in b['pays']['FR']['totaux'].values():
        t.pop('habitants', None)
    assert 'totaux.habitants : plus rien pour FR' in r.perte(a, b)
    fiche = lambda v: {'FR': {'details': {'sante': {'parts': ['GF0701', 'GF0702'], 'annees': {'2024': v}}}}}
    assert r.perte(a, a, fiche([1, 2]), fiche([1, 2])) is None
    assert 'fiches' in r.perte(a, a, fiche([1, 2]), fiche([1, None])) and 'fiches' in r.perte(a, a, fiche([1, 2]), {})
    prix = {'BRENT': {'valeurs': [1, 2]}}
    assert r.perte_matieres(prix, {'BRENT': {'valeurs': [1, 2, 3]}}) is None and r.perte_matieres(prix, {'BRENT': {'valeurs': [1, None]}})


def test_une_valeur_retiree_par_la_source_est_gardee_et_signalee():
    a, b = budget(), budget(29)                                                     # 1996 manque : parts, totaux et change
    del b['pays']['FR']['totaux']['2025']['pib']
    b['pays']['FR']['totaux']['2025']['dette'] = 7                                  # une révision, elle, passe
    r.reprendre(a, b)
    fr = b['pays']['FR']
    assert fr['totaux']['2025'] == {'depenses': 1, 'habitants': 1, 'pib': 1, 'dette': 7}
    assert list(fr['totaux']) == sorted(a['pays']['FR']['totaux']) and list(fr['depenses']['annees'])[0] == '1996'
    assert sorted(b['gardees']['totaux.pib']['FR']) == ['1996', '2025']
    assert b['gardees']['change'] == {'USD': ['1996']} and r.perte(a, b) is None
    assert 'gardees' not in r.reprendre(a, budget())                                # la source le redonne : plus rien à signaler
    c_ = budget(29, parts=('social', 'sante'))                                      # une autre liste de parts : rien à reprendre, on refuse
    assert 'parts des depenses' in r.perte(a, r.reprendre(a, c_))


def test_la_dette_de_l_islande_est_retiree_sans_etre_reprise():
    a, b = budget(codes=('IS',)), budget(codes=('IS',), champs=('depenses', 'habitants', 'pib'))
    assert r.perte(a, r.reprendre(a, b)) is None and 'gardees' not in b
    assert not any('dette' in t for t in b['pays']['IS']['totaux'].values())


def test_le_garde_fou_n_ecrit_rien_sauf_a_la_main(tmp_path, capsys):
    c.publier(str(tmp_path), {**budget(), 'preparLe': '2026-01-01'}, {}, {})
    avant = (tmp_path / 'budgets.json').read_text()
    with pytest.raises(SystemExit, match='Garde-fou'):                              # un pays disparaît
        c.publier(str(tmp_path), {**budget(codes=('FR', 'DE')), 'preparLe': '2026-01-08'}, {}, {})
    assert (tmp_path / 'budgets.json').read_text() == avant
    ampute = lambda: {**budget(champs=('depenses',)), 'preparLe': '2026-01-08'}
    c.publier(str(tmp_path), ampute(), {}, {})                                      # des valeurs manquent : gardées, et dites
    ecrit = json.loads((tmp_path / 'budgets.json').read_text())
    assert ecrit['pays']['FR']['totaux']['2025']['pib'] == 1 and 'totaux.pib' in ecrit['gardees']
    assert 'Gardé de la veille' in capsys.readouterr().out
    c.publier(str(tmp_path), ampute(), {}, {}, accepter_moins=True)
    assert 'pib' not in json.loads((tmp_path / 'budgets.json').read_text())['pays']['FR']['totaux']['2025']


def test_un_mois_absent_est_null_et_le_mois_en_cours_exclu():
    x = c.serie('n', 'u', {'2026-09': 1.0, '2026-11': 3.0, '2026-12': 4.0}, '2026-12')
    assert x == {'colonne': 'n', 'unite': 'u', 'debut': '2026-09', 'valeurs': [1.0, None, 3.0]}


def test_le_change_ne_garde_que_les_monnaies_du_fichier():
    pays = {'US': {'monnaie': 'USD', 'totaux': {'1999': {}, '2001': {}}}, 'FR': {'monnaie': 'EUR', 'totaux': {'1995': {}, '2001': {}}}}
    cours = {'USD': {1998: 1.1, 1999: 1.0658, 2001: 0.8956, 2002: 0.9}, 'GBP': {1999: 0.66}}
    assert c.change_utile(pays, cours) == {'USD': {'1999': 1.0658, '2001': 0.8956}}       # 2000 manque : elle reste absente
    assert c.avant_euro({1996: 100, 2000: 100}, {1996: 800, 2000: 100.1}) == {'1996': 0.125}
    un = {'US': {'monnaie': 'USD'}}
    a = {'pays': un, 'change': {'USD': {'1999': 1, '2000': 1}}}
    assert 'change' in r.perte(a, {'pays': un, 'change': {'USD': {'2000': 1}}}) and r.perte(a, a) is None


def test_le_change_publie():
    x = lire('budgets.json')
    monnaies = {p['monnaie'] for p in x['pays'].values()} - {'EUR'}
    assert set(x['change']) == monnaies                                                    # ni l'euro, ni une monnaie sans pays
    for m, annees in x['change'].items():
        assert list(annees) == sorted(annees) and all(v > 0 for v in annees.values()), m
    for code, p in x['pays'].items():
        if p['monnaie'] != 'EUR':
            cours = x['change'][p['monnaie']]                                             # seules les années d'avant le premier cours publié manquent
            assert all(a in cours for a in p['totaux'] if a >= min(cours)), code
    assert abs(x['change']['USD']['1999'] - 1.0658) < 0.001 and abs(x['change']['DKK']['2024'] - 7.46) < 0.02
    assert set(x['changeAvantEuro']) <= {c for c, p in x['pays'].items() if p['monnaie'] == 'EUR'}
    assert all(a < '2026' for y in x['changeAvantEuro'].values() for a in y) and '2024' not in x['changeAvantEuro'].get('FR', {})


def test_eurostat_range_les_cellules():
    import sources
    d = {'id': ['geo', 'time'], 'size': [2, 2], 'value': {'1': 5, '2': 7}, 'updated': '2026-10-21T23:00:00+0200',
         'dimension': {'geo': {'category': {'index': {'FR': 0, 'DE': 1}}}, 'time': {'category': {'index': {'2023': 0, '2024': 1}}}}}
    assert sources.lire_eurostat(json.dumps(d)) == ([({'geo': 'FR', 'time': '2024'}, 5), ({'geo': 'DE', 'time': '2023'}, 7)], '2026-10-21')


# --- les lectures, sur de petits exemples ----------------------------------------------------------------------------------

def faux_eurostat(jeu, **f):
    cases = []
    def poser(geo, annee, valeur, **autres):
        cases.append(({'geo': geo, 'time': str(annee), **autres}, valeur))
    for geo, taux in (('EL', 1), ('DK', 7.5), ('EA20', 1), ('EA21', 1), ('EU27_2020', 1)):
        for a in (1998, 2025, 2026):
            euro = 2 if geo == 'EL' and a == 1998 else taux        # avant l'euro, la série nationale diffère de la série en euros
            if jeu == 'gov_10a_exp' and 'TOTAL' in f['cofog99']:
                poser(geo, a, 100, cofog99='TOTAL', unit='MIO_NAC')
            if jeu == 'gov_10a_main':
                for op, v in (('TE', 100), ('D5REC', 30)):
                    poser(geo, a, v * taux, na_item=op, unit='MIO_NAC')
                    poser(geo, a, v * taux / euro, na_item=op, unit='MIO_EUR')
            if jeu == 'gov_10a_taxag':
                poser(geo, a, 20, na_item='D51A', unit='MIO_NAC')
            if jeu == 'nama_10_pe':
                poser(geo, a, 10.5)
            if jeu == 'nama_10_gdp':
                poser(geo, a, 200 * taux, unit='CP_MNAC')
                poser(geo, a, 200 * taux / euro, unit='CP_MEUR')
    return cases, '2026-10-21'


def test_la_lecture_d_eurostat(monkeypatch):
    monkeypatch.setattr(c.sources, 'eurostat', faux_eurostat)
    pays, publie = c.lire_eurostat(2026)
    assert set(pays) == {'GR', 'DK', 'EA', 'EU'} and publie == '2026-10-21'          # EL devient GR ; la zone euro la plus récente
    assert pays['GR']['monnaie'] == 'EUR' and pays['DK']['monnaie'] == 'DKK'
    assert set(pays['GR']['comptes']) == {1998, 2025}                                # l'année en cours est exclue
    assert pays['DK']['comptes'][2025] == {'TE': 750, 'D5': 225, 'D51M': 20}         # D51A pris dans la liste des impôts
    assert pays['GR']['habitants'][2025] == 10500 and pays['GR']['avant_euro'] == {'1998': 2.0}


def test_la_lecture_de_l_ocde(monkeypatch):
    def ligne(area, annee, valeur, **x):
        return {'REF_AREA': area, 'TIME_PERIOD': str(annee), 'OBS_VALUE': str(valeur), 'UNIT_MULT': '6', 'CURRENCY': 'USD', **x}
    tableaux = {
        'TABLE11': [ligne('USA', 2025, 100, EXPENDITURE='_T'), ligne('USA', 2025, 40, EXPENDITURE='GF07'), ligne('USA', 2026, 1, EXPENDITURE='_T'),
                    ligne('ZZZ', 2025, 1, EXPENDITURE='_T')],
        'TABLE12': [ligne('USA', 2025, 100, TRANSACTION='OTE', ACCOUNTING_ENTRY='D'), ligne('USA', 2025, 9, TRANSACTION='D5', ACCOUNTING_ENTRY='D'),
                    ligne('USA', 2025, 30, TRANSACTION='D5', ACCOUNTING_ENTRY='C')],
        'TABLE10': [ligne('USA', 2025, 31, TRANSACTION='D5', ACCOUNTING_ENTRY='C'), ligne('USA', 2025, 18, TRANSACTION='D51A', ACCOUNTING_ENTRY='C'),
                    ligne('USA', 2025, 2, TRANSACTION='D51C1', ACCOUNTING_ENTRY='C')],
        'POP': [ligne('USA', 2025, 340, TRANSACTION='POP', UNIT_MEASURE='PS'), ligne('USA', 2025, 9, TRANSACTION='EMP', UNIT_MEASURE='PS')],
        'TABLE1_': [ligne('USA', 2025, 500)],
        'PSD': [ligne('USA', t, v, MEASURE=m, SECTOR='S13', UNIT_MEASURE='XDC') for t, v, m in
                (('2025-Q3', 7, 'GD'), ('2025-Q4', 80, 'GD'), ('2024-Q4', 99, 'FD4'), ('2026-Q4', 1, 'GD'))]}
    monkeypatch.setattr(c.sources, 'ocde', lambda flux, cle: next(v for k, v in tableaux.items() if k in flux))
    monkeypatch.setattr(c.sources, 'ocde_mise_a_jour', lambda *a: None)
    pays, publie = c.lire_ocde(2026)
    u = pays['US']
    assert set(pays) == {'US'} and publie is None and u['monnaie'] == 'USD'
    assert u['fonctions'] == {2025: {'TOTAL': 100, 'GF07': 40}}
    assert u['comptes'] == {2025: {'TE': 100, 'D5': 30, 'D51A': 18, 'D51C1': 2, 'D51M': 20}}      # le tableau 12 l'emporte sur le 10
    assert u['habitants'] == {2025: 340_000_000} and u['pib'] == {2025: 500} and u['dette'] == {2025: 80}


def un_pays():
    f = fonctions(GF0101=60, GF0107=40, GF0701=100, GF0702=50, GF1001=170)
    return {'fonctions': {2023: dict(f), 2024: dict(f)}, 'comptes': {2023: dict(COMPTES, TE=900, TR=800, D61=100), 2024: dict(COMPTES, TE=910, TR=810, D61=100)},
            'habitants': {2024: 68_000_000}, 'pib': {2024: 2000.4}, 'dette': {}, 'monnaie': 'EUR'}


def journal():
    return {k: [] for k in ('ecartees', 'remarques', 'sauts', 'sans', 'detail')}


def test_preparer_et_details():
    brut, j = un_pays(), journal()
    x = c.preparer(brut, 'eurostat', j, 'FR')
    assert x['depenses']['parts'] == PLEIN and list(x['depenses']['annees']) == ['2023', '2024']
    assert x['totaux']['2024'] == {'depenses': 910, 'recettes': 810, 'habitants': 68_000_000, 'pib': 2000}      # la dépense des comptes
    assert j['detail'] == []
    d = c.details('FR', x, brut['fonctions'])
    assert d['details']['sante'] == {'parts': ['GF0701', 'GF0702'], 'annees': {'2023': [100, 50], '2024': [100, 50]}}
    brut = un_pays()
    brut['fonctions'][2024].update(GF0701=0, GF0702=0)
    x = c.preparer(brut, 'eurostat', journal(), 'FR')
    assert c.details('FR', x, brut['fonctions'])['details']['sante']['annees'] == {'2023': [100, 50]}
    j = journal()
    assert c.preparer({**un_pays(), 'fonctions': {}}, 'ocde', j, 'AU') is None and j['sans'][0][0] == 'AU'
    brut = un_pays()
    brut['fonctions'] = {a: {k: v for k, v in f.items() if len(k) != 6} for a, f in brut['fonctions'].items()}
    x = c.preparer(brut, 'ocde', journal(), 'US')
    assert x['depenses']['parts'] == ADMIN and c.details('US', x, brut['fonctions']) is None


def test_la_dette_de_l_ocde_la_ou_eurostat_n_en_a_pas():
    vide = lambda monnaie, dette=None: {'monnaie': monnaie, 'dette': dette or {}}
    europe = {'CH': vide('CHF'), 'NO': vide('NOK', {2024: 1}), 'IS': vide('ISK'), 'DK': vide('DKK')}
    ailleurs = {'CH': vide('CHF', {2024: 5}), 'NO': vide('NOK', {2024: 9}), 'IS': vide('ISK', {2024: 7}), 'DK': vide('DKK', {2024: 3})}
    c.completer_la_dette(europe, ailleurs)
    assert europe['CH'] == {'monnaie': 'CHF', 'dette': {2024: 5}, 'dette_de': 'ocde'}
    assert europe['NO']['dette'] == {2024: 1} and europe['IS']['dette'] == {} and europe['DK']['dette'] == {}      # l'Islande est écartée
    brut = {**un_pays(), 'dette': {2024: 1000}, 'dette_de': 'ocde'}
    assert c.preparer(brut, 'eurostat', journal(), 'CH')['detteSource'] == 'ocde'


def test_la_lecture_des_prix():
    openpyxl = pytest.importorskip('openpyxl')
    classeur = openpyxl.Workbook()
    f = classeur.active
    f.title = 'Monthly Prices'
    noms = ['Crude oil, average'] + list(c.MATIERES.values())
    for ligne in (['titre'], [None] + noms, [None] + ['($/bbl)'] * len(noms), ['1960M01'] + [1.6] * len(noms),
                  ['1960M02', 1.6, 1.7] + ['…'] * (len(noms) - 2)):
        f.append(ligne)
    b = io.BytesIO()
    classeur.save(b)
    valeurs, unites, brent = c.lire_prix(b.getvalue())
    assert valeurs['BRENT'] == {'1960-01': 1.6, '1960-02': 1.7} and valeurs['OR'] == {'1960-01': 1.6}
    assert unites['GAZ'] == '$/bbl' and brent == '1960-02'
    import sources
    assert sources.euro_dollar('TIME_PERIOD,OBS_VALUE\n1999-01,1.160819\n1999-02,\n') == {'1999-01': 1.1608}
    with pytest.raises(SystemExit):
        c.serie('n', 'u', {}, '2026-12')


def test_une_source_en_panne_vide_ou_coupee_arrete_tout(monkeypatch):
    import http.client
    import sources
    monkeypatch.setattr(sources.time, 'sleep', lambda s: None)

    def panne(*a, **k):
        raise http.client.IncompleteRead(b'')
    monkeypatch.setattr(sources.urllib.request, 'urlopen', panne)
    with pytest.raises(SystemExit, match='Lecture impossible'):
        sources.demander('https://ec.europa.eu/x')
    with pytest.raises(SystemExit):
        sources.lire_eurostat('{"id":["geo"],"size":[1],"value":{}}')
    entete = 'REF_AREA,TIME_PERIOD,OBS_VALUE,CURRENCY\n'
    for texte in ('', entete, entete + 'USA,2025,12', entete + 'USA,2025,1\n'):
        monkeypatch.setattr(sources, 'demander', lambda *a, t=texte: t.encode())
        with pytest.raises(SystemExit):
            sources.ocde('F', 'k')
    monkeypatch.setattr(sources, 'demander', lambda *a: (entete + 'USA,2025,12,USD\n').encode())
    assert len(sources.ocde('F', 'k')) == 1


# --- les fichiers publiés ------------------------------------------------------------------------------------------------

CONNUES = {'depenses': set(r.FONCTIONS), 'recettes': {'cotisations', 'revenu', 'impots', 'tva', 'production', 'consommation', 'indirects', 'societes',
                                                      'patrimoine', 'autres'}}


def test_budgets_publie():
    x = lire('budgets.json')
    assert x['version'] == 1 and {'FR', 'DE', 'US', 'EA', 'EU', 'GB', 'GR', 'JP'} <= set(x['pays']) and not {'EL', 'UK'} & set(x['pays'])
    for code, p in x['pays'].items():
        assert len(code) == 2 and p['source'] in x['sources'] and len(p['monnaie']) == 3, code
        for axe in ('depenses', 'recettes'):
            if axe not in p:
                continue
            parts, annees = p[axe]['parts'], p[axe]['annees']
            assert set(parts) <= CONNUES[axe] and len(set(parts)) == len(parts), code
            assert list(annees) == sorted(annees) and '1995' <= min(annees) and max(annees) < x['preparLe'][:4], code
            for a, v in annees.items():
                total = p['totaux'][a][axe]
                marge = r.ECART_FONCTIONS * total if axe == 'depenses' else r.tolerance(total)     # les dépenses : parts par fonction, total des comptes
                assert len(v) == len(parts) and abs(sum(v) - total) <= marge + len(v), (code, axe, a)
        assert list(p['totaux']) == sorted(p['totaux']), code
        for t in p['totaux'].values():
            if 'habitants' in t:
                assert 2e5 < t['habitants'] < 5e8, code


def test_la_dette_publiee_de_la_suisse_et_de_la_norvege_pas_de_l_islande():
    pays = lire('budgets.json')['pays']
    for code in ('CH', 'NO'):
        assert pays[code]['detteSource'] == 'ocde' and 'dette' in pays[code]['totaux']['2023'], code
    assert not any('dette' in t for t in pays['IS']['totaux'].values())


def test_la_france_2024():
    p = lire('budgets.json')['pays']['FR']
    total = p['totaux']['2024']['depenses']
    assert abs(total - 1_671_800) < 0.01 * 1_671_800
    sante = p['depenses']['annees']['2024'][p['depenses']['parts'].index('sante')]
    assert abs(100 * sante / total - 15.6) < 0.3


def test_les_details_font_les_parts():
    pays = lire('budgets.json')['pays']
    for nom in os.listdir(os.path.join(RACINE, 'budgets-details')):
        d = lire(f'budgets-details/{nom}')
        p = pays[d['pays']]['depenses']
        assert nom == d['pays'] + '.json' and set(d['details']) <= set(p['parts'])
        for x in d['details'].values():
            assert list(x['annees']) == sorted(x['annees']) and set(x['annees']) <= set(p['annees'])
            assert all(len(v) == len(x['parts']) for v in x['annees'].values())
    fr = lire('budgets-details/FR.json')['details']['sante']['annees']['2024']
    assert abs(sum(fr) - pays['FR']['depenses']['annees']['2024'][1]) < 10


def test_matieres_publie():
    x = lire('matieres.json')
    for code in ('BRENT', 'GAZ', 'OR', 'ARGENT', 'CUIVRE', 'BLE', 'CAFE', 'EURUSD'):
        s = x[code]
        assert s['colonne'] and s['unite'] and s['debut'] == ('1999-01' if code == 'EURUSD' else '1960-01'), code
        assert len(s['valeurs']) > (300 if code == 'EURUSD' else 780) and all(v is None or v > 0 for v in s['valeurs']), code
