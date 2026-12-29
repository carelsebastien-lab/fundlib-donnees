"""Les comptes des sociétés relevées dans leurs tableaux pluriannuels et leurs états publiés (esef/releves_pluriannuels.json, écrit par relever.py et
prouvé par verifier_releves.py).

Les six derniers exercices vont dans comptes-europe.json (mêmes colonnes et mêmes calculs que les autres sociétés, « source » : « site ») ; les plus
anciens (chiffre d'affaires et résultat net part du groupe) dans esef/historique_pluriannuel.json, que historique/decouper.py ajoute aux paquets.

    python3 esef/comptes_pluriannuels.py
"""
import csv
import json
import os
import sys
from datetime import date

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path[:0] = [RACINE, ICI]
import construire_comptes_europe as europe  # noqa: E402
from comptes_communs import GARDEES, ecarter, ecrire_manques, manques_ligne  # noqa: E402
from verifier_releves import RELEVES, SANS_SIGNE, valeur  # noqa: E402

UNITE = 1_000_000  # les montants relevés sont en millions de la devise
ANCIENS = os.path.join(ICI, 'historique_pluriannuel.json')


def montant(cle, case):
    v = valeur(case['texte'])
    if cle in SANS_SIGNE:
        v = abs(v)
    return v * (case.get('unite', 1) if cle.startswith('actions') else UNITE // (1000 if case.get('milliers') else 1))


def grandeurs_de(cases, loyers):
    """{clé: case} d'un exercice -> les grandeurs sous les noms du lecteur européen."""
    g = {k: montant(k, c) for k, c in cases.items()}
    if 'actions_ord' in g or 'actions_pref' in g:
        ordinaires, preference = g.pop('actions_ord', None), g.pop('actions_pref', None)
        if ordinaires is not None and preference is not None:
            g['actions'] = ordinaires + preference
    # un montant que les comptes donnent en deux lignes (« clé » et « clé_bis ») : la somme des deux, ou rien
    for cle in [k for k in cases if k.endswith('_bis')]:
        base, ajout = cle[:-4], g.pop(cle, None)
        if ajout is None or g.get(base) is None:
            g.pop(base, None)
        else:
            g[base] += ajout
    lt, ct = g.pop('dette_lt', None), g.pop('dette_ct', None)
    if lt is not None and ct is not None:
        g['dette'] = {'totale': lt + ct, 'lt': lt, 'ct': ct, 'loyers_compris': loyers == 'compris'}
    return g


def exercices(societe):
    """[(fin, {'N': …, 'N-1': …})] : les exercices qui ont un chiffre d'affaires ou un résultat net. La croissance et la dilution comparent
    deux années d'un même document (la plus récente présentation des deux)."""
    cases = societe['exercices']
    autres = {(c['fin'], c['cle'], c['doc']): c for c in societe['controles']}
    res = []
    for fin in sorted(cases):
        g = grandeurs_de(cases[fin], societe['loyers'])
        if 'ca' not in g and 'net' not in g:
            continue
        avant_fin = f"{int(fin[:4]) - 1}{fin[4:]}"
        avant = dict(cases.get(avant_fin, {}))
        for cle in ('ca', 'actions', 'actions_bis', 'actions_ord', 'actions_pref'):
            if cle in cases[fin]:
                doc = cases[fin][cle]['doc']
                meme = avant.get(cle) if avant.get(cle, {}).get('doc') == doc else autres.get((avant_fin, cle, doc))
                # la dilution ne compare que deux nombres de même nature (même ligne : dilué avec dilué)
                if meme and (cle == 'ca' or meme['libelle'] == cases[fin][cle]['libelle']):
                    avant[cle] = meme
                else:
                    avant.pop(cle, None)
        res.append((fin, {'N': g, 'N-1': grandeurs_de(avant, societe['loyers'])}))
    return res


def perimetre(societe, an):
    """Les activités que le chiffre d'affaires de cet exercice exclut (lignes « perimetre » de la liste)."""
    return frozenset(a for a, annees in societe.get('perimetres', {}).items() if an in annees)


def ecarter_les_melanges(societe, colonnes, lignes_publiees):
    """Vide ce qui mêlerait deux périmètres : une croissance entre deux exercices dont l'un exclut une activité que l'autre comprend, une marge
    dont le résultat ou le flux comprend une activité absente des ventes, et le score de Piotroski (il compare résultats et bilans de trois
    exercices) dès que le périmètre diffère, ou quand une activité sortie des ventes est encore dans le résultat de l'année ou de la précédente."""
    rang = {c: i for i, c in enumerate(colonnes)}
    lus = {europe.annee(fin) for fin in societe['exercices']}
    melees = {int(a) for a in societe.get('melanges', {}).get('marge', {})}
    for ligne in lignes_publiees:
        an = europe.annee(ligne[0])
        def vider(*noms):
            for c in noms:
                if c in rang:
                    ligne[rang[c]] = None
        def differe(n):
            return perimetre(societe, an) != perimetre(societe, an - n)
        for c, n in (('croissance', 1), ('ca_5', 5), ('ca_10', 10), ('fcf_5', 5), ('fcf_10', 10)):
            if differe(n):
                vider(c)
        if differe(1) or (an - 2 in lus and differe(2)) or (perimetre(societe, an) and melees & {an, an - 1}):
            vider(*[c for c in colonnes if c.startswith('piotroski')])
        for colonne, annees in societe.get('melanges', {}).items():
            if ligne[0][:4] in annees:
                vider(colonne)
    return lignes_publiees


PART_ABANDONNEE = 0.5


def ecarter_quand_l_abandon_domine(societe, colonnes, lignes_publiees):
    """Quand la part du groupe dans le résultat des activités abandonnées (case « abandon ») dépasse la moitié du résultat net, en valeur
    absolue, ce résultat ne dit plus rien de l'activité qui reste : ni rentabilité des capitaux propres ni part distribuée. Les scores et les
    moyennes publiés ne dérivent ni de l'une ni de l'autre."""
    rang = {c: i for i, c in enumerate(colonnes)}
    for ligne in lignes_publiees:
        cases = societe['exercices'].get(ligne[0], {})
        if 'abandon' not in cases or 'net' not in cases:
            continue
        if abs(montant('abandon', cases['abandon'])) > PART_ABANDONNEE * abs(montant('net', cases['net'])):
            for c in ('roe', 'distribution'):
                if c in rang:
                    ligne[rang[c]] = None
    return lignes_publiees


def lignes(societe, colonnes):
    """(les six derniers exercices en colonnes publiées, les plus anciens [{fin, ca_m, net_m, devise}])."""
    lus = exercices(societe)
    toutes = ecarter_les_melanges(societe, colonnes, ecarter(colonnes, europe.lignes_societe(lus)))
    toutes = ecarter_quand_l_abandon_domine(societe, colonnes, toutes)
    par_fin = dict(lus)
    i = {c: colonnes.index(c) for c in ('dette', 'incorporels_m')}
    for ligne in toutes:
        g = par_fin[ligne[0]]['N']
        lus_a_part = g.get('loyers') is not None or (g.get('loyers_lt') is not None and g.get('loyers_ct') is not None)
        if societe['loyers'] == 'a_part' and not lus_a_part:
            ligne[i['dette']] = None  # sans les loyers, le ratio serait trop bas
        if all(g.get(k) is None for k in ('goodwill', 'incorporels', 'incorporels_et_ecart')):
            ligne[i['incorporels_m']] = None  # pas lus : ce n'est pas zéro
    anciens = [{'fin': fin, 'ca_m': g['N'].get('ca', None) and g['N']['ca'] / UNITE, 'net_m': None if g['N'].get('net') is None else g['N']['net'] / UNITE,
                'devise': societe['devise']} for fin, g in lus[:-GARDEES]]
    return toutes[-GARDEES:], anciens


def dernier_document(societe):
    fin = max(societe['exercices'])
    return societe['documents'][next(iter(societe['exercices'][fin].values()))['doc']]['adresse']


def cotees_a_new_york():
    """Les symboles de edgar/deux-places.tsv : leurs comptes viennent des dépôts à la SEC, balisés par la société et plus complets qu'un relevé de page.
    Les écrire ici les retirerait de comptes-deux-places.json, qui ne prend pas une société déjà dans comptes-europe.json."""
    with open(os.path.join(RACINE, 'edgar', 'deux-places.tsv'), encoding='utf-8', newline='') as f:
        return {r['symbole'] for r in csv.DictReader(f, delimiter='\t')}


def main():
    publie = europe.lire_publie('comptes-europe.json')
    colonnes, societes = publie['colonnes'], publie['societes']
    with open(RELEVES, encoding='utf-8') as f:
        releves = json.load(f)['societes']
    with open(os.path.join(RACINE, 'manques-europe.json'), encoding='utf-8') as f:
        manques = json.load(f)['societes']
    with open(os.path.join(ICI, 'raisons-pluriannuel.tsv'), encoding='utf-8') as f:
        for r in csv.DictReader((l for l in f if not l.startswith('#')), delimiter='\t'):
            if r['symbole'] in manques and r['symbole'] not in societes:
                manques[r['symbole']] = {'nom': manques[r['symbole']]['nom'], 'raison': r['raison']}
    with open(os.path.join(ICI, 'rapports-allemagne.tsv'), encoding='utf-8') as f:
        esef = {r['symbole'] for r in csv.DictReader((l for l in f if not l.startswith('#')), delimiter='\t')}
    ailleurs = cotees_a_new_york()
    vieux, n = {}, 0
    for symbole, s in sorted(releves.items()):
        if symbole in ailleurs:
            print(f'{symbole} : cotée aussi à New York, ses comptes viennent de la SEC')
            continue
        if symbole in esef and symbole in societes:  # le rapport ESEF, balisé par la société, passe avant un relevé de page
            print(f'{symbole} : déjà lu dans son rapport ESEF, laissé tel quel')
            continue
        derniers, anciens = lignes(s, colonnes)
        if symbole in societes and societes[symbole].get('source') != 'site':
            print(f'{symbole} : déjà lu ailleurs, laissé tel quel')
            continue
        societes[symbole] = {'nom': s['nom'], 'devise': s['devise'], 'exercices': derniers, 'source': 'site', 'rapport': dernier_document(s)}
        if anciens:
            vieux[symbole] = anciens
        manques.pop(symbole, None)
        if absents := manques_ligne(colonnes, derniers[-1]):
            manques[symbole] = {'nom': s['nom'], 'raison': 'incomplet', 'manque': absents}
        n += len(derniers)
    ecrire_manques(os.path.join(RACINE, 'manques-europe.json'), 'Rapports ESEF (filings.xbrl.org)', manques)
    publie['societes'] = dict(sorted(societes.items()))
    publie['prepare_le'] = date.today().isoformat()
    with open(os.path.join(RACINE, 'comptes-europe.json'), 'w') as f:
        json.dump(publie, f, ensure_ascii=False, separators=(',', ':'))
    with open(ANCIENS, 'w', encoding='utf-8') as f:
        json.dump({'societes': vieux}, f, ensure_ascii=False, indent=0, separators=(',', ':'))
    print(f"{len(releves)} sociétés relevées, {n} exercices dans comptes-europe.json, {sum(map(len, vieux.values()))} plus anciens pour l'historique")


if __name__ == '__main__':
    main()
