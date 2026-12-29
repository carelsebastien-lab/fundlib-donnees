"""Les documents de la SEC qui disent les scissions : les déclarations 10-12B (index trimestriels d'EDGAR) et leur document d'information (pièce 99.1).
Tout est gardé dans .cache/scissions : le travail se reprend où il s'est arrêté."""
import gzip
import html
import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import date

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.environ.get('SCISSIONS_CACHE') or os.path.join(RACINE, '.cache', 'scissions')
ARCHIVES = 'https://www.sec.gov/Archives/'
AGENT = os.environ.get('EDGAR_UA') or 'Fundlib fundlib.patrimoine@gmail.com'
_dernier = [0.0]


def demander(adresse):
    """Le corps d'une page de la SEC, 3 demandes par seconde au plus, avec reprises."""
    for essai in range(5):
        time.sleep(max(0, _dernier[0] + 0.36 - time.time()))
        _dernier[0] = time.time()
        try:
            r = urllib.request.Request(adresse, headers={'User-Agent': AGENT, 'Accept-Encoding': 'gzip'})
            with urllib.request.urlopen(r, timeout=90) as x:
                d = x.read()
                return gzip.decompress(d) if x.headers.get('Content-Encoding') == 'gzip' else d
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code == 403 and essai > 1:
                raise SystemExit(f'la SEC refuse : {adresse}')
            time.sleep(5 * (essai + 1))
        except OSError:
            time.sleep(5 * (essai + 1))
    return None


def garder(nom, fabrique):
    """Le texte gardé sous ce nom, fabriqué la première fois."""
    chemin = os.path.join(CACHE, nom + '.gz')
    if os.path.exists(chemin):
        with gzip.open(chemin, 'rt', encoding='utf-8') as f:
            return f.read()
    texte = fabrique()
    if texte is not None:
        os.makedirs(CACHE, exist_ok=True)
        with gzip.open(chemin + '.tmp', 'wt', encoding='utf-8') as f:
            f.write(texte)
        os.replace(chemin + '.tmp', chemin)
    return texte


def declarations(depuis=2006, jusqua=None):
    """{cik: {'nom', 'depots': [(jour, forme, chemin)]}} des 10-12B et 10-12B/A."""
    jusqua = jusqua or date.today()
    res = {}
    for an in range(depuis, jusqua.year + 1):
        for t in range(1, 5):
            if (an, t) > (jusqua.year, (jusqua.month + 2) // 3):
                break

            def lignes():
                d = demander(f'{ARCHIVES}edgar/full-index/{an}/QTR{t}/form.idx')
                return None if d is None else '\n'.join(l for l in d.decode('latin-1').splitlines() if l.startswith('10-12B'))

            for l in (garder(f'index-{an}-{t}', lignes) or '').splitlines():
                m = re.match(r'(10-12B(?:/A)?)\s+(.+?)\s+(\d+)\s+(\d{4}-?\d\d-?\d\d)\s+(edgar/\S+)', l)
                if m:
                    s = res.setdefault(int(m[3]), {'nom': m[2], 'depots': []})
                    s['depots'].append((m[4], m[1], m[5]))
    for s in res.values():
        s['depots'].sort()
    return res


def en_texte(brut):
    """Le texte d'une page HTML, sur une seule ligne."""
    brut = re.sub(r'(?is)<(script|style)\b.*?</\1>', ' ', brut)
    brut = re.sub(r'(?i)</?(p|div|tr|td|br|table|li|h\d)\b[^>]*>', ' ', brut)
    brut = html.unescape(re.sub(r'<[^>]*>', '', brut))
    return re.sub(r'\s+', ' ', brut).strip()


def pieces(complet):
    """[(type, texte brut)] d'un dépôt complet (.txt)."""
    return [(m[1].strip().upper(), m[2]) for m in re.finditer(r'(?s)<DOCUMENT>\s*<TYPE>([^\n]*)\n(.*?)</DOCUMENT>', complet)]


def information(complet):
    """Le document d'information d'un dépôt : la pièce 99.1, sinon la plus longue des pièces 99, sinon la déclaration elle-même."""
    p = pieces(complet)
    l = [x for t, x in p if t in ('EX-99.1', 'EX-99')] or [x for t, x in p if t.startswith('EX-99')]
    if not l or len(max(l, key=len)) < 100_000:
        l = [x for t, x in p if t.startswith(('EX-99', '10-12B'))] or l
    return en_texte(max(l, key=len)) if l else ''


def document(chemin):
    """(texte du document d'information, adresse)."""
    adresse = ARCHIVES + chemin

    def lire():
        d = demander(adresse)
        return None if d is None else information(d.decode('latin-1') if b'charset=utf-8' not in d[:5000].lower() else d.decode('utf-8', 'replace'))

    return garder('doc-' + os.path.basename(chemin).replace('.txt', ''), lire), adresse
