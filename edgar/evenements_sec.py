"""Les fusions payées en actions et les scissions, d'après les formulaires que les sociétés déposent à la SEC.

Kimberly-Clark compte 332,6 millions d'actions le 29/10/2026 et achève l'achat de Kenvue le lendemain, payé en partie en actions : jusqu'à son
rapport suivant, rien dans ses comptes ne dit combien elle en a. Le cours n'en montre rien non plus. Deux formulaires publics, ensemble, le disent :
- un S-4 (F-4 pour une étrangère) : des actions nouvelles offertes en paiement d'une fusion. Les index trimestriels de la SEC les listent tous ;
- un 8-K rubrique 2.01, « acquisition ou cession achevée », daté d'après le compte d'actions. Dans la liste des dépôts de la société.
Une fusion sans S-4 (un arrangement canadien, comme Coeur Mining et New Gold) ne se voit pas ici."""
import gzip
import re
import zlib

INDEX = 'https://www.sec.gov/Archives/edgar/full-index/{an}/QTR{trimestre}/form.gz'
EN_TETE = 'Form Type   Company Name                                                  CIK         Date Filed  File Name'
_LIGNE = re.compile(rb'^[SF]-4(?:MEF|EF|/A| POS)? .*? (\d+) +(\d{4}-\d\d-\d\d) +edgar/', re.M)


class IndexIllisible(ValueError):
    """Un index coupé, ou une page d'erreur à sa place."""


def trimestres(depuis, jusqu_a):
    """[(année, trimestre)] de `depuis` à `jusqu_a`."""
    n = lambda jour: int(jour[:4]) * 4 + (int(jour[5:7]) - 1) // 3
    return [(x // 4, x % 4 + 1) for x in range(n(depuis), n(jusqu_a) + 1)]


def deposants(index, ciks, depuis):
    """Les sociétés, parmi `ciks`, qui ont déposé un S-4 ou un F-4 depuis cette date. index : le contenu des fichiers form.gz."""
    trouves = set()
    for contenu in index:
        try:
            texte = gzip.decompress(contenu)
        except (OSError, EOFError, zlib.error) as e:
            raise IndexIllisible(f'index de la SEC illisible ({e})') from e
        if EN_TETE[:24].encode() not in texte:
            raise IndexIllisible('index de la SEC sans son en-tête')
        trouves |= {int(cik) for cik, le in _LIGNE.findall(texte) if le.decode() >= depuis and int(cik) in ciks}
    return trouves


def acquisitions(soumissions, de, a):
    """Les dates des 8-K rubrique 2.01 dont l'événement tombe entre ces deux jours, compris. soumissions : la liste des dépôts d'une société."""
    r = soumissions['filings']['recent']
    dates = [(evenement or depot) for f, evenement, depot, rubriques in zip(r['form'], r['reportDate'], r['filingDate'], r['items'])
             if f.startswith('8-K') and '2.01' in rubriques.split(',')]
    return sorted(x for x in dates if de <= x <= a)
