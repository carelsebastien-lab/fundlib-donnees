"""Le robot des clôtures américaines (edgar/construire_cours_us.py) : des fichiers « Fails-to-Deliver » de la SEC à cours-us.json.

Les cas viennent des vrais fichiers de 2026 et des vrais rapports, réduits aux lignes et aux étiquettes utiles
(donnees/cours-us-cas.json.gz). Un cas inventé porte un nom inventé."""
import copy
import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import zipfile
import zlib
from datetime import date

import pytest

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(ICI), 'edgar'))
import construire_cours_us as robot  # noqa: E402
import evenements_sec as ev  # noqa: E402
import nombre_actions as na  # noqa: E402
import prix_sec as px  # noqa: E402

with gzip.open(os.path.join(ICI, 'donnees', 'cours-us-cas.json.gz')) as _f:
    CAS = json.load(_f)
FERMES = px.fermetures()
PREPARE = date(2026, 12, 24)


def ecrire_zip(chemin, lignes, fin=None):
    """Un fichier comme ceux de la SEC : l'en-tête, les lignes, puis les deux lignes de contrôle."""
    texte = '\r\n'.join([px.EN_TETE] + lignes + ([f'Trailer record count {len(lignes)}', 'Trailer total quantity of shares 1'] if fin is None else fin))
    with zipfile.ZipFile(chemin, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr(os.path.basename(chemin)[:-4], texte.encode('latin-1'))


def ecrire_index(dossier, index=None):
    """Les index trimestriels de la SEC : leur en-tête, puis les vraies lignes des sociétés figées."""
    for trimestre, lignes in (index or CAS['index']).items():
        texte = '\n'.join(['Description:           Master Index of EDGAR Dissemination Feed by Form Type', '', ev.EN_TETE, '-' * 141] + lignes) + '\n'
        with gzip.open(dossier / f'form-{trimestre[:4]}-QTR{trimestre[5]}.gz', 'wt', encoding='latin-1') as f:
            f.write(texte)


def lancer(tmp_path, monkeypatch, symboles=None, lignes=None, comptes=None, faits=None, jour=PREPARE, forcer=False, sauf=()):
    """Le robot en entier, sans internet, sur les cas figés. Renvoie cours-us.json, une société : {colonne: valeur}."""
    cache = tmp_path / 'cache'
    cache.mkdir(exist_ok=True)
    comptes = comptes or CAS['comptes']
    if symboles:
        comptes = dict(comptes, societes={s: comptes['societes'][s] for s in symboles})
    (tmp_path / 'comptes-us.json').write_text(json.dumps(dict(comptes, prepare_le='2026-12-24')))
    for nom, l in (lignes or CAS['lignes']).items():
        if nom not in sauf:
            ecrire_zip(cache / f'{nom}.zip', l)
    with zipfile.ZipFile(cache / 'companyfacts.zip', 'w') as z:
        for cik, d in (faits or CAS['faits']).items():
            z.writestr(f'CIK{int(cik):010d}.json', json.dumps(d))
    ecrire_index(cache)
    for cik, d in CAS['soumissions'].items():
        if not (cache / f'submissions-{cik}.json').exists():
            (cache / f'submissions-{cik}.json').write_text(json.dumps(d))
    monkeypatch.setattr(robot, 'CACHE', str(cache))
    monkeypatch.setattr(robot, 'HORS_LIGNE', True)
    monkeypatch.setattr(robot, 'RACINE', str(tmp_path))
    monkeypatch.setenv('FORCER', '1' if forcer else '')
    monkeypatch.setenv('REFAIRE', '')
    robot.main(jour)
    d = json.loads((tmp_path / 'cours-us.json').read_text())
    return d, {s: dict(zip(d['colonnes'], l)) for s, l in d['societes'].items()}


@pytest.fixture(scope='module')
def tout(tmp_path_factory):
    with pytest.MonkeyPatch.context() as m:
        return lancer(tmp_path_factory.mktemp('cours'), m)


# --- La séance ----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('ligne, seance', [
    ('2026-11-30', '2026-11-27'),  # un lundi : le vendredi
    ('2026-11-27', '2026-11-25'),  # le lendemain de Thanksgiving
    ('2026-11-12', '2026-11-11'),  # le 11 novembre, la bourse est ouverte, mais aucun titre n'est livré : pas de ligne ce jour-là
    ('2026-07-06', '2026-07-02'),  # le 3 juillet 2026, fermé pour le 4
    ('2027-01-04', '2026-12-31'),
    ('2026-01-02', '2025-12-31'),
])
def test_le_prix_d_une_ligne_est_la_cloture_de_la_seance_d_avant(ligne, seance):
    assert px.seance_avant(date.fromisoformat(ligne), FERMES).isoformat() == seance


def test_au_dela_de_la_liste_des_jours_fermes_le_robot_s_arrete():
    with pytest.raises(ValueError, match='jours-fermes'):
        px.seance_avant(date(2028, 1, 4), FERMES)


@pytest.mark.parametrize('jour, nom', [('2026-12-24', 'cnsfails202611b'), ('2026-12-17', 'cnsfails202611b'), ('2026-12-16', 'cnsfails202611a'),
                                       ('2026-12-02', 'cnsfails202611a'), ('2026-12-01', 'cnsfails202610b'), ('2027-01-02', 'cnsfails202612a'),
                                       ('2027-01-01', 'cnsfails202611b')])
def test_le_fichier_attendu_ce_jour_la(jour, nom):
    assert px.fichiers(date.fromisoformat(jour), 2)[0] == nom


def test_les_fichiers_d_avant():
    assert px.fichiers(date(2027, 1, 17), 4) == ['cnsfails202612b', 'cnsfails202612a', 'cnsfails202611b', 'cnsfails202611a']


# --- Le fichier ---------------------------------------------------------------------------------------------------------

def test_fichier_coupe_page_html_ou_autres_colonnes(tmp_path):
    lignes = CAS['lignes']['cnsfails202611b'][:20]
    bon = tmp_path / 'cnsfails202611b.zip'
    ecrire_zip(bon, lignes)
    assert len(px.lire_fichier(str(bon))) == 20
    contenu = bon.read_bytes()
    trouve = False
    for i in range(60, len(contenu) - 60, 7):  # un octet changé au milieu : la décompression échoue, ou la somme de contrôle
        (tmp_path / 'abime.zip').write_bytes(contenu[:i] + bytes([contenu[i] ^ 0xFF]) + contenu[i + 1:])
        try:
            px.lire_fichier(str(tmp_path / 'abime.zip'))
        except px.FichierIllisible as e:
            trouve = trouve or isinstance(e.__cause__, zlib.error)
    assert trouve
    (tmp_path / 'coupe.zip').write_bytes(contenu[:len(contenu) // 2])
    (tmp_path / 'page.zip').write_text('<!DOCTYPE html>\n<html lang="en"><title>SEC.gov | Oops! Page Not Found.</title>')
    (tmp_path / 'vide.zip').write_bytes(b'')
    ecrire_zip(tmp_path / 'sans_fin.zip', lignes, fin=[])  # le texte s'arrête avant ses lignes de contrôle
    ecrire_zip(tmp_path / 'manque.zip', lignes[:15], fin=['Trailer record count 20', 'Trailer total quantity of shares 1'])
    for nom in ('coupe', 'page', 'vide', 'sans_fin', 'manque'):
        with pytest.raises(px.FichierIllisible):
            px.lire_fichier(str(tmp_path / f'{nom}.zip'))
    with zipfile.ZipFile(tmp_path / 'colonnes.zip', 'w') as z:
        z.writestr('x', 'SETTLEMENT DATE|CUSIP|SYMBOL|PRICE\r\n20261130|1|KO|97.40\r\nTrailer record count 1')
    with pytest.raises(px.FichierIllisible):
        px.lire_fichier(str(tmp_path / 'colonnes.zip'))


def test_un_prix_absent_n_est_pas_un_prix(tmp_path):
    ecrire_zip(tmp_path / 'x.zip', ['20261124|191216100|KO|5|COCA-COLA CO|95.88', '20261130|191216100|KO|5|COCA-COLA CO|.', '20261130|1|KOZ|5|AUTRE|0.00'])
    series = px.series([str(tmp_path / 'x.zip')], {'KO', 'KOZ'}, FERMES)
    assert [(x.seance, x.cours) for x in series['KO']] == [('2026-11-23', 95.88)] and 'KOZ' not in series


# --- Le bon titre -------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('nom, description', [
    ('COCA COLA CO', 'COCA-COLA CO'), ('BERKSHIRE HATHAWAY INC', 'BERKSHIRE HATHWY INC(HLDG CO)B'), ('FNB CORP/PA/', 'F N B CORP (PA)'),
    ('AAR CORP', 'A A R CORP'), ('C3.ai, Inc.', 'C3 AI INC CL A (DE)'), ('JD.com, Inc.', 'JD COM INC SPON ADS REPSTG COM'), ('ST JOE Co', 'ST.JOE COMPANY(THE)'),
    ('US BANCORP \\DE\\', 'U.S.BANCORP (NEW)'), ('INTERNATIONAL BUSINESS MACHINES CORP', 'INTL BUS MACHS CORP'), ('BROWN FORMAN CORP', 'BROWN-FORMAN CORP CL-A'),
    ('Check Point Software Technologies Ltd', 'CHECK POINT SOFTWR TECHNLS LTD'), ('APTARGROUP, INC.', 'APTAGROUP INC')])
def test_le_nom_de_la_sec_reconnait_la_societe(nom, description):
    assert px.meme_nom(nom, description)


@pytest.mark.parametrize('nom, description', [
    ('ONEOK INC /NEW/', 'FALCON TOPCO INC COM'), ('MetroCity Bankshares, Inc.', 'SEFTON RESOURCES INC ORDINARY'), ('CREDIT SUISSE AG', 'UBS AG ETRACS GOLD SHS CVD CAL'),
    ('AMERICAN AIRLINES GROUP INC', 'AMERICAN BATTERY TECH CO COM'), ('First Solar, Inc.', 'FIRST FINL CORP COM')])
def test_un_symbole_qui_a_change_de_mains(nom, description):
    assert not px.meme_nom(nom, description)


@pytest.mark.parametrize('description, genre', [
    ('COCA-COLA CO', 'action'), ('BROOKFIELD FIN INC SUB NT 4.62', 'autre'), ('CHS INC PFD CL B SER 4', 'autre'), ('REZOLVE AI PLC WT EXP (GBR) 08', 'autre'),
    ('CXAPP INC. WARRANT', 'autre'), ('JPMORGAN CHASE& CO DEP SHS REP', 'autre'), ('APEX TECH ACQUISITION INC. USD RT', 'autre'), ('CHURCHILL CAP CORP UNIT 1 COM', 'autre'),
    ('CROSSAMERICA PARTNERS LP UNIT', 'action'), ('MACH NAT RES LP COM UNIT LTD P', 'action'), ('BANK OF NT BUTTERFIELD & SON', 'action'),
    ('WARRIOR MET COAL INC COM', 'action'), ('PREFORMED LINE PRODS CO', 'action'),
    ('ALIBABA GROUP HLDG LTD SPONSOR', 'certificat'), ('IMMUNOCORE HLDGS PLC ADS', 'certificat'), ('BEONE MEDICINES LTD. AMERICAN', 'certificat'),
    ('NANO DIMENSION LTD SPONSORED A', 'certificat'), ('NEW ENGLAND RLTY L.P. DEP RECP', 'certificat'), ('BANCO BRADESCO ADS REP ONE PFD', 'certificat'),
    ('SPONSORED BRANDS INC COM', 'action'), ('BANK OF AMERICA CORP', 'action')])
def test_action_preference_bon_ou_certificat(description, genre):
    assert px.genre(description) == genre


def test_symboles_de_preference_et_note_cotee_jamais_a_la_place_de_l_action(tout):
    _, s = tout
    assert 'AHL-PD' not in s  # Aspen Insurance : seules ses actions de préférence sont cotées
    assert 'BNH' not in s     # une dette cotée, rangée sous le nom de Brookfield


def test_symbole_passe_a_une_autre_societe(tmp_path, monkeypatch):
    """Falcon Topco sous le symbole d'ONEOK : sans relecture à la main, pas de cours."""
    monkeypatch.setattr(robot, 'lire_relus', lambda: {})
    _, s = lancer(tmp_path, monkeypatch, ['OKE', 'KO', 'MCBS'])
    assert set(s) == {'KO'}


def test_titre_relu_a_la_main(tout):
    _, s = tout
    assert s['OKE']['cours'] == 87.74 and s['MCBS']['cours'] == 35.18 and s['GE']['cours'] == 323.94


def test_ancien_nom_declare_a_la_sec(tmp_path, monkeypatch):
    lignes = {n: [x.replace('COCA-COLA CO', 'PEMBERTON TONIC CO') for x in l] for n, l in CAS['lignes'].items()}
    (tmp_path / 'cache').mkdir()
    fiche = tmp_path / 'cache' / 'submissions-21344.json'
    fiche.write_text('{"formerNames": []}')
    _, s = lancer(tmp_path, monkeypatch, ['KO', 'MA'], lignes=lignes)
    assert set(s) == {'MA'}
    fiche.write_text(json.dumps({'formerNames': [{'name': 'PEMBERTON TONIC CO', 'from': '2005-01-01', 'to': '2026-10-01'}]}))
    _, s = lancer(tmp_path, monkeypatch, ['KO', 'MA'], lignes=lignes, forcer=True)
    assert s['KO']['cours'] == 97.4


def test_une_mauvaise_reponse_sur_les_noms_arrete_le_robot(tmp_path, monkeypatch):
    """Sans la liste de ses anciens noms, une société perdrait sa ligne sans bruit."""
    monkeypatch.setattr(robot, 'CACHE', str(tmp_path))
    robot._SOUMISSIONS.clear()

    def refuse(*a):
        raise urllib.error.HTTPError('x', 403, 'Forbidden', {}, None)
    monkeypatch.setattr(robot, 'fichier', refuse)
    with pytest.raises(SystemExit, match='submissions-21344.*403'):
        robot.anciens_noms(21344)
    (tmp_path / 'submissions-21344.json').write_text('<html>Undeclared Automated Tool</html>')
    monkeypatch.setattr(robot, 'fichier', lambda nom, adresse: str(tmp_path / nom))
    with pytest.raises(SystemExit, match='submissions-21344'):
        robot.anciens_noms(21344)


# --- Les rapports d'une société ------------------------------------------------------------------------------------------

def rapports(symbole, faits=None):
    """Tous les rapports d'une société dans l'archive figée, comme le robot les réunit."""
    with tempfile.TemporaryDirectory() as dossier:
        chemin = os.path.join(dossier, 'companyfacts.zip')
        with zipfile.ZipFile(chemin, 'w') as z:
            for cik, d in (faits or CAS['faits']).items():
                z.writestr(f'CIK{int(cik):010d}.json', json.dumps(d))
        numeros = robot.numeros(CAS['comptes']['societes'][symbole])
        (_, d), = robot.lire_societes(chemin, {numeros[0]: numeros})
    return d


def test_les_deux_numeros_d_une_societe(tout):
    """Enviri : ses comptes sont sous l'ancien numéro, ses rapports d'après la scission sous le nouveau, avec trois fois moins d'actions."""
    _, s = tout
    assert na.nombre(rapports('NVRI'), na.dernier(rapports('NVRI'), '2026-11-27'), '2026-11-27')[:2] == (28192502, '2026-10-30')
    assert s['NVRI']['capitalisation_m'] == round(s['NVRI']['cours'] * 28.192502, 1) and s['NVRI']['per'] is None
    # ExxonMobil : ses comptes de 2025 sous l'ancien numéro, son compte d'actions sous le nouveau
    assert s['XOM']['capitalisation_m'] == round(160.18 * 4079.222444, 1) and s['XOM']['per'] == round(160.18 / 6.7, 2)


def test_un_rapport_range_sous_une_filiale(tout):
    """NextEra : ses rapports de juillet et d'octobre 2026, communs avec Florida Power & Light, ne sont dans l'archive que sous celle-ci."""
    _, s = tout
    assert na.dernier(rapports('NEE'), '2026-11-27').startswith('0000753308-26')
    assert s['NEE']['capitalisation_m'] == round(s['NEE']['cours'] * 2097.306049, 1)


def test_le_rapport_d_une_filiale_n_est_pas_celui_de_la_societe():
    """Ameriprise dépose aussi, avec son propre numéro, les rapports d'une filiale de 100 000 actions : aucun chiffre commun avec les siens."""
    d = rapports('AMP')
    assert {na.page_de_garde(x)[0] for x in d.values() if na.page_de_garde(x)}.isdisjoint({100000}) and len(d) >= 5
    assert any(int(f['accn'][:10]) == 820027 for f in CAS['faits']['727892']['facts']['dei'][na.GARDE]['units']['shares'])


# --- La capitalisation et le PER ----------------------------------------------------------------------------------------

def test_coca_cola(tout):
    d, s = tout
    assert (d['source'], d['prepare_le'], d['seance']) == ('SEC, Fails-to-Deliver Data', '2026-12-24', '2026-11-27')
    assert d['colonnes'] == ['date', 'cours', 'capitalisation_m', 'per', 'exercice'] and set(d) == {'source', 'prepare_le', 'seance', 'colonnes', 'societes'}
    # 4 301 902 335 actions au 26/10 ; bénéfice dilué par action 2025 : 3,04 $
    assert d['societes']['KO'] == ['2026-11-27', 97.4, round(97.4 * 4301.902335, 1), round(97.4 / 3.04, 2), '2025-12-31']
    # l'exercice du PER, tel que comptes-us.json le nomme ; rien sans PER
    assert s['HEI']['exercice'] == '2026-10-31' and s['CRM']['exercice'] == '2026-01-31'
    assert all((l['exercice'] is None) == (l['per'] is None) for l in s.values()) and s['INTC']['exercice'] is None


def test_alphabet_deux_categories_au_meme_prix(tout):
    _, s = tout
    # la page de garde compte chaque catégorie à part : c'est le bilan au 30/09 qui donne le total, 12 294 millions
    assert s['GOOGL']['cours'] == 274.96 and s['GOOGL']['capitalisation_m'] == round(274.96 * 12294, 1)
    assert s['GOOG']['cours'] == 272.44 and s['GOOG']['capitalisation_m'] == s['GOOGL']['capitalisation_m']
    assert s['GOOGL']['per'] == round(274.96 / 10.81, 2) and s['GOOG']['per'] == round(272.44 / 10.81, 2)


def test_berkshire_un_cours_et_rien_d_autre(tout):
    _, s = tout  # une action A vaut 1 500 B, et les comptes ne donnent ni nombre ni bénéfice par action sans dire de laquelle
    assert s['BRK-B'] == {'date': '2026-11-27', 'cours': 580.79, 'capitalisation_m': None, 'per': None, 'exercice': None}
    assert 'BRK-A' not in s  # aucune ligne


def test_brown_forman_et_heico(tout):
    _, s = tout
    # A et B à 4 % d'écart : le nombre moyen du trimestre, confirmé par résultat ÷ bénéfice par action
    assert s['BF-B']['cours'] == 29.28 and abs(s['BF-B']['capitalisation_m'] / (29.28 * 459.5) - 1) < 0.01 and s['BF-B']['per'] == round(29.28 / 1.53, 2)
    # HEICO : ses deux actions sont à 25 % d'écart, un seul prix fausserait la capitalisation
    assert s['HEI']['capitalisation_m'] is None and s['HEI-A']['capitalisation_m'] is None and s['HEI']['cours'] == 331.26


def test_deux_actions_aux_droits_differents(tout):
    _, s = tout  # Biglari : l'action A vaut cinq B ; le bénéfice par action publié ne va qu'à l'une
    assert s['BH-A']['cours'] == 1841.16 and s['BH']['cours'] == 363.98
    assert all((s[x]['capitalisation_m'], s[x]['per']) == (None, None) for x in ('BH-A', 'BH'))


def test_l_autre_categorie_n_a_plus_de_cours_recent(tout):
    """Reading International : les actions A (1,8 $) n'ont plus de ligne depuis 45 jours ; tout compter au prix des B (11,95 $) ferait 272 M$."""
    _, s = tout
    assert 'RDI' not in s and s['RDIB']['cours'] == 11.95 and (s['RDIB']['capitalisation_m'], s['RDIB']['per']) == (None, None)


def test_une_dette_collee_au_symbole_n_est_pas_une_autre_action(tout):
    _, s = tout  # DUKB (« DUKE ENERGY CORP NEW JR SUB DE ») et CMSA (« CMS ENERGY CORP ») : des obligations cotées
    assert 'DUK' in s and 'CMS' in s and 'DUKB' not in s and 'CMSA' not in s


@pytest.mark.parametrize('symbole, raison', [
    ('IBKR', 'résultat absent, 73 % des capitaux'), ('TKO', '64 % du résultat'), ('IIIV', "8 % d'un résultat presque nul, 30 % des capitaux"),
    ('BX', "35 % : ses parts de société de personnes, échangeables contre des actions, alors que la page de garde ne compte que les actions"),
    ('NMRK', '17 % du résultat, mais 40 % de titres en plus une fois les parts échangées'), ('FLNC', '24,9 % du résultat, 9 % des capitaux'),
    ('PWP', '24,6 % du résultat')])
def test_une_grande_part_de_la_societe_n_est_pas_cotee(tout, symbole, raison):
    _, s = tout
    d = rapports(symbole)
    assert na.associes_hors_bourse(d[na.dernier(d, '2026-11-27')]), raison
    assert s[symbole]['cours'] and s[symbole]['capitalisation_m'] is None


@pytest.mark.parametrize('symbole, raison', [
    ('HOOD', 'capitaux du groupe non publiés : ils ne valent pas zéro'), ('SPG', 'résultat du groupe non publié ; 21 % des capitaux, 15 % de parts échangeables'), ('VG', 'résultat du groupe non publié ; 24 % des capitaux'),
    ('EZPW', '36 % de titres en plus par ses obligations convertibles, et 0,4 % du résultat aux minoritaires'),
    ('T', "30 % du résultat, dans des filiales"),
    ('FCX', '30 % du résultat, dans des mines partagées'), ('DOC', '53 % du résultat, mais 14 % de parts échangeables'),
    ('EXPE', '43 % de capitaux très réduits par les rachats, 1 % du résultat')])
def test_des_filiales_partagees_ne_vident_pas_la_capitalisation(tout, symbole, raison):
    _, s = tout
    d = rapports(symbole)
    assert not na.associes_hors_bourse(d[na.dernier(d, '2026-11-27')]), raison
    assert s[symbole]['capitalisation_m'], raison


def test_benefice_par_action_sous_une_autre_etiquette(tout):
    _, s = tout
    assert s['FCX']['per'] == round(s['FCX']['cours'] / 1.52, 2)  # celui des activités poursuivies, le seul publié
    assert s['EPD']['per'] == round(s['EPD']['cours'] / 2.66, 2)  # une société en commandite : par part


def test_desaccord_entre_les_deux_chemins(tout):
    _, s = tout
    # Tesla : 3 953 millions d'actions en page de garde, 3 240 dans le bénéfice par action (les actions promises à son dirigeant)
    assert s['TSLA']['cours'] == 400.0 and s['TSLA']['capitalisation_m'] is None and s['TSLA']['per'] == round(400 / 1.08, 2)


@pytest.mark.parametrize('symbole, moyen, bilan', [('CTNT', 226988, 1333445), ('FDMT', 72251127, 56374519), ('ADCT', 155410275, 127737677)])
def test_le_bilan_dement_le_nombre_moyen(tout, symbole, moyen, bilan):
    """Sans page de garde, le nombre moyen et résultat ÷ bénéfice par action sont le même calcul : le bilan du rapport doit être d'accord."""
    _, s = tout
    d = rapports(symbole)
    x = d[na.dernier(d, '2026-11-27')]
    assert na.page_de_garde(x) is None and na.temoins(x)[0] == moyen and na.valeur(x, [na.AU_BILAN], None, na.periode(x)[1]) == bilan
    assert s[symbole]['cours'] and s[symbole]['capitalisation_m'] is None


def test_une_fusion_n_est_pas_un_desaccord(tout):
    _, s = tout  # Devon a payé Coterra en actions en 2026 : le dernier trimestre confirme le nouveau nombre
    assert s['DVN']['capitalisation_m'] == round(40.95 * 1139.71431, 1)


@pytest.mark.parametrize('symbole, le', [('KMB', '2026-10-30'), ('HZN', '2026-11-13'), ('IONQ', '2026-11-03')])
def test_fusion_payee_en_actions_apres_le_dernier_compte(tout, symbole, le):
    """Kimberly-Clark et Kenvue, Black Hills et NorthWestern : un S-4 dans les deux ans, puis un 8-K 2.01 (« acquisition achevée ») après le
    compte d'actions. Les actions données en paiement manquent au compte."""
    _, s = tout
    cik = CAS['comptes']['societes'][symbole]['cik']
    assert le in ev.acquisitions(CAS['soumissions'][str(cik)], '2026-10-28', '2026-11-27')
    assert s[symbole]['cours'] and s[symbole]['capitalisation_m'] is None


def test_le_per_reste_apres_une_fusion(tout):
    _, s = tout  # cours d'une action ÷ bénéfice par action du dernier exercice : le nombre d'actions d'aujourd'hui n'y entre pas
    assert s['KMB']['per'] == round(109.11 / 6.07, 2)


def test_une_acquisition_d_avant_le_compte_ne_vide_rien(tout):
    _, s = tout  # Devon et Coterra : un S-4 en 2026, fusion achevée en mai ; le compte d'octobre la contient
    assert ev.deposants([gzip.compress('\n'.join([ev.EN_TETE] + CAS['index']['2026Q1']).encode())], {1090012}, '2024-11-27') == {1090012}
    assert s['DVN']['capitalisation_m']


def test_index_trimestriels():
    assert ev.trimestres('2024-11-27', '2026-11-27')[0] == (2024, 4) and ev.trimestres('2024-11-27', '2026-11-27')[-1] == (2026, 4)
    assert len(ev.trimestres('2024-11-27', '2026-11-27')) == 9
    ligne = lambda f, cik, le: f'{f:<17}{"XYZ CORP":<62}{cik:<12}{le}  edgar/data/{cik}/0000000000-26-000001.txt         '
    lire = lambda *l: ev.deposants([gzip.compress('\n'.join([ev.EN_TETE] + list(l)).encode())], {7}, '2024-11-27')
    assert lire(ligne('S-4', 7, '2025-01-02')) == lire(ligne('F-4/A', 7, '2025-01-02')) == lire(ligne('S-4/A', 7, '2024-11-27')) == {7}
    # une autre société, trop ancien, un autre formulaire
    assert lire(ligne('S-4', 8, '2025-01-02'), ligne('S-4', 7, '2024-11-26'), ligne('S-8', 7, '2025-01-02'), ligne('425', 7, '2025-01-02')) == set()
    for abime in (b'', b'<!DOCTYPE html>', gzip.compress(b'<html>'), gzip.compress((ev.EN_TETE + '\n').encode() * 99)[:-9]):
        with pytest.raises(ev.IndexIllisible):
            ev.deposants([abime], {7}, '2024-11-27')


@pytest.mark.parametrize('manque', ['form-2025-QTR3.gz', 'submissions-55785.json'])
def test_sans_ce_controle_rien_n_est_publie(tmp_path, monkeypatch, manque):
    """La SEC ne répond pas : le fichier d'avant reste."""
    lancer(tmp_path, monkeypatch, ['KO', 'KMB'])
    avant = (tmp_path / 'cours-us.json').read_text()
    (tmp_path / 'cache' / manque).unlink()
    monkeypatch.setenv('REFAIRE', '1')
    with pytest.raises(SystemExit, match=manque.split('.')[0]):
        robot.main(PREPARE)
    assert (tmp_path / 'cours-us.json').read_text() == avant


def test_page_de_garde_en_milliers_ou_en_millions():
    d = na.depots(CAS['faits']['75677'])  # Packaging Corp of America
    k = next(a for a, x in d.items() if x['depot'] == '2026-02-26')
    assert d[k]['faits'][(na.GARDE, None, '2026-02-20')] == 89213394000  # 89 milliards au lieu de 89 millions, dans le vrai rapport
    assert na.nombre(d, k, '2026-03-13')[0] is None
    n, le, _ = na.nombre(d, na.dernier(d, '2026-11-27'), '2026-11-27')
    assert (n, le) == (89094661, '2026-10-30')


def test_mcdonald_s_des_millions_pris_pour_des_unites(tout):
    _, s = tout  # son nombre moyen est publié en millions sans le dire : la page de garde et le bénéfice par action suffisent
    assert s['MCD']['capitalisation_m'] == round(282.62 * 705.784744, 1) and s['MCD']['per'] == round(282.62 / 11.95, 2)


def test_une_perte_n_a_pas_de_per(tout):
    _, s = tout
    assert s['INTC']['per'] is None and s['INTC']['capitalisation_m'] == round(57.4 * 5315, 1)


def test_per_hors_bornes():
    assert [robot.borner(x) for x in (0.99, 1, 32.04, 1000, 1000.1, -5, None)] == [None, 1, 32.04, 1000, None, None, None]


def test_certificats_et_devises(tout):
    _, s = tout
    for x in ('TSM', 'BABA', 'ONC', 'ZLAB', 'NEN', 'CCM'):
        assert s[x]['cours'] and (s[x]['capitalisation_m'], s[x]['per']) == (None, None), x


def test_un_rapport_par_an_pas_de_capitalisation(tout):
    _, s = tout  # Check Point ne donne son nombre d'actions qu'une fois par an (31/12/2025) ; ses actions, elles, sont cotées sans certificat
    assert s['CHKP']['capitalisation_m'] is None and s['CHKP']['per'] == round(168.57 / 9.62, 2)


def test_une_chute_d_avant_le_compte_d_actions(tout):
    """Onto Innovation : 292,67 puis 201,57 $ le 30/10, le jour de son compte d'actions. Ce compte, confirmé par le trimestre, dit qu'il n'y a pas
    eu de division, et aucun 8-K 2.01 n'accompagne la chute : c'est une vraie baisse, le PER est juste."""
    _, s = tout
    assert s['ONTO']['per'] == round(173.48 / 2.78, 2) and s['ONTO']['capitalisation_m']
    # StoneX, 3 pour 2 : 57,24 puis 39,45 $ avant le compte d'actions d'un rapport déjà à la nouvelle échelle
    assert s['SNEX']['per'] == round(36.23 / 4.15, 2)


def test_scission_apres_les_comptes(tout):
    """Corteva : 77,65 puis 12,57 $ le 01/10, avant son compte d'actions, mais avec un 8-K 2.01 deux jours plus tôt : elle s'est séparée en deux,
    et son bénéfice de 2025 n'est plus celui de ce qui est coté."""
    _, s = tout
    assert ev.acquisitions(CAS['soumissions']['1755672'], '2026-09-20', '2026-10-05') == ['2026-09-29']
    assert s['CTVA']['cours'] == 8.26 and s['CTVA']['per'] is None and s['CTVA']['capitalisation_m']


def test_division_d_avant_le_compte_que_le_trimestre_ignore():
    """Les comptes de Coca-Cola, comme si elle avait divisé ses actions par deux entre la fin du trimestre et la page de garde sans republier son
    trimestre : la page de garde ne concorde plus, le PER non plus."""
    d = rapports('KO')
    x = d[na.dernier(d, '2026-11-27')]
    x['faits'] = {k: v * 2 if k[0] == na.GARDE else v for k, v in x['faits'].items()}
    serie = [px.Cloture(j, c, '191216100', 'action') for j, c in (('2026-02-02', 97), ('2026-09-30', 97), ('2026-10-20', 48.5), ('2026-11-25', 48.6), ('2026-11-27', 48.7))]
    societe = {'fin': '2025-12-31', 'net': 13107e6}
    assert robot.per(d, societe, serie[-1], serie) == (None, "division d'actions possible depuis les comptes")


def test_un_compte_d_avant_la_seance_depose_apres(tout):
    """Un compte daté d'avant la séance sert même s'il est déposé après, quand rien ne dit une division entre les deux rapports."""
    _, s = tout
    d = rapports('CRM')
    b = na.dernier(d, '2026-11-27')
    n, le, _ = na.nombre(d, b, '2026-11-27')
    assert d[b]['depot'] > '2026-11-27' >= le and s['CRM']['capitalisation_m'] == round(s['CRM']['cours'] * n / 1e6, 1)
    # ESCO : 25,9 millions au 31/07, 31,0 au 15/11, que ses comptes au 30/09 ne confirment pas ; l'ancien compte ne sert plus non plus
    d = rapports('ESE')
    assert na.page_de_garde(d[na.dernier(d, '2026-11-27')]) == (31012335, '2026-11-15') and s['ESE']['capitalisation_m'] is None


def test_un_compte_depose_apres_qui_dement_l_ancien():
    """Les rapports de Salesforce, comme si elle avait divisé ses actions par deux entre les deux derniers : le cours n'est plus à la même échelle."""
    d = rapports('CRM')
    tard = na.dernier(d, '2026-11-27')
    d[tard]['faits'] = {k: v * 2 if k[0] in [na.GARDE, na.AU_BILAN] + na.MOYEN_DILUE else v for k, v in d[tard]['faits'].items()}
    assert na.dernier(d, '2026-11-27') != tard and na.nombre(d, na.dernier(d, '2026-11-27'), '2026-11-27')[0] is None


def test_un_compte_d_actions_trop_ancien():
    """Mid-America Apartment : dans l'archive, son dernier compte est du 27/04/2026 ; deux rapports manquent. Entre deux rapports trimestriels, un
    compte a 143 jours au plus dans les vrais dépôts de novembre 2026."""
    d = rapports('MAA')
    b = na.dernier(d, '2026-11-27')
    assert na.date_du_nombre(d[b]) == '2026-04-27' and na.nombre(d, b, '2026-11-27') == (None, '2026-04-27', 'dernier rapport lisible trop ancien')
    assert na.nombre(d, b, '2026-09-24')[0] and na.nombre(d, b, '2026-09-25')[0] is None  # 150 jours, puis 151


def test_un_benefice_de_quelques_centimes_n_a_pas_de_per():
    """0,04 $ par action est arrondi au centime : le PER peut se tromper d'un huitième, et davantage à 0,01 $."""
    d = rapports('KO')
    cle = ('EarningsPerShareDiluted', '2025-01-01', '2025-12-31')
    serie = [px.Cloture(j, 9.7, '191216100', 'action') for j in ('2026-02-02', '2026-09-30', '2026-10-26', '2026-11-25', '2026-11-27')]
    for par_action, attendu in ((0.04, (None, 'bénéfice de quelques centimes par action')), (0.05, (194.0, None))):
        x = {a: dict(r, faits={k: par_action if k == cle else v for k, v in r['faits'].items()}) for a, r in d.items()}
        assert robot.per(x, {'fin': '2025-12-31', 'net': par_action * 4313e6}, serie[-1], serie) == attendu


def pourquoi(symbole, seance='2026-11-27', cours=50.0):
    """(raison sans capitalisation, raison sans PER) d'une société figée, à un cours sans histoire."""
    v = CAS['comptes']['societes'][symbole]
    societe = {'fin': v['exercices'][0][0], 'net': v['exercices'][0][2] * 1e6}
    jours = ['2026-01-05', '2026-02-02', '2026-04-01', '2026-06-30', '2026-09-30', '2026-10-15', '2026-10-30', '2026-11-13', '2026-11-26', seance]
    serie = [px.Cloture(j, cours, '1', 'action') for j in jours if j <= seance]
    d = rapports(symbole)
    return robot.capitalisation(d, serie[-1], serie, [])[1], robot.per(d, societe, serie[-1], serie)[1]


def test_loin_de_la_valeur_en_bourse_du_rapport_annuel(tout):
    """Republic Airways : 978 millions pour 33 déclarés un an plus tôt. Rien ne dit qui a raison."""
    _, s = tout
    assert s['RJET']['cours'] and s['RJET']['capitalisation_m'] is None and pourquoi('RJET', cours=20.92)[0] == 'loin de la valeur en bourse du rapport annuel'
    flottant = lambda x: {'a': {'depot': '2026-02-20', 'faits': {(na.FLOTTANT, None, '2025-06-30'): x}}}
    assert not robot.hors_flottant(flottant(6792425456000), 3.9e9)  # Universal Display : mille fois trop, une erreur de sa page de garde
    assert robot.hors_flottant(flottant(4e9), 100e9) and not robot.hors_flottant(flottant(4e9), 70e9) and not robot.hors_flottant({}, 1e9)


def test_des_comptes_trop_anciens():
    assert pourquoi('HUBG')[1] == 'comptes trop anciens'  # Hub Group : dernier exercice lu clos fin 2024


def test_grande_activite_vendue_depuis_les_comptes(tout):
    _, s = tout  # Honeywell sans Solstice ni l'aéronautique : ses ventes de 2025, republiées en 2026, n'ont plus rien à voir
    assert s['HON']['per'] is None and pourquoi('HON')[1] == 'grande activité vendue ou séparée depuis les comptes'


def test_benefice_par_action_dementi_par_les_comptes(tout):
    _, s = tout  # Hamilton : 5,55 $ par action publiés, 8,09 d'après son résultat et son nombre moyen d'actions
    assert s['HG']['cours'] and s['HG']['per'] is None and pourquoi('HG')[1] == 'bénéfice par action démenti par les comptes'


def test_un_certificat_que_son_nom_ne_dit_pas(tout):
    """New Oriental : un 20-F, un numéro de titre américain, un nom coupé avant « ADS ». Magna, elle, a écrit COM : c'est l'action."""
    _, s = tout
    assert s['EDU']['cours'] and s['EDU']['per'] is None and s['MGA']['per']


def test_un_rapport_par_an_demande_des_cours_anciens(tmp_path, monkeypatch, capsys):
    """Teekay Tankers ne dépose qu'un 20-F : actions ordinaires, comptes en dollars. Pour savoir qu'il n'y a pas eu de division depuis la clôture de
    ses comptes, il faut un cours d'autour du 31/12/2025. Sans les fichiers de 2025, son PER est vide ; et le journal dit ce qui manque."""
    _, s = lancer(tmp_path, monkeypatch, ['TNK', 'KO'])
    assert s['TNK'] == {'date': '2026-11-18', 'cours': 85.82, 'capitalisation_m': None, 'per': round(85.82 / 10.1, 2), 'exercice': '2025-12-31'}
    capsys.readouterr()
    for f in (tmp_path / 'cache').glob('cnsfails2025*'):
        f.unlink()
    _, s = lancer(tmp_path, monkeypatch, ['TNK', 'KO'], sauf=[n for n in CAS['lignes'] if n < 'cnsfails2026'], forcer=True)
    assert s['TNK']['per'] is None and s['KO']['per'] == 32.04
    assert 'cnsfails202512b : absent du dossier' in capsys.readouterr().out


@pytest.mark.parametrize('jour', ['2026-12-24', '2027-01-02', '2027-01-17', '2027-04-17', '2027-12-17'])
def test_les_fichiers_remontent_aussi_loin_qu_un_exercice_peut_servir(jour):
    """Un PER peut reposer sur un exercice de 550 jours : les cours doivent remonter jusqu'à sa clôture. Un an ne suffisait pas : le 17 janvier,
    le fichier de décembre 2025 sortait de la liste, et tous les PER des 20-F clos fin 2025 avec lui."""
    noms = px.fichiers(date.fromisoformat(jour), robot.FICHIERS)
    recent, ancien = (date(int(n[8:12]), int(n[12:14]), 16 if n[14] == 'b' else 1) for n in (noms[0], noms[-1]))
    assert (recent - ancien).days + 14 >= na.EXERCICE


def test_droits_differents_pas_de_per():
    d = rapports('KO')
    serie = [px.Cloture(j, 97.4, '1', 'action') for j in ('2026-02-02', '2026-09-30', '2026-10-26', '2026-11-25', '2026-11-27')]
    per = lambda voisine: robot.per(d, {'fin': '2025-12-31', 'net': 13107e6}, serie[-1], serie, [voisine])
    assert per(97.4 * 1.3)[0] == 32.04 and per(97.4 / 5) == per(97.4 * 1500) == (None, "catégories d'actions aux droits différents")


def test_un_benefice_minuscule_ne_confirme_rien():
    d = rapports('DOC')  # Healthpeak : 0,05 $ au trimestre, à un demi-centime près
    x = d[na.dernier(d, '2026-11-27')]
    assert 0 < na.valeur(x, na.BPA, *na.periode(x)) < 0.10 and na.temoins(x) == (689509000, [])


def test_une_page_de_garde_datee_dans_le_futur():
    d = rapports('AAL')  # American Airlines : le rapport de juillet 2026 compte ses actions au 17/07/2027, une faute de frappe
    fautif = next(a for a, x in d.items() if x['depot'] == '2026-07-23')
    assert na.date_du_nombre(d[fautif]) == '2027-07-17' and na.dernier(d, '2026-08-31') not in (None, fautif)


# --- Les divisions d'actions --------------------------------------------------------------------------------------------

def test_division_apres_la_cloture_des_comptes(tout):
    _, s = tout
    # Booking, 25 pour 1 en avril 2026 : 165,57 $ par action en 2025, donc 6,62 $
    assert s['BKNG']['capitalisation_m'] == round(150.39 * 743.701257, 1) and s['BKNG']['per'] == round(150.39 / (165.57 / 25), 2)
    # IES, 2 pour 1 en août, avant la clôture de septembre
    assert s['IESC']['capitalisation_m'] == round(171.98 * 39.911931, 1) and s['IESC']['per'] == round(171.98 / 13.24, 2)


def test_facteur_d_une_division_ou_d_un_regroupement():
    # Mueller (2 pour 1, son bilan de décembre republié), Coca-Cola, ServiceNow (5 pour 1, mais avant ses comptes)
    for cik, fin, attendu in ((89439, '2025-12-27', 2), (21344, '2025-12-31', 1), (1373715, '2025-12-31', 1)):
        d = na.depots(CAS['faits'][str(cik)])
        assert na.facteur(d, na.bpa(d, fin)[1], na.dernier(d, '2026-11-27')) == attendu, cik
    # Honeywell : ses rapports annuel et trimestriels ne republient aucune période commune. Le trimestre de 2025, republié en 2026, dit deux
    # pour une ; le nombre d'actions dit que c'est après le rapport annuel
    d = na.depots(CAS['faits']['773840'])
    a, b = na.bpa(d, '2025-12-31')[1], na.dernier(d, '2026-11-27')
    assert na.facteur(d, a, b, 317.4 / 642.7) == 0.5
    # des millions pris pour des unités dans l'un des deux : pas une division
    deux = lambda x, y: na._rapport_de({'faits': {('WeightedAverageNumberOfSharesOutstandingBasic', '2025-07-01', '2025-09-30'): x}},
                                       {'faits': {('WeightedAverageNumberOfSharesOutstandingBasic', '2025-07-01', '2025-09-30'): y}})
    assert deux(713.6, 713600000) is None and deux(713.6e6, 713.6e3) is None and deux(713.6e6, 1427.2e6) == 2
    assert na.facteur(d, a, b) is None and na.facteur(d, a, b, 0.7) is None  # sans lui, ou s'il ne tranche pas
    assert na.facteur(d, a, b, 0.98) is None and na.facteur(d, a, b, 0.98, sans_saut=True) == 1  # la division d'avant le rapport annuel
    assert [na.simple(x) for x in (25.01, 0.5, 1.5, 1.05, 1.009, 1 / 12, 2.37, 1.0874, 0)] == [25, 0.5, 1.5, 1.05, 1, 1 / 12, None, None, None]


def test_division_apres_le_dernier_rapport(tout):
    _, s = tout
    # Sandisk : 755,16 puis 79,24 $. Le cours seul ferait croire à 10 pour 1 ; c'était 8 pour 1. Rien de publié ne tranche : vides.
    assert s['SNDK'] == {'date': '2026-11-27', 'cours': 85.36, 'capitalisation_m': None, 'per': None, 'exercice': None}


def test_division_apres_la_seance_deja_dans_les_comptes(tmp_path, monkeypatch):
    """Les comptes d'HEICO clos le 31/10 sont déposés le 17/12, après la séance. Une division entre les deux les aurait mis à la nouvelle
    échelle, et pas le cours : ici, les mêmes comptes, comme si HEICO avait divisé ses actions par deux le 10/12."""
    _, s = lancer(tmp_path, monkeypatch, ['HEI'])
    assert s['HEI']['per'] == round(331.26 / 6.45, 2)
    faits = copy.deepcopy(CAS['faits']['46619'])
    for e, contenu in faits['facts']['us-gaap'].items():
        for unite, liste in contenu['units'].items():
            for f in liste:
                if f['filed'] == '2026-12-17' and unite in ('shares', 'USD/shares'):
                    f['val'] = f['val'] * 2 if unite == 'shares' else f['val'] / 2
    _, s = lancer(tmp_path, monkeypatch, ['HEI'], faits={'46619': faits}, forcer=True)
    assert s['HEI']['cours'] == 331.26 and s['HEI']['per'] is None


def test_regroupement_entre_deux_dates_du_fichier(tout):
    _, s = tout
    assert s['SPWR'] == {'date': '2026-11-27', 'cours': 1.88, 'capitalisation_m': None, 'per': None, 'exercice': None}
    # SGLY : 0,35 puis 4,03 $ au dernier jour, sous un nouveau numéro de titre : rien ne confirme encore ce cours, celui d'avant est daté
    assert s['SGLY']['cours'] == 0.35 and s['SGLY']['date'] == '2026-11-24' and s['SGLY']['capitalisation_m'] is None


# --- La série -----------------------------------------------------------------------------------------------------------

def serie(*cours, cusip='1'):
    return [px.Cloture(f'2026-11-{i + 9:02d}', c, cusip, 'AAA INC COM') for i, c in enumerate(cours)]


def test_cours_aberrant_un_seul_jour(tout):
    # WETO, vrai cas : 0,50, 0,16, 0,54 ; la ligne du 23/11 ne ressemble ni à la veille ni au lendemain
    lignes = [l.split('|') for l in CAS['lignes']['cnsfails202611b'] if '|WETO|' in l]
    vus = [px.Cloture(l[0], float(l[5]), l[1], l[4]) for l in lignes]
    assert 0.16 in [x.cours for x in vus] and 0.16 not in [x.cours for x in px.sans_aberrants(vus)]
    assert px.dernier_cours(px.sans_aberrants(serie(50, 51, 5.1, 50))).cours == 50
    assert px.rupture(px.sans_aberrants(serie(50, 51, 5.1, 50, 49)), '2026-11-09') is None


def test_les_sauts_qui_peuvent_etre_une_division():
    """De vrais cours : StoneX (3 pour 2), Rush (3 pour 2), Mueller (2 pour 1). Une baisse de 29 % reste une baisse."""
    saute = lambda a, b, cusip='1': px.rupture([serie(a)[0], px.Cloture('2026-11-10', b, cusip, 'AAA')], '2026-11-09') is not None
    assert all(saute(a, b) for a, b in ((57.24, 39.45), (102.99, 70.71), (76.83, 48.75), (122.93, 56.84))) and not saute(100, 71)
    # une hausse sans nouveau numéro de titre : un regroupement que la SEC n'a pas encore renuméroté ; en dessous de 80 %, une vraie hausse
    assert saute(1, 1.85) and not saute(1, 1.75)
    # avec un nouveau numéro, un regroupement de trois en deux suffit ; ExxonMobil, elle, a seulement changé de société de tête
    assert saute(10, 15, '2') and not saute(10, 15) and not saute(136.28, 137.09, '2')
    # aucun cours autour de la date de départ : ce qui s'est passé avant le premier ne se sait pas
    assert px.rupture(serie(50, 51), '2026-10-15') and not px.rupture(serie(50, 51), '2026-10-25')


def test_le_dernier_jour_doit_ressembler_a_la_veille():
    assert px.dernier_cours(serie(50, 51, 510)).cours == 51
    assert px.dernier_cours(serie(50, 51, 510, 505)).cours == 505
    assert px.dernier_cours(serie(50)) is None and px.dernier_cours([]) is None


def test_un_cours_plus_recent_ecarte_vide_les_rapports_au_prix(tout):
    """Ambarella : 55,56 $ le 23/11, puis une seule ligne à 35,68 $. Le cours publié reste vrai à sa date ; la capitalisation, elle, serait celle
    d'avant la chute."""
    _, s = tout
    assert s['AMBA'] == {'date': '2026-11-23', 'cours': 55.56, 'capitalisation_m': None, 'per': None, 'exercice': None}


def test_titre_ou_symbole_change_depuis_le_rapport():
    lignes = serie(50, 51, 52)
    assert not px.nouveau_titre(lignes, '2026-11-10')
    assert px.nouveau_titre(lignes[:2] + serie(1, 1, 52, cusip='2')[2:], '2026-11-10')  # une nouvelle société de tête : Weatherford
    assert px.nouveau_titre(lignes, '2026-11-01')  # un symbole qui n'existait pas : Bright Horizon, après Black Hills
    d = rapports('KO')
    jours = ('2026-09-30', '2026-10-26', '2026-10-29', '2026-11-25', '2026-11-27')
    cap = lambda *cusips: robot.capitalisation(d, *(lambda s: (s[-1], s))([px.Cloture(j, 97.4, c, 'action') for j, c in zip(jours, cusips)]), [])
    assert cap(*'11111')[0] and cap(*'11122') == (None, 'titre ou symbole changé depuis le dernier rapport')


def test_societe_sans_aucune_ligne(tmp_path, monkeypatch):
    comptes = copy.deepcopy(CAS['comptes'])
    comptes['societes']['ZZZZ'] = dict(comptes['societes']['KO'], nom='SANS LIGNE INC')
    _, s = lancer(tmp_path, monkeypatch, ['KO', 'ZZZZ'], comptes=comptes)
    assert set(s) == {'KO'}


def test_cours_de_plus_de_45_jours(tmp_path, monkeypatch):
    _, s = lancer(tmp_path, monkeypatch, ['KO', 'NEN', 'PKG'], jour=date(2026, 12, 26), sauf=())
    assert set(s) == {'KO', 'PKG'}  # NEN : sa dernière ligne est du 10/11, donc la clôture du 9


# --- Le passage du robot ------------------------------------------------------------------------------------------------

def test_fichier_attendu_absent_on_garde_le_precedent(tmp_path, monkeypatch):
    d, s = lancer(tmp_path, monkeypatch, ['KO', 'MA'], sauf=('cnsfails202611b',))
    assert d['seance'] == '2026-11-12' and s['KO'] == {'date': '2026-11-12', 'cours': 97.44, 'capitalisation_m': round(97.44 * 4301.902335, 1), 'per': round(97.44 / 3.04, 2), 'exercice': '2025-12-31'}


def test_rien_a_refaire_si_la_seance_n_a_pas_change(tmp_path, monkeypatch, capsys):
    lancer(tmp_path, monkeypatch, ['KO', 'MA'])
    avant = (tmp_path / 'cours-us.json').stat().st_mtime_ns
    monkeypatch.setattr(robot, 'archive', lambda: pytest.fail("l'archive ne doit pas être demandée"))
    robot.main(date(2026, 12, 25))
    assert (tmp_path / 'cours-us.json').stat().st_mtime_ns == avant and 'rien à refaire' in capsys.readouterr().out
    # le 2 janvier, la quinzaine suivante est attendue mais pas encore publiée
    robot.main(date(2027, 1, 2))
    assert (tmp_path / 'cours-us.json').stat().st_mtime_ns == avant and 'pas encore publié' in capsys.readouterr().out


def test_la_seance_est_elle_attendue(tmp_path, monkeypatch):
    monkeypatch.setattr(robot, 'RACINE', str(tmp_path))
    monkeypatch.setenv('FORCER', '')
    monkeypatch.setenv('REFAIRE', '')
    assert robot.attendue(date(2026, 12, 24))  # rien n'est encore publié
    (tmp_path / 'cours-us.json').write_text('{"seance": "2026-11-27", "societes": {}}')
    assert [robot.attendue(date(2026, 12, 24)), robot.attendue(date(2027, 1, 1)), robot.attendue(date(2027, 1, 2))] == [False, False, True]
    (tmp_path / 'cours-us.json').write_text('{"seance": "2026-11-12", "societes": {}}')  # la première quinzaine de novembre
    assert robot.attendue(date(2026, 12, 17)) and not robot.attendue(date(2026, 12, 16))
    monkeypatch.setenv('REFAIRE', '1')
    assert robot.attendue(date(2026, 12, 16))


def test_ce_que_lit_la_premiere_etape_du_workflow(tmp_path):
    """La ligne « attendue=oui » ou « attendue=non », telle que GitHub la lit. Une copie du dépôt sans cours-us.json, puis avec une séance future."""
    racine = os.path.dirname(ICI)
    for dossier in ('edgar', 'indice'):
        shutil.copytree(os.path.join(racine, dossier), tmp_path / dossier, ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copy(os.path.join(racine, 'comptes_communs.py'), tmp_path)
    env = {k: v for k, v in os.environ.items() if k not in ('FORCER', 'REFAIRE')}
    dire = lambda **plus: subprocess.run([sys.executable, '-B', str(tmp_path / 'edgar' / 'construire_cours_us.py'), '--attendue'],
                                         env={**env, **plus}, capture_output=True, text=True, check=True).stdout
    assert dire() == 'attendue=oui\n'
    (tmp_path / 'cours-us.json').write_text('{"seance": "2099-01-02", "societes": {}}')
    assert dire() == 'attendue=non\n' and dire(REFAIRE='1') == 'attendue=oui\n'


def test_le_workflow():
    chemin = os.path.join(os.path.dirname(ICI), '.github', 'workflows', 'cours-us.yml')
    if not os.path.exists(chemin):
        pytest.skip('les workflows ne sont pas dans cette copie du dépôt')
    texte = open(chemin, encoding='utf-8').read()
    assert "REFAIRE: ${{ github.event_name == 'push' && '1' || '' }}" in texte and "FORCER: ${{ inputs.forcer && '1' || '' }}" in texte
    assert 'secrets.EDGAR_UA' in texte and '@gmail' not in texte and texte.index('pytest') < texte.index('run: python3 edgar/construire_cours_us.py\n')
    for chemin in ('edgar/construire_cours_us.py', 'edgar/prix_sec.py', 'edgar/nombre_actions.py', 'edgar/evenements_sec.py', 'edgar/titres-relus.tsv', 'tests/test_cours_us.py'):
        assert chemin in texte and os.path.exists(os.path.join(os.path.dirname(ICI), chemin))


def test_fichier_abime_rien_n_est_publie(tmp_path, monkeypatch):
    lancer(tmp_path, monkeypatch, ['KO', 'MA'])
    avant = (tmp_path / 'cours-us.json').read_text()
    (tmp_path / 'cache' / 'cnsfails202612a.zip').write_text('<!DOCTYPE html><html>Request Rate Threshold Exceeded</html>')
    monkeypatch.setattr(robot, 'HORS_LIGNE', False)  # comme sur GitHub, où la page vient d'être téléchargée à la place du zip
    with pytest.raises(SystemExit, match='cnsfails202612a'):
        robot.main(date(2027, 1, 2))
    assert (tmp_path / 'cours-us.json').read_text() == avant
    assert not (tmp_path / 'cache' / 'cnsfails202612a.zip').exists()  # redemandé au passage suivant


def test_un_cours_us_abime_se_refait_avec_forcer(tmp_path, monkeypatch):
    lancer(tmp_path, monkeypatch, ['KO', 'MA'])
    for contenu in ('{"source": "SEC", "societ', '[]', '{}'):
        (tmp_path / 'cours-us.json').write_text(contenu)
        monkeypatch.setenv('FORCER', '')
        with pytest.raises(SystemExit, match='FORCER=1'):
            robot.main(PREPARE)
        with pytest.raises(SystemExit, match='FORCER=1'):
            robot.attendue(PREPARE)
        monkeypatch.setenv('FORCER', '1')
        assert robot.attendue(PREPARE)
        robot.main(PREPARE)
        assert json.loads((tmp_path / 'cours-us.json').read_text())['societes']['KO'][1] == 97.4


def test_un_vieux_fichier_abime_ne_bloque_pas(tmp_path, monkeypatch):
    (tmp_path / 'cache').mkdir()
    (tmp_path / 'cache' / 'cnsfails202605a.zip').write_text('<!DOCTYPE html>')
    _, s = lancer(tmp_path, monkeypatch, ['KO'])
    assert s['KO']['per'] == 32.04


def test_adresse_absente_a_la_sec(monkeypatch, tmp_path):
    monkeypatch.setattr(robot, 'CACHE', str(tmp_path))
    monkeypatch.setattr(robot, 'HORS_LIGNE', False)
    monkeypatch.setattr(robot.us, 'CACHE', str(tmp_path))

    def absent(req, timeout):
        assert req.full_url == 'https://www.sec.gov/files/data/fails-deliver-data/cnsfails202612a.zip'
        raise urllib.error.HTTPError(req.full_url, 404, 'Not Found', {}, None)
    monkeypatch.setattr(robot.us.urllib.request, 'urlopen', absent)
    assert robot.obtenir('cnsfails202612a') is None


def test_garde_fou(tmp_path, monkeypatch):
    chemin = tmp_path / 'cours-us.json'
    publier = lambda societes: chemin.write_text(json.dumps({'seance': '2026-11-12', 'colonnes': robot.COLONNES, 'societes': societes}))
    monkeypatch.setenv('FORCER', '')
    ancien = {f'S{i}': ['2026-11-12', 10.0, 1000.0, 15.0] for i in range(100)}
    publier(ancien)
    robot.verifier(str(chemin), {s: ancien[s] for s in list(ancien)[:90]})
    with pytest.raises(SystemExit):
        robot.verifier(str(chemin), {s: ancien[s] for s in list(ancien)[:89]})
    monte = {s: [d, c, m * (1.5 if i < 51 else 1), p] for i, (s, (d, c, m, p)) in enumerate(ancien.items())}
    with pytest.raises(SystemExit):
        robot.verifier(str(chemin), monte)
    robot.verifier(str(chemin), {s: [d, c, m * 1.3, p] for s, (d, c, m, p) in ancien.items()})
    # des capitalisations qui disparaissent presque toutes : le nombre d'actions n'est plus lu
    with pytest.raises(SystemExit):
        robot.verifier(str(chemin), {s: [d, c, m if i < 40 else None, p] for i, (s, (d, c, m, p)) in enumerate(ancien.items())})
    # les PER qui disparaissent
    with pytest.raises(SystemExit):
        robot.verifier(str(chemin), {s: [d, c, m, p if i < 80 else None] for i, (s, (d, c, m, p)) in enumerate(ancien.items())})
    monkeypatch.setenv('FORCER', '1')
    robot.verifier(str(chemin), monte)
    robot.verifier(str(tmp_path / 'absent.json'), {})
