"""Tests du lecteur des comptes américains (EDGAR), sur de petits extraits réels des sources (tests/donnees/).

    python3 -m pytest tests/test_comptes_us.py

Chaque correspondance ajoutée a son cas, et au moins un cas où le chiffre doit rester vide : un chiffre absent n'est
jamais deviné.
"""
import json, os, sys

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, RACINE)
sys.path.insert(0, os.path.join(RACINE, 'edgar'))
import construire_comptes_us as us  # noqa: E402

DONNEES = os.path.join(ICI, 'donnees')


def charger(nom):
    with open(os.path.join(DONNEES, nom)) as f:
        return json.load(f)


# --- EDGAR : le bilan de la clôture -------------------------------------------------------------------------------

def bilans_de(frames, cik):
    """Comme construire_comptes_us.main : {date: {grandeur: (valeur, étiquette)}}, la première étiquette l'emporte."""
    dates = {}
    for g, etiquettes in us.INSTANT.items():
        for e in reversed(etiquettes):
            for cle, faits in frames.items():
                concept, unite, periode = cle.split('-')
                if concept == e and unite == 'USD' and periode.endswith('I'):
                    for f in faits:
                        if f['cik'] == cik:
                            dates.setdefault(f['end'], {})[g] = (f['val'], e)
    return dates


def test_bilan_balise_a_deux_jours_voisins_est_reuni():
    # YETI, exercice clos le 3/1/2026 : dettes et loyers datés du 3/1, actif courant et capitaux propres du 2/1 ;
    # la dette à long terme (68 301 000 $) est la même aux deux dates : c'est le même bilan.
    b = us.bilan_a_la_cloture(bilans_de(charger('edgar_frames.json')['frames'], 1670592), '2026-01-03')
    assert b['actif_ct'] == (660326000, 'AssetsCurrent')
    assert b['passif_ct'] == (334339000, 'LiabilitiesCurrent')
    assert b['capitaux_propres'] == (650276000, 'StockholdersEquity')
    # les postes de la date de clôture restent prioritaires, groupe par groupe
    assert b['dette_lt'] == (68301000, 'LongTermDebtAndCapitalLeaseObligations')
    assert b['dette_ct'] == (4219000, 'LongTermDebtCurrent')
    assert b['loyers'] == (154989000, 'OperatingLeaseLiability')
    assert 'loyers_lt' not in b  # le groupe des loyers vient tout entier du 3/1


def test_bilan_voisin_d_une_autre_entite_reste_vide():
    # Hillman, exercice 2020 de l'entité reprise clos le 26/12/2020 ; au 31/12/2020, le bilan de la société d'acquisition
    # (trésorerie 1 017 406 $ contre 21 520 000 $) : aucun poste commun de même valeur, rien n'est pris.
    b = us.bilan_a_la_cloture(bilans_de(charger('edgar_frames.json')['frames'], 1822492), '2020-12-26')
    assert 'actif_ct' not in b and 'capitaux_propres' not in b
    assert b['tresorerie'] == (21520000, 'CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents')


def test_bilan_de_la_date_exacte_avec_ses_totaux_inchange():
    dates = {'2024-09-28': {'capitaux_propres': (2139000000, 'StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest'),
                            'tresorerie': (230000000, 'CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents')},
             '2024-09-30': {'actif_ct': (586063000, 'AssetsCurrent'), 'tresorerie': (230000000, 'CashAndCashEquivalentsAtCarryingValue')}}
    assert us.bilan_a_la_cloture(dates, '2024-09-28') == dates['2024-09-28']
    # sans date exacte : la plus proche, comme avant
    assert us.bilan_a_la_cloture(dates, '2024-09-27') == dates['2024-09-28']
    assert us.bilan_a_la_cloture(dates, '2024-08-01') == {}


def comptes_us(tmp_path, monkeypatch):
    donnees = charger('edgar_frames.json')

    def lire(url, nom):
        if 'company_tickers_exchange' in url:
            return {'data': donnees['societes']}
        cle = nom[:-len('.json')]
        return {'data': donnees['frames'].get(cle, [])}
    monkeypatch.setattr(us, 'lire', lire)
    monkeypatch.setattr(us, 'RACINE', str(tmp_path))
    monkeypatch.setattr(us, 'AN', 2026)
    monkeypatch.setattr(us, 'ANNEES', list(range(2019, 2027)))
    monkeypatch.setattr(us, 'ANNEES_LONGUES', list(range(2015, 2027)))
    us.main()
    sortie = json.load(open(tmp_path / 'comptes-us.json'))
    col = sortie['colonnes']
    return {s: {l[0]: dict(zip(col, l)) for l in v['exercices']} for s, v in sortie['societes'].items()}


def test_comptes_us_yeti_bilan_complet(tmp_path, monkeypatch):
    l = comptes_us(tmp_path, monkeypatch)['YETI']['2026-01-03']
    assert l['actif_ct_m'] == 660.326 and l['cp_m'] == 650.276
    assert l['liquidite'] == round(660326000 / 334339000, 4)
    # ROIC : résultat d'exploitation après impôt ÷ (capitaux propres + dettes − trésorerie) ; avant, les capitaux propres
    # non lus comptaient pour zéro et le ROIC sortait à 221 %
    taux = 54894000 / 220281000
    capital = 650276000 + (68301000 + 4219000) - 188342000
    assert l['roic'] == round(213557000 * (1 - taux) / capital, 4)


def test_comptes_us_sans_capitaux_propres_pas_de_roic(tmp_path, monkeypatch):
    c = comptes_us(tmp_path, monkeypatch)
    # Alliance Resource Partners (commandite) publie le capital des associés, pas de StockholdersEquity : ni capitaux
    # propres ni ROIC, plutôt qu'un capital investi deviné
    arlp = c['ARLP']['2025-12-31']
    assert arlp['cp_m'] is None and arlp['roic'] is None and arlp['dette'] is None
    assert arlp['marge'] is not None  # le reste du compte de résultat est lu
    # Hillman 2020 : le bilan voisin d'une autre entité n'est pas pris
    hl = c['HLMN']['2020-12-26']
    assert hl['actif_ct_m'] is None and hl['cp_m'] is None and hl['roic'] is None
