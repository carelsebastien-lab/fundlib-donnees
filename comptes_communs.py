"""Colonnes communes aux comptes américains (EDGAR) et européens (ESEF) : bilan et historique.

Des constats chiffrés, jamais un conseil. Une grandeur absente donne une case vide : rien n'est deviné.
"""

# Colonnes tirées de l'historique : (code, borne basse, borne haute). Au-delà des bornes, le chiffre est écarté.
HISTORIQUE = [('ca_5', -0.9, 3), ('ca_10', -0.9, 3), ('fcf_5', -0.9, 3), ('fcf_10', -0.9, 3),
              ('pertes_5', 0, 5), ('pertes_10', 0, 10), ('benefice_10', -1, 50)]
# Fonds de roulement ÷ dettes financières à long terme ; 50 : aucune dette à long terme.
COUVERTURE = ('couverture_fdr', -50, 50)
# Montants du bilan, en millions de la devise des comptes ; « actions_m » : nombre moyen d'actions de l'exercice (dilué), en millions.
MONTANTS = ['cp_m', 'incorporels_m', 'actif_ct_m', 'dettes_m', 'treso_m', 'dette_fin_m', 'actions_m']


def borne(x, lo, hi, chiffres=4):
    return round(x, chiffres) if x is not None and lo <= x <= hi else None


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
    return [borne(r[c], lo, hi) for c, lo, hi in HISTORIQUE]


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
    return borne(couverture, COUVERTURE[1], COUVERTURE[2]), montants


# Les chiffres regardés pour dire qu'un exercice est incomplet (le recensement des manques).
ESSENTIELS = ['roic', 'marge', 'marge_fcf', 'croissance', 'dette', 'liquidite', 'cp_m', 'actif_ct_m', 'dettes_m', 'treso_m', 'actions_m']


def manques_ligne(colonnes, ligne):
    """Les chiffres essentiels absents du dernier exercice."""
    v = dict(zip(colonnes, ligne))
    return [c for c in ESSENTIELS if v.get(c) is None]


def ecrire_manques(chemin, source, manques):
    """manques : {symbole: {'nom', 'raison', 'manque'?}}. raison : non_relie, sans_rapport, sans_comptes, illisible, incomplet."""
    import json
    from datetime import date
    with open(chemin, 'w') as f:
        json.dump({'source': source, 'prepare_le': date.today().isoformat(), 'societes': dict(sorted(manques.items()))},
                  f, ensure_ascii=False, separators=(',', ':'))
