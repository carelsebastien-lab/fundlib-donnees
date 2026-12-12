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


def test_bilan_balise_a_deux_jours_voisins_est_reuni(capsys):
    # YETI, exercice clos le 3/1/2026 : dettes et loyers datés du 3/1, actif courant et capitaux propres du 2/1 ;
    # la dette à long terme (68 301 000 $, pas un compte rond, plus de 1 % de l'actif courant) est la même aux deux dates
    b = us.bilan_a_la_cloture(bilans_de(charger('edgar_frames.json')['frames'], 1670592), '2026-01-03', cik=1670592)
    assert b['actif_ct'] == (660326000, 'AssetsCurrent')
    assert b['passif_ct'] == (334339000, 'LiabilitiesCurrent')
    assert b['capitaux_propres'] == (650276000, 'StockholdersEquity')
    # les postes de la date de clôture restent prioritaires, groupe par groupe
    assert b['dette_lt'] == (68301000, 'LongTermDebtAndCapitalLeaseObligations')
    assert b['dette_ct'] == (4219000, 'LongTermDebtCurrent')
    assert b['loyers'] == (154989000, 'OperatingLeaseLiability')
    assert 'loyers_lt' not in b  # le groupe des loyers vient tout entier du 3/1
    # chaque fusion est écrite dans le journal du robot : CIK, clôture, date voisine, preuve
    journal = capsys.readouterr().out
    assert 'bilan réuni' in journal and '1670592' in journal and '2026-01-02' in journal and '68301000' in journal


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


# Cas construits (valeurs inventées, sauf le premier, tiré de Magnera : entité reprise au 28/9/2024, Glatfelter au 30/9/2024)

def test_deux_bilans_differents_avec_la_meme_tresorerie_ronde_ne_sont_pas_reunis():
    # sans total au 28/9, la seule trésorerie égale (230 000 000, un compte rond) ne prouve pas que c'est le même bilan
    dates = {'2024-09-28': {'tresorerie': (230000000, 'CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents'),
                            'loyers_ct': (11000000, 'OperatingLeaseLiabilityCurrent')},
             '2024-09-30': {'actif_ct': (586063000, 'AssetsCurrent'), 'capitaux_propres': (206700000, 'StockholdersEquity'),
                            'tresorerie': (230000000, 'CashAndCashEquivalentsAtCarryingValue')}}
    assert us.bilan_a_la_cloture(dates, '2024-09-28') == dates['2024-09-28']


def test_preuve_trop_petite_pas_de_fusion():
    # une valeur égale mais négligeable (moins de 1 % de l'actif courant repris) ne prouve rien
    dates = {'2025-12-28': {'credit_bail': (1234567, 'FinanceLeaseLiability')},
             '2025-12-31': {'actif_ct': (900000000, 'AssetsCurrent'), 'credit_bail': (1234567, 'FinanceLeaseLiability')}}
    assert 'actif_ct' not in us.bilan_a_la_cloture(dates, '2025-12-28')


def test_deux_postes_egaux_suffisent_meme_ronds():
    dates = {'2025-12-28': {'dette_totale': (5000000, 'LongTermDebt'), 'loyers': (3000000, 'OperatingLeaseLiability')},
             '2025-12-31': {'actif_ct': (900000000, 'AssetsCurrent'), 'dette_totale': (5000000, 'LongTermDebt'),
                            'loyers': (3000000, 'OperatingLeaseLiability')}}
    assert us.bilan_a_la_cloture(dates, '2025-12-28')['actif_ct'] == (900000000, 'AssetsCurrent')


def test_une_seule_date_voisine():
    # la première date voisine qui prouve le même bilan est reprise (ici deux postes égaux) ; une deuxième ne l'est jamais
    dates = {'2025-12-28': {'dette_totale': (7654321, 'LongTermDebt'), 'loyers': (2345678, 'OperatingLeaseLiability')},
             '2025-12-30': {'credit_bail': (111111, 'FinanceLeaseLiability'), 'dette_totale': (7654321, 'LongTermDebt'),
                            'loyers': (2345678, 'OperatingLeaseLiability')},
             '2026-01-02': {'actif_ct': (90000000, 'AssetsCurrent'), 'dette_totale': (7654321, 'LongTermDebt'),
                            'loyers': (2345678, 'OperatingLeaseLiability')}}
    b = us.bilan_a_la_cloture(dates, '2025-12-28')
    assert 'credit_bail' in b and 'actif_ct' not in b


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


# Relecture N-3 : deux postes égaux ne prouvent rien s'ils sont du même groupe (un seul montant sous deux étiquettes) ou
# de même valeur (cas construits).

def test_deux_etiquettes_d_un_meme_montant_ne_prouvent_rien():
    # une obligation de 500 000 000 portée en dette à long terme et en dette totale aux deux dates ; à la date voisine,
    # les capitaux propres d'une autre entité (5 000 010, une société d'acquisition)
    dates = {'2024-09-28': {'dette_lt': (500000000, 'LongTermDebtNoncurrent'), 'dette_totale': (500000000, 'LongTermDebt')},
             '2024-09-30': {'capitaux_propres': (5000010, 'StockholdersEquity'), 'actif_ct': (1123244, 'AssetsCurrent'),
                            'dette_lt': (500000000, 'LongTermDebtNoncurrent'), 'dette_totale': (500000000, 'LongTermDebt')}}
    assert 'capitaux_propres' not in us.bilan_a_la_cloture(dates, '2024-09-28')


def test_tresorerie_et_tresorerie_avec_placements_ne_prouvent_rien():
    # le cas Magnera, avec en plus la trésorerie et placements égale à la trésorerie (230 000 000) aux deux dates
    dates = {'2024-09-28': {'tresorerie': (230000000, 'CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents'),
                            'treso_et_placements': (230000000, 'CashCashEquivalentsAndShortTermInvestments')},
             '2024-09-30': {'actif_ct': (586063000, 'AssetsCurrent'), 'tresorerie': (230000000, 'CashAndCashEquivalentsAtCarryingValue'),
                            'treso_et_placements': (230000000, 'CashCashEquivalentsAndShortTermInvestments')}}
    assert 'actif_ct' not in us.bilan_a_la_cloture(dates, '2024-09-28')


def test_deux_postes_de_meme_valeur_ne_prouvent_rien():
    dates = {'2025-12-28': {'dette_totale': (5000000, 'LongTermDebt'), 'loyers': (5000000, 'OperatingLeaseLiability')},
             '2025-12-31': {'actif_ct': (900000000, 'AssetsCurrent'), 'dette_totale': (5000000, 'LongTermDebt'),
                            'loyers': (5000000, 'OperatingLeaseLiability')}}
    assert 'actif_ct' not in us.bilan_a_la_cloture(dates, '2025-12-28')


def test_deux_postes_d_un_meme_groupe_ne_prouvent_rien():
    # dette à long terme et sa part à court terme, égales aux deux dates : un seul groupe (la dette), donc une seule preuve
    dates = {'2024-09-28': {'dette_lt': (400000000, 'LongTermDebtNoncurrent'), 'dette_ct': (100000000, 'LongTermDebtCurrent')},
             '2024-09-30': {'capitaux_propres': (5000010, 'StockholdersEquity'), 'actif_ct': (1123244, 'AssetsCurrent'),
                            'dette_lt': (400000000, 'LongTermDebtNoncurrent'), 'dette_ct': (100000000, 'LongTermDebtCurrent')}}
    assert 'capitaux_propres' not in us.bilan_a_la_cloture(dates, '2024-09-28')
