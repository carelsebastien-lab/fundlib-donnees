"""Tests du lecteur des comptes européens (ESEF), sur de petits extraits réels des sources (tests/donnees/).

    python3 -m pytest tests/test_comptes_europe.py

Chaque correspondance ajoutée a son cas, et au moins un cas où le chiffre doit rester vide : un chiffre absent n'est
jamais deviné.
"""
import json, os, sys
from datetime import date

import pytest

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, RACINE)
sys.path.insert(0, os.path.join(RACINE, 'esef'))
import construire_comptes_europe as eu  # noqa: E402

DONNEES = os.path.join(ICI, 'donnees')


def charger(nom):
    with open(os.path.join(DONNEES, nom)) as f:
        return json.load(f)


# --- ESEF : relier une société de la base à son LEI ---------------------------------------------------------------

def liens_fixture(construits=False):
    d = charger('esef_liens.json')
    sources = [d] + ([d['construits']] if construits else [])
    lei, tickers = {}, {}
    for s in sources:
        for k, v in s['lei'].items():
            lei[k] = {'nom': v['nom'], 'pays': set(v['pays']), 'rapports': [{'fin': f} for f in v['fins']]}
        for t, pays, ident in s['tickers']:
            tickers.setdefault((t, pays), set()).add(ident)
    return tickers, lei


JOUR = date(2026, 12, 12)


def test_lien_par_la_bourse_du_suffixe():
    tickers, lei = liens_fixture()
    # Grafton : immatriculée en Irlande, cotée à Londres, rapports déposés au Royaume-Uni
    assert eu.lien_par_bourse('GFTU.L', tickers, lei, JOUR) == ('635400BE9SBAG61DJ963', 'bourse')
    # Bakkafrost : féroïenne (Danemark dans la base), cotée à Oslo, rapports déposés en Norvège
    assert eu.lien_par_bourse('BAKKA.OL', tickers, lei, JOUR) == ('2138007LH7OP4V112978', 'bourse')


def test_lien_sans_la_lettre_de_categorie():
    tickers, lei = liens_fixture()
    assert eu.lien_par_bourse('ATCO-A.ST', tickers, lei, JOUR) == ('213800T8PC8Q4FYJZR07', 'categorie')


def test_pas_de_lien_douteux():
    tickers, lei = liens_fixture()
    assert eu.lien_par_bourse('FER.MC', tickers, lei, JOUR) == (None, None)  # dernier rapport en 2022 (avant la fusion)
    assert eu.lien_par_bourse('RR.L', tickers, lei, JOUR) == (None, None)  # deux LEI pour un symbole
    assert eu.lien_par_bourse('BAKKA.CO', tickers, lei, JOUR) == (None, None)  # pas de symbole BAKKA à Copenhague


def test_surete_pays_de_depot():
    # cas construit : ATCO rattaché à une bourse de Londres, mais Atlas Copco dépose ses rapports en Suède
    tickers, lei = liens_fixture(construits=True)
    assert eu.lien_par_bourse('ATCO.L', tickers, lei, JOUR) == (None, None)


def test_surete_bourses_nordiques_seulement():
    # hors des bourses nordiques, la lettre après le tiret fait partie du symbole : GFTU-A.L n'est pas GFTU.L
    tickers, lei = liens_fixture()
    assert eu.lien_par_bourse('GFTU-A.L', tickers, lei, JOUR) == (None, None)


def test_symbole_complet_ambigu_pas_de_repli_sur_la_racine():
    # cas construit : XYZ-B a deux LEI ; la racine XYZ n'en a qu'un, mais l'ambiguïté du symbole complet arrête tout
    tickers, lei = liens_fixture(construits=True)
    assert eu.lien_par_bourse('XYZ-B.ST', tickers, lei, JOUR) == (None, None)


def test_fraicheur_comptee_en_jours():
    # cas construit : dernier exercice clos le 31/05/2024, plus de 30 mois avant le 12/12/2026 (même si 2024 >= 2026 - 2)
    tickers, lei = liens_fixture(construits=True)
    assert eu.lien_par_bourse('VIEUX.L', tickers, lei, JOUR) == (None, None)
    assert eu.lien_par_bourse('VIEUX.L', tickers, lei, date(2026, 6, 30)) == ('CONSTRUIT0000000VIEUX', 'bourse')


# --- ESEF : les grandeurs d'un rapport ----------------------------------------------------------------------------

def test_ifrs_sans_capitaux_propres_pas_de_roic():
    n = {'ca': 1000.0, 'net': 50.0, 'exploitation': 80.0, 'dette': {'lt': 150.0, 'ct': 50.0, 'totale': 200.0, 'loyers_compris': False}, 'tresorerie': 30.0}
    r = dict(zip([c for c, _, _ in eu.CODES], eu.ratios(n, {})))
    assert r['roic'] is None and r['marge'] == 0.05
    n['capitaux_propres'] = 400.0
    r = dict(zip([c for c, _, _ in eu.CODES], eu.ratios(n, {})))
    assert r['roic'] == round(80 * 0.75 / (400 + 200 - 30), 4)


def test_total_des_dettes_par_les_dettes_courantes_et_non_courantes():
    # BT Group, exercice clos le 31/03/2026 : ni Liabilities ni Assets balisés ; dettes courantes + non courantes
    d = charger('esef_bt_2026.json')['faits']
    g = eu.grandeurs(d, date(2026, 3, 31))['N']
    _, montants = eu.bilan_ifrs(g)
    m = dict(zip(eu.MONTANTS, montants))
    assert m['dettes_m'] == round((8409000000 + 29003000000) / 1e6, 3)
    # le nombre d'actions reste vide : BPA balisé, mais pas le résultat part du groupe (rien n'est deviné)
    assert m['actions_m'] is None


def test_total_des_dettes_par_le_total_du_passif():
    n = {'capitaux_totaux': 400.0, 'actif_total': 1000.0}
    assert dict(zip(eu.MONTANTS, eu.bilan_ifrs(n)[1]))['dettes_m'] == round(600 / 1e6, 3)
    # sans aucun total : vide
    assert dict(zip(eu.MONTANTS, eu.bilan_ifrs({'passif_ct': 300.0, 'capitaux_totaux': 400.0})[1]))['dettes_m'] is None


def test_total_des_dettes_egal_au_total_du_bilan_refuse():
    # Partouche, 31/10/2025, document d'enregistrement page 170 : « total passif » 1 028 626 milliers, dont 410 508 de capitaux propres
    n = {'dettes_totales': 1028626e3, 'actif_total': 1028626e3, 'capitaux_totaux': 410508e3}
    assert eu.total_des_dettes(n) == 618118e3
    # reconnu aussi par le total du passif, mais sans total de l'actif rien n'en est tiré : dettes courantes et non courantes, sinon vide
    n = {'dettes_totales': 1000.0, 'passif_total': 1000.0, 'capitaux_totaux': 400.0}
    assert eu.total_des_dettes(n) is None
    assert eu.total_des_dettes(dict(n, passif_ct=250.0, passif_nct=350.0)) == 600.0
    # sans capitaux propres (nuls), des dettes égales au bilan sont justes
    assert eu.total_des_dettes({'dettes_totales': 1000.0, 'actif_total': 1000.0, 'capitaux_totaux': 0.0}) == 1000.0


def test_total_du_passif_et_des_capitaux_propres_pas_lu():
    # correspondance retirée le 12/12/2026 faute d'extrait réel qui la justifie : sans Assets, pas de total du bilan
    faits = {'ifrs-full:EquityAndLiabilities': {'2026-01-01T00:00:00': 1000.0}, 'ifrs-full:Equity': {'2026-01-01T00:00:00': 400.0}}
    g = eu.grandeurs(faits, date(2025, 12, 31))['N']
    assert 'actif_total' not in g
    assert dict(zip(eu.MONTANTS, eu.bilan_ifrs(g)[1]))['dettes_m'] is None


# --- ESEF : le cache des rapports et la publication ---------------------------------------------------------------
# Les adresses de rapport ci-dessous sont des clés d'exemple ; les faits sont ceux de l'extrait BT (esef_bt_2026.json).

URL = '/213800LRO7NS5CYQMN21/2026-03-31/ESEF/GB/0/exemple-bt-2026-03-31.json'


def rapport_bt_xbrl_json():
    """L'extrait BT au format xBRL-JSON de filings.xbrl.org, plus un fait détaillé par segment (que le lecteur ignore)."""
    faits, i = {}, 0
    for c, periodes in charger('esef_bt_2026.json')['faits'].items():
        if c.startswith('_'):
            continue
        for p, v in periodes.items():
            unite = 'iso4217:GBP/xbrli:shares' if 'PerShare' in c else 'iso4217:GBP'
            faits[f'f{i}'] = {'value': str(v), 'dimensions': {'concept': c, 'entity': 'scheme:213800LRO7NS5CYQMN21', 'period': p, 'unit': unite}}
            i += 1
    faits['seg'] = {'value': '1', 'dimensions': {'concept': 'ifrs-full:CurrentLiabilities', 'period': '2026-04-01T00:00:00',
                                                 'unit': 'iso4217:GBP', 'ifrs-full:SegmentsAxis': 'x'}}
    return json.dumps({'facts': faits}).encode()


def test_cache_brut_independant_des_regles(tmp_path, monkeypatch):
    monkeypatch.setattr(eu, 'CACHE', str(tmp_path))
    monkeypatch.setattr(eu.time, 'sleep', lambda s: None)
    # rien en cache et pas de lecture : non lu (None), pas {} qui passerait pour un rapport vide
    assert eu.extraire(URL, lire_si_absent=False) is None
    # lecture : le rapport est gardé en entier (faits numériques sans dimension), puis réduit aux concepts du lecteur
    monkeypatch.setattr(eu, 'telecharger', lambda url, *a, **k: rapport_bt_xbrl_json())
    faits = eu.extraire(URL)
    assert faits['ifrs-full:NoncurrentLiabilities'] == {'2026-04-01T00:00:00': 29003000000.0}
    assert faits['ifrs-full:CurrentLiabilities'] == {'2026-04-01T00:00:00': 8409000000.0}  # le fait par segment est ignoré
    assert faits['_devise'] == 'GBP'
    # relu depuis le cache sans réseau, même résultat
    monkeypatch.setattr(eu, 'telecharger', lambda *a, **k: (_ for _ in ()).throw(AssertionError('pas de réseau')))
    assert eu.extraire(URL, lire_si_absent=False) == faits


def test_cache_ancien_relu_tant_que_le_brut_manque(tmp_path, monkeypatch):
    monkeypatch.setattr(eu, 'CACHE', str(tmp_path))
    ancien = {'ifrs-full:Equity': {'2026-04-01T00:00:00': 12564000000.0}, '_devise': 'GBP'}
    _, chemin_ancien = eu.chemins_cache(URL)
    with open(chemin_ancien, 'w') as f:
        json.dump(ancien, f)
    assert eu.extraire(URL, lire_si_absent=False) == ancien


def test_rapport_injoignable_non_lu_et_pas_en_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(eu, 'CACHE', str(tmp_path))
    monkeypatch.setattr(eu, 'telecharger', lambda *a, **k: (_ for _ in ()).throw(OSError('429')))
    assert eu.extraire(URL) is None
    assert os.listdir(tmp_path) == []


def colonnes():
    return ['fin_exercice'] + [c for c, _, _ in eu.CODES] + [eu.COUVERTURE[0]] + [c for c, _, _ in eu.HISTORIQUE] + eu.MONTANTS + eu.METHODES


def test_dernier_rapport_non_lu_garde_l_entree_publiee():
    faits_2025 = charger('esef_atco_2025.json')['faits']
    lei = '213800T8PC8Q4FYJZR07'
    precedent = {'ATCO-A.ST': {'nom': 'Atlas Copco', 'lei': lei, 'devise': 'SEK', 'exercices': [['2024-12-31'] + [None] * 34]}}
    rapports = {lei: [('2024-12-31', 'u2024'), ('2025-12-31', 'u2025')]}
    societes = [('ATCO-A.ST', lei, 'Atlas Copco', False)]
    # le rapport 2025 n'a pas pu être lu : l'entrée publiée reste, marquée ; pas de retour silencieux à l'exercice 2024
    sortie, manques = eu.assembler(societes, rapports.get, {'u2024': {}}.get, precedent, colonnes())
    assert sortie['ATCO-A.ST'] == dict(precedent['ATCO-A.ST'], non_relu=['2025-12-31'])
    assert manques['ATCO-A.ST']['raison'] == 'rapport_non_lu' and manques['ATCO-A.ST']['rapports_non_lus'] == ['2025-12-31']
    # sans entrée publiée : la société n'est pas publiée avec un exercice dépassé (ici 2025 lu, 2026 non lu)
    plus_tard = {lei: [('2025-12-31', 'u2025'), ('2026-12-31', 'u2026')]}
    sortie, manques = eu.assembler(societes, plus_tard.get, {'u2025': faits_2025}.get, {}, colonnes())
    assert 'ATCO-A.ST' not in sortie and manques['ATCO-A.ST']['raison'] == 'rapport_non_lu'
    # tout est lu : la ligne 2025 est calculée d'après le rapport, sans marque
    sortie, manques = eu.assembler(societes, rapports.get, {'u2024': {}, 'u2025': faits_2025}.get, precedent, colonnes())
    ligne = dict(zip(colonnes(), sortie['ATCO-A.ST']['exercices'][-1]))
    assert ligne['fin_exercice'] == '2025-12-31' and 'non_relu' not in sortie['ATCO-A.ST']
    assert ligne['net_m'] == 26420.0 and ligne['marge'] == round(26420 / 168343, 4)
    assert ligne['dettes_m'] == round((202454000000 - 110383000000) / 1e6, 3)
    assert sortie['ATCO-A.ST']['devise'] == 'SEK'


def test_controle_de_publication():
    avant = {'comptes-europe.json': 897, 'societes-europe.json': 309}
    assert eu.controle_publication(avant, {'comptes-europe.json': 899, 'societes-europe.json': 308}) == []
    assert eu.controle_publication(avant, {'comptes-europe.json': 850, 'societes-europe.json': 309}) != []
    assert eu.controle_publication(avant, {'comptes-europe.json': 897, 'societes-europe.json': 290}) != []


def test_rien_n_est_publie_si_les_fichiers_retrecissent(tmp_path, monkeypatch):
    # fichiers publiés : 50 sociétés ; un passage qui n'en relit aucune ne publie rien et sort en erreur
    fichiers = {
        'comptes-europe.json': {'prepare_le': '2026-12-11', 'colonnes': colonnes(),
                                'societes': {f'S{i}.PA': {'nom': f'S{i}', 'lei': f'L{i}', 'devise': 'EUR', 'exercices': []} for i in range(50)}},
        'societes-europe.json': {'prepare_le': '2026-12-11', 'societes': {f'S{i}.PA': {'nom': f'S{i}'} for i in range(20)}},
        'manques-europe.json': {'prepare_le': '2026-12-11', 'societes': {'X.PA': {'nom': 'X', 'raison': 'non_relie'}}},
    }
    for nom, d in fichiers.items():
        (tmp_path / nom).write_text(json.dumps(d))
    avant = {nom: (tmp_path / nom).read_bytes() for nom in fichiers}
    monkeypatch.setattr(eu, 'RACINE', str(tmp_path))
    monkeypatch.setattr(eu, 'CACHE', str(tmp_path / 'cache'))
    monkeypatch.setattr(eu, 'liste_rapports', lambda: {})
    monkeypatch.setattr(eu, 'wikidata_tickers', lambda: {})
    monkeypatch.delenv('ESSAI', raising=False)
    with pytest.raises(SystemExit) as fin:
        eu.main()
    assert fin.value.code
    assert {nom: (tmp_path / nom).read_bytes() for nom in fichiers} == avant


def test_passage_complet_publie_les_trois_fichiers(tmp_path, monkeypatch):
    # bout à bout, sans réseau : Atlas Copco reliée par son symbole sans lettre de catégorie, rapport 2025 lu une fois
    # (extrait réel esef_atco_2025.json, au format xBRL-JSON), puis publié avec ses manques
    lei = '213800T8PC8Q4FYJZR07'
    url = '/213800T8PC8Q4FYJZR07/2025-12-31/ESEF/SE/1/atla-2025-12-31-1-en.json'
    faits = {}
    for i, (c, periodes) in enumerate(charger('esef_atco_2025.json')['faits'].items()):
        if not c.startswith('_'):
            for p, x in periodes.items():
                unite = 'iso4217:SEK/xbrli:shares' if 'PerShare' in c else 'iso4217:SEK'
                faits[f'f{i}'] = {'value': str(x), 'dimensions': {'concept': c, 'period': p, 'unit': unite}}
    monkeypatch.setattr(eu, 'RACINE', str(tmp_path))
    monkeypatch.setattr(eu, 'CACHE', str(tmp_path / 'cache'))
    monkeypatch.setattr(eu.time, 'sleep', lambda s: None)
    monkeypatch.setattr(eu, 'liste_rapports', lambda: {lei: {'nom': 'ATLAS COPCO AKTIEBOLAG', 'pays': {'SE'}, 'rapports': [
        {'entite': '1', 'pays': 'SE', 'fin': '2025-12-31', 'json': url, 'traite': '2026-03-01', 'erreurs': 0, 'lei': lei}]}})
    monkeypatch.setattr(eu, 'wikidata_tickers', lambda: {('ATCO', 'SE'): {lei}})
    monkeypatch.setattr(eu, 'telecharger', lambda *a, **k: json.dumps({'facts': faits}).encode())
    monkeypatch.delenv('ESSAI', raising=False)
    eu.main()
    comptes = json.loads((tmp_path / 'comptes-europe.json').read_text())
    ligne = dict(zip(comptes['colonnes'], comptes['societes']['ATCO-A.ST']['exercices'][-1]))
    assert ligne['fin_exercice'] == '2025-12-31' and ligne['net_m'] == 26420.0 and comptes['societes']['ATCO-A.ST']['devise'] == 'SEK'
    manques = json.loads((tmp_path / 'manques-europe.json').read_text())['societes']
    assert 'ATCO-A.ST' not in manques or manques['ATCO-A.ST']['raison'] == 'incomplet'
    assert manques['AI.PA']['raison'] == 'non_relie'  # le reste de la base, sans rapport dans cette liste réduite
    assert (tmp_path / 'societes-europe.json').exists()


# --- Relecture N-1 : une entrée gardée suit l'ordre actuel des colonnes -------------------------------------------

def test_entree_gardee_remise_dans_l_ordre_des_colonnes():
    lei = '213800T8PC8Q4FYJZR07'
    actuelles = colonnes()
    # fichier publié avec un autre ordre et une colonne de plus (cas construit : chaque case porte le nom de sa colonne)
    avant = [actuelles[0]] + list(reversed(actuelles[1:])) + ['colonne_retiree']
    precedent = {'ATCO-A.ST': {'nom': 'Atlas Copco', 'lei': lei, 'devise': 'SEK', 'exercices': [[f'v_{c}' for c in avant]]}}
    societes = [('ATCO-A.ST', lei, 'Atlas Copco', False)]
    sortie, _ = eu.assembler(societes, {lei: [('2025-12-31', 'u2025')]}.get, {}.get, precedent, actuelles, avant)
    assert sortie['ATCO-A.ST']['exercices'] == [[f'v_{c}' for c in actuelles]]
    assert sortie['ATCO-A.ST']['non_relu'] == ['2025-12-31']


def test_entree_gardee_sans_une_colonne_ajoutee_depuis_la_laisse_vide():
    lei = '213800T8PC8Q4FYJZR07'
    avant = [c for c in colonnes() if c != 'net_m']
    precedent = {'ATCO-A.ST': {'nom': 'Atlas Copco', 'lei': lei, 'devise': 'SEK', 'exercices': [[f'v_{c}' for c in avant]]}}
    sortie, _ = eu.assembler([('ATCO-A.ST', lei, 'Atlas Copco', False)], {lei: [('2025-12-31', 'u2025')]}.get, {}.get,
                             precedent, colonnes(), avant)
    # une case vide n'est jamais un chiffre faux ; les autres colonnes suivent leur nom
    assert sortie['ATCO-A.ST']['exercices'] == [[None if c == 'net_m' else f'v_{c}' for c in colonnes()]]


def test_entree_gardee_impossible_a_remettre_en_ordre_arrete_le_passage():
    lei = '213800T8PC8Q4FYJZR07'
    precedent = {'ATCO-A.ST': {'nom': 'Atlas Copco', 'lei': lei, 'devise': 'SEK', 'exercices': [[None] * 30]}}
    lire = {}.get
    # une ligne qui n'a pas autant de cases que le fichier publié a de colonnes : on ne sait pas lire ses chiffres
    with pytest.raises(eu.ColonnesIncompatibles):
        eu.assembler([('ATCO-A.ST', lei, 'Atlas Copco', False)], {lei: [('2025-12-31', 'u2025')]}.get, lire, precedent, colonnes(), colonnes())
    # un fichier publié sans colonne « fin_exercice » : on ne sait pas dater ses lignes
    precedent['ATCO-A.ST']['exercices'] = [[None] * (len(colonnes()) - 1)]
    with pytest.raises(eu.ColonnesIncompatibles):
        eu.assembler([('ATCO-A.ST', lei, 'Atlas Copco', False)], {lei: [('2025-12-31', 'u2025')]}.get, lire, precedent, colonnes(), colonnes()[1:])


def fichiers_publies(tmp_path, colonnes_publiees, ligne):
    lei = '213800T8PC8Q4FYJZR07'
    fichiers = {
        'comptes-europe.json': {'prepare_le': '2026-12-11', 'colonnes': colonnes_publiees,
                                'societes': {'ATCO-A.ST': {'nom': 'Atlas Copco', 'lei': lei, 'devise': 'SEK', 'exercices': [ligne]}}},
        'societes-europe.json': {'prepare_le': '2026-12-11', 'societes': {}},
        'manques-europe.json': {'prepare_le': '2026-12-11', 'societes': {}},
    }
    for nom, d in fichiers.items():
        (tmp_path / nom).write_text(json.dumps(d))
    return {nom: (tmp_path / nom).read_bytes() for nom in fichiers}


def passage_sans_reseau(tmp_path, monkeypatch):
    lei = '213800T8PC8Q4FYJZR07'
    monkeypatch.setattr(eu, 'RACINE', str(tmp_path))
    monkeypatch.setattr(eu, 'CACHE', str(tmp_path / 'cache'))
    monkeypatch.setattr(eu, 'liste_rapports', lambda: {lei: {'nom': 'ATLAS COPCO AKTIEBOLAG', 'pays': {'SE'}, 'rapports': [
        {'entite': '1', 'pays': 'SE', 'fin': '2025-12-31', 'json': '/x/atla-2025.json', 'traite': '2026-03-01', 'erreurs': 0, 'lei': lei}]}})
    monkeypatch.setattr(eu, 'wikidata_tickers', lambda: {('ATCO', 'SE'): {lei}})
    monkeypatch.setattr(eu, 'telecharger', lambda *a, **k: (_ for _ in ()).throw(OSError('429')))
    monkeypatch.delenv('ESSAI', raising=False)


def test_colonne_ajoutee_et_rapport_non_lu_le_passage_publie(tmp_path, monkeypatch):
    avant = [c for c in colonnes() if c != 'net_m']
    fichiers_publies(tmp_path, avant, ['2024-12-31'] + [1] * (len(avant) - 1))
    passage_sans_reseau(tmp_path, monkeypatch)
    eu.main()
    comptes = json.loads((tmp_path / 'comptes-europe.json').read_text())
    entree = comptes['societes']['ATCO-A.ST']
    ligne = dict(zip(comptes['colonnes'], entree['exercices'][-1]))
    assert ligne['fin_exercice'] == '2024-12-31' and ligne['net_m'] is None and ligne['roic'] == 1
    assert entree['non_relu'] == ['2025-12-31']


def test_entree_illisible_et_rapport_non_lu_rien_n_est_publie(tmp_path, monkeypatch):
    avant_octets = fichiers_publies(tmp_path, colonnes(), [None] * 30)
    passage_sans_reseau(tmp_path, monkeypatch)
    with pytest.raises(SystemExit) as fin:
        eu.main()
    assert fin.value.code
    assert {nom: (tmp_path / nom).read_bytes() for nom in avant_octets} == avant_octets


# --- Relecture N-2 : une réponse vide ou un dernier rapport sans ligne compte comme non lu ------------------------

def test_reponse_vide_ou_illisible_ni_gardee_ni_lue(tmp_path, monkeypatch):
    monkeypatch.setattr(eu, 'CACHE', str(tmp_path))
    monkeypatch.setattr(eu.time, 'sleep', lambda s: None)
    for reponse in (None, b'<html>trop de demandes</html>', b'{"facts": {}}', b'{}'):
        monkeypatch.setattr(eu, 'telecharger', lambda *a, r=reponse, **k: r)
        assert eu.extraire(URL) is None
        assert not os.path.exists(tmp_path) or os.listdir(tmp_path) == []


def test_ancien_cache_vide_compte_comme_non_lu(tmp_path, monkeypatch):
    # l'ancien lecteur gardait {} pour une réponse vide (404) : ce n'est pas un rapport lu
    monkeypatch.setattr(eu, 'CACHE', str(tmp_path))
    with open(eu.chemins_cache(URL)[1], 'w') as f:
        json.dump({}, f)
    assert eu.extraire(URL, lire_si_absent=False) is None


def test_dernier_rapport_sans_ligne_marque_a_part():
    faits_2025 = charger('esef_atco_2025.json')['faits']
    lei = '213800T8PC8Q4FYJZR07'
    rapports = {lei: [('2025-12-31', 'u2025'), ('2026-12-31', 'u2026')]}
    societes = [('ATCO-A.ST', lei, 'Atlas Copco', False)]
    lus = {'u2025': faits_2025, 'u2026': {'_devise': 'SEK'}}.get  # 2026 lu mais sans chiffre d'affaires ni bénéfice
    precedent = {'ATCO-A.ST': {'nom': 'Atlas Copco', 'lei': lei, 'devise': 'SEK', 'exercices': [['2025-12-31'] + [None] * 34]}}
    sortie, manques = eu.assembler(societes, rapports.get, lus, precedent, colonnes())
    # lu mais sans ligne : marque et raison distinctes du réseau (relancer ne sert à rien)
    assert sortie['ATCO-A.ST']['sans_ligne'] == ['2026-12-31'] and 'non_relu' not in sortie['ATCO-A.ST']
    assert manques['ATCO-A.ST']['raison'] == 'rapport_sans_ligne' and manques['ATCO-A.ST']['rapports_sans_ligne'] == ['2026-12-31']
    sortie, manques = eu.assembler(societes, rapports.get, lus, {}, colonnes())
    assert 'ATCO-A.ST' not in sortie and manques['ATCO-A.ST']['raison'] == 'rapport_sans_ligne'


# --- Relecture N-4 : la fin d'exercice prise dans les faits du rapport ---------------------------------------------

def test_fin_d_exercice_prise_dans_les_faits_du_rapport():
    # Unilever : la liste classe le rapport 2025 au jour de sa publication (12/02/2026)
    u = charger('esef_ulvr_2025.json')
    assert eu.fin_exercice(u['faits'], u['fin_dans_la_liste']) == '2025-12-31'
    # Atlas Copco : la liste donne déjà la bonne fin, rien ne change
    assert eu.fin_exercice(charger('esef_atco_2025.json')['faits'], '2025-12-31') == '2025-12-31'
    # pas d'exercice annuel dans les faits : la fin de la liste reste (et le rapport ne donnera pas de ligne)
    assert eu.fin_exercice({'_devise': 'EUR'}, '2026-02-12') == '2026-02-12'
    # une fin trouvée après la date de la liste, ou plus d'un an avant : la date de la liste reste
    assert eu.fin_exercice(u['faits'], '2025-06-30') == '2025-06-30'
    assert eu.fin_exercice(u['faits'], '2027-06-30') == '2027-06-30'


def test_unilever_retrouve_son_exercice_2025():
    u = charger('esef_ulvr_2025.json')
    lei = '549300MKFYEKVRWML317'
    rapports = {lei: [('2021-12-31', 'u2021'), (u['fin_dans_la_liste'], 'u2025')]}
    sortie, manques = eu.assembler([('ULVR.L', lei, 'Unilever PLC', False)], rapports.get, {'u2021': {}, 'u2025': u['faits']}.get, {}, colonnes())
    entree = sortie['ULVR.L']
    ligne = dict(zip(colonnes(), entree['exercices'][-1]))
    assert ligne['fin_exercice'] == '2025-12-31' and 'sans_ligne' not in entree and entree['devise'] == 'EUR'
    assert ligne['net_m'] == 9469.0 and ligne['marge'] == round(9469 / 50503, 4) and ligne['dettes_m'] == 52884.0
    assert ligne['croissance'] == round(50503 / 52479 - 1, 4)  # l'exercice précédent, d'après le même rapport
    # le même exercice sous deux dates de la liste (cas construit) : une seule ligne 2025
    rapports = {lei: [('2025-12-31', 'a'), (u['fin_dans_la_liste'], 'b')]}
    sortie, _ = eu.assembler([('ULVR.L', lei, 'Unilever PLC', False)], rapports.get, {'a': u['faits'], 'b': u['faits']}.get, {}, colonnes())
    # 2024 vient de l'exercice d'avant redonné par le même rapport (29/12/2026)
    assert [l[0] for l in sortie['ULVR.L']['exercices']] == ['2024-12-31', '2025-12-31']


# --- Relecture N-5 : un rapport intermédiaire ne prend jamais la place du rapport annuel ----------------------------
# Rapports intermédiaires construits à partir des faits réels d'Unilever 2025 (filings.xbrl.org refusait les demandes
# au moment de ces tests) : ce ne sont pas des rapports publiés.

def semestriel_construit():
    """Un rapport semestriel classé au 30/06/2026 : le premier semestre 2026, les bilans au 30/06 et au 31/12/2025, et la
    colonne « exercice 2025 » reprise en comparaison (pratique courante)."""
    u = charger('esef_ulvr_2025.json')['faits']
    an_2025 = '2025-01-01T00:00:00/2026-01-01T00:00:00'
    s1 = '2026-01-01T00:00:00/2026-07-01T00:00:00'
    return {
        'ifrs-full:Revenue': {s1: 24800000000.0, an_2025: u['ifrs-full:Revenue'][an_2025]},
        'ifrs-full:ProfitLossAttributableToOwnersOfParent': {s1: 3100000000.0, an_2025: u['ifrs-full:ProfitLossAttributableToOwnersOfParent'][an_2025]},
        'ifrs-full:ProfitLossFromOperatingActivities': {s1: 4500000000.0, an_2025: u['ifrs-full:ProfitLossFromOperatingActivities'][an_2025]},
        'ifrs-full:Equity': {'2026-07-01T00:00:00': 18000000000.0, '2026-01-01T00:00:00': u['ifrs-full:Equity']['2026-01-01T00:00:00']},
        'ifrs-full:CashAndCashEquivalents': {'2026-07-01T00:00:00': 3500000000.0, '2026-01-01T00:00:00': u['ifrs-full:CashAndCashEquivalents']['2026-01-01T00:00:00']},
        '_devise': 'EUR',
    }


def test_rapport_intermediaire_garde_sa_date():
    # une période du rapport finit à la date de la liste : la date n'est pas changée (Unilever, lui, n'en a aucune au 12/02)
    assert eu.fin_exercice(semestriel_construit(), '2026-06-30') == '2026-06-30'
    u = charger('esef_ulvr_2025.json')
    assert eu.fin_exercice(u['faits'], u['fin_dans_la_liste']) == '2025-12-31'


def test_rapport_intermediaire_ne_remplace_pas_la_ligne_annuelle_et_n_est_pas_signale():
    u = charger('esef_ulvr_2025.json')['faits']
    lei = '549300MKFYEKVRWML317'
    societe = [('ULVR.L', lei, 'Unilever PLC', False)]
    annuel_seul, _ = eu.assembler(societe, {lei: [('2025-12-31', 'a')]}.get, {'a': u}.get, {}, colonnes())
    rapports = {lei: [('2025-12-31', 'a'), ('2026-06-30', 's')]}
    sortie, manques = eu.assembler(societe, rapports.get, {'a': u, 's': semestriel_construit()}.get, {}, colonnes())
    # la ligne 2025 reste celle du rapport annuel ; le semestriel, dernier de la liste, n'est ni une ligne ni « sans_ligne »
    assert sortie['ULVR.L'] == annuel_seul['ULVR.L']
    assert 'ULVR.L' not in manques or manques['ULVR.L']['raison'] == 'incomplet'


def test_un_rapport_date_d_apres_ses_faits_ne_remplace_jamais_le_rapport_annuel():
    # même exercice 2025 : le rapport annuel classé au 31/12/2025 et un rapport classé au 12/02/2026 (daté d'après ses
    # faits) aux chiffres différents (cas construit) : le rapport annuel reste, même s'il vient avant dans la liste
    u = charger('esef_ulvr_2025.json')['faits']
    autre = dict(u, **{'ifrs-full:Revenue': {k: v + 1000000000.0 for k, v in u['ifrs-full:Revenue'].items()}})
    lei = '549300MKFYEKVRWML317'
    rapports = {lei: [('2025-12-31', 'annuel'), ('2026-02-12', 'publie_le_12_02')]}
    sortie, _ = eu.assembler([('ULVR.L', lei, 'Unilever PLC', False)], rapports.get, {'annuel': u, 'publie_le_12_02': autre}.get, {}, colonnes())
    ligne = dict(zip(colonnes(), sortie['ULVR.L']['exercices'][-1]))
    assert ligne['fin_exercice'] == '2025-12-31' and ligne['marge'] == round(9469 / 50503, 4)


def test_fin_d_exercice_par_la_majorite_des_faits():
    # un seul fait annuel égaré finissant le 31/01/2026 ne fait pas la fin d'exercice (cas construit sur Unilever)
    u = charger('esef_ulvr_2025.json')
    faits = dict(u['faits'], **{'ifrs-full:DividendsPaidClassifiedAsFinancingActivities': {'2025-02-01T00:00:00/2026-02-01T00:00:00': 1.0}})
    assert eu.fin_exercice(faits, u['fin_dans_la_liste']) == '2025-12-31'


def test_deux_rapports_dates_d_apres_leurs_faits_le_plus_recent_l_emporte():
    # même exercice 2025, deux rapports classés à leur date de publication (cas construit : un rapport puis sa
    # correction) : le plus récent de la liste donne la ligne
    u = charger('esef_ulvr_2025.json')['faits']
    corrige = dict(u, **{'ifrs-full:Revenue': {k: v + 1000000000.0 for k, v in u['ifrs-full:Revenue'].items()}})
    lei = '549300MKFYEKVRWML317'
    rapports = {lei: [('2026-02-10', 'premier'), ('2026-02-12', 'corrige')]}
    sortie, _ = eu.assembler([('ULVR.L', lei, 'Unilever PLC', False)], rapports.get, {'premier': u, 'corrige': corrige}.get, {}, colonnes())
    ligne = dict(zip(colonnes(), sortie['ULVR.L']['exercices'][-1]))
    assert ligne['fin_exercice'] == '2025-12-31' and ligne['marge'] == round(9469 / 51503, 4)


def test_deux_exercices_clos_la_meme_annee_civile_ne_se_confondent_pas():
    # Ahold Delhaize : exercices clos le 1er janvier et le 31 décembre 2023 ; ce sont 2022 et 2023
    n = lambda ca, net: {'ca': ca * 1e6, 'net': net * 1e6, 'flux_exploitation': net * 2e6, 'invest_corporels': net * 1e6}
    lus = [('2022-01-02', {'N': n(75601, 2246), 'N-1': {}}), ('2023-01-01', {'N': n(86984, 2546), 'N-1': n(75601, 2246)}), ('2023-12-31', {'N': n(88649, 1874), 'N-1': n(86984, 2546)})]
    assert [(l[0], l[-2]) for l in eu.lignes_societe(lus)] == [('2022-01-02', 75601), ('2023-01-01', 86984), ('2023-12-31', 88649)]


def test_trimestres_pris_pour_des_exercices():
    # DFDS dépose chaque trimestre avec les douze derniers mois dedans
    assert eu.trop_proches(['2026-03-31', '2026-06-30']) and not eu.trop_proches(['2022-12-31', '2024-01-01', '2024-12-31']) and not eu.trop_proches(['v_fin', None])
    assert eu.mois_de_cloture(['2024-06-30', '2025-06-30', '2025-12-31']) == 6 and eu.mois_de_cloture(['2025-06-30', '2025-12-31']) == 12 and eu.mois_de_cloture([]) == 12
    # les premiers jours de janvier et les derniers de décembre sont la même clôture
    assert eu.mois_clos('2025-01-04') == eu.mois_clos('2025-12-31') == 12


def rapport_construit(fin, ca):
    """Les faits d'un rapport annuel de douze mois clos à cette date, avec l'exercice d'avant."""
    from datetime import date, timedelta
    f = {'_devise': 'EUR'}
    j = date.fromisoformat(fin) + timedelta(days=1)
    for ans, k in ((0, 1.0), (1, 0.9)):
        bout = j.replace(year=j.year - ans)
        duree, instant = f'{bout.replace(year=bout.year - 1).isoformat()}T00:00:00/{bout.isoformat()}T00:00:00', f'{bout.isoformat()}T00:00:00'
        for c, v in (('Revenue', 100), ('ProfitLoss', 10), ('ProfitLossAttributableToOwnersOfParent', 10)):
            f.setdefault(f'ifrs-full:{c}', {})[duree] = v * k * ca
        for c, v in (('Assets', 200), ('Equity', 90), ('EquityAttributableToOwnersOfParent', 90), ('Liabilities', 110)):
            f.setdefault(f'ifrs-full:{c}', {})[instant] = v * k * ca
    return f


def passe(fins, non_lus=(), precedent=None, clotures=None, ajoutee=True):
    lei, m = '213800T8PC8Q4FYJZR07', 1e6
    lire = {f: rapport_construit(f, m) for f in fins if f not in non_lus}
    p = {'X.PA': {'nom': 'X', 'lei': lei, 'devise': 'EUR', 'exercices': [[f] + [None] * (len(colonnes()) - 1) for f in precedent]}} if precedent else {}
    s, _ = eu.assembler([('X.PA', lei, 'X', ajoutee)], {lei: [(f, f) for f in fins]}.get, lire.get, p, colonnes(), None, clotures and {lei: clotures})
    return [e[0] for e in s['X.PA']['exercices']] if 'X.PA' in s else None


def test_changement_de_cloture():
    # de juin à décembre : le mois le plus fréquent est juin, et pourtant ses derniers exercices sont clos en décembre
    juin = ['2020-06-30', '2021-06-30', '2022-06-30', '2023-06-30']
    assert passe(juin + ['2023-12-31', '2024-12-31', '2025-12-31'], clotures=6) == ['2023-12-31', '2024-12-31', '2025-12-31']
    # des douze derniers mois déposés au 30 juin par une société qui clôt en décembre
    # 2023 : l'exercice d'avant redonné par le rapport 2024 (29/12/2026)
    assert passe(['2024-12-31', '2025-06-30', '2025-12-31', '2026-06-30'], clotures=12) == ['2023-12-31', '2024-12-31', '2025-12-31']
    # et des trimestres seuls : aucun exercice
    assert passe(['2026-03-31', '2026-06-30', '2026-09-30'], clotures=12) is None


def test_rapport_manquant_et_comptes_publies():
    ans = ['2021-12-31', '2022-12-31', '2023-12-31', '2024-12-31', '2025-12-31']
    # le dernier est lu, un ancien manque : les nouveaux comptes, même s'ils remontent moins loin que ceux d'avant, s'ils sont plus récents
    assert passe(ans, ['2021-12-31'], precedent=ans[:4])[-1] == '2025-12-31'
    # les comptes publiés s'arrêtent à la même année et remontent plus loin : ils restent
    assert passe(ans, ['2021-12-31'], precedent=ans) == ans
    # le dernier exercice n'est pas lu, un trimestre d'après l'est : rien plutôt que 2024 présenté comme le dernier
    assert passe(ans[2:] + ['2026-03-31'], ['2025-12-31'], clotures=12) is None
    assert passe(ans, ['2025-12-31'], precedent=ans[:4]) == ans[:4]


def test_un_passif_ecrit_au_signe_contraire_est_redresse():
    # Berkeley, 30/04/2021 (millions) : 5 552,2 d'actif, 3 175,4 de capitaux propres, « -2 376,8 » de dettes
    g = {'actif_total': 5552.2, 'capitaux_totaux': 3175.4, 'capitaux_propres': 3175.4, 'dettes_totales': -2376.8, 'passif_ct': -1682.0, 'reserves': 4000.0}
    eu.redresser_signes(g)
    assert (g['dettes_totales'], g['passif_ct'], g['capitaux_propres'], g['reserves']) == (2376.8, 1682.0, 3175.4, 4000.0)
    # Pricer, 31/12/2021 : la part du groupe est écrite à l'envers elle aussi ; les réserves ne sont pas sûres
    g = {'actif_total': 1730.68, 'capitaux_totaux': 796.869, 'capitaux_propres': -796.869, 'dettes_totales': -933.811, 'passif_ct': -887.659, 'reserves': -268.0}
    eu.redresser_signes(g)
    assert (g['capitaux_propres'], g['dettes_totales'], g['passif_ct']) == (796.869, 933.811, 887.659) and 'reserves' not in g


def test_un_total_des_dettes_negatif_que_rien_ne_prouve_reste_vide():
    g = {'actif_total': 1000.0, 'capitaux_totaux': 300.0, 'dettes_totales': -500.0, 'passif_ct': -200.0}
    eu.redresser_signes(g)
    assert 'dettes_totales' not in g and 'passif_ct' not in g
    assert eu.total_des_dettes({'actif_total': 100.0, 'capitaux_totaux': 130.0}) is None


def test_les_loyers_suivent_le_signe_du_passif():
    g = {'actif_total': 5552.2, 'capitaux_totaux': 3175.4, 'dettes_totales': -2376.8, 'loyers_lt': -3.8, 'loyers_ct': -2.1}
    eu.redresser_signes(g)
    assert (g['loyers_lt'], g['loyers_ct']) == (3.8, 2.1)
    g = {'actif_total': 1000.0, 'capitaux_totaux': 300.0, 'dettes_totales': -500.0, 'loyers': -40.0, 'loyers_lt': -30.0, 'loyers_ct': -10.0}
    eu.redresser_signes(g)
    assert not {'loyers', 'loyers_lt', 'loyers_ct'} & set(g)


def test_un_nombre_d_actions_nul_ou_dix_fois_autre_ne_remplace_pas_celui_en_ligne():
    colonnes = ['fin_exercice', 'dilution', 'actions_m']
    publie = {'exercices': [['2021-12-31', None, 1.748], ['2022-12-31', -0.0, 1.748], ['2023-12-31', -0.0, 1.748]]}
    lignes = [['2021-12-31', None, 0.0], ['2022-12-31', 0.0303, 0.0], ['2023-12-31', -0.0, 1.748]]
    garder = eu.garder_actions_en_ligne
    assert garder(colonnes, lignes, publie, colonnes) == publie['exercices']
    assert lignes[0][2] == 0.0  # les lignes reçues ne sont pas touchées
    # sans nombre en ligne : la case reste vide, avec sa dilution ; un nombre négatif aussi
    assert garder(colonnes, [['2022-12-31', 0.03, 0.0], ['2023-12-31', 0.1, -2.0]]) == [['2022-12-31', None, None], ['2023-12-31', None, None]]
    # une case vidée par une autre règle le reste
    assert garder(colonnes, [['2022-12-31', None, None], lignes[2]], publie, colonnes)[0] == ['2022-12-31', None, None]
    # plus de dix fois autre avec un voisin d'accord avec l'ancien : l'ancien reste ; tous les exercices corrigés ensemble : la correction passe
    assert garder(colonnes, [['2022-12-31', 0.1, 174.8], lignes[2]], publie, colonnes)[0] == publie['exercices'][1]
    corriges = [[f, d, 174.8] for f, d, _ in publie['exercices']]
    assert garder(colonnes, corriges, publie, colonnes) == corriges
    # une valeur jugée à la main fait foi
    assert garder(colonnes, [['2022-12-31', 0.1, 174.8], lignes[2]], publie, colonnes, [('2022-12-31', 'valeur:actions', 1748e5)])[0][2] == 174.8
