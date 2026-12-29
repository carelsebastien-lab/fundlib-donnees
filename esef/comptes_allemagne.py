"""Comptes des sociétés allemandes, lus dans les rapports ESEF qu'elles publient sur leur propre site (filings.xbrl.org ne reçoit pas les rapports allemands).

esef/rapports-allemagne.tsv donne les rapports (société, identifiant LEI, fin d'exercice, adresse, empreinte). Ils sont pris dans le cache, ou
téléchargés une fois ; un fichier qui n'a plus l'empreinte notée n'est pas lu. Les faits sont lus par lire_ixbrl.py, puis par les règles du lecteur
européen (construire_comptes_europe.assembler). Les sociétés obtenues sont ajoutées à comptes-europe.json avec « source » : « site » et l'adresse
de leur dernier rapport ; le robot européen les garde (construire_comptes_europe.garder_les_sites).

    python3 esef/comptes_allemagne.py [dossier_cache]        (défaut : ../allemagne-cache)
"""
import csv, hashlib, json, os, sys, time, urllib.request
from datetime import date

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path[:0] = [RACINE, ICI]
import construire_comptes_europe as europe  # noqa: E402
import lire_ixbrl  # noqa: E402
from comptes_communs import ecrire_manques  # noqa: E402

CACHE = os.path.join(os.path.dirname(RACINE), 'allemagne-cache')
UA = 'Fundlib fundlib.patrimoine@gmail.com'
# un site qui ne montre pas encore l'exercice 2025 : un exercice dépassé ne serait pas présenté comme le dernier, la société n'est pas publiée
DERNIER_ATTENDU = '2025-01-01'


def table(nom='rapports-allemagne.tsv'):
    with open(os.path.join(ICI, nom), encoding='utf-8') as f:
        return list(csv.DictReader((l for l in f if not l.startswith('#')), delimiter='\t'))


def fichier(ligne, cache):
    """Le rapport dans le cache, téléchargé s'il manque ; None s'il ne peut pas être pris ou n'est plus le même."""
    chemin = os.path.join(cache, 'rapports', f"{ligne['symbole']}_{hashlib.sha1(ligne['adresse'].encode()).hexdigest()[:8]}.zip")
    if not os.path.exists(chemin):
        try:
            with urllib.request.urlopen(urllib.request.Request(ligne['adresse'], headers={'User-Agent': UA}), timeout=600) as r:
                contenu = r.read(lire_ixbrl.TAILLE_MAX + 1)
        except Exception as e:  # noqa: BLE001 — ce rapport seul est passé
            print(f"{ligne['symbole']} {ligne['fin']} : rapport injoignable ({e})", flush=True)
            return None
        time.sleep(1)
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        with open(chemin, 'wb') as f:
            f.write(contenu)
    with open(chemin, 'rb') as f:
        if hashlib.file_digest(f, 'sha256').hexdigest() != ligne['sha256']:
            print(f"{ligne['symbole']} {ligne['fin']} : l'empreinte du fichier a changé, rapport non lu", flush=True)
            return None
    return chemin


def faits(ligne, cache):
    """Les faits du rapport sous la forme du lecteur européen ; None s'il n'est pas lu (ou n'est pas celui de cette société)."""
    chemin = fichier(ligne, cache)
    if chemin is None:
        return None
    try:
        lu = lire_ixbrl.lire(chemin)
    except lire_ixbrl.RapportRefuse as e:
        print(f"{ligne['symbole']} {ligne['fin']} : {e}", flush=True)
        return None
    if ligne['lei'] not in lu['leis']:
        print(f"{ligne['symbole']} {ligne['fin']} : identifiant {lu['leis']} au lieu de {ligne['lei']}", flush=True)
        return None
    return europe.faits_du_resume(lu['faits'])


def construire(lignes, noms, colonnes, lire):
    """{symbole: entrée} et {symbole: raison ou manque} pour les sociétés du tableau."""
    par_lei, societes, symboles = {}, [], {}
    for l in lignes:
        par_lei.setdefault(l['lei'], []).append((l['fin'], l['adresse']))
        symboles[l['symbole']] = l['lei']
    par_lei = {k: sorted(v)[-europe.GARDEES:] for k, v in par_lei.items()}
    societes = [(s, i, noms[s], False) for s, i in sorted(symboles.items())]
    sortie, manques = europe.assembler(societes, par_lei.get, lire, {}, colonnes)
    for s, i, nom, _ in societes:
        x = sortie.get(s)
        if x and x['exercices'][-1][0] < DERNIER_ATTENDU:
            del sortie[s]
            manques[s] = {'nom': nom, 'raison': 'dernier_exercice_non_trouve'}
        elif x:
            x['source'], x['rapport'] = 'site', par_lei[i][-1][1]
    return sortie, manques


def main():
    cache = sys.argv[1] if len(sys.argv) > 1 else CACHE
    publie = europe.lire_publie('comptes-europe.json')
    colonnes, societes = publie['colonnes'], publie['societes']
    with open(os.path.join(ICI, 'societes-europe.csv'), encoding='utf-8') as f:
        noms = {r['symbole']: r['nom'] for r in csv.DictReader(f, delimiter=';')}
    lignes = table()
    par_adresse = {l['adresse']: l for l in lignes}
    sortie, manques = construire(lignes, noms, colonnes, lambda a: faits(par_adresse[a], cache))
    raisons = {r['symbole']: r['raison'] for r in table('raisons-allemagne.tsv')}
    with open(os.path.join(RACINE, 'manques-europe.json'), encoding='utf-8') as f:
        anciens = json.load(f)['societes']
    for s, raison in raisons.items():
        if s not in sortie and s in anciens:
            anciens[s] = {'nom': anciens[s]['nom'], 'raison': raison}
    for s, x in sortie.items():
        anciens.pop(s, None)
        societes[s] = x
    anciens.update(manques)
    ecrire_manques(os.path.join(RACINE, 'manques-europe.json'), 'Rapports ESEF (filings.xbrl.org)', anciens)
    publie['societes'] = dict(sorted(societes.items()))
    publie['prepare_le'] = date.today().isoformat()
    with open(os.path.join(RACINE, 'comptes-europe.json'), 'w') as f:
        json.dump(publie, f, ensure_ascii=False, separators=(',', ':'))
    print(f"{len(sortie)} sociétés lues sur leur site, {sum(len(x['exercices']) for x in sortie.values())} exercices")


if __name__ == '__main__':
    main()
