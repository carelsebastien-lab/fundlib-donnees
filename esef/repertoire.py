"""Le répertoire des actions cotées en Europe : symbole, code ISIN et identifiant (LEI) de la société, d'après deux listes officielles (28/12/2026).

- Cboe Europe publie chaque jour les titres qui se négocient sur son marché : code ISIN, symbole, bourse d'origine, nom, devise ;
- la GLEIF publie la table officielle qui donne, pour chaque code ISIN, l'identifiant légal (LEI) de l'émetteur.

Un symbole est ainsi relié à la bonne société sans passer par son nom : par le nom, « Nestlé » menait aux comptes d'une filiale américaine, et Nacon à ceux
de sa maison mère. Le robot des comptes européens lit d'abord cette table (cotations-europe.tsv), puis les liens d'avant pour ce qu'elle n'a pas.

    python3 esef/repertoire.py        (avant construire_comptes_europe.py ; une source muette laisse la table d'avant)
"""
import csv, io, json, os, re, sys, urllib.request, zipfile

ICI = os.path.dirname(os.path.abspath(__file__))
SORTIE = os.path.join(ICI, 'cotations-europe.tsv')
CBOE = 'https://www.cboe.com/europe/equities/market_statistics/symbols_traded/csv/?mkt={}'
GLEIF = 'https://mapping.gleif.org/api/v2/isin-lei/latest'
BOURSES = {'XPAR': 'PA', 'XAMS': 'AS', 'XBRU': 'BR', 'XLIS': 'LS', 'MTAA': 'MI', 'XMAD': 'MC', 'XETR': 'DE', 'XSTO': 'ST', 'XCSE': 'CO', 'XHEL': 'HE',
           'XOSL': 'OL', 'XWBO': 'VI', 'XDUB': 'IR', 'XWAR': 'WA', 'XLON': 'L', 'XSWX': 'SW'}
COLONNES = ['symbole', 'isin', 'lei', 'nom', 'devise', 'principale']
MINIMUM = 2000  # lignes : au-dessous, une source a changé de forme ou n'a pas tout donné, la table d'avant reste


def lire_url(url, limite=300):
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'fundlib-donnees'}), timeout=limite) as r:
        return r.read()


def lignes_cboe(texte):
    """Les actions d'une liste de Cboe : la première ligne est la date, la deuxième les titres des colonnes."""
    r = list(csv.reader(io.StringIO(texte)))
    return [d for x in r[2:] if (d := dict(zip(r[1], x))).get('asset_class') == 'EQTY' and d.get('mic') in BOURSES and re.fullmatch(r'[A-Z]{2}[A-Z0-9]{9}\d', d.get('isin') or '')]


def symboles(titres):
    """{isin: (symbole, nom, devise, échanges)}. Stockholm et Copenhague écrivent la catégorie d'actions après un tiret (ALIF-B) ; la liste, sans tiret."""
    bruts = {}
    for d in titres:
        t = re.sub(r'[\s./]+', '-', re.sub(r'\s+[A-Z]{2}(\s+Equity)?$', '', (d.get('bloomberg_primary') or '').strip())).strip('-').upper()
        if re.fullmatch(r'[A-Z0-9][A-Z0-9\-]{0,11}', t):
            try:
                echanges = float(d.get('reference_adt_eur') or 0)
            except ValueError:
                echanges = 0
            avant = bruts.get(d['isin'])
            bruts[d['isin']] = (t, BOURSES[d['mic']], d['company_name'].strip(), d['currency'], max(echanges, avant[4] if avant else 0))
    pris = {(t, s) for t, s, *_ in bruts.values()}
    sortie = {}
    for isin, (t, s, nom, devise, echanges) in bruts.items():
        if s in ('ST', 'CO') and len(t) >= 4 and '-' not in t and (t[-1] == 'B' or t[-1] in 'ACD' and (t[:-1] + 'B', s) in pris):
            t = f'{t[:-1]}-{t[-1]}'
        sortie[isin] = (f'{t}.{s}', nom, devise, echanges)
    return sortie


def lei_par_isin(flux, voulus):
    """{isin: LEI} pour les ISIN voulus, lus dans la table de la GLEIF (lignes « LEI,ISIN »)."""
    res = {}
    for l in flux:
        a = l.rstrip('\n').replace('"', '').split(',')
        if len(a) > 1 and a[1] in voulus and re.fullmatch(r'[A-Z0-9]{18}\d{2}', a[0]):
            res[a[1]] = a[0]
    return res


def table(titres, lei):
    """Les lignes de la table : un symbole par ligne ; « principale » : la ligne la plus échangée de la société."""
    lignes, mieux = {}, {}
    for isin, (symbole, nom, devise, echanges) in sorted(titres.items()):
        if isin in lei and symbole not in lignes:
            lignes[symbole] = [symbole, isin, lei[isin], nom, devise]
            if echanges > mieux.get(lei[isin], ('', -1))[1]:
                mieux[lei[isin]] = (symbole, echanges)
    return [x + ['1' if mieux[x[2]][0] == s else '0'] for s, x in sorted(lignes.items())]


def lire_table(chemin=SORTIE):
    """{symbole: {colonne: valeur}} ; vide si la table n'existe pas."""
    if not os.path.exists(chemin):
        return {}
    with open(chemin, encoding='utf-8', newline='') as f:
        return {r['symbole']: r for r in csv.DictReader(f, delimiter='\t')}


def main():
    try:
        titres = symboles([d for marche in ('dxe', 'cxe') for d in lignes_cboe(lire_url(CBOE.format(marche)).decode('utf-8', 'replace'))])
        lien = json.loads(lire_url(GLEIF))
        lien = lien['data'][0] if isinstance(lien.get('data'), list) else lien['data']
        with zipfile.ZipFile(io.BytesIO(lire_url(lien['attributes']['downloadLink']))) as z, z.open(z.namelist()[0]) as f:
            lignes = table(titres, lei_par_isin(io.TextIOWrapper(f, encoding='utf-8'), set(titres)))
    except Exception as e:  # noqa: BLE001 — réseau, forme changée : la table d'avant sert encore
        print(f'::warning::répertoire des actions européennes non relu ({e}) : la table d\'avant reste', flush=True)
        return
    if len(lignes) < MINIMUM:
        print(f'::warning::répertoire : {len(lignes)} lignes seulement, la table d\'avant reste', flush=True)
        return
    with open(SORTIE, 'w', encoding='utf-8', newline='') as f:
        w = csv.writer(f, delimiter='\t', lineterminator='\n')
        w.writerows([COLONNES, *lignes])
    print(f'{len(lignes)} actions européennes reliées à leur société, {sum(x[-1] == "1" for x in lignes)} sociétés', flush=True)


if __name__ == '__main__':
    sys.exit(main())
