"""Les comptes de chaque trimestre d'une société américaine, lus rapport par rapport dans ses « companyfacts » (SEC EDGAR).

Demandé par Sébastien le 29/12/2026 : les rapports trimestriels lus tout seuls, sans personne.

D'où vient chaque chiffre :
- les trois premiers trimestres d'un exercice : le rapport trimestriel (10-Q) de ce trimestre, qui publie les trois mois ; les flux de
  trésorerie n'y sont donnés que depuis le début de l'exercice, donc le cumul moins celui du trimestre d'avant ;
- le quatrième n'est publié nulle part : l'exercice (10-K) moins les neuf premiers mois (dernier 10-Q du même exercice). Il n'est donné que
  si les deux comptes parlent de la même chose (même étiquette) et si les trois trimestres font bien les neuf mois ;
- la croissance : le même trimestre de l'année d'avant, tel que LE MÊME rapport le redonne (ni retraitement, ni changement de périmètre).

Rien n'est deviné : une grandeur sans preuve reste vide.
"""
from datetime import timedelta

import faits_annuels as fa
from faits_annuels import egal, jour

T_FORMES = {'10-Q', '10-Q/A', '10-QT', '10-QT/A'}
A_FORMES = {'10-K', '10-K/A', '10-KT', '10-KT/A'}
FLUX = ('flux_exploitation', 'investissements')
# Le témoin d'un 10-Q sans échelle : ses montants en milliers mais son bénéfice par action et ses titres (page de garde) entiers, le bénéfice ÷
# (bénéfice par action × titres) vaut environ 0,001 au lieu de 1. Un facteur 2 de part et d'autre couvre les arrondis au cent et les titres comptés
# à la date de la couverture. Mesuré sur toute l'archive (1er janvier 2027) : les 101 rapports confirmés vont de 0,0005 à 0,00125, les autres
# mesurables sont au-delà de 0,003.
TEMOIN = (0.0005, 0.002)


def rapports(companyfacts, monnaie='USD', seulement=None):
    """{numéro: {'depot', 'annuel', 'periodes': {(début, fin): {étiquette: valeur}}, 'dates': {jour: {étiquette: valeur}}}}, dans la monnaie
    `monnaie` ; `seulement` : les numéros de rapport à lire (faits_annuels.monnaie_des_comptes)."""
    res = {}
    if monnaie is None:
        return res
    for e, contenu in ((companyfacts.get('facts') or {}).get('us-gaap') or {}).items():
        duree = e in fa._ETIQUETTES_DUREE or e in fa.ACTIONS or e in fa.PAR_ACTION
        instant = e in fa._ETIQUETTES_INSTANT
        temoin = not duree and not instant and fa._AUTRE_VENTE.search(e)
        if not (duree or instant or temoin):
            continue
        for f in contenu.get('units', {}).get('shares' if e in fa.ACTIONS else monnaie + '/shares' if e in fa.PAR_ACTION else monnaie, []):
            forme = f.get('form')
            if forme not in T_FORMES and forme not in A_FORMES or f['end'] > f['filed'] or (seulement is not None and f['accn'] not in seulement):
                continue
            r = res.setdefault(f['accn'], {'depot': f['filed'], 'annuel': forme in A_FORMES, 'periodes': {}, 'dates': {}})
            if f.get('start') is None:
                if instant:
                    r['dates'].setdefault(f['end'], {}).setdefault(e, f['val'])
            elif not instant:
                r['periodes'].setdefault((f['start'], f['end']), {}).setdefault('~' + e if temoin else e, f['val'])
    return res


def _temoin_par_action(companyfacts, numero, monnaie):
    """La médiane de |bénéfice ÷ (bénéfice par action × titres)| sur les périodes du rapport `numero` ; None s'il ne permet pas de la calculer."""
    faits = companyfacts.get('facts') or {}
    us = faits.get('us-gaap') or {}
    titres = [f for l in ((faits.get('dei') or {}).get('EntityCommonStockSharesOutstanding') or {}).get('units', {}).values() for f in l
              if f.get('accn') == numero]
    if not titres:
        return None
    nombre = max(titres, key=lambda f: f['end'])['val']
    par_action = {}
    for e in ('EarningsPerShareBasic', 'EarningsPerShareBasicAndDiluted', 'IncomeLossFromContinuingOperationsPerBasicShare'):
        for f in (us.get(e) or {}).get('units', {}).get(monnaie + '/shares', []):
            if f.get('accn') == numero:
                par_action.setdefault((f.get('start'), f['end']), f['val'])
    q = sorted(abs(f['val'] / (x * nombre)) for f in (us.get('NetIncomeLoss') or {}).get('units', {}).get(monnaie, [])
               if f.get('accn') == numero and nombre and (x := par_action.get((f.get('start'), f['end']))))
    return q[len(q) // 2] if q else None


def rapports_sans_echelle(companyfacts, monnaie='USD'):
    """Les numéros des rapports à ne pas lire : les annuels sans échelle (fa.rapports_sans_echelle), et les 10-Q que la même règle reconnaît ET
    que le témoin par action confirme. Sans ce témoin, un 10-Q est lu : on ne retire pas sur un doute (Empire Petroleum : un 10-Q/A mille fois
    trop grand faisait passer pour sans échelle des rapports justes)."""
    sans = fa.rapports_sans_echelle(companyfacts, monnaie)
    avec_les_10q = fa.rapports_sans_echelle(companyfacts, monnaie, formes=fa.FORMES | T_FORMES | A_FORMES)
    if not avec_les_10q:
        return sans
    trimestriels = {f['accn'] for c in ((companyfacts.get('facts') or {}).get('us-gaap') or {}).values()
                    for f in c.get('units', {}).get(monnaie, []) if f.get('form') in T_FORMES}
    for n in avec_les_10q & trimestriels:
        x = _temoin_par_action(companyfacts, n, monnaie)
        if x is not None and TEMOIN[0] <= x <= TEMOIN[1]:
            sans.add(n)
    return sans


def jours(p):
    return (jour(p[1]) - jour(p[0])).days + 1


def parle(postes):
    return fa._parle(postes)


def _principal(r):
    """La fin de la période dont parle un rapport : sa plus récente, où il y a des ventes ou un résultat."""
    return max((p[1] for p, v in r['periodes'].items() if parle(v)), default=None)


def _trouver(r, fin, mini, maxi, debut=None):
    """La période de ce rapport close le `fin` (à dix jours près), d'une durée donnée, commençant le `debut` s'il est dit : (période, postes)."""
    bons = [(abs((jour(p[1]) - jour(fin)).days), -len(v), p) for p, v in r['periodes'].items()
            if mini <= jours(p) <= maxi and abs((jour(p[1]) - jour(fin)).days) <= 10 and (debut is None or abs((jour(p[0]) - jour(debut)).days) <= 10)]
    if not bons:
        return None, {}
    p = min(bons)[2]
    return p, r['periodes'][p]


def _un_an_avant(fin):
    return (jour(fin) - timedelta(days=364)).isoformat()


def lire(companyfacts, usages, combien=12, monnaie='USD', seulement=None):
    """Les derniers trimestres, du plus ancien au plus récent : [{'fin', 'depot', 'v': {ca, net, exploitation, brut, flux_exploitation,
    investissements, actions}, 'croissance': du chiffre d'affaires sur un an, 'deduit': vrai pour un quatrième trimestre}].

    usages : ce que les rapports annuels de la société ont appris sur ses étiquettes de ventes (faits_annuels.epurer).

    Un rapport mille fois trop petit, annuel ou trimestriel, n'est pas lu, ni le quatrième trimestre qui s'en déduirait. Les `combien`
    trimestres se comptent avant ce retrait : un trimestre retiré laisse un trou, un plus ancien ne prend pas sa place."""
    raps = rapports(companyfacts, monnaie, seulement)
    lignes = _lignes(raps, usages)[-combien:]
    sans = rapports_sans_echelle(companyfacts, monnaie)
    if not sans & raps.keys():
        return lignes
    fins = {x['fin'] for x in lignes}
    return [x for x in _lignes({n: r for n, r in raps.items() if n not in sans}, usages) if x['fin'] in fins]


def _lignes(raps, usages):
    """Tous les trimestres que donnent les rapports `raps` (rapports), du plus ancien au plus récent."""
    trimestriels = {}
    for r in sorted((r for r in raps.values() if not r['annuel']), key=lambda r: r['depot']):
        fin = _principal(r)
        if fin and (jour(r['depot']) - jour(fin)).days <= 200:  # un rapport en retard de plus de six mois parle d'autre chose
            trimestriels[fin] = r  # le dernier déposé pour ce trimestre
    annuels = {}
    for r in sorted((r for r in raps.values() if r['annuel']), key=lambda r: r['depot']):
        fin = _principal(r)
        if fin:
            p, postes = _trouver(r, fin, 350, 380)
            # le premier rapport de l'exercice : c'est lui qui compte comme les trois trimestres (un rapport suivant retraite)
            if postes and parle(postes):
                annuels.setdefault(fin, (p, postes, r))
    lignes = []
    for fin, r in trimestriels.items():
        x = _trimestre(r, fin, usages)
        if x:
            lignes.append(x)
    par_fin = {x['fin']: x for x in lignes}
    _flux(lignes, trimestriels)
    _retraitements(lignes)
    for fin, (p, postes, r) in annuels.items():
        x = _quatrieme(p, postes, r, par_fin, trimestriels, annuels, usages)
        if x:
            lignes.append(x)
    lignes.sort(key=lambda x: x['fin'])
    return [x for x in lignes if x['v'].get('ca') is not None or x['v'].get('net') is not None]


def _memes_ventes(a, b, usages):
    """Les ventes de l'exercice et des neuf mois, quand les deux rapports ne les nomment pas pareil (une banque : « Revenues » dans l'un, « nettes des
    intérêts » dans l'autre) : un même poste, ou une même façon de les recalculer, qui redonne les ventes choisies des deux côtés ; None sinon."""
    x, y = fa.ventes(a, usages), fa.ventes(b, usages)
    if not x or not y:
        return None
    if x[1] == y[1] or min(x[2], y[2]) == 3:
        return x[0], y[0], x[1]
    ta, tb = {**fa.candidates(a), **fa.totaux(a)}, {**fa.candidates(b), **fa.totaux(b)}
    for k in ta:
        if k in tb and egal(ta[k], x[0]) and egal(tb[k], y[0]):
            return ta[k], tb[k], k
    return None


def _postes_utiles(postes, usages):
    v, etiquettes = {}, {}
    ca = fa.ventes(postes, usages)
    net = fa.resultat_net(postes)
    if net is not None:
        v['net'] = net
    if ca is not None and not (ca[2] == 1 and net is not None and net > ca[0] >= 0):
        v['ca'], etiquettes['ca'] = ca[0], ca[1]
    g = fa.grandeurs(postes, fa.DUREE)
    for nom in ('exploitation', 'brut', *FLUX):
        if nom in g:
            v[nom], etiquettes[nom] = g[nom]
    a = fa.nombre_d_actions(postes, net)
    if a:
        v['actions'] = a
    return v, etiquettes


def _trimestre(r, fin, usages):
    p, postes = _trouver(r, fin, 77, 125)
    if not postes:
        return None
    v, e = _postes_utiles(postes, usages)
    for k in FLUX:  # trois mois de flux publiés : gardés ; sinon le cumul, plus bas
        if k not in e:
            v.pop(k, None)
    x = {'fin': p[1], 'depot': r['depot'], 'v': v, 'etiquettes': e, 'avant': {}, 'deduit': False, 'periode': p}
    q, avant = _trouver(r, _un_an_avant(p[1]), jours(p) - 10, jours(p) + 10)
    if avant:
        va, ea = _postes_utiles(avant, usages)
        for k in ('ca', 'net'):
            if k in va and k in v and (k == 'net' or ea['ca'] == e['ca'] or _memes_ventes(postes, avant, usages)):
                x['avant'][k] = va[k]
    return x


def _retraitements(lignes):
    """Un trimestre que le rapport de l'année d'après redonne autrement (Bank of America a changé de méthode comptable fin 2025) : c'est le chiffre
    retraité qui compte, sinon l'exercice moins les neuf mois mélange deux méthodes. x['revus'] : {grandeur: vrai s'il a changé}, pour ceux qu'un
    rapport plus récent redonne."""
    for x in lignes:
        x['revus'] = {}
        x['croissance'] = x['v']['ca'] / x['avant']['ca'] - 1 if x['v'].get('ca') is not None and x['avant'].get('ca', 0) > 0 else None
    for x in lignes:
        apres = [y for y in lignes if 350 <= (jour(y['fin']) - jour(x['fin'])).days <= 378]
        if len(apres) != 1:
            continue
        for k, val in apres[0]['avant'].items():
            if k in x['v']:
                x['revus'][k] = not egal(val, x['v'][k])
                x['v'][k] = val


def _flux(lignes, trimestriels):
    """Les flux de trésorerie des trois premiers trimestres : le cumul de l'exercice moins celui du trimestre d'avant."""
    cumuls = {}
    for x in lignes:
        r = trimestriels.get(x['fin']) or next((r for f, r in trimestriels.items() if abs((jour(f) - jour(x['fin'])).days) <= 10), None)
        if not r:
            continue
        for k in FLUX:
            for e in fa.DUREE[k]:
                ps = [p for p, v in r['periodes'].items() if p[1] == x['fin'] and jours(p) <= 300 and e in v]
                if ps:
                    p = max(ps, key=jours)
                    cumuls[(x['fin'], k)] = (p, r['periodes'][p][e], e)
                    break
    for x in lignes:
        for k in FLUX:
            c = cumuls.get((x['fin'], k))
            if not c:
                x['v'].pop(k, None)
                continue
            p, val, e = c
            x['cumul_' + k] = c
            if jours(p) <= 125:
                x['v'][k] = val
                continue
            # le cumul d'avant : même début d'exercice, même étiquette, clos un trimestre plus tôt
            avant = [c2 for (f, k2), c2 in cumuls.items() if k2 == k and c2[2] == e and abs((jour(c2[0][0]) - jour(p[0])).days) <= 10 and 77 <= (jour(p[1]) - jour(f)).days <= 125]
            if len(avant) == 1:
                x['v'][k] = val - avant[0][1]
            else:
                x['v'].pop(k, None)


def _exercice_revu(k, p, r, publie, annuels, usages):
    """L'exercice sous la même méthode que ses trimestres retraités : tel que le rapport annuel suivant le redonne ; à défaut, tel que publié, si ce
    rapport-là avait déjà changé de méthode (il redonne l'année d'avant autrement que le rapport d'avant) ; None sinon."""
    suivants = [r2 for f, (_, _, r2) in annuels.items() if 340 <= (jour(f) - jour(p[1])).days <= 390]
    for r2 in suivants:
        _, postes = _trouver(r2, p[1], 350, 380)
        x = _postes_utiles(postes, usages)[0].get(k) if postes else None
        return x
    precedents = [postes for f, (_, postes, _) in annuels.items() if 340 <= (jour(p[1]) - jour(f)).days <= 390]
    _, avant = _trouver(r, _un_an_avant(p[1]), 350, 380)
    if len(precedents) != 1 or not avant:
        return None
    a, b = _postes_utiles(avant, usages)[0].get(k), _postes_utiles(precedents[0], usages)[0].get(k)
    return publie if a is not None and b is not None and not egal(a, b) else None


def _quatrieme(p, postes, r, par_fin, trimestriels, annuels, usages):
    """Le dernier trimestre d'un exercice : l'exercice moins les neuf premiers mois."""
    trois = sorted((x for x in par_fin.values() if p[0] < x['fin'] < p[1] and (jour(p[1]) - jour(x['fin'])).days > 60), key=lambda x: x['fin'])
    if len(trois) != 3 or not 77 <= (jour(p[1]) - jour(trois[-1]['fin'])).days <= 125 or p[1] in par_fin:
        return None
    neuf = trimestriels[trois[-1]['fin']] if trois[-1]['fin'] in trimestriels else None
    q, cumul = _trouver(neuf, trois[-1]['fin'], 230, 300, p[0]) if neuf else (None, {})
    an, ea = _postes_utiles(postes, usages)
    c, ec = _postes_utiles(cumul, usages) if cumul else ({}, {})
    if 'ca' in an and 'ca' in c and (m := _memes_ventes(postes, cumul, usages)):
        an['ca'], c['ca'], ea['ca'] = m
        ec['ca'] = ea['ca']
    v, e = {}, {}
    for k in ('ca', 'net', 'exploitation', 'brut'):
        t = [x['v'].get(k) for x in trois]
        if k not in an or k not in c or None in t or ea.get(k) != ec.get(k):
            continue
        if any(x['revus'].get(k) for x in trois):
            total = _exercice_revu(k, p, r, an[k], annuels, usages) if all(k in x['revus'] for x in trois) else None
            if total is not None:
                v[k], e[k] = total - sum(t), ea.get(k)
            continue
        base = max(abs(an.get('ca') or 0) * (0.002 if k != 'ca' else 0.005), 0.005 * abs(c[k]))
        if abs(sum(t) - c[k]) > base:
            continue  # les trois trimestres ne font pas les neuf mois : l'un d'eux a été retraité
        v[k], e[k] = an[k] - c[k], ea.get(k)
    if 'ca' in v and v['ca'] <= 0 < an['ca']:
        del v['ca']
    for k in FLUX:
        c2 = trois[-1].get('cumul_' + k)
        if k in an and c2 and c2[2] == ea.get(k) and jours(c2[0]) >= 230 and abs((jour(c2[0][0]) - jour(p[0])).days) <= 10:
            v[k] = an[k] - c2[1]
    if not v:
        return None
    # l'année d'avant : le quatrième trimestre calculé de la même façon, dans les rapports de cet exercice-ci
    avant = {}
    _, an_avant = _trouver(r, _un_an_avant(p[1]), 350, 380)
    _, c_avant = _trouver(neuf, _un_an_avant(trois[-1]['fin']), 230, 300) if neuf else (None, {})
    if an_avant and c_avant:
        a1, e1 = _postes_utiles(an_avant, usages)
        a2, e2 = _postes_utiles(c_avant, usages)
        if 'ca' in a1 and 'ca' in a2 and (m := _memes_ventes(an_avant, c_avant, usages)):
            a1['ca'], a2['ca'], e1['ca'] = m
            e2['ca'] = e1['ca']
        for k in ('ca', 'net'):
            if k in v and k in a1 and k in a2 and e1.get(k) == e2.get(k) == e.get(k):
                avant[k] = a1[k] - a2[k]
        if avant.get('ca', 1) <= 0:
            del avant['ca']
    croissance = v['ca'] / avant['ca'] - 1 if v.get('ca') is not None and avant.get('ca', 0) > 0 and not any(x['revus'].get('ca') for x in trois) else None
    return {'fin': p[1], 'depot': r['depot'], 'revus': {}, 'croissance': croissance, 'v': v, 'etiquettes': e, 'avant': avant, 'deduit': True, 'periode': (trois[-1]['fin'], p[1])}


def douze_mois(lignes, k):
    """La somme des quatre derniers trimestres, s'ils se suivent et disent tous ce chiffre ; None sinon."""
    d = lignes[-4:]
    if len(d) < 4 or any(k not in x['v'] for x in d) or any(not 77 <= (jour(b['fin']) - jour(a['fin'])).days <= 125 for a, b in zip(d, d[1:])):
        return None
    return sum(x['v'][k] for x in d)
