import os, sys
from datetime import date

sys.path[:0] = [os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), x) for x in ('', 'esef')]
import comptes_allemagne as A  # noqa: E402
import construire_comptes_europe as E  # noqa: E402

COLONNES = ['fin_exercice'] + [c for c, _, _ in E.CODES] + [E.COUVERTURE[0]] + [c for c, _, _ in E.HISTORIQUE] + E.MONTANTS + E.METHODES + E.RESULTATS


def rapport(an, ca):
    p = f'{an}-01-01T00:00:00/{an + 1}-01-01T00:00:00'
    return E.faits_du_resume([['ifrs-full:Revenue', p, 'iso4217:EUR', str(ca)], ['ifrs-full:ProfitLoss', p, 'iso4217:EUR', str(ca // 10)]])


def test_construire_et_exercice_depasse():
    lignes = [{'symbole': s, 'lei': s, 'fin': f'{an}-12-31', 'adresse': f'{s}{an}'} for s, an in (('NEUF.DE', 2025), ('VIEUX.DE', 2023))]
    faits = {'NEUF.DE2025': rapport(2025, 1000000), 'VIEUX.DE2023': rapport(2023, 1000000)}
    sortie, manques = A.construire(lignes, {'NEUF.DE': 'Neuf', 'VIEUX.DE': 'Vieux'}, COLONNES, faits.get)
    assert list(sortie) == ['NEUF.DE'] and sortie['NEUF.DE']['source'] == 'site' and sortie['NEUF.DE']['rapport'] == 'NEUF.DE2025'
    assert manques['VIEUX.DE']['raison'] == 'dernier_exercice_non_trouve'


def test_le_robot_garde_les_societes_lues_sur_leur_site():
    ligne = ['2025-12-31'] + [None] * (len(COLONNES) - 1)
    publie = {'A.DE': {'nom': 'A', 'source': 'site', 'exercices': [ligne]}, 'B.PA': {'nom': 'B', 'exercices': [ligne]},
              'C.DE': {'nom': 'C', 'source': 'site', 'exercices': [['2021-12-31'] + ligne[1:]]}}
    sortie, manques = {}, {s: {'nom': s, 'raison': 'non_relie'} for s in ('A.DE', 'C.DE', 'D.DE')}
    E.garder_les_sites(sortie, manques, publie, COLONNES, COLONNES, {'D.DE': 'site_refuse'}, date(2026, 12, 29))
    assert list(sortie) == ['A.DE'] and manques['A.DE']['raison'] == 'incomplet'
    assert manques['C.DE']['raison'] == 'non_relie' and manques['D.DE']['raison'] == 'site_refuse'
