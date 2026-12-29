"""Écrit esef/releves_pluriannuels.json d'après esef/releves_pluriannuels.spec : la liste, relue à la main, des pages et des libellés.

    python3 esef/relever.py [dossier_des_documents]

La liste :
    =SYMBOLE|Nom|devise|mois-jour de clôture|loyers (« compris » dans la dette lue, ou « a_part »)
    vide clé|raison     retraite fin|raison     saut fin clé|raison
    doc identifiant date_de_lecture adresse
    [identifiant page années des colonnes (« -2019 » : colonne à ne pas prendre) options]
    clé|libellé exact|options
Options : o=2 (deuxième ligne de ce libellé), h=1 (les premiers nombres après le libellé, pour une page sur deux colonnes),
n=12 (la ligne porte douze colonnes), g=1 (colonne « Group » d'un compte par division), u=1000 (unité d'un nombre d'actions), e=1 (milliers séparés par une espace ou une apostrophe),
p=1 (une colonne de pourcentage après chaque montant), k=1 (montants en milliers et non en millions), av=1 (total sans libellé : la ligne
qui précède celle du libellé), fp=1 (ligne du tableau des capitaux propres : la part de la société mère, avant les minoritaires et le total),
ph=1 (nombre donné dans une phrase : « libellé N … (previous year: M) »).
    perimetre activité|années        le chiffre d'affaires de ces années exclut l'activité : aucune croissance avec une année qui la comprend
    melange marge|années|raison      (ou marge_fcf) le résultat (ou le flux) comprend une activité que les ventes excluent : case vide
    bpa fin|raison                   pourquoi la preuve 5 ne retrouve pas le bénéfice dilué par action de cet exercice
La première section qui donne une case l'emporte ; les suivantes servent de relecture. Le texte du nombre est pris dans le document,
jamais écrit à la main.
"""
import hashlib
import json
import os
import re
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
from verifier_releves import (CACHE, NOMBRE, NOMBRE_ESPACE, RELEVES, chemin_document, classeur, comparable, ligne_avant, ligne_de_fonds_propres,  # noqa: E402
                              pages, phrase, serre)

SPEC = os.path.join(ICI, 'releves_pluriannuels.spec')
FIN_DE_LIGNE = re.compile(r'[\d\s,.()\[\]–−\-*¹²³⁴€/]*')


def nombres_apres(texte_page, libelle, combien, o=1, tete=False, espace=False):
    """Les `combien` nombres de la ligne qui porte ce libellé (les derniers, ou les premiers après le libellé avec tete) ; None sinon."""
    motif = re.compile(('' if tete else '^') + r'\s*' + r'\s+'.join(map(re.escape, libelle.split())) + r'(?![A-Za-z])')
    vus = 0
    for ligne in texte_page.split('\n'):
        ligne = ligne.strip()  # les blancs du milieu restent : « –   61,516 » (colonne vide, puis nombre) n'est pas « – 61,516 » (négatif)
        m = motif.search(ligne)
        if not m:
            continue
        reste = re.sub(r'\[\d+\]', ' ', ligne[m.end():])
        if tete and not re.match(r'\s*(?:[\(–−-]\s*)?(?:\d|[–−-](?!\S))', reste):
            continue  # en milieu de ligne, les nombres suivent le libellé sans un mot entre les deux : sinon c'est une phrase
        if not tete and not FIN_DE_LIGNE.fullmatch(reste.replace('’', '').replace("'", '')):
            continue
        trouves = [n.group().strip() for n in (NOMBRE_ESPACE if espace else NOMBRE).finditer(reste)]
        if len(trouves) < combien:
            continue
        vus += 1
        if vus == o:
            return trouves[:combien] if tete else trouves[-combien:]
    return None


def nombres_avant(texte_page, libelle, combien, o=1, espace=False):
    """Les nombres d'un total sans libellé : la ligne, faite de nombres seuls, qui précède la o-ième ligne de ce libellé."""
    lignes = texte_page.split('\n')
    motif = re.compile(r'\s*' + r'\s+'.join(map(re.escape, libelle.split())) + r'(?![A-Za-z])')
    vues = [i for i, x in enumerate(lignes) if motif.match(x)]
    j = ligne_avant(lignes, vues[o - 1]) if len(vues) >= o else None
    if j is None or not FIN_DE_LIGNE.fullmatch(lignes[j].strip()):
        return None
    trouves = [n.group().strip() for n in (NOMBRE_ESPACE if espace else NOMBRE).finditer(lignes[j])]
    return trouves[-combien:] if len(trouves) >= combien else None


def lire_tableur(chemin, feuille, libelle, annees):
    lignes = list(classeur(chemin)[feuille].iter_rows(values_only=True))
    entete = next(r for r in lignes if [int(x) for x in r if re.fullmatch(r'20\d\d', str(x))][:len(annees)] == annees)
    rangs = [i for i, x in enumerate(entete) if re.fullmatch(r'20\d\d', str(x))]
    r = next((r for r in lignes if r[0] is not None and serre(str(r[0])) == libelle), None)
    return None if r is None else [str(r[rangs[k]]) for k in range(len(annees))]


def options(mots):
    return {k: v for k, v in (m.split('=', 1) for m in mots if m)}


def construire(spec, cache):
    societes, manquants = {}, []
    s = section = None
    for ligne in spec.split('\n'):
        ligne = ligne.strip()
        if not ligne or ligne.startswith('#'):
            continue
        if ligne.startswith('='):
            symbole, nom, devise, cloture, loyers = ligne[1:].split('|')
            s = societes[symbole] = {'nom': nom, 'devise': devise, 'cloture': cloture, 'loyers': loyers, 'documents': {}, 'vides': {}, 'retraites': {},
                                     'sauts': {}, 'exercices': {}, 'controles': [], 'perimetres': {}, 'melanges': {}, 'bpa': {}}
        elif ligne.startswith('perimetre '):
            activite, annees = ligne.split(' ', 1)[1].split('|')
            s['perimetres'][activite] = [int(a) for a in annees.split(',')]
        elif ligne.startswith('melange '):
            colonne, annees, raison = ligne.split(' ', 1)[1].split('|')
            for a in annees.split(','):
                s['melanges'].setdefault(colonne, {})[a] = raison
        elif ligne.startswith('bpa '):
            fin, raison = ligne.split(' ', 1)[1].split('|')
            s['bpa'][fin] = raison
        elif ligne.startswith(('vide ', 'retraite ', 'saut ')):
            quoi, reste = ligne.split(' ', 1)
            cle, raison = reste.split('|')
            s[quoi + 's'][cle] = raison
        elif ligne.startswith('doc '):
            _, ident, lu, adresse = ligne.split(' ', 3)
            doc = {'adresse': adresse, 'lu_le': lu}
            if '.xlsx' in adresse:
                doc['format'] = 'xlsx'
            with open(chemin_document(cache, ident, doc), 'rb') as f:
                doc['sha256'] = hashlib.file_digest(f, 'sha256').hexdigest()
            s['documents'][ident] = doc
        elif ligne.startswith('['):
            ident, page, annees, *reste = ligne[1:-1].split()
            colonnes = annees.split(',')
            section = (ident, page, [int(a.lstrip('-')) for a in colonnes], [a.startswith('-') for a in colonnes], options(reste))
        else:
            ident, page, annees, sautees, communes = section
            cle, libelle, *reste = ligne.split('|')
            o = {**communes, **options(reste[0].split() if reste else [])}
            doc = s['documents'][ident]
            chemin = chemin_document(cache, ident, doc)
            if doc.get('format') == 'xlsx':
                trouves = lire_tableur(chemin, page.replace('_', ' '), libelle, annees)
            else:
                page = int(page)
                texte = pages(chemin)[page - 1]
                if 'fp' in o:
                    lu = ligne_de_fonds_propres(texte, libelle, int(o.get('o', 1)))
                    trouves = [lu[0]] if lu and lu[1] == annees[0] else None
                elif 'ph' in o:
                    trouves = phrase(texte, libelle)
                elif 'av' in o:
                    trouves = nombres_avant(texte, libelle, len(annees), int(o.get('o', 1)), 'e' in o)
                elif 'g' in o:
                    trouves = nombres_apres(texte, libelle, 1, int(o.get('o', 1)), espace='e' in o)
                else:
                    total = int(o.get('n', len(annees)))
                    pas = 2 if 'p' in o else 1  # p=1 : une colonne de pourcentage suit chaque montant
                    trouves = nombres_apres(texte, libelle, total * pas, int(o.get('o', 1)), 'h' in o, 'e' in o)
                    trouves = trouves and trouves[::pas]
            if trouves is None:
                manquants.append((symbole, ident, page, libelle))
                continue
            for rang, annee in enumerate(annees):
                if rang >= len(trouves):
                    break
                texte_nombre = trouves[rang]
                if sautees[rang] or not re.search(r'\d', texte_nombre):
                    continue
                fin = f"{annee}-{s['cloture']}"
                case = {'doc': ident, 'page': page.replace('_', ' ') if isinstance(page, str) else page, 'libelle': libelle,
                        'texte': texte_nombre, 'rang': rang, 'annees': annees}
                if 'g' in o:
                    case['groupe'] = True
                for option, drapeau in (('fp', 'fonds_propres'), ('ph', 'phrase'), ('av', 'avant')):
                    if option in o:
                        case[drapeau] = True
                if 'e' in o:
                    case['espace'] = True
                if 'h' in o:
                    case['deux_colonnes'] = True
                if 'k' in o:
                    case['milliers'] = True
                if 'u' in o:
                    case['unite'] = int(o['u'])
                exercice = s['exercices'].setdefault(fin, {})
                if cle in exercice:
                    s['controles'].append(dict(case, fin=fin, cle=cle))
                else:
                    exercice[cle] = case
    for s in societes.values():
        s['exercices'] = dict(sorted(s['exercices'].items()))
        # une présentation différente du même exercice dans un autre document : la plus récente est gardée, et l'exercice marqué retraité
        for c in s['controles']:
            premiere = s['exercices'][c['fin']][c['cle']]
            if premiere['doc'] != c['doc'] and comparable(c['cle'], premiere['texte']) != comparable(c['cle'], c['texte']):
                premiere['retraite'] = True
                s['retraites'].setdefault(c['fin'], f"{c['cle']} présenté autrement dans un autre rapport")
    return societes, manquants


def main():
    cache = sys.argv[1] if len(sys.argv) > 1 else CACHE
    with open(SPEC, encoding='utf-8') as f:
        societes, manquants = construire(f.read(), cache)
    for m in manquants:
        print('libellé non trouvé :', *m)
    with open(RELEVES, 'w', encoding='utf-8') as f:
        json.dump({'societes': societes}, f, ensure_ascii=False, indent=0, separators=(',', ':'))
    for k, s in societes.items():
        print(k, len(s['exercices']), 'exercices', sum(map(len, s['exercices'].values())), 'cases', len(s['controles']), 'relectures')


if __name__ == '__main__':
    main()
