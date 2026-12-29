"""Lit un rapport annuel ESEF (.zip, ou un seul .xhtml) et rend ses faits numériques sans dimension sous la forme que le lecteur européen attend de
filings.xbrl.org : [[concept, période, unité, valeur]] (construire_comptes_europe.resume_du_rapport), pour appliquer les mêmes règles de lecture.

Rien n'est exécuté, rien n'est extrait sur le disque : les fichiers de l'archive sont lus en mémoire et analysés comme du XML, sans entités externes ni réseau.
Un fait qu'on ne sait pas lire à coup sûr (format inconnu, deux valeurs qui se contredisent) est laissé de côté, jamais deviné.

    python3 esef/lire_ixbrl.py rapport.zip
"""
import io, json, posixpath, re, sys, zipfile
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from lxml import etree

TAILLE_MAX = 400 * 1024 * 1024  # l'archive, et la somme des fichiers qu'elle déclare
IX = ('http://www.xbrl.org/2013/inlineXBRL', 'http://www.xbrl.org/2008/inlineXBRL')
XBRLI = 'http://www.xbrl.org/2003/instance'
ISO4217 = 'http://www.xbrl.org/2003/iso4217'
NIL = '{http://www.w3.org/2001/XMLSchema-instance}nil'
IFRS = re.compile(r'https?://xbrl\.ifrs\.org/taxonomy/[\d-]+/ifrs-full/?')
LEI = re.compile(r'[A-Z0-9]{18}\d\d')


class RapportRefuse(Exception):
    """L'archive ou le fichier ne peut pas être lu sans risque ou n'est pas un rapport balisé."""


def pages_de(z, profondeur=0):
    """[(nom, octets)] des XHTML balisés IFRS d'une archive ouverte : le paquet de rapport les range sous « reports/ », à défaut tous. Les dépôts allemands
    réunissent dans une archive les comptes de la société mère (non balisés en IFRS), des PDF et, dans une archive intérieure, les comptes consolidés : une
    archive sans page balisée IFRS est donc ouverte une fois, et une seule de ses archives intérieures doit en porter."""
    infos = z.infolist()
    for i in infos:
        n = i.filename.replace('\\', '/')
        if n.startswith('/') or re.match(r'[A-Za-z]:', n) or '..' in n.split('/'):
            raise RapportRefuse(f'chemin qui sort de l\'archive : {n[:80]}')
    if sum(i.file_size for i in infos) > TAILLE_MAX:
        raise RapportRefuse('archive de plus de 400 Mo une fois ouverte')
    pages = [i for i in infos if i.filename.lower().endswith(('.xhtml', '.html', '.htm'))]
    dans_reports = [i for i in pages if 'reports' in i.filename.replace('\\', '/').split('/')[:-1]]
    docs = [(i.filename, z.read(i)) for i in sorted(dans_reports or pages, key=lambda i: posixpath.normpath(i.filename))]
    docs = balisees(docs)
    if not docs and not profondeur:
        trouves = []
        for i in infos:
            if i.filename.lower().endswith(('.zip', '.xbri')):
                with zipfile.ZipFile(io.BytesIO(z.read(i))) as interne:
                    d = pages_de(interne, 1)
                if d:
                    trouves.append(d)
        if len(trouves) > 1:
            raise RapportRefuse('plusieurs paquets consolidés dans la même archive')
        docs = trouves[0] if trouves else []
    return docs


def balisees(docs):
    return [(n, b) for n, b in docs if b'inlineXBRL' in b and b'ifrs-full' in b]


def documents(chemin):
    """[(nom, octets)] des fichiers XHTML balisés IFRS de l'archive (ou du seul fichier donné)."""
    with open(chemin, 'rb') as f:
        debut = f.read(4)
        f.seek(0, 2)
        taille = f.tell()
    if taille > TAILLE_MAX:
        raise RapportRefuse(f'fichier de {taille} octets')
    if debut[:2] != b'PK':
        with open(chemin, 'rb') as f:
            docs = balisees([(chemin, f.read())])
    else:
        try:
            with zipfile.ZipFile(chemin) as z:
                docs = pages_de(z)
        except zipfile.BadZipFile as e:
            raise RapportRefuse(f'archive illisible : {e}')
    if not docs:
        raise RapportRefuse('aucun document iXBRL aux normes IFRS')
    return docs


def analyser(octets):
    parseur = etree.XMLParser(huge_tree=True, resolve_entities=False, no_network=True, load_dtd=False)
    try:
        return etree.fromstring(octets, parseur)
    except etree.XMLSyntaxError as e:
        raise RapportRefuse(f'XHTML illisible : {e}')


def qnom(el, texte):
    """'prefixe:nom' → (espace de noms, nom) d'après les déclarations en vigueur sur l'élément."""
    prefixe, _, nom = texte.strip().rpartition(':')
    return el.nsmap.get(prefixe or None), prefixe, nom


def concept(el, texte):
    espace, prefixe, nom = qnom(el, texte)
    if espace and IFRS.fullmatch(espace):
        prefixe = 'ifrs-full'
    elif prefixe == 'ifrs-full':
        prefixe = 'faux-ifrs'
    return f'{prefixe}:{nom}'


def mesure(el):
    espace, prefixe, nom = qnom(el, el.text or '')
    if espace == ISO4217:
        return f'iso4217:{nom}'
    if espace == XBRLI:
        return '' if nom == 'pure' else f'xbrli:{nom}'
    return f'{prefixe}:{nom}'


def unite(u):
    div = u.find(f'{{{XBRLI}}}divide')
    if div is None:
        return '*'.join(mesure(m) for m in u.findall(f'{{{XBRLI}}}measure'))
    haut, bas = ('*'.join(mesure(m) for m in div.findall(f'{{{XBRLI}}}{x}/{{{XBRLI}}}measure')) for x in ('unitNumerator', 'unitDenominator'))
    return f'{haut}/{bas}'


def instant(texte, fin):
    """La date au format xBRL-JSON : une fin (ou un instant) écrite sans heure est le lendemain à 0 h."""
    t = texte.strip()
    if 'T' in t:
        return t[:19]
    d = date.fromisoformat(t[:10])
    return (d + timedelta(days=1) if fin else d).isoformat() + 'T00:00:00'


def contexte(c):
    """(période, identifiant) d'un contexte sans dimension ; (None, identifiant) s'il porte un segment ou un scénario."""
    ident = c.find(f'{{{XBRLI}}}entity/{{{XBRLI}}}identifier')
    qui = (ident.text or '').strip() if ident is not None else ''
    for bloc in (c.find(f'{{{XBRLI}}}entity/{{{XBRLI}}}segment'), c.find(f'{{{XBRLI}}}scenario')):
        if bloc is not None and len(bloc):
            return None, qui
    p = c.find(f'{{{XBRLI}}}period')
    v = lambda n: p.findtext(f'{{{XBRLI}}}{n}') if p is not None else None
    try:
        if v('instant'):
            return instant(v('instant'), True), qui
        if v('startDate') and v('endDate'):
            return f'{instant(v("startDate"), False)}/{instant(v("endDate"), True)}', qui
    except ValueError:
        pass
    return None, qui


def texte_de(el):
    """Le texte d'un fait : tout ce qu'il contient, sauf les commentaires et ix:exclude."""
    morceaux = [el.text or '']
    for e in el:
        if isinstance(e.tag, str) and not (e.tag.startswith('{') and e.tag[1:].split('}')[0] in IX and e.tag.endswith('}exclude')):
            morceaux.append(texte_de(e))
        morceaux.append(e.tail or '')
    return ''.join(morceaux)


POINT = {'num-dot-decimal', 'numdotdecimal', 'numcommadot', 'numspacedot', 'num-dot-decimal-apos', 'numdotdecimalin'}
VIRGULE = {'num-comma-decimal', 'numcommadecimal', 'numdotcomma', 'numspacecomma', 'num-comma-decimal-apos', 'numcomma'}
ZERO = {'fixed-zero', 'zerodash', 'numdash'}


def nombre(texte, format_):
    """La valeur écrite, selon le format déclaré (registre des transformations iXBRL) ; None si on ne sait pas la lire."""
    if format_ in ZERO:
        return Decimal(0)
    t = re.sub(r'[\s\u00a0\u2000-\u200b\u202f\ufeff\u00ad]', '', texte)
    if format_ in POINT:
        t = re.sub(r'[,\'’]', '', t)
    elif format_ == 'numdot':
        t = t.replace(',', '')
    elif format_ in VIRGULE:
        t = re.sub(r'[.\'’]', '', t).replace(',', '.')
    elif format_:
        return None
    if not re.fullmatch(r'\d+(\.\d*)?|\.\d+', t):
        return None
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def ecrit(x):
    t = format(x, 'f')
    return t.rstrip('0').rstrip('.') if '.' in t else t


def lire(chemin):
    """{'faits': [[concept, période, unité, valeur]], 'leis': {identifiants des contextes}, 'ecartes': {raison: nombre}, 'documents': [noms]}."""
    arbres = [(nom, analyser(octets)) for nom, octets in documents(chemin)]
    contextes, unites, leis, ecartes = {}, {}, set(), {}
    for _, racine in arbres:
        for c in racine.iter(f'{{{XBRLI}}}context'):
            periode, qui = contexte(c)
            contextes[c.get('id')] = periode
            leis.add(qui)
        for u in racine.iter(f'{{{XBRLI}}}unit'):
            unites[u.get('id')] = unite(u)

    def ecarte(raison):
        ecartes[raison] = ecartes.get(raison, 0) + 1

    vus, ordre = {}, []
    for _, racine in arbres:
        for el in racine.iter(*[f'{{{ns}}}nonFraction' for ns in IX]):
            if el.get('target') or el.get(NIL) in ('true', '1'):
                continue
            ref = el.get('contextRef')
            if ref not in contextes:
                ecarte('contexte inconnu')
                continue
            if contextes[ref] is None:
                continue  # détaillé par segment, pays… (ou période illisible)
            if el.get('unitRef') not in unites:
                ecarte('unité inconnue')
                continue
            enfants = [e for e in el if isinstance(e.tag, str) and e.tag.endswith('}nonFraction')]
            format_ = el.get('format')
            if format_:
                format_ = qnom(el, format_)[2]
            valeur = nombre(texte_de(enfants[0] if enfants else el), format_)
            if valeur is None:
                ecarte(f'format ou texte illisible ({format_})')
                continue
            try:
                echelle = int(el.get('scale') or 0)
                decimales = el.get('decimals')
                precision = float('inf') if decimales in (None, 'INF') else int(decimales)
            except ValueError:
                ecarte('échelle illisible')
                continue
            valeur = valeur.scaleb(echelle)
            if el.get('sign') == '-' and valeur:
                valeur = -valeur
            cle = (concept(el, el.get('name')), contextes[ref], unites[el.get('unitRef')])
            if cle not in vus:
                ordre.append(cle)
            vus.setdefault(cle, []).append((precision, valeur))
    faits = []
    for cle in ordre:
        valeurs = sorted(vus[cle], key=lambda x: -x[0])
        precision, valeur = valeurs[0]
        # le même fait écrit deux fois (états financiers et annexe) : d'accord à l'arrondi près, sinon aucun n'est pris
        if any(not d_accord(valeur, precision, v, p) for p, v in valeurs[1:]):
            ecarte('deux valeurs contradictoires')
            continue
        faits.append([*cle, ecrit(valeur)])
    return {'faits': faits, 'leis': {x for x in leis if x}, 'ecartes': ecartes, 'documents': [n for n, _ in arbres]}


def d_accord(a, pa, b, pb):
    """Deux écritures d'un même montant : égales à la précision de la moins précise."""
    p = min(pa, pb)
    if p == float('inf'):
        return a == b
    return abs(a - b) <= Decimal(1).scaleb(-int(p))


if __name__ == '__main__':
    r = lire(sys.argv[1])
    print(json.dumps({'leis': sorted(r['leis']), 'ecartes': r['ecartes'], 'faits': len(r['faits'])}, ensure_ascii=False))
