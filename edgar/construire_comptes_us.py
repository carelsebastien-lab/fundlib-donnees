"""Comptes annuels des sociétés cotées aux États-Unis (NYSE, Nasdaq), tirés de SEC EDGAR.

Source : « companyfacts.zip » (https://www.sec.gov/edgar/sec-api-documentation), l'archive que la SEC refait chaque nuit : tous les
faits balisés de toutes les sociétés, avec le document dont chacun vient. Une seule demande. Données publiques. La lecture, rapport par
rapport, est dans faits_annuels.py.

Sortie : comptes-us.json, par société et par exercice (six au plus) : ROIC, ROE, marges, croissance, dette ÷ capitaux propres,
liquidité, dilution, distribution ; couverture du fonds de roulement ; croissances sur 5 et 10 ans, années de perte ; montants du
bilan et de l'exercice (millions de dollars) et nombre d'actions. Des constats chiffrés, jamais un conseil. Tous les exercices lus vont
dans l'historique (historique/decouper.py).

    python3 edgar/construire_comptes_us.py [dossier_cache]
"""
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ProcessPoolExecutor
from datetime import date

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)
from comptes_communs import (COUVERTURE, GARDEES, HISTORIQUE, METHODES, MONTANTS, RESULTATS, bilan, borne, ecrire_historique,  # noqa: E402
                             ecrire_manques, historique, manques_ligne, methodes, resultats)
import faits_annuels as fa  # noqa: E402

CACHE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(RACINE, '.cache')
UA = ' '.join((os.environ.get('EDGAR_UA') or '').split()) or 'Fundlib fundlib-donnees (github.com/carelsebastien-lab/fundlib-donnees)'
ARCHIVE = 'https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip'
BOURSES = {'NYSE', 'Nasdaq'}
AN = date.today().year
# Codes de l'appli, dans l'ordre du fichier, avec les bornes au-delà desquelles un chiffre est écarté.
CODES = [('roic', -1, 3), ('roe', -1, 3), ('marge', -1, 1), ('marge_brute', -1, 1), ('marge_ebitda', -1, 1),
         ('marge_fcf', -1, 1), ('croissance', -0.9, 3), ('dette', 0, 50), ('liquidite', 0, 50),
         ('dilution', -0.5, 0.5), ('distribution', 0, 3)]
COLONNES = (['fin_exercice'] + [c for c, _, _ in CODES] + [COUVERTURE[0]] + [c for c, _, _ in HISTORIQUE] + MONTANTS + METHODES + RESULTATS)

# Un changement de numéro que les chiffres ne prouvent pas seuls, vérifié dans les rapports : Alphabet a succédé à Google en octobre 2015
# (résultat des activités poursuivies republié).
SUCCESSIONS = {1652044: 1288776}
# … et l'inverse : Kraft Heinz a republié les comptes de Kraft, mais les siens suivent Heinz, l'acquéreur.
PAS_UNE_SUITE = {(1637459, 1545158)}


# Un fonds coté (or, pétrole, devises) dépose un 10-K, mais n'a ni ventes ni activité : pas de fiche de société.
FONDS = re.compile(r'\b(funds?|etfs?|etns?|ishares|currencyshares|proshares|teucrium|grayscale)\b'
                   r'|\b(gold|silver|platinum|palladium|bitcoin|ether|ethereum|solana) (mini )?trust\b', re.I)


# --- Télécharger ---------------------------------------------------------------------------------------------------------

def telecharger(url, nom):
    """Le chemin du fichier, demandé une seule fois par passage ; une coupure ou une panne passagère du serveur se réessaie."""
    chemin = os.path.join(CACHE, nom)
    if os.path.exists(chemin):
        return chemin
    os.makedirs(CACHE, exist_ok=True)
    for essai in range(6):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Encoding': 'identity'})
            with urllib.request.urlopen(req, timeout=120) as r:
                attendu, recu = int(r.headers.get('Content-Length') or 0), 0
                with open(chemin + '.partiel', 'wb') as f:
                    while bloc := r.read(1 << 20):
                        f.write(bloc)
                        recu += len(bloc)
            if attendu and recu != attendu:
                raise ConnectionError(f'{recu} octets reçus sur {attendu}')
            os.replace(chemin + '.partiel', chemin)
            return chemin
        except (OSError, http.client.HTTPException) as e:  # OSError : panne du serveur, coupure, délai, erreur de chiffrement
            code = getattr(e, 'code', None)
            if essai == 5 or (code is not None and code != 429 and code < 500):
                raise
            print(f'{nom} : {e}, nouvel essai dans {30 * (essai + 1)} s', flush=True)
            time.sleep(30 * (essai + 1))


def cotees():
    """([cik, nom, symbole, bourse], …) : toutes les sociétés que la SEC relie à un symbole."""
    with open(telecharger('https://www.sec.gov/files/company_tickers_exchange.json', 'company_tickers_exchange.json')) as f:
        return json.load(f)['data']


class Archive:
    """L'archive des faits : une société à la demande, ou toutes, sur tous les processeurs."""

    def __init__(self, chemin):
        self.chemin, self.zip = chemin, zipfile.ZipFile(chemin)

    def societe(self, cik):
        """(nom, rapports annuels) ; (None, {}) si elle n'a rien déposé de balisé."""
        try:
            d = json.loads(self.zip.read(f'CIK{cik:010d}.json'))
        except KeyError:
            return None, {}
        return d.get('entityName') or '', fa.rapports(d)

    def toutes(self, siennes):
        """(cik, nom, exercices) de chaque société de `siennes` ({cik: symbole}) ; (cik, nom, marques) des autres (fa.marques, pour les anciens numéros)."""
        ciks = sorted(int(n[3:13]) for n in self.zip.namelist() if re.fullmatch(r'CIK\d{10}\.json', n))
        lots = [ciks[i:i + 100] for i in range(0, len(ciks), 100)]
        with ProcessPoolExecutor(initializer=_ouvrir, initargs=(self.chemin, siennes)) as ex:
            for resultat in ex.map(_lire_lot, lots):
                yield from resultat


def _ouvrir(chemin, siennes):
    global _ARCHIVE, _SIENNES
    _ARCHIVE, _SIENNES = Archive(chemin), siennes


def _lire_lot(ciks):
    res = []
    for cik in ciks:
        nom, raps = _ARCHIVE.societe(cik)
        dire = lambda raison, depots: print(f'écarté : {_SIENNES[cik]} (CIK {cik}, {nom}), {raison}, rapports du {", ".join(depots)}', flush=True)
        exos = fa.lire_exercices(raps, dire=dire if cik in _SIENNES else None)
        if exos:
            res.append((cik, nom, exos if cik in _SIENNES else fa.marques(exos)))
    return res


# --- Calculer ------------------------------------------------------------------------------------------------------------

DETTE_ENTIERE = ('LongTermDebt', 'DebtInstrumentCarryingAmount')  # part à moins d'un an comprise


def emprunts_a_court_terme(v):
    return v('emprunts_ct') if v('emprunts_ct') is not None else (v('papier_commercial') or 0) + (v('autres_emprunts_ct') or 0)


def totaux_de_dette_dementis(exos):
    """Les étiquettes de dette totale qui, un autre exercice, dépassent la dette à long terme et tous les emprunts à court terme connus :
    la société y met autre chose, comme les intérêts à venir (Netflix, Roblox)."""
    res = set()
    for x in exos:
        v = x['v'].get
        court = (v('dette_ct') or 0) + emprunts_a_court_terme(v)
        if v('dette_lt') and v('dette_totale') and court and v('dette_totale') > 1.08 * (v('dette_lt') + court):
            res.add(x['etiquettes']['dette_totale'])
    return res


def lignes_societe(exos):
    """Une ligne de COLONNES par exercice (fa.lire_exercices)."""
    dementis = totaux_de_dette_dementis(exos)
    serie, facteurs = {}, {}
    for x in exos:
        v = x['v'].get
        fcf = v('flux_exploitation') - v('investissements') if v('flux_exploitation') is not None and v('investissements') is not None else None
        serie[x['rang']] = {'ca': v('ca'), 'net': v('net'), 'fcf': fcf}
        facteurs[x['rang']] = x['croissance']
    lignes, grand = [], {}
    for x in exos:
        an, v = x['rang'], x['v'].get
        ca, net, expl, cp, fcf = v('ca'), v('net'), v('exploitation'), v('capitaux_propres'), serie[an]['fcf']
        brut = v('brut') if v('brut') is not None else (ca - v('cout_ventes') if ca is not None and v('cout_ventes') is not None else None)
        dettes = v('dettes_totales')
        if dettes is None and v('passif_total') is not None and v('capitaux_totaux') is not None:
            dettes = v('passif_total') - v('capitaux_totaux')
        courte = emprunts_a_court_terme(v)
        totale, part_ct = v('dette_totale') or 0, v('dette_ct') or 0
        if v('dette_lt') is not None:
            longue = v('dette_lt') + part_ct
            if x['etiquettes']['dette_lt'] in ('LongTermLineOfCredit', 'LongTermNotesPayable'):
                longue = max(longue, totale)  # une partie de la dette seulement
            elif v('dette_ct') is None and x['etiquettes'].get('dette_totale') not in dementis:
                # la part à moins d'un an n'est que dans le total : tous les emprunts (Goldman Sachs), ou la dette à long terme d'une société
                # sans emprunt à court terme (PayPal)
                e = x['etiquettes'].get('dette_totale')
                entiere = totale - courte if e == 'DebtLongtermAndShorttermCombinedAmount' else totale if e in DETTE_ENTIERE and not courte else 0
                if entiere > 1.08 * longue and entiere - longue <= (v('passif_ct') or 2 * longue):  # au-delà, une erreur d'échelle (Verastem)
                    longue = entiere
        elif totale:
            longue = max(totale, part_ct)  # la dette totale comprend la part à moins d'un an…
            if x['etiquettes']['dette_totale'] not in (*DETTE_ENTIERE, 'DebtLongtermAndShorttermCombinedAmount'):
                longue = max(longue, v('dette_portee') or 0)  # des obligations seules, à côté du montant de tous les emprunts (Wyndham)
            if part_ct and v('dette_portee') and fa.egal(v('dette_portee'), totale + part_ct, 0.03) and not fa.egal(v('dette_portee'), totale, 0.03):
                longue = totale + part_ct  # … sauf quand le montant total des emprunts dit le contraire (Tesla)
        else:
            longue, interets = part_ct, v('interets_payes') or 0
            rare = max([v(e) or 0 for e in fa.DETTES_RARES] + [sum(v(e) or 0 for e in fa.CONVERTIBLES)])
            if part_ct + courte < rare <= (dettes or rare) and interets <= 0.2 * rare:
                longue = rare - courte  # une étiquette moins courante, si elle explique les intérêts payés (NNN REIT ; pas Oportun)
                part_ct = max(part_ct, v('ConvertibleDebtCurrent') or 0)
            elif part_ct and x['etiquettes']['dette_ct'].startswith('LongTermDebt'):
                # seule la part à moins d'un an d'une dette à long terme : le reste n'est pas lu, la dette est inconnue (Pilgrim's Pride),
                # sauf si le passif à plus d'un an, sans les loyers, n'a pas la place d'une autre dette
                reste = dettes - v('passif_ct') - (v('loyers_lt') or 0) - (v('credit_bail_lt') or 0) if dettes and v('passif_ct') else None
                if reste is None or reste > 0.1 * dettes:
                    longue = None
            elif not part_ct and not courte and not v('interets_nets') and interets > 0.005 * max(cp or 0, 0):
                longue = None  # des intérêts payés (hors banques) sans aucune dette lue : elle est publiée autrement (General Motors)
        loyers = v('loyers') if v('loyers') is not None else (v('loyers_lt') or 0) + (v('loyers_ct') or 0)
        bail = v('credit_bail') if v('credit_bail') is not None else (v('credit_bail_lt') or 0) + (v('credit_bail_ct') or 0)
        if x['etiquettes'].get('dette_lt') == 'LongTermDebtAndCapitalLeaseObligations' or longue and longue + courte == v('DebtAndCapitalLeaseObligations'):
            bail = 0  # déjà compris dans la dette
        taux = v('impot') / v('avant_impot') if v('impot') is not None and v('avant_impot') else None
        taux = min(max(taux, 0), 0.5) if taux is not None else 0.21
        # sans les loyers ; capitaux propres non lus : pas de capital investi, pas de ROIC (rien n'est deviné)
        capital = cp + longue + courte - (v('tresorerie') or 0) if cp is not None and longue is not None else 0
        # bilan : actif net tangible, net-net, trésorerie nette (les cours sont dans l'appli)
        goodwill, inc = v('goodwill'), v('incorporels')
        if inc is None:
            fini, indefini = v('incorporels_fini'), v('incorporels_indefini')
            if indefini is None:
                morceaux = [m for k in ('incorporels_marques', 'incorporels_franchises', 'incorporels_licences') if (m := v(k)) is not None]
                indefini = sum(morceaux) if morceaux else None
            if fini is None:
                fini = v('incorporels_autres')
            if fini is not None or indefini is not None:
                inc = (fini or 0) + (indefini or 0)
        if goodwill is None and inc is None and v('incorporels_et_ecart') is not None:
            goodwill = v('incorporels_et_ecart')
        if v('treso_et_placements') is not None:
            treso = v('treso_et_placements')
        else:
            treso = v('tresorerie') + (v('placements') or 0) if v('tresorerie') is not None else None
            if treso and x['etiquettes']['tresorerie'].startswith('CashCash') and (v('actif_total') or 0) > 1e10 and treso > v('actif_total') / 2:
                treso = None  # les dépôts de garantie des clients d'une chambre de compensation (ICE), pas sa trésorerie
        dette_lt = None if longue is None else v('dette_lt') if v('dette_lt') is not None else max(longue - part_ct, 0)
        couverture, montants = bilan(cp, goodwill, inc, v('actif_ct'), v('passif_ct'), dettes, treso, longue + courte + bail if longue is not None else None, dette_lt, v('actions'))
        if longue is None:
            couverture = None  # « pas de dette à long terme publiée » serait faux
        r = {
            'roic': expl * (1 - taux) / capital if expl is not None and capital > 0 else None,
            'roe': net / cp if net is not None and cp and cp > 0 else None,
            'marge': net / ca if net is not None and ca else None,
            'marge_brute': brut / ca if brut is not None and ca else None,
            'marge_ebitda': (expl + v('amortissements')) / ca if expl is not None and v('amortissements') is not None and ca else None,
            'marge_fcf': fcf / ca if fcf is not None and ca else None,
            'croissance': x['croissance'] - 1 if x['croissance'] is not None and ca else None,
            'dette': (longue + courte + loyers + bail) / cp if cp and cp > 0 and longue is not None else None,
            'liquidite': v('actif_ct') / v('passif_ct') if v('actif_ct') and v('passif_ct') else None,
            'dilution': v('actions') / x['actions_avant'] - 1 if v('actions') and x['actions_avant'] else None,
            'distribution': abs(v('dividendes')) / net if v('dividendes') is not None and net and net > 0 else None,
        }
        valeurs = [borne(r[code], lo, hi) for code, lo, hi in CODES]
        passe = historique(serie, an)
        for i, n in ((0, 5), (1, 10)):  # ca_5 et ca_10 : d'une année à l'autre dans un même rapport, un retraitement ne fait pas de fausse croissance
            suite = [facteurs.get(an - k) for k in range(n)]
            if all(f is not None and f > 0 for f in suite) and passe[i] is not None:
                produit = 1.0
                for f in suite:
                    produit *= f
                passe[i] = borne(produit ** (1 / n) - 1, HISTORIQUE[i][1], HISTORIQUE[i][2])
        g = {'actif': v('actif_total') if v('actif_total') is not None else v('passif_total'), 'net': net, 'cfo': v('flux_exploitation'),
             'ca': ca, 'brut': brut, 'dette_lt': dette_lt, 'actif_ct': v('actif_ct'), 'passif_ct': v('passif_ct'), 'actions': v('actions'),
             'reserves': v('reserves'), 'ebit': expl, 'immo': v('immobilisations'), 'treso': treso, 'dette_ct': courte + (v('dette_ct') or 0)}
        avant = dict(grand.get(an - 1) or {})
        if avant and x['actions_avant']:
            avant['actions'] = x['actions_avant']  # à la même échelle : une division d'actions n'est pas une émission
        lignes.append([x['fin']] + valeurs + [couverture] + passe + montants + methodes(g, avant, grand.get(an - 2)) + resultats(ca, fcf))
        grand[an] = g
    return lignes


# --- Assembler -----------------------------------------------------------------------------------------------------------

def nom_court(n):
    mots = [m for m in ''.join(c if c.isalnum() else ' ' for c in n.lower()).split()
            if m not in ('inc', 'corp', 'corporation', 'co', 'company', 'holdings', 'holding', 'ltd', 'limited', 'plc', 'llc', 'sa', 'nv', 'ag', 'group', 'the', 'new')]
    return ''.join(mots)


def commandite(n):
    return bool(re.search(r'\bl\.?\s?p\.?$', n.strip().lower()))  # « L.P. » : la société de tête n'est pas l'entreprise


def anciens_numeros(cik, exos, nom, sans_symbole, par_marque, archive):
    """Les numéros sous lesquels la société publiait avant, du plus récent au plus ancien : [(numéro, nom, rapports)]. sans_symbole :
    {numéro: (nom, marques)} ; par_marque : {(fin, marque): numéros} (fa.marques). La preuve est dans fa.suite_de."""
    suite, vus = [], {cik}
    while len(suite) < 3:
        possibles = {c for f, marques in fa.marques(exos).items() for m in marques for c in par_marque.get((f, m), ())}
        impose = SUCCESSIONS.get(cik) if not suite else None
        trouves = []
        for c in sorted((possibles | ({impose} if impose else set())) - vus):
            if (cik, c) in PAS_UNE_SUITE:
                continue
            nom_c, raps_c = archive.societe(c)
            lus = fa.lire_exercices(raps_c)
            if lus and (c == impose or fa.suite_de(exos, lus, nom_court(nom_c) == nom_court(nom))):
                trouves.append((sum(1 for x in lus if x['fin'] < exos[0]['fin']), c, nom_c, raps_c, lus))
        if not trouves:
            break
        _, c, nom_c, raps_c, exos = max(trouves, key=lambda t: t[:2])
        suite.append((c, nom_c, raps_c))
        vus.add(c)
    return suite


def verifier(chemin, sortie):
    """Arrête le robot si les comptes se vident par rapport à ceux déjà publiés : plus de 2 % de sociétés en moins, ou une colonne remplie
    5 points de moins souvent. FORCER=1 passe outre, après lecture du message."""
    if not os.path.exists(chemin):
        return
    with open(chemin) as f:
        publie = json.load(f)
    avant = {s: v for s, v in publie['societes'].items() if not v.get('etranger')}
    if not avant:
        return

    def rempli(societes, colonnes, c):
        lignes = [l for v in societes.values() for l in v['exercices']]
        return sum(l[colonnes.index(c)] is not None for l in lignes) / max(len(lignes), 1)
    alertes = [f'{len(sortie)} sociétés au lieu de {len(avant)}'] if len(sortie) < 0.98 * len(avant) else []
    for c in publie['colonnes'][1:]:
        a, b = rempli(avant, publie['colonnes'], c), rempli(sortie, COLONNES, c) if c in COLONNES else 0
        if b < a - 0.05:
            alertes.append(f'{c} rempli à {b:.0%} au lieu de {a:.0%}')
    if alertes:
        print('Les comptes se vident : ' + ' ; '.join(alertes), flush=True)
        if os.environ.get('FORCER') != '1':
            raise SystemExit('comptes-us.json n\'est pas remplacé (FORCER=1 pour passer outre)')


def main():
    bourse = cotees()
    societes, autres = {}, {}
    for cik, nom, symbole, place in bourse:
        if place not in BOURSES:
            continue
        if cik not in societes:
            societes[cik] = (symbole, nom)
        elif symbole != societes[cik][0]:
            autres.setdefault(cik, []).append(symbole)  # autre catégorie d'actions (GOOG pour GOOGL…)
    archive = Archive(telecharger(ARCHIVE, 'companyfacts.zip'))
    symboles = {ligne[0] for ligne in bourse}
    lus, sans_symbole = {}, {}
    for cik, nom, contenu in archive.toutes({c: s for c, (s, _) in societes.items()}):
        if cik in societes:
            lus[cik] = (nom, contenu)
        elif cik not in symboles:
            sans_symbole[cik] = (nom, contenu)
    print(f'{len(lus)} sociétés cotées et {len(sans_symbole)} sans symbole ont des comptes annuels ({time.strftime("%H:%M:%S")})', flush=True)
    a_des_ventes = lambda exos: any('ca' in x['v'] for x in exos)

    # Une société sans comptes sous son numéro actuel : ceux du seul numéro sans symbole de même nom, s'il publie encore.
    par_nom, par_marque = {}, {}
    for cik, (nom, marques) in sans_symbole.items():
        if marques and max(marques) >= f'{AN - 1}-01-01' and not commandite(nom):
            par_nom.setdefault(nom_court(nom), []).append(cik)
        for f, siennes in marques.items():
            for m in siennes:
                par_marque.setdefault((f, m), set()).add(cik)
    remplacement = {}
    for cik, (_, nom) in societes.items():
        if cik in lus and any('ca' in x['v'] and x['rang'] >= AN - 11 for x in lus[cik][1]):
            continue
        anciens = par_nom.get(nom_court(nom), [])
        if len(anciens) == 1 and nom_court(nom) and not commandite(nom):
            remplacement[cik] = anciens[0]
            nom_c, raps = archive.societe(anciens[0])
            lus[cik] = (nom_c, fa.lire_exercices(raps))

    sortie, manques, tout, repris = {}, {}, {}, 0
    for cik_cote, (symbole, nom) in societes.items():
        cik = remplacement.get(cik_cote, cik_cote)
        nom_lu, exos = lus.get(cik_cote, (nom, []))
        if exos and a_des_ventes(exos):
            suite = anciens_numeros(cik, exos, nom_lu, sans_symbole, par_marque, archive)
            if suite:
                ensemble = fa.lire_exercices(archive.societe(cik)[1], *(r for _, _, r in reversed(suite)))
                de_plus = sum(1 for x in ensemble if x['fin'] < exos[0]['fin'])
                if de_plus and len(ensemble) > len(exos):
                    exos = ensemble
                    repris += 1
                    print(f'ancien numéro : {symbole} (CIK {cik}, {nom}) reprend {de_plus} exercices de '
                          + ' puis '.join(f'{c} ({n})' for c, n, _ in suite), flush=True)
        # plus aucun compte depuis longtemps, ou jamais de ventes (une coquille) : pas de comptes à montrer
        if not exos or not a_des_ventes(exos) or exos[-1]['rang'] < AN - 7 or FONDS.search(nom):
            manques[symbole] = {'nom': nom, 'raison': 'sans_comptes'}
            continue
        lignes = lignes_societe(exos)
        publiees = [l for l, x in zip(lignes, exos) if x['rang'] >= AN - 7][-GARDEES:]
        if manques_ligne(COLONNES, publiees[-1]):
            manques[symbole] = {'nom': nom, 'raison': 'incomplet', 'manque': manques_ligne(COLONNES, publiees[-1])}
        sortie[symbole] = {'nom': nom, 'cik': cik_cote, 'devise': 'USD', 'exercices': publiees}
        if cik_cote in autres:
            sortie[symbole]['autres'] = autres[cik_cote]
        if cik != cik_cote:
            sortie[symbole]['ancien_cik'] = cik
        tout[symbole] = dict(sortie[symbole], exercices=lignes)

    chemin = os.path.join(RACINE, 'comptes-us.json')
    verifier(chemin, sortie)
    with open(chemin, 'w') as f:
        json.dump({'source': 'SEC EDGAR, comptes annuels publics (10-K), companyfacts XBRL', 'prepare_le': date.today().isoformat(),
                   'colonnes': COLONNES, 'societes': dict(sorted(sortie.items()))}, f, ensure_ascii=False, separators=(',', ':'))
    ecrire_historique(RACINE, COLONNES, tout)
    print(f'{len(sortie)} sociétés, {os.path.getsize(chemin) / 1e6:.1f} Mo, {sum(len(t["exercices"]) for t in tout.values())} exercices dans '
          f'l\'historique, {len(remplacement)} numéros remplacés, {repris} anciens numéros repris')
    ecrire_manques(os.path.join(RACINE, 'manques-us.json'), 'SEC EDGAR (companyfacts XBRL)', manques)
    print(f'{len(manques)} sociétés avec des manques (manques-us.json)')


if __name__ == '__main__':
    main()
