"""Le niveau de chaque jour du Portefeuille Fundlib (indice/niveau_quotidien.py) : cours inventés."""
import json, os, sys
from datetime import date, datetime, timezone

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(RACINE, 'indice'), os.path.join(RACINE, 'outils')]
import niveau_quotidien as nq  # noqa: E402
import portefeuille_fundlib as pf  # noqa: E402
import verifier_donnees as v  # noqa: E402

FERMES = {'US': ['2026-12-25'], 'L': ['2026-12-25', '2026-12-28'], 'MI': ['2026-12-24', '2026-12-25']}


def publie(**autres):
    """Trois sociétés, trois bourses, 100 au lancement (vendredi 11/12/2026) : 50 € à New York, 30 € à Londres, 20 € à Milan."""
    composition = [{'symbole': s, 'nom': s, 'poids': p, 'parts': n} for s, p, n in (('AAA', 0.5, 0.5), ('BBB.L', 0.3, 0.3), ('CCC.MI', 0.2, 0.2))]
    return {'lancement': '2026-12-11', 'revisions': [{'date': '2026-12-11', 'niveau': 100.0, 'composition': composition}], **autres}


def cours(*lignes):
    return nq.lire_cours('symbole;per;cap_md_eur;cours_eur;date_cours\n' + '\n'.join(lignes) + '\n')


LUNDI = cours('AAA;;;102;2026-12-14', 'BBB.L;;;100;2026-12-14', 'CCC.MI;;;105;2026-12-14')


def test_un_niveau_par_jour_somme_des_parts_par_les_cours():
    p = publie()
    assert nq.ajouter(p, date(2026, 12, 14), LUNDI, FERMES) == 'ajouté'
    # le jour du lancement est écrit tout seul : 100 ; puis 0,5 × 102 + 0,3 × 100 + 0,2 × 105 = 102
    assert p['niveaux'] == [['2026-12-11', 100.0], ['2026-12-14', 102.0]]
    # aucun cours dans le fichier publié, seulement des niveaux
    assert set(p) == {'lancement', 'revisions', 'niveaux'}


def test_un_cours_manquant_ou_trop_vieux_refuse_le_niveau():
    p = publie()
    with pytest.raises(nq.Refus, match='CCC.MI'):
        nq.ajouter(p, date(2026, 12, 14), cours('AAA;;;102;2026-12-14', 'BBB.L;;;100;2026-12-14'), FERMES)
    # Milan a coté le lundi : son cours du vendredi ne sert pas pour le lundi
    with pytest.raises(nq.Refus, match='CCC.MI.*2026-12-11'):
        nq.ajouter(p, date(2026, 12, 14), cours('AAA;;;102;2026-12-14', 'BBB.L;;;100;2026-12-14', 'CCC.MI;;;105;2026-12-11'), FERMES)
    # un cours sans date ne se vérifie pas
    with pytest.raises(nq.Refus, match='AAA'):
        nq.ajouter(p, date(2026, 12, 14), cours('AAA;;;102;', 'BBB.L;;;100;2026-12-14', 'CCC.MI;;;105;2026-12-14'), FERMES)
    assert 'niveaux' not in p


def test_une_bourse_fermee_compte_pour_sa_derniere_cloture():
    p = publie()
    # le 24/12, Milan est fermée : son cours du 23 sert ; New York et Londres ont coté
    c = cours('AAA;;;102;2026-12-24', 'BBB.L;;;100;2026-12-24', 'CCC.MI;;;105;2026-12-23')
    nq.ajouter(p, date(2026, 12, 24), c, FERMES)
    assert p['niveaux'][-1] == ['2026-12-24', 102.0]
    # le 28/12, Londres est fermée : son cours du jeudi 24 (le 25 est férié, puis le week-end)
    c = cours('AAA;;;104;2026-12-28', 'BBB.L;;;100;2026-12-24', 'CCC.MI;;;105;2026-12-28')
    nq.ajouter(p, date(2026, 12, 28), c, FERMES)
    assert p['niveaux'][-1] == ['2026-12-28', 103.0]


def test_pas_de_niveau_le_week_end_ni_un_jour_ou_tout_est_ferme():
    for jour in (date(2026, 12, 12), date(2026, 12, 25)):
        p = publie()
        assert nq.ajouter(p, jour, LUNDI, FERMES) == 'pas de séance'
        assert 'niveaux' not in p
    with pytest.raises(nq.Refus, match='lancement'):
        nq.ajouter(publie(), date(2026, 12, 10), LUNDI, FERMES)


def test_un_cours_d_apres_ne_sert_pas_pour_un_jour_passe():
    # un seul fichier de clôtures remplit plusieurs jours : chaque jour prend la dernière clôture connue ce jour-là
    c = cours('AAA;;;102;2026-12-14', 'BBB.L;;;100;2026-12-14', 'CCC.MI;;;105;2026-12-14', 'AAA;;;110;2026-12-15', 'BBB.L;;;100;2026-12-15', 'CCC.MI;;;105;2026-12-15')
    p = publie()
    nq.ajouter(p, date(2026, 12, 15), c, FERMES)
    nq.ajouter(p, date(2026, 12, 14), c, FERMES)
    assert p['niveaux'] == [['2026-12-11', 100.0], ['2026-12-14', 102.0], ['2026-12-15', 106.0]]


def test_un_niveau_publie_ne_change_pas_sauf_correction_dite():
    p = publie()
    nq.ajouter(p, date(2026, 12, 14), LUNDI, FERMES)
    autre = cours('AAA;;;104;2026-12-14', 'BBB.L;;;100;2026-12-14', 'CCC.MI;;;105;2026-12-14')
    assert nq.ajouter(p, date(2026, 12, 14), autre, FERMES) == 'déjà publié'
    assert p['niveaux'][-1] == ['2026-12-14', 102.0]
    assert nq.ajouter(p, date(2026, 12, 14), autre, FERMES, corriger='cours de New York relu', le=date(2026, 12, 16)) == 'corrigé'
    assert p['niveaux'][-1] == ['2026-12-14', 103.0]
    assert p['corrections'] == [{'date': '2026-12-14', 'avant': 102.0, 'apres': 103.0, 'raison': 'cours de New York relu', 'corrige_le': '2026-12-16'}]
    # une correction qui ne change rien n'écrit rien
    assert nq.ajouter(p, date(2026, 12, 14), autre, FERMES, corriger='encore', le=date(2026, 12, 17)) == 'déjà publié'
    assert len(p['corrections']) == 1


def test_le_jour_d_une_revision_le_niveau_est_celui_de_la_revision():
    p = publie()
    p['revisions'].append({'date': '2026-12-15', 'niveau': 107.5, 'composition': [{'symbole': 'AAA', 'nom': 'AAA', 'poids': 1, 'parts': 1.075}]})
    c = cours('AAA;;;101;2026-12-15', 'AAA;;;110;2026-12-16')
    nq.ajouter(p, date(2026, 12, 15), c, FERMES)
    nq.ajouter(p, date(2026, 12, 16), c, FERMES)
    assert p['niveaux'][-2:] == [['2026-12-15', 107.5], ['2026-12-16', 118.25]]
    # une correction ne sépare pas non plus le niveau du jour et celui de la révision
    assert nq.ajouter(p, date(2026, 12, 15), c, FERMES, corriger='essai', le=date(2026, 12, 17)) == 'déjà publié'
    p['revisions'][-1]['composition'][0]['parts'] = None
    with pytest.raises(nq.Refus, match='parts'):
        nq.ajouter(p, date(2026, 12, 17), cours('AAA;;;110;2026-12-17'), FERMES)


def test_un_cours_invraisemblable_refuse_le_niveau_sans_ecrire_le_cours():
    # Londres en pence au lieu de livres (100 fois trop), ou une division par deux d'une société
    for brut in ('10000', '50'):
        c = cours('AAA;;;102;2026-12-14', f'BBB.L;;;{brut};2026-12-14', 'CCC.MI;;;105;2026-12-14')
        with pytest.raises(nq.Refus, match='BBB.L') as e:
            nq.ajouter(publie(), date(2026, 12, 14), c, FERMES)
        assert brut not in str(e.value)  # le journal du robot est public : jamais un cours dedans
    p = publie()
    nq.ajouter(p, date(2026, 12, 14), c, FERMES, accepter=['BBB.L'])
    assert p['niveaux'][-1] == ['2026-12-14', 87.0]


def test_lecture_feuille_google_virgules_dates_francaises_et_heure():
    c = nq.lire_cours('"symbole","per","cap_md_eur","cours_eur","date_cours"\n"AAA","12,5","3","1 234,56","14/12/2026 22:00:00"\n"BBB.L","","","100.5","2026-12-14T16:35"\n"CCC.MI","","","#N/A","14/12/2026"\n')
    assert c == {'AAA': {'2026-12-14': 1234.56}, 'BBB.L': {'2026-12-14': 100.5}}
    with pytest.raises(nq.Refus, match='cours_eur'):
        nq.lire_cours('symbole,cours,date\nAAA,1,2026-12-14\n')
    with pytest.raises(nq.Refus):
        nq.lire_cours('<html>Se connecter</html>')


def test_le_jour_de_la_seance_suit_l_heure_de_new_york():
    utc = lambda *a: datetime(*a, tzinfo=timezone.utc)
    assert nq.derniere_cloture(utc(2026, 12, 14, 22, 17)) == date(2026, 12, 14)  # 17 h 17 à New York : close
    assert nq.derniere_cloture(utc(2026, 12, 14, 20, 30)) == date(2026, 12, 11)  # 15 h 30 : pas encore ; un lundi, c'est vendredi
    assert nq.derniere_cloture(utc(2026, 12, 15, 0, 40)) == date(2026, 12, 14)  # le robot parti en retard, après minuit UTC
    assert nq.derniere_cloture(utc(2027, 7, 6, 20, 30)) == date(2027, 7, 6)  # l'été : 16 h 30 à New York


def test_revision_reprend_le_niveau_deja_publie_du_jour():
    p = publie(niveaux=[['2026-12-11', 100.0], ['2027-01-04', 104.2]])
    assert pf.niveau_de_revision(p, date(2027, 1, 4), {}) == 104.2
    # pas encore publié : la somme des parts de la révision d'avant
    assert pf.niveau_de_revision(publie(), date(2027, 1, 4), {'AAA': {'cours': 110}, 'BBB.L': {'cours': 100}, 'CCC.MI': {'cours': 100}}) == pytest.approx(105)
    assert pf.niveau_de_revision({'revisions': []}, date(2026, 12, 11), {}) == 100.0


def test_ecriture_un_jour_par_ligne(tmp_path):
    chemin = str(tmp_path / 'p.json')
    p = publie(niveaux=[['2026-12-11', 100.0], ['2026-12-14', 102.25]])
    pf.ecrire(p, chemin)
    texte = open(chemin).read()
    assert '  ["2026-12-14", 102.25]\n' in texte
    # avec les jours de fermeture, que l'appli lit au même endroit
    assert json.loads(texte) == {**p, 'fermetures': pf.fermetures()}


def test_controle_des_niveaux_publies():
    bon = publie(niveaux=[['2026-12-11', 100.0], ['2026-12-14', 101.0], ['2026-12-15', 100.5]])
    aujourdhui = date(2026, 12, 16)
    assert v.points_niveaux(bon, aujourdhui, FERMES) == []
    assert v.points_niveaux(publie(), aujourdhui, FERMES) == []  # la série n'a pas commencé : rien à dire
    dit = lambda niveaux, le=aujourdhui: ' '.join(v.points_niveaux(publie(niveaux=niveaux), le, FERMES))
    assert 'ordre' in dit([['2026-12-14', 101.0], ['2026-12-11', 100.0]])
    assert 'lancement' in dit([['2026-12-11', 99.0]])
    assert '2026-12-14' in dit([['2026-12-11', 100.0], ['2026-12-15', 100.5]])  # un jour de bourse sans niveau
    assert '15 %' in dit([['2026-12-11', 100.0], ['2026-12-14', 120.0]])
    assert 'illisible' in dit([['2026-12-11', 100.0], ['2026-12-14', None]])
    assert 'il y a' in dit([['2026-12-11', 100.0]], date(2026, 12, 22))


def test_le_fichier_publie_et_les_jours_fermes_du_depot():
    p = json.load(open(os.path.join(RACINE, 'portefeuille-fundlib.json')))
    fermes = nq.lire_fermes()
    assert {nq.place(x['symbole']) for x in p['revisions'][-1]['composition']} <= set(fermes)
    # la liste publiée pour l'appli est celle du robot
    assert p['fermetures'] == pf.fermetures() and p['fermetures']['places'] == fermes
    assert '2026-12-25' in fermes['PA'] and '2027-12-24' not in fermes['MI'] and '2027-12-24' in fermes['US']
    for jours in fermes.values():
        assert jours == sorted(set(jours)) and all(date.fromisoformat(j).weekday() < 5 for j in jours)
    assert [x for x in v.points_niveaux(p, date.fromisoformat((p.get('niveaux') or [['2026-12-11']])[-1][0]), fermes)] == []


def test_la_fin_de_la_liste_des_jours_fermes_est_annoncee_un_mois_avant():
    fin = {'lu_le': '2026-12-23', 'jusqu_au': '2027-12-31', 'places': {}}
    assert v.points_fermetures(fin, date(2027, 12, 1)) == []
    assert '2027-12-31' in v.points_fermetures(fin, date(2027, 12, 2))[0]
    assert v.points_fermetures(fin, date(2028, 1, 5)) != []


def test_sans_adresse_le_robot_le_dit_et_s_arrete_sans_erreur(monkeypatch, capsys):
    monkeypatch.delenv('FEUILLE_COURS_URL', raising=False)
    assert nq.main(['--feuille']) == 0
    assert 'FEUILLE_COURS_URL' in capsys.readouterr().out


def test_une_feuille_injoignable_ne_dit_jamais_son_adresse(monkeypatch, capsys):
    monkeypatch.setenv('FEUILLE_COURS_URL', 'https://exemple.invalid/secret-123')
    def panne(url, *a, **k):
        raise OSError(f'impossible de joindre {url}')
    monkeypatch.setattr(nq.urllib.request, 'urlopen', panne)
    assert nq.main(['--feuille']) == 1
    sortie = capsys.readouterr()
    assert 'secret-123' not in sortie.out + sortie.err and 'exemple.invalid' not in sortie.out + sortie.err


def test_un_jour_rempli_apres_coup_demande_sa_source(tmp_path, monkeypatch, capsys):
    chemin, prix = str(tmp_path / 'p.json'), tmp_path / 'clotures.csv'
    pf.ecrire(publie(), chemin)
    monkeypatch.setattr(pf, 'SORTIE', chemin)
    monkeypatch.setattr(nq, 'lire_fermes', lambda: FERMES)
    monkeypatch.setattr(nq, 'maintenant', lambda: datetime(2026, 12, 23, 18, 0, tzinfo=timezone.utc))
    prix.write_text('symbole;per;cap_md_eur;cours_eur;date_cours\nAAA;;;102;2026-12-14\nBBB.L;;;100;2026-12-14\nCCC.MI;;;105;2026-12-14\n')
    assert nq.main([str(prix), '--jour', '2026-12-14']) == 1
    assert 'niveaux' not in json.load(open(chemin))
    assert nq.main([str(prix), '--jour', '2026-12-14', '--source', 'clôtures officielles relues']) == 0
    p = json.load(open(chemin))
    assert p['niveaux'] == [['2026-12-11', 100.0], ['2026-12-14', 102.0]]
    assert p['remplis_apres_coup'] == [{'jours': ['2026-12-14'], 'source': 'clôtures officielles relues', 'rempli_le': '2026-12-23'}]
    # le jour même, avant la clôture de New York, rien ne se publie
    assert nq.main([str(prix), '--jour', '2026-12-23', '--source', 'x']) == 1
