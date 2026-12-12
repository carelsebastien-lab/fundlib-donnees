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
    n = {'ca': 1000.0, 'net': 50.0, 'exploitation': 80.0, 'emprunts': 200.0, 'tresorerie': 30.0}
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


def test_entree_gardee_sans_une_colonne_actuelle_arrete_le_passage():
    lei = '213800T8PC8Q4FYJZR07'
    avant = [c for c in colonnes() if c != 'net_m']
    precedent = {'ATCO-A.ST': {'nom': 'Atlas Copco', 'lei': lei, 'devise': 'SEK', 'exercices': [[None] * len(avant)]}}
    with pytest.raises(eu.ColonnesIncompatibles):
        eu.assembler([('ATCO-A.ST', lei, 'Atlas Copco', False)], {lei: [('2025-12-31', 'u2025')]}.get, {}.get, precedent, colonnes(), avant)


def test_colonnes_changees_et_rapport_non_lu_rien_n_est_publie(tmp_path, monkeypatch):
    lei = '213800T8PC8Q4FYJZR07'
    avant = [c for c in colonnes() if c != 'net_m']
    fichiers = {
        'comptes-europe.json': {'prepare_le': '2026-12-11', 'colonnes': avant,
                                'societes': {'ATCO-A.ST': {'nom': 'Atlas Copco', 'lei': lei, 'devise': 'SEK', 'exercices': [[None] * len(avant)]}}},
        'societes-europe.json': {'prepare_le': '2026-12-11', 'societes': {}},
        'manques-europe.json': {'prepare_le': '2026-12-11', 'societes': {}},
    }
    for nom, d in fichiers.items():
        (tmp_path / nom).write_text(json.dumps(d))
    avant_octets = {nom: (tmp_path / nom).read_bytes() for nom in fichiers}
    monkeypatch.setattr(eu, 'RACINE', str(tmp_path))
    monkeypatch.setattr(eu, 'CACHE', str(tmp_path / 'cache'))
    monkeypatch.setattr(eu, 'liste_rapports', lambda: {lei: {'nom': 'ATLAS COPCO AKTIEBOLAG', 'pays': {'SE'}, 'rapports': [
        {'entite': '1', 'pays': 'SE', 'fin': '2025-12-31', 'json': '/x/atla-2025.json', 'traite': '2026-03-01', 'erreurs': 0, 'lei': lei}]}})
    monkeypatch.setattr(eu, 'wikidata_tickers', lambda: {('ATCO', 'SE'): {lei}})
    monkeypatch.setattr(eu, 'telecharger', lambda *a, **k: (_ for _ in ()).throw(OSError('429')))
    monkeypatch.delenv('ESSAI', raising=False)
    with pytest.raises(SystemExit) as fin:
        eu.main()
    assert fin.value.code
    assert {nom: (tmp_path / nom).read_bytes() for nom in fichiers} == avant_octets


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


def test_dernier_rapport_sans_ligne_compte_comme_non_lu():
    faits_2025 = charger('esef_atco_2025.json')['faits']
    lei = '213800T8PC8Q4FYJZR07'
    rapports = {lei: [('2025-12-31', 'u2025'), ('2026-12-31', 'u2026')]}
    societes = [('ATCO-A.ST', lei, 'Atlas Copco', False)]
    lus = {'u2025': faits_2025, 'u2026': {'_devise': 'SEK'}}.get  # 2026 lu mais sans chiffre d'affaires ni bénéfice
    precedent = {'ATCO-A.ST': {'nom': 'Atlas Copco', 'lei': lei, 'devise': 'SEK', 'exercices': [['2025-12-31'] + [None] * 34]}}
    sortie, manques = eu.assembler(societes, rapports.get, lus, precedent, colonnes())
    assert sortie['ATCO-A.ST']['non_relu'] == ['2026-12-31'] and manques['ATCO-A.ST']['raison'] == 'rapport_non_lu'
    sortie, manques = eu.assembler(societes, rapports.get, lus, {}, colonnes())
    assert 'ATCO-A.ST' not in sortie and manques['ATCO-A.ST']['raison'] == 'rapport_non_lu'
