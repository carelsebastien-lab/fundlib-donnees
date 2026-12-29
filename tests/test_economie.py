"""Les budgets des pays et les prix des matières premières (economie/)."""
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


def test_controle_5_ne_jamais_publier_moins():
    def b(**pays):
        return {'pays': {p: {'depenses': {'annees': {str(a): [] for a in range(2000, 2000 + n)}}} for p, n in pays.items()}}
    assert r.perte(b(FR=30, DE=30), b(FR=31, DE=30)) is None
    assert 'moins de pays' in r.perte(b(FR=30, DE=30), b(FR=60))
    assert 'disparaissent' in r.perte(b(FR=30, DE=30), b(FR=30, DE=28))
    assert r.perte(b(FR=30, DE=30), b(FR=30, DE=29)) is None                                  # 1 sur 60 : sous 2 %
    a = {'BRENT': {'valeurs': [1, 2]}}
    assert r.perte_matieres(a, {'BRENT': {'valeurs': [1, 2, 3]}}) is None and r.perte_matieres(a, {'BRENT': {'valeurs': [1, None]}})


def test_le_garde_fou_n_ecrit_rien(tmp_path):
    pays = lambda *codes: {'preparLe': '2026-01-01', 'pays': {p: {} for p in codes}}
    (tmp_path / 'budgets.json').write_text(json.dumps(pays('FR', 'DE')))
    with pytest.raises(SystemExit, match='Garde-fou'):
        c.publier(str(tmp_path), pays('FR'), {'FR': {}}, {})
    assert sorted(x.name for x in tmp_path.iterdir()) == ['budgets.json']


def test_un_mois_absent_est_null_et_le_mois_en_cours_exclu():
    x = c.serie('n', 'u', {'2026-09': 1.0, '2026-11': 3.0, '2026-12': 4.0}, '2026-12')
    assert x == {'colonne': 'n', 'unite': 'u', 'debut': '2026-09', 'valeurs': [1.0, None, 3.0]}


def test_le_change_ne_garde_que_les_monnaies_du_fichier():
    pays = {'US': {'monnaie': 'USD', 'totaux': {'1999': {}, '2001': {}}}, 'FR': {'monnaie': 'EUR', 'totaux': {'1995': {}, '2001': {}}}}
    cours = {'USD': {1998: 1.1, 1999: 1.0658, 2001: 0.8956, 2002: 0.9}, 'GBP': {1999: 0.66}}
    assert c.change_utile(pays, cours) == {'USD': {'1999': 1.0658, '2001': 0.8956}}       # 2000 manque : elle reste absente
    assert c.avant_euro({1996: 100, 2000: 100}, {1996: 800, 2000: 100.1}) == {'1996': 0.125}
    a = {'pays': {}, 'change': {'USD': {'1999': 1, '2000': 1}}}
    assert 'change' in r.perte(a, {'pays': {}, 'change': {'USD': {'2000': 1}}}) and r.perte(a, a) is None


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
