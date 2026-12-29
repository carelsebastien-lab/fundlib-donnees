"""Les règles des budgets : ranger les fonctions et les recettes en parts, contrôler, ne rien publier de moins. Aucune lecture, aucune écriture.

Une année d'un pays est un petit dictionnaire : pour les dépenses {'TOTAL': ..., 'GF01': ..., 'GF0107': ...}, pour les comptes {'TR', 'TE', 'B9', 'D61',
'D2', 'D211', 'D29', 'D5', 'D51', 'D51M' (impôt sur le revenu des ménages), 'D51O' (impôt sur les sociétés), 'D91'}. En millions de la monnaie du pays.
"""

NIVEAU1 = ['GF%02d' % n for n in range(1, 11)]
SEUIL_SAUT = 8          # points de part d'une année sur l'autre
ECART_FONCTIONS = 0.015 # dépenses par fonction face aux comptes : deux publications d’Eurostat n’ont pas toujours le même millésime
ECART_SOLDE = 0.002     # recettes moins dépenses face au solde publié
ECART_DETAIL = 0.05     # fonctions de second niveau face au total de leur division

# une part de dépenses : les fonctions qu'on ajoute, puis celles qu'on retire
FONCTIONS = {
    'retraites': (['GF1002', 'GF1003'], []), 'sante': (['GF07'], []), 'aides': (['GF10'], ['GF1002', 'GF1003']), 'social': (['GF10'], []),
    'ecole': (['GF09'], []), 'economie': (['GF04'], []), 'securite': (['GF02', 'GF03'], []), 'dette': (['GF0107'], []),
    'administration': (['GF01'], []), 'reste': (['GF01', 'GF05', 'GF06', 'GF08'], ['GF0107']),
}


def tolerance(total):
    """L'écart qu'expliquent les arrondis des sources."""
    return max(1.0, abs(total) * 0.0005)


# --- dépenses ------------------------------------------------------------------------------------------------------------

def sans_faux_detail(f):
    """(l'année sans le second niveau qui ne fait pas sa division, [divisions écartées]). Une source écrit parfois 0 pour « non publié » : quand les
    fonctions d'une division, ensemble, sont à plus de 5 % de son total, aucune n'est tenue pour publiée."""
    res, ecartees = dict(f), []
    for d in NIVEAU1:
        sous = [k for k, v in f.items() if len(k) == 6 and k.startswith(d) and v is not None]
        total = f.get(d)
        if sous and total is not None and abs(sum(f[k] for k in sous) - total) > max(1.0, ECART_DETAIL * abs(total)):
            ecartees.append(d)
            for k in sous:
                del res[k]
    return res, ecartees

def schemas_depenses():
    """Du plus détaillé au plus grossier : (liste des parts)."""
    fin = ['ecole', 'economie', 'securite']
    return [['retraites', 'sante', 'aides'] + fin + ['dette', 'reste'],
            ['social', 'sante'] + fin + ['dette', 'reste'],
            ['retraites', 'sante', 'aides'] + fin + ['administration', 'reste'],
            ['social', 'sante'] + fin + ['administration', 'reste']]


def codes_de_la_part(part, parts):
    """Les fonctions ajoutées et retirées. Sans part « dette », GF01 est tout entier dans « administration » et n'est plus dans « reste »."""
    plus, moins = FONCTIONS[part]
    if part == 'reste' and 'dette' not in parts:
        return ['GF05', 'GF06', 'GF08'], []
    return plus, moins


def depenses_de_l_annee(f, parts):
    """(valeurs, remarques, None) ou (None, [], raison)."""
    valeurs, remarques = [], []
    voulus = {c for p in parts for liste in codes_de_la_part(p, parts) for c in liste} | {'TOTAL'} | set(NIVEAU1)
    manque = sorted(c for c in voulus if f.get(c) is None)
    if manque:
        return None, [], 'fonctions non publiées : ' + ', '.join(manque)
    total = f['TOTAL']
    for p in parts:
        plus, moins = codes_de_la_part(p, parts)
        v = sum(f[c] for c in plus) - sum(f[c] for c in moins)
        if v < 0:
            if any(f[c] < 0 for c in plus):
                remarques.append(f'part « {p} » négative dans la source ({v:.1f}), gardée')
            elif v > -tolerance(total):
                v = 0.0
            else:
                return None, [], f'part « {p} » négative par différence ({v:.1f})'
        valeurs.append(v)
    if total <= 0 or abs(sum(valeurs) - total) > tolerance(total):
        return None, [], f'la somme des parts ({sum(valeurs):.1f}) ne fait pas le total ({total:.1f})'
    return valeurs, remarques, None


def controle_comptes(total_fonctions, comptes):
    """Contrôle 2 : la dépense par fonction face à la dépense des comptes. Rend la raison du refus, ou None."""
    te = comptes.get('TE')
    if te is None:
        return 'dépense totale des comptes non publiée : pas de contrôle possible'
    if abs(total_fonctions - te) > ECART_FONCTIONS * abs(te):
        return f'dépense par fonction ({total_fonctions:.0f}) à {100 * (total_fonctions / te - 1):+.1f} % de la dépense des comptes ({te:.0f})'
    return None


# --- recettes ------------------------------------------------------------------------------------------------------------

def schemas_recettes(publies):
    """Les rangements possibles avec les opérations que le pays publie, du plus détaillé au plus grossier."""
    directs = [(x, noms) for x, noms in (({'D51M', 'D51O', 'D5'}, ('revenu', 'societes')), ({'D51', 'D5'}, ('impots',)), ({'D5'}, ('impots',))) if x <= publies]
    if {'D51', 'D5'} <= publies:
        directs = directs[:-1]          # D5 entier ne sert que là où D51 n'est publié nulle part
    indirects = [(x, noms) for x, noms in (({'D2', 'D211', 'D29'}, ('tva', 'production', 'consommation')), ({'D2'}, ('indirects',))) if x <= publies]
    res = []
    for besoin_d, noms_d in directs:
        for besoin_i, noms_i in indirects:
            parts = ['cotisations'] if 'D61' in publies else []
            parts += [n for n in ('revenu', 'impots') if n in noms_d]
            parts += list(noms_i)
            parts += ['societes'] if 'societes' in noms_d else []
            if 'D91' in publies or besoin_d != {'D5'}:
                parts.append('patrimoine')
            parts.append('autres')
            res.append((parts, besoin_d | besoin_i | {'TR'} | ({'D61'} & publies)))
    return res


def recettes_de_l_annee(c, parts, besoin):
    """(valeurs, remarques, None) ou (None, [], raison). « autres » est le total moins le reste."""
    manque = sorted(x for x in besoin if c.get(x) is None)
    if manque:
        return None, [], 'opérations non publiées : ' + ', '.join(manque)
    if c.get('TE') is None or c.get('B9') is None:
        return None, [], 'dépense totale ou solde non publiés : pas de contrôle possible'
    if abs(c['TR'] - c['TE'] - c['B9']) > ECART_SOLDE * abs(c['TE']):
        return None, [], f"recettes moins dépenses ({c['TR'] - c['TE']:.0f}) différent du solde publié ({c['B9']:.0f})"
    d91 = c.get('D91') or 0.0     # non publié : il reste dans « autres », rien n'est ajouté
    v = {}
    if 'cotisations' in parts:
        v['cotisations'] = c['D61']
    if 'revenu' in parts:
        v['revenu'], v['societes'] = c['D51M'], c['D51O']
        v['patrimoine'] = c['D5'] - c['D51M'] - c['D51O'] + d91
    elif 'D51' in besoin:
        v['impots'] = c['D51']
        v['patrimoine'] = c['D5'] - c['D51'] + d91
    else:
        v['impots'], v['patrimoine'] = c['D5'], d91
    if 'tva' in parts:
        v['tva'], v['production'] = c['D211'], c['D29']
        v['consommation'] = c['D2'] - c['D211'] - c['D29']
    else:
        v['indirects'] = c['D2']
    v['autres'] = c['TR'] - sum(v[p] for p in parts if p != 'autres')
    valeurs, remarques = [], []
    for p in parts:
        x = v[p]
        if x < 0:
            if p in ('cotisations', 'revenu', 'societes', 'tva', 'production', 'impots', 'indirects'):
                remarques.append(f'part « {p} » négative dans la source ({x:.1f}), gardée')
            elif x > -tolerance(c['TR']):
                x = 0.0
            else:
                return None, [], f'part « {p} » négative par différence ({x:.1f})'
        valeurs.append(x)
    if abs(sum(valeurs) - c['TR']) > tolerance(c['TR']):
        return None, [], 'la somme des parts ne fait pas le total des recettes'
    return valeurs, remarques, None


# --- le choix du rangement d'un pays -------------------------------------------------------------------------------------

def choisir(essais):
    """essais = [(parts, {année: résultat})], du plus détaillé au plus grossier : le premier qui garde au moins 80 % des années du plus complet
    et va aussi loin que lui. Un pays n'a qu'une liste de parts."""
    bonnes = [{a for a, r in x.items() if r[0] is not None} for _, x in essais]
    if not any(bonnes):
        return essais[0] if essais else (None, {})
    n, fin = max(len(b) for b in bonnes), max(max(b) for b in bonnes if b)
    return next(e for e, b in zip(essais, bonnes) if len(b) >= 0.8 * n and b and max(b) == fin)


def sauts(annees, parts):
    """Contrôle 4 : [(année, part, points)] quand une part bouge de plus de 8 points du total d'une année à la suivante."""
    res = []
    for a in sorted(annees):
        if a - 1 in annees:
            av, ap = annees[a - 1], annees[a]
            if sum(av) and sum(ap):
                for p, x, y in zip(parts, av, ap):
                    d = 100 * (y / sum(ap) - x / sum(av))
                    if abs(d) > SEUIL_SAUT:
                        res.append((a, p, round(d, 1)))
    return res


def montant(x):
    """En millions : entier, une décimale sous 1 000."""
    return int(round(x)) if abs(x) >= 1000 else round(x, 1)


# --- garde-fou -----------------------------------------------------------------------------------------------------------

PERTE_TOLEREE = 0.02      # pour les seules fiches de second niveau ; ailleurs, aucune valeur ne disparaît
# ce que le programme retire exprès : ni repris de la veille, ni compté comme une perte
RETRAITS = {('IS', 'totaux.dette'): 'creux anormal fin 2024 dans le jeu de l’OCDE (1 989 215 millions de couronnes, entre 2 919 084 au trimestre d’avant '
                                    'et 2 378 573 au trimestre d’après) : la série entière n’est pas publiée'}
PARTS_FINES = {'retraites', 'aides', 'dette', 'revenu', 'societes', 'tva', 'production', 'consommation', 'cotisations', 'patrimoine'}
CHAMPS_TOTAUX = ('depenses', 'recettes', 'habitants', 'pib', 'dette')


def valeurs_publiees(budgets, fiches):
    """{champ: {pays ou monnaie: {cases remplies}}}."""
    res = {}

    def noter(champ, qui, cases):
        if cases:
            res.setdefault(champ, {}).setdefault(qui, set()).update(cases)
    for code, p in budgets['pays'].items():
        for axe in ('depenses', 'recettes'):
            noter(f'parts des {axe}', code, set(p.get(axe, {}).get('annees', {})))
        for champ in CHAMPS_TOTAUX:
            noter(f'totaux.{champ}', code, {a for a, t in p.get('totaux', {}).items() if t.get(champ) is not None})
    for champ in ('change', 'changeAvantEuro'):
        for qui, x in budgets.get(champ, {}).items():
            noter(champ, qui, set(x))
    for code, fiche in fiches.items():
        for part in fiche.get('details', {}).values():
            noter('fiches', code, {(k, a) for a, v in part['annees'].items() for k, x in zip(part['parts'], v) if x is not None})
    return res


def reprendre(avant, apres):
    """Une valeur publiée la veille et absente aujourd'hui est gardée telle quelle dans `apres`, et notée dans `apres['gardees']`. Rien n'est repris d'un
    pays qui change de source ou de monnaie, ni d'une liste de parts qui change : le garde-fou refuse alors."""
    gardees = {}

    def noter(champ, qui, annee):
        gardees.setdefault(champ, {}).setdefault(qui, []).append(annee)
    for code, a in avant['pays'].items():
        b = apres['pays'].get(code)
        if not b or (a.get('source'), a.get('monnaie')) != (b.get('source'), b.get('monnaie')):
            continue
        totaux = b.setdefault('totaux', {})
        for axe in ('depenses', 'recettes'):
            x, y = a.get(axe), b.get(axe)
            if x and y and x['parts'] == y['parts']:
                for an in sorted(set(x['annees']) - set(y['annees'])):
                    y['annees'][an] = x['annees'][an]
                    if axe in a.get('totaux', {}).get(an, {}):      # les parts gardées vont avec leur total
                        totaux.setdefault(an, {})[axe] = a['totaux'][an][axe]
                    noter(f'parts des {axe}', code, an)
                y['annees'] = dict(sorted(y['annees'].items()))
        for an, t in a.get('totaux', {}).items():
            for champ, v in t.items():
                if champ not in totaux.get(an, {}) and (code, f'totaux.{champ}') not in RETRAITS:
                    totaux.setdefault(an, {})[champ] = v
                    noter(f'totaux.{champ}', code, an)
                    if champ == 'dette' and 'detteSource' in a:
                        b['detteSource'] = a['detteSource']
        b['totaux'] = dict(sorted(totaux.items()))
    monnaies = {p.get('monnaie') for p in apres['pays'].values()}
    for champ, utiles in (('change', monnaies), ('changeAvantEuro', set(apres['pays']))):
        for qui, x in avant.get(champ, {}).items():
            y = apres.get(champ, {}).get(qui, {})
            perdues = sorted(set(x) - set(y)) if qui in utiles else []
            if perdues:
                apres.setdefault(champ, {})[qui] = dict(sorted({**y, **{an: x[an] for an in perdues}}.items()))
                for an in perdues:
                    noter(champ, qui, an)
    if gardees:
        apres['gardees'] = gardees
    return apres


def perte(avant, apres, fiches_avant=None, fiches_apres=None):
    """Contrôle 5 : la raison de ne rien écrire, ou None. Se lit après `reprendre` : il ne reste que ce qui n'a pas pu être gardé."""
    raisons = []
    partis = sorted(set(avant['pays']) - set(apres['pays']))
    if partis:
        raisons.append(f"pays qui disparaissent : {', '.join(partis)}")
    for code in sorted(set(avant['pays']) & set(apres['pays'])):
        a, b = avant['pays'][code], apres['pays'][code]
        if a.get('monnaie') != b.get('monnaie'):
            raisons.append(f"{code} : la monnaie passe de {a.get('monnaie')} à {b.get('monnaie')}")
        if a.get('source') != b.get('source'):
            raisons.append(f"{code} : la source passe de {a.get('source')} à {b.get('source')}")
        for axe in ('depenses', 'recettes'):
            perdues = sorted(set(a.get(axe, {}).get('parts', [])) & PARTS_FINES - set(b.get(axe, {}).get('parts', [])))
            if perdues:
                raisons.append(f"{code}, {axe} : la liste des parts s'appauvrit ({', '.join(perdues)})")
    vieux, neuf = valeurs_publiees(avant, fiches_avant or {}), valeurs_publiees(apres, fiches_apres or {})
    for champ, par_qui in vieux.items():
        nouveau = neuf.get(champ, {})
        par_qui = {q: x for q, x in par_qui.items() if (q, champ) not in RETRAITS}
        if champ == 'change':                                     # une monnaie que plus aucun pays n'a : son change n'a plus d'objet
            par_qui = {q: x for q, x in par_qui.items() if q in {p.get('monnaie') for p in apres['pays'].values()}}
        total = sum(len(x) for x in par_qui.values())
        perdu = sum(len(x - nouveau.get(q, set())) for q, x in par_qui.items())
        vides = sorted(q for q in par_qui if not nouveau.get(q))
        if vides:
            raisons.append(f"{champ} : plus rien pour {', '.join(vides[:10])}")
        if perdu > (PERTE_TOLEREE * total if champ == 'fiches' else 0):
            raisons.append(f'{champ} : {perdu} valeurs disparaissent sur {total}')
    return ' ; '.join(raisons) or None


def perte_matieres(avant, apres):
    """Aucune série ne disparaît, ne raccourcit ni ne perd de valeurs."""
    for code, x in avant.items():
        if isinstance(x, dict) and 'valeurs' in x:
            y = apres.get(code)
            if not y or len(y['valeurs']) < len(x['valeurs']) or sum(v is not None for v in y['valeurs']) < sum(v is not None for v in x['valeurs']):
                return f'{code} disparaît ou raccourcit'
    return None
