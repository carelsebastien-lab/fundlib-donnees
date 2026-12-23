"""Les analyses rangées pour l'appli, deux fois. Source : analyses-ia.json (toute la base), complété par l'essai Sonnet.

- analyses-paquets/00.json à 63.json (23/12/2026) : environ 90 sociétés par fichier. L'appli demande un numéro de paquet,
  jamais le symbole de la société affichée : GitHub ne peut pas savoir laquelle est lue.
- analyses/<symbole>.json : un petit fichier par société, pour les versions de l'appli déjà installées (jusqu'à l'essai 143)."""

import json
import os
import re

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOSSIER = os.path.join(RACINE, 'analyses')
DOSSIER_PAQUETS = os.path.join(RACINE, 'analyses-paquets')
PAQUETS = 64
VERSION_PAQUETS = 1
SUR = re.compile(r'^[A-Za-z0-9][A-Za-z0-9.\-]{0,19}$')


def lire(nom):
    p = os.path.join(RACINE, nom)
    return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {}


def numero_paquet(symbole):
    """Le paquet d'une société : FNV-1a 32 bits sur les octets UTF-8 du symbole, modulo 64. Le même calcul que l'appli
    (src/modules/analyseIA.ts) ; tests/donnees/numeros-paquets.json est vérifié des deux côtés."""
    h = 0x811C9DC5
    for octet in symbole.encode('utf-8'):
        h = ((h ^ octet) * 0x01000193) & 0xFFFFFFFF
    return h % PAQUETS


def ecrire_si_change(chemin, texte):
    if os.path.exists(chemin):
        with open(chemin, encoding='utf-8') as f:
            if f.read() == texte:
                return
    with open(chemin, 'w', encoding='utf-8') as f:
        f.write(texte)


def ranger(dossier, fichiers):
    """Écrit ces fichiers ({nom: contenu}) et retire les autres .json du dossier. Un contenu égal n'est pas réécrit."""
    os.makedirs(dossier, exist_ok=True)
    for nom, contenu in fichiers.items():
        ecrire_si_change(os.path.join(dossier, nom), json.dumps(contenu, ensure_ascii=False, separators=(',', ':')))
    for nom in os.listdir(dossier):
        if nom.endswith('.json') and nom not in fichiers:
            os.remove(os.path.join(dossier, nom))


def main():
    sources = [lire('analyses-ia-essai-sonnet-5-5.json'), lire('analyses-ia.json')]  # la base complète l'emporte
    tout = {}
    for src in sources:
        for s, v in src.get('societes', {}).items():
            if v.get('inconnue') or not SUR.match(s):
                continue
            tout[s] = {**v, 'modele': src.get('modele', ''), 'source': src.get('source', '')}
    ranger(DOSSIER, {f'{s}.json': v for s, v in tout.items()})
    # les 64 paquets sont toujours écrits, même vides : un paquet absent ne dirait rien d'une société, sauf qu'il manque
    paquets = {f'{n:02d}.json': {'version': VERSION_PAQUETS, 'societes': {}} for n in range(PAQUETS)}
    for s in sorted(tout):  # ordre des symboles : mêmes données, mêmes octets
        paquets[f'{numero_paquet(s):02d}.json']['societes'][s] = tout[s]
    ranger(DOSSIER_PAQUETS, paquets)
    print(f'{len(tout)} analyses par société dans analyses/, et en {PAQUETS} paquets dans analyses-paquets/')


if __name__ == '__main__':
    main()
