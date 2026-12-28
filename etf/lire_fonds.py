"""Lire ce qu'un fonds déclare au régulateur américain : la liste de ses titres et ses rendements (N-PORT, chaque trimestre), ses secteurs (N-CSR, deux fois par an)."""
import collections, hashlib, html, io, json, os, re, time, urllib.error, urllib.request, xml.etree.ElementTree as ET

CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '.cache', 'etf')
UA = os.environ.get('EDGAR_UA') or 'fundlib-donnees'
X, D = '{http://www.xbrl.org/2003/instance}', '{http://xbrl.org/2006/xbrldi}'


def telecharger(url, garder=True, essais=8):
    """Le contenu (octets). La SEC refuse au-delà de quelques demandes par seconde : on attend et on recommence. Un dépôt ne change jamais : gardé
    (`garder` : vrai, faux, ou un mot de plus dans le nom du fichier gardé)."""
    f = os.path.join(CACHE, hashlib.sha1((url if garder is True else f'{url}#{garder}').encode()).hexdigest())
    if garder and os.path.exists(f):
        with open(f, 'rb') as g:
            return g.read()
    for k in range(essais):
        time.sleep(0.25 + 5 * k)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}), timeout=300) as r:
                x = r.read()
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if getattr(e, 'code', 0) == 404:
                raise
            continue
        if b'Request Rate Threshold' in x[:5000]:
            continue
        if garder:
            os.makedirs(CACHE, exist_ok=True)
            with open(f, 'wb') as g:
                g.write(x)
        return x
    raise OSError(f'sans réponse : {url}')


def depots(serie, forme):
    """[(date de dépôt, adresse du dossier)] du plus récent au plus ancien, pour une série de la SEC."""
    # cette liste-là change : gardée le temps d'un passage seulement (le même jour)
    url = f'https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={serie}&type={forme}&dateb=&owner=include&count=100&output=atom'
    x = telecharger(url, garder=time.strftime('%Y-%m-%d')).decode('utf-8', 'replace')
    return sorted(((d, u.rsplit('/', 1)[0]) for d, u in re.findall(r'<filing-date>(.*?)</filing-date>.*?<filing-href>(.*?)</filing-href>', x, re.S)), reverse=True)


def mois_avant(annee, mois, n):
    k = annee * 12 + mois - 1 - n
    return k // 12, k % 12 + 1


GENRES = re.compile(r'EC|EP|UNITS?|[AG]D[RS]S?|DEPOSIT[OA]RY (?:RECEIPT|SHARE)S?', re.I)


def lire_nport(texte, classe=None):
    """{'fonds', 'date', 'titres': [{nom, isin, poids, pays}], 'rendements': {(année, mois): r}, 'euro': dollars pour un euro ce jour-là} d'un dépôt N-PORT. Seules les actions comptent (ordinaires ou
    préférentielles) : ni la trésorerie, ni les contrats à terme."""
    un = lambda motif, t: (re.search(motif, t, re.S) or [None, None])[1]
    fin = un(r'<repPdDate>(\d{4}-\d{2}-\d{2})', texte)
    if not fin:
        return None
    annee, mois = int(fin[:4]), int(fin[5:7])
    rendements = {}
    blocs = re.findall(r'<monthlyTotReturn ([^>]*)/?>', texte)
    bons = [b for b in blocs if classe and classe in b] or blocs[:1]
    for k in (1, 2, 3):
        v = un(rf'rtn{k}="(-?[\d.]+)"', bons[0]) if bons else None
        if v is not None:
            rendements[mois_avant(annee, mois, 3 - k)] = float(v) / 100
    titres = []
    for b in re.findall(r'<invstOrSec>(.*?)</invstOrSec>', texte, re.S):
        # une action s'écrit EC ou EP ; un certificat (PDD à New York) et l'action d'une foncière (« UNITS » : Unibail) sont rangés dans « autre », avec leur genre en clair
        genre = un(r'<assetCat>(.*?)</assetCat>', b) or un(r'<assetConditional assetCat="[^"]*" desc="([^"]*)"', b) or ''
        if not GENRES.fullmatch(genre.strip()) or re.search(r'\bETF\b|\biShares\b', f"{un(r'<title>(.*?)</title>', b)} {un(r'<name>(.*?)</name>', b)}", re.I):  # une part d'un autre fonds n'est pas une société
            continue
        titres.append({'nom': html.unescape(un(r'<name>(.*?)</name>', b) or '').strip(), 'titre': html.unescape(un(r'<title>(.*?)</title>', b) or '').strip(),
                       'isin': un(r'<isin value="([A-Z]{2}[A-Z0-9]{9}\d)"', b) or '', 'poids': float(un(r'<pctVal>(.*?)</pctVal>', b) or 0) / 100, 'pays': un(r'<invCountry>(.*?)</invCountry>', b) or ''})
    taux = collections.Counter(re.findall(r'<currencyConditional curCd="EUR" exchangeRt="([\d.]+)"', texte)).most_common(1)
    euro = 1 / float(taux[0][0]) if taux and taux[0][1] >= 20 and float(taux[0][0]) > 0 else None
    return {'fonds': html.unescape(un(r'<seriesName>(.*?)</seriesName>', texte) or ''), 'date': fin, 'titres': titres, 'rendements': rendements, 'euro': euro}


SECTEURS = [('InformationTech', 'Technologie'), ('Financ', 'Finance'), ('Industrial', 'Industrie / Services'), ('Health', 'Santé'), ('ConsumerDisc', 'Consommation discrétionnaire'),
            ('Communication', 'Communication'), ('ConsumerStap', 'Consommation de base'), ('Energy', 'Énergie / Ressources naturelles'), ('Material', 'Matériaux'), ('Utilit', 'Services publics'),
            ('RealEstate', 'Immobilier')]


def lire_rapport(octets, classe):
    """{'date', 'secteurs': {secteur de l'appli: part}, 'pays': {code: part}, 'nombre'} d'un rapport annuel ou semestriel en données XBRL, pour une classe du fonds."""
    contextes, faits = {}, []
    for _, e in ET.iterparse(io.BytesIO(octets)):
        if e.tag == X + 'context':
            axes = {m.get('dimension').split(':')[-1]: (m.text or '').strip().split(':')[-1] for m in e.iter(D + 'explicitMember')}
            p = e.find(X + 'period')
            contextes[e.get('id')] = (axes, (p.findtext(X + 'instant') or p.findtext(X + 'endDate') or '').strip())
            e.clear()
        elif e.get('contextRef') and e.tag.split('}')[-1] in ('PctOfTotalInv', 'PctOfNav', 'HoldingsCount'):
            faits.append((e.tag.split('}')[-1], e.get('contextRef'), (e.text or '').strip()))
    secteurs, pays, nombre, dates = {}, {}, None, set()
    for quoi, c, v in faits:
        axes, fin = contextes.get(c, ({}, ''))
        if classe not in axes.get('ClassAxis', '') or not re.fullmatch(r'-?[\d.]+', v):
            continue
        dates.add(fin)
        if quoi == 'HoldingsCount':
            nombre = int(float(v))
        elif 'IndustrySectorAxis' in axes:
            s = next((n for d, n in SECTEURS if axes['IndustrySectorAxis'].startswith(d)), 'Autres')
            secteurs[s] = secteurs.get(s, 0) + float(v)
        elif 'GeographicRegionAxis' in axes:
            pays[axes['GeographicRegionAxis']] = float(v)
    return {'date': max(dates), 'secteurs': secteurs, 'pays': pays, 'nombre': nombre} if dates else None


def rapport_xbrl(dossier):
    """L'adresse du fichier de données d'un rapport ; None s'il n'en a pas (avant 2024)."""
    x = json.loads(telecharger(dossier + '/index.json') or b'{}')
    noms = [y['name'] for y in x.get('directory', {}).get('item', []) if y['name'].endswith('_htm.xml')]
    return f'{dossier}/{noms[0]}' if noms else None
