"""Le passé des cours américains : le bon titre, les divisions prouvées, la grille des semaines (edgar/historique_cours.py)."""
import os
import sys
import zipfile
from datetime import date, timedelta
from math import log

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [RACINE, os.path.join(RACINE, 'edgar')]
import historique_cours as h  # noqa: E402


def n(iso):
    return (date.fromisoformat(iso) - h.ORIGINE).days


def jours_ouvres(debut, combien):
    d, res = date.fromisoformat(debut), []
    while len(res) < combien:
        if d.weekday() < 5:
            res.append((d - h.ORIGINE).days)
        d += timedelta(days=1)
    return res


def calme(debut, combien, prix):
    """Un cours qui bouge d'un demi pour cent par jour, autour d'un prix."""
    return [(j, prix * (1 + 0.005 * (i % 2))) for i, j in enumerate(jours_ouvres(debut, combien))]


def rapport(depot, *moyens):
    return {'depot': depot, 'faits': {('WeightedAverageNumberOfDilutedSharesOutstanding', d, f): v for d, f, v in moyens}}


def test_les_jours_de_fermeture_de_new_york():
    assert [d.isoformat() for d in sorted(h.jours_fermes(2026))] == ['2026-01-01', '2026-01-19', '2026-02-16', '2026-04-03', '2026-05-25', '2026-06-19', '2026-07-03',
                                                                     '2026-09-07', '2026-11-26', '2026-12-25']
    assert h.seance_avant(date(2012, 10, 31)) == date(2012, 10, 26)  # la tempête Sandy


def test_un_prix_d_attente_n_est_pas_un_cours(tmp_path):
    lignes = ['SETTLEMENT DATE|CUSIP|SYMBOL|QUANTITY (FAILS)|DESCRIPTION|PRICE', '20151002|02079K305|GOOGLZZZZ|5|ALPHABET INC|0.01', '20151005|02079K305|GOOGL|5|ALPHABET INC|656.99',
              '20151006|02079K305|GOOGL|5|ALPHABET INC|.', '20151006|Y1|AVGO|5|CNS INELIGIBLE SECURITY|1.00', 'Trailer record count 4']
    with zipfile.ZipFile(tmp_path / 'a.zip', 'w') as z:
        z.writestr('a.txt', '\n'.join(lignes))
    t = h.lire([str(tmp_path / 'a.zip')])
    assert list(t) == ['02079K305']
    assert [(h.jour(j).isoformat(), round(c, 2)) for j, c in zip(t['02079K305'].jours, t['02079K305'].cours)] == [('2015-10-02', 656.99)]  # la clôture de la veille


def test_une_division_prouvee_par_les_rapports_remet_tout_le_passe_a_l_echelle():
    s = calme('2014-05-01', 28, 645) + calme('2014-06-10', 30, 92.5)
    r = [rapport('2014-04-24', ('2013-01-01', '2013-03-31', 100)), rapport('2014-07-23', ('2013-01-01', '2013-03-31', 700)), rapport('2014-10-20', ('2013-01-01', '2013-03-31', 700))]
    ajustee, divisions, arret = h.ajuster(s, r)
    assert arret is None and len(ajustee) == len(s)
    assert [(h.jour(j).isoformat(), k, p) for j, k, p in divisions] == [('2014-06-10', 7.0, 'rapports')]
    assert abs(ajustee[0][1] - 645 / 7) < 0.01 and ajustee[-1] == s[-1]


def test_un_krach_que_les_rapports_dementent_reste():
    s = calme('2022-01-03', 40, 540) + calme('2022-03-01', 40, 366)
    r = [rapport(d, ('2021-01-01', '2021-03-31', 455)) for d in ('2021-10-21', '2022-01-27', '2022-04-21')]
    ajustee, divisions, arret = h.ajuster(s, r)
    assert (len(ajustee), divisions, arret) == (80, [], None)


def test_sans_rapport_un_saut_tout_rond_est_une_division_un_doute_arrete_la_serie_le_reste_est_vrai():
    deux = calme('2008-01-02', 40, 60) + calme('2008-03-03', 40, 30.1)
    assert [(k, p) for _, k, p in h.ajuster(deux, [])[1]] == [(2, 'rapport rond')]
    ajustee, _, arret = h.ajuster(calme('2008-01-02', 40, 60) + calme('2008-03-03', 40, 41.6), [])  # ni 3 pour 2, ni loin de l'être
    assert len(ajustee) == 40 and 'rien n’explique' in arret
    assert h.ajuster(calme('2008-09-02', 40, 60) + calme('2008-11-03', 40, 46), [])[2] is None
    assert h.ajuster(calme('2008-09-02', 40, 9) + calme('2008-11-03', 40, 4.5), []) [1] == []  # une action ne se divise pas pour valoir quatre dollars


def test_un_regroupement_change_le_numero_du_titre():
    s = calme('2011-03-14', 40, 4.5) + calme('2011-05-09', 40, 44)
    assert [round(k, 3) for _, k, _ in h.ajuster(s, [], [n('2011-05-09')])[1]] == [0.1]
    assert 'rien n’explique' in h.ajuster(s, [])[2]


def test_une_division_prouvee_que_le_cours_ne_montre_pas_arrete_la_serie():
    s = calme('2014-01-02', 200, 50)
    r = [rapport('2014-04-24', ('2013-01-01', '2013-03-31', 100)), rapport('2014-07-23', ('2013-01-01', '2013-03-31', 300)), rapport('2014-10-20', ('2013-01-01', '2013-03-31', 300))]
    ajustee, _, arret = h.ajuster(s, r)
    assert 'introuvable' in arret and h.jour(ajustee[0][0]) >= date(2014, 7, 23)


def titre(points, *noms):
    from array import array
    return h.titre(array('H', [j for j, _ in points]), array('f', [c for _, c in points]), [(points[0][0], s, nom) for s, nom in noms])


def test_la_chaine_des_titres_suit_un_changement_de_numero_jamais_un_symbole_repris():
    ancien, neuf, autre = calme('2015-08-03', 40, 650), calme('2015-09-28', 40, 655), calme('2010-01-04', 40, 12)
    T = {'NEUF': titre(neuf, ('GOOGL', 'ALPHABET INC')), 'VIEUX': titre(ancien, ('GOOGL', 'GOOGLE INC')), 'AUTRE': titre(autre, ('GOOGL', 'GOGOL TRAVEL'))}
    fins = {}
    for c, t in T.items():
        fins.setdefault(t.jours[-1], []).append(c)
    assert [c for c, _, _ in h.chaine('GOOGL', ['Alphabet Inc.'], T, h.par_symbole(T), fins)] == ['NEUF', 'VIEUX']
    # Priceline, Booking : le symbole et le numéro changent le même jour ; l'ancien nom déclaré les relie, au même prix
    P = {'BK': titre(calme('2018-02-26', 40, 1900), ('BKNG', 'BOOKING HLDGS INC')), 'PC': titre(calme('2018-01-01', 40, 1890), ('PCLN', 'PRICELINE GROUP INC'))}
    fins = {}
    for c, t in P.items():
        fins.setdefault(t.jours[-1], []).append(c)
    assert len(h.chaine('BKNG', ['Booking Holdings Inc.', 'Priceline Group Inc.'], P, h.par_symbole(P), fins)) == 2
    assert len(h.chaine('BKNG', ['Booking Holdings Inc.'], P, h.par_symbole(P), fins)) == 1


def test_la_grille_rend_chaque_cours_a_sa_date():
    g = h.Grille(date(2026, 11, 27))
    assert g.vendredi(g.taille - 1) == date(2026, 11, 27) and g.vendredi(g.rares) == g.hebdo and g.vendredi(g.rares) - g.vendredi(g.rares - 1) == timedelta(days=28)
    s = calme('2007-04-05', 5200, 100)
    s = [x for x in s if h.jour(x[0]) <= date(2026, 11, 27)]
    x = g.ecrire(s)
    lu = g.lire(x)
    parjour = dict(s)
    assert all(abs(log(c / parjour[(d - h.ORIGINE).days])) < 0.001 for d, c in lu)
    assert lu[-1][0] == date(2026, 11, 27) and [b[0] > a[0] for a, b in zip(lu, lu[1:])].count(False) == 0
    recents = [d for d, _ in lu if d >= g.hebdo]
    assert len(recents) == 521 and {(b - a).days for a, b in zip(recents, recents[1:])} == {7}
    jeudi = g.ecrire([(n('2026-11-19'), 10.0), (n('2026-11-27'), 11.0)])
    assert g.lire(jeudi) == [(date(2026, 11, 19), 10.0), (date(2026, 11, 27), 11.0)]
