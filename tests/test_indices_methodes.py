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
            'societes': {'societes': listees}, 'secteurs_base': {}, 'empreintes': {'comptes-us.json': 'a' * 64, im.METHODE: 'b' * 64}}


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


def test_au_moins_cinquante_et_au_moins_cent():
    """Les comptes écrivent 50 et 100 pour « au moins » : au seuil haut, une société passe, et deux sociétés y sont à égalité."""
    assert symboles(donnees(AAA=dict(couverture_fdr=50.0)), 'prudence') == ['AAA']
    d = donnees(AAA=dict(roc_greenblatt=100.0, ca_m=10.0), BBB=dict(roc_greenblatt=100.0, ca_m=20.0), CCC=dict(roc_greenblatt=99.0))
    s = im.choisir(d, JOUR)['indices']['rentabilite']['societes']
    assert [(x['symbole'], x['rang_rentabilite']) for x in s] == [('BBB', 1), ('AAA', 1), ('CCC', 3)]


# --- Les refus et les avertissements ----------------------------------------------------------------------------------------

def test_jamais_de_passe_reconstitue():
    with pytest.raises(im.Refus, match='passé'):
        im.choisir(donnees(AAA={}), date(2026, 12, 23))


@pytest.mark.parametrize('fichier, champ, quand, mot', [('comptes', 'prepare_le', '2026-07-01', 'comptes'), ('cours', 'seance', '2026-10-01', 'clôtures')])
def test_fichiers_trop_vieux(fichier, champ, quand, mot):
    d = donnees(AAA={})
    d[fichier][champ] = quand
    with pytest.raises(im.Refus, match=mot):
        im.choisir(d, JOUR)


def test_les_bornes():
    assert im.hors_bornes(im.choisir(foule(), JOUR)) == {}
    peu = im.hors_bornes(im.choisir(donnees(AAA={}), JOUR))
    assert set(peu) == {'prudence', 'rentabilite', 'redressement'} and all('sociétés comparées' in p[0] for p in peu.values())
    trop = im.hors_bornes(im.choisir(foule(**{f'TROP{i}': dict(secteur='Finance') for i in range(120)}), JOUR))
    assert set(trop) == {'prudence', 'redressement'}


def test_une_colonne_qui_se_vide_se_voit():
    """Zéro société dans Prudence se peut, si les cours sont hauts ; zéro parce qu'une colonne est vide ne doit pas passer pour cela."""
    d = foule()
    k = COLONNES.index('benefice_10')
    for s in d['comptes']['societes'].values():
        s['exercices'][0][k] = None
    points = im.hors_bornes(im.choisir(d, JOUR))
    assert set(points) == {'prudence'} and 'benefice_10' in points['prudence'][0]


@pytest.mark.parametrize('n, dit', [(0, 'aucune société'), (1, '90%'), (4, '60%'), (5, None), (30, None)])
def test_tres_peu_de_societes_se_dit(n, dit):
    assert (im.peu_de_societes(n) is None) if dit is None else dit in im.peu_de_societes(n)


# --- Figer, publier, vérifier ---------------------------------------------------------------------------------------------

def figer(tmp_path, d=None, **autres):
    figees, refuses = im.figer(im.choisir(d or foule(), JOUR), tmp_path / 'prive', aujourdhui=JOUR, **autres)
    assert not refuses
    return figees


def test_figer_une_liste_par_indice_son_empreinte_et_ses_evenements(tmp_path):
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
        assert l['donnees'][im.METHODE] == 'b' * 64  # la méthode telle qu'elle était ce jour-là
        with open(tmp_path / 'prive' / f'{code}-2026-12-31-evenements.json', 'rb') as f:
            octets = f.read()
        e = json.loads(octets)
        assert e['evenements'] == [] and im.lire_evenements(octets, l) == [] and re.fullmatch(r'[0-9a-f]{32}', e['cle'])
        cles |= {l['cle'], e['cle']}
    assert len(cles) == 6  # une clé au hasard par fichier


def test_l_empreinte_est_stable_et_sensible(tmp_path):
    c = im.choisir(foule(), JOUR)
    a, b = (im.figer(c, tmp_path / n, aujourdhui=JOUR, cle=lambda: CLE)[0] for n in 'ab')
    assert {k: v[1] for k, v in a.items()} == {k: v[1] for k, v in b.items()}
    d = im.figer(c, tmp_path / 'd', aujourdhui=JOUR)[0]
    assert all(a[k][1] != d[k][1] for k in a)  # une autre clé
    e = im.figer(im.choisir(foule(PRU0=dict(ca_m=5000.0, cours=20.01)), JOUR), tmp_path / 'e', aujourdhui=JOUR, cle=lambda: CLE)[0]
    assert a['prudence'][1] != e['prudence'][1]  # un centime
    with open(a['prudence'][0], 'rb') as f:
        contenu = f.read()
    assert im.empreinte(contenu) == a['prudence'][1] and im.empreinte(contenu + b'\n') != a['prudence'][1] and im.empreinte(contenu.replace(b'PRU0', b'PRU9')) != a['prudence'][1]


def test_un_indice_hors_de_ses_bornes_n_empeche_pas_les_autres(tmp_path):
    trop = foule(**{f'TROP{i}': dict(piotroski=3, secteur='Finance') for i in range(120)})  # trop de candidates pour Prudence, et pour elle seule
    choix = im.choisir(trop, JOUR)
    figees, refuses = im.figer(choix, tmp_path / 'prive', aujourdhui=JOUR)
    assert set(figees) == {'rentabilite', 'redressement'} and 'attendu de 0 à 100' in refuses['prudence']
    assert not (tmp_path / 'prive' / 'prudence-2026-12-31.json').exists()
    sortie = tmp_path / 'p.json'
    p, absents = im.publier(tmp_path / 'prive', JOUR, sortie)
    assert absents == ['prudence'] and [i['code'] for i in p['indices']] == ['rentabilite', 'redressement']
    # après lecture : il se fige et se publie à son tour, à sa place ; les deux autres ne bougent pas
    encore, refuses = im.figer(choix, tmp_path / 'prive', aujourdhui=JOUR, passer_outre=['prudence'])
    assert set(encore) == {'prudence'} and all('existe déjà' in x for x in refuses.values()) and len(refuses) == 2
    p2, absents = im.publier(tmp_path / 'prive', JOUR, sortie)
    assert absents == [] and [i['code'] for i in p2['indices']] == ['prudence', 'rentabilite', 'redressement'] and p2['indices'][1:] == p['indices']


@pytest.mark.parametrize('n', [0, 1, 4])
def test_moins_de_cinq_societes_ne_bloque_rien(tmp_path, n):
    d = foule(**{f'PRU{i}': dict(liquidite=1.0, ca_m=5000.0 + i) for i in range(n, 8)})
    r = figer(tmp_path, d)
    with open(r['prudence'][0]) as f:
        assert len(json.load(f)['societes']) == n
    p, _ = im.publier(tmp_path / 'prive', JOUR, tmp_path / 'p.json')
    assert p['indices'][0]['listes'][0]['societes'] == n


def test_figer_jamais_deux_fois(tmp_path):
    figer(tmp_path)
    avant = {f: (tmp_path / 'prive' / f).read_bytes() for f in os.listdir(tmp_path / 'prive')}
    figees, refuses = im.figer(im.choisir(foule(), JOUR), tmp_path / 'prive', aujourdhui=JOUR, passer_outre=list(im.INDICES))
    assert figees == {} and all('existe déjà' in x for x in refuses.values()) and len(refuses) == 3
    os.remove(tmp_path / 'prive' / 'prudence-2026-12-31.json')  # la liste perdue, ses événements restent : rien ne se refait
    assert 'prudence' in im.figer(im.choisir(foule(), JOUR), tmp_path / 'prive', aujourdhui=JOUR)[1]
    assert {f: (tmp_path / 'prive' / f).read_bytes() for f in os.listdir(tmp_path / 'prive')} == {f: o for f, o in avant.items() if f != 'prudence-2026-12-31.json'}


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
    r, _ = im.figer(c, tmp_path / 'prive', essai=True, aujourdhui=date(2026, 12, 29))
    with open(r['prudence'][0]) as f:
        assert json.load(f)['essai'] is True


def test_publier_ni_liste_ni_cle_ni_symbole(tmp_path):
    r = figer(tmp_path)
    sortie = tmp_path / 'indices-methodes.json'
    im.publier(tmp_path / 'prive', JOUR, sortie)
    texte = sortie.read_text()
    p = json.loads(texte)
    assert p['format'] == 1 and p['colonnes'] == ['date', 'niveau', 'correction', 'societes', 'cloturesAnciennes', 'evenements', 'empreinteEvenements'] and p['suivi'] == im.SUIVI
    assert [i['nom'] for i in p['indices']] == ['Fundlib Prudence', 'Fundlib Rentabilité', 'Fundlib Redressement']
    assert "sans celui des vingt ans de dividendes" in p['indices'][0]['calcule'] and 'solide' not in texte
    for i in p['indices']:
        chemin, empreinte = r[i['code']]
        with open(chemin) as f:
            liste = json.load(f)
        assert i['calcule'] and i['regles'] and i['depart'] == '2026-12-31' and i['base'] == 100
        assert i['niveaux'] == [] and i['mois_sans_niveau'] == []
        assert i['listes'] == [{'date': '2026-12-31', 'clotures': {'de': '2026-11-27', 'a': '2026-11-27'}, 'societes': len(liste['societes']), 'empreinte': empreinte,
                                'empreinte_methode': 'b' * 64}]
        assert liste['cle'] not in texte
        for x in liste['societes']:
            assert not re.search(rf'\b({x["symbole"]}|{x["nom"]}|{x["cik"]})\b', texte)


def test_rien_d_inattendu_dans_le_fichier_public(tmp_path, monkeypatch):
    """Tout texte publié est une phrase fixe du programme, une date ou une empreinte : ni une clé, ni un symbole ne passe."""
    p = {'indices': [{'code': 'prudence', 'nom': 'Fundlib Prudence', 'listes': [{'date': '2026-12-31', 'empreinte': 'a' * 64, 'societes': 10}]}]}
    im.controler_public(p)
    for ajout in ({'methode': 'AAA'}, {'regles': ['AAA']}, {'nom': CLE}, {'cle': 1}, {'AAA': 1}, {'niveaux': [['2026-12-31', 100, 'AAA']]}, {'niveaux': [[float('nan')]]}):
        with pytest.raises(im.Refus, match='fichier public'):
            im.controler_public({**p, **ajout})
    # le dernier barrage est bien sur le chemin de l'écriture : une clé de trop, une valeur de trop, et rien ne s'écrit
    figer(tmp_path)
    sortie = tmp_path / 'p.json'
    publie, _ = im.publier(tmp_path / 'prive', JOUR, sortie)
    avant = sortie.read_bytes()
    for ajout in ({'symbole': 'PRU0'}, {'depart': '2026-12-31', 'methode': 'PRU0'}):
        abime = {**publie, 'indices': [{**publie['indices'][0], **ajout}, *publie['indices'][1:]]}
        with pytest.raises(im.Refus, match='fichier public'):
            im.ecrire_publie(abime, sortie)
    assert sortie.read_bytes() == avant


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


def test_publier_les_annees_suivantes(tmp_path, monkeypatch):
    """La règle de choix ne change jamais ; la source et le rythme du niveau peuvent avoir une version de plus, datée, à la suite des autres."""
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
    regles, suivi = im.INDICES['prudence']['regles'], im.SUIVI
    monkeypatch.setitem(im.INDICES['prudence'], 'regles', regles + ['Une règle de plus.'])
    with pytest.raises(im.Refus, match='nouvel indice'):
        im.publier(tmp_path / 'prive', fin, sortie)
    monkeypatch.setitem(im.INDICES['prudence'], 'regles', regles)
    monkeypatch.setattr(im, 'SUIVI', [{'date': '2026-12-31', 'regles': ['Autre chose.']}])
    with pytest.raises(im.Refus, match='version publiée du suivi'):
        im.publier(tmp_path / 'prive', fin, sortie)
    monkeypatch.setattr(im, 'SUIVI', suivi + [{'date': '2028-01-03', 'regles': ['Un niveau par jour.']}])
    monkeypatch.setattr(im, 'A_SAVOIR', 'Un avertissement mieux dit.')
    im.publier(tmp_path / 'prive', fin, sortie)
    p = json.loads(sortie.read_text())
    assert [[l['date'] for l in i['listes']] for i in p['indices']] == [['2026-12-31', '2027-12-31']] * 3
    assert [v['date'] for v in p['suivi']] == ['2026-12-31', '2028-01-03'] and p['a_savoir'] == 'Un avertissement mieux dit.'


def test_publier_ni_un_essai_ni_un_dossier_vide(tmp_path):
    figer(tmp_path, essai=True)
    im.publier(tmp_path / 'prive', JOUR, tmp_path / 'essai.json')
    with pytest.raises(im.Refus, match='essai'):
        im.publier(tmp_path / 'prive', JOUR, im.SORTIE)
    with pytest.raises(im.Refus, match='aucune liste'):
        im.publier(tmp_path, JOUR, tmp_path / 'essai.json')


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
NOVEMBRE, DECEMBRE, JANVIER, AVRIL = '2026-11-27', '2026-12-31', '2027-01-29', '2027-04-30'


def seance_moins(jour, n):
    jour = date.fromisoformat(jour)
    for _ in range(n):
        jour = px.seance_avant(jour, FERMES)
    return jour.isoformat()


def liste(*societes, depart=DECEMBRE):
    """Une liste ; le numéro à la SEC d'une société est 1000 + sa place."""
    return {'indice': 'prudence', 'date': depart, 'depart': depart,
            'societes': [{'symbole': s, 'nom': f'Societe {s}', 'cik': 1000 + i, 'cours': 20.0, 'date_cours': NOVEMBRE} for i, s in enumerate(societes)]}


def suite(*points, cusip='000000001', nom='SOCIETE COM'):
    """La série d'un titre : la clôture qui a servi à la liste, puis celles données (jour, cours, et le numéro du titre s'il change)."""
    return [px.Cloture(NOVEMBRE, 20.0, cusip, nom)] + neuve(*points, cusip=cusip, nom=nom)


def neuve(*points, cusip='000000009', nom='NOUVELLE COM'):
    return [px.Cloture(p[0], float(p[1]), p[2] if len(p) > 2 else cusip, p[3] if len(p) > 3 else nom) for p in points]


def ev(type_, jour, cik=1000, **autres):
    return {'cik': cik, 'type': type_, 'date': jour, 'source': '8-K', **autres}


def niveau(l, series, seance=FIN, evenements=(), **autres):
    return im.niveau(l, series, seance, FERMES, evenements, **autres)


DIX = [f'P{i}' for i in range(9)]  # avec AAA : dix sociétés, donc dix parts de 10 %, tout est placé


def plates(jour=JANVIER, noms=DIX):
    """Neuf sociétés dont le cours ne bouge pas."""
    return {s: suite((DECEMBRE, 20), (jour, 20)) for s in noms}


def test_niveau_parts_egales():
    l = liste('AAA', *DIX)
    series = {'AAA': suite((DECEMBRE, 25), (JANVIER, 27.5)), **plates()}
    assert niveau(l, series, JOUR)['niveau'] == 100
    r = niveau(l, series)
    assert r['niveau'] == 101 and r['societes'] == 10 and r['non_place'] == pytest.approx(0, abs=1e-12)  # +10 % sur un dixième, quel que soit le cours de départ
    assert r['poids']['AAA'] == pytest.approx(11 / 101) and r['poids']['P0'] == pytest.approx(10 / 101)


@pytest.mark.parametrize('n, part', [(30, 1 / 30), (11, 1 / 11), (10, 0.1), (9, 0.1), (5, 0.1), (1, 0.1)])
def test_niveau_dix_pour_cent_au_plus(n, part):
    """Avec moins de dix sociétés, le reste n'est pas placé et ne varie pas."""
    noms = [f'T{i}' for i in range(n)]
    r = niveau(liste(*noms), {s: suite((DECEMBRE, 20), (JANVIER, 24)) for s in noms}, JOUR)
    assert all(p == pytest.approx(part) for p in r['poids'].values()) and r['non_place'] == pytest.approx(1 - n * part, abs=1e-12)
    assert niveau(liste(*noms), {s: suite((DECEMBRE, 20), (JANVIER, 24)) for s in noms})['niveau'] == pytest.approx(100 * (1 + n * part * 0.2))


def test_niveau_aucune_societe():
    """Rien n'est placé : l'indice est plat, et le dit par son nombre de sociétés."""
    for jour in (JOUR, FIN):
        r = niveau(liste(), {}, jour)
        assert (r['niveau'], r['societes'], r['clotures_anciennes'], r['non_place']) == (100, 0, 0, 1)


def test_niveau_une_annee_de_plus_part_du_niveau_atteint():
    series = {'AAA': suite((DECEMBRE, 20), (JANVIER, 22)), **plates()}
    assert niveau(liste('AAA', *DIX), series, base=132.5)['niveau'] == pytest.approx(133.825)


@pytest.mark.parametrize('n, publie, anciennes', [(0, True, 0), (3, True, 0), (10, True, 0), (11, True, 1), (60, True, 1), (61, False, None)])
def test_niveau_titre_sans_cloture_depuis_n_seances(n, publie, anciennes):
    """Soixante séances au plus ; au-delà de dix, la clôture compte, et son âge se dit."""
    series = {'AAA': suite((DECEMBRE, 20), (seance_moins(AVRIL, n), 22)), 'BBB': suite((DECEMBRE, 20), (AVRIL, 20))}
    if publie:
        r = niveau(liste('AAA', 'BBB'), series, date(2027, 4, 30))
        assert r['niveau'] == 101 and r['clotures_anciennes'] == anciennes and r['ages'] == ({'AAA': n} if n else {})
    else:
        with pytest.raises(im.Refus, match='AAA.*60 séances'):
            niveau(liste('AAA', 'BBB'), series, date(2027, 4, 30))


@pytest.mark.parametrize('n', [3, 11, 22])
def test_niveau_depart_sur_une_cloture_d_avant(n):
    """La clôture qui a servi à la liste a 60 jours au plus : le 100 du départ ne manque jamais faute de clôture."""
    series = {'AAA': suite((seance_moins(DECEMBRE, n), 20), (JANVIER, 22)), 'BBB': suite((JANVIER, 20))}
    r = niveau(liste('AAA', 'BBB'), series, JOUR)
    assert (r['niveau'], r['societes'], r['clotures_anciennes']) == (100, 2, 1 + (n > 10))
    assert niveau(liste('AAA', 'BBB'), series)['niveau'] == 101


def test_niveau_sans_le_fichier_de_la_seance():
    """Le fichier n'a jamais paru : les clôtures d'avant servent, et comptent toutes comme anciennes."""
    series = {'AAA': suite((DECEMBRE, 20), (seance_moins(JANVIER, 1), 22)), 'BBB': suite((DECEMBRE, 20), (seance_moins(JANVIER, 2), 20))}
    r = niveau(liste('AAA', 'BBB'), series, sans_fichier=True)
    assert r['niveau'] == 101 and r['clotures_anciennes'] == 2 and niveau(liste('AAA', 'BBB'), series)['clotures_anciennes'] == 0


# --- Les sorties --------------------------------------------------------------------------------------------------------

def test_niveau_rachat_sortie_au_dernier_cours_part_repartie():
    """Vingt sociétés, 5 % chacune. AAA est rachetée le 15 janvier à 30 : ses 7,5 vont aux dix-neuf autres, dans leurs proportions ; puis T0 prend 20 %."""
    noms, milieu = [f'T{i}' for i in range(19)], '2027-01-15'
    series = {'AAA': suite((DECEMBRE, 20), ('2027-01-13', 30)), 'T0': suite((DECEMBRE, 20), (milieu, 20), (JANVIER, 24)), **plates(noms=noms[1:])}
    l = liste('AAA', *noms)
    r = niveau(l, series, evenements=[ev('sortie', milieu)])
    assert r['niveau'] == pytest.approx(102.5 * (1 + 0.2 / 19), abs=1e-4) and r['non_place'] == pytest.approx(0, abs=1e-12)
    assert r['societes'] == 19 and 'AAA' not in r['poids'] and sum(r['poids'].values()) == pytest.approx(1) and r['sorties'] == ['AAA'] and r['evenements'] == 1
    # tant que sa sortie n'est pas inscrite, elle garde son dernier cours, et son âge se voit : rien ne se suppose
    r = niveau(l, series)
    assert r['societes'] == 20 and r['ages'] == {'AAA': 11} and r['clotures_anciennes'] == 1 and r['niveau'] == 103.5


def test_niveau_la_part_d_une_sortie_ne_porte_personne_au_dela_de_dix_pour_cent():
    """Dix sociétés à 10 % : à la sortie de l'une, les autres sont déjà au plafond, sa part n'est plus placée et ne varie plus."""
    series = {'AAA': suite((DECEMBRE, 20), ('2027-01-13', 20)), **{s: suite((DECEMBRE, 20), ('2027-01-15', 20), (JANVIER, 22)) for s in DIX}}
    r = niveau(liste('AAA', *DIX), series, evenements=[ev('sortie', '2027-01-15')])
    assert r['niveau'] == 109 and r['non_place'] == pytest.approx(10 / 109) and r['societes'] == 9


def test_niveau_le_plafond_se_mesure_sur_tout_l_indice_argent_non_place_compris():
    """Cinq sociétés à 10 %, la moitié n'est pas placée. L'une perd la moitié, une autre sort : 10 % de tout l'indice (95), et non des seules parts placées (45)."""
    series = {'AAA': suite((DECEMBRE, 20), ('2027-01-13', 20)), 'BAS': suite((DECEMBRE, 20), ('2027-01-12', 15), ('2027-01-13', 10.6), ('2027-01-14', 10), (JANVIER, 10)),
              **plates(noms=['P0', 'P1', 'P2'])}
    r = niveau(liste('AAA', 'BAS', 'P0', 'P1', 'P2'), series, evenements=[ev('sortie', '2027-01-15')])
    assert r['niveau'] == 95 and r['poids'] == {'BAS': pytest.approx(9.5 / 95), **{s: pytest.approx(10 / 95) for s in ('P0', 'P1', 'P2')}}
    assert r['non_place'] == pytest.approx(55.5 / 95)


@pytest.mark.parametrize('montant, valeurs, recu', [
    (6.0, {'A': 5.0, 'B': 5.0}, {'A': 3.0, 'B': 3.0}),
    (6.0, {'A': 8.0, 'B': 2.0}, {'A': 2.0, 'B': 4.0}),            # 4,8 et 1,2 au prorata ; A s'arrête au plafond, B prend la suite
    (6.0, {'A': 12.0, 'B': 2.0}, {'A': 0.0, 'B': 6.0}),           # déjà au-dessus, par la hausse de son cours : elle ne reçoit rien, on ne lui retire rien
    (20.0, {'A': 9.0, 'B': 8.0}, {'A': 1.0, 'B': 2.0}),           # 17 ne tiennent nulle part
    (6.0, {}, {})])
def test_repartir_jusqu_au_plafond(montant, valeurs, recu):
    assert im.repartir(montant, valeurs, 10.0) == pytest.approx(recu)


@pytest.mark.parametrize('dates', [('2027-01-14', '2027-01-14'), ('2027-01-14', '2027-01-20'), ('2027-01-20', '2027-01-14')])
def test_niveau_deux_sorties_l_ordre_du_fichier_ne_compte_pas(dates):
    """Le partage se fait dans l'ordre des dates : la première sortie va aussi à la seconde société, qui bouge ensuite."""
    noms = ['AAA', 'BBB'] + [f'T{i}' for i in range(18)]
    series = {s: suite((DECEMBRE, 20), ('2027-01-14', c), ('2027-01-20', d), (JANVIER, d)) for s, (c, d) in zip(noms, [(30, 33), (15, 18)] + [(20, 21)] * 18)}
    e = [ev('sortie', dates[0], 1000), ev('sortie', dates[1], 1001)]
    a, b = niveau(liste(*noms), series, evenements=e), niveau(liste(*noms), series, evenements=e[::-1])
    assert a == b and sum(a['poids'].values()) == pytest.approx(1)
    cours = {s: dict(zip(('2027-01-14', '2027-01-20'), [(30, 33), (15, 18)][i])) for i, s in enumerate(noms[:2])}
    premier, second = sorted(zip(dates, noms))
    un = lambda jour: 21 / 20 if jour > '2027-01-14' else 1.0  # ce que vaut une part des dix-huit autres ce jour-là
    parts, reste = {second[1]: 1.0, 'T': 18.0}, cours[premier[1]][premier[0]] / 20
    vaut = {second[1]: cours[second[1]][premier[0]] / 20, 'T': 18 * un(premier[0])}
    parts = {s: p * (1 + reste / sum(vaut.values())) for s, p in parts.items()}
    reste = parts[second[1]] * cours[second[1]][second[0]] / 20
    dix_huit = parts['T'] * (1 + reste / (parts['T'] * un(second[0])))
    assert a['niveau'] == pytest.approx(5 * dix_huit * 21 / 20, abs=1e-4)


@pytest.mark.parametrize('jour', ['2026-12-11', DECEMBRE])
def test_niveau_sortie_avant_le_depart_ou_ce_jour_la(jour):
    """Rachetée entre la clôture qui a servi à la choisir et le 31/12 compris : elle n'entre pas, les autres se partagent les 100."""
    noms = [f'T{i}' for i in range(10)]
    series = {'AAA': suite(('2026-12-10', 30)), 'T0': suite((DECEMBRE, 20), (JANVIER, 22)), **plates(noms=noms[1:])}
    for seance, attendu in ((JOUR, 100), (FIN, 101)):  # dix parts de 10 %, pas onze
        r = niveau(liste('AAA', *noms), series, seance, [ev('sortie', jour)])
        assert r['niveau'] == attendu and r['societes'] == 10 and r['sorties'] == []


def test_niveau_toutes_sorties():
    """La dernière sortie n'a plus à qui donner sa part : l'indice devient plat, il ne s'arrête pas."""
    series = {'AAA': suite((DECEMBRE, 20), ('2027-01-14', 30))}
    r = niveau(liste('AAA'), series, evenements=[ev('sortie', '2027-01-14')])
    assert (r['niveau'], r['societes'], r['non_place']) == (105, 0, 1)


# --- Divisions, scissions, vrais mouvements ------------------------------------------------------------------------------------

SAUT = {'AAA': suite((DECEMBRE, 20), ('2027-01-12', 21), ('2027-01-13', 10.5), (JANVIER, 11)), 'BBB': suite((DECEMBRE, 20), (JANVIER, 20))}
DIVISION = ev('division', '2027-01-13', rapport=2)


def test_niveau_variation_inexplicable_refusee():
    with pytest.raises(im.Refus, match='AAA.*2027-01-12.*2027-01-13'):
        niveau(liste('AAA', 'BBB'), SAUT)


def test_niveau_division_inscrite():
    r = niveau(liste('AAA', 'BBB'), SAUT, evenements=[DIVISION])
    assert r['niveau'] == 101 and r['facteurs'] == {'AAA': 2} and r['evenements'] == 1  # 20 puis 2 × 11
    with pytest.raises(im.Refus, match='AAA.*ne va pas avec'):
        niveau(liste('AAA', 'BBB'), SAUT, evenements=[{**DIVISION, 'rapport': 10}])


def test_niveau_division_le_jour_du_niveau():
    """La dernière séance du mois est la première à la nouvelle échelle : elle compte déjà."""
    series = {'AAA': suite((DECEMBRE, 20), ('2027-01-28', 21), (JANVIER, 11))}
    assert niveau(liste('AAA'), series, evenements=[{**DIVISION, 'date': JANVIER}])['niveau'] == 101
    # inscrite pour plus tard : elle ne compte ni dans ce niveau, ni dans son nombre d'événements
    series = {'AAA': suite((DECEMBRE, 20), (JANVIER, 22))}
    r = niveau(liste('AAA'), series, evenements=[{**DIVISION, 'date': '2027-02-01'}])
    assert r['niveau'] == 101 and r['evenements'] == 0


def test_niveau_petite_division_inscrite_sans_saut():
    """5 pour 4 : le cours perd 20 %, ce qui ne se voit pas ; inscrite, elle compte quand même. D'avant le départ, elle ne compte pas."""
    series = {'AAA': suite((DECEMBRE, 20), ('2027-01-13', 16), (JANVIER, 16))}
    e = {**DIVISION, 'rapport': 1.25}
    assert niveau(liste('AAA'), series, evenements=[e])['niveau'] == 100
    assert niveau(liste('AAA'), series, evenements=[{**e, 'date': '2026-12-15'}])['niveau'] == 98


def test_niveau_regroupement():
    """Un regroupement change le numéro du titre : dix actions en font une."""
    series = {'AAA': suite((DECEMBRE, 2), ('2027-01-13', 20, '000000002'), (JANVIER, 22, '000000002'))}
    series['AAA'][0] = series['AAA'][0]._replace(cours=2.0)
    l = liste('AAA')
    l['societes'][0]['cours'] = 2.0
    with pytest.raises(im.Refus, match='AAA'):
        niveau(l, series)
    assert niveau(l, series, evenements=[{**DIVISION, 'rapport': 0.1}])['niveau'] == pytest.approx(101)


def test_niveau_vrai_mouvement_relu():
    e = ev('relu', '2027-01-13')
    assert niveau(liste('AAA', 'BBB'), SAUT, evenements=[e])['niveau'] == 95.5
    with pytest.raises(im.Refus):
        niveau(liste('AAA', 'BBB'), SAUT, evenements=[{**e, 'date': '2027-01-20'}])  # relu un autre jour : ce saut-ci ne l'est pas


def test_niveau_scission():
    """Une action de FILLE pour deux de AAA, le 13 janvier : AAA passe de 21 à 11, FILLE cote 20 à sa première clôture, le 15. 11 + 0,5 × 20 = 21 : rien n'est perdu.
    La valeur reçue est alors en actions AAA ; ensuite, seul le cours de AAA compte."""
    series = {'AAA': suite((DECEMBRE, 20), ('2027-01-12', 21), ('2027-01-13', 11), (JANVIER, 11)), 'BBB': suite((DECEMBRE, 20), (JANVIER, 20)),
              'FILLE': neuve(('2027-01-05', 3), ('2027-01-15', 20), (JANVIER, 40))}  # le 5, le symbole était encore à une autre
    e = ev('scission', '2027-01-13', rapport=0.5, nouveau='FILLE')
    r = niveau(liste('AAA', 'BBB'), series, evenements=[e])
    assert r['niveau'] == 100.5 and r['facteurs'] == {'AAA': pytest.approx(21 / 11)} and r['societes'] == 2
    with pytest.raises(im.Refus, match='AAA.*ne va pas avec'):
        niveau(liste('AAA', 'BBB'), series, evenements=[{**e, 'rapport': 5}])
    with pytest.raises(im.Refus, match='FILLE.*pas encore de clôture'):
        niveau(liste('AAA', 'BBB'), {**series, 'FILLE': series['FILLE'][:1]}, evenements=[e])
    assert niveau(liste('AAA', 'BBB'), {**series, 'FILLE': neuve(('2027-02-03', 20))}, evenements=[e])['niveau'] == 100.5  # sa première clôture, même après la séance


def test_niveau_scission_le_jour_d_un_regroupement():
    """Le cas que le cours cache : une action pour deux, et une action de FILLE pour quatre anciennes. 0,5 × 22 + 0,25 × 40 = 21."""
    series = {'AAA': suite((DECEMBRE, 20), ('2027-01-12', 21), ('2027-01-13', 22, '000000002'), (JANVIER, 22, '000000002')), 'FILLE': neuve(('2027-01-13', 40))}
    e = [ev('division', '2027-01-13', rapport=0.5), ev('scission', '2027-01-13', rapport=0.25, nouveau='FILLE')]
    r = niveau(liste('AAA'), series, evenements=e)
    assert r['niveau'] == 100.5 and r['evenements'] == 2


def test_niveau_scission_une_cloture_aberrante_de_la_nouvelle_societe_ne_compte_pas():
    """FILLE se négocie avant même d'être distribuée ; le jour de la scission, la SEC écrit 2 au lieu de 20."""
    series = {'AAA': suite((DECEMBRE, 20), ('2027-01-12', 21), ('2027-01-13', 11), (JANVIER, 11)),
              'FILLE': neuve(('2027-01-12', 20), ('2027-01-13', 2), ('2027-01-14', 20), (JANVIER, 20))}
    assert niveau(liste('AAA'), series, evenements=[ev('scission', '2027-01-13', rapport=0.5, nouveau='FILLE')])['niveau'] == 100.5


# --- Le symbole et le nombre d'actions -----------------------------------------------------------------------------------------

def test_niveau_changement_de_symbole():
    """La société est suivie par son numéro à la SEC : NEUF prend la suite de AAA le 13 janvier, même titre ou non. Avant, NEUF était à une autre."""
    series = {'AAA': suite((DECEMBRE, 20), ('2027-01-12', 21), ('2027-01-20', 90)), 'NEUF': neuve(('2027-01-04', 3), ('2027-01-14', 21), (JANVIER, 22))}
    e = ev('symbole', '2027-01-13', nouveau='NEUF')
    r = niveau(liste('AAA'), series, evenements=[e])
    assert r['niveau'] == 101 and r['ages'] == {} and r['evenements'] == 1
    # deux changements de suite, inscrits dans le désordre
    encore = {**series, 'NEUF': series['NEUF'][:2], 'TROIS': neuve(('2027-01-20', 21.5), (JANVIER, 22))}
    assert niveau(liste('AAA'), encore, evenements=[ev('symbole', '2027-01-20', nouveau='TROIS'), e])['niveau'] == 101
    with pytest.raises(im.Refus, match='AAA.*nouveau symbole'):
        niveau(liste('AAA'), {'AAA': suite((DECEMBRE, 20))}, date(2027, 4, 30))


def test_niveau_le_jour_du_changement_de_symbole_est_au_nouveau():
    """Ce jour-là, l'ancien symbole peut encore avoir une ligne, ou être déjà à une autre société."""
    e = ev('symbole', JANVIER, nouveau='NEUF')
    series = {'AAA': suite((DECEMBRE, 20), ('2027-01-28', 21), (JANVIER, 24)), 'NEUF': neuve(('2027-01-28', 25), (JANVIER, 22))}
    r = niveau(liste('AAA'), series, evenements=[e])
    assert r['niveau'] == 101 and r['ages'] == {}
    assert niveau(liste('AAA'), {**series, 'NEUF': []}, evenements=[e])['ages'] == {'AAA': 1}  # la veille, sous l'ancien


def test_niveau_le_symbole_change_de_porteur():
    series = {'AAA': suite((DECEMBRE, 20), (JANVIER, 21, '999999999', 'ZEBRA MINING CORP')), 'BBB': suite((DECEMBRE, 20), (JANVIER, 21, '999999999'))}
    with pytest.raises(im.Refus, match='AAA.*autre titre') as e:
        niveau(liste('AAA', 'BBB'), series)
    assert 'BBB' not in str(e.value)  # un nouveau numéro sous le même nom : la même société


def rapport(depot, trimestres, garde, forme='10-Q'):
    """Un rapport trimestriel : le nombre moyen d'actions de chaque période, et le nombre en page de garde (jour, nombre)."""
    faits = {('WeightedAverageNumberOfSharesOutstandingBasic', de, a): n for de, a, n in trimestres}
    if garde:
        faits[(na.GARDE, None, garde[0])] = garde[1]
    return {'depot': depot, 'forme': forme, 'faits': faits}


T4_2025, T3_2026, T4_2026 = ('2025-10-01', '2025-12-31'), ('2026-07-01', '2026-09-30'), ('2026-10-01', '2026-12-31')


def rapports(k, garde=True):
    """Trois rapports, dont le dernier compte k fois plus d'actions et republie le trimestre d'il y a un an à cette échelle."""
    g = lambda jour, n: (jour, n) if garde else None
    return {'x': rapport('2026-02-05', [(*T4_2025, 100e6)], g('2026-01-30', 100e6)), 'a': rapport('2026-11-05', [(*T3_2026, 100e6)], g('2026-10-30', 100e6)),
            'b': rapport('2027-02-10', [(*T4_2025, 100e6 * k), (*T4_2026, 100e6 * k)], g('2027-02-05', 100e6 * k))}


@pytest.mark.parametrize('lus, dit', [(rapports(2), 'division, 2 action'), (rapports(1), 'scission ou vrai'), (rapports(10), 'scission ou vrai'), ({}, 'scission ou vrai'),
                                      ({k: v for k, v in rapports(2).items() if k != 'b'}, 'scission ou vrai')])
def test_une_division_lue_dans_les_rapports_est_proposee_jamais_appliquee(lus, dit):
    """Le rapport d'après la division republie les mêmes trimestres à la nouvelle échelle. Le programme le dit à qui doit l'inscrire ; il n'inscrit rien lui-même."""
    with pytest.raises(im.Refus, match=f'AAA.*{dit}'):
        niveau(liste('AAA', 'BBB'), SAUT, rapports=lambda cik: lus)


def test_deux_sauts_depuis_le_dernier_rapport():
    """Une division d'avant le départ, puis un krach : le rapport suivant ne dit pas lequel des deux sauts est la division."""
    series = {'AAA': suite(('2026-12-10', 20), ('2026-12-11', 10), (DECEMBRE, 10), ('2027-01-13', 5), (JANVIER, 5))}
    with pytest.raises(im.Refus, match='scission ou vrai'):
        niveau(liste('AAA'), series, rapports=lambda cik: rapports(2))


def controler(lus, evenements=(), seance=date(2027, 2, 26), symboles=None, societe=None, **autres):
    """lus : les rapports de la société, ou {numéro: ses rapports} quand elle en change."""
    l = liste('AAA')
    l['societes'][0].update(societe or {})
    par_numero = lus if all(isinstance(k, int) for k in lus) and lus else {1000: lus}
    im.controler_les_societes(l, list(evenements), seance, lambda cik: par_numero.get(cik, {}), {1000: (1000, ['AAA'])} if symboles is None else symboles, **autres)


@pytest.mark.parametrize('garde', [True, False])
@pytest.mark.parametrize('k, lire', [(1.0, False), (1.11, False), (1.13, True), (1.2, True), (0.9, False), (0.88, True), (2.0, True)])
def test_le_nombre_d_actions_change_de_plus_de_12_pour_cent(k, lire, garde):
    """Six actions pour cinq : le cours ne montre rien (−17 %), les rapports si. Sans page de garde, le nombre moyen d'actions."""
    if lire:
        with pytest.raises(im.Refus, match=f'AAA.*× {k:.2f}'):
            controler(rapports(k, garde))
        controler(rapports(k, garde), [ev('division', '2027-01-13', rapport=k)])
        controler(rapports(k, garde), [ev('relu', '2027-01-13')])
    else:
        controler(rapports(k, garde))


def test_le_nombre_d_actions_et_les_evenements():
    with pytest.raises(im.Refus, match='× 1.60'):
        controler(rapports(2), [ev('division', '2027-01-13', rapport=1.25)])  # une division inscrite n'explique qu'une partie
    for e in (ev('division', '2026-10-15', rapport=2), ev('relu', '2027-02-20'), ev('scission', '2027-01-13', rapport=1, nouveau='X')):
        with pytest.raises(im.Refus, match='× 2.00'):
            controler(rapports(2), [e])  # avant le premier compte, après le second, ou qui ne change pas le nombre d'actions
    controler(rapports(2), [ev('sortie', '2026-10-20')])  # partie avant : rien à lire
    controler(rapports(2), seance=date(2026, 9, 30))      # le changement est d'après la séance
    with pytest.raises(im.Refus, match='aucun rapport'):
        controler({})


def test_un_nouveau_symbole_a_la_sec_doit_etre_inscrit():
    for symboles in ({1000: (1000, ['AAA', 'AAA-B'])}, {1000: (1000, ['BBB', 'AAA'])}, {}):
        controler(rapports(1), symboles=symboles)
    neuf = {1000: (1000, ['NEUF'])}
    with pytest.raises(im.Refus, match='AAA.*maintenant sous NEUF'):
        controler(rapports(1), symboles=neuf)
    controler(rapports(1), [ev('symbole', '2027-03-02', nouveau='NEUF')], symboles=neuf)  # après la séance : inscrit, il ne sert pas encore
    controler(rapports(1), [ev('sortie', '2027-01-13')], symboles=neuf)
    controler(rapports(1), symboles=neuf, annuaire=False)  # une liste remplacée depuis longtemps : ce qui change aujourd'hui ne la concerne plus


ANCIEN = {n: r for n, r in rapports(1).items() if n != 'b'}
# Enviri, juin 2026 : 82,7 millions d'actions sous l'ancien numéro, 28,1 sous le nouveau
NEUFS = lambda n: {'n': rapport('2027-02-10', [(*T4_2026, n)], ('2027-02-05', n))}


def test_un_nouveau_numero_a_la_sec_doit_etre_inscrit():
    """ExxonMobil, Enviri et Navient en ont changé en 2026 : l'ancien numéro n'a plus de rapport ni de symbole, et tout paraîtrait calme."""
    qui = {1000: (2000, ['AAA']), 2000: (2000, ['AAA'])}
    with pytest.raises(im.Refus, match='AAA.*numéro 2000.*à inscrire'):
        controler({1000: ANCIEN, 2000: NEUFS(100e6)}, symboles=qui)
    inscrit = ev('numero', '2027-01-15', numero=2000)
    controler({1000: ANCIEN, 2000: NEUFS(100e6)}, [inscrit], symboles=qui)
    with pytest.raises(im.Refus, match='× 0.34'):  # le nombre d'actions se compare de l'un à l'autre
        controler({1000: ANCIEN, 2000: NEUFS(34e6)}, [inscrit], symboles=qui)
    with pytest.raises(im.Refus, match='maintenant sous NEUF'):  # et le symbole se lit sous le nouveau
        controler({1000: ANCIEN, 2000: NEUFS(100e6)}, [inscrit], symboles={2000: (2000, ['NEUF'])})
    controler({1000: ANCIEN, 2000: NEUFS(100e6)}, [ev('sortie', '2027-01-04')], symboles=qui)


def test_chaque_numero_ne_compte_que_pour_son_temps():
    """L'ancien numéro peut rester celui d'une filiale qui publie encore, et le nouveau avoir été celui d'une autre entreprise."""
    filiale = {**ANCIEN, 'f': rapport('2027-02-12', [(*T4_2026, 5e6)], ('2027-02-06', 5e6))}
    autre = {**NEUFS(100e6), 'z': rapport('2026-11-20', [(*T3_2026, 9e6)], ('2026-11-15', 9e6))}
    controler({1000: filiale, 2000: autre}, [ev('numero', '2027-01-15', numero=2000)], symboles={})


def test_une_societe_choisie_sous_son_nouveau_numero_garde_les_rapports_de_l_ancien():
    """Sans eux, le premier rapport du nouveau numéro n'aurait rien à quoi se comparer."""
    for n, change in ((100e6, False), (34e6, True)):
        lus, elle = {1000: NEUFS(n), 900: ANCIEN}, {'ancien_cik': 900}
        if change:
            with pytest.raises(im.Refus, match='× 0.34'):
                controler(lus, societe=elle)
        else:
            controler(lus, societe=elle)
    filiale = {**ANCIEN, 'f': rapport('2027-02-12', [(*T4_2026, 5e6)], ('2027-02-06', 5e6))}
    controler({1000: NEUFS(100e6), 900: filiale}, societe={'ancien_cik': 900})  # l'ancien numéro ne compte plus dès que le nouveau publie


def test_une_division_se_lit_d_un_numero_a_l_autre():
    trois = rapports(2)
    lus = {1000: {n: trois[n] for n in 'xa'}, 2000: {'b': trois['b']}}
    with pytest.raises(im.Refus, match='division, 2 action'):
        niveau(liste('AAA'), SAUT, evenements=[ev('numero', '2027-01-25', numero=2000)], rapports=lus.get)


@pytest.mark.parametrize('jours, regarde', [(0, True), (200, True), (201, False)])
def test_une_liste_remplacee_ne_suit_plus_l_annuaire_apres_deux_cents_jours(monkeypatch, jours, regarde):
    vus = []
    for nom, f in (('lecteur_de_rapports', lambda *a: None), ('symboles_actuels', dict), ('lire_clotures', lambda *a: ({}, [])), ('niveau', lambda *a: {'niveau': 100}),
                   ('controler_les_societes', lambda *a, annuaire: vus.append(annuaire))):
        monkeypatch.setattr(im, nom, f)
    im.calculateur('sec', 'faits.zip', FIN + timedelta(days=jours))(liste('AAA'), [], FIN, 100)
    assert vus == [regarde]


def test_une_societe_dont_les_rapports_s_arretent_est_a_lire():
    """Le lien entre deux numéros n'est pas toujours connu ; un silence se voit toujours."""
    mars, avril = date(2027, 3, 31), date(2027, 4, 30)
    controler(ANCIEN, seance=mars)  # 146 jours depuis le 5 novembre : un rapport annuel peut encore venir
    with pytest.raises(im.Refus, match='AAA.*dernier rapport.*2026-11-05'):
        controler(ANCIEN, seance=avril)
    controler(ANCIEN, [ev('relu', '2027-04-20')], seance=avril)         # lu : elle est en retard
    controler(ANCIEN, [ev('sortie', '2027-03-15')], seance=avril)       # partie : son dernier rapport n'était pas vieux ce jour-là
    with pytest.raises(im.Refus, match='dernier rapport'):
        controler(ANCIEN, [ev('relu', '2026-11-20')], seance=avril)     # lu il y a trop longtemps
    controler({**ANCIEN, 'k': rapport('2027-05-10', [], None, '10-K')}, seance=avril)  # il est arrivé depuis


def test_niveau_la_cloture_de_la_liste_doit_se_retrouver():
    series = {'AAA': [px.Cloture(DECEMBRE, 20.0, '1', 'SOCIETE COM'), px.Cloture(JANVIER, 20.0, '1', 'SOCIETE COM')]}
    with pytest.raises(im.Refus, match='AAA.*de la liste'):
        niveau(liste('AAA'), series)


def test_niveau_une_cloture_aberrante_d_un_seul_jour_ne_compte_pas():
    series = {'AAA': suite((DECEMBRE, 20), ('2027-01-12', 21), ('2027-01-13', 2.1), ('2027-01-14', 21), (JANVIER, 22))}
    assert niveau(liste('AAA'), series)['niveau'] == 101


@pytest.mark.parametrize('jour, mot', [(date(2027, 1, 28), 'dernière séance'), (date(2027, 1, 31), 'dernière séance'), (date(2026, 11, 30), 'avant le départ')])
def test_niveau_la_derniere_seance_du_mois_seulement(jour, mot):
    with pytest.raises(im.Refus, match=mot):
        niveau(liste('AAA'), {'AAA': suite((DECEMBRE, 20), (JANVIER, 22))}, jour)


@pytest.mark.parametrize('n', [30, 12, 8])
def test_niveau_les_parts_font_toujours_cent_pour_cent(n):
    h = random.Random(3)
    noms = [f'T{i}' for i in range(n)]
    jours = [seance_moins(JANVIER, k) for k in range(20, -1, -1)]
    series = {s: suite(*[(j, h.uniform(18, 22)) for j in jours]) for s in noms}
    e = []
    for i, j in ((3, jours[4]), (5, jours[4]), (7, jours[11])):
        e.append(ev('sortie', j, 1000 + i))
        r = niveau(liste(*noms), series, evenements=e)
        assert sum(r['poids'].values()) + r['non_place'] == pytest.approx(1, abs=1e-12) and len(r['poids']) == r['societes'] == n - len(e)
        assert r['non_place'] > (-1e-12 if n > 8 else 0.2)  # huit sociétés : 20 % ne sont pas placés dès le départ
    assert niveau(liste(*noms), series, JOUR)['poids'] == {s: pytest.approx(max(min(1 / n, 0.1), 0)) for s in noms}


# --- Les fichiers de la SEC et les événements -------------------------------------------------------------------------------

def test_le_fichier_qui_porte_une_seance():
    """La clôture du 31/12/2026 est sur la ligne du 4 janvier : dans le premier fichier de janvier, publié à la fin du mois."""
    noms = {j: im.fichier_de(date.fromisoformat(j), FERMES) for j in ('2026-12-14', '2026-12-15', '2026-12-30', '2026-12-31', '2027-01-14', '2027-01-15', '2027-01-29')}
    assert noms == {'2026-12-14': 'cnsfails202612a', '2026-12-15': 'cnsfails202612b', '2026-12-30': 'cnsfails202612b', '2026-12-31': 'cnsfails202701a',
                    '2027-01-14': 'cnsfails202701a', '2027-01-15': 'cnsfails202701b', '2027-01-29': 'cnsfails202702a'}


def test_trois_mois_apres():
    assert [im.trois_mois_apres(date.fromisoformat(j)).isoformat() for j in ('2026-12-31', '2026-11-30', '2027-01-29')] == ['2027-03-31', '2027-02-28', '2027-04-29']


def ecrire_fichiers(dossier, sauf=(), dernier=date(2027, 2, 26)):
    """De vrais fichiers de la SEC en petit : une ligne par clôture, datée du jour de livraison ; AAA à 20, puis 22 à partir du 29 janvier ; FILLE cote le 17 février."""
    lignes = {}
    jour = date(2026, 11, 16)
    while jour < dernier:
        if jour.weekday() < 5 and jour.isoformat() not in FERMES[0]:
            nom, seance = f'cnsfails{jour:%Y%m}{"a" if jour.day <= 15 else "b"}', px.seance_avant(jour, FERMES)
            lignes.setdefault(nom, []).append(f'{jour:%Y%m%d}|000000001|AAA|10|SOCIETE COM|{20 if seance < FIN else 22}')
            if seance >= date(2027, 2, 17):
                lignes[nom].append(f'{jour:%Y%m%d}|000000009|FILLE|10|FILLE COM|10')
        jour += timedelta(days=1)
    dossier.mkdir()
    for nom, l in lignes.items():
        if nom not in sauf:
            with zipfile.ZipFile(dossier / f'{nom}.zip', 'w') as z:
                z.writestr(nom, '\r\n'.join([px.EN_TETE, *l, f'Trailer record count {len(l)}', 'Trailer total quantity of shares 1']))


def ecrire_archive(chemin, k=1.0, ciks=(1000,), faite_le=(2027, 2, 28)):
    """companyfacts.zip en petit : les trois rapports de `rapports`, pour chaque société ; la SEC la refait chaque nuit."""
    faits = {'dei': {na.GARDE: []}, 'us-gaap': {'WeightedAverageNumberOfSharesOutstandingBasic': []}}
    for n, x in rapports(k).items():
        for (e, de, a), v in x['faits'].items():
            ligne = {'end': a, 'val': v, 'accn': n, 'form': x['forme'], 'filed': x['depot'], **({'start': de} if de else {})}
            faits['dei' if e == na.GARDE else 'us-gaap'][e].append(ligne)
    with zipfile.ZipFile(chemin, 'w') as z:
        for cik in ciks:
            z.writestr(zipfile.ZipInfo(f'CIK{cik:010d}.json', (*faite_le, 0, 0, 0)), json.dumps({'facts': {s: {e: {'units': {'shares': l}} for e, l in d.items()} for s, d in faits.items()}}))


def evenements(*l, indice='prudence', jour=DECEMBRE):
    return json.dumps({'indice': indice, 'date': jour, 'cle': CLE, 'evenements': list(l)}).encode()


@pytest.fixture
def commande(tmp_path):
    """La commande `niveau` d'une liste d'une société, avec ses fichiers : commande(séance, *autres arguments, sauf=(), evs=[…], k=…)."""
    def lancer(seance, *autres, sauf=(), evs=(), k=1.0):
        dossier = tmp_path / f'sec{len(list(tmp_path.iterdir()))}'
        ecrire_fichiers(dossier, sauf)
        ecrire_archive(tmp_path / 'faits.zip', k)
        (tmp_path / 'prive').mkdir(exist_ok=True)
        (tmp_path / 'prive' / 'prudence-2026-12-31.json').write_text(json.dumps(liste('AAA')))
        (tmp_path / 'prive' / 'prudence-2026-12-31-evenements.json').write_bytes(evenements(*evs))
        return im.main(['niveau', str(tmp_path / 'prive'), 'prudence', '--seance', seance, '--clotures', str(dossier), '--faits', str(tmp_path / 'faits.zip'), *autres])
    return lancer


def test_niveau_en_entier_depuis_les_fichiers(commande, capsys):
    assert commande(JANVIER) == 0
    r = json.loads(capsys.readouterr().out)
    assert r['niveau'] == 101 and r['clotures_anciennes'] == 0 and r['evenements'] == 0
    assert commande(JANVIER, k=1.5) == 1 and '× 1.50' in capsys.readouterr().out  # le nombre d'actions se contrôle avant le niveau
    # une scission dont la nouvelle société ne cote qu'après la séance : les fichiers d'après servent, s'ils sont là
    s = ev('scission', '2027-01-20', rapport=0.2, nouveau='FILLE')
    assert commande(JANVIER, evs=[s]) == 0 and json.loads(capsys.readouterr().out)['niveau'] == pytest.approx(100 + 10 * (1.1 * 1.1 - 1))
    assert commande(JANVIER, evs=[s], sauf=('cnsfails202702b',)) == 1 and "pas encore de clôture" in capsys.readouterr().out
    assert commande(DECEMBRE, evs=[s]) == 0  # avant la scission : elle ne compte pas


def test_une_archive_d_avant_la_seance_ne_montre_rien(tmp_path):
    """Une vieille archive ne contient pas les derniers rapports : un changement du nombre d'actions passerait inaperçu."""
    for faite_le, bonne in (((2027, 1, 28), False), ((2027, 1, 29), True)):
        ecrire_archive(tmp_path / 'faits.zip', faite_le=faite_le)
        if bonne:
            assert set(im.lecteur_de_rapports(tmp_path / 'faits.zip', FIN)(1000)) == {'x', 'a', 'b'} and im.lecteur_de_rapports(tmp_path / 'faits.zip', FIN)(7) == {}
        else:
            with pytest.raises(im.Refus, match='2027-01-28'):
                im.lecteur_de_rapports(tmp_path / 'faits.zip', FIN)


@pytest.mark.parametrize('sauf, seance', [('cnsfails202701a', DECEMBRE), ('cnsfails202702a', JANVIER), ('cnsfails202612b', JANVIER), ('cnsfails202701b', JANVIER)])
def test_un_fichier_absent_s_attend_trois_mois_puis_on_fait_sans(commande, capsys, monkeypatch, sauf, seance):
    """Le fichier de la séance, celui du départ ou un autre : il faut le dire, et que trois mois aient passé depuis la dernière séance qu'il devait donner."""
    derniere = {'cnsfails202701a': '2027-01-14' if seance == JANVIER else DECEMBRE, 'cnsfails202702a': JANVIER, 'cnsfails202612b': '2026-12-30', 'cnsfails202701b': '2027-01-28'}[sauf]
    limite = im.trois_mois_apres(date.fromisoformat(derniere))
    monkeypatch.setattr(im, 'date_du_jour', lambda: limite)
    assert commande(seance, sauf=(sauf,)) == 1 and sauf in capsys.readouterr().out  # pas dit
    monkeypatch.setattr(im, 'date_du_jour', lambda: limite - timedelta(days=1))
    assert commande(seance, '--fichier-absent', sauf, sauf=(sauf,)) == 1 and str(limite) in capsys.readouterr().out  # dit, mais trop tôt
    monkeypatch.setattr(im, 'date_du_jour', lambda: limite)
    assert commande(seance, '--fichier-absent', sauf, sauf=(sauf,)) == 0
    r = json.loads(capsys.readouterr().out)
    de_la_seance = sauf == im.fichier_de(date.fromisoformat(seance), FERMES)
    assert r['clotures_anciennes'] == int(de_la_seance) and r['niveau'] == (100 if de_la_seance else 101)


def test_le_fichier_des_evenements_est_obligatoire(commande, tmp_path, capsys):
    assert commande(JANVIER) == 0
    for nom, mot in (('prudence-2026-12-31-evenements.json', 'événements'), ('prudence-2026-12-31.json', 'aucune liste')):
        os.remove(tmp_path / 'prive' / nom)
        assert im.main(['niveau', str(tmp_path / 'prive'), 'prudence', '--seance', JANVIER, '--clotures', 'x', '--faits', 'y']) == 1 and mot in capsys.readouterr().out


@pytest.mark.parametrize('champs, mot', [({'cik': 77}, '77'), ({'type': 'rachat'}, 'type'), ({'date': '15/01/2027'}, 'date'), ({'date': '2027-02-30'}, 'date'), ({'source': ' '}, 'source'),
                                         ({'type': 'division'}, 'rapport'), ({'type': 'division', 'rapport': 1}, 'rapport'), ({'type': 'division', 'rapport': -2}, 'rapport'),
                                         ({'type': 'symbole'}, 'nouveau'), ({'type': 'numero'}, 'numéro'), ({'type': 'numero', 'numero': 1000}, 'numéro'),
                                         ({'type': 'numero', 'numero': 'NEUF'}, 'numéro'), ({'type': 'scission', 'rapport': 1}, 'nouveau'), ({'type': 'scission', 'nouveau': 'X'}, 'rapport')])
def test_evenements_mal_ecrits(champs, mot):
    with pytest.raises(im.Refus, match=mot):
        im.lire_evenements(evenements({**ev('sortie', '2027-01-15'), **champs}), liste('AAA'))


def test_les_evenements_d_une_autre_liste():
    assert len(im.lire_evenements(evenements(ev('sortie', '2027-01-15'), ev('scission', '2027-01-15', rapport=1, nouveau='X')), liste('AAA'))) == 2
    for octets in (evenements(indice='rentabilite'), evenements(jour='2027-12-31'), b'[]'):
        with pytest.raises(im.Refus, match='de cette liste'):
            im.lire_evenements(octets, liste('AAA'))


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


def fichier_d_evenements(octets, n):
    """n événements, les mêmes, pour cette liste."""
    l = json.loads(octets)
    return evenements(*[ev('relu', '2027-01-04', l['societes'][0]['cik'])] * n, indice=l['indice'], jour=l['date'])


def inscrire(octets, sortie, jour, valeur=100, societes=8, anciennes=1, n_evenements=0, sans_niveau=(), avant=None):
    """Avec un niveau tout fait. octets : la liste, ou toutes celles de l'indice. avant : le niveau d'avant tel qu'il se recalcule ; le même, sauf si on le dit.
    Rend les (liste, jour, base) demandés, dans l'ordre."""
    listes, demandes, p = [octets] if isinstance(octets, bytes) else octets, [], im.lire_publie(sortie)
    publies = {l[0]: l[1] for i in p['indices'] if i['code'] == 'prudence' for l in i['niveaux']}
    def calculer(liste, evenements, le, base):
        demandes.append((liste['date'], le.isoformat(), base))
        n = valeur if le == jour else avant if avant is not None and le.isoformat() == max(publies) else publies.get(le.isoformat(), 100)
        return {'niveau': n, 'societes': societes, 'clotures_anciennes': anciennes, 'evenements': len(evenements), 'poids': {'PRU0': 1.0}}
    im.ecrire_publie(im.inscrire([(o, fichier_d_evenements(o, n_evenements)) for o in listes], p, jour, calculer, sans_niveau), sortie)
    return demandes


def niveaux(sortie, code='prudence'):
    return next(i for i in json.loads(sortie.read_text())['indices'] if i['code'] == code)


def test_inscrire_un_niveau_apres_l_autre(tmp_path):
    octets, sortie = publie(tmp_path)
    for (jour, valeur, n) in zip(jours_de('2026-12', '2027-01', '2027-02'), (100, 101.2345, 99.5), (0, 2, 2)):
        assert {base for _, _, base in inscrire(octets, sortie, jour, valeur, n_evenements=n)} == {100}
    i = niveaux(sortie)
    assert [l[:6] for l in i['niveaux']] == [['2026-12-31', 100, 0, 8, 1, 0], ['2027-01-29', 101.2345, 0, 8, 1, 2], ['2027-02-26', 99.5, 0, 8, 1, 2]]
    assert i['mois_sans_niveau'] == []
    # l'empreinte du fichier exact des événements : la même tant qu'il ne change pas
    vide, deux = (im.empreinte(fichier_d_evenements(octets, n)) for n in (0, 2))
    assert [l[6] for l in i['niveaux']] == [vide, deux, deux]
    assert niveaux(sortie, 'rentabilite')['niveaux'] == []  # un indice à la fois
    texte = sortie.read_text()
    assert f'["2027-01-29", 101.2345, 0, 8, 1, 2, "{deux}"]' in texte and 'PRU' not in texte and CLE not in texte  # un niveau par ligne ; ni symbole, ni part, ni clé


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


def test_inscrire_jamais_moins_d_evenements_ni_plus_de_societes(tmp_path):
    """Un fichier d'événements oublié, vide ou d'avant : le niveau serait faux sans que rien ne le dise."""
    octets, sortie = publie(tmp_path)
    dec, jan, fev = jours_de('2026-12', '2027-01', '2027-02')
    inscrire(octets, sortie, dec)
    inscrire(octets, sortie, jan, 101, societes=7, n_evenements=2)
    avant = sortie.read_bytes()
    for n in (0, 1):
        with pytest.raises(im.Refus, match=f'{n} événements.*2 sont déjà publiés'):
            inscrire(octets, sortie, fev, societes=7, n_evenements=n)
    with pytest.raises(im.Refus, match='une société revient'):
        inscrire(octets, sortie, fev, societes=8, n_evenements=2)
    assert sortie.read_bytes() == avant
    inscrire(octets, sortie, fev, 102, societes=6, n_evenements=3)
    mars, = jours_de('2027-03')
    inscrire(octets, sortie, mars, 103, societes=7, n_evenements=3, avant=102.4)  # une sortie inscrite par erreur, corrigée : la société revient, et l'écart le dit
    assert niveaux(sortie)['niveaux'][-1][1:4] == [103, 0.4, 7]


def test_une_erreur_trouvee_apres_coup_se_corrige_au_niveau_suivant(tmp_path):
    """Le niveau publié reste ; le suivant est juste, et l'écart est écrit à côté."""
    octets, sortie = publie(tmp_path)
    dec, jan, fev, mars = jours_de('2026-12', '2027-01', '2027-02', '2027-03')
    inscrire(octets, sortie, dec)
    inscrire(octets, sortie, jan, 98)
    avant = niveaux(sortie)['niveaux']
    assert inscrire(octets, sortie, fev, 101, n_evenements=1, avant=100.00004) == [(DECEMBRE, '2027-02-26', 100), (DECEMBRE, JANVIER, 100)]
    assert niveaux(sortie)['niveaux'][:2] == avant and niveaux(sortie)['niveaux'][2][:3] == ['2027-02-26', 101, 2]  # le 98 aurait dû être 100
    inscrire(octets, sortie, mars, 103, n_evenements=1)
    assert niveaux(sortie)['niveaux'][3][:3] == ['2027-03-31', 103, 0]  # février était juste : plus rien à corriger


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
    with pytest.raises(im.Refus, match='ne sont pas les listes'):
        inscrire(octets.replace(b'PRU0', b'PRU9'), sortie, dec)
    with open(tmp_path / 'prive' / 'redressement-2026-12-31.json', 'rb') as f:
        autre = json.loads(f.read())
    with pytest.raises(im.Refus, match='ne sont pas les listes'):
        inscrire(json.dumps({**autre, 'indice': 'prudence'}).encode(), sortie, dec)
    with pytest.raises(im.Refus, match='indice inconnu'):
        inscrire(json.dumps({**autre, 'indice': 'sante'}).encode(), sortie, dec)


def deuxieme_annee(octets, sortie, an=2027):
    """La liste du 31 décembre d'une autre année, publiée à la suite des premières."""
    neuve = octets.replace(b'"date": "2026-12-31"', f'"date": "{an}-12-31"'.encode()).replace(b'"depart": "2026-12-31"', f'"depart": "{an}-12-31"'.encode())
    p = im.lire_publie(sortie)
    for i in p['indices']:
        i['listes'].append({**i['listes'][0], 'date': f'{an}-12-31', 'empreinte': im.empreinte(neuve)})
    im.ecrire_publie(p, sortie)
    return neuve


ONZE = [f'2027-{m:02}' for m in range(1, 12)]


def test_inscrire_la_deuxieme_annee(tmp_path):
    """Le 31/12/2027 se calcule encore avec l'ancienne liste ; ensuite, la nouvelle part du niveau que l'ancienne atteint ce jour-là, recalculé."""
    octets, sortie = publie(tmp_path)
    neuve = deuxieme_annee(octets, sortie)
    dec, dec2 = jours_de('2026-12', '2027-12')
    inscrire(octets, sortie, dec)
    for fausses in (neuve, [octets, neuve]):
        with pytest.raises(im.Refus, match='ne sont pas les listes'):
            inscrire(fausses, sortie, dec2, sans_niveau=ONZE)
    assert inscrire(octets, sortie, dec2, 131.5, societes=6, n_evenements=3, sans_niveau=ONZE)[0] == (DECEMBRE, '2027-12-31', 100)
    janvier, fevrier = date(2028, 1, 31), date(2028, 2, 29)
    for fausses in (octets, neuve, [neuve, octets], [octets, octets]):
        with pytest.raises(im.Refus, match='ne sont pas les listes'):
            inscrire(fausses, sortie, janvier, n_evenements=3)
    demandes = inscrire([octets, neuve], sortie, janvier, 140, n_evenements=3)  # huit sociétés : une autre liste
    assert demandes == [(DECEMBRE, '2027-12-31', 100), ('2027-12-31', '2028-01-31', 131.5), (DECEMBRE, '2027-12-31', 100)]
    ligne = niveaux(sortie)['niveaux'][-1]
    assert ligne[:6] == ['2028-01-31', 140, 0, 8, 1, 6]  # les événements des deux listes…
    assert ligne[6] == hashlib.sha256(fichier_d_evenements(octets, 3) + fichier_d_evenements(neuve, 3)).hexdigest()  # … et l'empreinte de leurs fichiers bout à bout
    with pytest.raises(im.Refus, match='événements'):
        inscrire([octets, neuve], sortie, fevrier, n_evenements=2)


def test_une_erreur_trouvee_apres_le_changement_de_liste_se_corrige_aussi(tmp_path):
    """Une division de novembre 2027, visible au rapport de février 2028 : la nouvelle liste repart du niveau juste, pas de celui qui a été publié."""
    octets, sortie = publie(tmp_path)
    neuve = deuxieme_annee(octets, sortie)
    dec, dec2 = jours_de('2026-12', '2027-12')
    inscrire(octets, sortie, dec)
    inscrire(octets, sortie, dec2, 98.2, sans_niveau=ONZE)
    avant = niveaux(sortie)['niveaux']
    demandes = inscrire([octets, neuve], sortie, date(2028, 1, 31), 101, n_evenements=1, avant=100)
    assert demandes[1] == ('2027-12-31', '2028-01-31', 100) and niveaux(sortie)['niveaux'] == [*avant, ['2028-01-31', 101, 1.8, 8, 1, 2, niveaux(sortie)['niveaux'][-1][6]]]


def test_le_mois_du_changement_de_liste_peut_se_sauter(tmp_path):
    """Le niveau de ce jour-là se recalcule, publié ou non."""
    octets, sortie = publie(tmp_path)
    neuve = deuxieme_annee(octets, sortie)
    inscrire(octets, sortie, JOUR)
    demandes = inscrire([octets, neuve], sortie, date(2028, 1, 31), 104, sans_niveau=ONZE + ['2027-12'])
    assert demandes[:2] == [(DECEMBRE, '2027-12-31', 100), ('2027-12-31', '2028-01-31', 100)] and demandes[2:] == [(DECEMBRE, DECEMBRE, 100)]


def test_la_chaine_de_trois_listes():
    """Chaque liste, de son départ à celui de la suivante ; le niveau est le produit de leurs variations."""
    trois = [({'date': f'{a}-12-31'}, []) for a in (2026, 2027, 2028)]
    fois = {2026: 1.1, 2027: 0.5, 2028: 2.0}
    def calculer(liste, evenements, le, base):
        return {'niveau': round(base * (1 if le.isoformat() == liste['date'] else fois[int(liste['date'][:4])]), 4), 'evenements': 1}
    niveau_au = lambda jour: im.chaine(trois, date.fromisoformat(jour), calculer)
    assert [niveau_au(j)['niveau'] for j in ('2026-12-31', '2027-06-30', '2027-12-31', '2028-01-31', '2028-12-29', '2029-01-31')] == [100, 110, 110, 55, 55, 110]
    assert niveau_au('2029-01-31')['maillons'] == [['2027-12-31', 110], ['2028-12-31', 55]] and niveau_au('2029-01-31')['evenements'] == 3


def _ligne(k, colonne, valeur):
    return lambda p: p['indices'][0]['niveaux'][k].__setitem__(colonne, valeur)


ABIMES = {
    'format': lambda p: p.update(format=2), 'colonnes': lambda p: p['colonnes'].reverse(), 'aucun indice': lambda p: p.update(indices=[]),
    'indices en désordre': lambda p: p['indices'].reverse(), 'indice en double': lambda p: p['indices'].append(p['indices'][-1]),
    'suivi': lambda p: p['suivi'][0]['regles'].pop(), 'sans suivi': lambda p: p.update(suivi=[]),
    'ordre': lambda p: p['indices'][0]['niveaux'].reverse(), 'deux lignes échangées': lambda p: p['indices'][0]['niveaux'].insert(1, p['indices'][0]['niveaux'].pop(2)),
    'double': lambda p: p['indices'][0]['niveaux'].append(p['indices'][0]['niveaux'][-1]), 'départ autre que 100': _ligne(0, 1, 99),
    'trou': lambda p: p['indices'][0]['niveaux'].pop(1), 'mois en trop': lambda p: p['indices'][0]['mois_sans_niveau'].append('2027-01'),
    'niveau négatif': _ligne(1, 1, -1), 'niveau en texte': _ligne(1, 1, '101'), 'moins qu\'aucune société': _ligne(-1, 3, -1),
    'plus de sociétés que la liste': _ligne(0, 3, 9), 'une société qui revient': _ligne(1, 3, 7), 'plus d\'anciennes que de sociétés': _ligne(1, 4, 9),
    'un événement qui disparaît': _ligne(1, 5, 1), 'événements négatifs': _ligne(0, 5, -1), 'empreinte des événements': _ligne(1, 6, 'AAA'),
    'correction au départ': _ligne(0, 2, 1), 'correction en texte': _ligne(1, 2, '1'),
    'colonne de moins': lambda p: p['indices'][0]['niveaux'][1].pop(), 'règle': lambda p: p['indices'][0]['regles'].pop(),
    'symbole': lambda p: p['indices'][1].update(nom='AAA'), 'liste sans date': lambda p: p['indices'][2]['listes'][0].pop('date'),
    'empreinte de la méthode': lambda p: p['indices'][2]['listes'][0].update(empreinte_methode='AAA'), 'base': lambda p: p['indices'][0].update(base=1000)}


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
    if quoi not in ('sans suivi', 'suivi'):  # celui du programme prend la place
        with pytest.raises(im.Refus):
            im.ecrire_publie(p, sortie)
    assert sortie.read_bytes() == avant and not os.path.exists(f'{sortie}.tmp')


def test_un_fichier_public_coupe(tmp_path):
    octets, sortie = publie(tmp_path)
    sortie.write_text(sortie.read_text()[:500])
    with pytest.raises(im.Refus, match='illisible'):
        inscrire(octets, sortie, JOUR)
    with pytest.raises(im.Refus, match='absent'):
        im.lire_publie(tmp_path / 'rien.json')


def test_inscrire_en_entier_depuis_les_fichiers(tmp_path, capsys, monkeypatch):
    """De la liste figée au fichier public, avec des fichiers de la SEC ; le journal ne nomme aucune société."""
    monkeypatch.setattr(im, 'symboles_actuels', lambda: {1: (1, ['AAA'])})
    ecrire_fichiers(tmp_path / 'sec')
    ecrire_archive(tmp_path / 'faits.zip', ciks=(1,))
    octets, sortie = publie(tmp_path)
    une = json.dumps({**json.loads(octets), 'societes': [{'symbole': 'AAA', 'nom': 'Societe AAA', 'cik': 1, 'cours': 20.0, 'date_cours': NOVEMBRE}]}).encode()
    p = im.lire_publie(sortie)
    p['indices'][0]['listes'][0].update(societes=1, empreinte=im.empreinte(une))
    im.ecrire_publie(p, sortie)
    assert im.main(['inscrire', str(tmp_path / 'prive'), 'prudence', '--clotures', 'x', '--faits', 'y', '--sortie', str(sortie), '--seance', DECEMBRE]) == 1
    assert 'ne sont pas les listes' in capsys.readouterr().out  # la liste du dossier n'est plus celle qui est publiée
    (tmp_path / 'prive' / 'prudence-2026-12-31.json').write_bytes(une)
    evs = tmp_path / 'prive' / 'prudence-2026-12-31-evenements.json'
    commande = ['inscrire', str(tmp_path / 'prive'), 'prudence', '--clotures', str(tmp_path / 'sec'), '--faits', str(tmp_path / 'faits.zip'), '--sortie', str(sortie), '--seance']
    assert im.main(commande + [DECEMBRE]) == 0 and im.main(commande + [JANVIER]) == 0
    dit, e = capsys.readouterr().out, im.empreinte(evs.read_bytes())
    assert niveaux(sortie)['niveaux'] == [[DECEMBRE, 100, 0, 1, 0, 0, e], [JANVIER, 101, 0, 1, 0, 0, e]] and 'AAA' not in dit and '101' in dit
    assert im.main(commande + [JANVIER]) == 1 and 'déjà publié' in capsys.readouterr().out
    assert im.main(commande + ['2027-02-10']) == 1 and 'dernière séance' in capsys.readouterr().out


def test_deux_listes_en_entier_depuis_les_fichiers(tmp_path, capsys, monkeypatch):
    """Une seconde liste (ici dès le 29 janvier, pour garder de petits fichiers), puis une division de la première découverte après coup."""
    monkeypatch.setattr(im, 'symboles_actuels', lambda: {1: (1, ['AAA'])})
    prive, sortie = tmp_path / 'prive', tmp_path / 'p.json'
    ecrire_fichiers(tmp_path / 'sec', dernier=date(2027, 4, 14))
    ecrire_archive(tmp_path / 'faits.zip', ciks=(1,), faite_le=(2027, 3, 31))
    d = foule()
    monkeypatch.setattr(im, 'charger', lambda: d)
    im.figer(im.choisir(d, JOUR), str(prive), aujourdhui=JOUR)
    im.publier(prive, JOUR, sortie)
    p, elle = im.lire_publie(sortie), {'symbole': 'AAA', 'nom': 'Societe AAA', 'cik': 1, 'cours': 20.0}
    i = p['indices'][0]
    for jour, vue in ((DECEMBRE, NOVEMBRE), (JANVIER, '2027-01-15')):
        octets = json.dumps({**liste(), 'date': jour, 'depart': jour, 'societes': [{**elle, 'date_cours': vue}]}).encode()
        (prive / f'prudence-{jour}.json').write_bytes(octets)
        (prive / f'prudence-{jour}-evenements.json').write_bytes(evenements(jour=jour))
        neuve = {**i['listes'][0], 'date': jour, 'societes': 1, 'empreinte': im.empreinte(octets)}
        i['listes'] = [neuve] if jour == DECEMBRE else [*i['listes'], neuve]
    im.ecrire_publie(p, sortie)
    fichiers = ['--clotures', str(tmp_path / 'sec'), '--faits', str(tmp_path / 'faits.zip')]
    lancer = lambda jour: im.main(['inscrire', str(prive), 'prudence', *fichiers, '--sortie', str(sortie), '--seance', jour])
    assert [lancer(j) for j in (DECEMBRE, JANVIER, '2027-02-26')] == [0, 0, 0]
    assert [l[:6] for l in niveaux(sortie)['niveaux']] == [[DECEMBRE, 100, 0, 1, 0, 0], [JANVIER, 101, 0, 1, 0, 0], ['2027-02-26', 101, 0, 1, 0, 0]]
    # onze actions pour dix le 20 janvier, lues en mars : la première liste avait en fait gagné 2,1 %
    (prive / 'prudence-2026-12-31-evenements.json').write_bytes(evenements(ev('division', '2027-01-20', 1, rapport=1.1)))
    capsys.readouterr()
    assert lancer('2027-03-31') == 0 and niveaux(sortie)['niveaux'][-1][:6] == ['2027-03-31', 102.1, 1.1, 1, 0, 1]
    assert 'correction 1.1' in capsys.readouterr().out
    assert im.main(['niveau', str(prive), 'prudence', *fichiers, '--seance', '2027-03-31']) == 0  # le même calcul, sans le fichier public
    r = json.loads(capsys.readouterr().out)
    assert r['niveau'] == 102.1 and r['maillons'] == [[JANVIER, 102.1]] and r['evenements'] == 1
    os.rename(prive / f'prudence-{JANVIER}.json', tmp_path / 'ailleurs.json')
    assert lancer('2027-04-30') == 1 and f'prudence-{JANVIER}.json' in capsys.readouterr().out  # publiée, donc exigée
    os.rename(tmp_path / 'ailleurs.json', prive / f'prudence-{JANVIER}.json')
    (prive / 'prudence-2027-02-26.json').write_text('{}')  # jamais publiée : elle ne compte pas
    assert lancer('2027-04-30') == 1 and 'faits.zip est du 2027-03-31' in capsys.readouterr().out  # ses fichiers sont bons ; l'archive, trop vieille
    os.remove(prive / 'prudence-2026-12-31-evenements.json')
    assert lancer('2027-04-30') == 1 and 'prudence-2026-12-31-evenements.json' in capsys.readouterr().out


# --- La ligne de commande ---------------------------------------------------------------------------------------------------

def test_de_choisir_a_verifier_sans_montrer_un_symbole(tmp_path, monkeypatch, capsys):
    """Le journal d'un robot public est public : les commandes d'avant la publication ne disent que des nombres."""
    d = foule(**{f'PRU{i}': dict(liquidite=1.0, ca_m=5000.0 + i) for i in range(3, 8)})
    monkeypatch.setattr(im, 'charger', lambda: d)
    monkeypatch.setattr(im, 'date_du_jour', lambda: JOUR)
    prive, sortie = str(tmp_path / 'prive'), str(tmp_path / 'p.json')
    assert im.main(['choisir', '--jour', '2026-12-31']) == 0
    assert im.main(['figer', prive]) == 0
    assert im.main(['publier', prive, '--sortie', sortie]) == 0
    assert im.main(['verifier', os.path.join(prive, 'rentabilite-2026-12-31.json'), '--publie', sortie]) == 0
    dit = capsys.readouterr().out
    assert dit.count("Fundlib Prudence : 3 sociétés ; attention, moins de cinq : 70% de l'indice n'est pas placé") == 3 and not re.search(r'\b(PRU|QX)\d', dit)
    assert im.main(['figer', prive]) == 1 and 'existe déjà' in capsys.readouterr().out
    monkeypatch.setitem(im.CONNUES['prudence'], 'per', 2.0)  # une borne franchie
    assert im.main(['choisir']) == 1 and 'Fundlib Prudence, hors de ses bornes' in capsys.readouterr().out
    assert im.main(['figer', prive + '2']) == 1 and im.main(['publier', prive + '2', '--sortie', sortie + '2']) == 1
    assert 'pas de liste ce jour-là' in capsys.readouterr().out
    assert im.main(['figer', prive + '3', '--passer-outre', 'prudence']) == 0


def test_les_vrais_fichiers_du_depot_se_lisent():
    d = im.charger()
    assert set(d['empreintes']) == {*im.FICHIERS, im.PROGRAMME, im.METHODE} and all(re.fullmatch('[0-9a-f]{64}', x) for x in d['empreintes'].values())
    assert d['comptes']['societes'] and d['cours']['societes'] and d['societes']['societes'] and d['secteurs_base']
    assert im.symboles_actuels()[1652044] == (1652044, ['GOOGL', 'GOOG', 'GOOGM', 'GOOGN'])
    with open(os.path.join(RACINE, 'comptes-us.json'), encoding='utf-8') as f:
        changees = {s: v for s, v in json.load(f)['societes'].items() if v.get('ancien_cik')}
    for s, v in changees.items():  # ExxonMobil, tant que ses comptes annuels sont encore sous l'ancien numéro
        assert im.symboles_actuels()[v['ancien_cik']][0] == v['cik'] and im.symboles_actuels()[v['cik']][1][0] == s
