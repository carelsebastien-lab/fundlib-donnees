"""Ce qu'un rapport publie autrement que sous l'étiquette attendue (29/12/2026). Ces règles ne remplissent que des cases restées vides : un chiffre déjà
lu par les règles d'avant n'est jamais changé (voir construire_comptes_europe.fusionner). Rien n'est estimé : chaque montant est une ligne publiée, ou la
somme de deux lignes publiées qui font ensemble la grandeur.

- chiffre d'affaires : sans « Revenue », une ligne de ventes n'est prise que si elle vaut la marge brute plus le coût des ventes du même compte de résultat ;
- amortissements : la ligne « amortissements et pertes de valeur » du tableau des flux (déjà acceptée sous son autre nom) ; jamais la somme « corporels +
  incorporels » : essayée, elle différait du total publié une fois sur trois (loyers ou pertes de valeur à part) ;
- achats d'immobilisations : les noms propres aux sociétés de etiquettes-invest.tsv ;
- bénéfice par action : de base et dilué publiés sur une seule ligne. (Prendre le bénéfice total pour celui des actionnaires quand le rapport ne les
  distingue pas a été essayé : le nombre d'actions obtenu s'écartait de plus de 2 % du nombre publié une fois sur quatre.) ;
- actif et passif courants (30/12/2026) : un rapport qui met à part ce qui est destiné à la vente (Pernod Ricard) publie « courant hors vente » et « destiné à
  la vente » ; leur somme n'est prise que si elle vaut le total moins le non courant du même bilan. Quand l'actif courant est ainsi complété, le passif
  courant n'est gardé que s'il vérifie la même égalité (total de l'actif - capitaux propres totaux - non courant, aux arrondis près ; sans total des capitaux
  propres, la part du groupe, qui ne ferme le bilan que s'il n'y a pas de minoritaires) ; sinon on essaie « hors vente + destiné à la vente », sinon il
  reste vide, avec ce qui en dépend. Dans l'autre sens, un passif courant complété à côté d'un actif courant balisé qui n'est pas « total - non courant » prend
  ce dernier pour les ratios s'il est plus grand ; sinon les ratios restent vides. La case de l'actif courant déjà lue n'est pas changée."""
import csv, os, re

I = 'ifrs-full:'
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'etiquettes-invest.tsv'), encoding='utf-8') as f:
    INVEST = {r['etiquette']: r['quoi'] for r in csv.DictReader((l for l in f if not l.startswith('#')), delimiter='\t')}
VENTES_IFRS = [I + x for x in ('RevenueFromSaleOfGoods', 'RevenueFromRenderingOfServices', 'RevenueFromConstructionContracts', 'RevenueAndOperatingIncome')]
# un nom propre à la société qui peut être son chiffre d'affaires ; il n'est pris que si le compte de résultat le prouve
VENTES_MAISON = re.compile(r'revenue|sales|turnover|omsaettning|omsetning|umsatz|chiffredaffaires|ricavi', re.I)
PAS_DES_VENTES = re.compile(r'cost|expense|deferred|receivable|adjustment|increase|proceeds|tax|interest|financ|other(?!revenue)', re.I)
AMORTIS = I + 'AdjustmentsForDepreciationAndAmortisationExpenseAndImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss'
BPA = I + 'BasicAndDilutedEarningsLossPerShare'
# (grandeur à remplir, ligne courante hors ce qui est destiné à la vente, les noms de ce qui est destiné à la vente, total non courant)
COURANTS = [('actif_ct', I + 'CurrentAssetsOtherThanAssetsOrDisposalGroupsClassifiedAsHeldForSaleOrAsHeldForDistributionToOwners',
             (I + 'NoncurrentAssetsOrDisposalGroupsClassifiedAsHeldForSaleOrAsHeldForDistributionToOwners',
              I + 'NoncurrentAssetsOrDisposalGroupsClassifiedAsHeldForSale'), I + 'NoncurrentAssets'),
            ('passif_ct', I + 'CurrentLiabilitiesOtherThanLiabilitiesIncludedInDisposalGroupsClassifiedAsHeldForSale',
             (I + 'LiabilitiesIncludedInDisposalGroupsClassifiedAsHeldForSale',), I + 'NoncurrentLiabilities')]
TOLERANCE = 0.0001  # de l'actif total : l'écart admis pour dire qu'un bilan se ferme
CONCEPTS = {*VENTES_IFRS, AMORTIS, BPA, *(c for _, hors, ventes, non_courant in COURANTS for c in (hors, *ventes, non_courant))}


def garder(concept):
    """La clé sous laquelle un fait peut servir ici ; None s'il ne sert pas."""
    if concept in CONCEPTS:
        return concept
    prefixe, _, nom = (concept or '').partition(':')
    if prefixe == 'ifrs-full':
        return None
    if nom in INVEST:
        return f'invest:{nom}'
    return f'ventes:{nom}' if VENTES_MAISON.search(nom) and not PAS_DES_VENTES.search(nom) else None


def chiffre_d_affaires(g, v):
    brut, cout = g.get('brut'), g.get('cout_ventes')
    if brut is None or not cout:
        return None
    attendu = brut + abs(cout)
    if attendu <= 0:
        return None
    candidats = [v[c] for c in VENTES_IFRS if c in v] + [x for c, x in sorted(v.items()) if c.startswith('ventes:')]
    parts = [v[c] for c in VENTES_IFRS[:3] if c in v]
    if len(parts) > 1:
        candidats.append(sum(parts))  # ventes de biens + prestations de services + contrats : le détail du total
    return next((x for x in candidats if abs(x - attendu) <= 0.0005 * attendu), None)


def achats(v):
    """(montant, « corporels » compris) d'après les noms de la société ; None si les corporels n'y sont pas, ou si deux lignes disent tout couvrir."""
    lignes = {}
    for c, x in v.items():
        if c.startswith('invest:'):
            lignes.setdefault(INVEST[c[7:]], set()).add(abs(x))
    if any(len(s) > 1 for s in lignes.values()) or not ('tout' in lignes or 'corporels' in lignes) or ('tout' in lignes and 'corporels' in lignes):
        return None
    total = sum(lignes.get('tout', ())) + sum(lignes.get('corporels', ()))
    return total + (0 if 'tout' in lignes else sum(lignes.get('incorporels', ())))


def jeu(actif, *termes):
    """L'écart admis sur une égalité du bilan à quatre termes : TOLERANCE de l'actif, ou les arrondis d'un bilan publié en milliers ou en millions (DOF :
    2 044 + 1 514 + 591 = 4 149 pour 4 150), sans dépasser 0,1 % de l'actif."""
    unite = next((u for u in (1e6, 1e3) if all(x % u == 0 for x in (actif, *termes))), 0)
    return max(TOLERANCE * actif, min(1.5 * unite, 0.001 * actif))


def courants(g, v):
    """{'actif_ct': …, 'passif_ct': …} pour ceux que les lignes d'un même bilan prouvent ; passif_ct à None : le passif courant lu ne va pas avec l'actif courant
    complété, et rien ne le remplace."""
    actif, capitaux, res = g.get('actif_total'), g.get('capitaux_totaux'), {}
    totaux = {'actif_ct': actif, 'passif_ct': actif - capitaux if actif is not None and capitaux is not None else None}
    for quoi, hors, vente, non_courant in COURANTS:
        total = totaux[quoi]
        attendu = total - v[non_courant] if total is not None and non_courant in v else None
        juste = lambda x: x is not None and attendu is not None and x > 0 and abs(attendu - x) <= TOLERANCE * actif
        a_vendre = next((v[c] for c in vente if c in v), None)
        somme = v[hors] + (a_vendre or 0) if hors in v else None
        if quoi == 'passif_ct' and 'actif_ct' in res:
            # un actif courant complété : le passif courant d'à côté doit être de la même famille, c'est-à-dire fermer le bilan (30/12/2026 : Wienerberger
            # balise 14,8 de passif courant pour 1 210, Kemira le publie sans ce qui est destiné à la vente)
            lu, fonds = g.get('passif_ct'), capitaux if capitaux is not None else g.get('capitaux_propres')
            res['passif_ct'] = None
            if actif is not None and fonds is not None and non_courant in v:
                attendu = actif - fonds - v[non_courant]
                essais = (lu, somme, lu + a_vendre if lu is not None and a_vendre else None)
                res['passif_ct'] = next((x for x in essais if x is not None and x > 0 and abs(attendu - x) <= jeu(actif, fonds, v[non_courant], x)), None)
        elif quoi not in g and juste(somme):
            res[quoi] = somme
    if 'passif_ct' not in g and res.get('passif_ct') is not None and 'actif_ct' in g and actif is not None:
        # le cas miroir : le passif courant complété compte ce qui est destiné à la vente, l'actif courant balisé peut le mettre à part (Clariane 2023,
        # Tele2 2025). Même famille : le total moins le non courant de l'actif, s'il dépasse le montant balisé ; rien ne le prouve : pas de passif courant
        _, _, vente, non_courant = COURANTS[0]
        if non_courant in v:
            attendu = actif - v[non_courant]
            if abs(attendu - g['actif_ct']) > jeu(actif, v[non_courant], g['actif_ct']):
                if attendu > g['actif_ct']:
                    res['actif_ct'] = attendu
                else:
                    res['passif_ct'] = None
        elif any(v.get(c) for c in vente):
            res['passif_ct'] = None
    return res


def completer(g, v):
    """g : les grandeurs d'un exercice, complétées sur place ; v : {clé de garder(): montant de cet exercice}."""
    if 'ca' not in g and (x := chiffre_d_affaires(g, v)) is not None:
        g['ca'] = x
    if 'amortissements' not in g and AMORTIS in v:
        g['amortissements'] = v[AMORTIS]
    if 'invest_corporels' not in g and 'invest_incorporels' not in g and (x := achats(v)) is not None:
        g['invest_corporels'] = x
    if 'bpa' not in g and BPA in v:
        g['bpa'] = v[BPA]
    for quoi, x in courants(g, v).items():
        if x is None:
            g.pop(quoi, None)
        else:
            g[quoi] = x
