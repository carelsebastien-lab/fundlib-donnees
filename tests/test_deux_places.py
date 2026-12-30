"""Les sociétés étrangères cotées aussi à New York, sous leur symbole d'origine (edgar/construire_deux_places.py, historique/decouper.py deux-places)."""
import csv
import importlib.util
import json
import os
import re
import sys

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
sys.path.insert(0, os.path.join(RACINE, 'edgar'))
import construire_comptes_etrangers as etr  # noqa: E402
import construire_deux_places as deux  # noqa: E402

_spec = importlib.util.spec_from_file_location('decouper_historique', os.path.join(RACINE, 'historique', 'decouper.py'))
h = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(h)

COL = ['fin_exercice', 'ca_m', 'net_m']
SAP = {'nom': 'SAP SE', 'cik': 1000184, 'devise': 'EUR', 'exercices': [['2025-12-31', 36800.0, 7161.0]]}


def table(*lignes):
    return [dict(zip(('symbole', 'cik', 'new_york', 'nom', 'nom_sec'), l)) for l in lignes]


def test_le_lien_tient_au_numero_de_la_societe_pas_a_son_symbole():
    us = {'societes': {'SAPX': SAP, 'MRK': {**SAP, 'cik': 310158}}}
    sortie, absentes = deux.construire(us, {}, table(('SAP.DE', '1000184', 'SAP', 'SAP SE', 'SAP SE'), ('ZZZ.SW', '99', 'ZZZ', 'Zzz', 'Zzz')))
    assert sortie == {'SAP.DE': {'nom': 'SAP SE', 'cik': 1000184, 'new_york': 'SAPX', 'devise': 'EUR', 'exercices': SAP['exercices']}}
    assert absentes == ['ZZZ.SW']


def test_une_societe_lue_en_europe_garde_son_rapport_europeen():
    assert deux.construire({'societes': {'SAP': SAP}}, {'SAP.DE': {}}, table(('SAP.DE', '1000184', 'SAP', 'SAP SE', 'SAP SE'))) == ({}, [])


def test_un_fichier_qui_se_vide_n_est_pas_ecrit(tmp_path, monkeypatch):
    monkeypatch.setattr(deux, 'RACINE', str(tmp_path))
    monkeypatch.setattr(deux, 'archive_des_faits', lambda: lambda cik: {})
    os.makedirs(tmp_path / 'edgar')
    (tmp_path / 'edgar' / 'deux-places.tsv').write_text('symbole\tcik\tnew_york\tnom\tnom_sec\nSAP.DE\t1000184\tSAP\tSAP SE\tSAP SE\n', encoding='utf-8')
    def us(societes):
        (tmp_path / 'comptes-us.json').write_text(json.dumps({'prepare_le': '2026-12-29', 'colonnes': COL, 'societes': societes}), encoding='utf-8')
    us({'SAP': SAP})
    deux.main()
    ecrit = (tmp_path / 'comptes-deux-places.json').read_text(encoding='utf-8')
    assert json.loads(ecrit)['colonnes'] == COL
    us({'AAA': {**SAP, 'cik': 1}})
    with pytest.raises(SystemExit):
        deux.main()
    assert (tmp_path / 'comptes-deux-places.json').read_text(encoding='utf-8') == ecrit
    # passée dans le fichier européen, elle n'est pas perdue
    (tmp_path / 'comptes-europe.json').write_text(json.dumps({'societes': {'SAP.DE': {}}}), encoding='utf-8')
    deux.main()
    assert json.loads((tmp_path / 'comptes-deux-places.json').read_text(encoding='utf-8'))['societes'] == {}


def test_la_table_livree_ne_relie_que_des_memes_societes():
    with open(os.path.join(RACINE, 'edgar', 'deux-places.tsv'), encoding='utf-8', newline='') as f:
        lignes = list(csv.DictReader(f, delimiter='\t'))
    assert len(lignes) >= 77 and deux.lire_table(os.path.join(RACINE, 'edgar', 'deux-places.tsv')) == lignes
    symboles = {l['symbole'] for l in lignes}
    # des noms qui se ressemblent, d'autres sociétés
    assert not symboles & {'MRK.DE', '271560.KS', 'APA.AX', 'GNE.AX', '003670.KS', '047050.KS', '4307.T', '8015.T', '8309.T', 'FRE.DE', 'PBB.DE'}
    assert next(l for l in lignes if l['symbole'] == 'UBSG.SW')['cik'] == '1610520'  # UBS Group AG, et non UBS AG
    def net(n):
        return {m for m in re.findall(r'[A-Z0-9]+', n.upper()) if m not in {'INC', 'CORP', 'LTD', 'PLC', 'AG', 'SA', 'SE', 'NV', 'THE', 'GROUP', 'HOLDINGS', 'CO'}}
    sans_mot_commun = [l['symbole'] for l in lignes if not net(l['nom']) & net(l['nom_sec'])]
    assert sans_mot_commun == []


def test_les_paquets_portent_les_memes_exercices_sous_l_autre_symbole(tmp_path, monkeypatch):
    monkeypatch.setattr(h, 'RACINE', str(tmp_path))
    vide = [None] * (len(h.COLONNES) - 3)
    edgar = {'source': 'edgar', 'devise': 'EUR', 'exercices': [[f'{a}-12-31', 1.0, 2.0] + vide for a in range(2010, 2026)]}
    h.ecrire(str(tmp_path / 'historique-paquets'), {'SAP': edgar, 'BNP.PA': {**edgar, 'source': 'esef'}, 'VIEUX.DE': {**edgar, 'source': 'new_york'}})
    (tmp_path / 'comptes-deux-places.json').write_text(json.dumps({'societes': {
        'SAP.DE': {'new_york': 'SAP', 'devise': 'EUR'}, 'BNP.PA': {'new_york': 'SAP', 'devise': 'EUR'}, 'X.TO': {'new_york': 'SAP', 'devise': 'CAD'}}}), encoding='utf-8')
    h.main('deux-places')
    lus = h.publies(str(tmp_path / 'historique-paquets'))
    assert lus['SAP.DE'] == {**edgar, 'source': 'new_york'} and lus['SAP'] == edgar
    assert lus['BNP.PA']['source'] == 'esef'      # l'européenne garde le sien
    assert 'X.TO' not in lus and 'VIEUX.DE' not in lus  # une autre monnaie ne se colle pas ; une société sortie de la table s'en va


def test_les_comptes_annuels_deposes_en_6k():
    faits = {'NetIncomeLoss': {'units': {'CAD': [
        {'form': '6-K', 'start': '2025-01-01', 'end': '2025-12-31', 'val': 4720e6}, {'form': '6-K', 'start': '2025-10-01', 'end': '2025-12-31', 'val': 1200e6}]}}}
    assert etr.annuels(faits, ['NetIncomeLoss'], 'CAD', True) == {}
    assert etr.annuels(etr.comme_annuels(faits), ['NetIncomeLoss'], 'CAD', True) == {'2025-12-31': 4720e6}
    assert etr.devise_des_comptes(etr.comme_annuels(faits)) == 'CAD'
    assert faits['NetIncomeLoss']['units']['CAD'][0]['form'] == '6-K'


def test_part_du_groupe():
    """Le total, minoritaires compris, ne passe jamais pour la part du groupe (Deutsche Bank, Fortis, 29/12/2026)."""
    import construire_comptes_etrangers as c

    def faits(**series):
        return {e: {'units': {'EUR': [{'end': f'{a}-12-31', 'val': v, 'form': '20-F'} for a, v in s.items()]}} for e, s in series.items()}

    cp = c.INSTANT_IFRS['capitaux_propres']
    m = c.MINORITAIRES['capitaux_propres']

    def lire(**series):
        return {d[:4]: v for d, v in c.part_du_groupe(faits(**series), cp, 'EUR', False, m).items()}
    # des obligations perpétuelles et des minoritaires dans le total : la case reste vide
    assert lire(EquityAttributableToOwnersOfParent={2022: 62, 2023: 66}, Equity={2022: 72, 2023: 76, 2024: 82}) == {'2022': 62, '2023': 66}
    # la même chose à 1 % près : le total convient
    assert lire(EquityAttributableToOwnersOfParent={2023: 995}, Equity={2023: 1000, 2024: 1100}) == {'2023': 995, '2024': 1100}
    # les minoritaires publiés expliquent tout l'écart : ils se retirent
    assert lire(EquityAttributableToOwnersOfParent={2023: 90}, Equity={2023: 100, 2024: 120}, NoncontrollingInterests={2023: 10, 2024: 15}) == {'2023': 90, '2024': 105}
    # ils ne l'expliquent pas : vide
    assert lire(EquityAttributableToOwnersOfParent={2023: 70}, Equity={2023: 100, 2024: 120}, NoncontrollingInterests={2023: 10, 2024: 15}) == {'2023': 70}
    # une société qui ne publie que le total : rien ne le contredit
    assert lire(Equity={2023: 100, 2024: 120}) == {'2023': 100, '2024': 120}
    # le bénéfice des actionnaires ordinaires avant le total (sociétés canadiennes aux normes américaines)
    assert c.DUREE_US['net'] == ['NetIncomeLoss', 'NetIncomeLossAvailableToCommonStockholdersBasic', 'ProfitLoss']
