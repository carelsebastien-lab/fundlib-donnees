"""Analyses IA des sociétés de la base, écrites une fois pour tous les utilisateurs de Fundlib.

Pour chaque société, Claude écrit sept phrases simples, sans chiffre ni date : ce que fait la société, qui paie et d'où vient
la marge, ce qui la protège (ou pas), ce qui pourrait la tuer, le meilleur argument contre l'investissement, la tendance de
fond qui la porte et ce qui casserait cette tendance. C'est un texte à vérifier, jamais un conseil : l'appli l'affiche
« rédigé par une IA, à vérifier ». Une société mal connue du modèle reste vide (« inconnue »), plutôt qu'inventée.

Usage :
  python3 ia/analyses_ia.py --essai 50 --modele claude-sonnet-5-5   # essai : 50 sociétés connues, fichier à part
  python3 ia/analyses_ia.py --tout --modele claude-sonnet-5-5       # toute la base, par petits paquets (reprend où il en est)

La clé est lue dans la variable ANTHROPIC_API_KEY (secret GitHub) ; elle n'est jamais écrite ni affichée.
"""

import argparse
import concurrent.futures as cf
import csv
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
API = 'https://api.anthropic.com/v1/messages'

CHAMPS = ['fait', 'paie', 'protege', 'tuerait', 'contre', 'porte', 'casserait']

CONSIGNE = """Tu écris pour Fundlib, une application française qui aide des particuliers à comprendre des sociétés cotées.
On te donne une société. Réponds en français, avec des mots simples (lecteur de niveau CAP, sans jargon financier).

Règles strictes :
- Aucun chiffre, aucun pourcentage, aucun montant, aucune date, aucun classement (« numéro 1 », « leader mondial ») : tu n'as pas
  de source datée sous la main, et l'application interdit les chiffres sans source.
- Aucun conseil : ni acheter, ni vendre, ni garder, ni « bon investissement ». Tu décris, tu ne recommandes pas.
- Une phrase par champ, 30 mots au plus, concrète (des produits, des clients, des concurrents par leur nom quand tu es sûr).
- Si tu ne connais pas bien cette société précise (homonymes, petite société, symbole ambigu), réponds seulement
  {"inconnue": true}. Mieux vaut rien qu'une phrase fausse.

Réponds uniquement par un objet JSON, sans texte autour, avec ces clés :
{"fait": "ce que fait la société",
 "paie": "qui paie, et d'où vient la marge",
 "protege": "pourquoi c'est dur à copier, ou pourquoi ça ne l'est pas",
 "tuerait": "ce qui pourrait la tuer ou l'abîmer durablement",
 "contre": "le meilleur argument de ceux qui pensent que c'est un mauvais investissement",
 "porte": "la tendance de fond (dix ans et plus) qui porte la société, ou « aucune nette »",
 "casserait": "ce qui casserait cette tendance pour elle"}"""

# Pour l'essai : des sociétés connues de secteurs et de pays variés (le résultat se juge mieux sur des noms familiers).
ESSAI = ['AAPL', 'MSFT', 'KO', 'JNJ', 'COST', 'V', 'GOOGL', 'AMZN', 'PG', 'XOM', 'CAT', 'DE', 'MCD', 'NKE', 'DIS',
         'HD', 'UNP', 'LMT', 'TSLA', 'NVDA', 'WMT', 'PEP', 'MMM', 'INTC', 'IBM', 'ORCL', 'ADBE', 'SBUX', 'ZTS',
         'MC.PA', 'OR.PA', 'AI.PA', 'SU.PA', 'RMS.PA', 'TTE.PA', 'SAN.PA', 'BN.PA', 'DG.PA', 'SAF.PA',
         'ASML.AS', 'NESN.SW', 'NOVN.SW', 'SAP.DE', 'SIE.DE', 'NOVO-B.CO', 'ULVR.L', 'AZN.L', 'ATCO-A.ST', 'INVE-B.ST', 'AXP']


def lire_json(nom):
    p = os.path.join(RACINE, nom)
    return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {}


def univers():
    """Toutes les sociétés connues de la base : États-Unis (EDGAR), Europe (ESEF) et monde (catalogue de l'appli),
    avec ce qu'on sait d'elles pour lever les homonymes."""
    fiches = {**lire_json('fiches-us.json').get('societes', {}), **lire_json('fiches-monde.json').get('societes', {})}
    res = {}
    for s, v in lire_json('societes-us.json').get('societes', {}).items():
        res[s] = {'nom': v.get('nom', s), 'bourse': v.get('bourse', ''), 'secteur': v.get('secteur', ''), 'pays': 'États-Unis'}
    p = os.path.join(RACINE, 'monde', 'societes-monde.csv')
    if os.path.exists(p):
        for r in csv.DictReader(open(p, encoding='utf-8'), delimiter=';'):
            res.setdefault(r['symbole'], {'nom': r['nom'], 'bourse': '', 'secteur': '', 'pays': ''})
    for s, v in lire_json('societes-europe.json').get('societes', {}).items():
        res.setdefault(s, {'nom': v.get('nom', s), 'bourse': '', 'secteur': '', 'pays': v.get('pays', '')})
    for s, v in res.items():
        f = fiches.get(s) or {}
        v['activite'] = f.get('presentation') or ', '.join((f.get('secteurs') or [])[:3])
        v['siege'] = f.get('siege', '')
        v['creation'] = f.get('creation', '')
    return res


def demande(symbole, info):
    lignes = [f"Société : {info['nom']}", f"Symbole : {symbole}"]
    for cle, titre in [('bourse', 'Bourse'), ('pays', 'Pays'), ('secteur', 'Secteur'), ('activite', 'Activité connue'), ('siege', 'Siège'), ('creation', 'Création')]:
        if info.get(cle):
            lignes.append(f'{titre} : {info[cle]}')
    return '\n'.join(lignes)


def appeler(cle, modele, symbole, info, essais=4):
    corps = json.dumps({'model': modele, 'max_tokens': 2500, 'system': CONSIGNE, 'messages': [{'role': 'user', 'content': demande(symbole, info)}]}).encode()
    for k in range(essais):
        req = urllib.request.Request(API, data=corps, headers={'x-api-key': cle, 'anthropic-version': '2023-06-01', 'content-type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 529) and k < essais - 1:
                time.sleep(5 * (k + 1))
                continue
            raise RuntimeError(f"HTTP {e.code} : {e.read()[:300].decode('utf-8', 'replace')}") from None
        except (urllib.error.URLError, TimeoutError):
            if k < essais - 1:
                time.sleep(5 * (k + 1))
                continue
            raise
    raise RuntimeError('échec')


CHIFFRE = re.compile(r'\d')


def lire_reponse(rep):
    """L'objet JSON de la réponse, contrôlé : sept phrases sans chiffre, ou « inconnue »."""
    texte = ''.join(b.get('text', '') for b in rep.get('content', []) if b.get('type') == 'text').strip()
    m = re.search(r'\{.*\}', texte, re.S)
    if not m:
        return {'erreur': f"pas de JSON (arrêt : {rep.get('stop_reason')}, blocs : {[b.get('type') for b in rep.get('content', [])]})"}
    try:
        d = json.loads(m.group(0))
    except json.JSONDecodeError:
        return {'erreur': 'JSON illisible'}
    if d.get('inconnue') is True:
        return {'inconnue': True}
    res = {}
    for c in CHAMPS:
        v = d.get(c)
        if not isinstance(v, str) or not v.strip():
            return {'erreur': f'champ {c} manquant'}
        v = ' '.join(v.split())
        # un chiffre écrit malgré la consigne : la phrase est écartée (pas de chiffre sans source)
        res[c] = '' if CHIFFRE.search(v) else v[:300]
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--modele', default='claude-sonnet-5-5')
    ap.add_argument('--essai', type=int, default=0, help='nombre de sociétés de la liste d’essai')
    ap.add_argument('--tout', action='store_true', help='toute la base, en reprenant où on en est')
    ap.add_argument('--paquet', type=int, default=400, help='sociétés par passage (mode --tout)')
    ap.add_argument('--fils', type=int, default=4)
    a = ap.parse_args()
    cle = os.environ.get('ANTHROPIC_API_KEY', '')
    if not cle:
        sys.exit('ANTHROPIC_API_KEY absente')
    base = univers()
    court = a.modele.replace('claude-', '')
    if a.essai:
        sortie = os.path.join(RACINE, f'analyses-ia-essai-{court}.json')
        # un essai relancé ne refait que les sociétés qui ont échoué
        deja = lire_json(os.path.basename(sortie)).get('societes', {})
        choix = [s for s in ESSAI if s in base and s not in deja][: a.essai]
    elif a.tout:
        sortie = os.path.join(RACINE, 'analyses-ia.json')
        deja = lire_json('analyses-ia.json').get('societes', {})
        choix = [s for s in sorted(base) if s not in deja][: a.paquet]
    else:
        sys.exit('--essai N ou --tout')
    print(f'{len(base)} sociétés dans la base ; {len(choix)} à écrire avec {a.modele}.')
    jetons = {'entree': 0, 'sortie': 0}
    resultats = dict(deja)
    erreurs = 0
    aujourdhui = dt.date.today().isoformat()

    def une(s):
        rep = appeler(cle, a.modele, s, base[s])
        return s, rep

    with cf.ThreadPoolExecutor(a.fils) as ex:
        for fut in cf.as_completed([ex.submit(une, s) for s in choix]):
            try:
                s, rep = fut.result()
            except Exception as e:  # noqa: BLE001 — une société en échec n'arrête pas le reste
                erreurs += 1
                print('échec :', e)
                continue
            u = rep.get('usage', {})
            jetons['entree'] += u.get('input_tokens', 0)
            jetons['sortie'] += u.get('output_tokens', 0)
            r = lire_reponse(rep)
            if 'erreur' in r:
                erreurs += 1
                print(s, ':', r['erreur'])
                continue
            r['date'] = aujourdhui
            resultats[s] = r
    ecrites = sum(1 for s in choix if s in resultats and not resultats[s].get('inconnue'))
    inconnues = sum(1 for s in choix if resultats.get(s, {}).get('inconnue'))
    print(f'Écrites : {ecrites} ; inconnues : {inconnues} ; erreurs : {erreurs}.')
    print(f"Jetons : {jetons['entree']} en entrée, {jetons['sortie']} en sortie.")
    publie = {
        'source': f'Rédigé par une IA ({a.modele}, Anthropic) à partir de ses connaissances, sans chiffres : à vérifier. Pas un conseil.',
        'modele': a.modele,
        'prepare_le': aujourdhui,
        'jetons': jetons,
        'societes': dict(sorted(resultats.items())),
    }
    json.dump(publie, open(sortie, 'w', encoding='utf-8'), ensure_ascii=False, indent=0, separators=(',', ':'))
    print('Écrit :', os.path.basename(sortie))


if __name__ == '__main__':
    main()
