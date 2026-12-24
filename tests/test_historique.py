"""L'historique des comptes : tous les exercices publiés, rangés en 64 paquets pour l'appli (historique/decouper.py)."""
import importlib.util
import json
import os
import sys

import pytest

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, RACINE)
sys.path.insert(0, os.path.join(RACINE, 'edgar'))
import comptes_communs as communs  # noqa: E402
import construire_comptes_etrangers as etr  # noqa: E402
import construire_comptes_us as us  # noqa: E402

_spec = importlib.util.spec_from_file_location('decouper_historique', os.path.join(RACINE, 'historique', 'decouper.py'))
h = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(h)

COL = ['fin_exercice', 'roic', 'actions_m', 'net_m', 'dilution', 'ca_m', 'fcf_m']


def preparer(tmp_path, monkeypatch, us_=None, europe=None):
    monkeypatch.setattr(h, 'RACINE', str(tmp_path))
    if us_ is not None:
        communs.ecrire_historique(str(tmp_path), COL, us_)
    if europe is not None:
        (tmp_path / 'comptes-europe.json').write_text(json.dumps({'colonnes': COL, 'societes': europe}), encoding='utf-8')


def societe(annees, devise='USD', **plus):
    return {'nom': 'X', 'devise': devise, 'exercices': [[f'{a}-12-31', 0.1, 50, 2.5, 0.02, 10.0 + a - 2000, None] for a in annees], **plus}


def lus(tmp_path):
    res = {}
    for n in range(64):
        p = json.loads((tmp_path / 'historique-paquets' / f'{n:02d}.json').read_text(encoding='utf-8'))
        assert p['version'] == 1 and p['colonnes'] == h.COLONNES
        for s, v in p['societes'].items():
            assert h.numero_paquet(s) == n
            res[s] = v
    return res


def test_tous_les_exercices_et_seulement_les_colonnes_de_l_historique(tmp_path, monkeypatch):
    preparer(tmp_path, monkeypatch, {'AAA': societe(range(2009, 2026))})
    h.main('us')
    e = lus(tmp_path)['AAA']
    assert [l[0][:4] for l in e['exercices']] == [str(a) for a in range(2009, 2026)] and e['devise'] == 'USD'
    assert dict(zip(h.COLONNES, e['exercices'][0])) == {**dict.fromkeys(h.COLONNES), 'fin_exercice': '2009-12-31', 'roic': 0.1, 'net_m': 2.5, 'ca_m': 19.0}
    # les nombres d'actions d'il y a dix ans ne tiennent pas compte des divisions faites depuis : jamais dans l'historique
    assert 'actions_m' not in h.COLONNES and 'dilution' not in h.COLONNES


def test_chaque_appel_ne_touche_que_ses_societes(tmp_path, monkeypatch):
    preparer(tmp_path, monkeypatch, {'AAA': societe([2024, 2025]), 'BRK-B': societe([2025])}, {'MC.PA': societe([2024], 'EUR')})
    h.main('us')
    h.main('europe')
    assert set(lus(tmp_path)) == {'AAA', 'BRK.B', 'MC.PA'}  # les symboles de l'appli, comme pour les analyses
    preparer(tmp_path, monkeypatch, {'AAA': societe([2024, 2025, 2026]), 'BRK-B': societe([2025])})
    h.main('us')
    e = lus(tmp_path)
    assert len(e['AAA']['exercices']) == 3 and e['MC.PA']['devise'] == 'EUR'
    assert (e['AAA']['source'], e['MC.PA']['source']) == ('edgar', 'esef')


def test_un_symbole_des_deux_cotes_reste_a_la_societe_europeenne(tmp_path, monkeypatch):
    # « OAK-PA » est une action de préférence à New York ; « OAK.PA » serait une société de Paris
    preparer(tmp_path, monkeypatch, {'OAK-PA': societe([2025]), 'AAA': societe([2025])}, {'OAK.PA': societe([2024], 'EUR')})
    for ordre in (('us', 'europe'), ('europe', 'us'), ('us', 'us')):
        for partie in ordre:
            h.main(partie)
        assert lus(tmp_path)['OAK.PA']['devise'] == 'EUR'


def test_une_societe_cotee_sous_plusieurs_symboles_est_rangee_sous_chacun(tmp_path, monkeypatch):
    preparer(tmp_path, monkeypatch, {'GOOGL': societe([2025], autres=['GOOG', 'AAA', '../x']), 'AAA': societe([2023])})
    h.main('us')
    e = lus(tmp_path)
    assert e['GOOG'] == e['GOOGL'] and set(e) == {'GOOGL', 'GOOG', 'AAA'}
    assert e['AAA']['exercices'][0][0] == '2023-12-31'  # ses propres comptes l'emportent


def test_rien_n_est_ecrit_quand_l_historique_se_vide(tmp_path, monkeypatch):
    grand = {f'S{i}': societe(range(2010, 2026)) for i in range(100)}
    preparer(tmp_path, monkeypatch, grand)
    h.main('us')
    avant = lus(tmp_path)
    for reduit in (dict(list(grand.items())[:90]), {s: societe(range(2020, 2026)) for s in grand}):
        preparer(tmp_path, monkeypatch, reduit)
        with pytest.raises(SystemExit):
            h.main('us')
        assert lus(tmp_path) == avant


def test_une_ligne_sans_aucun_chiffre_n_est_pas_un_exercice(tmp_path, monkeypatch):
    vide = societe([2024, 2025])
    vide['exercices'][0] = ['2024-12-31'] + [None] * 6
    preparer(tmp_path, monkeypatch, {'AAA': vide, 'BBB': {'nom': 'B', 'exercices': [['2024-12-31'] + [None] * 6]}})
    h.main('us')
    e = lus(tmp_path)
    assert set(e) == {'AAA'} and len(e['AAA']['exercices']) == 1


def frames_de(annees):
    """Une société qui publie `annees`, chiffre d'affaires et flux en hausse d'un million par an ; rien d'autre."""
    def faits(e, unite, periode):
        an = int(periode[2:6])
        if periode.endswith('I') or an not in annees:
            return []
        v = {'Revenues': 100, 'NetIncomeLoss': 10, 'NetCashProvidedByUsedInOperatingActivities': 20, 'PaymentsToAcquirePropertyPlantAndEquipment': 5}.get(e)
        return [] if v is None else [{'cik': 1, 'val': (v + an - 2008) * 1e6, 'end': f'{an}-12-31', 'entityName': 'AAA INC'}]
    return faits


def test_edgar_six_exercices_publies_tous_dans_l_historique(tmp_path, monkeypatch):
    monkeypatch.setattr(us, 'frame', frames_de(range(2008, 2026)))
    monkeypatch.setattr(us, 'lire', lambda url, nom: {'data': [[1, 'AAA Inc', 'AAA', 'NYSE']]})
    monkeypatch.setattr(us, 'RACINE', str(tmp_path))
    monkeypatch.setattr(us, 'AN', 2026)
    monkeypatch.setattr(us, 'ANNEES', list(range(2008, 2027)))
    us.main()
    publie = json.load(open(tmp_path / 'comptes-us.json'))
    tout = json.load(open(communs.chemin_historique(str(tmp_path))))
    i = {c: k for k, c in enumerate(publie['colonnes'])}
    p, t = publie['societes']['AAA']['exercices'], tout['societes']['AAA']['exercices']
    assert [l[0][:4] for l in p] == ['2020', '2021', '2022', '2023', '2024', '2025']
    assert [l[0][:4] for l in t] == [str(a) for a in range(2008, 2026)] and t[-6:] == p
    # les montants de l'exercice, en millions, en fin de ligne ; le flux de trésorerie libre est le flux moins les investissements
    assert publie['colonnes'][-2:] == communs.RESULTATS == ['ca_m', 'fcf_m']
    assert (t[0][i['ca_m']], t[0][i['fcf_m']], t[0][i['net_m']]) == (100.0, 15.0, 10.0)
    assert t[0][i['croissance']] is None and t[1][i['croissance']] == 0.01  # le premier exercice lu n'a pas de précédent


def test_societes_etrangeres_ajoutees_a_l_historique(tmp_path, monkeypatch):
    def serie(v):
        return {'units': {'EUR': [{'form': '20-F', 'start': f'{a}-01-01', 'end': f'{a}-12-31', 'val': v * 1e6 + a} for a in range(2016, 2026)]}}
    faits = {'Revenue': serie(100), 'ProfitLoss': serie(10)}

    def lire(url, nom):
        return {'facts': {'ifrs-full': faits}} if 'companyfacts' in url else {'data': [[1, 'AAA Inc', 'AAA', 'NYSE'], [2, 'BBB NV', 'BBB', 'Nasdaq']]}
    monkeypatch.setattr(etr, 'lire', lire)
    monkeypatch.setattr(etr, 'RACINE', str(tmp_path))
    monkeypatch.delenv('ESSAI', raising=False)
    colonnes = json.load(open(os.path.join(RACINE, 'comptes-us.json')))['colonnes']
    colonnes = colonnes + [c for c in communs.RESULTATS if c not in colonnes]
    us_ = {'AAA': {'nom': 'AAA', 'cik': 1, 'devise': 'USD', 'exercices': [['2025-12-31'] + [None] * (len(colonnes) - 1)]}}
    (tmp_path / 'comptes-us.json').write_text(json.dumps({'colonnes': colonnes, 'societes': us_}), encoding='utf-8')
    with pytest.raises(SystemExit):
        etr.main()  # sans l'historique américain, un historique incomplet serait publié
    communs.ecrire_historique(str(tmp_path), colonnes, us_)
    etr.main()
    tout = json.load(open(communs.chemin_historique(str(tmp_path))))['societes']
    publie = json.load(open(tmp_path / 'comptes-us.json'))['societes']
    assert set(tout) == {'AAA', 'BBB'} and len(tout['BBB']['exercices']) == 10 and publie['BBB']['exercices'] == tout['BBB']['exercices'][-6:]
    l = dict(zip(colonnes, tout['BBB']['exercices'][0]))
    assert l['fin_exercice'] == '2016-12-31' and l['ca_m'] == 100.002 and l['actions_m'] is None
