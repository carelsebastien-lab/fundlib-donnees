"""Un petit fichier par société (analyses/<symbole>.json) : l'appli ne lit que l'analyse de la société affichée,
au lieu de télécharger toute la base. Source : analyses-ia.json (toute la base), complété par l'essai Sonnet."""

import json
import os
import re

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOSSIER = os.path.join(RACINE, 'analyses')
SUR = re.compile(r'^[A-Za-z0-9][A-Za-z0-9.\-]{0,19}$')


def lire(nom):
    p = os.path.join(RACINE, nom)
    return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {}


def main():
    sources = [lire('analyses-ia-essai-sonnet-5-5.json'), lire('analyses-ia.json')]  # la base complète l'emporte
    tout = {}
    for src in sources:
        for s, v in src.get('societes', {}).items():
            if v.get('inconnue') or not SUR.match(s):
                continue
            tout[s] = {**v, 'modele': src.get('modele', ''), 'source': src.get('source', '')}
    os.makedirs(DOSSIER, exist_ok=True)
    gardes = set()
    for s, v in tout.items():
        nom = f'{s}.json'
        gardes.add(nom)
        texte = json.dumps(v, ensure_ascii=False, separators=(',', ':'))
        p = os.path.join(DOSSIER, nom)
        if not os.path.exists(p) or open(p, encoding='utf-8').read() != texte:
            open(p, 'w', encoding='utf-8').write(texte)
    for nom in os.listdir(DOSSIER):
        if nom.endswith('.json') and nom not in gardes:
            os.remove(os.path.join(DOSSIER, nom))
    print(f'{len(tout)} analyses par société dans analyses/')


if __name__ == '__main__':
    main()
