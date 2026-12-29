"""Preuves des relevés pluriannuels (esef/releves_pluriannuels.json) contre les documents eux-mêmes.

1. Chaque nombre est retrouvé, tel qu'écrit, sur la ligne du libellé cité, dans la colonne de la bonne année (position des caractères
   sous l'en-tête des années, pdftotext -layout ; colonne du tableur pour un fichier Excel).
2. Les grandeurs des deux derniers exercices relues ailleurs (compte de résultat, bilan, flux, ou tableau pluriannuel) : les écarts sont dits.
3. Cohérences : marge, sauts, bilan possible.
4. « tirage » : 30 chiffres au hasard avec leur page rendue en image, à relire à l'œil.

5. Le résultat net ÷ les actions relevées retrouve le bénéfice dilué par action publié, à 0,5 % près, ou la raison est écrite.

    python3 esef/verifier_releves.py [dossier_des_documents]            (défaut : ../pluri-cache)
    python3 esef/verifier_releves.py tirage [dossier] [graine]
"""
import hashlib
import json
import os
import random
import re
import subprocess
import sys
from functools import lru_cache

ICI = os.path.dirname(os.path.abspath(__file__))
RELEVES = os.path.join(ICI, 'releves_pluriannuels.json')
CACHE = os.path.join(os.path.dirname(os.path.dirname(ICI)), 'pluri-cache')

# un nombre tel qu'écrit : « 1,234 », « (1,234) », « – 9,952 », « -391 », ou un tiret seul (case vide d'une colonne)
NOMBRE = re.compile(r'\(?(?:[-–−] ?)?\d{1,3}(?:,\d{3})+(?:\.\d+)?\)?|\(?(?:[-–−] ?)?\d+(?:\.\d+)?\)?|(?<![^\s])[-–−](?![^\s])')
# milliers séparés par une espace ou une apostrophe (« 10 947 », « 10’947 ») : seulement sur demande (option e=1), sinon une note et un montant
# voisins se colleraient
NOMBRE_ESPACE = re.compile(r'\(?(?:[-–−] ?)?(?<![\d,.])\d{1,3}(?:[ \u00a0\u2009\u202f\'’]\d{3})+(?![\d,])(?:\.\d+)?\)?|' + NOMBRE.pattern)
# une année d'en-tête, un appel de note collé permis (« 20221 »)
ANNEE = re.compile(r'(?<![\d,.])(?:3[01]\.(?:0[1-9]|1[0-2])\.)?(20[0-3]\d)(?:\d(?!\d))?(?![\d,.])')


def valeur(texte):
    """Le nombre écrit ; None pour un tiret. Parenthèses ou signe devant : négatif."""
    t = str(texte).strip()
    negatif = t.startswith('(') or t[:1] in '-–−'
    chiffres = re.sub(r'[^\d.]', '', t.replace(',', ''))
    if not chiffres:
        return None
    v = float(chiffres)
    return -v if negatif else v


@lru_cache(maxsize=64)
def pages(chemin_pdf):
    # le texte est gardé à côté du document (refait dès que le document est plus récent) : quarante documents se relisent sans les reconvertir
    texte = chemin_pdf + '.layout'
    if not os.path.exists(texte) or os.path.getmtime(texte) < os.path.getmtime(chemin_pdf):
        subprocess.run(['pdftotext', '-layout', chemin_pdf, texte], capture_output=True, check=True)
    with open(texte, 'rb') as f:
        brut = f.read().decode('utf-8', 'replace')
    # certains PDF glissent des caractères de commande dans une ligne : un blanc à leur place, les colonnes ne bougent pas
    # police sans correspondance pour la virgule et le point (« 60\ufffd412 », « 47\ufffd15 ») : suivi de trois chiffres, c'est le séparateur
    # des milliers ; sinon la décimale. Un seul caractère pour un seul : les colonnes ne bougent pas.
    brut = re.sub(r'(?<=\d)\ufffd(?=\d{3}(?!\d))', ',', brut)
    brut = re.sub(r'(?<=\d)\ufffd(?=\d)', '.', brut)
    # en-tête « 2025  Prev. year » : la seconde colonne est 2024 (écrit à la place, sur la même largeur)
    brut = re.sub(r'(?m)(\b(20\d\d)\b[^\n]*?)Prev\. year', lambda m: m.group(1) + f'{int(m.group(2)) - 1:>10}', brut)
    # exercice décalé écrit « 2025/26 » : l'année de clôture à la place, alignée à droite sur la même largeur
    brut = re.sub(r'\b20(\d\d)/(\d\d)\b', lambda m: f'{2000 + int(m.group(2)):>7}' if int(m.group(2)) == int(m.group(1)) + 1 else m.group(0), brut)
    return re.sub(r'[\x00-\x08\x0e-\x1f]', ' ', brut).split('\f')


def serre(x):
    return ' '.join(x.split())


def entetes_de(lignes, i, annees):
    """[(sous la ligne ?, distance, fins des années)] des en-têtes qui annoncent ces années ; un en-tête peut tenir sur deux lignes voisines."""
    trouvees = [[(a.end(1), int(a.group(1))) for a in ANNEE.finditer(x)] for x in lignes]
    res = []
    for j in range(len(lignes)):
        for suite, penalite in ((trouvees[j], 0), (sorted(trouvees[j] + trouvees[j + 1]) if j + 1 < len(lignes) and trouvees[j] and trouvees[j + 1] else [], 0.5)):
            for k in range(len(suite) - len(annees) + 1):
                if [a for _, a in suite[k:k + len(annees)]] == annees:
                    res.append((0 if j < i else 1, abs(i - j) + penalite, [x for x, _ in suite[k:]]))
    return res


CLOTURE = re.compile(r'(?:Dec\.?|December) 31,? (20\d\d)|31 Dec(?:ember|\.)? (20\d\d)')


def ligne_de_fonds_propres(texte_page, libelle, o=1):
    """Une ligne du tableau de variation des capitaux propres, qui finit par « part de la société mère, minoritaires, total » : (le montant
    de la société mère tel qu'écrit, l'année du premier solde de clôture qui suit) ; None si la ligne manque ou si les trois derniers
    nombres ne s'additionnent pas (à l'arrondi près)."""
    lignes = texte_page.split('\n')
    motif = re.compile(r'\s*' + r'\s+'.join(map(re.escape, libelle.split())) + r'(?![A-Za-z])')
    vues = [i for i, x in enumerate(lignes) if motif.match(x)]
    if len(vues) < o:
        return None
    i = vues[o - 1]
    nombres = [n.group().strip() for n in NOMBRE.finditer(lignes[i][motif.match(lignes[i]).end():])]
    if len(nombres) < 3:
        return None
    part, autres, total = (abs(valeur(x) or 0) for x in nombres[-3:])
    if not part or abs(part + autres - total) > 1:
        return None
    for suite in lignes[i + 1:]:
        if (m := CLOTURE.search(suite)) and len(NOMBRE.findall(suite)) >= 5:
            return nombres[-3], int(m.group(1) or m.group(2))
    return None


def phrase(texte_page, libelle):
    """Un nombre donné dans une phrase : « <libellé> N … (previous year: M » ; [N, M] tels qu'écrits, ou None."""
    motif = r'\s+'.join(map(re.escape, libelle.split())) + r'\s+(\d{1,3}(?:,\d{3})+)[^()]{0,40}\(previous\s+year:\s+(\d{1,3}(?:,\d{3})+)'
    m = re.search(motif, texte_page)
    return None if m is None else [m.group(1), m.group(2)]


def ligne_avant(lignes, i):
    """Le rang de la dernière ligne non vide avant la ligne i."""
    return next((j for j in range(i - 1, -1, -1) if lignes[j].strip()), None)


def colonne_texte(texte_page, c, annees):
    """True si le nombre c['texte'] est sur la ligne du libellé, sous l'année de rang c['rang'] parmi `annees` (colonnes de l'en-tête)."""
    if c.get('fonds_propres'):
        return any(ligne_de_fonds_propres(texte_page, c['libelle'], o) == (c['texte'], annees[0]) for o in range(1, 10))
    if c.get('phrase'):
        trouves = phrase(texte_page, c['libelle'])
        return trouves is not None and trouves[c['rang']] == c['texte']
    lignes = texte_page.split('\n')
    motif = re.compile(r'\s+'.join(map(re.escape, c['libelle'].split())))
    for i, ligne in enumerate(lignes):
        m = motif.search(ligne)
        if not m:
            continue
        debut = m.end()
        if c.get('avant'):  # un total sans libellé : la ligne qui précède celle du libellé
            i = ligne_avant(lignes, i)
            if i is None:
                continue
            ligne, debut = lignes[i], 0
        nombres = [n for n in (NOMBRE_ESPACE if c.get('espace') else NOMBRE).finditer(ligne, debut) if n.group().strip() == c['texte']]
        if not nombres:
            continue
        if c.get('groupe'):  # comptes par division : la dernière colonne est « Group », l'année est dans le titre
            if not (any(re.search(r'\bGroup\s*$', x) for x in lignes[:i]) and any(re.search(rf'31 December {annees[0]}\b', x) for x in lignes[:i])):
                continue
            if ligne.rstrip().endswith(c['texte']):
                return True
            continue
        candidats = entetes_de(lignes, i, annees)
        for n in nombres:
            if not candidats:
                break
            # page sur deux colonnes : l'en-tête le plus proche du nombre ; sinon la première suite d'années de la ligne d'en-tête
            fins = (min(candidats, key=lambda e: (e[0], abs(e[2][c['rang']] - n.end()), e[1])) if c.get('deux_colonnes') else min(candidats))[2]
            if min(range(len(fins)), key=lambda k: abs(fins[k] - n.end())) == c['rang']:
                return True
    return False


@lru_cache(maxsize=8)
def classeur(chemin):
    import openpyxl
    return openpyxl.load_workbook(chemin, data_only=True)


def colonne_tableur(chemin, c, annees):
    feuille = [[x for x in r] for r in classeur(chemin)[c['page']].iter_rows(values_only=True)]
    entete = next((r for r in feuille if [int(x) for x in r if re.fullmatch(r'20\d\d', str(x))][:len(annees)] == annees), None)
    if entete is None:
        return False
    k = [i for i, x in enumerate(entete) if re.fullmatch(r'20\d\d', str(x))][c['rang']]
    return any(serre(str(r[0])) == c['libelle'] and str(r[k]) == c['texte'] for r in feuille if r[0] is not None)


def chemin_document(cache, ident, doc):
    return os.path.join(cache, f"{ident}.{doc.get('format', 'pdf')}")


def preuve_1(societe, cache):
    """Les cases introuvables : [(fin, clé, case)] ; et l'empreinte des documents."""
    fautes, verifiees = [], 0
    for ident, doc in societe['documents'].items():
        with open(chemin_document(cache, ident, doc), 'rb') as f:
            if hashlib.file_digest(f, 'sha256').hexdigest() != doc['sha256']:
                fautes.append(('', 'empreinte', ident))
    cases = [(fin, k, c) for fin, x in societe['exercices'].items() for k, c in x.items()]
    cases += [(c['fin'], c['cle'], c) for c in societe['controles']]
    for fin, k, c in cases:
        doc = societe['documents'][c['doc']]
        chemin = chemin_document(cache, c['doc'], doc)
        annees = c['annees']
        if int(fin[:4]) != annees[c['rang']] and not c.get('groupe'):
            fautes.append((fin, k, c))
            continue
        ok = colonne_tableur(chemin, c, annees) if doc.get('format') == 'xlsx' else colonne_texte(pages(chemin)[c['page'] - 1], c, annees)
        verifiees += 1
        if not ok:
            fautes.append((fin, k, c))
    return verifiees, fautes


# les grandeurs dont seul le montant compte : le signe d'écriture change d'un tableau à l'autre
SANS_SIGNE = {'invest_corporels', 'invest_incorporels', 'dividendes', 'dette_lt', 'dette_ct', 'dettes_totales', 'passif_ct', 'impot', 'cout_ventes', 'dividendes_bis', 'invest_incorporels_bis', 'loyers', 'loyers_lt', 'loyers_ct'}


def comparable(cle, texte):
    v = valeur(texte)
    return abs(v) if v is not None and cle in SANS_SIGNE else v


def memes(cle, a, b):
    """Deux écritures du même montant ; l'une en milliers et l'autre en millions, l'arrondi au million près est admis."""
    x, y = comparable(cle, a['texte']), comparable(cle, b['texte'])
    if bool(a.get('milliers')) == bool(b.get('milliers')) or x is None or y is None:
        return x == y
    milliers, millions = (x, y) if a.get('milliers') else (y, x)
    return abs(milliers / 1000 - millions) <= 0.5


def preuve_2(societe):
    """(concordances, écarts dans un même document, retraitements entre documents) sur les deux derniers exercices."""
    derniers = sorted(societe['exercices'])[-2:]
    concordances, ecarts, retraites = 0, [], []
    for c in societe['controles']:
        premiere = societe['exercices'].get(c['fin'], {}).get(c['cle'])
        if premiere is None or c['fin'] not in derniers:
            continue
        if memes(c['cle'], premiere, c):
            concordances += 1
        else:
            (ecarts if premiere['doc'] == c['doc'] else retraites).append((c['fin'], c['cle'], premiere['texte'], c['texte'], premiere['doc'], c['doc']))
    return concordances, ecarts, retraites


def preuve_3(societe):
    ex, alertes = societe['exercices'], []
    def v(fin, k):
        x = valeur(ex[fin][k]['texte']) if k in ex[fin] else None
        # en milliers : ramené en millions, l'unité des autres cases
        return x / 1000 if x is not None and ex[fin][k].get('milliers') else x
    fins = sorted(ex)
    for fin in fins:
        ca, net, cp, actif, dettes, total = (v(fin, k) for k in ('ca', 'net', 'capitaux_propres', 'actif_total', 'dettes_totales', 'capitaux_totaux'))
        if ca and net is not None and not -1 <= net / ca <= 1:
            alertes.append((fin, 'marge hors de -100 % à 100 %'))
        if cp is not None and actif is not None and not cp < actif:
            alertes.append((fin, 'capitaux propres au moins égaux à l\'actif'))
        if actif and dettes is not None and total is not None and abs(abs(dettes) + total - actif) > 2:
            alertes.append((fin, f'actif {actif} différent de dettes + capitaux {abs(dettes) + total}'))
        if cp is not None and total is not None and cp > total:
            alertes.append((fin, 'part du groupe supérieure au total des capitaux propres'))
    for a, b in zip(fins, fins[1:]):
        if int(b[:4]) - int(a[:4]) != 1:
            continue
        for k in ('ca', 'net', 'capitaux_propres', 'actif_total', 'flux_exploitation', 'tresorerie', 'actions', 'actions_ord'):
            x, y = v(a, k), v(b, k)
            if x and y and not 0.2 <= abs(y / x) <= 5:
                raison = societe.get('sauts', {}).get(f'{b} {k}')
                alertes.append((b, f'saut de {k} : {x:g} puis {y:g}' + (f' (expliqué : {raison})' if raison else '')))
    return alertes


def nombre_d_actions(cases):
    """Le nombre d'actions retenu pour un exercice, en millions (actions ordinaires et de préférence, ou nombre et complément) ; None sinon."""
    def v(k):
        return valeur(cases[k]['texte']) * cases[k].get('unite', 1) / 1e6 if k in cases else None
    if 'actions_ord' in cases or 'actions_pref' in cases:
        a, b = v('actions_ord'), v('actions_pref')
    elif 'actions_bis' in cases:
        a, b = v('actions'), v('actions_bis')
    else:
        a, b = v('actions'), 0
    return None if a is None or b is None else a + b


def demi_unite(texte):
    """La moitié du dernier chiffre écrit : ce que l'arrondi de publication peut cacher."""
    decimales = re.search(r'\.(\d+)', texte)
    return 0.5 * 10 ** -len(decimales.group(1)) if decimales else 0.5


def preuve_5(societe):
    """(retrouvés, expliqués [(fin, raison)], fautes [(fin, texte)]) : quand un bénéfice net dilué par action est relevé (clé « bpa »),
    résultat net part du groupe ÷ actions relevées doit le retrouver à 0,5 % près (plus l'arrondi d'écriture des deux nombres), sinon la
    raison est dans la liste (« bpa fin|raison »). Un exercice qui a un résultat et des actions sans « bpa » doit dire pourquoi aussi."""
    bons, expliques, fautes = 0, [], []
    for fin, cases in sorted(societe['exercices'].items()):
        actions = nombre_d_actions(cases)
        if actions is None or 'net' not in cases:
            continue
        raison = societe.get('bpa', {}).get(fin)
        if 'bpa' not in cases:
            (expliques if raison else fautes).append((fin, raison or 'bénéfice dilué par action non relevé'))
            continue
        echelle = 1000 if cases['net'].get('milliers') else 1
        net, publie = valeur(cases['net']['texte']) / echelle, valeur(cases['bpa']['texte'])
        calcule = net / actions
        marge = 0.005 * abs(publie) + demi_unite(cases['bpa']['texte']) + demi_unite(cases['net']['texte']) / echelle / actions
        if abs(calcule - publie) <= marge:
            bons += 1
        else:
            (expliques if raison else fautes).append((fin, f"{raison or 'écart non expliqué'} (calculé {calcule:.3f}, publié {publie:g})"))
    return bons, expliques, fautes


def lire(cache):
    with open(RELEVES, encoding='utf-8') as f:
        return json.load(f)['societes']


def tirage(societes, cache, graine=20261229, n=30):
    cases = [(s, fin, k, c) for s, x in sorted(societes.items()) for fin, e in sorted(x['exercices'].items()) for k, c in sorted(e.items())
             if x['documents'][c['doc']].get('format', 'pdf') == 'pdf']
    for s, fin, k, c in random.Random(graine).sample(cases, min(n, len(cases))):
        image = os.path.join(cache, 'images', f"{c['doc']}-{c['page']}")
        if not os.path.exists(image + '.png'):
            os.makedirs(os.path.dirname(image), exist_ok=True)
            subprocess.run(['pdftoppm', '-r', '80', '-png', '-singlefile', '-f', str(c['page']), '-l', str(c['page']),
                            chemin_document(cache, c['doc'], societes[s]['documents'][c['doc']]), image], check=True)
        print(s, fin, k, repr(c['texte']), c['libelle'], image + '.png')


def main(argv):
    if argv[:1] == ['tirage']:
        cache = argv[1] if len(argv) > 1 else CACHE
        return tirage(lire(cache), cache, *(int(x) for x in argv[2:3]))
    cache = argv[0] if argv else CACHE
    total, faux, concord, mauvais = 0, 0, 0, 0
    bpa_bons, bpa_expliques, bpa_fautes = 0, 0, 0
    for s, x in sorted(lire(cache).items()):
        n, fautes = preuve_1(x, cache)
        c, ecarts, retraites = preuve_2(x)
        alertes = preuve_3(x)
        bons, expliques, manques = preuve_5(x)
        bpa_bons, bpa_expliques, bpa_fautes = bpa_bons + bons, bpa_expliques + len(expliques), bpa_fautes + len(manques)
        total, faux, concord, mauvais = total + n, faux + len(fautes), concord + c, mauvais + len(ecarts)
        print(f'{s} : {n - len(fautes)}/{n} retrouvés ; {c} relectures concordantes, {len(ecarts)} écarts, {len(retraites)} retraitements ; {len(alertes)} alertes')
        for f in fautes:
            print('   introuvable', f[0], f[1], f[2] if isinstance(f[2], str) else (f[2]['doc'], f[2]['page'], f[2]['libelle'], f[2]['texte']))
        for e in ecarts:
            print('   écart', *e)
        for e in retraites:
            print('   retraité', *e)
        for a in alertes:
            print('   alerte', *a)
        for a in expliques:
            print('   bpa expliqué', *a)
        for a in manques:
            print('   BPA', *a)
    print(f'total : {total - faux}/{total} retrouvés, {concord} relectures concordantes, {mauvais} écarts')
    print(f'preuve 5 : {bpa_bons} bénéfices dilués par action retrouvés à 0,5 % près, {bpa_expliques} écarts ou absences expliqués, {bpa_fautes} sans explication')
    return 1 if faux or mauvais or bpa_fautes else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
