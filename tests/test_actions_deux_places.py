"""Le nombre d'actions d'origine des sociétés à deux places (edgar/actions_deux_places.py) : une règle, un essai."""
import csv
import json
import os
import sys

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
sys.path.insert(0, os.path.join(RACINE, 'edgar'))
import actions_deux_places as a  # noqa: E402
import construire_deux_places as deux  # noqa: E402

N, NB = 'AdjustedWeightedAverageShares', 'WeightedAverageShares'
BPA, BPAB = 'DilutedEarningsLossPerShare', 'BasicEarningsLossPerShare'
NET, ORD = 'ProfitLossAttributableToOwnersOfParent', 'ProfitLossAttributableToOrdinaryEquityHoldersOfParentEntity'
MIN = 'ProfitLossAttributableToNoncontrollingInterests'


def faits(rapports, garde=None, cloture='12-31', devise='EUR'):
    """rapports : {année du rapport: {année de l'exercice: {étiquette: valeur}}} ; garde : {année du rapport: nombre en page de garde}."""
    res = {}

    def ajoute(espace, e, unite, f):
        res.setdefault(espace, {}).setdefault(e, {'units': {}})['units'].setdefault(unite, []).append(f)
    for r, exercices in rapports.items():
        commun = {'form': '20-F', 'accn': f'0000000001-{r}', 'filed': f'{r + 1}-03-01'}
        for an, valeurs in exercices.items():
            debut = f'{an}-01-01' if cloture == '12-31' else f'{an - 1}-04-01'
            for e, v in valeurs.items():
                unite = 'shares' if e in a.NOMBRES else f'{devise}/shares' if e in a.PAR_ACTION else devise
                ajoute('ifrs-full', e, unite, {**commun, 'start': debut, 'end': f'{an}-{cloture}', 'val': v})
        if garde and r in garde:
            ajoute('dei', a.GARDE, 'shares', {**commun, 'end': f'{r + 1}-02-01', 'val': garde[r]})
    return {'facts': res}


def an(net, nombre, bpa):
    return {NET: net, N: nombre, BPA: bpa}


def lire(f, fins=('2024-12-31',), spec=(), cik=1, devise='EUR'):
    return a.actions_societe(f, cik, devise, list(fins), spec)


def ligne(regle, exercice='', valeur=''):
    return {'regle': regle, 'exercice': exercice, 'valeur': str(valeur), 'phrase': 'phrase', 'document': 'https://www.sec.gov/x'}


def test_le_benefice_doit_redonner_le_benefice_par_action():
    assert lire(faits({2024: {2024: an(500e6, 100e6, 5.0)}}, {2024: 101e6}))[0] == [100.0]
    # à 0,5 % près, pas plus
    assert lire(faits({2024: {2024: an(503e6, 100e6, 5.0)}}, {2024: 101e6}))[0] == [None]
    # un bénéfice par certificat (5 actions) : il ne redonne rien avec le nombre d'actions d'origine
    assert lire(faits({2024: {2024: an(500e6, 100e6, 25.0)}}, {2024: 101e6}))[0] == [None]


def test_des_certificats_comptes_pour_des_actions_sont_refuses():
    # le nombre et le bénéfice par action sont tous deux par certificat : le calcul tombe juste, la page de garde dément
    f = faits({2024: {2024: an(500e6, 20e6, 25.0)}}, {2024: 101e6})
    assert lire(f)[0] == [None] and 'page de garde' in lire(f)[1][0]['raison']
    # sans page de garde, rien n'est écrit, sauf après lecture du rapport
    f = faits({2024: {2024: an(500e6, 100e6, 5.0)}})
    assert lire(f)[0] == [None]
    assert lire(f, spec=[ligne('origine')])[0] == [100.0]


def test_dilue_d_abord_de_base_sinon():
    x = {NET: 500e6, N: 110e6, NB: 100e6, BPA: 4.55, BPAB: 5.0}
    assert lire(faits({2024: {2024: x}}, {2024: 100e6}))[0] == [110.0]
    assert lire(faits({2024: {2024: {**x, BPA: 4.0}}}, {2024: 100e6}))[0] == [100.0]


def test_dividendes_de_preference_et_parts_echangeables():
    # le montant des seules actions ordinaires, publié dans le même rapport, explique l'écart
    x = {NET: 500e6, ORD: 450e6, N: 100e6, BPA: 4.5}
    v, d, _ = lire(faits({2024: {2024: x}}, {2024: 100e6}))
    assert v == [100.0] and d[0]['preuve'] == 'expliqué'
    # sans ce montant, la case reste vide
    assert lire(faits({2024: {2024: {NET: 500e6, N: 100e6, BPA: 4.5}}}, {2024: 100e6}))[0] == [None]
    # un montant plus grand que la part du groupe (parts échangeables remises au numérateur) : c'est le nombre de base, avec la part du groupe
    x = {MIN: 260e6, ORD: 500e6, ORD + 'IncludingDilutiveEffects': 760e6, N: 152e6, NB: 100e6, BPA: 5.0, BPAB: 5.0}
    assert lire(faits({2024: {2024: x}}, {2024: 100e6}))[0] == [100.0]


def test_des_classes_additionnees_a_la_main():
    """Aucune valeur sans classe dans l'archive : le relevé du rapport, qui doit lui aussi redonner le bénéfice par action."""
    f = faits({2024: {2024: {NET: 500e6}}})
    assert lire(f, spec=[ligne('releve', '2024-12-31', '500|100|5.00')])[0] == [100.0]
    assert lire(f, spec=[ligne('releve', '2024-12-31', '500|100|4.00')])[0] == [None]
    assert lire(f, spec=[ligne('vide')])[0] == [None]


@pytest.mark.parametrize('ecrit', [100e6, 100e3, 100.0, 100e12])
def test_milliers_millions_unites(ecrit):
    assert lire(faits({2024: {2024: an(500e6, ecrit, 5.0)}}, {2024: 100e6}))[0] == [100.0]


def test_une_division_prouvee_met_la_serie_a_la_meme_echelle():
    # 2022 et 2023 publiés avant la division ; le rapport 2024 redonne 2023 avec cinq fois plus d'actions et un bénéfice par action divisé par cinq
    f = faits({2023: {2022: an(400e6, 100e6, 4.0), 2023: an(500e6, 100e6, 5.0)}, 2024: {2023: an(500e6, 500e6, 1.0), 2024: an(600e6, 500e6, 1.2)}},
              {2023: 100e6, 2024: 500e6})
    v, _, divisions = lire(f, ['2022-12-31', '2023-12-31', '2024-12-31'])
    assert v == [500.0, 500.0, 500.0] and divisions == [('2025-03-01', 5.0)]


def test_sans_preuve_la_serie_commence_apres_le_saut():
    fins = ['2022-12-31', '2023-12-31', '2024-12-31']
    # le nombre d'actions republié change, le bénéfice par action non : rien ne le prouve
    f = faits({2023: {2022: an(400e6, 100e6, 4.0), 2023: an(500e6, 100e6, 5.0)}, 2024: {2023: an(500e6, 500e6, 5.0), 2024: an(600e6, 500e6, 1.2)}},
              {2024: 500e6})
    assert lire(f, fins)[0] == [None, None, 500.0]
    # aucune année commune et un saut : de même ; une ligne « division » (phrase du rapport) le prouve
    f = faits({2022: {2022: an(400e6, 100e6, 4.0)}, 2024: {2023: an(500e6, 500e6, 1.0), 2024: an(600e6, 500e6, 1.2)}}, {2024: 500e6})
    assert lire(f, fins)[0] == [None, 500.0, 500.0]
    assert lire(f, fins, [ligne('division', '2023-06-01', 5)])[0] == [500.0, 500.0, 500.0]
    # aucune année commune mais aucun saut : la série continue
    f = faits({2022: {2022: an(400e6, 100e6, 4.0)}, 2024: {2023: an(500e6, 101e6, 4.9505), 2024: an(600e6, 101e6, 5.9406)}}, {2024: 101e6})
    assert lire(f, fins)[0] == [100.0, 101.0, 101.0]


def test_exercice_clos_le_31_mars():
    f = faits({2025: {2025: an(500e6, 100e6, 5.0)}}, {2025: 100e6}, cloture='03-31', devise='JPY')
    assert lire(f, ['2025-03-31'], devise='JPY')[0] == [100.0]
    assert lire(f, ['2025-12-31'], devise='JPY')[0] == [None]


def test_seules_les_colonnes_d_actions_changent_et_un_fichier_qui_les_perd_n_est_pas_ecrit(tmp_path, monkeypatch):
    col = ['fin_exercice', 'net_m', 'actions_m']
    os.makedirs(tmp_path / 'edgar')
    (tmp_path / 'edgar' / 'deux-places.tsv').write_text('symbole\tcik\tnew_york\tnom\tnom_sec\nSAP.DE\t1\tSAP\tSAP SE\tSAP SE\n', encoding='utf-8')
    us = {'prepare_le': '2026-12-30', 'colonnes': col, 'societes': {'SAP': {'cik': 1, 'devise': 'EUR', 'exercices': [['2024-12-31', 500.0, None]]}}}
    (tmp_path / 'comptes-us.json').write_text(json.dumps(us), encoding='utf-8')
    bons = faits({2024: {2024: an(500e6, 100e6, 5.0)}}, {2024: 100e6})
    monkeypatch.setattr(deux, 'RACINE', str(tmp_path))
    monkeypatch.setattr(deux, 'archive_des_faits', lambda: lambda cik: bons)
    deux.main()
    ecrit = (tmp_path / 'comptes-deux-places.json').read_text(encoding='utf-8')
    assert json.loads(ecrit)['societes']['SAP.DE']['exercices'] == [['2024-12-31', 500.0, 100.0]]
    assert json.loads((tmp_path / 'comptes-us.json').read_text(encoding='utf-8')) == us  # sous le symbole de New York, toujours vide
    monkeypatch.setattr(deux, 'archive_des_faits', lambda: lambda cik: {})
    with pytest.raises(SystemExit):
        deux.main()
    assert (tmp_path / 'comptes-deux-places.json').read_text(encoding='utf-8') == ecrit


def test_les_lignes_livrees():
    spec = a.lire_specifications(os.path.join(RACINE, 'edgar', 'deux-places-actions.tsv'))
    with open(os.path.join(RACINE, 'edgar', 'deux-places.tsv'), encoding='utf-8', newline='') as f:
        symboles = {l['symbole'] for l in csv.DictReader(f, delimiter='\t')}
    assert set(spec) <= symboles
    for s, lignes in spec.items():
        for l in lignes:
            if l['regle'] == 'releve':
                montant, nombre, par = (float(x) for x in l['valeur'].split('|'))
                assert a.prouve(montant, nombre, par) == 1, (s, l['exercice'])


def test_une_ligne_sans_phrase_est_refusee(tmp_path):
    chemin = tmp_path / 's.tsv'
    chemin.write_text('symbole\tregle\texercice\tvaleur\tphrase\tdocument\nSAP.DE\torigine\t\t\t\thttps://www.sec.gov/x\n', encoding='utf-8')
    with pytest.raises(SystemExit):
        a.lire_specifications(str(chemin))
