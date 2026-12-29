"""L'historique français d'avant 2020 : chiffre d'affaires et résultat net part du groupe, lus dans les communiqués de résultats
annuels du registre officiel (info-financiere.gouv.fr, DILA).

    python3 esef/historique_france.py choisir       # liste des communiqués à lire, société par société
    python3 esef/historique_france.py telecharger 480   # secondes ; reprend où il en était
    python3 esef/historique_france.py lire          # tableaux à deux années -> lectures.json
    python3 esef/historique_france.py confirmer     # -> esef/historique_france.json, et la mesure du recouvrement
    python3 esef/historique_france.py rapports 480  # ensuite : les rapports annuels des sociétés à qui il manque des années
    python3 esef/historique_france.py lire && python3 esef/historique_france.py confirmer && python3 esef/historique_france.py epreuve

Un chiffre n'est gardé que sur preuve : deux documents différents d'accord à 1 %, ou un compte de résultat consolidé de
rapport annuel qui se recoupe, ou un tableau qui redonne deux chiffres déjà prouvés. Rien n'est calculé ni interpolé. Un
doute = pas de chiffre.
Dossiers : FRANCE_CACHE (textes et fichiers de travail), FRANCE_MOIS (listes mensuelles du registre), FRANCE_TXT (textes
déjà extraits, lus sans être modifiés).
"""
import collections
import csv
import datetime
import glob
import io
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
import zlib
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.environ.get('FRANCE_CACHE', os.path.join(os.path.dirname(RACINE), 'cache-france'))
MOIS = os.environ.get('FRANCE_MOIS', '/home/claude/promis/mois')
DEJA = os.environ.get('FRANCE_TXT', '/home/claude/promis/txt')
SORTIE = os.path.join(RACINE, 'esef', 'historique_france.json')
ENTETES = {'User-Agent': 'Fundlib fundlib.patrimoine@gmail.com'}
API = 'https://www.info-financiere.gouv.fr/api/explore/v2.1/catalog/datasets/flux-amf-new-prod/'
PREMIER, DERNIER = 2007, 2019   # exercices écrits
JUSQUA = 2023                   # communiqués lus jusqu'à cet exercice, pour mesurer le recouvrement avec ESEF


def nu(x):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFD', x or '').encode('ascii', 'ignore').decode().lower()).strip()


def nom_fichier(u):
    return re.sub(r'\W', '_', u.rsplit('/', 1)[-1])


def ouvrir(u, delai=90):
    for i in range(5):
        try:
            return urllib.request.urlopen(urllib.request.Request(u, headers=ENTETES), timeout=delai).read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                raise
            err = e
        except Exception as e:
            err = e
        time.sleep(2 + 4 * i)
    raise err


# ---------------------------------------------------------------- les sociétés et leurs communiqués

def tableau(chemin, sep):
    with open(chemin, encoding='utf-8-sig') as f:
        return list(csv.DictReader((x for x in f if not x.startswith('#')), delimiter=sep))


def societes():
    """{clé (LEI): {symboles, isins, lei, cloture (mois), esef: {fin: (ca, net)}, devise}} pour les sociétés françaises."""
    with open(os.path.join(RACINE, 'societes-europe.json'), encoding='utf-8') as f:
        ajoutees = json.load(f)['societes']
    base = tableau(os.path.join(RACINE, 'esef', 'societes-europe.csv'), ';')
    cotes = tableau(os.path.join(RACINE, 'esef', 'cotations-europe.tsv'), '\t')
    par = {l['symbole']: l for l in cotes}
    with open(os.path.join(RACINE, 'comptes-europe.json'), encoding='utf-8') as f:
        comptes = json.load(f)
    col = comptes['colonnes']
    fr = sorted({k for k, v in ajoutees.items() if v['pays'] == 'FR'} | {l['symbole'] for l in base if l['pays'] == 'France'})
    res = {}
    for k in fr:
        c = comptes['societes'].get(k) or {}
        lei = c.get('lei') or ajoutees.get(k, {}).get('lei') or par.get(k, {}).get('lei')
        cle = lei or k
        s = res.setdefault(cle, {'symboles': [], 'isins': set(), 'lei': lei, 'cloture': None, 'esef': {}, 'devise': None})
        s['symboles'].append(k)
        if k in par:
            s['isins'].add(par[k]['isin'])
        if lei:
            s['isins'] |= {l['isin'] for l in cotes if l['lei'] == lei and l['isin'][:2] in ('FR', 'NL', 'LU', 'BE')}
        if c.get('exercices'):
            s['devise'] = c.get('devise')
            fin = max(e[0] for e in c['exercices'])
            s['cloture'] = mois_cloture(fin)
            for e in c['exercices']:
                s['esef'][e[0]] = (e[col.index('ca_m')], e[col.index('net_m')])
    return res


def mois_cloture(fin):
    """Le mois de clôture d'une date « AAAA-MM-JJ » ; une clôture dans les premiers jours d'un mois vaut le mois d'avant
    (exercices de 52 semaines)."""
    d = datetime.date.fromisoformat(fin)
    if d.day <= 7:
        d = d.replace(day=1) - datetime.timedelta(days=1)
    return d.month


def liste_du_registre():
    """Les listes mensuelles du registre ; un mois absent du dossier est demandé au registre et gardé dans le cache."""
    res = []
    for a in range(2008, JUSQUA + 2):
        for m in range(1, 13):
            f = os.path.join(MOIS, f'{a}-{m:02d}.csv')
            if not os.path.exists(f):
                f = os.path.join(CACHE, 'mois', f'{a}-{m:02d}.csv')
            if not os.path.exists(f):
                os.makedirs(os.path.dirname(f), exist_ok=True)
                w = (f"uin_dat_amf>=date'{a}-{m:02d}-01' and uin_dat_amf<date'{a + (m == 12)}-{m % 12 + 1:02d}-01' "
                     'and informationdeposee_inf_lng_inf="Français"')
                cols = ('uin_dat_amf,identificationsociete_iso_nom_soc,identificationsociete_iso_cd_isi,identificationsociete_iso_cd_lei,'
                        'informationdeposee_inf_tit_inf,informationdeposee_inf_lng_inf,sous_type_d_information,url_de_recuperation')
                b = ouvrir(API + 'exports/csv?' + urllib.parse.urlencode({'select': cols, 'where': w, 'delimiter': ';'}), 300)
                with open(f + '.part', 'wb') as g:
                    g.write(b)
                os.rename(f + '.part', f)
            res += tableau(f, ';')
    return res


RAPPORT = re.compile(r'document de reference|documentdereference|enregistrement universel|rapport (financier )?annuel|rapport annuel financier|\brfa\b|\bddr\b')
PAS_LE_RAPPORT = re.compile(r'mise a disposition|misea|modalites|semestr|trimestr|actualisation')
ANNUEL = re.compile(r'resultat|results|(exercice|annuel).*(20\d\d)|comptes (annuels|consolides)')
NON = re.compile(r'mise a disposition|modalites|document de reference|enregistrement universel|liquidite|convocation|assemblee|scrutin|droits de vote|'
                 r'offre publique|honoraires|brochure|calendrier|agenda|date de publication|semestr|trimestr|\bs1\b|\b[1-4]t\b|\bt[1-4]\b|\bq[1-4]\b|'
                 r'\b(9|neuf) (premiers )?mois|\bh1\b|resultats? des votes')
VAGUE = re.compile(r'^(version pdf|communiques? au titre de l.obligation.*|communique( de presse)?( version pdf| pdf)?|information privilegiee.*)$')


def interet(titre):
    """0 : à ne pas lire. Plus c'est haut, plus le titre annonce les comptes d'un exercice entier."""
    t = nu(titre)
    if VAGUE.match(t):
        return 1
    if NON.search(t) or not ANNUEL.search(t):
        return 0
    return 3 if re.search(r'annuel|exercice|annual|full.year', t) else 2


def exercice_de_publication(date, cloture):
    """(année de clôture, nombre de mois écoulés) pour un communiqué paru à cette date : l'exercice clos 1 à 6 mois avant."""
    a, m = int(date[:4]), int(date[5:7])
    ecart = (m - cloture) % 12
    if not 1 <= ecart <= 6:
        return None
    return (a if m > cloture else a - 1), ecart


def choisir():
    soc = societes()
    pi, pl = collections.defaultdict(list), collections.defaultdict(list)
    for x in liste_du_registre():
        pi[x['identificationsociete_iso_cd_isi']].append(x)
        pl[x['identificationsociete_iso_cd_lei']].append(x)
    res = {}
    for cle, s in soc.items():
        lignes = [x for i in s['isins'] for x in pi.get(i, [])] + (pl.get(s['lei'], []) if s['lei'] else [])
        cloture = s['cloture']
        if cloture is None:     # clôture inconnue : l'année civile, sauf si les titres parlent d'exercices à cheval
            if any(re.search(r'20\d\d ?[/-] ?(20)?\d\d\b', x['informationdeposee_inf_tit_inf']) for x in lignes):
                continue
            cloture = 12
        par_exercice, rapports, vus = collections.defaultdict(list), collections.defaultdict(list), set()
        for x in lignes:
            u = x['url_de_recuperation'] or ''
            if u in vus or not u.lower().endswith('.pdf') or x['informationdeposee_inf_lng_inf'] != 'Français':
                continue
            vus.add(u)
            titre = x['informationdeposee_inf_tit_inf']
            n = interet(titre)
            p = exercice_de_publication(x['uin_dat_amf'], cloture)
            # « 2010 : un grand millésime » : une information privilégiée parue après la clôture, qui nomme l'année close
            if not n and p and p[1] <= 4 and str(p[0]) in titre and x['sous_type_d_information'] == 'Informations privilégiées' \
                    and not NON.search(nu(titre)):
                n = 1
            if p and PREMIER <= p[0] <= JUSQUA and RAPPORT.search(nu(titre)) and not PAS_LE_RAPPORT.search(nu(titre)):
                rapports[p[0]].append((p[1], x['uin_dat_amf'][:10], u, titre[:200]))
            elif n and p and PREMIER <= p[0] <= JUSQUA:
                par_exercice[p[0]].append((-n, p[1], x['uin_dat_amf'][:10], u, x['informationdeposee_inf_tit_inf'][:200]))
        docs = []
        for ex, v in sorted(par_exercice.items()):
            v.sort()
            docs += [{'ex': ex, 'date': d, 'url': u, 'titre': t} for _, _, d, u, t in v[:6]]
        for ex, v in sorted(rapports.items()):
            docs += [{'ex': ex, 'date': d, 'url': u, 'titre': t, 'rapport': True} for _, d, u, t in sorted(v)[:2]]
        if docs:
            res[cle] = {'symboles': s['symboles'], 'cloture': cloture, 'docs': docs}
    ecrire(os.path.join(CACHE, 'choix.json'), res)
    print(len(soc), 'sociétés françaises,', len(res), 'avec des communiqués,', sum(len(v['docs']) for v in res.values()), 'documents')


def ecrire(chemin, objet, **kw):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin + '.part', 'w', encoding='utf-8') as f:
        json.dump(objet, f, ensure_ascii=False, sort_keys=True, **kw)
    os.replace(chemin + '.part', chemin)


def lire_json(nom):
    with open(os.path.join(CACHE, nom), encoding='utf-8') as f:
        return json.load(f)


# ---------------------------------------------------------------- téléchargement

def chemin_texte(u):
    for d in (DEJA, os.path.join(CACHE, 'txt')):
        p = os.path.join(d, nom_fichier(u) + '.txt')
        if os.path.exists(p):
            return p
    return None


def telecharger(secondes):
    telecharger_liste(sorted({d['url'] for v in tous_les_choix().values() for d in v['docs']}), time.time() + secondes, True)


def telecharger_liste(urls, fin, dire=False):
    for d in ('txt', 'pdf'):
        os.makedirs(os.path.join(CACHE, d), exist_ok=True)
    echecs = os.path.join(CACHE, 'echecs.txt')
    rates = set()
    if os.path.exists(echecs):
        with open(echecs) as f:
            rates = {x.split('\t')[0] for x in f}
    a_faire = [u for u in urls if u not in rates and not chemin_texte(u)]
    refus = []

    def un(u):
        if time.time() > fin or len(refus) > 20:
            return 0
        p = os.path.join(CACHE, 'pdf', nom_fichier(u))
        t = os.path.join(CACHE, 'txt', nom_fichier(u) + '.txt')
        try:
            b = ouvrir(u, 60)
            if b[:5] != b'%PDF-' or len(b) > 80e6:
                raise ValueError('pas un PDF, ou trop gros')
            with open(p, 'wb') as f:
                f.write(b)
            subprocess.run(['pdftotext', '-layout', p, t + '.tmp'], timeout=150, capture_output=True)
            os.replace(t + '.tmp', t)
            return 1
        except Exception as e:
            if getattr(e, 'code', None) == 403:
                refus.append(u)
            with open(echecs, 'a') as f:
                f.write(f'{u}\t{e}\n')
            return 0
        finally:
            if os.path.exists(p):
                os.remove(p)
    with ThreadPoolExecutor(4) as ex:
        n = sum(ex.map(un, a_faire))
    if dire:
        reste = sum(1 for u in urls if not chemin_texte(u))
        print(f'{n} nouveaux ; {reste} sans texte sur {len(urls)} ; refus {len(refus)}')


# ---------------------------------------------------------------- les rapports annuels, seconde preuve

COMPTES = re.compile(r'comptes (annuels et )?consolides|etats financiers|information financiere (annuelle|au 31)|comptes au 31')
PRIORITE = [2010, 2013, 2016, 2019, 2012, 2015, 2018, 2009, 2014, 2011, 2017, 2020, 2008, 2021]
PAR_SOCIETE = 5
MAXIMUM = 700            # rapports choisis à ce tour
GROS = 300_000           # en dessous, un avis de mise à disposition et non le rapport


def candidats_rapports(lignes, cloture):
    """{exercice: [(date, adresse, titre)]} : les documents qui peuvent être le rapport annuel ou les comptes de l'exercice."""
    res = collections.defaultdict(dict)
    for x in lignes:
        u = x['url_de_recuperation'] or ''
        titre = nu(x['informationdeposee_inf_tit_inf'])
        annuel = x['sous_type_d_information'].startswith('Rapports financiers et d\'audit annuels')
        if not u.lower().endswith('.pdf') or x['informationdeposee_inf_lng_inf'] != 'Français':
            continue
        if not (annuel or RAPPORT.search(titre) or COMPTES.search(titre)) or re.search(r'semestr|trimestr|actualisation', titre):
            continue
        a, m = int(x['uin_dat_amf'][:4]), int(x['uin_dat_amf'][5:7])
        if not 1 <= (m - cloture) % 12 <= 9:
            continue
        ex = a if m > cloture else a - 1
        if PREMIER <= ex <= JUSQUA:
            res[ex][u] = (x['uin_dat_amf'][:10], u, x['informationdeposee_inf_tit_inf'][:200])
    return {ex: sorted(v.values()) for ex, v in res.items()}


def poids(u):
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=ENTETES, method='HEAD'), timeout=40) as r:
            return int(r.headers.get('Content-Length') or 0)
    except Exception:
        return 0


def manques(deja_ecrit):
    """Les exercices 2008-2019 auxquels il manque le chiffre d'affaires ou le résultat net."""
    complets = {int(e['fin'][:4]) for e in deja_ecrit if e['ca_m'] is not None and e['net_m'] is not None}
    return set(range(2008, DERNIER + 1)) - complets


def rapports(secondes, tour=1):
    """Choisit et télécharge les rapports des sociétés à qui il manque des exercices, des plus grandes aux plus petites."""
    fin = time.time() + secondes
    soc, choix = societes(), lire_json('choix.json')
    with open(SORTIE, encoding='utf-8') as f:
        ecrit = json.load(f)['societes']
    pi, pl = collections.defaultdict(list), collections.defaultdict(list)
    for x in liste_du_registre():
        pi[x['identificationsociete_iso_cd_isi']].append(x)
        pl[x['identificationsociete_iso_cd_lei']].append(x)
    chemin = os.path.join(CACHE, 'rapports.json')
    pris = lire_json('rapports.json') if os.path.exists(chemin) else {}
    taille = lambda cle: max((abs(ca) for ca, _ in soc[cle]['esef'].values() if ca), default=0)
    ordre = sorted(soc, key=lambda c: (-taille(c), c))
    for d in ('txt', 'pdf'):
        os.makedirs(os.path.join(CACHE, d), exist_ok=True)
    nombre_pris = lambda: sum(len(v['docs']) for v in pris.values())
    pool = ThreadPoolExecutor(4)
    for cle in ordre:
        s = soc[cle]
        avant = pris.get(cle, {})
        if avant.get('tour', 1 if avant else 0) >= tour or time.time() > fin or nombre_pris() >= MAXIMUM:
            continue
        trous = manques(ecrit.get(s['symboles'][0], []))
        cloture = choix.get(cle, {}).get('cloture') or s['cloture'] or 12
        lignes = [x for i in s['isins'] for x in pi.get(i, [])] + (pl.get(s['lei'], []) if s['lei'] else [])
        cands = candidats_rapports(lignes, cloture)
        lus = {d['url'] for d in choix.get(cle, {}).get('docs', []) if d.get('rapport') and chemin_texte(d['url'])
               and os.path.getsize(chemin_texte(d['url'])) > 100_000}
        docs, couverts = [], set()
        deja = {d['ex'] for d in avant.get('docs', [])}
        for ex in PRIORITE:
            utiles = trous & set(range(ex - 4, ex + 1))
            if len(docs) >= PAR_SOCIETE or ex in deja or ex not in cands or not utiles or (not utiles - couverts and len(docs) >= 3):
                continue
            if any(u in lus for _, u, _ in cands[ex]):
                continue
            v = cands[ex][:6]
            avec = sorted(((t, c) for t, c in zip(pool.map(poids, [u for _, u, _ in v]), v) if GROS <= t <= 80e6), reverse=True)
            if not avec:
                continue
            d, u, t = avec[0][1]
            docs.append({'ex': ex, 'date': d, 'url': u, 'titre': t, 'rapport': True})
            couverts |= utiles
        telecharger_liste([d['url'] for d in docs], fin + 100)
        pris[cle] = {'symboles': s['symboles'], 'cloture': cloture, 'docs': avant.get('docs', []) + docs, 'tour': tour}
        ecrire(chemin, pris)
    pool.shutdown()
    print(f'{sum(c in pris for c in ordre)} sociétés sur {len(ordre)} vues, {nombre_pris()} rapports choisis, '
          f'{sum(1 for v in pris.values() for d in v["docs"] if chemin_texte(d["url"]))} avec leur texte')


def tous_les_choix():
    """choix.json et les rapports choisis ensuite, sans doublon."""
    res = lire_json('choix.json')
    if os.path.exists(os.path.join(CACHE, 'rapports.json')):
        for cle, v in lire_json('rapports.json').items():
            if not v['docs']:
                continue
            x = res.setdefault(cle, {'symboles': v['symboles'], 'cloture': v['cloture'], 'docs': []})
            vus = {d['url']: d for d in x['docs']}
            for d in v['docs']:
                if d['url'] in vus:
                    vus[d['url']]['rapport'] = True
                else:
                    x['docs'].append(d)
    return res


# ---------------------------------------------------------------- lecture d'un tableau

NOMBRE = re.compile(r'^\(?[-–−+]? ?(\d{1,3}(?:[ .]\d{3})+|\d+)(?:,\d+)?\)?$')
CA = re.compile(r"^(total (du |des )?)?(chiffre d.affaires( net| consolide| total| global| hors taxes)?|produits? des activites ordinaires|"
                r"produits? des activites|chiffre d.affaires (du )?groupe|revenus?( total| consolide)?|ventes( nettes| consolidees)?|produit net bancaire( \(pnb\))?|pnb|ca consolide|ca)"
                r"( (consolide|total))?( \((ca|pnb)\))?$")
BANQUE = re.compile(r'^produit net bancaire|^pnb')
NET = re.compile(r'^((dont )?(le )?)?(resultat net|benefice net|perte nette|resultat)(( net)?( de l.ensemble)?( consolide)?)?,? ?[-–]? ?\(?'
                 r'((- )?part (du|revenant au) groupe|part de la (societe mere|maison mere)|(attribuable|revenant) aux? '
                 r'(actionnaires|proprietaires)( de la (societe|maison)[- ]mere| du groupe)?|part des actionnaires de la societe mere)\)?'
                 r'( \(rnpg\))?$|^rnpg$|^resultat net \(?pdg\)?$')
ACTIONNAIRES = (r'((aux? )?(actionnaires|proprietaires|porteurs d.actions)( ordinaires)?( de (la )?(societe[- ]mere|maison[- ]mere|l.entreprise|'
                r'l.entite[- ]mere|[a-z .&-]{2,30} s[ae]))?|(au )?groupe|de la societe[- ]mere)')
SOUS_GROUPE = re.compile(r'^([-–•▪o] ?)?(dont ?:? )?([-–] ?)?((la )?(quote-)?part (du groupe|((attribuable|revenant) )?' + ACTIONNAIRES +
                         r'|des actionnaires( de la societe[- ]mere)?)|(attribuables?|revenant) ' + ACTIONNAIRES +
                         r'|(aux )?(actionnaires|proprietaires) de la societe[- ]mere)$')
REPARTITION = re.compile(r'\bpart\b|minoritaire|participations? ne |interets|actionnaires|^[-–•] ?|^dont\b')
NET_TOUT = re.compile(r'^(resultat|benefice)( net)?( consolide| de l.exercice| de la periode| de l.ensemble consolide)*( \(?consolide\)?)?$|^resultat net\b')
INTERDIT_NET = re.compile(r'courant|operationnel|par action|recurrent|ajuste|poursuivi|abandonne|cede|avant|dilue|hors|global|social|opérationnel')


def etiquette(brut):
    e = nu(brut.replace('’', "'").replace('–', '-')).replace("'", '.')
    e = re.sub(r'\(\*+\)|\*+|\(\d{1,2}\)|\(note [^)]*\)|\((en )?(m|k|millions?|milliers)( ?€| d.euros| eur)?\)', '', e)
    e = re.sub(r'\s+\d{1,2}\)?$', '', e)             # appel de note collé au libellé
    return re.sub(r'\s+', ' ', e).strip(' :.-')


def cellules(ligne):
    """[(début, fin, texte)] : les morceaux séparés par au moins deux blancs (l'espace des milliers reste dans le nombre)."""
    ligne = ligne.replace('\u00a0', ' ').replace('\u202f', ' ').replace('\u2009', ' ')
    return [(m.start(), m.end(), m.group()) for m in re.finditer(r'\S+(?: \S+)*', ligne)]


def nombre(t):
    t = t.strip().replace('€', '').replace('M€', '').strip()
    if not NOMBRE.match(t):
        return None
    neg = t.startswith('(') and t.endswith(')') or t.lstrip('(').startswith(('-', '–', '−'))
    v = float(re.sub(r'[^\d,]', '', t).replace(',', '.'))
    return -v if neg else v


DATE_AN = re.compile(r'(?<![\d/.,])(?:(?P<j>[0-3]?\d)[/.](?P<m>[01]?\d)[/.](?P<a4>20[0-2]\d|[0-2]\d)'
                     r'|(?P<a1>20[0-2]\d) ?[/\-–] ?(?P<a2>(?:20)?[0-2]\d)'
                     r'|(?P<seul>20[0-2]\d))(?![\d]|[.,]\d)')


NOMS_DES_MOIS = ['janvier', 'fevrier', 'mars', 'avril', 'mai', 'juin', 'juillet', 'aout', 'septembre', 'octobre', 'novembre', 'decembre']


def annees_entete(ligne, cloture):
    """[(position centrale, année de clôture)] des colonnes annoncées par la ligne. None pour une date qui n'est pas une clôture."""
    res = []
    for m in DATE_AN.finditer(ligne):
        if m['a4']:
            a, mois = int(m['a4']), int(m['m'])
            a += 2000 if a < 100 else 0
            if not 1 <= mois <= 12 or (mois - cloture) % 12 not in (0, 1):
                a = None
        elif m['a1']:
            a1, a2 = int(m['a1']), int(m['a2']) % 100
            a = a1 + 1 if a2 == (a1 + 1) % 100 and cloture != 12 else None
        else:
            a = int(m['seul'])
            # « 31 décembre 2016 » : une clôture ; « 30 juin 2016 » pour une société qui clôt en décembre : non
            nomme = re.search(r'(%s)\s*$' % '|'.join(NOMS_DES_MOIS), nu(ligne[:m.start()]))
            if nomme:
                a = a if NOMS_DES_MOIS.index(nomme[1]) + 1 == cloture else None
            elif cloture != 12:
                a = None
        res.append(((m.start() + m.end()) / 2, a))
    return res


def entete(ligne, cloture):
    """Les colonnes d'années d'une ligne d'en-tête, ou None : deux à six dates, des exercices qui se suivent, dans l'ordre."""
    v = annees_entete(ligne, cloture)
    if not 2 <= len(v) <= 6 or None in [a for _, a in v]:
        return None
    pas = v[1][1] - v[0][1]
    if abs(pas) != 1 or any(b[1] - a[1] != pas or b[0] - a[0] < 8 for a, b in zip(v, v[1:])):
        return None
    # une phrase (« en 2012 contre 2011 ») n'est pas un en-tête : il faut des colonnes écartées
    # une année écrite au milieu d'un long morceau de texte est une phrase ; un long libellé à gauche des colonnes, non
    if any(debut <= centre < fin and fin - debut > 45 for centre, _ in v for debut, fin, _ in cellules(ligne)):
        return None
    return v


UNITE = [(1000.0, r'en milliards|\bmds? ?(€|d.euros|eur)|\bmd€|€ ?mds?\b|\bg€'),
         (0.001, r'en milliers|milliers d|\bk ?€|\bk ?euros?\b|\bkeur\b|€ ?k\b'),
         (1.0, r'en millions|millions d|\bm ?€|\bm ?euros?\b|\bmeur\b|€ ?m\b|€ ?millions|\bmio ?€')]


def unites(texte):
    """L'ensemble des (facteur vers les millions, devise) annoncés par un texte."""
    t = nu(texte.replace('€', ' EURSIGNE ')).replace('eursigne', '€')
    res = set()
    devise = ('USD' if re.search(r'dollars|\busd\b|us ?\$|\$ ?us', t) else None)
    for f, motif in UNITE:
        if re.search(motif, t):
            res.add((f, devise or ('EUR' if re.search(r'euro|€|\beur\b|\b[mk]eur\b', t) else None)))
    return res


def unite_du_tableau(lignes, i_entete, i_ligne, document):
    """L'unité la plus proche : sur la ligne du chiffre, puis de l'en-tête en remontant ; à défaut la seule du document."""
    zone = [lignes[i_ligne]] + lignes[i_entete:i_entete + 3] + list(reversed(lignes[max(0, i_entete - 8):i_entete]))
    for ligne in zone:
        u = unites(ligne)
        if len(u) == 1:
            f, d = next(iter(u))
            return f, d or devise_seule(document)
        if len(u) > 1:
            return None
    u = unites(document)
    facteurs = {f for f, _ in u}
    if len(facteurs) != 1:
        return None
    return facteurs.pop(), devise_seule(document)


def devise_seule(document):
    euro = len(re.findall(r'€|euros?\b', document, re.I))
    dollar = len(re.findall(r'\$|dollars?\b', document, re.I))
    return 'EUR' if euro and dollar * 5 < euro else ('USD' if dollar and euro * 5 < dollar else None)


def valeurs_de_ligne(cells, cols):
    """Le nombre placé sous chaque colonne d'année (centre proche), sinon None."""
    # trois sous-colonnes par année (deux parties et leur total) : c'est le total qu'il faut lire
    tous = [v for _, _, t in cells if (v := nombre(t)) is not None][-3 * len(cols):]
    if len(tous) == 3 * len(cols):
        trios = [tous[i:i + 3] for i in range(0, len(tous), 3)]
        if all(abs(a + b - c) <= 1 and a and b for a, b, c in trios):
            return [c for _, _, c in trios]
    seuil = min(min(abs(b[0] - a[0]) for a, b in zip(cols, cols[1:])) * 0.45, 11)
    # autant de nombres que de colonnes, à partir de la première : ils se lisent dans l'ordre, même si l'en-tête est décalé
    large = min(min(abs(b[0] - a[0]) for a, b in zip(cols, cols[1:])) * 0.75, 14)
    ordre = [((d + f) / 2, v) for d, f, t in cells if (v := nombre(t)) is not None and (d + f) / 2 >= cols[0][0] - seuil]
    if len(ordre) == len(cols) and all(abs(c - col[0]) <= large for (c, _), col in zip(ordre, cols)):
        return [v for _, v in ordre]
    res, pris = [None] * len(cols), [99.0] * len(cols)
    for debut, fin, t in cells:
        v = nombre(t)
        if v is None:
            continue
        d = [abs((debut + fin) / 2 - c[0]) for c in cols]
        k = d.index(min(d))
        if d[k] <= seuil and d[k] < pris[k]:
            res[k], pris[k] = v, d[k]
    return res


def lire_texte(texte, cloture, ex):
    """[{annee, quoi ('ca'|'net'), v (millions), devise, ligne, rang (0 = colonne de l'exercice), retraite, banque}] pour un
    communiqué de l'exercice `ex`."""
    lignes = texte.replace('\f', '\n').split('\n')
    res = []
    courant = None          # (indice, colonnes)
    precedente = []         # étiquettes des lignes récentes
    for i, ligne in enumerate(lignes):
        e = entete(ligne, cloture)
        if e:
            avant = nu(' '.join(lignes[max(0, i - 3):i + 3]))
            entete_texte = nu(' '.join(lignes[max(0, i - 2):i + 2]))
            mauvais = re.search(r'semestr|trimestr|\b[st][1-4]\b|\bq[1-4]\b|[1-4]t ?20|pro[ -]?forma|\b(6|9|six|neuf) mois|social|sociaux', entete_texte)
            # des comptes « ajustés » ne sont pas les comptes consolidés publiés
            mauvais = mauvais or re.search(r'ajuste(e|es|s)?\b', nu(' '.join(lignes[max(0, i - 6):i + 2])))
            if max(a for _, a in e) == ex and not mauvais:
                courant = (i, e, bool(re.search(r'retraite|\brestated', avant)))
            else:
                courant = None
            continue
        cells = cellules(ligne)
        if len(annees_entete(ligne, cloture)) >= 2 and len(cells) >= 2 and not re.search(r'[a-z]{4,} [a-z]{4,} [a-z]{4,}', nu(ligne)):
            courant = None          # un autre en-tête, que l'on ne sait pas lire : le précédent ne vaut plus
            continue
        if not cells:
            continue
        brut = cells[0][2] if nombre(cells[0][2]) is None else ''
        et = etiquette(brut)
        if et:
            precedente = (precedente + [(i, et)])[-6:]
        if not courant or i - courant[0] > 90 or not et:
            continue
        quoi = None
        if CA.match(et):
            quoi = 'ca'
        elif NET.match(et) and not INTERDIT_NET.search(et):
            quoi = 'net'
        elif SOUS_GROUPE.match(et):
            # « part du groupe » seul : la ligne au-dessus doit être le résultat net de l'ensemble
            # (on remonte par-dessus les seules lignes de répartition : « résultat global » ou autre chose arrête la recherche)
            au_dessus = next((x for j, x in reversed(precedente[:-1]) if i - j <= 6 and not REPARTITION.search(x)), '')
            if NET_TOUT.match(au_dessus) and not INTERDIT_NET.search(au_dessus):
                quoi = 'net'
        if not quoi:
            continue
        vals = valeurs_de_ligne(cells[1:], courant[1])
        if None in vals[:2]:
            continue
        u = unite_du_tableau(lignes, courant[0], i, texte)
        if not u or not u[1]:
            continue
        for k in range(len(vals)):
            if vals[k] is None:
                continue
            annee = courant[1][k][1]
            res.append({'annee': annee, 'quoi': quoi, 'v': round(vals[k] * u[0], 4), 'devise': u[1], 'ligne': i + 1,
'entete': courant[0], 'colonnes': len(courant[1]), 'rang': ex - annee, 'retraite': courant[2] and ex - annee == 1, 'banque': bool(BANQUE.match(et)),
                        'pao': bool(re.match(r'(total (des )?)?produits? des', et)), 'vrai_ca': 'affaires' in et})
    return res


SOUS_TOTAL = re.compile(r'^(total|resultat|marge|excedent|benefice|perte|ebit|produit net|revenus? (net|tot)|sous-total|chiffre d.affaires|'
                        r'produits? des activites)')
NET_FINAL = re.compile(r'^(resultat|benefice|perte)( net)?( total)?( consolide| de l.exercice| de la periode| de l.ensemble)*'
                       r'( \(?consolide\)?)?$')
EXPLOITATION = re.compile(r'^resultat (operationnel|d.exploitation)')
MINORITE = re.compile(r'minoritaire|ne (donnant|conferant) pas|attribuables? aux participations|hors groupe|part des tiers')
GROUPE = re.compile(r'part (du |de )?groupe|part (revenant|attribuable)|societe[- ]mere|proprietaires|actionnaires')


def rangees(lignes, debut, cols, cloture):
    """Les lignes chiffrées qui suivent un en-tête : (indice, étiquette, [valeur ou None par colonne]). Un tiret vaut zéro."""
    res = []
    for i in range(debut + 1, min(debut + 100, len(lignes))):
        if entete(lignes[i], cloture):
            break
        cells = cellules(lignes[i])
        if not cells or ('%' in cells[0][2] and nombre(cells[0][2]) is None):
            continue
        a_un_libelle = nombre(cells[0][2]) is None and cells[0][2] not in ('-', '–', '—')
        chiffres = [(d, f, '0' if t in ('-', '–', '—') else t) for d, f, t in cells[1 if a_un_libelle else 0:]]
        vals = valeurs_de_ligne(chiffres, cols)
        if any(v is not None for v in vals):
            res.append((i, etiquette(cells[0][2]) if a_un_libelle else '', vals))
    return res


def chaine(rows, k, depart, tol):
    """La colonne k du compte de résultat : en ajoutant les lignes au chiffre d'affaires, on doit retrouver les sous-totaux,
    dont le résultat d'exploitation, puis le résultat net, après au moins une ligne d'impôt. Renvoie l'indice (dans rows) de la
    ligne du résultat net, ou None."""
    somme, ajoutes, exploitation, impot = rows[depart][2][k], [], False, False
    for j in range(depart + 1, len(rows)):
        _, et, vals = rows[j]
        v = vals[k]
        if v is None or et.startswith('dont'):
            continue
        if abs(v - somme) <= tol and (SOUS_TOTAL.match(et) or not et):
            exploitation = exploitation or bool(EXPLOITATION.match(et))
            if NET_FINAL.match(et) and impot and exploitation:
                return j
            ajoutes = []
            continue
        if NET_FINAL.match(et) and impot:
            return None             # le résultat net écrit n'est pas la somme des lignes
        # un sous-total de quelques lignes (résultat financier après le coût de la dette et les autres charges)
        if SOUS_TOTAL.match(et) and any(abs(v - sum(ajoutes[-n:])) <= tol for n in range(2, min(len(ajoutes), 8) + 1)):
            continue
        # un sous-total écrit avant son détail (« résultat financier », puis ses lignes)
        if 'financ' in et:
            suivantes = [x[2][k] for x in rows[j + 1:j + 7] if x[2][k] is not None]
            if any(abs(v - sum(suivantes[:n])) <= tol for n in range(2, len(suivantes) + 1)):
                continue
        if EXPLOITATION.match(et):
            return None             # un résultat d'exploitation que les lignes au-dessus ne redonnent pas
        somme += v
        ajoutes.append(v)
        impot = impot or 'impot' in et
    return None


def comptes_recoupes(texte, cloture, ex):
    """Les comptes de résultat consolidés d'un rapport annuel qui se recoupent d'eux-mêmes : [{annee, ca, net, devise, ligne}],
    en millions."""
    lignes = texte.replace('\f', '\n').split('\n')
    res = {}
    for i, ligne in enumerate(lignes):
        cols = entete(ligne, cloture)
        if not cols or max(a for _, a in cols) != ex:
            continue
        if re.search(r'semestr|trimestr|pro[ -]?forma|ajuste(e|es|s)?\b|social|sociaux', nu(' '.join(lignes[max(0, i - 6):i + 3]))):
            continue
        rows = rangees(lignes, i, cols, cloture)
        depart = next((j for j, r in enumerate(rows[:6]) if CA.match(r[1])), None)
        if depart is None:
            continue
        u = unite_du_tableau(lignes, i, rows[depart][0], texte)
        if not u or not u[1]:
            continue
        for k in range(len(cols)):
            ca = rows[depart][2][k]
            if not ca or ca <= 0:
                continue
            entiers = all(float(r[2][k]).is_integer() for r in rows[depart:depart + 8] if r[2][k] is not None)
            tol = max(2.5 if entiers else 0.25, ca * 0.0002)
            j = chaine(rows, k, depart, tol)
            if j is None:
                continue
            net = rows[j][2][k]
            suite = [(e, v[k]) for _, e, v in rows[j + 1:j + 7] if v[k] is not None]
            groupe = next((v for e, v in suite if GROUPE.search(e) and not MINORITE.search(e) and not INTERDIT_NET.search(e)), None)
            minorite = next((v for e, v in suite if MINORITE.search(e)), 0)
            if groupe is None and len(suite) >= 2 and MINORITE.search(suite[1][0]) and not INTERDIT_NET.search(suite[0][0]):
                groupe = suite[0][1]        # la ligne du groupe porte le nom de la société, au-dessus des minoritaires
            if groupe is None or min(abs(groupe + minorite - net), abs(groupe - minorite - net)) > tol:
                continue
            annee = cols[k][1]
            res.setdefault(annee, {'annee': annee, 'ca': round(ca * u[0], 4), 'net': round(groupe * u[0], 4), 'devise': u[1],
                                   'ligne': rows[depart][0] + 1})
    return list(res.values())


def proches(a, b, tol=0.01):
    """D'accord à 1 %, avec la tolérance d'un arrondi à l'unité de la dernière décimale publiée (petits montants)."""
    return abs(a - b) <= max(tol * max(abs(a), abs(b)), 0.051)


def valeur_du_document(lectures):
    """La valeur d'un document pour (année, rubrique) : celle que toutes ses lignes redonnent ; en cas de désaccord, celle écrite
    au moins deux fois si toutes les autres ne le sont qu'une fois. Renvoie (valeur, nombre de lignes, lecture) ou None."""
    groupes = []
    for l in lectures:
        for g in groupes:
            if proches(g[0]['v'], l['v']) and g[0]['devise'] == l['devise']:
                g.append(l)
                break
        else:
            groupes.append([l])
    groupes.sort(key=len, reverse=True)
    if not groupes or len(groupes) > 1 and not (len(groupes[0]) >= 2 and len(groupes[1]) == 1):
        return None
    g = groupes[0]
    # « chiffre d'affaires » et « produits des activités ordinaires » différents dans le même document : on ne choisit pas
    autres = [l for h in groupes[1:] for l in h]
    for a, b in (('pao', 'vrai_ca'), ('vrai_ca', 'pao')):
        if any(l.get(a) for l in g) and not any(l.get(b) for l in g) and any(l.get(b) for l in autres):
            return None
    # le montant le plus souvent écrit ; à égalité, le plus précis
    ecrit = collections.Counter(l['v'] for l in g)
    meilleur = max(g, key=lambda l: (ecrit[l['v']], decimales(l['v'])))
    return meilleur['v'], len(g), meilleur


def decimales(v):
    return len(f'{v:.4f}'.rstrip('0').split('.')[1])


def comptes_consolides(lectures):
    """Dans un rapport annuel entier, un chiffre d'affaires n'est pris que dans un tableau qui donne aussi la part du groupe :
    les comptes de la seule société mère et les tableaux par activité ne l'ont pas."""
    avec = {l['entete'] for l in lectures if l['quoi'] == 'net'}
    return [l for l in lectures if l['quoi'] == 'net' or l['entete'] in avec]


def empreinte(texte):
    """Un échantillon stable des nombres d'un texte : deux dépôts du même document ont presque le même."""
    return sorted({zlib.crc32(x.encode()) for x in re.findall(r'\d[\d .,]*\d', texte)})[:200]


def memes(a, b):
    """Le même document déposé deux fois (ou sous deux adresses) : il ne compte que pour un."""
    a, b = set(a), set(b)
    return bool(a or b) and len(a & b) >= 0.9 * len(a | b)


def independants(adresses, empreintes):
    """Au moins deux documents vraiment différents."""
    u = sorted(set(adresses))
    return any(not memes(empreintes.get(a, [a]), empreintes.get(b, [b])) for i, a in enumerate(u) for b in u[i + 1:])


def lire_un(tache):
    cle, cloture, d = tache
    p = chemin_texte(d['url'])
    if not p:
        return cle, d, [], []
    with open(p, encoding='utf-8', errors='replace') as f:
        texte = f.read(5_000_000)
    l = lire_texte(texte, cloture, d['ex'])
    # un tableau de cinq ans n'est pris que s'il donne aussi la part du groupe (pas les comptes de la seule société mère)
    if d.get('rapport'):
        return cle, d, comptes_consolides(l), comptes_recoupes(texte, cloture, d['ex'])
    return cle, d, [x for x in l if x['colonnes'] <= 3] + comptes_consolides([x for x in l if x['colonnes'] > 3]), []


def lire():
    taches = [(cle, v['cloture'], d) for cle, v in tous_les_choix().items() for d in v['docs']]
    res = collections.defaultdict(list)
    with ProcessPoolExecutor(2) as pool:
        for cle, d, l, recoupes in pool.map(lire_un, taches, chunksize=4):
            if l or recoupes:
                with open(chemin_texte(d['url']), encoding='utf-8', errors='replace') as f:
                    marque = empreinte(f.read(5_000_000))
                res[cle].append({'ex': d['ex'], 'date': d['date'], 'url': d['url'], 'lectures': l, 'recoupes': recoupes,
                                 'empreinte': marque})
    ecrire(os.path.join(CACHE, 'lectures.json'), res)
    print(len(taches), 'documents,', sum(map(len, res.values())), 'avec au moins un chiffre,', len(res), 'sociétés')


# ---------------------------------------------------------------- confirmation

def valeurs_par_document(docs, quoi):
    """{année: [(date, adresse, (valeur, nombre de lignes, lecture), exercice du document)]}."""
    res = collections.defaultdict(list)
    for d in docs:
        par_an = collections.defaultdict(list)
        for l in d['lectures']:
            if l['quoi'] == quoi:
                par_an[l['annee']].append(l)
        for annee, ls in par_an.items():
            v = valeur_du_document(ls)
            if v and d['ex'] - 5 <= annee <= d['ex']:
                res[annee].append((d['date'], d['url'], v, d['ex']))
    return {a: sorted(v, key=lambda x: x[:2]) for a, v in res.items()}


def filtrer_recoupes(docs):
    """Un rapport annuel porte aussi des comptes résumés de filiales, qui se recoupent aussi bien. Un compte recoupé n'est gardé
    que si les autres tableaux du même document ne donnent pas un chiffre d'affaires plus grand pour la même année, et s'il est du
    même ordre que les chiffres d'affaires de la société dans tous ses documents."""
    connus = sorted(v[2][0] for liste in valeurs_par_document(docs, 'ca').values() for v in liste)
    if not connus:
        return [dict(d, recoupes=[]) for d in docs]
    milieu = connus[len(connus) // 2]
    res = []
    for d in docs:
        gardes = []
        for r in d.get('recoupes', []):
            autres = [l['v'] for l in d['lectures'] if l['quoi'] == 'ca' and l['annee'] == r['annee']]
            if milieu / 2 <= r['ca'] <= milieu * 2 and r['ca'] >= 0.98 * max(autres, default=0):
                gardes.append(r)
        res.append(dict(d, recoupes=gardes))
    return res


def confirmer_serie(docs, quoi):
    """{année: {v, devise, docs, preuve, retraite?, rappel?}} et {année: raison} pour une rubrique d'une société.
    `docs` : [{'ex', 'date', 'url', 'lectures', 'recoupes'?}].

    Deux documents différents d'accord à 1 % ; à défaut, le compte de résultat consolidé d'un rapport annuel qui se recoupe.
    Le montant retenu est celui de la première publication quand elle est lue ; sinon `rappel` dit qu'il vient d'un document
    plus récent (il a pu être retraité)."""
    valeurs = valeurs_par_document(docs, quoi)
    marques = {d['url']: d['empreinte'] for d in docs if d.get('empreinte')}
    recoupes = collections.defaultdict(list)
    for d in docs:
        for r in d.get('recoupes', []):
            recoupes[r['annee']].append((d['date'], d['url'], r, d['ex']))
    ok, vides = {}, {}
    for annee in sorted(set(valeurs) | set(recoupes)):
        v = valeurs.get(annee, [])
        groupes = []            # documents d'accord entre eux
        for x in v:
            for g in groupes:
                if proches(g[0][2][0], x[2][0]) and g[0][2][2]['devise'] == x[2][2]['devise']:
                    g.append(x)
                    break
            else:
                groupes.append([x])
        r = sorted(recoupes.get(annee, []), key=lambda x: x[:2])
        premiers = [x for x in v if x[3] == annee]
        confirmes = [g for g in groupes if independants([x[1] for x in g], marques)]
        choisi = preuve = None
        if premiers:
            g = next(g for g in groupes if premiers[0] in g)
            if g in confirmes:
                if any(not proches(x[2][0], g[0][2][0]) and x[2][1] >= premiers[0][2][1] for x in premiers):
                    vides[annee] = 'deux documents de l\'exercice se contredisent'
                    continue
                choisi, preuve = g, 'deux documents'
            elif any(x[3] == annee and x[1] == premiers[0][1] and proches(x[2][quoi], premiers[0][2][0]) for x in r):
                choisi, preuve = g, 'compte recoupé'
        elif len(confirmes) == 1:
            choisi, preuve = confirmes[0], 'deux documents'
        if choisi:
            a = choisi[0]
            montant = a[2][0]
            for b in choisi[1:]:
                if decimales(b[2][0]) > decimales(montant) and round(b[2][0], decimales(montant)) == montant:
                    montant = b[2][0]
                    break
            # les deux adresses citées sont celles de deux documents différents
            autre = next((c[1] for c in choisi[1:] if independants([a[1], c[1]], marques)), None)
            x = {'v': montant, 'devise': a[2][2]['devise'], 'docs': [a[1]] + ([autre] if autre else []), 'preuve': preuve}
            if not premiers:
                x['rappel'] = True
            else:
                autres = [g for g in confirmes if g is not choisi and g[0][3] > annee and not proches(g[0][2][0], montant)]
                if autres:
                    x['retraite'] = autres[0][0][2][0]
            ok[annee] = x
            continue
        if r:           # le compte de résultat d'un rapport annuel qui se recoupe vaut preuve à lui seul
            siens = [x for x in r if x[3] == annee] or r
            a = siens[0]
            contre = [x for x in v if x[1] == a[1] and not proches(x[2][0], a[2][quoi])]
            ailleurs = [x for x in premiers if not proches(x[2][0], a[2][quoi])]
            if all(proches(x[2][quoi], a[2][quoi]) for x in siens) and not contre and not ailleurs:
                ok[annee] = {'v': a[2][quoi], 'devise': a[2]['devise'], 'docs': [a[1]], 'preuve': 'compte recoupé'}
                if a[3] != annee:
                    ok[annee]['rappel'] = True
                continue
        rappels = [x for x in v if x[3] > annee]
        if premiers and rappels:
            a, b = premiers[0], rappels[0]
            # désaccord : retraitement seulement si le premier chiffre et le rappel sont sûrs chacun dans son document
            if (a[2][1] >= 2 and b[2][1] >= 2 and b[2][2].get('retraite') and a[2][2]['devise'] == b[2][2]['devise']
                    and 1 / 3 < abs(a[2][0]) / max(abs(b[2][0]), 1e-9) < 3):
                ok[annee] = {'v': a[2][0], 'devise': a[2][2]['devise'], 'docs': [a[1], b[1]], 'retraite': b[2][0],
                             'preuve': 'retraitement annoncé'}
            else:
                vides[annee] = 'les documents ne donnent pas le même chiffre'
        else:
            vides[annee] = 'un seul document lu (%s)' % ('celui de l\'exercice' if premiers else 'un suivant')
    # une unité mal lue : un chiffre d'affaires hors de proportion avec ceux de la même société
    if quoi == 'ca' and len(ok) >= 3:
        milieu = sorted(abs(x['v']) for x in ok.values())[len(ok) // 2]
        for annee in [a for a, x in ok.items() if milieu and not milieu / 30 <= abs(x['v']) <= milieu * 30]:
            del ok[annee]
            vides[annee] = 'hors de proportion avec les autres exercices'
    return ok, vides


def tableaux(docs):
    """Chaque tableau qui donne à la fois chiffres d'affaires et résultats nets : (document, {(année, rubrique): lecture})."""
    for d in docs:
        par = collections.defaultdict(lambda: collections.defaultdict(list))
        for l in d['lectures']:
            par[l['entete']][(l['annee'], l['quoi'])].append(l)
        for t in par.values():
            yield d, {k: v[0] for k, v in t.items() if all(proches(x['v'], v[0]['v']) for x in v)}


def ancrage(docs, series):
    """La preuve de proche en proche : un tableau dont le chiffre d'affaires ET le résultat net d'un exercice sont ceux, déjà
    prouvés, d'autres documents est bien lu ; ses autres colonnes le sont aussi. Deux tableaux qui se contredisent : rien.
    Renvoie {(rubrique, année): entrée}."""
    vus = collections.defaultdict(list)
    marques = {d['url']: d['empreinte'] for d in docs if d.get('empreinte')}
    for d, t in tableaux(docs):
        ancres = {a for (a, q) in t if q == 'ca' and all(
            a in series[x][0] and (a, x) in t and proches(t[(a, x)]['v'], series[x][0][a]['v'])
            and t[(a, x)]['devise'] == series[x][0][a]['devise'] and independants([d['url'], series[x][0][a]['docs'][0]], marques) for x in ('ca', 'net'))}
        if not ancres:
            continue
        for (annee, q), l in t.items():
            if annee not in ancres and (annee, 'ca') in t and (annee, 'net') in t and d['ex'] - 5 <= annee <= d['ex']:
                vus[(q, annee)].append((d['date'], d['url'], l, d['ex']))
    res = {}
    for k, v in vus.items():
        v.sort(key=lambda x: x[:2])
        siens = [x for x in v if x[3] == k[1]] or v
        a = siens[0]
        if all(proches(x[2]['v'], a[2]['v']) for x in siens):
            res[k] = {'v': a[2]['v'], 'devise': a[2]['devise'], 'docs': [a[1]], 'preuve': 'de proche en proche'}
            if a[3] != k[1]:
                res[k]['rappel'] = True
    return res


def date_de_fin(annee, cloture):
    suivant = datetime.date(annee + (cloture == 12), cloture % 12 + 1, 1)
    return (suivant - datetime.timedelta(days=1)).isoformat()


# Jugés en lisant les communiqués (29/12/2026) : leurs tableaux portent d'autres chiffres que les comptes consolidés, sans le
# dire dans l'en-tête. (symbole, rubrique) -> (premier exercice écarté, pourquoi).
A_ECARTER = {
    ('SAF.PA', 'ca'): (2007, 'communiqués en données ajustées'),
    ('SAF.PA', 'net'): (2007, 'communiqués en données ajustées'),
    ('DEC.PA', 'ca'): (2013, 'chiffre d\'affaires ajusté (coentreprises en proportion)'),
    ('ACA.PA', 'ca'): (2007, 'produit net bancaire du groupe Crédit Agricole entier (caisses régionales), pas de la société cotée'),
    ('SAN.PA', 'net'): (2007, 'résultat net des activités hors éléments particuliers, pas le résultat net'),
    ('NXI.PA', 'ca'): (2013, 'reporting opérationnel (coentreprises en proportion)'),
}


def ecarter(serie, symbole, quoi):
    ok, vides = serie
    depuis, pourquoi = A_ECARTER.get((symbole, quoi), (9999, ''))
    for annee in [a for a in ok if a >= depuis]:
        del ok[annee]
        vides[annee] = pourquoi
    return ok, vides


def confirmer():
    lectures, choix, soc = lire_json('lectures.json'), tous_les_choix(), societes()
    sortie, raisons, mesure, epreuve = {}, {}, [], []
    for cle, docs in sorted(lectures.items()):
        v, s = choix[cle], soc[cle]
        docs = filtrer_recoupes(docs)
        series = {q: confirmer_serie(docs, q) for q in ('ca', 'net')}
        for (q, annee), x in ancrage(docs, series).items():
            if annee in series[q][0]:
                # témoin : ce que cette voie dirait d'un chiffre déjà prouvé autrement
                epreuve.append({'voie': 'de proche en proche', 'symbole': v['symboles'][0], 'annee': annee, 'quoi': q, 'lu': x['v'],
                                'autre': series[q][0][annee]['v'], 'docs': x['docs']})
            elif not any(proches(x['v'], l[2][0]) is False for l in valeurs_par_document(docs, q).get(annee, []) if l[3] == annee):
                series[q][0][annee] = x
                series[q][1].pop(annee, None)
        for d in docs:     # témoin de la voie « compte recoupé » : contre les chiffres prouvés par deux documents
            for rec in d.get('recoupes', []):
                for q in ('ca', 'net'):
                    autre = series[q][0].get(rec['annee'])
                    if autre and autre['preuve'] == 'deux documents' and d['url'] not in autre['docs']:
                        epreuve.append({'voie': 'compte recoupé', 'symbole': v['symboles'][0], 'annee': rec['annee'], 'quoi': q,
                                        'lu': rec[q], 'autre': autre['v'], 'docs': [d['url']]})
        series = {q: ecarter(series[q], v['symboles'][0], q) for q in ('ca', 'net')}
        for q in ('ca', 'net'):
            for annee, x in series[q][0].items():
                fin = date_de_fin(annee, v['cloture'])
                ref = [e for f, e in s['esef'].items() if f[:7] == fin[:7]]
                if ref and ref[0][q == 'net'] is not None and s['devise'] == x['devise']:
                    mesure.append({'cle': cle, 'symbole': v['symboles'][0], 'annee': annee, 'quoi': q, 'lu': x['v'],
                                   'esef': ref[0][q == 'net'], 'accord': proches(x['v'], ref[0][q == 'net']),
                                   'retraite': x.get('retraite'), 'docs': x['docs'], 'preuve': x['preuve']})
        exercices = []
        for annee in range(PREMIER, DERNIER + 1):
            ca, net = series['ca'][0].get(annee), series['net'][0].get(annee)
            if ca and net and ca['devise'] != net['devise']:
                ca = net = None
            if not ca and not net:
                continue
            e = {'fin': date_de_fin(annee, v['cloture']), 'ca_m': ca and ca['v'], 'net_m': net and net['v'],
                 'devise': (ca or net)['devise'], 'documents': sorted(set((ca or {}).get('docs', []) + (net or {}).get('docs', [])))}
            retraite = {n: x['retraite'] for n, x in (('ca_m', ca), ('net_m', net)) if x and 'retraite' in x}
            if retraite:
                e['retraite_ensuite'] = retraite
            e['preuve'] = {n: x['preuve'] for n, x in (('ca_m', ca), ('net_m', net)) if x}
            rappel = [n for n, x in (('ca_m', ca), ('net_m', net)) if x and x.get('rappel')]
            if rappel:
                e['lu_dans_un_document_plus_recent'] = rappel
            exercices.append(e)
        for symbole in v['symboles']:
            if exercices:
                sortie[symbole] = exercices
        r = {f'{annee} {q}': pourquoi for q in ('ca', 'net') for annee, pourquoi in series[q][1].items() if PREMIER <= annee <= DERNIER}
        if r:
            raisons[v['symboles'][0]] = r
    ecrire(SORTIE, {'source': 'Communiqués de résultats annuels : registre officiel info-financiere.gouv.fr (DILA), documents servis par '
                              'fr.ftp.opendatasoft.com (adresse de chaque document dans « documents »)',
                    'adresse': 'https://www.info-financiere.gouv.fr/', 'telecharge_le': datetime.date.today().isoformat(),
                    'regle': 'Un chiffre est gardé si deux documents différents le donnent à 1 % près ; ou si le compte de résultat consolidé '
                             'd\'un rapport annuel se recoupe (ventes, résultat d\'exploitation, impôt, résultat net) ; ou si un tableau '
                             'redonne à la fois le chiffre d\'affaires et le résultat net déjà prouvés d\'un autre exercice. Voir « preuve » '
                             'dans chaque exercice. « lu_dans_un_document_plus_recent » : le document de l\'exercice n\'a pas été lu, '
                             'le montant a pu être retraité. Montants en millions.',
                    'societes': sortie}, indent=1)
    ecrire(os.path.join(CACHE, 'raisons.json'), raisons, indent=1)
    ecrire(os.path.join(CACHE, 'mesure.json'), mesure, indent=1)
    ecrire(os.path.join(CACHE, 'epreuve.json'), epreuve, indent=1)
    ex = [e for s in sortie.values() for e in s]
    print(f"{len(sortie)} symboles, {len(ex)} exercices ; {sum(e['ca_m'] is not None for e in ex)} chiffres d'affaires, "
          f"{sum(e['net_m'] is not None for e in ex)} résultats nets ; {sum('retraite_ensuite' in e for e in ex)} retraités ensuite")
    for q in ('ca', 'net'):
        m = [x for x in mesure if x['quoi'] == q]
        print(f"recouvrement ESEF {q} : {len(m)} exercices comparés, {sum(x['accord'] for x in m)} d'accord à 1 %")


def bilan_des_voies():
    for voie in ('compte recoupé', 'de proche en proche'):
        for q in ('ca', 'net'):
            m = [x for x in lire_json('epreuve.json') if x['voie'] == voie and x['quoi'] == q]
            print(f"épreuve « {voie} » {q} : {len(m)} comparés, {sum(proches(x['lu'], x['autre']) for x in m)} d'accord à 1 %")


if __name__ == '__main__':
    quoi = sys.argv[1]
    if quoi in ('telecharger', 'rapports'):
        {'telecharger': telecharger, 'rapports': rapports}[quoi](*map(int, sys.argv[2:]))
    else:
        {'choisir': choisir, 'lire': lire, 'confirmer': confirmer, 'epreuve': bilan_des_voies}[quoi]()
