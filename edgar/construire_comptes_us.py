"""Comptes annuels des sociétés cotées aux États-Unis (NYSE, Nasdaq), tirés de SEC EDGAR.

Source : « companyfacts.zip » (https://www.sec.gov/edgar/sec-api-documentation), l'archive que la SEC refait chaque nuit : tous les
faits balisés de toutes les sociétés, avec le document dont chacun vient. Une seule demande. Données publiques. La lecture, rapport par
rapport, est dans faits_annuels.py.

Sortie : comptes-us.json, par société et par exercice (six au plus) : ROIC, ROE, marges, croissance, dette ÷ capitaux propres,
liquidité, dilution, distribution ; couverture du fonds de roulement ; croissances sur 5 et 10 ans, années de perte ; montants du
bilan et de l'exercice (millions de la monnaie des comptes, le champ « devise » : des dollars d'ordinaire, voir
fa.monnaie_des_comptes) et nombre d'actions. Des constats chiffrés, jamais un conseil. Tous les exercices lus vont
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
from datetime import date, timedelta

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)
from comptes_communs import (COUVERTURE, GARDEES, HISTORIQUE, METHODES, MONTANTS, RESULTATS, bilan, borne, dans_ses_bornes, ecarter,  # noqa: E402
                             ecrire_historique, ecrire_manques, flux_libre, historique, manques_ligne, methodes, resultats)
import faits_annuels as fa  # noqa: E402
from raisons import RAISONS, raisons_des_vides  # noqa: E402
from dettes import COMBINEE, ENSEMBLE, dette_financiere, etiquettes_dementies  # noqa: E402

CACHE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(RACINE, '.cache')
UA = ' '.join((os.environ.get('EDGAR_UA') or '').split()) or 'Fundlib fundlib-donnees (github.com/carelsebastien-lab/fundlib-donnees)'
ARCHIVE = 'https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip'
BOURSES = {'NYSE', 'Nasdaq'}
# Le jour du passage, d'où se comptent les limites d'âge ; AUJOURDHUI=2027-01-01 le remplace, pour rejouer un passage à une autre date.
JOUR = date.fromisoformat(os.environ.get('AUJOURDHUI') or date.today().isoformat())
# Codes de l'appli, dans l'ordre du fichier, avec les bornes au-delà desquelles un chiffre est écarté (sauf AU_MOINS, dans comptes_communs).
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


# --- Les âges -------------------------------------------------------------------------------------------------------------
# Comptés depuis le jour du passage, jamais en années du calendrier : au 1er janvier 2027, « l'an dernier » changeait d'un coup, et
# des sociétés qui avaient déposé leur rapport annuel dans les délais sortaient (XOM). Chaque durée est celle que l'ancienne règle
# donnait au 31 décembre : ce jour-là, rien ne change.

def il_y_a(ans):
    """Le même jour, `ans` années plus tôt (le 29 février devient le 28)."""
    return JOUR.replace(year=JOUR.year - ans, day=28 if (JOUR.month, JOUR.day) == (2, 29) else JOUR.day)


def recent(fin, ans):
    """L'exercice clos le `fin` a moins de `ans` années ; 15 jours de tolérance, comme fa.rang (close début janvier : l'année finie)."""
    return date.fromisoformat(fin) - timedelta(days=15) > il_y_a(ans)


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

    def societe(self, cik, monnaie=None):
        """(nom, rapports annuels) ; (None, {}) si elle n'a rien déposé de balisé. Les rapports sont dans la monnaie des comptes ; monnaie :
        celle qu'il faut pour un ancien numéro."""
        nom, raps, _ = self.lire(cik, monnaie)
        return nom, raps

    def lire(self, cik, imposee=None):
        """(nom, rapports annuels, monnaie des comptes) ; monnaie None : elle n'est pas prouvée, rien n'est lu."""
        try:
            d = json.loads(self.zip.read(f'CIK{cik:010d}.json'))
        except KeyError:
            return None, {}, imposee or 'USD'
        nom = d.get('entityName') or ''
        monnaie, seulement = fa.monnaie_des_comptes(d, imposee)
        if imposee is None and (monnaie != 'USD' or seulement is not None):
            # La règle ne vaut que pour des comptes publiés d'après ces dollars. Une lecture en dollars vide ou arrêtée depuis trois ans
            # reste telle quelle : la société est lue par construire_comptes_etrangers.py, qui remplace alors la ligne (même seuil).
            dollars = fa.rapports(d)
            exos = fa.lire_exercices(dollars)
            if sans_comptes(nom, exos) or not recent(exos[-1]['fin'], 3):
                return nom, dollars, 'USD'
        return nom, fa.rapports(d, monnaie, seulement), monnaie

    def toutes(self, siennes):
        """(cik, nom, exercices, monnaie) de chaque société de `siennes` ({cik: symbole}) ; (cik, nom, marques, monnaie) des autres (fa.marques, pour
        les anciens numéros). Une société de `siennes` dont la monnaie n'est pas prouvée vient sans exercice, avec la monnaie None."""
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
        nom, raps, monnaie = _ARCHIVE.lire(cik)
        dire = lambda raison, depots: print(f'écarté : {_SIENNES[cik]} (CIK {cik}, {nom}), {raison}, rapports du {", ".join(depots)}', flush=True)
        exos = fa.lire_exercices(raps, dire=dire if cik in _SIENNES else None)
        if exos or (monnaie is None and cik in _SIENNES):
            res.append((cik, nom, exos if cik in _SIENNES else fa.marques(exos), monnaie))
    return res


# --- Calculer ------------------------------------------------------------------------------------------------------------

def total_de_dette(d, bail):
    return d['longue'] + d['courte'] + (0 if d['credit_bail_compris'] else bail)


def dette_changee(x, d, bail, dementies, dettes):
    """Vrai si les montants écrits en dollars seulement (au cours du rapport) changent la dette calculée de plus de 2 % (LI 2022 : une ligne
    de crédit déjà dans le total ne change rien)."""
    v, etiquettes = dict(x['v']), dict(x['etiquettes'])
    for e, montant in x['v']['dette_incomplete'].items():
        for g, liste in fa.INSTANT.items():
            if e in liste and (g not in v or etiquettes[g] in liste and liste.index(e) < liste.index(etiquettes[g])):
                v[g], etiquettes[g] = montant, e
    avec = dette_financiere({**x, 'v': v, 'etiquettes': etiquettes}, dementies, dettes)
    loue = v['credit_bail'] if 'credit_bail' in v else v.get('credit_bail_lt', 0) + v.get('credit_bail_ct', 0)
    return avec is None or not fa.egal(total_de_dette(avec, loue), total_de_dette(d, bail), 0.02)


def dette_prouvee(x, d, loyers, bail, dementies, dettes):
    """(dette, loyers, crédit-bail) d'un exercice de comptes convertis, sans ce qui n'est pas prouvé. Un total de loyers ou de crédit-bail plus
    petit que ses deux parts se contredit : les parts de loyers valent si les biens loués du bilan les confirment, sinon rien. Un zéro de
    dette n'est publié que s'il est lu, ou si le bilan de la clôture est là sans aucune dette sous un autre nom."""
    v = x['v'].get
    contredit = lambda total, lt, ct: v(total) is not None and v(lt) is not None and v(ct) is not None and v(lt) + v(ct) > 1.02 * v(total)
    if v('dette_incomplete') and d and (x['etiquettes'].get('dette_totale') != COMBINEE or dette_changee(x, d, bail, dementies, dettes)):
        return None, loyers, bail  # une dette écrite en dollars seulement, et pas de total de toute la dette qui la couvre
    if contredit('credit_bail', 'credit_bail_lt', 'credit_bail_ct'):
        return None, loyers, bail
    if contredit('loyers', 'loyers_lt', 'loyers_ct'):
        parts = v('loyers_lt') + v('loyers_ct')
        if not (v('biens_loues') and 0.6 < parts / v('biens_loues') < 1.6):
            return None, loyers, bail
        loyers = parts
    if d and not (d['longue'] or d['courte'] or bail):
        lue = any(v(k) is not None for k in DETTES_LUES)
        au_bilan = any(v(k) is not None for k in ('actif_total', 'passif_total', 'dettes_totales'))
        if v('dette_non_lue') or v('dette_ailleurs') or not (lue or au_bilan):
            return None, loyers, bail
    return d, loyers, bail


DETTES_LUES = ('dette_lt', 'dette_ct', 'dette_totale', 'dette_portee', 'dette_ct_toute', 'emprunts_ct', 'papier_commercial', 'autres_emprunts_ct',
               *fa.DETTES_RARES, *fa.CONVERTIBLES)


def une_seule_base(colonnes, lignes):
    """Des comptes convertis : les nombres d'actions d'une société sur une seule base, la plus récente (JDZG, CRE). Un exercice isolé, à 5 fois
    ou plus de ses deux voisins qui se tiennent, est vidé seul ; puis, en remontant du dernier, au premier écart de 5 fois ou plus, cet
    exercice et tous ceux d'avant. Aucun nombre n'est recalculé."""
    i = colonnes.index('actions_m')
    lignes = [list(l) for l in lignes]
    loin = lambda a, b: max(a, b) >= 5 * min(a, b)
    lus = [l for l in lignes if l[i]]
    isoles = [b for a, b, c in zip(lus, lus[1:], lus[2:]) if loin(b[i], a[i]) and loin(b[i], c[i]) and not loin(a[i], c[i])]
    for l in isoles:
        l[i] = None
    suivant, ancienne = None, False
    for l in reversed(lignes):
        if l[i]:
            ancienne = ancienne or suivant is not None and loin(l[i], suivant)
            suivant = l[i]
        if ancienne:
            l[i] = None
    return lignes


def dette_etablie(x, d, bail):
    """LA règle d'une dette financière de comptes convertis : hors de ces deux cas, la case reste vide, avec les ratios qui en dépendent.
    1. Au témoin : la lecture en dollars publie cette case, et la dette vaut ce montant au cours d'un rapport, à 2 % près (x['temoins_dette']).
    2. Un total de toute la dette financière est publié, et c'est lui qui est lu (LI 2022).
    Dans les deux cas, jamais un même prêt compté deux fois : des emprunts à court terme égaux à la dette à long terme entière (SPHL 2024)."""
    v = x['v'].get
    if d['courte'] > 0 and fa.egal(d['courte'], d['longue']):
        return False
    emprunts = d['longue'] + d['courte']
    dette = emprunts if d['credit_bail_compris'] else emprunts + bail
    if any(abs(dette / 1e6 - t) <= max(0.02 * abs(t), 0.005) for t in x.get('temoins_dette', ())):
        return True
    total = v('dette_totale') if x['etiquettes'].get('dette_totale') == COMBINEE else v(ENSEMBLE)
    return bool(total) and (fa.egal(emprunts, total) or fa.egal(dette, total))


def temoins_de_dette(archive, numeros, exos, devise):
    """Pose sur chaque exercice converti x['temoins_dette'] : la dette financière que publie la lecture en dollars des mêmes dépôts (celle de
    toute société sans conversion), au cours de chaque rapport qui convertit cette clôture, en millions de la monnaie des comptes."""
    depots = [json.loads(archive.zip.read(f'CIK{n:010d}.json')) for n in numeros]
    dollars = fa.lire_exercices(*[fa.rapports(d) for d in depots])
    lus = [dict(zip(COLONNES, l)) for l in ecarter(COLONNES, lignes_societe(dollars))]
    cours = {}
    for d in depots if devise != 'USD' else ():
        for fins in fa.converties_par_rapport((d.get('facts') or {}).get('us-gaap') or {}, devise).values():
            for f, c in fins.items():
                cours.setdefault(f, []).append(c)
    proche = lambda a, b: abs((fa.jour(a) - fa.jour(b)).days) <= 10
    for x in exos:
        usd = next((l['dette_fin_m'] for l in lus if proche(l['fin_exercice'], x['fin'])), None)
        taux = [1] if devise == 'USD' else [c for f, l in cours.items() if proche(f, x['fin']) for c in l]
        x['temoins_dette'] = [] if usd is None else [usd * c for c in taux]


def lignes_societe(exos):
    """Une ligne de COLONNES par exercice (fa.lire_exercices)."""
    dementies = etiquettes_dementies(exos)
    serie, facteurs, siens = {}, {}, []  # serie, facteurs : par année, pour regarder en arrière ; siens : les montants de chaque exercice
    for x in exos:
        v = x['v'].get
        fcf = flux_libre(x['v'])
        siens.append({'ca': v('ca'), 'net': v('net'), 'fcf': fcf})
        serie[x['rang']] = siens[-1]
        facteurs[x['rang']] = x['croissance']
    lignes, grand = [], {}
    for x, sien in zip(exos, siens):
        an, v = x['rang'], x['v'].get
        ca, net, expl, cp, fcf = v('ca'), v('net'), v('exploitation'), v('capitaux_propres'), sien['fcf']
        brut = v('brut') if v('brut') is not None else (ca - v('cout_ventes') if ca is not None and v('cout_ventes') is not None else None)
        dettes = v('dettes_totales')
        if dettes is None and v('passif_total') is not None and v('capitaux_totaux') is not None:
            dettes = v('passif_total') - v('capitaux_totaux')
        d = dette_financiere(x, dementies, dettes)
        loyers = v('loyers') if v('loyers') is not None else (v('loyers_lt') or 0) + (v('loyers_ct') or 0)
        bail = v('credit_bail') if v('credit_bail') is not None else (v('credit_bail_lt') or 0) + (v('credit_bail_ct') or 0)
        if x.get('converti'):
            d, loyers, bail = dette_prouvee(x, d, loyers, bail, dementies, dettes)
            if d and not dette_etablie(x, d, bail):
                d = None
        emprunts = d['longue'] + d['courte'] if d else None
        dette_fin = None if d is None else emprunts if d['credit_bail_compris'] else emprunts + bail
        taux = v('impot') / v('avant_impot') if v('impot') is not None and v('avant_impot') else None
        taux = min(max(taux, 0), 0.5) if taux is not None else 0.21
        # sans les loyers ; capitaux propres non lus : pas de capital investi, pas de ROIC (rien n'est deviné)
        capital = cp + emprunts - (v('tresorerie') or 0) if cp is not None and d else 0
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
            treso = v('tresorerie') + (fa.placements_courants(x['v']) or 0) if v('tresorerie') is not None else None
            if treso and x['etiquettes']['tresorerie'].startswith('CashCash') and (v('actif_total') or 0) > 1e10 * x.get('cours', 1) and treso > v('actif_total') / 2:
                treso = None  # les dépôts de garantie des clients d'une chambre de compensation (ICE), pas sa trésorerie
        caisses = v('placements_ailleurs')  # None : aucun dépôt de la date n'en porte
        if (x.get('converti') and caisses is not None and v('tresorerie') is not None and v('treso_et_placements') is None
                and fa.placements_courants(x['v']) is None and not any(fa.egal(v('tresorerie'), c) for c in caisses)):
            treso = None  # CANG 2023 : les dépôts qui portent des placements donnent une autre caisse, celle-ci seule n'en serait qu'une partie
        dette_lt = (v('dette_lt') or max(d['longue'] - d['part_ct'], 0)) if d else None
        couverture, montants = bilan(cp, goodwill, inc, v('actif_ct'), v('passif_ct'), dettes, treso, dette_fin, dette_lt, v('actions'))
        if x.get('converti'):
            au_bilan = any(v(k) is not None for k in ('actif_total', 'passif_total', 'dettes_totales'))
            # un zéro qu'un autre dépôt de la date dément (CCM 2025) ; sans bilan, une partie seule
            if (montants[1] == 0 and (v('goodwill_ailleurs') or v('incorporels_ailleurs'))
                    or not au_bilan and (v('goodwill_ailleurs') and goodwill is None or v('incorporels_ailleurs') and inc is None)):
                montants[1] = None
        if d is None:
            couverture = None  # « pas de dette à long terme publiée » serait faux
        r = {
            'roic': expl * (1 - taux) / capital if expl is not None and capital > 0 else None,
            'roe': net / cp if net is not None and cp and cp > 0 else None,
            'marge': net / ca if net is not None and ca else None,
            'marge_brute': brut / ca if brut is not None and ca else None,
            'marge_ebitda': (expl + v('amortissements')) / ca if expl is not None and v('amortissements') is not None and ca else None,
            'marge_fcf': fcf / ca if fcf is not None and ca else None,
            'croissance': x['croissance'] - 1 if x['croissance'] is not None and ca else None,
            'dette': (dette_fin + loyers) / cp if cp and cp > 0 and d else None,
            'liquidite': v('actif_ct') / v('passif_ct') if v('actif_ct') and v('passif_ct') else None,
            'dilution': v('actions') / x['actions_avant'] - 1 if v('actions') and x['actions_avant'] else None,
            'distribution': abs(v('dividendes')) / net if v('dividendes') is not None and net and net > 0 else None,
        }
        valeurs = [dans_ses_bornes(code, r[code], lo, hi) for code, lo, hi in CODES]
        # deux clôtures la même année (changement de date) : la ligne part de ses propres montants, pas de ceux de l'autre
        passe = historique({**serie, an: sien}, an)
        for i, n in ((0, 5), (1, 10)):  # ca_5 et ca_10 : d'une année à l'autre dans un même rapport, un retraitement ne fait pas de fausse croissance
            suite = [x['croissance'] if k == 0 else facteurs.get(an - k) for k in range(n)]
            if all(f is not None and f > 0 for f in suite) and passe[i] is not None:
                produit = 1.0
                for f in suite:
                    produit *= f
                passe[i] = borne(produit ** (1 / n) - 1, HISTORIQUE[i][1], HISTORIQUE[i][2])
        # dette inconnue : pas d'immobilisations non plus, donc pas de rentabilité de Greenblatt (ses emprunts à court terme compteraient pour zéro)
        g = {'actif': v('actif_total') if v('actif_total') is not None else v('passif_total'), 'net': net, 'cfo': v('flux_exploitation'),
             'ca': ca, 'brut': brut, 'dette_lt': dette_lt, 'actif_ct': v('actif_ct'), 'passif_ct': v('passif_ct'), 'actions': v('actions'),
             'reserves': v('reserves'), 'ebit': expl, 'immo': v('immobilisations') if d else None, 'treso': treso, 'dette_ct': d['courte'] + d['part_ct'] if d else None}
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


def anciens_numeros(cik, exos, nom, sans_symbole, par_marque, archive, monnaie='USD'):
    """Les numéros sous lesquels la société publiait avant, du plus récent au plus ancien : [(numéro, nom, rapports)]. sans_symbole :
    {numéro: (nom, marques)} ; par_marque : {(fin, marque): numéros} (fa.marques). La preuve est dans fa.suite_de. monnaie : celle des comptes
    du numéro actuel, lue aussi sous les anciens."""
    suite, vus = [], {cik}
    while len(suite) < 3:
        possibles = {c for f, marques in fa.marques(exos).items() for m in marques for c in par_marque.get((f, m), ())}
        impose = SUCCESSIONS.get(cik) if not suite else None
        trouves = []
        for c in sorted((possibles | ({impose} if impose else set())) - vus):
            if (cik, c) in PAS_UNE_SUITE:
                continue
            nom_c, raps_c = archive.societe(c, monnaie)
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


def lire_societes(bourse, archive):
    """La lecture des sociétés cotées, sans rien calculer : mêmes sociétés, mêmes numéros, mêmes rapports pour tout ce qui publie leurs comptes.
    bourse : cotees(). Renvoie (lues, autres, remplacements) : lues, une par société, dans l'ordre de la table :
    {'cik_cote', 'symbole', 'nom', 'cik' (le numéro lu), 'exos' (fa.lire_exercices), 'anciens' (les anciens numéros repris),
    'devise' (la monnaie des montants ; None : non prouvée)} ;
    autres : {numéro: [autres symboles]} ; remplacements : le nombre de numéros remplacés."""
    societes, autres = {}, {}
    for cik, nom, symbole, place in bourse:
        if place not in BOURSES:
            continue
        if cik not in societes:
            societes[cik] = (symbole, nom)
        elif symbole != societes[cik][0]:
            autres.setdefault(cik, []).append(symbole)  # autre catégorie d'actions (GOOG pour GOOGL…)
    symboles = {ligne[0] for ligne in bourse}
    lus, sans_symbole, devises = {}, {}, {}
    for cik, nom, contenu, monnaie in archive.toutes({c: s for c, (s, _) in societes.items()}):
        if cik in societes:
            lus[cik], devises[cik] = (nom, contenu), monnaie
        elif cik not in symboles:
            sans_symbole[cik] = (nom, contenu)
    print(f'{len(lus)} sociétés cotées et {len(sans_symbole)} sans symbole ont des comptes annuels ({time.strftime("%H:%M:%S")})', flush=True)
    # Une société sans comptes sous son numéro actuel : ceux du seul numéro sans symbole de même nom, s'il publie encore.
    par_nom, par_marque = {}, {}
    for cik, (nom, marques) in sans_symbole.items():
        if marques and max(marques) > il_y_a(2).isoformat() and not commandite(nom):
            par_nom.setdefault(nom_court(nom), []).append(cik)
        for f, siennes in marques.items():
            for m in siennes:
                par_marque.setdefault((f, m), set()).add(cik)
    remplacement = {}
    for cik, (_, nom) in societes.items():
        if cik in lus and devises[cik] is None:
            continue  # ses comptes sont là, seule leur monnaie manque : pas un autre numéro à leur place
        if cik in lus and any('ca' in x['v'] and recent(x['fin'], 12) for x in lus[cik][1]):
            continue
        anciens = par_nom.get(nom_court(nom), [])
        if len(anciens) == 1 and nom_court(nom) and not commandite(nom):
            remplacement[cik] = anciens[0]
            nom_c, raps, devises[cik] = archive.lire(anciens[0])
            lus[cik] = (nom_c, fa.lire_exercices(raps))

    lues = []
    for cik_cote, (symbole, nom) in societes.items():
        cik = remplacement.get(cik_cote, cik_cote)
        nom_lu, exos = lus.get(cik_cote, (nom, []))
        devise = devises.get(cik_cote, 'USD')
        anciens_repris = []
        if exos and a_des_ventes(exos):
            suite = anciens_numeros(cik, exos, nom_lu, sans_symbole, par_marque, archive, devise)
            if suite:
                ensemble = fa.lire_exercices(archive.societe(cik, devise)[1], *(r for _, _, r in reversed(suite)))
                de_plus = sum(1 for x in ensemble if x['fin'] < exos[0]['fin'])
                if de_plus and len(ensemble) > len(exos):
                    exos = ensemble
                    anciens_repris = [c for c, _, _ in suite]
                    print(f'ancien numéro : {symbole} (CIK {cik}, {nom}) reprend {de_plus} exercices de '
                          + ' puis '.join(f'{c} ({n})' for c, n, _ in suite), flush=True)
        lues.append({'cik_cote': cik_cote, 'symbole': symbole, 'nom': nom, 'cik': cik, 'exos': exos, 'anciens': anciens_repris, 'devise': devise})
    return lues, autres, len(remplacement)


def a_des_ventes(exos):
    return any('ca' in x['v'] for x in exos)


def sans_comptes(nom, exos):
    """Plus aucun compte depuis longtemps, ou jamais de ventes (une coquille) : pas de comptes à montrer."""
    return not exos or not a_des_ventes(exos) or not recent(exos[-1]['fin'], 8) or bool(FONDS.search(nom))


def main():
    bourse = cotees()
    archive = Archive(telecharger(ARCHIVE, 'companyfacts.zip'))
    lues, autres, remplaces = lire_societes(bourse, archive)
    sortie, manques, tout, vides = {}, {}, {}, {}
    repris = sum(bool(s['anciens']) for s in lues)
    for s in lues:
        cik_cote, symbole, nom, cik, exos = s['cik_cote'], s['symbole'], s['nom'], s['cik'], s['exos']
        if s['devise'] is None:
            manques[symbole] = {'nom': nom, 'raison': 'illisible', 'detail': 'comptes écrits dans deux monnaies, celle des comptes non prouvée'}
            continue
        if sans_comptes(nom, exos):
            manques[symbole] = {'nom': nom, 'raison': 'sans_comptes'}
            continue
        converti = any(x.get('converti') for x in exos)
        if converti:
            temoins_de_dette(archive, [cik, *s['anciens']], exos, s['devise'])
        lignes = ecarter(COLONNES, lignes_societe(exos))
        if converti:
            lignes = une_seule_base(COLONNES, lignes)
        publiees = [l for l, x in zip(lignes, exos) if recent(x['fin'], 8)][-GARDEES:]
        if manques_ligne(COLONNES, publiees[-1]):
            manques[symbole] = {'nom': nom, 'raison': 'incomplet', 'manque': manques_ligne(COLONNES, publiees[-1])}
        sortie[symbole] = {'nom': nom, 'cik': cik_cote, 'devise': s['devise'], 'exercices': publiees}
        dernier = [x for x in exos if recent(x['fin'], 8)][-1]
        vides[symbole] = raisons_des_vides(COLONNES, publiees[-1], dernier['v'])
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
    with open(os.path.join(RACINE, 'raisons-us.json'), 'w') as f:  # pourquoi chaque case du dernier exercice est vide (raisons.py)
        json.dump({'prepare_le': date.today().isoformat(), 'raisons': RAISONS, 'societes': dict(sorted(vides.items()))}, f, ensure_ascii=False, separators=(',', ':'))
    print(f'{len(sortie)} sociétés, {os.path.getsize(chemin) / 1e6:.1f} Mo, {sum(len(t["exercices"]) for t in tout.values())} exercices dans '
          f'l\'historique, {remplaces} numéros remplacés, {repris} anciens numéros repris')
    ecrire_manques(os.path.join(RACINE, 'manques-us.json'), 'SEC EDGAR (companyfacts XBRL)', manques)
    print(f'{len(manques)} sociétés avec des manques (manques-us.json)')


if __name__ == '__main__':
    main()
