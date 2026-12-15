"""Garde de l'ouvrier « manques » : dit si le changement préparé par Claude peut entrer seul sur main.

Lit l'index Git (l'appelant a fait `git add -A`), écrit `rien`, `accepte` et `robots` dans $GITHUB_OUTPUT
et les motifs de refus dans .ouvrier/refus.md. Rend toujours le code 0, même quand git ne se lit pas (le changement est
alors refusé) : c'est le workflow qui décide.

Le code des robots (.py hors de tests/) n'entre jamais seul : il tournerait ensuite avec un jeton d'écriture et le
secret EDGAR_UA, et aucune liste de mots ne dit sûrement ce qu'un code fera. Un test (sous tests/) entre seul s'il est
petit, n'ajoute ni adresse web ni appel au système, et n'importe qu'une liste fermée de modules. Une table (.csv, .tsv)
entre seule tant qu'elle ne perd aucune ligne, et qu'aucune société n'est ajoutée à une liste de base
(esef/societes-europe.csv, monde/societes-monde.csv...). Les extraits de test et le journal ne sont pas concernés.

`garde_ouvrier.py --secrets BASE COMPTE_RENDU` écrit seulement où un secret apparaît (« le changement », « le compte
rendu »), d'après le changement depuis BASE et le fichier COMPTE_RENDU : le workflow s'en sert avant tout dépôt. Ce
mode rend 0 quand la recherche a eu lieu, et 2 quand git ne se lit pas : rien ne doit alors être déposé.
"""
import ast
import os
import re
import subprocess
import sys
from collections import Counter

PREFIXES_PERMIS = ('edgar/', 'esef/', 'monde/', 'tests/')
FICHIERS_PERMIS = ('comptes_communs.py', 'ouvriers/journal-manques.md')

ROBOTS_PAR_PREFIXE = {
    'esef/': ['comptes-europe.yml'],
    'edgar/': ['comptes-us.yml'],
    'monde/': ['fiches-monde.yml'],
}
ROBOTS_PAR_FICHIER = {
    'comptes_communs.py': ['comptes-us.yml', 'comptes-europe.yml'],
}

MOTIF_CLE_ANTHROPIC = 'sk-ant-'
# une adresse électronique dans un secret (EDGAR_UA) : seule, elle est déjà une donnée personnelle
ADRESSE_ELECTRONIQUE = re.compile(r'[^\s<>()\[\]{}"\',;:]+@[^\s<>()\[\]{}"\',;:]+')
# la ponctuation qui l'entoure dans la valeur (« contact@exemple.invalid. », « «…» ») n'en fait pas partie
BORDS_D_ADRESSE = re.compile(r'^\W+|\W+$')

LIGNES_DE_CODE_MAX = 80
IMPORTATION = re.compile(r'(?:^|[;:])\s*(?:import\s|from\s+\S+\s+import\b)')
ADRESSE_WEB = re.compile(r'https?://', re.IGNORECASE)
MOTS_DE_CODE_A_RELIRE = ('subprocess', 'os.system', 'eval(', 'exec(', '__import__', 'socket',
                         'base64', 'pickle', 'marshal', 'ctypes', 'open(', '.git',
                         'getattr(', '__builtins__', '__subclasses__', '__globals__', 'globals(', 'compile(',
                         'importlib', 'breakpoint(',
                         # ce que os, sys et pytest (permis dans les tests) ouvriraient sans importation de plus
                         'importorskip', 'pytest.main', 'sys.modules', 'popen', 'os.exec', 'spawn', 'fork(')
# « environ » et « getenv » sous leurs formes Python seulement (os.environ, environ[…], environ.get, 'environ',
# getenv) : les mots français « environ » et « environnement » restent permis dans un commentaire de test
FORMES_DE_CODE_A_RELIRE = {
    'environ': re.compile(r"\.\s*environb?\b|\benvironb?\s*(?:\[|\.\s*get\b)|['\"]environb?['\"]"),
    'getenv': re.compile(r'\bgetenv'),
}
# dans tests/ : modules qu'un test peut importer, en plus des modules du dépôt ; os, sys et pytest seulement par
# « import os » (sans « as » ni « from ») pour que « os.system » et les autres mots restent visibles
MODULES_DES_TESTS = ('json', 'pathlib', 'sys', 'os', 'pytest')
MODULES_SANS_ALIAS = ('sys', 'os', 'pytest')
DOSSIERS_DE_MODULES = ('edgar/', 'esef/', 'monde/', 'outils/')
OPEN_SEUL = re.compile(r'(?<![\w.])open\(')
# fichiers que Python charge sans source lisible : ils passeraient à côté des règles ci-dessus
SUFFIXES_COMPILES = ('.pyc', '.pyo', '.pyd', '.so', '.pth')
MODES_LIEN = ('120000', '160000')  # lien symbolique, sous-module
# tables : une ligne retirée (une société ou un lien en moins) attend une relecture ; dans une liste de base, une
# société ajoutée aussi (c'est le travail du second ouvrier)
SUFFIXES_DE_TABLES = ('.csv', '.tsv')
DOSSIERS_DES_BASES = ('edgar', 'esef', 'monde')


def chemin_permis(chemin: str) -> bool:
    if not chemin or chemin.startswith('/'):
        return False
    segments = chemin.split('/')
    # '..' et tout fichier ou dossier caché (.gitattributes, .gitmodules...) sont refusés
    if any(seg == '' or seg.startswith('.') for seg in segments):
        return False
    return chemin in FICHIERS_PERMIS or any(chemin.startswith(p) and len(chemin) > len(p) for p in PREFIXES_PERMIS)


def robots_a_relancer(chemins: list[str]) -> list[str]:
    robots = set()
    for c in chemins:
        for prefixe, noms in ROBOTS_PAR_PREFIXE.items():
            if c.startswith(prefixe):
                robots.update(noms)
        robots.update(ROBOTS_PAR_FICHIER.get(c, []))
    return sorted(robots)


def _valeurs_secretes(secrets: list[str] | None) -> list[tuple[int, str]]:
    """(numéro du secret, morceau en minuscules) : chaque ligne non vide du secret nettoyée des blancs, la valeur aux
    blancs réduits (comme les robots l'envoient), et chaque adresse électronique qu'elle contient."""
    morceaux = []
    for i, s in enumerate(secrets or [], 1):
        s = s or ''
        candidats = [ligne.strip() for ligne in s.splitlines()] + [' '.join(s.split())]
        candidats += [BORDS_D_ADRESSE.sub('', a) for a in ADRESSE_ELECTRONIQUE.findall(s)]
        for morceau in candidats:
            morceau = morceau.lower()
            if morceau and (i, morceau) not in morceaux:
                morceaux.append((i, morceau))
    return morceaux


def _motifs_dans(textes: list[str], secrets: list[str] | None, lieu: str) -> list[str]:
    motifs = []
    if any(MOTIF_CLE_ANTHROPIC in t for t in textes):
        motifs.append(f'clé Anthropic (« {MOTIF_CLE_ANTHROPIC} ») dans {lieu}')
    morceaux, vus = _valeurs_secretes(secrets), set()
    en_minuscules = [t.lower() for t in textes] if morceaux else []
    for i, morceau in morceaux:
        if i not in vus and any(morceau in t for t in en_minuscules):
            vus.add(i)
            motifs.append(f'valeur du secret n°{i} recopiée dans {lieu}')
    return motifs


def lignes_ajoutees(diff: str) -> list[str]:
    """Lignes ajoutées d'un diff. Les en-têtes de fichier (jusqu'au premier @@) ne comptent pas."""
    ajoutees, entete = [], False
    for l in diff.split('\n'):
        if l.startswith('diff --git '):
            entete = True
        elif l.startswith('@@'):
            entete = False
        elif not entete and l.startswith('+'):
            ajoutees.append(l[1:])
    return ajoutees


def secrets_dans_le_diff(diff: str, secrets: list[str]) -> list[str]:
    """Rend des motifs de refus, jamais la valeur d'un secret. Seules les lignes ajoutées comptent."""
    return _motifs_dans(lignes_ajoutees(diff), secrets, 'une ligne ajoutée')


def _nettoyer(chemin: str, longueur: int = 100) -> str:
    propre = ''.join(c if c.isprintable() else '?' for c in chemin)
    return propre if len(propre) <= longueur else propre[:longueur] + '...'


def _chemin_d_entete(ligne: str) -> str:
    """Chemin d'une ligne « +++ b/x » : git met entre guillemets un nom à caractères spéciaux et ajoute une tabulation
    après un nom qui contient une espace."""
    c = ligne[4:].rstrip('\t')
    if len(c) > 1 and c.startswith('"') and c.endswith('"'):
        try:
            c = ast.literal_eval('b' + c).decode('utf-8', 'replace')
        except (ValueError, SyntaxError):
            c = c[1:-1]
    return c[2:] if c.startswith(('a/', 'b/')) else c


def fichiers_du_diff(diff: str) -> list[dict]:
    """Pour chaque fichier du diff : son chemin (None s'il est supprimé), son ancien chemin (None s'il est créé), ses
    lignes ajoutées et retirées, et s'il devient un lien. Les en-têtes « --- a/x » et « +++ b/x » donnent les chemins
    (lignes « ancien » et « chemin » d'un « --no-renames », toujours le même fichier)."""
    fichiers, courant, entete = [], None, False
    for l in diff.split('\n'):
        if l.startswith('diff --git '):
            courant, entete = {'chemin': None, 'ancien': None, 'lignes': [], 'retirees': [], 'lien': False}, True
            fichiers.append(courant)
        elif courant is None:
            continue
        elif l.startswith('@@'):
            entete = False
        elif entete:
            if l.startswith('+++ ') and l != '+++ /dev/null':
                courant['chemin'] = _chemin_d_entete(l)
            elif l.startswith('--- ') and l != '--- /dev/null':
                courant['ancien'] = _chemin_d_entete(l)
            elif l.split(' ')[:2] in (['new', 'mode'], ['new', 'file']) and l.split(' ')[-1] in MODES_LIEN:
                courant['lien'] = True
        elif l.startswith('+'):
            courant['lignes'].append(l[1:])
        elif l.startswith('-'):
            courant['retirees'].append(l[1:])
    return fichiers


def ajouts_par_fichier(diff: str) -> list[dict]:
    """Pour chaque fichier créé ou modifié du diff : son chemin, ses lignes ajoutées, et s'il est un lien."""
    return [f for f in fichiers_du_diff(diff) if f['chemin'] is not None]


def est_liste_de_base(chemin: str) -> bool:
    """Une liste des sociétés que suivent les robots : edgar/, esef/ ou monde/societes-*.csv."""
    dossier, _, nom = chemin.rpartition('/')
    return dossier in DOSSIERS_DES_BASES and nom.startswith('societes-') and nom.endswith('.csv')


def _cle_de_ligne(ligne: str) -> str | None:
    """Clé d'une ligne de table : son premier champ (« ; », « , » ou tabulation). Une ligne vide ou un commentaire (#)
    n'est pas une ligne de données."""
    ligne = ligne.strip()
    if not ligne or ligne.startswith('#'):
        return None
    return re.split(r'[;,\t]', ligne, maxsplit=1)[0].strip().strip('"')


def regles_de_tables(diff: str, nommer=_nettoyer) -> list[str]:
    """Motifs « à relire » des tables, jamais la ligne en cause : le fichier et le nombre de lignes. Une ligne corrigée
    (même clé retirée puis remise) entre seule."""
    motifs = []
    pluriel = lambda n: f'{n} ligne' + ('s' if n > 1 else '')
    for f in fichiers_du_diff(diff):
        chemin = f['chemin'] or f['ancien']
        if not chemin or not chemin.endswith(SUFFIXES_DE_TABLES):
            continue
        retirees = Counter(k for k in map(_cle_de_ligne, f['retirees']) if k is not None)
        ajoutees = Counter(k for k in map(_cle_de_ligne, f['lignes']) if k is not None)
        en_moins = sum((retirees - ajoutees).values())
        if en_moins:
            motifs.append(f"ligne retirée d'une table, à relire : {nommer(chemin)} ({pluriel(en_moins)})")
        en_plus = sum((ajoutees - retirees).values())
        if en_plus and est_liste_de_base(chemin):
            motifs.append(f'société ajoutée à la base, à relire : {nommer(chemin)} ({pluriel(en_plus)}) ; ajouter des '
                          f"sociétés n'est pas le travail de cet ouvrier")
    return motifs


def modules_du_depot(fichiers_de_main: list[str]) -> set[str]:
    """Modules du dépôt qu'un test peut importer : les .py de main sous edgar/, esef/, monde/, outils/, et
    comptes_communs. Un nom de module de Python (json, urllib...) n'en fait jamais partie : sinon un fichier de ce nom,
    entré une semaine, ouvrirait la semaine suivante l'importation du vrai module."""
    noms = {'comptes_communs'} | {f.rsplit('/', 1)[-1][:-3] for f in fichiers_de_main
                                  if f.startswith(DOSSIERS_DE_MODULES) and f.endswith('.py')}
    return {n for n in noms if n.isidentifier() and n not in sys.stdlib_module_names}


def _importation_permise_aux_tests(ligne: str, permis: set[str]) -> bool:
    """Vrai si la ligne se lit seule et n'importe que des modules permis, sans « as » ni « from » pour os, sys, pytest."""
    try:
        noeuds = [n for n in ast.walk(ast.parse(ligne.strip())) if isinstance(n, (ast.Import, ast.ImportFrom))]
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return False
    for n in noeuds:
        if isinstance(n, ast.ImportFrom):
            if n.level or not n.module or n.module.split('.')[0] in MODULES_SANS_ALIAS:
                return False
            modules = [n.module]
        else:
            if any(a.asname and a.name.split('.')[0] in MODULES_SANS_ALIAS for a in n.names):
                return False
            modules = [a.name for a in n.names]
        if any(m.split('.')[0] not in permis for m in modules):
            return False
    return bool(noeuds)


def regles_de_code(chemins: list[str], diff: str, nommer=_nettoyer, modules: set[str] = frozenset()) -> list[str]:
    """Motifs « changement de code à relire » : jamais la ligne en cause, seulement le fichier et la règle."""
    motifs, total = [], 0
    debut = 'changement de code à relire : '
    permis_aux_tests = set(MODULES_DES_TESTS) | set(modules)
    for c in chemins:
        if c.endswith(SUFFIXES_COMPILES):
            motifs.append(f'{debut}{nommer(c)} (fichier compilé)')
        elif c.endswith('.py') and not c.startswith('tests/'):
            # code des robots : toujours relu, quelles que soient ses lignes (ajoutées, retirées ou aucune)
            motifs.append(f'{debut}{nommer(c)}')
    for f in ajouts_par_fichier(diff):
        nom = nommer(f['chemin'])
        if f['lien']:
            motifs.append(f'{debut}{nom} (lien symbolique ou sous-module)')
            continue
        if not (f['chemin'].endswith('.py') and f['chemin'].startswith('tests/')):
            continue
        total += len(f['lignes'])
        regles = []
        for l in f['lignes']:
            trouvees = []
            if IMPORTATION.search(l) and not _importation_permise_aux_tests(l, permis_aux_tests):
                trouvees.append('une importation hors de la liste permise aux tests')
            if ADRESSE_WEB.search(l):
                trouvees.append('une adresse web')
            # un test peut lire son extrait avec open( seul, jamais urlopen(, os.open( ni x.open(
            open_seul = l.count('open(') == len(OPEN_SEUL.findall(l))
            trouvees += [f'« {m} »' for m in MOTS_DE_CODE_A_RELIRE if m in l and not (m == 'open(' and open_seul)]
            trouvees += [f'« {m} »' for m, forme in FORMES_DE_CODE_A_RELIRE.items() if forme.search(l)]
            regles += [r for r in trouvees if r not in regles]
        motifs += [f'{debut}{nom} ajoute {r}' for r in regles]
    if total > LIGNES_DE_CODE_MAX:
        motifs.append(f'{debut}{total} lignes de code ajoutées ({LIGNES_DE_CODE_MAX} au plus)')
    return motifs


def analyser(chemins: list[str], diff: str = '', secrets: list[str] | None = None,
             modules_du_depot: set[str] = frozenset()) -> dict:
    refus = []
    for n, c in enumerate(chemins, 1):
        if _motifs_dans([c], secrets, 'un nom de fichier'):
            refus.append(f'nom de fichier n°{n} contenant un secret (masqué)')
        elif not chemin_permis(c):
            refus.append(f'chemin non permis : {_nettoyer(c)}')
    refus += secrets_dans_le_diff(diff, secrets or [])
    nommer = lambda c: 'un fichier au nom masqué' if _motifs_dans([c], secrets, '') else _nettoyer(c)
    refus += regles_de_code(chemins, diff, nommer, modules_du_depot)
    refus += regles_de_tables(diff, nommer)
    return {
        'rien': not chemins,
        'accepte': bool(chemins) and not refus,
        'refus': refus,
        'robots': robots_a_relancer(chemins),
    }


# un .gitattributes (écrit par l'ouvrier) peut nommer un pilote de diff : le garde n'en lance aucun
SANS_PILOTES = ('--no-ext-diff', '--no-textconv')


def _git(*args: str) -> str:
    return subprocess.run(['git', *args], check=True, capture_output=True, text=True, encoding='utf-8',
                          errors='replace').stdout


def lieux_des_secrets(chemins: list[str], diff: str, compte_rendu: str | None, secrets: list[str]) -> list[str]:
    """Où un secret apparaît, sans jamais le dire : « le changement » (lignes ajoutées, noms de fichiers) et
    « le compte rendu »."""
    ajouts = lambda lignes: '\n'.join('+' + l for l in lignes)
    lieux = []
    if secrets_dans_le_diff(diff, secrets) or secrets_dans_le_diff(ajouts(chemins), secrets):
        lieux.append('le changement')
    if compte_rendu is not None and secrets_dans_le_diff(ajouts(compte_rendu.splitlines()), secrets):
        lieux.append('le compte rendu')
    return lieux


def _main_secrets(base: str, compte_rendu: str) -> int:
    secrets = [os.environ.get('EDGAR_UA', '')]
    try:
        noms = _git('diff', *SANS_PILOTES, '--cached', '--name-only', '--no-renames', '-z', base)
        chemins = [c for c in noms.split('\0') if c]
        diff = _git('diff', *SANS_PILOTES, '--cached', '--no-renames', '--text', base)
    except (subprocess.CalledProcessError, OSError):
        print('lecture git impossible : rien ne doit être déposé', file=sys.stderr)
        return 2
    texte = None
    if os.path.isfile(compte_rendu):
        with open(compte_rendu, encoding='utf-8', errors='replace') as f:
            texte = f.read()
    for lieu in lieux_des_secrets(chemins, diff, texte, secrets):
        print(lieu)
    return 0


def main(args=()) -> int:
    args = list(args)
    if args[:1] == ['--secrets'] and len(args) == 3:
        return _main_secrets(args[1], args[2])
    secrets = [os.environ.get('EDGAR_UA', '')]
    try:
        noms = _git('diff', *SANS_PILOTES, '--cached', '--name-only', '--no-renames', '-z')
        chemins = [c for c in noms.split('\0') if c]
        diff = _git('diff', *SANS_PILOTES, '--cached', '--no-renames', '--text')
        # les modules du dépôt tels qu'ils sont sur main (HEAD), jamais ceux que le changement ajoute
        de_main = _git('ls-tree', '-r', '--name-only', '-z', 'HEAD', '--', *DOSSIERS_DE_MODULES).split('\0')
        r = analyser(chemins, diff, secrets, modules_du_depot(de_main))
    except (subprocess.CalledProcessError, OSError):
        r = {'rien': False, 'accepte': False, 'refus': ['lecture git impossible : changement refusé par prudence'],
             'robots': []}
    oui = lambda b: 'oui' if b else 'non'
    sortie = os.environ.get('GITHUB_OUTPUT')
    if sortie:
        with open(sortie, 'a', encoding='utf-8') as f:
            f.write(f"rien={oui(r['rien'])}\naccepte={oui(r['accepte'])}\nrobots={' '.join(r['robots'])}\n")
    os.makedirs('.ouvrier', exist_ok=True)
    with open('.ouvrier/refus.md', 'w', encoding='utf-8') as f:
        f.write(''.join(f'- {m}\n' for m in r['refus']))
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
