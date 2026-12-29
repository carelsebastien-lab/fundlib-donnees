"""Les repères de marché et les budgets des pays (marches/construire_marches.py)."""
import io
import json
import os
import sys
import zipfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RACINE, 'marches'))
import construire_marches as m  # noqa: E402


def test_le_change_garde_le_dernier_jour_de_chaque_semaine():
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w') as z:
        z.writestr('eurofxref-hist.csv', 'Date,USD,PLN,\n2026-12-28,1.0677,4.443,\n2026-12-24,1.0650,N/A,\n2026-12-23,1.0640,4.4,\n')
    c = m.change(b.getvalue())
    assert c['dates'] == ['2026-12-24', '2026-12-28'] and c['USD'] == [1.065, 1.0677] and c['PLN'] == [None, 4.443]


def test_eurostat_sans_l_annee_en_cours():
    d = {'id': ['freq', 'geo', 'time'], 'size': [1, 2, 3], 'value': {'0': 113.2, '1': 115.7, '2': 116.0, '4': 62.8},
         'dimension': {'geo': {'category': {'index': {'FR': 0, 'DE': 1}}}, 'time': {'category': {'index': {'2024': 0, '2025': 1, '2026': 2}}}}}
    assert m.eurostat(json.dumps(d), 2026) == {'FR': {2024: 113.2, 2025: 115.7}, 'DE': {2025: 62.8}}


def test_ocde_ses_previsions_n_y_sont_pas():
    t = 'REF_AREA,TIME_PERIOD,OBS_VALUE\nUSA,2025,125.8337\nUSA,2026,126.0\nUSA,2024,\n'
    assert m.ocde(t, 2026) == {'USA': {2025: 125.8}}


def test_les_fichiers_publies():
    with open(os.path.join(RACINE, 'marches.json')) as f:
        x = json.load(f)
    assert len(x['hebdo']['dates']) > 1000 and x['hebdo']['dates'] == sorted(set(x['hebdo']['dates']))
    assert all(len(x['hebdo'][c]) == len(x['hebdo']['dates']) for c in ('SP500', 'GLD', 'SLV'))
    assert x['hebdo']['SP500'][x['hebdo']['dates'].index('2008-10-10') if '2008-10-10' in x['hebdo']['dates'] else 0]
    assert all(len(x['mois'][c]) == len(x['mois']['mois']) for c in ('BRENT', 'CUIVRE'))
    with open(os.path.join(RACINE, 'pays.json')) as f:
        p = json.load(f)['pays']
    assert {'FR', 'DE', 'US', 'EA', 'JP', 'GB', 'GR'} <= set(p) and 100 < p['FR']['annees'][-1][1] < 130 and p['FR']['annees'][-1][2] < 0
