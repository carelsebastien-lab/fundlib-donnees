"""Colonnes communes aux comptes américains (EDGAR) et européens (ESEF) : bilan et historique.

Des constats chiffrés, jamais un conseil. Une grandeur absente donne une case vide : rien n'est deviné.
"""

# Colonnes tirées de l'historique : (code, borne basse, borne haute). Au-delà des bornes, le chiffre est écarté, sauf AU_MOINS.
HISTORIQUE = [('ca_5', -0.9, 3), ('ca_10', -0.9, 3), ('fcf_5', -0.9, 3), ('fcf_10', -0.9, 3),
              ('pertes_5', 0, 5), ('pertes_10', 0, 10), ('benefice_10', -1, 50)]
# Fonds de roulement ÷ dettes financières à long terme ; 50 : au moins 50 fois, ou aucune dette à long terme.
COUVERTURE = ('couverture_fdr', -50, 50)
# Montants du bilan, en millions de la devise des comptes ; « actions_m » : nombre moyen d'actions de l'exercice (dilué), en millions.
MONTANTS = ['cp_m', 'incorporels_m', 'actif_ct_m', 'dettes_m', 'treso_m', 'dette_fin_m', 'actions_m']


# Montants de l'exercice (24/12/2026), en millions de la devise des comptes, en fin de ligne : chiffre d'affaires et flux de
# trésorerie libre (flux d'exploitation - investissements). Avec net_m, ils font les courbes « Ses comptes » de la fiche.
RESULTATS = ['ca_m', 'fcf_m']
# Le fichier que l'appli lit pour toutes les sociétés à la fois garde six exercices ; tous les exercices lus vont dans
# l'historique (historique-us.json, dans .cache/), que historique/decouper.py range en 64 paquets.
GARDEES = 6


def borne(x, lo, hi, chiffres=4):
    return round(x, chiffres) if x is not None and lo <= x <= hi else None


def au_plus(x, lo, hi, chiffres=4):
    """Comme borne, mais au-delà de la borne haute c'est elle qui est écrite : elle se lit « au moins ». Pour un chiffre que l'on compare à un seuil ou que
    l'on range : vide, une société qui le tient mieux que toutes les autres passerait pour une société dont la donnée manque."""
    return borne(min(x, float(hi)), lo, hi, chiffres) if x is not None else None


# Les ratios écrits à leur borne haute quand ils la dépassent : la liquidité (50 : l'actif à court terme fait au moins 50 fois le passif à court terme) et la
# hausse du bénéfice en dix ans (50 : au moins 50 fois en plus). Ailleurs, un tel chiffre est presque toujours une erreur ou un dénominateur presque nul.
AU_MOINS = {'liquidite', 'benefice_10'}


def dans_ses_bornes(code, x, lo, hi):
    return (au_plus if code in AU_MOINS else borne)(x, lo, hi)


def historique(serie, an):
    """serie : {année: {'ca': …, 'net': …, 'fcf': …}} ; an : l'année de l'exercice. Renvoie les colonnes HISTORIQUE."""
    def val(annee, k):
        return serie.get(annee, {}).get(k)

    def croissance(k, n):
        a, b = val(an - n, k), val(an, k)
        if a is None or b is None or a <= 0 or b <= 0:
            return None  # un point de départ ou d'arrivée négatif : pas de taux annuel qui ait un sens
        return (b / a) ** (1 / n) - 1

    def pertes(n):
        nets = [val(an - i, 'net') for i in range(n)]
        return None if any(x is None for x in nets) else sum(1 for x in nets if x < 0)

    def moyenne(annees):
        xs = [val(a, 'net') for a in annees]
        return None if any(x is None for x in xs) else sum(xs) / len(xs)

    # le bénéfice des trois dernières années comparé à celui des trois premières des dix ans (le critère de croissance de Graham,
    # mesuré ici sur le bénéfice total : les nombres d'actions publiés il y a dix ans ne tiennent pas compte des divisions d'actions)
    fin, debut = moyenne([an, an - 1, an - 2]), moyenne([an - 9, an - 8, an - 7])
    r = {
        'ca_5': croissance('ca', 5), 'ca_10': croissance('ca', 10),
        'fcf_5': croissance('fcf', 5), 'fcf_10': croissance('fcf', 10),
        'pertes_5': pertes(5), 'pertes_10': pertes(10),
        'benefice_10': fin / debut - 1 if fin is not None and debut is not None and debut > 0 else None,
    }
    return [dans_ses_bornes(c, r[c], lo, hi) for c, lo, hi in HISTORIQUE]


def flux_libre(v):
    """Le flux de trésorerie libre d'un exercice (v : ses grandeurs) : flux d'exploitation - investissements ; None s'il manque l'un des deux."""
    a, b = v.get('flux_exploitation'), v.get('investissements')
    return a - b if a is not None and b is not None else None


def resultats(ca, fcf):
    """Les valeurs de RESULTATS, en millions. Une grandeur inconnue : None."""
    return [round(x / 1e6, 3) if x is not None else None for x in (ca, fcf)]


def bilan(cp, goodwill, incorporels, actif_ct, passif_ct, dettes, treso, dette_fin, dette_lt, actions):
    """Les montants du bilan (en millions) et la couverture du fonds de roulement. Une grandeur inconnue : None."""
    couverture = None
    if actif_ct is not None and passif_ct is not None:
        fdr = actif_ct - passif_ct
        if dette_lt:
            couverture = fdr / dette_lt
        elif fdr > 0:
            couverture = 50.0  # pas de dette à long terme publiée
    m = lambda x: round(x / 1e6, 3) if x is not None else None
    # un bilan sans écart d'acquisition ni incorporel publiés n'en a pas : zéro, si les capitaux propres sont connus
    inc = None if cp is None else (goodwill or 0) + (incorporels or 0)
    montants = [m(cp), m(inc), m(actif_ct), m(dettes), m(treso), m(dette_fin), m(actions) if actions and actions > 0 else None]
    return au_plus(couverture, COUVERTURE[1], COUVERTURE[2]), montants


# Méthodes publiées (essai 111, 10/12/2026), après les montants :
# - piotroski : le score F de Joseph Piotroski (2000), de 0 à 9 ; vide si l'un des neuf signaux ne se mesure pas ;
# - piotroski_signaux : les signaux marqués, un bit chacun dans l'ordre de SIGNAUX_PIOTROSKI (bit 0 = le premier) ;
# - altman_sans_prix : le score Z d'Edward Altman (1968) sans sa part de marché, 1,2 X1 + 1,4 X2 + 3,3 X3 + 1,0 X5 ;
#   l'appli ajoute 0,6 × capitalisation ÷ dettes totales avec le cours du jour ;
# - roc_greenblatt : résultat d'exploitation ÷ (fonds de roulement d'exploitation + immobilisations corporelles nettes),
#   la « rentabilité du capital » de Joel Greenblatt (« The Little Book That Beats the Market », 2005) ; 100 : au moins 100 ;
#   vide quand ce capital est nul ou négatif, le rapport n'a alors plus de sens ;
# - piotroski_sur : le nombre de signaux mesurés (9, ou 8 quand un seul manque, souvent la marge brute) ;
# - piotroski_mesures : les signaux mesurés, un bit chacun (même ordre que piotroski_signaux) ;
# - ebit_m : le résultat d'exploitation, en millions, pour le rendement d'exploitation (÷ valeur d'entreprise) calculé
#   dans l'appli avec le cours ;
# - net_m (11/12/2026) : le résultat net (part du groupe), en millions ; avec cp_m et actions_m, l'appli trace le PER et le
#   cours sur valeur comptable dans le temps (cours du jour ÷ bénéfice ou capitaux propres par action du dernier exercice publié).
METHODES = ['piotroski', 'piotroski_signaux', 'altman_sans_prix', 'roc_greenblatt', 'ebit_m', 'piotroski_sur', 'piotroski_mesures', 'net_m']
SIGNAUX_PIOTROSKI = ['rentable', 'flux_positif', 'rentabilite_en_hausse', 'flux_superieur_au_benefice', 'dette_lt_en_baisse',
                     'liquidite_en_hausse', 'pas_de_nouvelles_actions', 'marge_brute_en_hausse', 'rotation_en_hausse']


def methodes(cur, prec, avant):
    """cur, prec, avant : grandeurs de l'exercice et des deux précédents (None si inconnu), dans la devise des comptes :
    actif (total du bilan), net, cfo (flux d'exploitation), ca, brut (marge brute en montant), dette_lt, actif_ct, passif_ct,
    actions, reserves (résultats non distribués), ebit (résultat d'exploitation), immo (immobilisations corporelles nettes),
    treso, dette_ct (emprunts à court terme). Renvoie les valeurs de METHODES, dans l'ordre."""
    cur, prec, avant = cur or {}, prec or {}, avant or {}

    def g(d, k):
        x = d.get(k)
        return x if isinstance(x, (int, float)) else None

    def debut(d, p):  # le total du bilan au début de l'exercice ; à défaut, celui de la fin
        return g(p, 'actif') or g(d, 'actif')

    def roa(d, p):
        a, n = debut(d, p), g(d, 'net')
        return n / a if a and a > 0 and n is not None else None

    def levier(d, p):  # dette à long terme ÷ total moyen du bilan
        a1, a0 = g(d, 'actif'), g(p, 'actif') or g(d, 'actif')
        dl = g(d, 'dette_lt')
        return (dl or 0) / ((a1 + a0) / 2) if a1 and a0 and a1 + a0 > 0 and dl is not None else None

    def liquidite(d):
        return g(d, 'actif_ct') / g(d, 'passif_ct') if g(d, 'actif_ct') is not None and g(d, 'passif_ct') else None

    def marge(d):
        return g(d, 'brut') / g(d, 'ca') if g(d, 'brut') is not None and g(d, 'ca') else None

    def rotation(d, p):
        a = debut(d, p)
        return g(d, 'ca') / a if a and a > 0 and g(d, 'ca') is not None else None

    def compare(x, y, f):
        return None if x is None or y is None else f(x, y)

    roa1, roa0 = roa(cur, prec), roa(prec, avant)
    lev1, lev0 = levier(cur, prec), levier(prec, avant)
    a_debut = debut(cur, prec)
    signaux = [
        None if roa1 is None else roa1 > 0,
        None if g(cur, 'cfo') is None else g(cur, 'cfo') > 0,
        compare(roa1, roa0, lambda x, y: x > y),
        None if g(cur, 'cfo') is None or g(cur, 'net') is None or not a_debut else g(cur, 'cfo') > g(cur, 'net'),
        # la dette à long terme rapportée au bilan ne monte pas (une société sans dette à long terme marque le point)
        compare(lev1, lev0, lambda x, y: x < y or x == y == 0),
        compare(liquidite(cur), liquidite(prec), lambda x, y: x > y),
        # un nombre d'actions retrouvé par le bénéfice par action (arrondi) : 1 % d'écart ne compte pas comme une émission
        compare(g(cur, 'actions'), g(prec, 'actions'), lambda x, y: x <= y * (1.01 if cur.get('actions_estime') or prec.get('actions_estime') else 1)),
        compare(marge(cur), marge(prec), lambda x, y: x > y),
        compare(rotation(cur, prec), rotation(prec, avant), lambda x, y: x > y),
    ]
    # un seul signal non mesurable (le plus souvent la marge brute, que beaucoup de sociétés européennes ne publient pas)
    # donne un score sur 8, dit comme tel ; au-delà, pas de score
    mesures = [x is not None for x in signaux]
    if sum(mesures) < 8:
        score, bits, sur, masque = None, None, None, None
    else:
        score, bits = sum(1 for x in signaux if x), sum(1 << i for i, x in enumerate(signaux) if x)
        sur, masque = sum(mesures), sum(1 << i for i, m in enumerate(mesures) if m)
    a = g(cur, 'actif')
    altman = None
    if a and a > 0 and all(g(cur, k) is not None for k in ('actif_ct', 'passif_ct', 'reserves', 'ebit', 'ca')):
        altman = (1.2 * (g(cur, 'actif_ct') - g(cur, 'passif_ct')) + 1.4 * g(cur, 'reserves') + 3.3 * g(cur, 'ebit') + 1.0 * g(cur, 'ca')) / a
    roc = None
    if all(g(cur, k) is not None for k in ('ebit', 'actif_ct', 'passif_ct', 'immo')):
        # fonds de roulement d'exploitation : sans la trésorerie ni les emprunts à court terme
        fdr = (g(cur, 'actif_ct') - (g(cur, 'treso') or 0)) - (g(cur, 'passif_ct') - (g(cur, 'dette_ct') or 0))
        capital = fdr + g(cur, 'immo')
        roc = g(cur, 'ebit') / capital if capital > 0 else None
    ebit = g(cur, 'ebit')
    net = g(cur, 'net')
    return [score, bits, borne(altman, -50, 50, 3), au_plus(roc, -10, 100), round(ebit / 1e6, 3) if ebit is not None else None, sur, masque,
            round(net / 1e6, 3) if net is not None else None]


def ecarter(colonnes, lignes):
    """Retire, de lignes déjà prêtes (du plus ancien exercice au plus récent), les chiffres que les autres démentent (28/12/2026) :
    - un nombre d'actions plus de vingt fois plus grand ou plus petit que celui des deux exercices voisins, eux du même ordre (Longeveron 2024 :
      9 411 millions entre 2 et 18 ; Repay 2022) : une erreur d'unité dans le rapport, pas un regroupement, qui durerait ;
    - une dette financière plus grande que toutes les dettes : le total des dettes est lu en partie quand il ne remplit pas le bilan (CSN), sinon c'est la
      dette financière qui est fausse, et avec elle les ratios qu'elle porte.
    Une case vide n'est jamais un chiffre faux. Renvoie les lignes corrigées, sans toucher celles qu'on lui donne."""
    rang = {c: i for i, c in enumerate(colonnes)}
    lignes = [list(l) for l in lignes]
    if any(c not in rang for c in ('actions_m', 'dettes_m', 'dette_fin_m', 'cp_m', 'actif_ct_m')):
        return lignes
    avant = [l[rang['actions_m']] for l in lignes]
    for i in range(1, len(lignes) - 1):
        a, x, b = avant[i - 1:i + 2]
        if a and x and b and 0.2 <= a / b <= 5 and not (1 / 20 <= x / a <= 20 or 1 / 20 <= x / b <= 20):
            lignes[i][rang['actions_m']] = None
    for l in lignes:
        fin, dettes, cp, actif_ct = (l[rang[c]] for c in ('dette_fin_m', 'dettes_m', 'cp_m', 'actif_ct_m'))
        if not fin or dettes is None or fin <= 1.05 * dettes + 1:
            continue
        if dettes == 0 or cp is not None and actif_ct is not None and cp + dettes < 0.9 * actif_ct:
            l[rang['dettes_m']] = None
        else:
            for c in ('dette_fin_m', 'dette', 'roic', 'couverture_fdr', 'roc_greenblatt'):
                if c in rang:
                    l[rang[c]] = None
    return lignes


# Entre le bénéfice par action que l'appli recalcule (net_m ÷ actions_m) et le publié ; hors de là, pas de nombre d'actions.
ACCORD_DU_PER = (0.67, 1.5)


def per_juste(net_m, actions_m, par_action):
    """L'appli calcule le PER avec net_m ÷ actions_m : faux quand ce quotient est de signe opposé au bénéfice par action publié, ou s'en écarte trop
    (net_m d'avant un retraitement, dividendes de préférence qui pèsent autant que le reste, unité fausse). Sans net_m ou sans bénéfice par action,
    rien à comparer. Même règle que pour les sociétés à deux places."""
    if net_m is None or par_action is None:
        return True
    if not par_action:
        return not net_m
    bas, haut = ACCORD_DU_PER
    return bas <= net_m / actions_m / par_action <= haut


# Les chiffres regardés pour dire qu'un exercice est incomplet (le recensement des manques).
ESSENTIELS = ['roic', 'marge', 'marge_fcf', 'croissance', 'dette', 'liquidite', 'cp_m', 'actif_ct_m', 'dettes_m', 'treso_m', 'actions_m']


def manques_ligne(colonnes, ligne):
    """Les chiffres essentiels absents du dernier exercice."""
    v = dict(zip(colonnes, ligne))
    return [c for c in ESSENTIELS if v.get(c) is None]


def chemin_historique(racine):
    """Tous les exercices lus d'EDGAR, le temps d'une préparation : jamais publié tel quel (dossier ignoré par git)."""
    import os
    return os.path.join(racine, '.cache', 'historique-us.json')


def ecrire_historique(racine, colonnes, societes):
    import json
    import os
    chemin = chemin_historique(racine)
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, 'w') as f:
        json.dump({'colonnes': colonnes, 'societes': societes}, f, ensure_ascii=False, separators=(',', ':'))


def ecrire_manques(chemin, source, manques):
    """manques : {symbole: {'nom', 'raison', 'manque'?}}. raison : non_relie, sans_rapport, sans_comptes, illisible, incomplet."""
    import json
    from datetime import date
    with open(chemin, 'w') as f:
        json.dump({'source': source, 'prepare_le': date.today().isoformat(), 'societes': dict(sorted(manques.items()))},
                  f, ensure_ascii=False, separators=(',', ':'))
