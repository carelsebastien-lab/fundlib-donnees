"""La dette financière d'un exercice, d'après les étiquettes publiées à sa clôture (24/12/2026).

Le principe : la dette lue est au moins aussi grande que chacune des dettes que le même bilan publie à part, elle tient dans le total des
dettes, et elle explique les intérêts payés. Sinon elle n'est lue qu'en partie, et une partie présentée comme un tout serait fausse : on prend
l'étiquette qui dit le total s'il y en a une, ou la dette reste inconnue. Un zéro n'est donné que si rien ne dit le contraire.

Les montants en exemple sont en millions de dollars."""
import faits_annuels as fa

# le total de la dette à plus d'un an, part à moins d'un an comprise, emprunts à court terme en plus
AVEC_ECHEANCES = 'LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities'
ENTIERES = ('LongTermDebt', AVEC_ECHEANCES, 'DebtInstrumentCarryingAmount')
COMBINEE = 'DebtLongtermAndShorttermCombinedAmount'  # emprunts à court terme compris
ENSEMBLE = 'DebtAndCapitalLeaseObligations'  # emprunts à court terme et crédit-bail compris
TOUS_PRETS = ('NotesAndLoansPayable', 'LoansPayable')  # emprunts à court terme compris
PARTIELLES = ('LongTermLineOfCredit', 'LongTermNotesPayable')  # sous « dette_lt », faute d'une étiquette plus large
AVEC_CREDIT_BAIL = ('LongTermDebtAndCapitalLeaseObligations', AVEC_ECHEANCES)
SANS_GARANTIE = ('SeniorNotes', 'UnsecuredDebt', 'UnsecuredLongTermDebt', 'SeniorLongTermNotes')  # jamais comprises dans la dette garantie
ECART = 1.08  # au-dessous, ce sont des frais ou une décote (la dette au nominal), pas une dette de plus
NOTABLE = 10e6
TAUX_MAX = 0.2  # des intérêts plus grands que cette part de la dette lue : elle n'est lue qu'en partie, ou remboursée dans l'année
TAUX_DOUTEUX = 0.12  # le même doute, quand rien d'autre que de la dette à moins d'un an ou du crédit-bail n'est lu


def court_terme(x):
    """(part à moins d'un an de la dette à long terme, emprunts à court terme), sans compter deux fois le même emprunt."""
    v, e = x['v'].get, x['etiquettes'].get
    courte = v('emprunts_ct') if v('emprunts_ct') is not None else (v('papier_commercial') or 0) + (v('autres_emprunts_ct') or 0)
    part_ct, toute = v('dette_ct') or 0, v('dette_ct_toute') or 0
    if e('dette_ct') == 'DebtCurrent':  # toute la dette à moins d'un an (Eli Lilly : 5 117, dont 4 338 de billets de trésorerie publiés à part)
        return max(part_ct, courte), 0
    if part_ct and e('dette_totale') == AVEC_ECHEANCES and v('dette_lt') and fa.egal(v('dette_totale'), v('dette_lt'), 0.003):
        return 0, courte  # la dette à long terme du bilan comprend ses échéances, renouvelables (Chevron)
    if part_ct and courte:
        plus_grand, somme = max(part_ct, courte), part_ct + courte
        # le même montant sous les deux noms (IBM : 6 424), ou « DebtCurrent » égal au plus grand des deux et non à leur somme (Johnson & Johnson)
        if fa.egal(part_ct, courte, 0.003) or (fa.egal(toute, plus_grand, 0.01) and not fa.egal(toute, somme, 0.01)):
            return plus_grand, 0
    if not courte and not part_ct and (v('dette_lt') is not None or e('dette_totale') != 'LongTermDebt'):
        # une étiquette qui, chez d'autres, comprend la part à moins d'un an (Colgate) : seulement si rien n'en est dit
        courte = v('ShortTermBankLoansAndNotesPayable') or 0
    return part_ct, courte


def interets(x):
    """Les intérêts payés ; à défaut, ce que dit un solde d'intérêts négatif (Textron)."""
    v = x['v'].get
    return max(v('interets_payes') or 0, -(v('interets_nets') or 0))


def etiquettes_dementies(exos):
    """Les étiquettes de dette totale qui, un autre exercice, dépassent la dette à long terme et tous les emprunts à court terme connus, alors que
    ceux-ci suffisent à expliquer les intérêts : la société y met autre chose, comme les intérêts à venir (Netflix, Roblox)."""
    res = set()
    for x in exos:
        v, connue = x['v'].get, sum(court_terme(x))
        if v('dette_lt') and v('dette_totale') and connue:
            connue += v('dette_lt')
            if v('dette_totale') > ECART * connue and interets(x) <= TAUX_MAX * connue:
                res.add(x['etiquettes']['dette_totale'])
    return res


def dette_financiere(x, dementies, dettes):
    """{'longue': dette à plus d'un an et sa part à moins d'un an, 'part_ct': cette part, 'courte': emprunts à court terme, 'credit_bail_compris'} ;
    None si la dette est inconnue. x : un exercice de fa.lire_exercices ; dementies : etiquettes_dementies ; dettes : le total des dettes."""
    v, e = x['v'].get, x['etiquettes'].get
    part_ct, courte = court_terme(x)
    paye, plafond = interets(x), dettes or float('inf')
    explique = lambda d: paye <= TAUX_MAX * d
    totale, sorte = v('dette_totale') or 0, e('dette_totale')
    if sorte == COMBINEE:
        totale = max(totale - courte, 0)
    entiere = totale if sorte in ENTIERES or sorte == COMBINEE else 0
    portee, bail = v('dette_portee') or 0, e('dette_lt') in AVEC_CREDIT_BAIL
    lue = v('dette_lt') is not None or bool(totale)
    partielle = not lue

    if v('dette_lt') is not None:
        longue = v('dette_lt') + part_ct
        partielle = e('dette_lt') in PARTIELLES
        if partielle:
            longue = max(longue, totale)
        elif entiere > ECART * longue and sorte not in dementies and (
                # la part à moins d'un an n'est que dans le total (PayPal) ; à côté d'emprunts à court terme, seul le total combiné le prouve
                (v('dette_ct') is None and (sorte == COMBINEE or not courte) and entiere - longue <= (v('passif_ct') or 2 * longue))
                # la dette lue n'explique pas les intérêts, le total si (Vivid Seats)
                or (paye and not explique(longue + courte) and explique(entiere) and entiere <= plafond)):
            longue, bail = entiere, sorte in AVEC_CREDIT_BAIL
    elif totale:
        longue, bail = max(totale, part_ct), sorte in AVEC_CREDIT_BAIL
        if not entiere:  # des obligations seules, à côté du montant de tous les emprunts (Wyndham)
            longue, partielle = max(longue, portee), True
        if part_ct and portee and fa.egal(portee, totale + part_ct, 0.03) and not fa.egal(portee, totale, 0.03):
            longue = totale + part_ct  # le total ne comprend pas la part à moins d'un an, le montant de tous les emprunts le dit (Tesla)
    else:
        longue = part_ct

    # les dettes publiées à part : aucune ne peut dépasser celle qu'on a lue
    ensemble = v(ENSEMBLE) or 0
    convertibles = sum(v(k) or 0 for k in fa.CONVERTIBLES)
    rares = {k: v(k) or 0 for k in fa.DETTES_RARES if k != ENSEMBLE}
    rares['convertibles'] = convertibles + (part_ct if convertibles and not v('ConvertibleDebtCurrent') else 0)
    rare = max(rares, key=rares.get)
    if ECART * (longue + courte) < ensemble <= plafond:
        longue, bail, lue = ensemble - courte, True, True
    elif partielle and ECART * (longue + courte) < rares[rare] <= plafond and explique(rares[rare]):
        longue, lue = rares[rare] - (courte if rare in TOUS_PRETS else 0), True  # NNN REIT ; pas Oportun, dont 268 lus n'expliquent pas 195 d'intérêts
        part_ct = max(part_ct, v('ConvertibleDebtCurrent') or 0)
    # deux dettes qui ne se recouvrent jamais, plus grandes ensemble que la dette lue (Rocket : 14 155 garantis, 10 423 d'obligations ; Dropbox)
    nue, garantie = totale if sorte in SANS_GARANTIE else 0, max(rares['SecuredDebt'], rares['SecuredLongTermDebt'])
    ligne = v('dette_lt') or 0 if e('dette_lt') == 'LongTermLineOfCredit' else 0
    for a, b in ((nue, garantie), (ligne, convertibles)):
        if min(a, b) > NOTABLE and ECART * (longue + courte) < a + b <= plafond:
            return None
    bornes = [nue, *rares.values(), *(v(k) or 0 for k in fa.DETTES_BORNES), (v(fa.LIGNE_DE_CREDIT) or 0) if partielle else 0]
    borne = max((b for b in bornes if b <= plafond), default=0)
    if borne > ECART * (longue + courte) and borne - longue - courte > NOTABLE:
        return None  # Block : 898 de ligne de crédit, et 5 716 d'autres emprunts

    if lue and ensemble and fa.egal(longue + courte, ensemble, 0.002):
        bail = True  # le même montant que l'étiquette qui comprend le crédit-bail (Duke)

    if not lue:
        loue = v('credit_bail') if v('credit_bail') is not None else (v('credit_bail_lt') or 0) + (v('credit_bail_ct') or 0)
        # des intérêts qui comptent, et que ce qu'on a lu n'explique pas
        inexpliques = (paye > max(0.005 * max(v('capitaux_propres') or 0, 0), 0.003 * (dettes or 0))
                       and paye > TAUX_DOUTEUX * (part_ct + courte + loue))
        if part_ct + courte:
            # seulement de la dette à moins d'un an : le reste n'est pas lu (Graco, Deere), sauf si le passif à plus d'un an, sans les loyers,
            # n'a pas la place d'une autre dette
            if (part_ct and ((e('dette_ct') or '').startswith('LongTermDebt') or rares[rare] > NOTABLE)) or inexpliques:
                reste = dettes - v('passif_ct') - (v('loyers_lt') or 0) - (v('credit_bail_lt') or 0) if dettes and v('passif_ct') else None
                if reste is None or reste > 0.1 * dettes:
                    return None
        elif v('interets_nets') is not None and v('hors_interets') is not None:
            if paye:
                return None  # une banque qui paie des intérêts : ses emprunts sont publiés sous d'autres noms
        elif inexpliques:
            return None  # des intérêts sans dette lue (Berkshire Hathaway), que le crédit-bail n'explique pas (Landstar)
    return {'longue': longue, 'part_ct': part_ct, 'courte': courte, 'credit_bail_compris': bail}
