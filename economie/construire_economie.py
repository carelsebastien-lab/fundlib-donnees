"""Les budgets des pays et les prix des matières premières (29/12/2026). Que des sources officielles, réutilisables avec leur nom.

budgets.json : les dépenses et les recettes des administrations publiques de chaque pays, rangées en quelques parts, avec la population, le PIB et la
dette. Eurostat pour l'Union européenne, la zone euro, l'Islande, la Norvège et la Suisse ; l'OCDE pour les autres.
budgets-details/XX.json : le second niveau des dépenses, pour les pays qui le publient.
matieres.json : le prix moyen du mois depuis 1960 (Banque mondiale) et l'euro en dollars depuis 1999 (BCE).

Rien n'est estimé ni prolongé : une année qui ne passe pas les contrôles (regles.py) est absente, et le programme dit pourquoi.

    python3 economie/construire_economie.py
    python3 economie/construire_economie.py --accepter-moins   # à la main : publier malgré le garde-fou
    python3 economie/construire_economie.py --cache /tmp/x --journal /tmp/journal.json   # mise au point
"""
import io
import json
import os
import re
import sys
from datetime import date

DOSSIER = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(DOSSIER)
sys.path.insert(0, DOSSIER)
import regles  # noqa: E402
import sources  # noqa: E402

FONCTIONS = ['TOTAL'] + regles.NIVEAU1
DERNIERS = {1: 8, 2: 5, 3: 6, 4: 9, 5: 6, 6: 6, 7: 6, 8: 6, 9: 8, 10: 9}      # nombre de fonctions de second niveau de chaque division
SECOND = ['GF%02d%02d' % (d, n) for d, m in DERNIERS.items() for n in range(1, m + 1)]
MONNAIES = {'BG': 'BGN', 'CH': 'CHF', 'CZ': 'CZK', 'DK': 'DKK', 'HU': 'HUF', 'IS': 'ISK', 'NO': 'NOK', 'PL': 'PLN', 'RO': 'RON', 'SE': 'SEK'}
ISO = dict(x.split(':') for x in ('AUS:AU AUT:AT BEL:BE BGR:BG CAN:CA CHE:CH CHL:CL COL:CO CRI:CR CZE:CZ DEU:DE DNK:DK ESP:ES EST:EE FIN:FI FRA:FR '
                                  'GBR:GB GRC:GR HRV:HR HUN:HU IRL:IE ISL:IS ISR:IL ITA:IT JPN:JP KOR:KR LTU:LT LUX:LU LVA:LV MEX:MX NLD:NL NOR:NO '
                                  'NZL:NZ POL:PL PRT:PT ROU:RO SVK:SK SVN:SI SWE:SE TUR:TR USA:US CYP:CY MLT:MT').split())
SANS_DETTE_EUROSTAT = ['CH', 'NO']     # leur dette vient de l'OCDE, même mesure (Maastricht, observée). Pas l'Islande : voir regles.RETRAITS
TEMOINS = ['FR', 'DE', 'IT', 'ES', 'NL']          # la contre-épreuve : les mêmes pays lus chez Eurostat et à l'OCDE
MATIERES = {'BRENT': 'Crude oil, Brent', 'GAZ': 'Natural gas, Europe', 'OR': 'Gold', 'ARGENT': 'Silver', 'CUIVRE': 'Copper', 'BLE': 'Wheat, US HRW',
            'CAFE': 'Coffee, Arabica'}
NOMS_SOURCES = {'eurostat': {'nom': 'Eurostat', 'detail': 'Dépenses des administrations publiques par fonction, comptes et dette'},
                'ocde': {'nom': 'OCDE', 'detail': 'Comptes nationaux des administrations publiques et dette du secteur public', 'licence': 'CC BY 4.0'}}


def pays_vide():
    return {'fonctions': {}, 'comptes': {}, 'habitants': {}, 'pib': {}, 'dette': {}, 'monnaie': None}


def note(boite, annee, code, valeur):
    boite.setdefault(annee, {})[code] = valeur


# --- Eurostat ------------------------------------------------------------------------------------------------------------

def lire_eurostat(avant):
    """{code : pays brut}, date de mise à jour. `avant` : l'année en cours, exclue."""
    depuis = {'sector': 'S13', 'unit': ['MIO_NAC', 'MIO_EUR'], 'sinceTimePeriod': 1995}
    cellules, publie = sources.eurostat('gov_10a_exp', na_item='TE', cofog99=FONCTIONS + ['GF0107', 'GF1002', 'GF1003'], **depuis)
    for d in range(1, 11):
        codes = [c for c in SECOND if c.startswith('GF%02d' % d) and c not in ('GF0107', 'GF1002', 'GF1003')]
        cellules += sources.eurostat('gov_10a_exp', na_item='TE', cofog99=codes, **depuis)[0]
    main = sources.eurostat('gov_10a_main', na_item=['TE', 'TR', 'B9', 'D2REC', 'D211REC', 'D29REC', 'D5REC', 'D51A_C1REC', 'D51B_C2REC', 'D61REC', 'D91REC'], **depuis)[0]
    taxag = sources.eurostat('gov_10a_taxag', na_item=['D51', 'D51A', 'D51B'], **depuis)[0]
    dette = sources.eurostat('gov_10dd_edpt1', na_item='GD', **depuis)[0]
    habitants = sources.eurostat('nama_10_pe', na_item='POP_NC', unit='THS_PER', sinceTimePeriod=1995)[0]
    pib = sources.eurostat('nama_10_gdp', na_item='B1GQ', unit=['CP_MNAC', 'CP_MEUR'], sinceTimePeriod=1995)[0]

    geos = {g['geo'] for g, _ in cellules}
    zone = max((g for g in geos if re.fullmatch(r'EA\d\d', g)), key=lambda g: int(g[2:]))
    noms = {g: {'EL': 'GR', 'EU27_2020': 'EU', zone: 'EA'}.get(g, g) for g in geos if not re.fullmatch(r'EA\d\d', g) or g == zone}
    res = {c: pays_vide() for c in noms.values()}

    def cases(liste, unite='MIO_NAC'):
        for g, v in liste:
            a = int(g['time'])
            if g['geo'] in noms and g.get('unit', unite) == unite and 1995 <= a < avant:
                yield res[noms[g['geo']]], a, g, v

    for p, a, g, v in cases(cellules):
        note(p['fonctions'], a, g['cofog99'], v)
    renomme = {'D2REC': 'D2', 'D211REC': 'D211', 'D29REC': 'D29', 'D5REC': 'D5', 'D51A_C1REC': 'D51M', 'D51B_C2REC': 'D51O', 'D61REC': 'D61', 'D91REC': 'D91'}
    for p, a, g, v in cases(main):
        note(p['comptes'], a, renomme.get(g['na_item'], g['na_item']), v)
    for p, a, g, v in cases(taxag):       # la liste nationale des impôts, là où les comptes ne séparent pas ménages et sociétés
        c = p['comptes'].get(a)
        if c is not None:
            c.setdefault({'D51A': 'D51M', 'D51B': 'D51O', 'D51': 'D51'}[g['na_item']], v)
    for p, a, g, v in cases(dette):
        p['dette'][a] = v
    for g, v in habitants:
        if g['geo'] in noms and 1995 <= int(g['time']) < avant:
            res[noms[g['geo']]]['habitants'][int(g['time'])] = int(round(v * 1000))
    for p, a, g, v in cases(pib, 'CP_MNAC'):
        p['pib'][a] = v

    # la monnaie : l'euro quand la série en monnaie nationale et la série en euros disent la même chose la dernière année
    en_euros = {(g['geo'], g['time']): v for g, v in main if g['na_item'] == 'TE' and g['unit'] == 'MIO_EUR'}
    national = {(g['geo'], g['time']): v for g, v in main if g['na_item'] == 'TE' and g['unit'] == 'MIO_NAC'}
    for g, c in noms.items():
        dernier = max((t for x, t in national if x == g), default=None)
        euro = dernier is not None and en_euros.get((g, dernier)) == national[(g, dernier)]
        res[c]['monnaie'] = 'EUR' if euro else MONNAIES.get(c)
    # les années d'avant l'euro : combien d'euros « au taux de conversion » (ceux des montants) faisaient un euro de l'année
    pib_euros = {(g['geo'], int(g['time'])): v for g, v in pib if g['unit'] == 'CP_MEUR'}
    for g, c in noms.items():
        if res[c]['monnaie'] == 'EUR':
            res[c]['avant_euro'] = avant_euro(res[c]['pib'], {a: v for (x, a), v in pib_euros.items() if x == g})
    return res, publie


def avant_euro(national, en_euros):
    """{'1996': taux} : la série nationale divisée par la série en euros de l'année, là où elles diffèrent de plus de 0,5 %."""
    return {str(a): float(f'{national[a] / en_euros[a]:.5g}') for a in sorted(national) if en_euros.get(a) and abs(national[a] / en_euros[a] - 1) > 0.005}


def lire_change():
    """{'USD': {année: combien pour un euro, moyenne de l'année}} (Eurostat ert_bil_eur_a)."""
    res = {}
    for g, v in sources.eurostat('ert_bil_eur_a', statinfo='AVG', unit='NAC', sinceTimePeriod=1995)[0]:
        res.setdefault(g['currency'], {})[int(g['time'])] = v
    return res


def change_utile(pays, cours):
    """Les seules monnaies du fichier autres que l'euro, depuis leur première année publiée. Une année absente reste absente."""
    depuis = {}
    for x in pays.values():
        if x['monnaie'] != 'EUR':
            depuis[x['monnaie']] = min(int(min(x['totaux'])), depuis.get(x['monnaie'], 9999))
    fin = max(int(max(x['totaux'])) for x in pays.values())
    return {m: {str(a): v for a, v in sorted(cours[m].items()) if d <= a <= fin} for m, d in sorted(depuis.items()) if m in cours}


# --- OCDE ----------------------------------------------------------------------------------------------------------------

def lire_ocde(avant):
    t11 = sources.ocde('OECD.SDD.NAD,DSD_NASEC10@DF_TABLE11', 'A..S13...OTE........')
    ops = 'OTE+OTR+B9+D61+D2+D211+D29+D5+D51+D51A+D51B+D51C1+D51C2+D51M+D51O+D91'
    t12 = sources.ocde('OECD.SDD.NAD,DSD_NASEC10@DF_TABLE12', f'A..S13...{ops}.......')
    t10 = sources.ocde('OECD.SDD.NAD,DSD_NASEC10@DF_TABLE10', 'A..S13...D2+D211+D29+D5+D51+D51A+D51B+D51C1+D51C2+D51M+D51O+D61+D91.......')
    habitants = sources.ocde('OECD.SDD.NAD,DSD_NAMAIN10@DF_TABLE3_POP_EMPNC', 'A....POP.......')
    pib = sources.ocde('OECD.SDD.NAD,DSD_NAMAIN10@DF_TABLE1_EXPENDITURE', 'A..S1..B1GQ....XDC.V..')
    # la dette publique observée (statistiques du secteur public), au sens de Maastricht : « GD », au 31 décembre = quatrième trimestre
    dette = sources.ocde('OECD.SDD.NAD,DSD_PSD_D1D4@DF_PSD_D1D4', 'Q..GD.XDC.S13')
    publie = sources.ocde_mise_a_jour('OECD.SDD.NAD,DSD_NASEC10@DF_TABLE11', '1.1')

    res = {}

    def cases(lignes):
        for l in lignes:
            a = int(l['TIME_PERIOD'])
            if l['OBS_VALUE'] and l['REF_AREA'] in ISO and 1995 <= a < avant:
                yield ISO[l['REF_AREA']], a, l, float(l['OBS_VALUE']) * 10 ** int(l.get('UNIT_MULT') or 0)

    for c, a, l, v in cases(t11):
        p = res.setdefault(c, pays_vide())
        note(p['fonctions'], a, 'TOTAL' if l['EXPENDITURE'] == '_T' else l['EXPENDITURE'], v / 1e6)
        p['monnaie'] = l['CURRENCY']
    sens = {'OTE': 'D', 'B9': 'B'}
    for tableau, lignes in (('12', t12), ('10', t10)):      # le tableau 10 ne sert que là où le 12 se tait
        for c, a, l, v in cases(lignes):
            op = l['TRANSACTION']
            if c in res and l['ACCOUNTING_ENTRY'] == sens.get(op, 'C') and (tableau == '12' or a in res[c]['comptes']):
                nom = {'OTE': 'TE', 'OTR': 'TR'}.get(op, op)
                res[c]['comptes'].setdefault(a, {}).setdefault(nom, v / 1e6)
    for p in res.values():          # D51M et D51O, ou à défaut la somme de leurs composantes publiées
        for x in p['comptes'].values():
            for voulu, a, b in (('D51M', 'D51A', 'D51C1'), ('D51O', 'D51B', 'D51C2')):
                if voulu not in x and a in x and b in x:
                    x[voulu] = x[a] + x[b]
    for c, a, l, v in cases(habitants):
        if c in res and l['TRANSACTION'] == 'POP' and l['UNIT_MEASURE'] == 'PS':
            res[c]['habitants'][a] = int(round(v))
    for c, a, l, v in cases(pib):
        if c in res:
            res[c]['pib'][a] = v / 1e6
    for l in dette:
        a, _, trimestre = l['TIME_PERIOD'].partition('-')
        c = ISO.get(l['REF_AREA'])
        if (c in res and trimestre == 'Q4' and 1995 <= int(a) < avant and l['OBS_VALUE']
                and (l['MEASURE'], l['SECTOR'], l['UNIT_MEASURE']) == ('GD', 'S13', 'XDC')):
            res[c]['dette'][int(a)] = float(l['OBS_VALUE']) * 10 ** int(l['UNIT_MULT'] or 0) / 1e6
    return res, publie


# --- mise en forme -------------------------------------------------------------------------------------------------------

def codes_publies(comptes):
    return {k for x in comptes.values() for k, v in x.items() if v is not None}


def preparer(brut, source, journal, code):
    """L'entrée d'un pays dans budgets.json, ou None s'il n'a aucune année de dépenses qui passe."""
    comptes = brut['comptes']
    for a, f in brut['fonctions'].items():
        brut['fonctions'][a], divisions = regles.sans_faux_detail(f)
        journal['detail'] += [[code, source, a, d] for d in divisions]
    fonctions = brut['fonctions']
    essais = []
    for parts in regles.schemas_depenses():
        x = {}
        for a, f in fonctions.items():
            v, remarques, raison = regles.depenses_de_l_annee(f, parts)
            if v is not None:
                raison = regles.controle_comptes(f['TOTAL'], comptes.get(a, {}))
            x[a] = (None if raison else v, remarques, raison)
        essais.append((parts, x))
    parts_dep, dep = regles.choisir(essais)
    essais = [(parts, {a: regles.recettes_de_l_annee(c, parts, besoin) for a, c in comptes.items()})
              for parts, besoin in regles.schemas_recettes(codes_publies(comptes))]
    parts_rec, rec = regles.choisir(essais)

    garde = {}
    for axe, parts, x in (('depenses', parts_dep, dep), ('recettes', parts_rec, rec)):
        annees = {a: r[0] for a, r in x.items() if r[0] is not None}
        for a, r in sorted(x.items()):
            if r[0] is None:
                journal['ecartees'].append([code, source, axe, a, r[2]])
            journal['remarques'] += [[code, axe, a, t] for t in r[1] if r[0] is not None]
        if annees:
            journal['sauts'] += [[code, axe, *s] for s in regles.sauts(annees, parts)]
            garde[axe] = (parts, annees)
    if 'depenses' not in garde:
        journal['sans'].append([code, source, 'aucune année de dépenses par fonction ne passe les contrôles'])
        return None
    if not brut['monnaie']:
        journal['sans'].append([code, source, 'monnaie inconnue'])
        return None

    res = {'monnaie': brut['monnaie'], 'source': source}
    for axe, (parts, annees) in garde.items():
        res[axe] = {'parts': parts, 'annees': {str(a): [regles.montant(v) for v in annees[a]] for a in sorted(annees)}}
    totaux = {}
    for a in sorted({a for _, x in garde.values() for a in x}):
        t = {}
        if comptes.get(a, {}).get('TE') is not None:       # la dépense des comptes ; les parts, par fonction, peuvent s'en écarter un peu
            t['depenses'] = regles.montant(comptes[a]['TE'])
        if 'recettes' in garde and a in garde['recettes'][1]:
            t['recettes'] = regles.montant(comptes[a]['TR'])
        if a in brut['habitants']:
            t['habitants'] = brut['habitants'][a]
        for k in ('pib', 'dette'):
            if a in brut[k]:
                t[k] = regles.montant(brut[k][a])
        totaux[str(a)] = t
    res['totaux'] = totaux
    if brut.get('dette_de') and any('dette' in t for t in totaux.values()):
        res['detteSource'] = brut['dette_de']
    return res


def details(code, entree, fonctions):
    """budgets-details/XX.json, ou None quand le pays ne publie pas le second niveau."""
    publies = {k for x in fonctions.values() for k, v in x.items() if v is not None and len(k) == 6}
    if not any(k.startswith(('GF07', 'GF09')) for k in publies):
        return None
    parts = entree['depenses']['parts']
    res = {}
    for p in parts:
        plus, moins = regles.codes_de_la_part(p, parts)
        codes = [k for k in SECOND if k in publies and k not in moins and (k in plus or k[:4] in plus)]
        annees = {a: [None if fonctions[int(a)].get(k) is None else regles.montant(fonctions[int(a)][k]) for k in codes] for a in entree['depenses']['annees']}
        annees = {a: v for a, v in annees.items() if any(x is not None for x in v)}
        if codes and annees:
            res[p] = {'parts': codes, 'annees': annees}
    return {'version': 1, 'pays': code, 'details': res} if res else None


def completer_la_dette(europe, ailleurs):
    """La Suisse et la Norvège ne sont pas dans la dette d'Eurostat : celle de l'OCDE, dans la même monnaie, ou rien."""
    for c in SANS_DETTE_EUROSTAT:
        e, o = europe.get(c), ailleurs.get(c)
        if e and o and not e['dette'] and o['dette'] and e['monnaie'] == o['monnaie']:
            e['dette'], e['dette_de'] = o['dette'], 'ocde'


def contre_epreuve(europe, budgets, ocde_brut):
    """La dernière année commune des pays témoins, lue chez l'un et chez l'autre."""
    res = []
    for code in TEMOINS:
        a_nous, autre = budgets['pays'].get(code), preparer(ocde_brut[code], 'ocde', {k: [] for k in ('ecartees', 'remarques', 'sauts', 'sans', 'detail')}, code) if code in ocde_brut else None
        if not a_nous or not autre:
            res.append({'pays': code, 'absent': True})
            continue
        for axe in ('depenses', 'recettes'):
            x, y = a_nous.get(axe), autre.get(axe)
            communs = sorted(set(x['annees']) & set(y['annees'])) if x and y else []
            if not communs:
                continue
            a = communs[-1]
            tx, ty = a_nous['totaux'][a][axe], autre['totaux'][a][axe]
            px, py = dict(zip(x['parts'], x['annees'][a])), dict(zip(y['parts'], y['annees'][a]))
            ecarts = {p: round(100 * (py[p] / ty - px[p] / tx), 2) for p in px if p in py}
            res.append({'pays': code, 'axe': axe, 'annee': a, 'eurostat': tx, 'ocde': ty, 'ecart_total_pc': round(100 * (ty / tx - 1), 2),
                        'parts_differentes': sorted(set(px) ^ set(py)), 'ecarts_points': ecarts})
    return res


def construire(aujourdhui, journal):
    """(budgets, {code: détails})."""
    europe, publie_eu = lire_eurostat(aujourdhui.year)
    ailleurs, publie_oc = lire_ocde(aujourdhui.year)
    completer_la_dette(europe, ailleurs)
    budgets = {'version': 1, 'preparLe': aujourdhui.isoformat(),
               'sources': {'eurostat': {**NOMS_SOURCES['eurostat'], 'publieLe': publie_eu},
                           'ocde': {**NOMS_SOURCES['ocde'], **({'publieLe': publie_oc} if publie_oc else {})}},
               'pays': {}}
    fiches = {}
    tous = [(c, p, 'eurostat') for c, p in europe.items()] + [(c, p, 'ocde') for c, p in ailleurs.items() if c not in europe and c not in ('EA', 'EU')]
    for code, brut, source in sorted(tous, key=lambda x: x[0]):
        entree = preparer(brut, source, journal, code)
        if entree:
            budgets['pays'][code] = entree
            d = details(code, entree, brut['fonctions'])
            if d:
                fiches[code] = d
    budgets['change'] = change_utile(budgets['pays'], lire_change())
    budgets['changeAvantEuro'] = {c: {a: v for a, v in europe[c]['avant_euro'].items() if a in x['totaux']}
                                  for c, x in budgets['pays'].items() if x['source'] == 'eurostat' and europe[c].get('avant_euro')}
    budgets['changeAvantEuro'] = {c: x for c, x in budgets['changeAvantEuro'].items() if x}
    journal['contre_epreuve'] = contre_epreuve(europe, budgets, ailleurs)
    return budgets, fiches


# --- matières premières --------------------------------------------------------------------------------------------------

def prix(x):
    return round(x, 2) if x >= 10 else float(f'{x:.4g}')


def lire_prix(classeur):
    """(mois, {code: valeurs}, {code: unité}, premier mois où le Brent diffère de la moyenne)."""
    import openpyxl
    feuille = list(openpyxl.load_workbook(io.BytesIO(classeur), read_only=True, data_only=True)['Monthly Prices'].iter_rows(values_only=True))
    haut = next(i for i, l in enumerate(feuille) if MATIERES['BRENT'] in l)
    titres = [str(x).strip() for x in feuille[haut]]
    place = {c: titres.index(n) for c, n in MATIERES.items()}
    moyenne = titres.index('Crude oil, average')
    unites = {c: str(feuille[haut + 1][k]).strip().strip('()') for c, k in place.items()}
    lignes = {l[0].replace('M', '-'): l for l in feuille[haut + 2:] if isinstance(l[0], str) and re.fullmatch(r'\d{4}M\d\d', l[0])}
    nombre = lambda x: isinstance(x, (int, float))
    propre = next((m for m, l in sorted(lignes.items()) if nombre(l[place['BRENT']]) and nombre(l[moyenne]) and l[place['BRENT']] != l[moyenne]), None)
    valeurs = {c: {m: prix(l[k]) for m, l in lignes.items() if nombre(l[k])} for c, k in place.items()}
    return valeurs, unites, propre


def suite_de_mois(debut, fin):
    a, m = map(int, debut.split('-'))
    res = []
    while f'{a:04d}-{m:02d}' <= fin:
        res.append(f'{a:04d}-{m:02d}')
        a, m = (a, m + 1) if m < 12 else (a + 1, 1)
    return res


def serie(colonne, unite, valeurs, ce_mois):
    """La forme compacte : une valeur par mois depuis `debut`, null pour un mois absent. Le mois en cours n'est pas fini."""
    finis = sorted(m for m in valeurs if m < ce_mois)
    if not finis:
        raise SystemExit(f'{colonne} : aucune valeur lue')
    return {'colonne': colonne, 'unite': unite, 'debut': finis[0], 'valeurs': [valeurs.get(m) for m in suite_de_mois(finis[0], finis[-1])]}


def matieres(aujourdhui):
    valeurs, unites, brent_propre = lire_prix(sources.classeur_banque_mondiale())
    ce_mois = aujourdhui.isoformat()[:7]
    res = {'version': 1, 'preparLe': aujourdhui.isoformat(),
           'sources': {'prix': 'Banque mondiale, Commodity Price Data, « Pink Sheet » (CC BY 4.0)', 'EURUSD': 'Banque centrale européenne'}}
    for c, nom in MATIERES.items():
        res[c] = serie(nom, unites[c], {m: v for m, v in valeurs[c].items() if m >= '1960-01'}, ce_mois)
    if brent_propre:
        res['BRENT']['remarque'] = f'Identique à la moyenne des pétroles bruts du classeur avant {brent_propre}.'
    res['EURUSD'] = serie('ECB reference exchange rate, US dollar/Euro (moyenne du mois)', '$/EUR', sources.euro_dollar(sources.demander(sources.BCE).decode()), ce_mois)
    if not 0.6 < res['EURUSD']['valeurs'][-1] < 2:
        raise SystemExit('BCE : un dollar hors de tout ordre de grandeur')
    return res


# --- écriture ------------------------------------------------------------------------------------------------------------

def lire(chemin):
    if not os.path.exists(chemin):
        return None
    with open(chemin, encoding='utf-8') as f:
        return json.load(f)


def ecrire(chemin, contenu):
    avant = lire(chemin)
    if avant is not None and {**avant, 'preparLe': ''} == {**contenu, 'preparLe': ''}:
        return False
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, 'w', encoding='utf-8') as f:
        json.dump(contenu, f, ensure_ascii=False, separators=(',', ':'))
    return True


def ecrire_fiche(chemin, contenu):
    """Une fiche de détails n'a pas de date : réécrite seulement si elle change."""
    if lire(chemin) == contenu:
        return False
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, 'w', encoding='utf-8') as f:
        json.dump(contenu, f, ensure_ascii=False, separators=(',', ':'))
    return True


def publier(racine, budgets, fiches, prix_mois, accepter_moins=False):
    """Les contrôles d'abord, pour tout : une seule perte et rien n'est écrit. `accepter_moins` : passage à la main, après lecture des raisons."""
    chemins = {n: os.path.join(racine, n) for n in ('budgets.json', 'matieres.json', 'budgets-details')}
    avant, avant_prix = lire(chemins['budgets.json']), lire(chemins['matieres.json'])
    dossier = chemins['budgets-details']
    anciennes = {n[:-5]: lire(os.path.join(dossier, n)) for n in os.listdir(dossier) if n.endswith('.json')} if os.path.isdir(dossier) else {}
    if avant and not accepter_moins:
        regles.reprendre(avant, budgets)      # rien de publié la veille ne disparaît : gardé tel quel, et signalé
        for champ, par_qui in budgets.get('gardees', {}).items():
            for qui, annees in par_qui.items():
                print(f"Gardé de la veille, la source ne le donne plus : {champ}, {qui}, {', '.join(annees)}")
    raison = ' ; '.join(x for x in (avant and regles.perte(avant, budgets, anciennes, fiches),
                                    avant_prix and regles.perte_matieres(avant_prix, prix_mois)) if x)
    if raison:
        if not accepter_moins:
            raise SystemExit(f'Garde-fou : {raison} ; rien n’est remplacé (--accepter-moins à la main, après lecture)')
        print(f'--accepter-moins, malgré : {raison}')
        for c in set(anciennes) - set(fiches):
            os.remove(os.path.join(dossier, f'{c}.json'))
    n = sum(ecrire_fiche(os.path.join(dossier, f'{c}.json'), x) for c, x in fiches.items())
    for nom, x in (('budgets.json', budgets), ('matieres.json', prix_mois)):
        print(f"{nom} : {'écrit' if ecrire(chemins[nom], x) else 'rien de nouveau'}, {os.path.getsize(chemins[nom]) / 1e3:.0f} ko")
    print(f'budgets-details : {n} fiches écrites sur {len(fiches)}')


def main():
    option = lambda nom: sys.argv[sys.argv.index(nom) + 1] if nom in sys.argv else None
    sources.CACHE = option('--cache')
    aujourdhui = date.today()
    journal = {k: [] for k in ('ecartees', 'remarques', 'sauts', 'sans', 'detail')}
    budgets, fiches = construire(aujourdhui, journal)
    prix_mois = matieres(aujourdhui)
    print(f"{len(budgets['pays'])} pays, {len(journal['ecartees'])} années écartées, {len(journal['sauts'])} sauts signalés")
    for (code, champ), raison in regles.RETRAITS.items():
        print(f'Retiré exprès : {code}, {champ} : {raison}')
    for k in ('sans', 'detail', 'ecartees', 'remarques', 'sauts', 'contre_epreuve'):
        for x in journal[k]:
            print(k, x)
    if option('--journal'):
        with open(option('--journal'), 'w', encoding='utf-8') as f:
            json.dump(journal, f, ensure_ascii=False)
    publier(RACINE, budgets, fiches, prix_mois, '--accepter-moins' in sys.argv)


if __name__ == '__main__':
    main()
