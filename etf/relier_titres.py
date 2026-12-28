"""Le symbole des titres que contiennent les indices → titres.tsv (isin, symboles, nom).

L'appli connaît une société par son symbole de cotation ; les dépôts, par son code ISIN. Trois tables officielles ou libres font le lien, dans cet ordre :
- Europe : la liste de Cboe Europe (esef/repertoire.py), avec le symbole que l'appli donne déjà à cette société si elle la connaît ;
- symboles-juges.tsv : les sociétés d'ailleurs cotées aussi à New York, vérifiées une à une ;
- États-Unis, Canada, Japon, Corée, Australie : OpenFIGI, la table libre des codes d'instruments (sans clé, 25 demandes de 10 codes par minute) ;
- un symbole américain n'est retenu que s'il est dans societes-us.json : ailleurs, OpenFIGI rend le code du marché de gré à gré (Alibaba y est « BABAF »).
Un titre déjà relié ne l'est plus une deuxième fois : seuls les nouveaux venus sont demandés.

    python3 etf/relier_titres.py       (après construire_indices.py : lit les dépôts gardés dans .cache)
"""
import csv, json, os, re, sys, time, urllib.error, urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
SORTIE = os.path.join(ICI, 'titres.tsv')
# pays du code ISIN → (bourse chez OpenFIGI, fin du symbole dans l'appli)
AILLEURS = {'CA': ('CT', '.TO'), 'JP': ('JT', '.T'), 'KR': ('KS', '.KS'), 'AU': ('AT', '.AX')}
A_NEW_YORK = {'US', 'KY', 'BM', 'IE', 'JE', 'GB', 'CH', 'NL', 'LU', 'VG', 'MH', 'SG', 'IL', 'LR', 'PA', 'GG', 'CA', 'PR', 'FR', 'BE', 'CW'}


def demandes(isins):
    """[(isin, bourse)] à poser à OpenFIGI."""
    q = []
    for i in isins:
        if i[:2] in A_NEW_YORK:
            q.append((i, 'US'))
        if i[:2] in AILLEURS:
            q.append((i, AILLEURS[i[:2]][0]))
    return q


def openfigi(q, pause=2.5):
    """{(isin, bourse): code} ; une demande sans réponse est absente."""
    res, k = {}, 0
    while k < len(q):
        lot = q[k:k + 10]
        corps = json.dumps([{'idType': 'ID_ISIN', 'idValue': i, 'exchCode': b} for i, b in lot]).encode()
        try:
            with urllib.request.urlopen(urllib.request.Request('https://api.openfigi.com/v3/mapping', corps, {'Content-Type': 'application/json'}), timeout=60) as r:
                reponses = json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            time.sleep(20)
            continue
        for cle, a in zip(lot, reponses):
            if a.get('data'):
                res[cle] = a['data'][0]['ticker']
        k += 10
        time.sleep(pause)
    return res


def symbole(isin, bourse, code, americains):
    """Le symbole de l'appli d'un code d'OpenFIGI (« BRK/B » : « BRK.B ») ; '' s'il n'est pas coté là où l'appli lit ses cours."""
    code = code.strip().upper()
    if bourse == 'US':
        return next((c for c in (re.sub(r'[/ ]', x, code) for x in '.-') if c in americains), '')
    return re.sub(r'[/ ]', '-', code) + AILLEURS[isin[:2]][1]


def relier(isins, europe, reponses, americains, juges=None):
    """{isin: 'SYMBOLE|AUTRE'} : ce qui est vérifié à la main, puis la cotation d'origine (europe : {isin: [symboles]}), puis New York."""
    res = {}
    for i in isins:
        l = list(dict.fromkeys([*(juges or {}).get(i, []), *europe.get(i, [])]))
        for b in (AILLEURS.get(i[:2], ('',))[0], 'US'):
            c = reponses.get((i, b))
            s = symbole(i, b, c, americains) if c else ''
            if s and s not in l:
                l.append(s)
        l.sort(key=lambda s: s.startswith('1') and s.endswith('.MI'))  # Milan ouvre des lignes pour les titres d'ailleurs : « 1SPOT »
        if i[:2] == 'US':  # une société américaine cotée aussi en Europe : New York d'abord
            l.sort(key=lambda s: bool(re.search(r'\.(?:[A-Z]{2}|[LT])$', s)))  # « BRK.B » est à New York
        if l:
            res[i] = '|'.join(l)
    return res


def lire(chemin):
    if not os.path.exists(chemin):
        return []
    with open(chemin, encoding='utf-8', newline='') as f:
        return list(csv.DictReader((l for l in f if not l.startswith('#')), delimiter='\t'))


def cotations_europe():
    """{isin: [symboles]} : celui que l'appli donne déjà à cette société (Nordea y est « NDA-FI.HE »), puis celui de la bourse d'origine."""
    from repertoire import CBOE, lignes_cboe, lire_table, lire_url, symboles
    listes = os.environ.get('CBOE')  # un dossier où les deux listes sont déjà
    lus = [open(os.path.join(listes, m + '.csv'), encoding='utf-8').read() if listes else lire_url(CBOE.format(m)).decode('utf-8', 'replace') for m in ('dxe', 'cxe')]
    lei = {x['isin']: x['lei'] for x in lire_table().values()}
    connues = {}
    with open(os.path.join(RACINE, 'comptes-europe.json'), encoding='utf-8') as f:
        for s, x in json.load(f)['societes'].items():
            connues.setdefault(x['lei'], s)
    return {i: list(dict.fromkeys(s for s in (connues.get(lei.get(i)), x[0]) if s)) for i, x in symboles([d for t in lus for d in lignes_cboe(t)]).items()}


def main():
    sys.path[:0] = [ICI, os.path.join(RACINE, 'esef')]
    from lire_fonds import depots, lire_nport, telecharger
    isins = set()
    for r in lire(os.path.join(ICI, 'indices.tsv')):
        y = lire_nport(telecharger(depots(r['serie'], 'NPORT-P')[0][1] + '/primary_doc.xml').decode('utf-8', 'replace'))
        isins |= {t['isin'] for t in y['titres'] if t['isin']}
    deja = {r['isin']: r for r in lire(SORTIE)}
    nouveaux = sorted(isins - set(deja))
    europe, juges = cotations_europe(), {r['isin']: r['symboles'].split('|') for r in lire(os.path.join(ICI, 'symboles-juges.tsv'))}
    with open(os.path.join(RACINE, 'societes-us.json'), encoding='utf-8') as f:
        americains = set(json.load(f)['societes']) | {r['symbole'] for r in lire(os.path.join(ICI, 'secteurs.tsv'))}
    q = demandes(nouveaux)
    gardees = os.environ.get('REPONSES')  # des réponses déjà reçues, pour ne pas tout redemander
    if gardees:
        with open(gardees, encoding='utf-8') as f:
            g = json.load(f)
        reponses = {(i, b): g[f'{i}|{b}'][0][0] for i, b in q if g.get(f'{i}|{b}')}
        reponses.update(openfigi([(i, b) for i, b in q if f'{i}|{b}' not in g]))
    else:
        reponses = openfigi(q)
    liens = relier(nouveaux, europe, reponses, americains, juges)
    for i in nouveaux:
        deja[i] = {'isin': i, 'symboles': liens.get(i, ''), 'nom': ''}
    for i, l in juges.items():  # une vérification ajoutée après coup compte aussi pour un titre déjà relié
        if i in deja:
            deja[i]['symboles'] = '|'.join(dict.fromkeys([*l, *filter(None, deja[i]['symboles'].split('|'))]))
    with open(SORTIE, 'w', encoding='utf-8', newline='') as f:
        f.write('# Fichier tenu par etf/relier_titres.py. symboles : la cotation d’origine, puis New York ; vide : pas coté là où l’appli lit ses cours. nom : seulement s’il faut corriger celui du dépôt.\n')
        w = csv.DictWriter(f, ['isin', 'symboles', 'nom'], delimiter='\t', lineterminator='\n')
        w.writeheader()
        for i in sorted(deja):
            w.writerow({k: deja[i].get(k) or '' for k in ('isin', 'symboles', 'nom')})
    print(len(isins), 'titres,', len(nouveaux), 'nouveaux,', sum(1 for r in deja.values() if r['symboles']), 'reliés')


if __name__ == '__main__':
    main()
