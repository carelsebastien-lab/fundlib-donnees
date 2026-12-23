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


ENTETE = 'symbole;per;cap_md_eur;cours_eur;date_cours;cours;devise'
# unités de la devise pour 1 € (BCE)
TAUX = {d: {'USD': 1.17, 'GBP': 0.87, 'SEK': 11.0, 'CHF': 0.93} for d in ('2026-12-11', '2026-12-18', '2026-12-24')}
FERMES_VRAIS = nq.lire_fermes()
DEVISES = {'US': ('USD', 1.17), 'L': ('GBP', 0.87), 'MI': ('EUR', 1.0)}


def cours(*lignes):
    """Un fichier de cours en euros ; le cours dans la devise de sa bourse s'en déduit, juste."""
    completes = []
    for l in lignes:
        eur, (devise, taux) = nq.nombre(l.split(';')[3]), DEVISES[nq.place(l.split(';')[0])]
        completes.append(f'{l};{eur * taux if eur else ""};{devise}')
    return nq.lire_cours('\n'.join([ENTETE, *completes]) + '\n', nq.symboles(publie()))


LUNDI = cours('AAA;;;102;2026-12-14', 'BBB.L;;;100;2026-12-14', 'CCC.MI;;;105;2026-12-14')


def test_un_niveau_par_jour_somme_des_parts_par_les_cours():
    p = publie()
    assert nq.ajouter(p, date(2026, 12, 14), LUNDI, FERMES, TAUX) == 'ajouté'
    # le jour du lancement est écrit tout seul : 100 ; puis 0,5 × 102 + 0,3 × 100 + 0,2 × 105 = 102
    assert p['niveaux'] == [['2026-12-11', 100.0], ['2026-12-14', 102.0]]
    # aucun cours dans le fichier publié, seulement des niveaux
    assert set(p) == {'lancement', 'revisions', 'niveaux', 'reperes'}
    assert p['reperes'] == {'le': '2026-12-14', 'rapports': {'AAA': 1.0, 'BBB.L': 1.0, 'CCC.MI': 1.1}}


def test_un_cours_manquant_ou_trop_vieux_refuse_le_niveau():
    p = publie()
    with pytest.raises(nq.Refus, match='CCC.MI'):
        nq.ajouter(p, date(2026, 12, 14), cours('AAA;;;102;2026-12-14', 'BBB.L;;;100;2026-12-14'), FERMES, TAUX)
    # Milan a coté le lundi : son cours du vendredi ne sert pas pour le lundi
    with pytest.raises(nq.Refus, match='CCC.MI.*2026-12-11'):
        nq.ajouter(p, date(2026, 12, 14), cours('AAA;;;102;2026-12-14', 'BBB.L;;;100;2026-12-14', 'CCC.MI;;;105;2026-12-11'), FERMES, TAUX)
    # un cours sans date ne se vérifie pas
    with pytest.raises(nq.Refus, match='AAA'):
        nq.ajouter(p, date(2026, 12, 14), cours('AAA;;;102;', 'BBB.L;;;100;2026-12-14', 'CCC.MI;;;105;2026-12-14'), FERMES, TAUX)
    assert 'niveaux' not in p


def test_une_bourse_fermee_compte_pour_sa_derniere_cloture():
    p = publie()
    # le 24/12, Milan est fermée : son cours du 23 sert ; New York et Londres ont coté
    c = cours('AAA;;;102;2026-12-24', 'BBB.L;;;100;2026-12-24', 'CCC.MI;;;105;2026-12-23')
    nq.ajouter(p, date(2026, 12, 24), c, FERMES, TAUX)
    assert p['niveaux'][-1] == ['2026-12-24', 102.0]
    # le 28/12, Londres est fermée : son cours du jeudi 24 (le 25 est férié, puis le week-end)
    c = cours('AAA;;;104;2026-12-28', 'BBB.L;;;100;2026-12-24', 'CCC.MI;;;105;2026-12-28')
    nq.ajouter(p, date(2026, 12, 28), c, FERMES, TAUX)
    assert p['niveaux'][-1] == ['2026-12-28', 103.0]


def test_pas_de_niveau_le_week_end_ni_un_jour_ou_tout_est_ferme():
    for jour in (date(2026, 12, 12), date(2026, 12, 25)):
        p = publie()
        assert nq.ajouter(p, jour, LUNDI, FERMES, TAUX) == 'pas de séance'
        assert 'niveaux' not in p
    with pytest.raises(nq.Refus, match='lancement'):
        nq.ajouter(publie(), date(2026, 12, 10), LUNDI, FERMES, TAUX)


def test_un_cours_d_apres_ne_sert_pas_pour_un_jour_passe():
    # un seul fichier de clôtures remplit plusieurs jours : chaque jour prend la dernière clôture connue ce jour-là
    c = cours('AAA;;;102;2026-12-14', 'BBB.L;;;100;2026-12-14', 'CCC.MI;;;105;2026-12-14', 'AAA;;;106;2026-12-15', 'BBB.L;;;100;2026-12-15', 'CCC.MI;;;105;2026-12-15')
    p = publie()
    nq.ajouter(p, date(2026, 12, 15), c, FERMES, TAUX)
    nq.ajouter(p, date(2026, 12, 14), c, FERMES, TAUX)
    assert p['niveaux'] == [['2026-12-11', 100.0], ['2026-12-14', 102.0], ['2026-12-15', 104.0]]


def test_un_niveau_publie_ne_change_pas_sauf_correction_dite():
    p = publie()
    nq.ajouter(p, date(2026, 12, 14), LUNDI, FERMES, TAUX)
    autre = cours('AAA;;;104;2026-12-14', 'BBB.L;;;100;2026-12-14', 'CCC.MI;;;105;2026-12-14')
    assert nq.ajouter(p, date(2026, 12, 14), autre, FERMES, TAUX) == 'déjà publié'
    assert p['niveaux'][-1] == ['2026-12-14', 102.0]
    assert nq.ajouter(p, date(2026, 12, 14), autre, FERMES, TAUX, corriger='cours de New York relu', le=date(2026, 12, 16)) == 'corrigé'
    assert p['niveaux'][-1] == ['2026-12-14', 103.0]
    assert p['corrections'] == [{'date': '2026-12-14', 'avant': 102.0, 'apres': 103.0, 'raison': 'cours de New York relu', 'corrige_le': '2026-12-16'}]
    # une correction qui ne change rien n'écrit rien
    assert nq.ajouter(p, date(2026, 12, 14), autre, FERMES, TAUX, corriger='encore', le=date(2026, 12, 17)) == 'déjà publié'
    assert len(p['corrections']) == 1


def test_le_jour_d_une_revision_le_niveau_est_celui_de_la_revision():
    p = publie()
    p['revisions'].append({'date': '2026-12-15', 'niveau': 107.5, 'composition': [{'symbole': 'AAA', 'nom': 'AAA', 'poids': 1, 'parts': 1.075}]})
    c = cours('AAA;;;101;2026-12-15', 'AAA;;;104;2026-12-16')
    nq.ajouter(p, date(2026, 12, 15), c, FERMES, TAUX)
    nq.ajouter(p, date(2026, 12, 16), c, FERMES, TAUX)
    assert p['niveaux'][-2:] == [['2026-12-15', 107.5], ['2026-12-16', 111.8]]
    # une correction ne sépare pas non plus le niveau du jour et celui de la révision
    assert nq.ajouter(p, date(2026, 12, 15), c, FERMES, TAUX, corriger='essai', le=date(2026, 12, 17)) == 'déjà publié'
    p['revisions'][-1]['composition'][0]['parts'] = None
    with pytest.raises(nq.Refus, match='parts'):
        nq.ajouter(p, date(2026, 12, 17), cours('AAA;;;110;2026-12-17'), FERMES, TAUX)


def test_un_cours_invraisemblable_refuse_le_niveau_sans_ecrire_le_cours():
    # Londres en pence au lieu de livres (100 fois trop), ou une division par deux d'une société
    for brut in ('10000', '50'):
        c = cours('AAA;;;102;2026-12-14', f'BBB.L;;;{brut};2026-12-14', 'CCC.MI;;;105;2026-12-14')
        with pytest.raises(nq.Refus, match='BBB.L') as e:
            nq.ajouter(publie(), date(2026, 12, 14), c, FERMES, TAUX)
        assert brut not in str(e.value)  # le journal du robot est public : jamais un cours dedans
    p = publie()
    # relu à la main : la société et le niveau (− 13 %) sont nommés, et la raison est publiée
    with pytest.raises(nq.Refus, match='niveau'):
        nq.ajouter(p, date(2026, 12, 14), c, FERMES, TAUX, accepter=['BBB.L'], raison='avertissement sur résultats', le=date(2026, 12, 15))
    with pytest.raises(nq.Refus, match='raison'):
        nq.ajouter(p, date(2026, 12, 14), c, FERMES, TAUX, accepter=['BBB.L', 'niveau'])
    nq.ajouter(p, date(2026, 12, 14), c, FERMES, TAUX, accepter=['BBB.L', 'niveau'], raison='avertissement sur résultats', le=date(2026, 12, 15))
    assert p['niveaux'][-1] == ['2026-12-14', 87.0]
    assert p['ecarts_relus'] == [{'date': '2026-12-14', 'ecarts': ['BBB.L', 'niveau'], 'raison': 'avertissement sur résultats', 'relu_le': '2026-12-15'}]


def test_lecture_feuille_google_virgules_dates_francaises_et_heure():
    indice = nq.symboles(publie())
    c = nq.lire_cours('"symbole","cours","devise","cours_eur","date_cours"\n"AAA","1 444,44","USD","1 234,56","14/12/2026 22:00:00"\n"BBB.L","87,4","gbp","100.5","2026-12-14T16:35"\n"CCC.MI","","","#N/A","14/12/2026"\n', indice)
    assert c == {'AAA': {'2026-12-14': (1234.56, 1444.44, 'USD')}, 'BBB.L': {'2026-12-14': (100.5, 87.4, 'GBP')}}
    with pytest.raises(nq.Refus, match='cours_eur'):
        nq.lire_cours('symbole,cours,date\nAAA,1,2026-12-14\n', indice)
    with pytest.raises(nq.Refus):
        nq.lire_cours('<html>Se connecter</html>', indice)
    # une ligne en double hors de l'indice ne regarde pas le robot ; dans l'indice, elle refuse le niveau
    double = ENTETE + '\nZZZ;;;1;2026-12-14;1;USD\nZZZ;;;2;2026-12-14;2;USD\n'
    assert nq.lire_cours(double, indice) == {}
    with pytest.raises(nq.Refus, match='AAA'):
        nq.lire_cours(double.replace('ZZZ', 'AAA'), indice)


def test_le_jour_de_la_seance_suit_l_heure_de_new_york():
    utc = lambda *a: datetime(*a, tzinfo=timezone.utc)
    assert nq.derniere_cloture(utc(2026, 12, 14, 22, 17)) == date(2026, 12, 14)  # 17 h 17 à New York : close
    assert nq.derniere_cloture(utc(2026, 12, 14, 20, 30)) == date(2026, 12, 11)  # 15 h 30 : pas encore ; un lundi, c'est vendredi
    assert nq.derniere_cloture(utc(2026, 12, 15, 0, 40)) == date(2026, 12, 14)  # le robot parti en retard, après minuit UTC
    assert nq.derniere_cloture(utc(2027, 7, 6, 20, 30)) == date(2027, 7, 6)  # l'été : 16 h 30 à New York
    # les deux passages du soir donnent la séance du jour, l'hiver, l'été (il est minuit passé à Paris) et les semaines entre les deux
    # changements d'heure (New York ferme à 21 h à Paris)
    for jour in (date(2026, 12, 23), date(2027, 7, 6), date(2027, 3, 16), date(2027, 11, 3)):
        for heure in ((22, 17), (23, 47)):
            assert nq.derniere_cloture(utc(jour.year, jour.month, jour.day, *heure)) == jour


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
    assert v.points_niveaux(bon) == []
    assert v.points_niveaux(publie()) == []  # la série n'a pas commencé : rien à dire
    dit = lambda niveaux: ' '.join(v.points_niveaux(publie(niveaux=niveaux)))
    assert 'ordre' in dit([['2026-12-14', 101.0], ['2026-12-11', 100.0]])
    assert 'lancement' in dit([['2026-12-11', 99.0]])
    assert '5 %' in dit([['2026-12-11', 100.0], ['2026-12-14', 105.1]])
    assert 'illisible' in dit([['2026-12-11', 100.0], ['2026-12-14', None]])
    # un écart relu à la main, avec sa raison, ne bloque plus
    relu = publie(niveaux=[['2026-12-11', 100.0], ['2026-12-14', 105.1]], ecarts_relus=[{'date': '2026-12-14', 'ecarts': ['niveau'], 'raison': 'séance relue', 'relu_le': '2026-12-15'}])
    assert v.points_niveaux(relu) == []


def test_un_jour_sans_niveau_avertit_sans_bloquer_la_suite(tmp_path, monkeypatch, capsys):
    trou = publie(niveaux=[['2026-12-11', 100.0], ['2026-12-15', 100.5]])
    assert v.points_niveaux(trou) == []
    assert '2026-12-14' in v.avertissements_niveaux(trou, date(2026, 12, 16), FERMES)[0]
    assert 'il y a' in v.avertissements_niveaux(publie(niveaux=[['2026-12-11', 100.0]]), date(2026, 12, 22), FERMES)[-1]
    # le premier soir (14 au 22/12 manquent), puis un soir après un oubli : le niveau s'ajoute, et la série se vérifie sans erreur
    chemin = str(tmp_path / 'p.json')
    pf.ecrire(publie(), chemin)
    monkeypatch.setattr(pf, 'SORTIE', chemin)
    monkeypatch.setattr(nq, 'taux_bce', lambda: TAUX)
    for jour in ('2026-12-23', '2026-12-28', '2026-12-29'):  # le 24 est oublié
        monkeypatch.setattr(nq, 'maintenant', lambda j=jour: datetime.fromisoformat(f'{j}T22:17+00:00'))
        prix = tmp_path / 'soir.csv'
        londres = '2026-12-24' if jour == '2026-12-28' else jour
        prix.write_text(f'{ENTETE}\nAAA;;;102;{jour};120;USD\nBBB.L;;;100;{londres};87;GBP\nCCC.MI;;;105;{jour};105;EUR\n')
        assert nq.main([str(prix)]) == 0
        capsys.readouterr()
        assert nq.main(['--verifier']) == 0
        sortie = capsys.readouterr().out
        assert '::warning::' in sortie and '2026-12-14' in sortie
    assert [d for d, _ in json.load(open(chemin))['niveaux']] == ['2026-12-11', '2026-12-23', '2026-12-28', '2026-12-29']


def test_le_fichier_publie_et_les_jours_fermes_du_depot():
    p = json.load(open(os.path.join(RACINE, 'portefeuille-fundlib.json')))
    fermes = nq.lire_fermes()
    assert {nq.place(x['symbole']) for x in p['revisions'][-1]['composition']} <= set(fermes)
    # la liste publiée pour l'appli est celle du robot
    assert p['fermetures'] == pf.fermetures() and p['fermetures']['places'] == fermes
    assert '2026-12-25' in fermes['PA'] and '2027-12-24' not in fermes['MI'] and '2027-12-24' in fermes['US']
    for jours in fermes.values():
        assert jours == sorted(set(jours)) and all(date.fromisoformat(j).weekday() < 5 for j in jours)
    assert v.points_niveaux(p) == []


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
    monkeypatch.setattr(nq, 'taux_bce', lambda: TAUX)
    prix.write_text(f'{ENTETE}\nAAA;;;102;2026-12-14;119,34;USD\nBBB.L;;;100;2026-12-14;87;GBP\nCCC.MI;;;105;2026-12-14;105;EUR\n')
    assert nq.main([str(prix), '--jour', '2026-12-14']) == 1
    assert 'niveaux' not in json.load(open(chemin))
    assert nq.main([str(prix), '--jour', '2026-12-14', '--source', 'clôtures officielles relues']) == 0
    p = json.load(open(chemin))
    assert p['niveaux'] == [['2026-12-11', 100.0], ['2026-12-14', 102.0]]
    assert p['remplis_apres_coup'] == [{'jours': ['2026-12-14'], 'source': 'clôtures officielles relues', 'rempli_le': '2026-12-23'}]
    # le jour même, avant la clôture de New York, rien ne se publie
    assert nq.main([str(prix), '--jour', '2026-12-23', '--source', 'x']) == 1


# ——— Devises et divisions, avec la vraie composition publiée ———

def vraie():
    p = json.load(open(os.path.join(RACINE, 'portefeuille-fundlib.json')))
    for cle in ('niveaux', 'reperes', 'remplis_apres_coup'):
        p.pop(cle, None)
    return p


RATES = {'2026-12-14': {'USD': 1.17, 'GBP': 0.87, 'SEK': 11.0}}


def soir(p, jour, rapports=None, eur=None):
    """Les 20 cours d'un soir : celui de la révision × un rapport ; `eur` fausse le cours en euros (symbole, cours juste, taux)."""
    lignes = [ENTETE]
    for x in p['revisions'][-1]['composition']:
        s = x['symbole']
        devise = nq.DEVISES[nq.place(s)]
        taux = {'EUR': 1.0, **RATES['2026-12-14']}[devise]
        juste = x['poids'] * 100 / x['parts'] * (rapports or {}).get(s, 1)
        lignes.append(f"{s};;;{eur(s, juste, taux) if eur else juste};{jour};{juste * taux};{devise}")
    return nq.lire_cours('\n'.join(lignes) + '\n', nq.symboles(p))


def test_les_dollars_ou_les_livres_pris_pour_des_euros_refusent_le_niveau():
    jour = date(2026, 12, 14)
    assert nq.ajouter(vraie(), jour, soir(vraie(), jour), FERMES_VRAIS, RATES) == 'ajouté'
    for place, symbole in (('US', 'ADBE'), ('L', 'REL.L'), ('ST', 'TEL2-B.ST')):
        faux = soir(vraie(), jour, eur=lambda s, juste, taux: juste * taux if nq.place(s) == place else juste)
        with pytest.raises(nq.Refus, match=f'{symbole}.*devise'):
            nq.ajouter(vraie(), jour, faux, FERMES_VRAIS, RATES)
    # la devise annoncée n'est pas celle de la bourse (des pence, par exemple)
    pence = {s: {d: (e, c, 'GBX' if s == 'REL.L' else v) for d, (e, c, v) in x.items()} for s, x in soir(vraie(), jour).items()}
    with pytest.raises(nq.Refus, match='REL.L.*GBX'):
        nq.ajouter(vraie(), jour, pence, FERMES_VRAIS, RATES)
    # des livres annoncées en euros : la conversion est cohérente, la devise ne l'est pas
    livres = {s: {d: (c, c, 'EUR') if s == 'REL.L' else (e, c, v) for d, (e, c, v) in x.items()} for s, x in soir(vraie(), jour).items()}
    with pytest.raises(nq.Refus, match='REL.L.*EUR'):
        nq.ajouter(vraie(), jour, livres, FERMES_VRAIS, RATES)
    # sans les colonnes cours et devise, ou sans taux de la BCE : refusé, sauf si la conversion a été relue à la main
    nu = {s: {d: (e, None, '') for d, (e, _, _) in x.items()} for s, x in soir(vraie(), jour).items()}
    with pytest.raises(nq.Refus, match='devise'):
        nq.ajouter(vraie(), jour, nu, FERMES_VRAIS, RATES)
    with pytest.raises(nq.Refus, match='BCE'):
        nq.ajouter(vraie(), jour, soir(vraie(), jour), FERMES_VRAIS, {})
    assert nq.ajouter(vraie(), jour, nu, FERMES_VRAIS, None) == 'ajouté'


def test_les_taux_de_la_bce_se_lisent_et_une_panne_refuse_le_niveau(monkeypatch):
    xml = '''<Cube><Cube time="2026-12-22"><Cube currency="USD" rate="1.1738"/><Cube currency="GBP" rate="0.8741"/></Cube>
<Cube time="2026-12-21"><Cube currency="USD" rate="1.17"/></Cube></Cube>'''
    monkeypatch.setattr(nq.urllib.request, 'urlopen', lambda *a, **k: __import__('io').BytesIO(xml.encode()))
    assert nq.taux_bce() == {'2026-12-22': {'USD': 1.1738, 'GBP': 0.8741}, '2026-12-21': {'USD': 1.17}}
    def panne(*a, **k):
        raise OSError('pas de réponse')
    monkeypatch.setattr(nq.urllib.request, 'urlopen', panne)
    assert nq.taux_bce() == {}


def test_une_division_d_actions_refuse_le_niveau_meme_apres_une_hausse():
    for avant, apres in ((1.12, 1.12 / 2), (1.0, 2 / 3), (1.04, 1.04 * 2 / 3), (0.96, 0.96 * 2 / 3), (1.4, 1.4 / 1.5)):
        p = vraie()
        nq.ajouter(p, date(2026, 12, 14), soir(p, '2026-12-14', {'SNA': avant}), FERMES_VRAIS, RATES, accepter=['SNA', 'niveau'], raison='essai')
        with pytest.raises(nq.Refus, match='SNA'):
            nq.ajouter(p, date(2026, 12, 15), soir(p, '2026-12-15', {'SNA': apres}), FERMES_VRAIS, RATES)
    # une vraie baisse de 15 % en un jour passe
    p = vraie()
    nq.ajouter(p, date(2026, 12, 14), soir(p, '2026-12-14', {'SNA': 0.85}), FERMES_VRAIS, RATES)


def test_une_division_inscrite_multiplie_les_parts_et_ne_bouge_pas_le_niveau():
    p = vraie()
    parts = {x['symbole']: x['parts'] for x in p['revisions'][-1]['composition']}
    nq.ajouter(p, date(2026, 12, 14), soir(p, '2026-12-14'), FERMES_VRAIS, RATES)
    nq.diviser(p, 'SNA', 2, date(2026, 12, 16))
    assert next(x['parts'] for x in p['revisions'][-1]['composition'] if x['symbole'] == 'SNA') == pytest.approx(2 * parts['SNA'])
    assert p['divisions'] == [{'symbole': 'SNA', 'date': '2026-12-16', 'rapport': 2.0}]
    # le jour de la division, le cours est deux fois plus bas : le niveau ne bouge pas
    nq.ajouter(p, date(2026, 12, 16), soir({'revisions': [{**p['revisions'][-1], 'composition': [{**x, 'parts': parts[x['symbole']]} for x in p['revisions'][-1]['composition']]}]}, '2026-12-16', {'SNA': 0.5}), FERMES_VRAIS, RATES)
    # la veille, remplie après coup avec les cours d'avant : les parts d'avant
    nq.ajouter(p, date(2026, 12, 15), soir({'revisions': [{**p['revisions'][-1], 'composition': [{**x, 'parts': parts[x['symbole']]} for x in p['revisions'][-1]['composition']]}]}, '2026-12-15'), FERMES_VRAIS, RATES)
    niveaux = dict(p['niveaux'])
    assert niveaux['2026-12-15'] == pytest.approx(niveaux['2026-12-14'], abs=1e-3) and niveaux['2026-12-16'] == pytest.approx(niveaux['2026-12-14'], abs=1e-3)
    with pytest.raises(nq.Refus, match='déjà'):
        nq.diviser(p, 'SNA', 2, date(2026, 12, 16))
    with pytest.raises(nq.Refus, match='ZZZ'):
        nq.diviser(p, 'ZZZ', 2, date(2026, 12, 16))


def test_une_bourse_fermee_dans_un_fichier_de_plusieurs_seances_demande_un_fichier_a_part():
    # le cours du 23 à Milan est en euros au taux du 23 ; la règle est le taux du soir du niveau : un fichier du seul 24 le dit
    p = publie()
    c = cours('AAA;;;102;2026-12-24', 'BBB.L;;;100;2026-12-24', 'CCC.MI;;;104;2026-12-22', 'CCC.MI;;;105;2026-12-23')
    with pytest.raises(nq.Refus, match='CCC.MI.*seul'):
        nq.ajouter(p, date(2026, 12, 24), c, FERMES, TAUX)
