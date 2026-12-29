"""Pourquoi une case des comptes américains est vide (29/12/2026) : une raison courte, tirée de ce que le programme a lu, sans rien supposer.

« non lu » veut dire : aucune étiquette connue ne le donne avec assez de preuve. La société peut ne pas le publier, ou le publier sous une
étiquette à elle, que companyfacts ne contient pas : rien dans l'archive ne permet de trancher."""

RAISONS = {
    'sans_ventes': 'aucune vente lue pour cet exercice',
    'cout_des_ventes_non_lu': 'ni marge brute ni coût des ventes lus',
    'exploitation_non_lue': 'résultat d\'exploitation non lu (banques et assureurs n\'en publient pas)',
    'amortissements_non_lus': 'amortissements non lus',
    'flux_non_lu': 'flux d\'exploitation non lu',
    'investissements_non_lus': 'achats d\'immobilisations non lus',
    'capitaux_non_lus': 'capitaux propres non lus',
    'capitaux_negatifs': 'capitaux propres négatifs ou nuls : le ratio n\'a pas de sens',
    'capital_investi_negatif': 'capital investi négatif ou nul : le ratio n\'a pas de sens',
    'dette_non_sure': 'dette financière non lue avec certitude',
    'bilan_sans_court_terme': 'bilan sans actif ou passif courant (banques, assureurs, foncières)',
    'sans_exercice_d_avant': 'pas d\'exercice précédent comparable',
    'sans_dividende_lu': 'aucun dividende lu',
    'perte': 'perte : le ratio n\'a pas de sens',
    'actions_non_lues': 'nombre moyen d\'actions non lu (souvent publié par catégorie d\'actions seulement)',
    'historique': 'historique trop court, incomplet ou parti d\'un montant négatif',
    'methode_incomplete': 'une des grandeurs de la méthode manque',
    'non_lu': 'non lu dans les rapports',
    'hors_bornes': 'calculé, mais hors des bornes habituelles : écarté',
}
HISTOIRE = ('ca_5', 'ca_10', 'fcf_5', 'fcf_10', 'pertes_5', 'pertes_10', 'benefice_10')
METHODE = ('piotroski', 'piotroski_signaux', 'piotroski_sur', 'piotroski_mesures', 'altman_sans_prix', 'roc_greenblatt')
MONTANT = {'cp_m': 'capitaux_non_lus', 'incorporels_m': 'capitaux_non_lus', 'actif_ct_m': 'bilan_sans_court_terme', 'actions_m': 'actions_non_lues',
           'ebit_m': 'exploitation_non_lue', 'ca_m': 'sans_ventes'}


def raison(colonne, v, ligne):
    """La raison (une clé de RAISONS) pour laquelle `ligne[colonne]` est vide. v : les grandeurs lues de l'exercice ; ligne : {colonne: valeur}."""
    sans_ventes = not v.get('ca')
    fcf_absent = 'flux_non_lu' if 'flux_exploitation' not in v else 'investissements_non_lus' if 'investissements' not in v else None
    cp = v.get('capitaux_propres')
    cp_absent = 'capitaux_non_lus' if cp is None else 'capitaux_negatifs' if cp <= 0 else None
    courant = 'bilan_sans_court_terme' if not v.get('actif_ct') or not v.get('passif_ct') else None
    dette = 'dette_non_sure' if ligne.get('dette_fin_m') is None else None
    if colonne in HISTOIRE:
        return 'historique'
    if colonne in METHODE:
        return 'methode_incomplete'
    if colonne in MONTANT:
        return MONTANT[colonne] if colonne != 'actif_ct_m' or 'actif_ct' not in v else 'non_lu'
    if colonne == 'fcf_m':
        return fcf_absent or 'non_lu'
    if colonne == 'marge':
        return 'sans_ventes' if sans_ventes else 'non_lu' if 'net' not in v else 'hors_bornes'
    if colonne == 'marge_brute':
        return 'sans_ventes' if sans_ventes else 'cout_des_ventes_non_lu' if 'brut' not in v and 'cout_ventes' not in v else 'hors_bornes'
    if colonne == 'marge_ebitda':
        return ('sans_ventes' if sans_ventes else 'exploitation_non_lue' if 'exploitation' not in v else
                'amortissements_non_lus' if 'amortissements' not in v else 'hors_bornes')
    if colonne == 'marge_fcf':
        return 'sans_ventes' if sans_ventes else fcf_absent or 'hors_bornes'
    if colonne == 'croissance':
        return 'sans_ventes' if sans_ventes else 'hors_bornes' if ligne.get('ca_m') is None else 'sans_exercice_d_avant'
    if colonne == 'roe':
        return 'non_lu' if 'net' not in v else cp_absent or 'hors_bornes'
    if colonne == 'roic':
        if 'exploitation' not in v:
            return 'exploitation_non_lue'
        if cp is None or dette:
            return dette or 'capitaux_non_lus'
        capital = cp + ((ligne.get('dette_fin_m') or 0) - (ligne.get('treso_m') or 0)) * 1e6
        return 'capital_investi_negatif' if capital <= 0 else 'hors_bornes'
    if colonne == 'dette':
        return cp_absent or dette or 'hors_bornes'
    if colonne == 'liquidite':
        return courant or 'hors_bornes'
    if colonne == 'couverture_fdr':
        return courant or dette or 'hors_bornes'
    if colonne == 'distribution':
        return 'sans_dividende_lu' if 'dividendes' not in v else 'perte' if v.get('net', 0) <= 0 else 'hors_bornes'
    if colonne == 'dilution':
        return 'actions_non_lues' if not v.get('actions') else 'sans_exercice_d_avant'
    if colonne == 'dette_fin_m':
        return 'dette_non_sure'
    return 'non_lu'


def raisons_des_vides(colonnes, ligne, v):
    """{colonne: raison} pour les cases vides d'une ligne."""
    d = dict(zip(colonnes, ligne))
    return {c: raison(c, v, d) for c, x in d.items() if x is None}
