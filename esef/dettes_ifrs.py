"""La dette financière d'un rapport européen (IFRS), à la clôture d'un exercice (28/12/2026).

Jusque-là, une dette qui n'était pas sous l'une des sept étiquettes connues valait zéro : 385 sociétés sur 901, dont Airbus, passaient pour n'avoir
aucune dette, et leur rentabilité du capital était trop belle. Le principe est celui des comptes américains (edgar/dettes.py) : la dette lue tient dans
le total des dettes et explique les intérêts payés ; sinon elle n'est lue qu'en partie, et elle reste inconnue. Un zéro n'est donné que si les
intérêts le confirment.

On lit, dans cet ordre : le total des emprunts ; à défaut, les deux moitiés (à plus d'un an, à moins d'un an), chacune par son total ou par la somme de
ses lignes (banques, obligations, autres emprunts), complétée par les noms propres à la société quand ils sont dans etiquettes-dette.tsv."""
import csv, os, re

ICI = os.path.dirname(os.path.abspath(__file__))
I = 'ifrs-full:'
TOTAL = I + 'Borrowings'
TOTAL_LT = [I + x for x in ('LongtermBorrowings', 'NoncurrentPortionOfNoncurrentBorrowings', 'NoncurrentBorrowings')]
TOTAL_CT = [I + x for x in ('CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings', 'CurrentBorrowings')]
LIGNES_LT = [I + x for x in (
    'NoncurrentPortionOfNoncurrentLoansReceived', 'NoncurrentPortionOfNoncurrentBondsIssued', 'NoncurrentPortionOfNoncurrentNotesAndDebenturesIssued',
    'NoncurrentPortionOfNoncurrentSecuredBankLoansReceived', 'NoncurrentPortionOfNoncurrentUnsecuredBankLoansReceived', 'NoncurrentDebtInstrumentsIssued',
    'NoncurrentPortionOfOtherNoncurrentBorrowings')]
COURTS = I + 'ShorttermBorrowings'  # le total à moins d'un an chez les uns, une ligne à côté des échéances chez les autres
ECHEANCES = I + 'CurrentPortionOfLongtermBorrowings'
LIGNES_CT = [I + x for x in (
    'CurrentLoansReceivedAndCurrentPortionOfNoncurrentLoansReceived',
    'CurrentBondsIssuedAndCurrentPortionOfNoncurrentBondsIssued', 'CurrentNotesAndDebenturesIssuedAndCurrentPortionOfNoncurrentNotesAndDebenturesIssued',
    'CurrentSecuredBankLoansReceivedAndCurrentPortionOfNoncurrentSecuredBankLoansReceived',
    'CurrentUnsecuredBankLoansReceivedAndCurrentPortionOfNoncurrentUnsecuredBankLoansReceived', 'CurrentDebtInstrumentsIssued',
    'OtherCurrentBorrowingsAndCurrentPortionOfOtherNoncurrentBorrowings')]
# des lignes qui peuvent être de la dette ou autre chose (dérivés, loyers, engagements de rachat) : jamais comptées, mais elles disent qu'une moitié manque
DOUTEUSES = {I + 'NoncurrentFinancialLiabilities': 'lt', I + 'OtherNoncurrentFinancialLiabilities': 'lt',
             I + 'CurrentFinancialLiabilities': 'ct', I + 'OtherCurrentFinancialLiabilities': 'ct'}
CONCEPTS = {TOTAL, *TOTAL_LT, *TOTAL_CT, COURTS, ECHEANCES, *LIGNES_LT, *LIGNES_CT, *DOUTEUSES}

with open(os.path.join(ICI, 'etiquettes-dette.tsv'), encoding='utf-8') as f:
    MAISON = {r['etiquette']: (r['sens'], r['loyers'] == '1') for r in csv.DictReader((l for l in f if not l.startswith('#')), delimiter='\t')}
# un nom propre à la société qui parle de dette sans être dans la table : à lire et à classer (il sort dans la liste des étiquettes à classer)
PARLE_DE_DETTE = re.compile(r'Borrow|Bond|Loan|Debt|Notes|Financing|Debenture|Indebted|CreditInst|CreditFac|Interest-?Bearing|CommercialPaper|LiabilitiesToCredit', re.I)
AUTRE_CHOSE = re.compile(r'Receivable|Asset|Derivative|Non-?financial|TradeAnd|LoansAndAdv|LoanAndAdv|Held|Granted|Deposits|Costs?$|HeldForSale|Investment|Tax|Pension|'
                         r'Provision|Equity|Contract|Equivalent|^Net|NonInterest|Insurance|Policyholder|Debtors|Clearing|Reserve|Hedg|Lease|DueFrom|LoansTo|Unutilised|'
                         r'Commitment|Noncontrolling|Circulation|Doubtful|ParticipationNotes|Certificates|Hybrid|Perpetual|InterestBearingSecurities|AcquiredLoan|NetDebt|^Less|FairValue|ProvidedLoans|ConsumerLoans|OtherCurrentDebts|Otherdebts', re.I)
LONG, COURT = re.compile(r'non-?current|long-?term', re.I), re.compile(r'(?<!non)(?<!non-)current|short-?term', re.I)

ECART = 1.08  # au-dessous, ce sont des frais ou des intérêts courus, pas une dette de plus
TAUX_MAX = 0.2  # des intérêts plus grands que cette part de la dette lue : elle n'est lue qu'en partie, ou remboursée dans l'année
TAUX_DOUTEUX = 0.12  # le même doute, quand la dette à plus d'un an n'est pas lue
TAUX_DES_LOYERS = 0.055  # ce que des loyers seuls peuvent coûter en intérêts
PRESQUE = 0.85
egal = lambda a, b, t: abs(a - b) <= t * max(abs(a), abs(b))


def garder(concept):
    """La clé sous laquelle un fait du rapport sert à lire la dette ; None s'il ne sert pas."""
    prefixe, _, nom = (concept or '').partition(':')
    if prefixe == 'ifrs-full':
        return concept if concept in CONCEPTS else None
    if nom in MAISON:
        return f'maison:{nom}'
    return f'aclasser:{nom}' if PARLE_DE_DETTE.search(nom) and not AUTRE_CHOSE.search(nom) else None


def une_fois(lignes):
    """[(étiquette, montant)] → les montants, un emprunt publié sous deux noms compté une seule fois : « emprunts » puis « emprunts bancaires », ou un nom à elle (Apator). Des obligations et d'autres
    emprunts presque égaux (Suominen) sont deux dettes.
    None si les emprunts et les emprunts bancaires sont donnés tous les deux avec des montants différents : les seconds sont peut-être dans les premiers."""
    gardes = []
    for nom, x in lignes:
        if not ('Loan' in nom and any('Loan' in n and egal(x, y, 0.0005) for n, y in gardes)):
            gardes.append((nom, x))
    if any('LoansReceived' in n and 'BankLoans' not in n and n.startswith(I) for n, _ in gardes) and any('BankLoans' in n for n, _ in gardes):
        return None
    return [x for _, x in gardes]


def moitie(total, lignes, loyers, en_lignes, notes=False):
    """(montant, loyers compris) d'une moitié de la dette, d'après son total publié et la somme de ses lignes ; None : on ne sait pas la lire.

    Les deux à la fois : le total est cette somme, ou cette somme et les loyers (Wolters Kluwer) ; une ligne plus grande que lui n'est pas son
    détail, elle s'ajoute, comme quand l'autre moitié n'est publiée que ligne à ligne (en_lignes : Webuild, les banques d'un côté, les obligations de l'autre). notes : les
    lignes viennent aussi des notes (rapports déposés à la SEC), où elles détaillent le total du bilan (ICL)."""
    somme = sum(lignes)
    if total is None or not somme:
        return total if total is not None else somme, False
    if loyers and egal(total, somme + loyers, 0.01) and not egal(total, somme, 0.005):
        return total, True
    if PRESQUE * total <= somme <= 1.005 * total or somme <= (ECART - 1) * total:
        return total, False  # presque tout le total : c'est son détail ; presque rien : l'un ou l'autre, sans effet
    if notes and somme <= total:
        return total, False
    if en_lignes or (len(lignes) == 1 and somme > total):
        return total + somme, False
    return None


def lire(valeurs, grandeurs, dettes, notes=False):
    """{'lt', 'ct', 'loyers_compris'} (montants ; 'lt' None si seul le total est publié, alors 'totale'), ou None : dette inconnue.

    valeurs : {clé de garder(): montant à la clôture} ; grandeurs : celles de l'exercice (intérêts, loyers, capitaux propres) ; dettes : leur total."""
    v, g = {k: x for k, x in valeurs.items() if x}, grandeurs.get
    paye = abs(g('interets')) if g('interets') is not None else None
    frais = max((abs(x) for x in (g('interets'), g('frais_financiers')) if x is not None), default=None)  # le plus grand des deux : pour prouver un zéro
    loyers = g('loyers') if g('loyers') is not None else (g('loyers_lt') or 0) + (g('loyers_ct') or 0)
    notable = max(0.005 * max(g('capitaux_propres') or 0, 0), 0.003 * (dettes or 0))
    maison = {s: [(k, x, MAISON[k[7:]][1]) for k, x in v.items() if k.startswith('maison:') and MAISON[k[7:]][0] == s] for s in ('lt', 'ct')}
    premier = lambda noms: next((valeurs[k] for k in noms if valeurs.get(k) is not None), None)
    lignes_lt, lignes_ct = (une_fois([(k, v[k]) for k in connues if k in v] + [(k, x) for k, x, _ in maison[s]]) for s, connues in (('lt', LIGNES_LT), ('ct', LIGNES_CT)))
    total_lt, total_ct, echeances = premier(TOTAL_LT), premier(TOTAL_CT), None
    if total_ct is None:
        total_ct, echeances = valeurs.get(COURTS), valeurs.get(ECHEANCES)
    total = valeurs.get(TOTAL)
    if total is not None and (total_lt or 0) > 1.02 * total:
        total = None  # un total plus petit que sa moitié n'est pas le total (JBS)
    lt = ct = None
    compris = any(b for s in maison.values() for _, _, b in s)
    if total is None and (lignes_lt is None or lignes_ct is None):
        return None
    if total is None and (total_lt is not None or lignes_lt):
        m = moitie(total_lt, lignes_lt, g('loyers_lt'), total_ct is None and bool(lignes_ct), notes)
        if m is None:
            return None
        lt, compris = m[0], compris or m[1]
    if total is None and (total_ct is not None or lignes_ct or echeances is not None):
        m = moitie(total_ct, lignes_ct, g('loyers_ct'), total_lt is None and bool(lignes_lt), notes)
        if m is None:
            return None
        ct, compris = (m[0] or 0) + (echeances or 0), compris or m[1]
    if total is not None:
        lue = {'lt': total_lt, 'ct': None if total_lt is None else max(total - total_lt, 0), 'totale': total}
        compris = False
    elif lt is None and ct is None:
        # zéro : un bilan rangé en courant et non courant (ni banque ni assurance), des intérêts négligeables ou que les loyers expliquent, et aucune
        # ligne douteuse (Amplifon : ses emprunts sont sous « passifs financiers non courants »)
        if frais is None or not dettes or g('actif_ct') is None or frais > max(0.001 * max(g('capitaux_propres') or 0, 0), 0.0015 * dettes, 0.01 * (g('exploitation') or 0), TAUX_DES_LOYERS * loyers):
            return None
        if sum(y for k, y in v.items() if k in DOUTEUSES or k.startswith('aclasser:')) > 0.03 * dettes:
            return None
        return {'lt': 0, 'ct': 0, 'totale': 0, 'loyers_compris': False}
    else:
        lue = {'lt': lt or 0, 'ct': ct or 0, 'totale': (lt or 0) + (ct or 0)}
        # une moitié sans étiquette connue : une ligne douteuse assez grande la remplace peut-être
        for sens, x in (('lt', lt), ('ct', ct)):
            if x is None:
                autres = [y for k, y in v.items() if DOUTEUSES.get(k) == sens or k.startswith('aclasser:') and (LONG if sens == 'lt' else COURT).search(k)]
                if max(autres, default=0) > max((ECART - 1) * lue['totale'], 0.002 * (dettes or 0)):
                    return None
        if lt is None and (paye is None or paye > notable) and (paye or 0) > TAUX_DOUTEUX * (lue['totale'] + loyers):
            return None
    if dettes and lue['totale'] > dettes * 1.001:
        return None
    if max((x for k, x in v.items() if k.startswith('aclasser:')), default=0) > max((ECART - 1) * lue['totale'], 0.02 * (dettes or 0)):
        return None  # une ligne qui parle de dette, assez grande et pas encore classée (Grand City Properties : ses obligations)
    if paye and paye > notable and paye > TAUX_MAX * (lue['totale'] + (0 if compris else loyers)):
        return None  # des intérêts trop grands pour la dette lue : elle n'est lue qu'en partie
    return {**lue, 'loyers_compris': compris}
