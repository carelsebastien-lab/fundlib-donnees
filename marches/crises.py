"""Les crises, d'après les clôtures du S&P 500 (fonds SPY) : la même règle pour toutes, celles de demain comprises (29/12/2026).

Une crise s'ouvre quand le S&P 500 a perdu au moins 15 % depuis son plus haut des douze derniers mois ; elle part de ce plus haut et va jusqu'à son plus bas. Elle
est finie quand il a retrouvé son plus haut, ou quand douze mois ont passé sans nouveau plus bas. Le nom est le seul mot choisi à la main.
"""
SEUIL, AN = 0.15, 365
NOMS = {'2007': 'Crise financière', '2010': 'Dette grecque', '2011': 'Dette de l’euro', '2018': 'Fin 2018', '2020': 'Covid', '2022': 'Inflation et taux', '2025': 'Droits de douane'}
TOLERANCE = 5  # jours entre la date de la crise et la clôture connue la plus proche


def crises(s):
    """[(jour du plus haut, jour du plus bas)], d'après [(jour, clôture)] triés ; le plus bas d'une crise en cours est le plus bas à ce jour."""
    res, i = [], 0
    haut, bas, depuis = None, None, 0
    for i, (j, c) in enumerate(s):
        if haut is None:
            fenetre = [x for x in s[max(0, i - 260):i + 1] if x[0] > j - AN and x[0] >= depuis]
            h = max(fenetre, key=lambda x: (x[1], x[0]))
            if c <= h[1] * (1 - SEUIL):
                haut, bas = h, (j, c)
            continue
        if c < bas[1]:
            bas = (j, c)
        elif c >= haut[1] or j - bas[0] > AN:
            res.append((haut[0], bas[0]))
            haut, depuis = None, bas[0]
    if haut:
        res.append((haut[0], bas[0]))
    return res


def nom(debut):
    """« Crise financière » ; une crise nouvelle s'appelle « Baisse de 2031 » tant que personne ne l'a nommée."""
    return NOMS.get(str(debut.year), f'Baisse de {debut.year}')


def proche(s, j):
    """La clôture la plus proche de ce jour, à cinq jours près ; None sans."""
    from bisect import bisect_left
    i = bisect_left(s, (j,))
    autour = [x for x in s[max(0, i - 1):i + 1] if abs(x[0] - j) <= TOLERANCE]
    return min(autour, key=lambda x: abs(x[0] - j))[1] if autour else None
