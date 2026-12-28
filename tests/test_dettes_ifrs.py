"""La dette des rapports européens : des cas réels, en millions, lus dans les rapports de l'exercice indiqué (28/12/2026)."""
import csv, os, sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(ICI, '..', 'esef'), os.path.join(ICI, '..')]
import dettes_ifrs as d  # noqa: E402

I = 'ifrs-full:'


def lire(valeurs, dettes, **g):
    return d.lire({(k if ':' in k else I + k): v for k, v in valeurs.items()}, {'actif_ct': 1, **g}, dettes)


def test_airbus_ses_propres_noms():
    r = lire({'maison:LongtermFinancingLiabilities': 9063, 'maison:ShorttermFinancingLiabilities': 5186, 'OtherNoncurrentFinancialLiabilities': 4809,
              'OtherCurrentFinancialLiabilities': 1000}, 108755, interets=770, capitaux_propres=26104)
    assert (r['lt'], r['ct'], r['totale']) == (9063, 5186, 14249)


def test_banques_et_obligations_s_ajoutent():  # Balfour Beatty 2025
    r = lire({'NoncurrentPortionOfNoncurrentLoansReceived': 567, 'NoncurrentPortionOfOtherNoncurrentBorrowings': 153, 'CurrentLoansReceivedAndCurrentPortionOfNoncurrentLoansReceived': 37,
              'OtherCurrentBorrowingsAndCurrentPortionOfOtherNoncurrentBorrowings': 68}, 4941, interets=41, loyers=198, capitaux_propres=1143)
    assert r['totale'] == 825


def test_echeances_et_emprunts_courts_s_ajoutent():  # Saint-Gobain 2025 : les échéances étaient oubliées
    assert lire({'LongtermBorrowings': 12243, 'CurrentPortionOfLongtermBorrowings': 2091, 'ShorttermBorrowings': 590}, 35727, capitaux_propres=24541)['totale'] == 14924


def test_total_et_son_detail():
    # Wolters Kluwer 2025 : le total à plus d'un an comprend les loyers
    r = lire({'LongtermBorrowings': 4193, 'NoncurrentPortionOfNoncurrentBondsIssued': 3822, 'NoncurrentPortionOfNoncurrentNotesAndDebenturesIssued': 108,
              'NoncurrentPortionOfOtherNoncurrentBorrowings': 103, 'CurrentBondsIssuedAndCurrentPortionOfNoncurrentBondsIssued': 500,
              'OtherCurrentBorrowingsAndCurrentPortionOfOtherNoncurrentBorrowings': 221}, 8786, interets=-107, loyers_lt=160, loyers_ct=57, capitaux_propres=798)
    assert r['totale'] == 4914 and r['loyers_compris']
    # Danone 2024 : presque tout le total, c'est son détail, pas une dette de plus
    r = lire({'maison:LongTermBorrowingsAndNonCurrentLeaseLiabilities': 9929, 'ShorttermBorrowings': 4627,
              'maison:CurrentBorrowingsAndCurrentPortionOfNonCurrentBorrowingsAndCurrentLeaseLiabilities': 4291}, 27439, interets=600, capitaux_propres=17795)
    assert r['totale'] == 14556


def test_total_des_emprunts_d_abord():
    # National Grid 2025 : le total publié l'emporte sur ses lignes ; JBS 2025 : un « total » plus petit que la dette à plus d'un an n'en est pas un
    r = lire({'Borrowings': 47539, 'LongtermBorrowings': 42877, 'NoncurrentPortionOfNoncurrentBondsIssued': 40334, 'NoncurrentPortionOfNoncurrentLoansReceived': 1834,
              'CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings': 4662}, 68916, interets=1920, loyers=829, capitaux_propres=37803)
    assert (r['lt'], r['ct'], r['totale']) == (42877, 4662, 47539)
    assert lire({'Borrowings': 191, 'LongtermBorrowings': 20257.5, 'ShorttermBorrowings': 833.1}, 35634, interets=1678, loyers=1767, capitaux_propres=8704)['totale'] == 21090.6


def test_lignes_des_notes():  # ICL 2025, rapport déposé à la SEC : les notes détaillent le total du bilan ; ailleurs, on ne sait pas
    v = {'LongtermBorrowings': 1880, 'NoncurrentPortionOfNoncurrentLoansReceived': 868, 'CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings': 437}
    assert d.lire({I + k: x for k, x in v.items()}, {'interets': 117, 'actif_ct': 1}, 6170, notes=True)['totale'] == 2317 and lire(v, 6170, interets=117) is None


def test_ligne_a_ligne_des_deux_cotes():  # Webuild 2025
    assert round(lire({'NoncurrentPortionOfNoncurrentLoansReceived': 133.5, 'NoncurrentPortionOfNoncurrentBondsIssued': 2125.8, 'CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings': 484.2,
                       'CurrentBondsIssuedAndCurrentPortionOfNoncurrentBondsIssued': 131.4}, 15996, interets=165.7, loyers=193.2, capitaux_propres=1675)['totale'], 1) == 2874.9


def test_total_et_lignes_sans_preuve_inconnue():  # CTT 2025
    assert lire({'LongtermBorrowings': 284.8, 'NoncurrentDebtInstrumentsIssued': 219.1, 'CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings': 56.3}, 5905.6, interets=3) is None


def test_une_moitie_manque():
    # Schneider 2025 : la dette à moins d'un an est sous une ligne qui peut dire autre chose
    assert lire({'LongtermBorrowings': 15021, 'OtherCurrentFinancialLiabilities': 2859}, 38049, capitaux_propres=24199) is None
    # Publicis 2024 : 872 seulement étaient lus
    assert lire({'CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings': 872, 'OtherNoncurrentFinancialLiabilities': 1843}, 28818, capitaux_propres=11060) is None


def test_interets_trop_grands_pour_la_dette_lue():  # Manitou 2025
    assert lire({'LongtermBorrowings': 111.4}, 1086.2, interets=131, loyers=31.7, capitaux_propres=970.7) is None


def test_zero_seulement_prouve():
    # Games Workshop 2026 : des intérêts négligeables devant le résultat
    assert lire({}, 102, interets=1.3, frais_financiers=1.3, loyers=50, exploitation=260, capitaux_propres=280)['totale'] == 0
    # Saab, Elia : des intérêts, et aucune étiquette de dette
    assert lire({}, 81028, frais_financiers=936, interets=936, capitaux_propres=40000, exploitation=6000) is None
    # Amplifon 2025 : ses emprunts sont sous « passifs financiers non courants »
    assert lire({'NoncurrentFinancialLiabilities': 983.8, 'OtherCurrentFinancialLiabilities': 359.5}, 2894.4, interets=1.8, loyers=486.3, capitaux_propres=998, exploitation=250) is None
    # aucun intérêt publié ; une banque (bilan sans courant ni non courant)
    assert lire({}, 748, capitaux_propres=30) is None
    assert d.lire({}, {'interets': 0.1, 'capitaux_propres': 100}, 1000) is None


def test_une_ligne_a_classer_suspend_la_lecture():
    assert lire({'NoncurrentPortionOfNoncurrentSecuredBankLoansReceived': 917.2, 'CurrentPortionOfLongtermBorrowings': 12.2, 'aclasser:SchuldscheinBonds': 3247.6}, 5804.6, interets=58.8,
                capitaux_propres=3700) is None


def test_plus_que_toutes_les_dettes_inconnue():
    assert lire({'LongtermBorrowings': 900}, 500, interets=30) is None


def test_garder():
    assert d.garder(I + 'LongtermBorrowings') == I + 'LongtermBorrowings' and d.garder(I + 'Assets') is None
    assert d.garder('airbus:LongtermFinancingLiabilities') == 'maison:LongtermFinancingLiabilities'
    assert d.garder('x:NewKindOfBorrowings') == 'aclasser:NewKindOfBorrowings'
    for autre in ('LoansReceivable', 'BondsHeld', 'DerivativeDebt', 'HybridBond', 'DebtorsAndLoansGranted', 'Inventories'):
        assert d.garder(f'x:{autre}') is None


def test_table_des_etiquettes():
    with open(os.path.join(ICI, '..', 'esef', 'etiquettes-dette.tsv'), encoding='utf-8') as f:
        r = list(csv.DictReader((l for l in f if not l.startswith('#')), delimiter='\t'))
    assert len(r) == len({x['etiquette'] for x in r}) == len(d.MAISON) and all(x['sens'] in ('lt', 'ct') and x['loyers'] in '01' for x in r)
    # le nom dit le sens, et les loyers quand ils y sont
    for x in r:
        n = x['etiquette']
        assert not (x['sens'] == 'lt' and d.COURT.search(n) and not d.LONG.search(n)) and not (x['sens'] == 'ct' and d.LONG.search(n) and not d.COURT.search(n)), n
        if x['loyers'] == '1':
            assert 'lease' in n.lower(), n


def test_un_emprunt_sous_deux_noms_compte_une_fois():
    import dettes_ifrs as D
    # Apator 2022 : « emprunts » et « emprunts bancaires », le même montant ; 2023 : sous un nom à elle
    assert D.une_fois([(D.LIGNES_CT[0], 237.3), (D.LIGNES_CT[3], 237.3)]) == [237.3]
    # deux montants différents : les emprunts bancaires sont peut-être dans les emprunts
    assert D.une_fois([(D.LIGNES_CT[0], 237.3), (D.LIGNES_CT[3], 100.0)]) is None
    # Suominen 2025 : des obligations et d'autres emprunts presque égaux sont deux dettes
    assert D.une_fois([(D.LIGNES_LT[1], 49.765), (D.LIGNES_LT[6], 49.825)]) == [49.765, 49.825]
    assert D.une_fois([(D.LIGNES_LT[1], 500.0), (D.LIGNES_LT[3], 100.0)]) == [500.0, 100.0] and D.une_fois([]) == []
    g = {'interets': 20e6, 'loyers': 0, 'capitaux_propres': 500e6, 'actif_ct': 400e6}
    lue = D.lire({D.LIGNES_LT[0]: 3.1e6, D.LIGNES_LT[3]: 3.1e6, D.LIGNES_CT[0]: 237.3e6, D.LIGNES_CT[3]: 237.3e6}, g, 600e6)
    assert round(lue['totale'] / 1e6, 1) == 240.4
