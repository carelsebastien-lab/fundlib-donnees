"""L'historique français d'avant 2020 : chiffre d'affaires et résultat net part du groupe, lus dans les communiqués de résultats
annuels du registre officiel (info-financiere.gouv.fr, DILA).

    python3 esef/historique_france.py choisir       # liste des communiqués à lire, société par société
    python3 esef/historique_france.py telecharger 480   # secondes ; reprend où il en était
    python3 esef/historique_france.py lire          # tableaux à deux années -> lectures.json
    python3 esef/historique_france.py confirmer     # -> esef/historique_france.json, et la mesure du recouvrement

Un chiffre n'est gardé que s'il est écrit dans DEUX communiqués qui s'accordent à 1 % (celui de son exercice, et celui de
l'exercice suivant, où il est rappelé comme année d'avant). Rien n'est calculé ni interpolé. Un doute = pas de chiffre.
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
    fin = time.time() + secondes
    urls = sorted({d['url'] for v in lire_json('choix.json').values() for d in v['docs']})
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
            if b[:5] != b'%PDF-' or len(b) > 40e6:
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
    reste = sum(1 for u in urls if not chemin_texte(u))
    print(f'{n} nouveaux ; {reste} sans texte sur {len(urls)} ; refus {len(refus)}')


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
            if cloture != 12 or re.search(r'(janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre)\s*$', nu(ligne[:m.start()])):
                a = None
        res.append(((m.start() + m.end()) / 2, a))
    return res


def entete(ligne, cloture):
    """Les colonnes d'années d'une ligne d'en-tête, ou None : deux ou trois dates, des exercices qui se suivent, dans l'ordre."""
    v = annees_entete(ligne, cloture)
    if len(v) not in (2, 3) or None in [a for _, a in v]:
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
    seuil = min(min(abs(b[0] - a[0]) for a, b in zip(cols, cols[1:])) * 0.45, 11)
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
            mauvais = re.search(r'semestr|trimestr|\b[st][1-4]\b|\bq[1-4]\b|[1-4]t ?20|pro ?forma|\b(6|9|six|neuf) mois|social|sociaux', entete_texte)
            # des comptes « ajustés » ne sont pas les comptes consolidés publiés
            mauvais = mauvais or re.search(r'ajuste', nu(' '.join(lignes[max(0, i - 6):i + 2])))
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
'entete': courant[0], 'rang': ex - annee, 'retraite': courant[2] and ex - annee == 1, 'banque': bool(BANQUE.match(et)),
                        'pao': bool(re.match(r'(total (des )?)?produits? des', et)), 'vrai_ca': 'affaires' in et})
    return res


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


def lire_un(tache):
    cle, cloture, d = tache
    p = chemin_texte(d['url'])
    if not p:
        return cle, d, []
    with open(p, encoding='utf-8', errors='replace') as f:
        l = lire_texte(f.read(5_000_000), cloture, d['ex'])
    return cle, d, comptes_consolides(l) if d.get('rapport') else l


def lire():
    taches = [(cle, v['cloture'], d) for cle, v in lire_json('choix.json').items() for d in v['docs']]
    res = collections.defaultdict(list)
    with ProcessPoolExecutor(2) as pool:
        for cle, d, l in pool.map(lire_un, taches, chunksize=20):
            if l:
                res[cle].append({'ex': d['ex'], 'date': d['date'], 'url': d['url'], 'lectures': l})
    ecrire(os.path.join(CACHE, 'lectures.json'), res)
    print(len(taches), 'documents,', sum(map(len, res.values())), 'avec au moins un chiffre,', len(res), 'sociétés')


# ---------------------------------------------------------------- confirmation

def confirmer_serie(docs, quoi):
    """{année: {v, devise, docs, retraite?}} et {année: raison} pour une rubrique d'une société.
    `docs` : [{'ex', 'date', 'url', 'lectures'}]."""
    premiers, rappels = collections.defaultdict(list), collections.defaultdict(list)
    for d in docs:
        par_an = collections.defaultdict(list)
        for l in d['lectures']:
            if l['quoi'] == quoi:
                par_an[l['annee']].append(l)
        for annee, ls in par_an.items():
            v = valeur_du_document(ls)
            if v and annee in (d['ex'], d['ex'] - 1, d['ex'] - 2):
                (premiers if annee == d['ex'] else rappels)[annee].append((d['date'], d['url'], v))
    ok, vides = {}, {}
    for annee in sorted(set(premiers) | set(rappels)):
        p, r = sorted(premiers[annee], key=lambda x: x[:2]), sorted(rappels[annee], key=lambda x: x[:2])
        if not p or not r:
            vides[annee] = 'un seul communiqué lu (%s)' % ('celui de l\'exercice' if p else 'le suivant')
            continue
        accords = [(a, b) for a in p for b in r if proches(a[2][0], b[2][0]) and a[2][2]['devise'] == b[2][2]['devise']]
        if accords:
            a, b = accords[0]
            if any(not proches(x[2][0], a[2][0]) and x[2][1] >= a[2][1] for x in p):
                vides[annee] = 'deux communiqués de l\'exercice se contredisent'
                continue
            # le chiffre publié la première fois ; le rappel ne sert que s'il dit le même montant avec plus de décimales
            meilleur = b if decimales(b[2][0]) > decimales(a[2][0]) and round(b[2][0], decimales(a[2][0])) == a[2][0] else a
            ok[annee] = {'v': meilleur[2][0], 'devise': a[2][2]['devise'], 'docs': [a[1], b[1]]}
            continue
        # désaccord : retraitement seulement si chacun des deux chiffres est sûr dans son propre communiqué
        a, b = p[0], r[0]
        annonce = b[2][2]['retraite']
        if a[2][1] >= 2 and b[2][1] >= 2 and annonce and a[2][2]['devise'] == b[2][2]['devise'] and 1 / 3 < abs(a[2][0]) / max(abs(b[2][0]), 1e-9) < 3:
            ok[annee] = {'v': a[2][0], 'devise': a[2][2]['devise'], 'docs': [a[1], b[1]], 'retraite': b[2][0]}
        else:
            vides[annee] = 'les deux communiqués ne donnent pas le même chiffre'
    # une unité mal lue dans les deux documents : un chiffre d'affaires hors de proportion avec ceux de la même société
    if quoi == 'ca' and len(ok) >= 3:
        milieu = sorted(abs(x['v']) for x in ok.values())[len(ok) // 2]
        for annee in [a for a, x in ok.items() if milieu and not milieu / 30 <= abs(x['v']) <= milieu * 30]:
            del ok[annee]
            vides[annee] = 'hors de proportion avec les autres exercices'
    return ok, vides


def date_de_fin(annee, cloture):
    suivant = datetime.date(annee + (cloture == 12), cloture % 12 + 1, 1)
    return (suivant - datetime.timedelta(days=1)).isoformat()


# Jugés en lisant les communiqués (29/12/2026) : leurs tableaux portent d'autres chiffres que les comptes consolidés, sans le
# dire dans l'en-tête. (symbole, rubrique) -> (premier exercice écarté, pourquoi).
A_ECARTER = {
    ('SAF.PA', 'ca'): (2007, 'communiqués en données ajustées'),
    ('SAF.PA', 'net'): (2007, 'communiqués en données ajustées'),
    ('DEC.PA', 'ca'): (2013, 'chiffre d\'affaires ajusté (coentreprises en proportion)'),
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
    lectures, choix, soc = lire_json('lectures.json'), lire_json('choix.json'), societes()
    sortie, raisons, mesure = {}, {}, []
    for cle, docs in sorted(lectures.items()):
        v, s = choix[cle], soc[cle]
        series = {q: ecarter(confirmer_serie(docs, q), v['symboles'][0], q) for q in ('ca', 'net')}
        for q in ('ca', 'net'):
            for annee, x in series[q][0].items():
                fin = date_de_fin(annee, v['cloture'])
                ref = [e for f, e in s['esef'].items() if f[:7] == fin[:7]]
                if ref and ref[0][q == 'net'] is not None and s['devise'] == x['devise']:
                    mesure.append({'cle': cle, 'symbole': v['symboles'][0], 'annee': annee, 'quoi': q, 'lu': x['v'],
                                   'esef': ref[0][q == 'net'], 'accord': proches(x['v'], ref[0][q == 'net']),
                                   'retraite': x.get('retraite'), 'docs': x['docs']})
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
                    'regle': 'Un chiffre est gardé si le communiqué de son exercice et celui du suivant le donnent à 1 % près (ou, retraité ensuite, '
                             's\'il est écrit deux fois dans chacun et le retraitement annoncé). Montants en millions.',
                    'societes': sortie}, indent=1)
    ecrire(os.path.join(CACHE, 'raisons.json'), raisons, indent=1)
    ecrire(os.path.join(CACHE, 'mesure.json'), mesure, indent=1)
    ex = [e for s in sortie.values() for e in s]
    print(f"{len(sortie)} symboles, {len(ex)} exercices ; {sum(e['ca_m'] is not None for e in ex)} chiffres d'affaires, "
          f"{sum(e['net_m'] is not None for e in ex)} résultats nets ; {sum('retraite_ensuite' in e for e in ex)} retraités ensuite")
    for q in ('ca', 'net'):
        m = [x for x in mesure if x['quoi'] == q]
        print(f"recouvrement ESEF {q} : {len(m)} exercices comparés, {sum(x['accord'] for x in m)} d'accord à 1 %")


if __name__ == '__main__':
    quoi = sys.argv[1]
    if quoi == 'telecharger':
        telecharger(int(sys.argv[2]))
    else:
        {'choisir': choisir, 'lire': lire, 'confirmer': confirmer}[quoi]()
