"""Les trois indices par méthode (indice/indices_methodes.py) : sociétés, cours et rapports inventés.

Aucun nom de société d'une vraie liste ici : ce dépôt est public, les listes ne le sont pas."""
import hashlib
import json
import os
import random
import re
import sys
import zipfile
from datetime import date, timedelta

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(RACINE, 'indice'), os.path.join(RACINE, 'edgar')]
import indices_methodes as im  # noqa: E402
import nombre_actions as na  # noqa: E402
import prix_sec as px  # noqa: E402

JOUR = date(2026, 12, 31)
# une copie figée des jours de fermeture : ces essais ne dépendent pas de la liste de l'année prochaine
with open(os.path.join(RACINE, 'tests', 'donnees', 'portefeuille-fige.json'), encoding='utf-8') as _f:
    _FIGES = json.load(_f)['jours_fermes']
FERMES = set(px.FERMES_AVANT) | set(_FIGES['places']['US']['jours']), _FIGES['jusqu_au']
with open(os.path.join(RACINE, 'comptes-us.json')) as _f:
    COLONNES = json.load(_f)['colonnes']
CLE = '0123456789abcdef0123456789abcdef'


@pytest.fixture(autouse=True)
def jours_figes(monkeypatch):
    monkeypatch.setattr(px, 'fermetures', lambda: FERMES)


# --- Des sociétés inventées ---------------------------------------------------------------------------------------------

# passe juste les critères de Prudence, a un rang dans Rentabilité, et un score de 8 pour Redressement
MODELE = {'fin_exercice': '2026-06-30', 'liquidite': 2.5, 'couverture_fdr': 3.0, 'pertes_10': 0, 'benefice_10': 0.5, 'cp_m': 1000.0, 'treso_m': 100.0,
          'dette_fin_m': 200.0, 'piotroski': 8, 'piotroski_sur': 9, 'roc_greenblatt': 0.4, 'ebit_m': 150.0, 'net_m': 100.0, 'ca_m': 2000.0}
# ne passe aucun des trois, mais compte parmi les sociétés comparées
AUTRE = dict(liquidite=1.0, piotroski=4, roc_greenblatt=0.05, ebit_m=20.0, cp_m=100.0)


def donnees(**societes):
    """Les fichiers du dépôt, pour ces sociétés. Dans chacune : les colonnes des comptes, et cap, per, cours, date, secteur, devise, etranger, cik, autres."""
    comptes, cours, listees = {}, {}, {}
    for i, (s, champs) in enumerate(societes.items()):
        s = s.replace('_', '-')
        x = {**MODELE, 'cap': 1000.0, 'per': 10.0, 'cours': 20.0, 'date': '2026-11-27', 'secteur': 'Technologie', 'devise': 'USD', 'cik': 1000 + i,
             'exercice': '2026-06-30', 'net_m': 100.0 + i, **champs}
        comptes[s] = {'nom': x.get('nom', f'Societe {s}'), 'cik': x['cik'], 'devise': x['devise'], 'exercices': x.get('exercices', [[x.get(c) for c in COLONNES]])}
        for c in ('etranger', 'autres'):
            if c in x:
                comptes[s][c] = x[c]
        if x['cours'] is not None:
            cours[s] = [x['date'], x['cours'], x['cap'], x['per'], x['exercice']]
        if x['secteur'] != 'absent':
            listees[s] = {'nom': comptes[s]['nom'], 'secteur': x['secteur']}
    return {'comptes': {'prepare_le': '2026-12-24', 'colonnes': COLONNES, 'societes': comptes},
            'cours': {'prepare_le': '2026-12-24', 'seance': '2026-11-27', 'colonnes': ['date', 'cours', 'capitalisation_m', 'per', 'exercice'], 'societes': cours},
            'societes': {'societes': listees}, 'secteurs_base': {}, 'empreintes': {'comptes-us.json': 'a' * 64}}


def symboles(d, code, jour=JOUR):
    return [x['symbole'] for x in im.choisir(d, jour)['indices'][code]['societes']]


def foule(n=1500, **societes):
    """Assez de sociétés pour que les bornes du programme soient tenues : 8 dans Prudence, 30 dans Rentabilité, 8 dans Redressement."""
    s = {f'QX{i}': dict(AUTRE, ca_m=100.0 + i, net_m=1.0 + i, roc_greenblatt=0.05 + i / 1e5, secteur='Finance' if i % 2 else 'Technologie') for i in range(n)}
    s.update({f'PRU{i}': dict(ca_m=5000.0 + i) for i in range(8)})
    s.update(societes)
    return donnees(**s)


# --- Les critères, juste au-dessus et juste au-dessous --------------------------------------------------------------------

def test_les_criteres_de_prudence_sont_ceux_de_l_appli():
    """Copie de `graham_defensif` (src/noyau/modeles.ts de l'appli, 24/12/2026) ; la taille y est « à régler », l'indice la fixe."""
    assert im.CRITERES_PRUDENCE == [('liquidite', 'min', 2), ('couverture_fdr', 'min', 1), ('pertes_10', 'max', 0), ('benefice_10', 'min', 0.33),
                                    ('per', 'max', 15), ('per_pcp', 'max', 22.5)]
    assert im.CAP_MIN_M == 300


@pytest.mark.parametrize('champ, dedans, dehors', [
    ('liquidite', 2.0, 1.9999), ('couverture_fdr', 1.0, 0.9999), ('pertes_10', 0, 1), ('benefice_10', 0.33, 0.3299), ('per', 15.0, 15.01),
    ('cp_m', 444.5, 444.4),  # PER 10 × 1 000 ÷ capitaux : 22,497 puis 22,502
    ('cap', 301.0, 299.0), ('cap', 300.0, 299.999)])
def test_prudence_au_seuil(champ, dedans, dehors):
    assert symboles(donnees(AAA={champ: dedans}), 'prudence') == ['AAA']
    assert symboles(donnees(AAA={champ: dehors}), 'prudence') == []


def test_prudence_au_seuil_exact_du_produit():
    assert symboles(donnees(AAA=dict(per=15.0, cap=1500.0, cp_m=1000.0)), 'prudence') == ['AAA']  # 15 × 1,5 = 22,5


@pytest.mark.parametrize('champ', ['liquidite', 'couverture_fdr', 'pertes_10', 'benefice_10', 'per', 'cp_m', 'cap', 'cours'])
def test_prudence_donnee_manquante_societe_ecartee(champ):
    assert symboles(donnees(AAA={champ: None}), 'prudence') == []


@pytest.mark.parametrize('cp', [0.0, -5.0])
def test_capitaux_propres_nuls_ou_negatifs(cp):
    d = donnees(AAA=dict(cp_m=cp), **{f'QX{i}': AUTRE for i in range(9)})
    assert symboles(d, 'prudence') == [] and 'AAA' not in symboles(d, 'redressement')


@pytest.mark.parametrize('champs', [dict(devise='CAD'), dict(devise='EUR'), dict(etranger=True)])
def test_comptes_etrangers_ou_en_devise(champs):
    c = im.choisir(donnees(AAA=champs), JOUR)
    assert c['univers'] == 0 and 'dollar' in c['ecartees']['AAA']


@pytest.mark.parametrize('code', ['prudence', 'rentabilite', 'redressement'])
def test_taille_dans_les_trois_indices(code):
    autres = {f'QX{i}': AUTRE for i in range(9)}
    assert 'AAA' in symboles(donnees(AAA=dict(cap=301.0), **autres), code)
    assert 'AAA' not in symboles(donnees(AAA=dict(cap=299.0), **autres), code)


@pytest.mark.parametrize('fin, garde', [('2025-07-31', True), ('2025-07-01', True), ('2025-06-30', False), ('2025-05-31', False)])  # 17 mois, 548 jours, 549 jours, 19 mois
def test_age_des_comptes(fin, garde):
    assert (symboles(donnees(AAA=dict(fin_exercice=fin)), 'prudence') == ['AAA']) is garde


def test_des_comptes_d_apres_la_date_ne_servent_pas():
    avant, apres = ([dict(MODELE, fin_exercice=f, liquidite=l).get(c) for c in COLONNES] for f, l in (('2026-06-30', 2.5), ('2027-01-02', 9.0)))
    x, = im.choisir(donnees(AAA=dict(exercices=[avant, apres])), JOUR)['indices']['prudence']['societes']
    assert x['fin_exercice'] == '2026-06-30' and x['liquidite'] == 2.5


def test_cloture_trop_vieille():
    assert symboles(donnees(AAA=dict(date='2026-11-01')), 'prudence') == ['AAA']  # 60 jours
    assert symboles(donnees(AAA=dict(date='2026-10-31')), 'prudence') == []


def test_un_nombre_illisible_est_une_donnee_manquante():
    assert symboles(donnees(AAA=dict(liquidite=float('nan')), BBB=dict(liquidite='3'), CCC=dict(liquidite=float('inf'))), 'prudence') == []


# --- Rentabilité --------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('sec, appli, garde', [
    ('Technologie', 'Technologie', True), ('Technologie', None, True), (None, 'Santé', True), ('absent', 'Santé', True), ('Matériaux', 'Industrie / Services', True),
    ('Finance', 'Technologie', False), ('Technologie', 'Finance', False), ('Immobilier', 'Santé', False), ('Santé', 'Immobilier', False),
    ('Services publics', 'Énergie / Ressources naturelles', False), ('Industrie / Services', 'Services publics', False), ('Finance', None, False), (None, 'Finance', False),
    (None, None, False), ('absent', None, False)])
def test_rentabilite_ecartee_si_un_des_deux_classements_l_exclut(sec, appli, garde):
    """Le code d'activité déclaré à la SEC, et le secteur que montre l'appli. Aucun des deux : une donnée manque, la société est écartée."""
    d = donnees(AAA=dict(secteur=sec), BBB={})
    d['secteurs_base'] = {'AAA': appli} if appli else {}
    assert symboles(d, 'rentabilite') == (['AAA', 'BBB'] if garde else ['BBB'])
    assert set(symboles(d, 'prudence')) == {'AAA', 'BBB'}  # l'exclusion ne vaut que pour Rentabilité


def test_rentabilite_secteur_d_une_categorie_d_actions():
    """L'appli écrit « AB.B » ce que les fichiers d'ici écrivent « AB-B »."""
    d = donnees(AB_B=dict(secteur='absent'), CD_A=dict(secteur='Technologie'))
    d['secteurs_base'] = {'AB.B': 'Santé', 'CD.A': 'Finance'}
    assert symboles(d, 'rentabilite') == ['AB-B']


@pytest.mark.parametrize('champs', [dict(roc_greenblatt=None), dict(ebit_m=None), dict(dette_fin_m=None), dict(treso_m=None), dict(ebit_m=0.0), dict(roc_greenblatt=-0.1),
                                    dict(cap=400.0, treso_m=700.0)])  # valeur d'entreprise négative
def test_rentabilite_sans_les_deux_mesures(champs):
    assert symboles(donnees(AAA=champs), 'rentabilite') == []


def test_rentabilite_somme_des_rangs():
    # rentabilité : A 1, B 2, C 3 ; rendement : C 1, A 2, B 3 -> A 3, C 4, B 5
    d = donnees(BBB=dict(roc_greenblatt=2.0, ebit_m=100.0), CCC=dict(roc_greenblatt=1.0, ebit_m=300.0), AAA=dict(roc_greenblatt=3.0, ebit_m=200.0))
    c = im.choisir(d, JOUR)['indices']['rentabilite']
    assert [(x['symbole'], x['rang_rentabilite'], x['rang_rendement'], x['total_des_rangs']) for x in c['societes']] == [('AAA', 1, 2, 3), ('CCC', 3, 1, 4), ('BBB', 2, 3, 5)]
    assert c['societes'][0]['rendement_ebit'] == pytest.approx(200 / (1000 + 200 - 100))


def test_rentabilite_ex_aequo_meme_rang_puis_ventes_puis_symbole():
    """Deux valeurs égales ont le même rang et le suivant saute, comme dans l'appli ; à total égal, les plus grandes ventes, puis le symbole."""
    d = donnees(CCC=dict(ca_m=50.0), AAA=dict(ca_m=50.0), BBB=dict(ca_m=90.0), DDD=dict(roc_greenblatt=0.1))
    s = im.choisir(d, JOUR)['indices']['rentabilite']['societes']
    assert [(x['symbole'], x['rang_rentabilite']) for x in s] == [('BBB', 1), ('AAA', 1), ('CCC', 1), ('DDD', 4)]


def test_rentabilite_trente_au_plus_et_egalite_a_la_trentieme_place():
    d = donnees(**{f'A{i:02}': dict(ca_m=100.0) for i in range(35)})
    c = im.choisir(d, JOUR)['indices']['rentabilite']
    assert c['classees'] == 35 and [x['symbole'] for x in c['societes']] == [f'A{i:02}' for i in range(30)]


# --- Redressement -------------------------------------------------------------------------------------------------------

def test_redressement_au_seuil_du_score():
    autres = {f'QX{i}': AUTRE for i in range(9)}
    assert symboles(donnees(AAA=dict(piotroski=8), **autres), 'redressement') == ['AAA']
    assert symboles(donnees(AAA=dict(piotroski=7), **autres), 'redressement') == []
    assert symboles(donnees(AAA=dict(piotroski=None), **autres), 'redressement') == []


def test_redressement_le_cinquieme_le_moins_cher():
    """Vingt-quatre sociétés comparées : les quatre moins chères seulement, même si toutes ont le score."""
    d = donnees(**{f'S{i}': dict(cp_m=1000.0 - i) for i in range(24)}, SANS=dict(cp_m=None))
    c = im.choisir(d, JOUR)['indices']['redressement']
    assert c['comparees'] == 24 and c['moins_cheres'] == 4 and {x['symbole'] for x in c['societes']} == {'S0', 'S1', 'S2', 'S3'}


def test_redressement_egalite_au_bord_du_cinquieme():
    d = donnees(**{f'S{i}': dict(ca_m=100.0) for i in range(9)}, S9=dict(ca_m=900.0))
    assert symboles(d, 'redressement') == ['S9', 'S0']


# --- Trente au plus, l'ordre, une ligne par société ------------------------------------------------------------------------

@pytest.mark.parametrize('code', ['prudence', 'redressement'])
def test_plus_de_trente_les_plus_grandes_par_ventes(code):
    trop = {f'A{i:02}': dict(ca_m=1000.0 + i % 33) for i in range(40)}
    d = donnees(**trop, SANSCA=dict(ca_m=None), **{f'QX{i}': AUTRE for i in range(164)})  # 205 sociétés : le cinquième en compte 41
    c = im.choisir(d, JOUR)['indices'][code]
    attendu = sorted(trop, key=lambda s: (-trop[s]['ca_m'], s))[:30]
    assert c['candidates'] == 41 and [x['symbole'] for x in c['societes']] == attendu


def test_le_resultat_ne_depend_pas_de_l_ordre_des_fichiers():
    d = donnees(**{f'A{i:02}': dict(ca_m=100.0 + i % 3, roc_greenblatt=0.3 + i % 4 / 10) for i in range(45)}, **{f'QX{i}': AUTRE for i in range(100)})
    avant = im.choisir(d, JOUR)['indices']
    for f in ('comptes', 'cours', 'societes'):
        l = list(d[f]['societes'].items())
        random.Random(7).shuffle(l)
        d[f]['societes'] = dict(l)
    assert im.choisir(d, JOUR)['indices'] == avant


def test_deux_categories_d_actions_une_seule_ligne():
    """Alphabet : GOOG a son cours, mais n'est qu'une autre catégorie d'actions ; le symbole principal du fichier des comptes reste."""
    d = donnees(GOOGL=dict(autres=['GOOG']))
    d['cours']['societes']['GOOG'] = ['2026-11-27', 19.0, 1000.0, 9.5, '2026-06-30']
    for code in ('prudence', 'rentabilite'):
        assert symboles(d, code) == ['GOOGL']


def test_deux_lignes_d_une_meme_societe():
    """Le même numéro à la SEC, ou les mêmes comptes sous deux numéros (une foncière et sa société de personnes) : la plus grande capitalisation reste."""
    c = im.choisir(donnees(BBB=dict(cik=7, cap=900.0), AAA=dict(cik=7, cap=800.0, ca_m=1.0), CCC=dict(cik=7, cap=900.0, ca_m=2.0)), JOUR)
    assert [x['symbole'] for x in c['indices']['prudence']['societes']] == ['BBB'] and c['ecartees']['AAA'] == c['ecartees']['CCC'] == 'même société que BBB'
    memes = dict(ca_m=768.4, net_m=73.0, ebit_m=135.6)
    assert symboles(donnees(BBB=dict(memes, cap=900.0), AAA=dict(memes, cap=800.0)), 'prudence') == ['BBB']
    assert set(symboles(donnees(BBB=dict(ca_m=768.4, net_m=73.0), AAA=dict(ca_m=768.4, net_m=74.0)), 'prudence')) == {'AAA', 'BBB'}  # les mêmes ventes, par hasard


def test_sans_capitalisation_sure_ecartee():
    """Berkshire Hathaway : ses deux catégories d'actions n'ont pas les mêmes droits, le robot des clôtures laisse la capitalisation vide."""
    d = donnees(BRK_B=dict(cap=None, per=None, autres=['BRK-A']))
    d['cours']['societes']['BRK-A'] = ['2026-11-27', 700000.0, None, None, None]
    c = im.choisir(d, JOUR)
    assert c['univers'] == 0 and c['ecartees']['BRK-B'] == 'pas de capitalisation sûre'


def test_les_mesures_et_la_cloture_sont_dans_la_liste():
    x, = im.choisir(donnees(AAA={}), JOUR)['indices']['prudence']['societes']
    assert (x['cours'], x['date_cours'], x['capitalisation_m'], x['fin_exercice'], x['per'], x['per_pcp']) == (20.0, '2026-11-27', 1000.0, '2026-06-30', 10.0, 10.0)
    assert x['a_relire'] == []


def test_une_societe_beneficiaire_sans_per_est_ecartee():
    """Le robot des clôtures vide le PER quand il doute du lien entre le cours et les comptes (scission, activité vendue). Une perte n'a pas de PER : elle reste."""
    autres = {f'QX{i}': AUTRE for i in range(9)}
    for champs, garde in ((dict(per=None), False), (dict(per=None, net_m=0.001), False), (dict(per=None, net_m=0.0), True), (dict(per=None, net_m=-3.0), True), ({}, True)):
        d = donnees(AAA=champs, **autres)
        for code in ('rentabilite', 'redressement'):
            assert ('AAA' in symboles(d, code)) is garde
            assert im.choisir(d, JOUR)['indices'][code]['beneficiaires_sans_per'] == (0 if garde else 1)


def test_sans_per_elle_ne_compte_pas_non_plus_dans_le_classement():
    """Son cours sur capitaux propres et son rang sont faux : elle ne prend la place de personne dans le cinquième, ni un rang."""
    d = donnees(FAUX=dict(per=None, cp_m=9000.0, roc_greenblatt=9.0, ebit_m=900.0), **{f'S{i}': dict(cp_m=1000.0 - i) for i in range(9)})
    c = im.choisir(d, JOUR)['indices']
    assert (c['redressement']['comparees'], c['redressement']['moins_cheres']) == (9, 1) and [x['symbole'] for x in c['redressement']['societes']] == ['S0']
    assert c['rentabilite']['classees'] == 9 and c['rentabilite']['societes'][0]['rang_rentabilite'] == 1


def test_ce_qui_reste_a_relire():
    x, = im.choisir(donnees(AAA=dict(exercice='2025-06-30')), JOUR)['indices']['prudence']['societes']
    assert len(x['a_relire']) == 1 and 'autre exercice' in x['a_relire'][0]
    x, = im.choisir(donnees(AAA=dict(per=None, net_m=None)), JOUR)['indices']['rentabilite']['societes']
    assert len(x['a_relire']) == 1 and 'ni bénéfice ni PER' in x['a_relire'][0]  # rien ne dit qu'elle est bénéficiaire


# --- Les refus ----------------------------------------------------------------------------------------------------------

def test_jamais_de_passe_reconstitue():
    with pytest.raises(im.Refus, match='passé'):
        im.choisir(donnees(AAA={}), date(2026, 12, 23))


@pytest.mark.parametrize('fichier, champ, quand, mot', [('comptes', 'prepare_le', '2026-07-01', 'comptes'), ('cours', 'seance', '2026-10-01', 'clôtures')])
def test_fichiers_trop_vieux(fichier, champ, quand, mot):
    d = donnees(AAA={})
    d[fichier][champ] = quand
    with pytest.raises(im.Refus, match=mot):
        im.choisir(d, JOUR)


def test_les_bornes(tmp_path):
    assert im.hors_bornes(im.choisir(foule(), JOUR)) == []
    for d, mot in ((donnees(AAA={}), 'sociétés comparées'), (foule(**{f'PRU{i}': AUTRE for i in range(8)}), 'Prudence'),
                   (foule(**{f'TROP{i}': {} for i in range(120)}), 'Prudence')):
        points = im.hors_bornes(im.choisir(d, JOUR))
        assert any(mot in p for p in points)
        with pytest.raises(im.Refus, match=mot):
            im.figer(im.choisir(d, JOUR), tmp_path / 'prive', aujourdhui=JOUR)
    assert not (tmp_path / 'prive').exists()  # rien d'écrit, pas même les indices qui allaient bien


# --- Figer, publier, vérifier ---------------------------------------------------------------------------------------------

def figer(tmp_path, d=None, **autres):
    return im.figer(im.choisir(d or foule(), JOUR), tmp_path / 'prive', aujourdhui=JOUR, **autres)


def test_figer_une_liste_par_indice_et_son_empreinte(tmp_path):
    r = figer(tmp_path)
    assert set(r) == {'prudence', 'rentabilite', 'redressement'}
    cles = set()
    for code, (chemin, empreinte) in r.items():
        assert os.path.basename(chemin) == f'{code}-2026-12-31.json'
        with open(chemin, 'rb') as f:
            contenu = f.read()
        assert hashlib.sha256(contenu).hexdigest() == empreinte
        l = json.loads(contenu)
        assert (l['indice'], l['date'], l['depart']) == (code, '2026-12-31', '2026-12-31') and re.fullmatch(r'[0-9a-f]{32}', l['cle']) and 5 <= len(l['societes']) <= 30
        cles.add(l['cle'])
    assert len(cles) == 3  # une clé au hasard par indice


def test_l_empreinte_est_stable_et_sensible(tmp_path):
    c = im.choisir(foule(), JOUR)
    a, b = (im.figer(c, tmp_path / n, aujourdhui=JOUR, cle=lambda: CLE) for n in 'ab')
    assert {k: v[1] for k, v in a.items()} == {k: v[1] for k, v in b.items()}
    d = im.figer(c, tmp_path / 'd', aujourdhui=JOUR)
    assert all(a[k][1] != d[k][1] for k in a)  # une autre clé
    e = im.figer(im.choisir(foule(PRU0=dict(ca_m=5000.0, cours=20.01)), JOUR), tmp_path / 'e', aujourdhui=JOUR, cle=lambda: CLE)
    assert a['prudence'][1] != e['prudence'][1]  # un centime
    with open(a['prudence'][0], 'rb') as f:
        contenu = f.read()
    assert im.empreinte(contenu) == a['prudence'][1] and im.empreinte(contenu + b'\n') != a['prudence'][1] and im.empreinte(contenu.replace(b'PRU0', b'PRU9')) != a['prudence'][1]


def test_figer_jamais_deux_fois(tmp_path):
    figer(tmp_path)
    with pytest.raises(im.Refus, match='existe déjà'):
        figer(tmp_path)
    os.remove(tmp_path / 'prive' / 'prudence-2026-12-31.json')
    with pytest.raises(im.Refus, match='existe déjà'):
        figer(tmp_path)
    assert not (tmp_path / 'prive' / 'prudence-2026-12-31.json').exists()  # les trois, ou rien


def test_figer_hors_du_depot_public(tmp_path):
    c = im.choisir(foule(), JOUR)
    copie = tmp_path / 'copie'
    (copie / 'indice').mkdir(parents=True)
    (copie / 'comptes-us.json').write_text('{}')
    os.symlink(copie, tmp_path / 'lien')
    for dossier in (os.path.join(RACINE, 'listes'), RACINE, copie / 'x' / 'y', tmp_path / 'lien'):
        with pytest.raises(im.Refus, match='dépôt public'):
            im.figer(c, dossier, aujourdhui=JOUR)
    assert not os.path.exists(os.path.join(RACINE, 'listes')) and not (copie / 'x').exists()


def test_figer_le_jour_meme_et_le_dernier_jour_de_bourse(tmp_path):
    c = im.choisir(foule(), JOUR)
    with pytest.raises(im.Refus, match='jour même'):
        im.figer(c, tmp_path / 'prive', aujourdhui=date(2027, 1, 2))
    c = im.choisir(foule(), date(2026, 12, 29))
    with pytest.raises(im.Refus, match='dernier jour de bourse'):
        im.figer(c, tmp_path / 'prive', aujourdhui=date(2026, 12, 29))
    r = im.figer(c, tmp_path / 'prive', essai=True, aujourdhui=date(2026, 12, 29))
    with open(r['prudence'][0]) as f:
        assert json.load(f)['essai'] is True


def test_publier_ni_liste_ni_cle_ni_symbole(tmp_path):
    r = figer(tmp_path)
    sortie = tmp_path / 'indices-methodes.json'
    im.publier(tmp_path / 'prive', JOUR, sortie)
    texte = sortie.read_text()
    p = json.loads(texte)
    assert p['format'] == 1 and p['colonnes'] == ['date', 'niveau', 'societes', 'cloturesAnciennes']
    assert [i['nom'] for i in p['indices']] == ['Fundlib Prudence', 'Fundlib Rentabilité', 'Fundlib Redressement']
    for i in p['indices']:
        chemin, empreinte = r[i['code']]
        with open(chemin) as f:
            liste = json.load(f)
        assert i['calcule'] and i['regles'] and i['depart'] == '2026-12-31' and i['base'] == 100
        assert i['niveaux'] == [] and i['mois_sans_niveau'] == []
        assert i['listes'] == [{'date': '2026-12-31', 'clotures': {'de': '2026-11-27', 'a': '2026-11-27'}, 'societes': len(liste['societes']), 'empreinte': empreinte}]
        assert liste['cle'] not in texte
        for x in liste['societes']:
            assert not re.search(rf'\b({x["symbole"]}|{x["nom"]}|{x["cik"]})\b', texte)


def test_rien_d_inattendu_dans_le_fichier_public():
    """Tout texte publié est une phrase fixe du programme, une date ou une empreinte : ni une clé, ni un symbole ne passe."""
    p = {'indices': [{'code': 'prudence', 'nom': 'Fundlib Prudence', 'listes': [{'date': '2026-12-31', 'empreinte': 'a' * 64, 'societes': 10}]}]}
    im.controler_public(p)
    for ajout in ({'methode': 'AAA'}, {'regles': ['AAA']}, {'nom': CLE}, {'cle': 1}, {'AAA': 1}, {'niveaux': [['2026-12-31', 100, 'AAA']]}, {'niveaux': [[float('nan')]]}):
        with pytest.raises(im.Refus, match='fichier public'):
            im.controler_public({**p, **ajout})


def test_publier_ne_reecrit_jamais(tmp_path):
    figer(tmp_path)
    sortie = tmp_path / 'indices-methodes.json'
    im.publier(tmp_path / 'prive', JOUR, sortie)
    avant = sortie.read_bytes()
    im.publier(tmp_path / 'prive', JOUR, sortie)
    assert sortie.read_bytes() == avant
    for f in (tmp_path / 'prive').iterdir():
        f.unlink()
    figer(tmp_path)  # d'autres clés
    with pytest.raises(im.Refus, match='déjà publiée'):
        im.publier(tmp_path / 'prive', JOUR, sortie)
    assert sortie.read_bytes() == avant


def test_publier_les_annees_suivantes_sans_changer_les_regles(tmp_path, monkeypatch):
    figer(tmp_path)
    sortie = tmp_path / 'indices-methodes.json'
    im.publier(tmp_path / 'prive', JOUR, sortie)
    d, fin = foule(), date(2027, 12, 31)
    d['comptes']['prepare_le'] = d['cours']['prepare_le'] = '2027-12-20'
    d['cours']['seance'] = '2027-11-30'
    for s in d['comptes']['societes'].values():
        s['exercices'][0][0] = '2027-06-30'
    for l in d['cours']['societes'].values():
        l[0] = '2027-11-30'
    im.figer(im.choisir(d, fin), tmp_path / 'prive', aujourdhui=fin)
    regles = im.INDICES['prudence']['regles']
    monkeypatch.setitem(im.INDICES['prudence'], 'regles', regles + ['Une règle de plus.'])
    with pytest.raises(im.Refus, match='nouvel indice'):
        im.publier(tmp_path / 'prive', fin, sortie)
    monkeypatch.setitem(im.INDICES['prudence'], 'regles', regles)
    im.publier(tmp_path / 'prive', fin, sortie)
    assert [[l['date'] for l in i['listes']] for i in json.loads(sortie.read_text())['indices']] == [['2026-12-31', '2027-12-31']] * 3


def test_publier_ni_un_essai_ni_une_liste_absente(tmp_path):
    figer(tmp_path, essai=True)
    im.publier(tmp_path / 'prive', JOUR, tmp_path / 'essai.json')
    with pytest.raises(im.Refus, match='essai'):
        im.publier(tmp_path / 'prive', JOUR, im.SORTIE)
    os.remove(tmp_path / 'prive' / 'redressement-2026-12-31.json')
    with pytest.raises(im.Refus, match='redressement-2026-12-31.json'):
        im.publier(tmp_path / 'prive', JOUR, tmp_path / 'essai.json')


def test_verifier(tmp_path):
    r = figer(tmp_path)
    sortie = tmp_path / 'indices-methodes.json'
    im.publier(tmp_path / 'prive', JOUR, sortie)
    chemin = r['prudence'][0]
    assert im.main(['verifier', chemin, '--publie', str(sortie)]) == 0
    with open(chemin) as f:
        texte = f.read()
    with open(chemin, 'w') as f:
        f.write(texte.replace('PRU3', 'PRU9'))
    assert im.main(['verifier', chemin, '--publie', str(sortie)]) == 1


# --- Le niveau ----------------------------------------------------------------------------------------------------------

FIN = date(2027, 1, 29)  # la dernière séance de janvier 2027
NOVEMBRE, DECEMBRE, JANVIER = '2026-11-27', '2026-12-31', '2027-01-29'


def seance_moins(jour, n):
    jour = date.fromisoformat(jour)
    for _ in range(n):
        jour = px.seance_avant(jour, FERMES)
    return jour.isoformat()


def liste(*societes, depart=DECEMBRE):
    return {'indice': 'prudence', 'depart': depart, 'societes': [{'symbole': s, 'nom': f'Societe {s}', 'cik': 1000 + i, 'cours': 20.0, 'date_cours': NOVEMBRE} for i, s in enumerate(societes)]}


def suite(*points, cusip='000000001', nom='SOCIETE COM'):
    """La série d'un titre : la clôture qui a servi à la liste, puis celles données (jour, cours, et le numéro du titre s'il change)."""
    return [px.Cloture(NOVEMBRE, 20.0, cusip, nom)] + [px.Cloture(p[0], float(p[1]), p[2] if len(p) > 2 else cusip, p[3] if len(p) > 3 else nom) for p in points]


def niveau(l, series, seance=FIN, evenements=(), **autres):
    return im.niveau(l, series, seance, FERMES, evenements, **autres)


def test_niveau_parts_egales():
    l = liste('AAA', 'BBB')
    series = {'AAA': suite((DECEMBRE, 20), (JANVIER, 22)), 'BBB': suite((DECEMBRE, 25), (JANVIER, 25))}
    assert niveau(l, series, JOUR)['niveau'] == 100
    r = niveau(l, series)
    assert r['niveau'] == 105 and r['societes'] == 2  # +10 % et 0 %, moitié-moitié, quels que soient les cours de départ
    assert r['poids'] == {'AAA': pytest.approx(55 / 105), 'BBB': pytest.approx(50 / 105)}


def test_niveau_une_annee_de_plus_part_du_niveau_atteint():
    series = {'AAA': suite((DECEMBRE, 20), (JANVIER, 22))}
    assert niveau(liste('AAA'), series, base=132.5)['niveau'] == pytest.approx(145.75)


AVRIL = '2027-04-30'


@pytest.mark.parametrize('n, publie, anciennes', [(0, True, 0), (3, True, 0), (10, True, 0), (11, True, 1), (60, True, 1), (61, False, None)])
def test_niveau_titre_sans_cloture_depuis_n_seances(n, publie, anciennes):
    """Soixante séances au plus ; au-delà de dix, la clôture compte, et son âge se dit."""
    series = {'AAA': suite((DECEMBRE, 20), (seance_moins(AVRIL, n), 22)), 'BBB': suite((DECEMBRE, 20), (AVRIL, 20))}
    if publie:
        r = niveau(liste('AAA', 'BBB'), series, date(2027, 4, 30))
        assert r['niveau'] == 105 and r['clotures_anciennes'] == anciennes and r['ages'] == ({'AAA': n} if n else {})
    else:
        with pytest.raises(im.Refus, match='AAA.*60 séances'):
            niveau(liste('AAA', 'BBB'), series, date(2027, 4, 30))


@pytest.mark.parametrize('n', [3, 11, 22])
def test_niveau_depart_sur_une_cloture_d_avant(n):
    """La clôture qui a servi à la liste a 60 jours au plus : le 100 du départ ne manque jamais faute de clôture."""
    series = {'AAA': suite((seance_moins(DECEMBRE, n), 20), (JANVIER, 22)), 'BBB': suite((JANVIER, 20))}
    r = niveau(liste('AAA', 'BBB'), series, JOUR)
    assert (r['niveau'], r['societes'], r['clotures_anciennes']) == (100, 2, 1 + (n > 10))
    assert niveau(liste('AAA', 'BBB'), series)['niveau'] == 105


def test_niveau_rachat_sortie_au_dernier_cours_part_repartie():
    """AAA, rachetée le 15 janvier, vaut 30 ce jour-là ; BBB et CCC valent 20 et 15. Sa part va aux deux autres, selon ce qu'elles valent."""
    l, milieu = liste('AAA', 'BBB', 'CCC'), '2027-01-15'
    series = {'AAA': suite((DECEMBRE, 20), ('2027-01-13', 30)), 'BBB': suite((DECEMBRE, 20), (milieu, 20), (JANVIER, 24)), 'CCC': suite((DECEMBRE, 20), (milieu, 15), (JANVIER, 15))}
    sortie = [{'symbole': 'AAA', 'type': 'sortie', 'date': milieu, 'raison': 'rachetée', 'source': '8-K'}]
    r = niveau(l, series, evenements=sortie)
    # au 15 janvier : 50 + 33,33 + 25 = 108,33 ; ces 50 vont aux deux autres, qui gardent leurs proportions (20 et 15) ; puis BBB prend 20 %
    assert r['niveau'] == pytest.approx((50 + 100 / 3 + 25) * (20 / 35 * 1.2 + 15 / 35), abs=1e-3)
    assert r['societes'] == 2 and set(r['poids']) == {'BBB', 'CCC'} and sum(r['poids'].values()) == pytest.approx(1) and r['sorties'] == ['AAA']
    # tant que sa sortie n'est pas inscrite, elle garde son dernier cours, et son âge se voit : rien ne se suppose
    r = niveau(l, series)
    assert r['societes'] == 3 and r['ages'] == {'AAA': 11} and r['clotures_anciennes'] == 1 and r['niveau'] == pytest.approx(50 + 40 + 25, abs=1e-3)


def test_niveau_deux_sorties_le_meme_jour_l_ordre_ne_compte_pas():
    series = {s: suite((DECEMBRE, 20), ('2027-01-14', c), (JANVIER, c)) for s, c in (('AAA', 30), ('BBB', 15), ('CCC', 20), ('DDD', 35))}
    e = [{'symbole': s, 'type': 'sortie', 'date': '2027-01-14', 'raison': 'rachetée', 'source': '8-K'} for s in ('AAA', 'BBB')]
    a, b = niveau(liste(*series), series, evenements=e), niveau(liste(*series), series, evenements=e[::-1])
    assert a == b and a['niveau'] == 125 and sum(a['poids'].values()) == pytest.approx(1)  # rien n'a bougé depuis : la valeur est gardée


def test_niveau_sortie_avant_le_depart():
    """Rachetée entre la clôture qui a servi à la choisir et le 31/12 : elle n'entre pas, les autres se partagent les 100."""
    series = {'AAA': suite(('2026-12-10', 30)), 'BBB': suite((DECEMBRE, 20), (JANVIER, 21))}
    r = niveau(liste('AAA', 'BBB'), series, evenements=[{'symbole': 'AAA', 'type': 'sortie', 'date': '2026-12-11', 'raison': 'rachetée', 'source': '8-K'}])
    assert r['niveau'] == 105 and r['societes'] == 1


def test_niveau_toutes_sorties():
    with pytest.raises(im.Refus, match='plus aucune société'):
        niveau(liste('AAA'), {'AAA': suite((DECEMBRE, 20), ('2027-01-14', 30))}, evenements=[{'symbole': 'AAA', 'type': 'sortie', 'date': '2027-01-14', 'raison': 'x', 'source': 'y'}])


SAUT = {'AAA': suite((DECEMBRE, 20), ('2027-01-12', 21), ('2027-01-13', 10.5), (JANVIER, 11)), 'BBB': suite((DECEMBRE, 20), (JANVIER, 20))}


def test_niveau_variation_inexplicable_refusee():
    with pytest.raises(im.Refus, match='AAA.*2027-01-12.*2027-01-13'):
        niveau(liste('AAA', 'BBB'), SAUT)


def test_niveau_division_inscrite():
    e = {'symbole': 'AAA', 'type': 'division', 'date': '2027-01-13', 'rapport': 2, 'source': '8-K du 04/01/2027'}
    r = niveau(liste('AAA', 'BBB'), SAUT, evenements=[e])
    assert r['niveau'] == 105 and r['divisions'] == {'AAA': 2}  # 20 puis 2 × 11
    with pytest.raises(im.Refus, match='AAA.*ne va pas avec'):
        niveau(liste('AAA', 'BBB'), SAUT, evenements=[{**e, 'rapport': 10}])


def test_niveau_petite_division_inscrite_sans_saut():
    """5 pour 4 : le cours perd 20 %, ce qui ne se voit pas ; inscrite, elle compte quand même. D'avant le départ, elle ne compte pas."""
    series = {'AAA': suite((DECEMBRE, 20), ('2027-01-13', 16), (JANVIER, 16))}
    e = {'symbole': 'AAA', 'type': 'division', 'date': '2027-01-13', 'rapport': 1.25, 'source': '8-K'}
    assert niveau(liste('AAA'), series, evenements=[e])['niveau'] == 100
    assert niveau(liste('AAA'), series, evenements=[{**e, 'date': '2026-12-15'}])['niveau'] == 80


def test_niveau_regroupement():
    """Un regroupement change le numéro du titre : dix actions en font une."""
    series = {'AAA': suite((DECEMBRE, 2), ('2027-01-13', 20, '000000002'), (JANVIER, 22, '000000002'))}
    series['AAA'][0] = series['AAA'][0]._replace(cours=2.0)
    l = liste('AAA')
    l['societes'][0]['cours'] = 2.0
    with pytest.raises(im.Refus, match='AAA'):
        niveau(l, series)
    assert niveau(l, series, evenements=[{'symbole': 'AAA', 'type': 'division', 'date': '2027-01-13', 'rapport': 0.1, 'source': '8-K'}])['niveau'] == pytest.approx(110)


def test_niveau_vrai_mouvement_relu():
    e = {'symbole': 'AAA', 'type': 'relu', 'date': '2027-01-13', 'raison': 'résultats', 'source': '8-K'}
    assert niveau(liste('AAA', 'BBB'), SAUT, evenements=[e])['niveau'] == 77.5
    with pytest.raises(im.Refus):
        niveau(liste('AAA', 'BBB'), SAUT, evenements=[{**e, 'date': '2027-01-20'}])  # relu un autre jour : ce saut-ci ne l'est pas


def rapport(depot, trimestres, garde, forme='10-Q'):
    """Un rapport trimestriel : le nombre moyen d'actions de chaque période, et le nombre en page de garde."""
    faits = {('WeightedAverageNumberOfSharesOutstandingBasic', de, a): n for de, a, n in trimestres}
    faits[(na.GARDE, None, garde[0])] = garde[1]
    return {'depot': depot, 'forme': forme, 'faits': faits}


T4_2025, T3_2026, T4_2026 = ('2025-10-01', '2025-12-31'), ('2026-07-01', '2026-09-30'), ('2026-10-01', '2026-12-31')


def rapports(k, **autres):
    return {'x': rapport('2026-02-05', [(*T4_2025, 100e6)], ('2026-01-30', 100e6)), 'a': rapport('2026-11-05', [(*T3_2026, 100e6)], ('2026-10-30', 100e6)),
            'b': rapport('2027-02-10', [(*T4_2025, 100e6 * k), (*T4_2026, 100e6 * k)], ('2027-02-05', 100e6 * k)), **autres}


def test_niveau_division_lue_dans_les_rapports():
    """Le rapport d'après la division republie les mêmes trimestres à la nouvelle échelle : deux actions pour une, sans rien deviner."""
    r = niveau(liste('AAA', 'BBB'), SAUT, rapports=lambda cik: rapports(2) if cik == 1000 else {})
    assert r['niveau'] == 105 and r['divisions'] == {'AAA': 2}


@pytest.mark.parametrize('lus', [{}, rapports(1), rapports(10), {k: v for k, v in rapports(2).items() if k != 'b'}])
def test_niveau_rapports_qui_ne_prouvent_rien(lus):
    """Pas de rapport d'après, pas de division, ou un rapport qui ne va pas avec le cours : refusé."""
    with pytest.raises(im.Refus, match='AAA'):
        niveau(liste('AAA', 'BBB'), SAUT, rapports=lambda cik: lus)


def test_niveau_deux_sauts_depuis_le_dernier_rapport():
    """Une division d'avant le départ, puis un krach : le rapport suivant ne dit pas lequel des deux sauts est la division."""
    series = {'AAA': suite(('2026-12-10', 20), ('2026-12-11', 10), (DECEMBRE, 10), ('2027-01-13', 5), (JANVIER, 5))}
    with pytest.raises(im.Refus, match='AAA'):
        niveau(liste('AAA'), series, rapports=lambda cik: rapports(2))


def test_niveau_le_symbole_change_de_porteur():
    series = {'AAA': suite((DECEMBRE, 20), (JANVIER, 21, '999999999', 'ZEBRA MINING CORP')), 'BBB': suite((DECEMBRE, 20), (JANVIER, 21, '999999999'))}
    with pytest.raises(im.Refus, match='AAA.*autre titre') as e:
        niveau(liste('AAA', 'BBB'), series)
    assert 'BBB' not in str(e.value)  # un nouveau numéro sous le même nom : la même société


def test_niveau_la_cloture_de_la_liste_doit_se_retrouver():
    series = {'AAA': [px.Cloture(DECEMBRE, 20.0, '1', 'SOCIETE COM'), px.Cloture(JANVIER, 20.0, '1', 'SOCIETE COM')]}
    with pytest.raises(im.Refus, match='AAA.*de la liste'):
        niveau(liste('AAA'), series)


@pytest.mark.parametrize('jour, mot', [(date(2027, 1, 28), 'dernière séance'), (date(2027, 1, 31), 'dernière séance'), (date(2026, 11, 30), 'avant le départ')])
def test_niveau_la_derniere_seance_du_mois_seulement(jour, mot):
    with pytest.raises(im.Refus, match=mot):
        niveau(liste('AAA'), {'AAA': suite((DECEMBRE, 20), (JANVIER, 22))}, jour)


def test_niveau_les_parts_font_toujours_cent_pour_cent():
    h = random.Random(3)
    noms = [f'T{i}' for i in range(12)]
    jours = [seance_moins(JANVIER, n) for n in range(20, -1, -1)]
    series = {s: suite(*[(j, h.uniform(18, 22)) for j in jours]) for s in noms}
    e = []
    for s, j in (('T3', jours[4]), ('T5', jours[4]), ('T9', jours[11])):
        e.append({'symbole': s, 'type': 'sortie', 'date': j, 'raison': 'rachetée', 'source': '8-K'})
        r = niveau(liste(*noms), series, evenements=e)
        assert sum(r['poids'].values()) == pytest.approx(1, abs=1e-12) and len(r['poids']) == r['societes'] == 12 - len(e)
    assert niveau(liste(*noms), series, JOUR)['poids'] == {s: pytest.approx(1 / 12) for s in noms}


# --- Les fichiers de la SEC et les événements -------------------------------------------------------------------------------

def test_le_fichier_qui_porte_une_seance():
    """La clôture du 31/12/2026 est sur la ligne du 4 janvier : dans le premier fichier de janvier, publié à la fin du mois."""
    noms = {j: im.fichier_de(date.fromisoformat(j), FERMES) for j in ('2026-12-14', '2026-12-15', '2026-12-30', '2026-12-31', '2027-01-14', '2027-01-15', '2027-01-29')}
    assert noms == {'2026-12-14': 'cnsfails202612a', '2026-12-15': 'cnsfails202612b', '2026-12-30': 'cnsfails202612b', '2026-12-31': 'cnsfails202701a',
                    '2027-01-14': 'cnsfails202701a', '2027-01-15': 'cnsfails202701b', '2027-01-29': 'cnsfails202702a'}


def ecrire_fichiers(dossier, sauf=()):
    """De vrais fichiers de la SEC en petit : une ligne par clôture, datée du jour de livraison."""
    lignes = {}
    jour, dernier = date(2026, 11, 16), date(2027, 2, 12)
    while jour < dernier:
        if jour.weekday() < 5 and jour.isoformat() not in FERMES[0]:
            nom = f'cnsfails{jour:%Y%m}{"a" if jour.day <= 15 else "b"}'
            lignes.setdefault(nom, []).append(f'{jour:%Y%m%d}|000000001|AAA|10|SOCIETE COM|{20 if px.seance_avant(jour, FERMES) < FIN else 22}')
        jour += timedelta(days=1)
    dossier.mkdir()
    for nom, l in lignes.items():
        if nom not in sauf:
            with zipfile.ZipFile(dossier / f'{nom}.zip', 'w') as z:
                z.writestr(nom, '\r\n'.join([px.EN_TETE, *l, f'Trailer record count {len(l)}', 'Trailer total quantity of shares 1']))


def test_niveau_en_entier_depuis_les_fichiers(tmp_path, capsys):
    ecrire_fichiers(tmp_path / 'sec')
    chemin = tmp_path / 'liste.json'
    chemin.write_text(json.dumps(liste('AAA')))
    assert im.main(['niveau', str(chemin), '--seance', JANVIER, '--clotures', str(tmp_path / 'sec')]) == 0
    assert json.loads(capsys.readouterr().out)['niveau'] == 110


@pytest.mark.parametrize('sauf, seance', [('cnsfails202701a', DECEMBRE), ('cnsfails202702a', JANVIER), ('cnsfails202612b', JANVIER), ('cnsfails202701b', JANVIER)])
def test_niveau_seance_manquante(tmp_path, capsys, sauf, seance):
    """Le fichier de la séance n'est pas encore paru, ou manque : toutes les clôtures dateraient d'avant sans que rien ne le dise."""
    ecrire_fichiers(tmp_path / 'sec', sauf=(sauf,))
    chemin = tmp_path / 'liste.json'
    chemin.write_text(json.dumps(liste('AAA')))
    commande = ['niveau', str(chemin), '--seance', seance, '--clotures', str(tmp_path / 'sec')]
    assert im.main(commande) == 1 and sauf in capsys.readouterr().out
    assert im.main(commande + ['--fichier-absent', sauf]) == 1  # autour de la séance ou du départ : même dit absent, pas de niveau


def test_niveau_un_fichier_que_la_sec_n_a_pas_publie(tmp_path, capsys):
    """Loin de la séance et du départ, il peut manquer, mais il faut le dire : un fichier oublié donnerait un autre niveau sans bruit."""
    ecrire_fichiers(tmp_path / 'sec', sauf=('cnsfails202612a',))
    chemin = tmp_path / 'liste.json'
    chemin.write_text(json.dumps(liste('AAA')))
    commande = ['niveau', str(chemin), '--seance', JANVIER, '--clotures', str(tmp_path / 'sec')]
    assert im.main(commande) == 1 and 'cnsfails202612a' in capsys.readouterr().out
    assert im.main(commande + ['--fichier-absent', 'cnsfails202612a']) == 0 and json.loads(capsys.readouterr().out)['niveau'] == 110


@pytest.mark.parametrize('champs, mot', [({'symbole': 'ZZZ'}, 'ZZZ'), ({'type': 'rachat'}, 'type'), ({'date': '15/01/2027'}, 'date'), ({'source': ' '}, 'source'),
                                         ({'type': 'division'}, 'rapport'), ({'type': 'division', 'rapport': 1}, 'rapport'), ({'type': 'division', 'rapport': -2}, 'rapport')])
def test_evenements_mal_ecrits(tmp_path, champs, mot):
    f = tmp_path / 'e.json'
    f.write_text(json.dumps([{'symbole': 'AAA', 'type': 'sortie', 'date': '2027-01-15', 'raison': 'rachetée', 'source': '8-K', **champs}]))
    with pytest.raises(im.Refus, match=mot):
        im.lire_evenements(f, liste('AAA'))


# --- Inscrire un niveau -----------------------------------------------------------------------------------------------------

def jours_de(*mois):
    return [im.derniere_seance_du_mois(date.fromisoformat(f'{m}-01'), FERMES) for m in mois]


def publie(tmp_path):
    """(octets de la liste Prudence, chemin du fichier public) après figer et publier."""
    r = figer(tmp_path)
    sortie = tmp_path / 'indices-methodes.json'
    im.publier(tmp_path / 'prive', JOUR, sortie)
    with open(r['prudence'][0], 'rb') as f:
        return f.read(), sortie


def inscrire(octets, sortie, jour, valeur=100, societes=8, anciennes=1, sans_niveau=()):
    """Avec un niveau tout fait, qui dit de quelle base il est parti."""
    bases = []
    def calculer(liste, base):
        bases.append(base)
        return {'niveau': valeur, 'societes': societes, 'clotures_anciennes': anciennes, 'poids': {'PRU0': 1.0}}
    im.ecrire_publie(im.inscrire(octets, im.lire_publie(sortie), jour, calculer, sans_niveau), sortie)
    return bases[0]


def niveaux(sortie, code='prudence'):
    return next(i for i in json.loads(sortie.read_text())['indices'] if i['code'] == code)


def test_inscrire_un_niveau_apres_l_autre(tmp_path):
    octets, sortie = publie(tmp_path)
    for (jour, valeur) in zip(jours_de('2026-12', '2027-01', '2027-02'), (100, 101.2345, 99.5)):
        assert inscrire(octets, sortie, jour, valeur) == 100
    i = niveaux(sortie)
    assert i['niveaux'] == [['2026-12-31', 100, 8, 1], ['2027-01-29', 101.2345, 8, 1], ['2027-02-26', 99.5, 8, 1]] and i['mois_sans_niveau'] == []
    assert niveaux(sortie, 'rentabilite')['niveaux'] == []  # un indice à la fois
    texte = sortie.read_text()
    assert '["2027-01-29", 101.2345, 8, 1]' in texte and 'PRU' not in texte  # un niveau par ligne ; ni symbole ni poids


def test_inscrire_ne_reecrit_rien(tmp_path):
    octets, sortie = publie(tmp_path)
    dec, jan, fev = jours_de('2026-12', '2027-01', '2027-02')
    inscrire(octets, sortie, dec)
    inscrire(octets, sortie, jan, 101)
    inscrire(octets, sortie, fev, 102)
    avant = sortie.read_bytes()
    for jour, mot in ((fev, 'déjà publié'), (jan, 'déjà publié'), (dec, 'déjà publié')):
        with pytest.raises(im.Refus, match=mot):
            inscrire(octets, sortie, jour, 50)
    assert sortie.read_bytes() == avant


def test_inscrire_jamais_avant_le_dernier_ni_un_trou_sans_le_dire(tmp_path):
    octets, sortie = publie(tmp_path)
    dec, jan, fev, mars, avril, mai = jours_de('2026-12', '2027-01', '2027-02', '2027-03', '2027-04', '2027-05')
    with pytest.raises(im.Refus, match='départ'):
        inscrire(octets, sortie, jan)  # le 100 d'abord
    with pytest.raises(im.Refus, match='départ'):
        inscrire(octets, sortie, jan, sans_niveau=['2026-12'])
    inscrire(octets, sortie, dec)
    avant = sortie.read_bytes()
    for dits in ((), ('2027-01',), ('2027-01', '2027-02', '2027-03'), ('2027-02', '2027-04')):
        with pytest.raises(im.Refus, match='2027-01, 2027-02'):
            inscrire(octets, sortie, mars, sans_niveau=dits)
    assert sortie.read_bytes() == avant
    inscrire(octets, sortie, mars, 103, sans_niveau=('2027-02', '2027-01'))
    assert niveaux(sortie)['mois_sans_niveau'] == ['2027-01', '2027-02']
    with pytest.raises(im.Refus, match='avant le dernier'):
        inscrire(octets, sortie, fev, 101)  # un mois dit sans niveau le reste
    with pytest.raises(im.Refus, match='aucun mois'):
        inscrire(octets, sortie, avril, 104, sans_niveau=('2027-03',))
    inscrire(octets, sortie, mai, 104, sans_niveau=('2027-04',))
    assert niveaux(sortie)['mois_sans_niveau'] == ['2027-01', '2027-02', '2027-04']


def test_inscrire_avec_la_liste_en_vigueur_seulement(tmp_path):
    octets, sortie = publie(tmp_path)
    dec, = jours_de('2026-12')
    with pytest.raises(im.Refus, match="n'est pas la liste"):
        inscrire(octets.replace(b'PRU0', b'PRU9'), sortie, dec)
    with open(tmp_path / 'prive' / 'redressement-2026-12-31.json', 'rb') as f:
        autre = json.loads(f.read())
    with pytest.raises(im.Refus, match="n'est pas la liste"):
        inscrire(json.dumps({**autre, 'indice': 'prudence'}).encode(), sortie, dec)
    with pytest.raises(im.Refus, match='indice inconnu'):
        inscrire(json.dumps({**autre, 'indice': 'sante'}).encode(), sortie, dec)


def test_inscrire_la_deuxieme_annee(tmp_path):
    """Le 31/12/2027 se calcule encore avec l'ancienne liste ; la nouvelle part ensuite du niveau atteint ce jour-là."""
    octets, sortie = publie(tmp_path)
    p = im.lire_publie(sortie)
    neuve = octets.replace(b'"date": "2026-12-31"', b'"date": "2027-12-31"').replace(b'"depart": "2026-12-31"', b'"depart": "2027-12-31"')
    for i in p['indices']:
        i['listes'].append({**i['listes'][0], 'date': '2027-12-31', 'empreinte': im.empreinte(neuve)})
    im.ecrire_publie(p, sortie)
    dec, dec2 = jours_de('2026-12', '2027-12')
    inscrire(octets, sortie, dec)
    onze = [f'2027-{m:02}' for m in range(1, 12)]
    with pytest.raises(im.Refus, match="n'est pas la liste"):
        inscrire(neuve, sortie, dec2, sans_niveau=onze)
    assert inscrire(octets, sortie, dec2, 131.5, sans_niveau=onze) == 100
    janvier = date(2028, 1, 31)
    with pytest.raises(im.Refus, match="n'est pas la liste"):
        inscrire(octets, sortie, janvier)
    assert inscrire(neuve, sortie, janvier, 140) == 131.5


def test_inscrire_sans_le_niveau_du_changement_de_liste(tmp_path):
    octets, sortie = publie(tmp_path)
    p = im.lire_publie(sortie)
    neuve = octets.replace(b'"2026-12-31",\n "depart": "2026-12-31"', b'"2027-12-31",\n "depart": "2027-12-31"')
    for i in p['indices']:
        i['listes'].append({**i['listes'][0], 'date': '2027-12-31', 'empreinte': im.empreinte(neuve)})
    im.ecrire_publie(p, sortie)
    inscrire(octets, sortie, JOUR)
    with pytest.raises(im.Refus, match='2027-12-31'):
        inscrire(neuve, sortie, date(2028, 1, 31), sans_niveau=[f'2027-{m:02}' for m in range(1, 13)])


ABIMES = {
    'format': lambda p: p.update(format=2), 'colonnes': lambda p: p['colonnes'].reverse(), 'un indice de moins': lambda p: p['indices'].pop(),
    'ordre': lambda p: p['indices'][0]['niveaux'].reverse(), 'deux lignes échangées': lambda p: p['indices'][0]['niveaux'].insert(1, p['indices'][0]['niveaux'].pop(2)), 'double': lambda p: p['indices'][0]['niveaux'].append(p['indices'][0]['niveaux'][-1]),
    'départ autre que 100': lambda p: p['indices'][0]['niveaux'][0].__setitem__(1, 99), 'trou': lambda p: p['indices'][0]['niveaux'].pop(1),
    'mois en trop': lambda p: p['indices'][0]['mois_sans_niveau'].append('2027-01'), 'niveau négatif': lambda p: p['indices'][0]['niveaux'][1].__setitem__(1, -1),
    'niveau en texte': lambda p: p['indices'][0]['niveaux'][1].__setitem__(1, '101'), 'aucune société': lambda p: p['indices'][0]['niveaux'][1].__setitem__(2, 0),
    'plus d\'anciennes que de sociétés': lambda p: p['indices'][0]['niveaux'][1].__setitem__(3, 9), 'colonne de moins': lambda p: p['indices'][0]['niveaux'][1].pop(),
    'règle': lambda p: p['indices'][0]['regles'].pop(), 'symbole': lambda p: p['indices'][1].update(nom='AAA'), 'liste sans date': lambda p: p['indices'][2]['listes'][0].pop('date'),
    'base': lambda p: p['indices'][0].update(base=1000)}


@pytest.mark.parametrize('quoi', ABIMES)
def test_le_fichier_entier_est_relu_avant_d_ecrire(tmp_path, quoi):
    """Abîmé où que ce soit, même loin de la ligne ajoutée : rien ne s'écrit."""
    octets, sortie = publie(tmp_path)
    *publies, mai = jours_de('2026-12', '2027-01', '2027-02', '2027-03', '2027-04', '2027-05')
    for jour in publies:
        inscrire(octets, sortie, jour)
    p = json.loads(sortie.read_text())
    ABIMES[quoi](p)
    sortie.write_text(json.dumps(p))
    avant = sortie.read_bytes()
    with pytest.raises(im.Refus):
        inscrire(octets, sortie, mai)
    with pytest.raises(im.Refus):
        im.publier(tmp_path / 'prive', JOUR, sortie)
    with pytest.raises(im.Refus):
        im.ecrire_publie(p, sortie)
    assert sortie.read_bytes() == avant


def test_un_fichier_public_coupe(tmp_path):
    octets, sortie = publie(tmp_path)
    sortie.write_text(sortie.read_text()[:500])
    with pytest.raises(im.Refus, match='illisible'):
        inscrire(octets, sortie, JOUR)
    with pytest.raises(im.Refus, match='absent'):
        im.lire_publie(tmp_path / 'rien.json')


def test_inscrire_en_entier_depuis_les_fichiers(tmp_path, capsys):
    """De la liste figée au fichier public, avec des fichiers de la SEC ; le journal ne nomme aucune société."""
    ecrire_fichiers(tmp_path / 'sec')
    octets, sortie = publie(tmp_path)
    une = json.dumps({**json.loads(octets), 'societes': [{'symbole': 'AAA', 'nom': 'Societe AAA', 'cik': 1, 'cours': 20.0, 'date_cours': NOVEMBRE}]}).encode()
    p = im.lire_publie(sortie)
    p['indices'][0]['listes'][0].update(societes=1, empreinte=im.empreinte(une))
    im.ecrire_publie(p, sortie)
    (tmp_path / 'une.json').write_bytes(une)
    commande = ['inscrire', str(tmp_path / 'une.json'), '--clotures', str(tmp_path / 'sec'), '--sortie', str(sortie), '--seance']
    assert im.main(commande + [DECEMBRE]) == 0 and im.main(commande + [JANVIER]) == 0
    dit = capsys.readouterr().out
    assert niveaux(sortie)['niveaux'] == [[DECEMBRE, 100, 1, 0], [JANVIER, 110, 1, 0]] and 'AAA' not in dit and '110' in dit
    assert im.main(commande + [JANVIER]) == 1 and 'déjà publié' in capsys.readouterr().out
    assert im.main(commande + ['2027-02-10']) == 1 and 'dernière séance' in capsys.readouterr().out


# --- La ligne de commande ---------------------------------------------------------------------------------------------------

def test_de_choisir_a_verifier_sans_montrer_un_symbole(tmp_path, monkeypatch, capsys):
    """Le journal d'un robot public est public : les commandes d'avant la publication ne disent que des nombres."""
    monkeypatch.setattr(im, 'charger', lambda: foule())
    monkeypatch.setattr(im, 'date_du_jour', lambda: JOUR)
    prive, sortie = str(tmp_path / 'prive'), str(tmp_path / 'p.json')
    assert im.main(['choisir', '--jour', '2026-12-31']) == 0
    assert im.main(['figer', prive]) == 0
    assert im.main(['publier', prive, '--sortie', sortie]) == 0
    assert im.main(['verifier', os.path.join(prive, 'rentabilite-2026-12-31.json'), '--publie', sortie]) == 0
    dit = capsys.readouterr().out
    assert 'Fundlib Prudence : 8 sociétés' in dit and not re.search(r'\b(PRU|QX)\d', dit)
    assert im.main(['figer', prive]) == 1 and 'existe déjà' in capsys.readouterr().out


def test_les_vrais_fichiers_du_depot_se_lisent():
    d = im.charger()
    assert set(d['empreintes']) == {*im.FICHIERS, im.PROGRAMME} and all(re.fullmatch('[0-9a-f]{64}', x) for x in d['empreintes'].values())
    assert d['comptes']['societes'] and d['cours']['societes'] and d['societes']['societes'] and d['secteurs_base']
