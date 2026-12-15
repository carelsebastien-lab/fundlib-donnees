"""Garde de l'ouvrier « manques » : dit si le changement préparé par Claude peut entrer seul sur main.

Lit l'index Git (l'appelant a fait `git add -A`), écrit `rien`, `accepte` et `robots` dans $GITHUB_OUTPUT
et les motifs de refus dans .ouvrier/refus.md. Rend toujours le code 0 : c'est le workflow qui décide.

Le code ajouté tournera ensuite dans les robots, qui ont un jeton d'écriture et le secret EDGAR_UA : un changement de
code (.py, tests compris) n'entre seul que s'il est petit et n'ajoute ni importation, ni adresse web, ni appel au
système ou aux fichiers. Sinon il attend une relecture. Les tables, les extraits de test et le journal ne sont pas
concernés. Un test (sous tests/) peut en plus importer une liste fermée de modules et lire son extrait avec open(.
"""
import ast
import os
import re
import subprocess
import sys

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

LIGNES_DE_CODE_MAX = 80
IMPORTATION = re.compile(r'(?:^|[;:])\s*(?:import\s|from\s+\S+\s+import\b)')
ADRESSE_WEB = re.compile(r'https?://', re.IGNORECASE)
MOTS_DE_CODE_A_RELIRE = ('subprocess', 'os.system', 'environ', 'getenv', 'eval(', 'exec(', '__import__', 'socket',
                         'base64', 'pickle', 'marshal', 'ctypes', 'open(', '.git',
                         'getattr(', '__builtins__', '__subclasses__', '__globals__', 'globals(', 'compile(',
                         'importlib', 'breakpoint(',
                         # ce que os, sys et pytest (permis dans les tests) ouvriraient sans importation de plus
                         'importorskip', 'pytest.main', 'sys.modules', 'popen', 'os.exec', 'spawn', 'fork(')
# dans tests/ : modules qu'un test peut importer, en plus des modules du dépôt ; os, sys et pytest seulement par
# « import os » (sans « as » ni « from ») pour que « os.system » et les autres mots restent visibles
MODULES_DES_TESTS = ('json', 'pathlib', 'sys', 'os', 'pytest')
MODULES_SANS_ALIAS = ('sys', 'os', 'pytest')
DOSSIERS_DE_MODULES = ('edgar/', 'esef/', 'monde/', 'outils/')
OPEN_SEUL = re.compile(r'(?<![\w.])open\(')
# fichiers que Python charge sans source lisible : ils passeraient à côté des règles ci-dessus
SUFFIXES_COMPILES = ('.pyc', '.pyo', '.pyd', '.so', '.pth')
MODES_LIEN = ('120000', '160000')  # lien symbolique, sous-module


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
    """(numéro du secret, morceau) : chaque ligne non vide du secret, nettoyée des blancs."""
    morceaux = []
    for i, s in enumerate(secrets or [], 1):
        for ligne in (s or '').splitlines():
            ligne = ligne.strip()
            if ligne:
                morceaux.append((i, ligne))
    return morceaux


def _motifs_dans(textes: list[str], secrets: list[str] | None, lieu: str) -> list[str]:
    motifs = []
    if any(MOTIF_CLE_ANTHROPIC in t for t in textes):
        motifs.append(f'clé Anthropic (« {MOTIF_CLE_ANTHROPIC} ») dans {lieu}')
    vus = set()
    for i, morceau in _valeurs_secretes(secrets):
        if i not in vus and any(morceau in t for t in textes):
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
    return c[2:] if c.startswith('b/') else c


def ajouts_par_fichier(diff: str) -> list[dict]:
    """Pour chaque fichier créé ou modifié du diff : son chemin, ses lignes ajoutées, et s'il est un lien."""
    fichiers, courant, entete = [], None, False
    for l in diff.split('\n'):
        if l.startswith('diff --git '):
            courant, entete = {'chemin': None, 'lignes': [], 'lien': False}, True
            fichiers.append(courant)
        elif courant is None:
            continue
        elif l.startswith('@@'):
            entete = False
        elif entete:
            if l.startswith('+++ ') and l != '+++ /dev/null':
                courant['chemin'] = _chemin_d_entete(l)
            elif l.split(' ')[:2] in (['new', 'mode'], ['new', 'file']) and l.split(' ')[-1] in MODES_LIEN:
                courant['lien'] = True
        elif l.startswith('+'):
            courant['lignes'].append(l[1:])
    return [f for f in fichiers if f['chemin'] is not None]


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
    for f in ajouts_par_fichier(diff):
        nom = nommer(f['chemin'])
        if f['lien']:
            motifs.append(f'{debut}{nom} (lien symbolique ou sous-module)')
            continue
        if not f['chemin'].endswith('.py'):
            continue
        total += len(f['lignes'])
        test = f['chemin'].startswith('tests/')
        regles = []
        for l in f['lignes']:
            trouvees = []
            if IMPORTATION.search(l):
                if not test:
                    trouvees.append('une importation')
                elif not _importation_permise_aux_tests(l, permis_aux_tests):
                    trouvees.append('une importation hors de la liste permise aux tests')
            if ADRESSE_WEB.search(l):
                trouvees.append('une adresse web')
            # un test peut lire son extrait avec open( seul, jamais urlopen(, os.open( ni x.open(
            open_seul = test and l.count('open(') == len(OPEN_SEUL.findall(l))
            trouvees += [f'« {m} »' for m in MOTS_DE_CODE_A_RELIRE if m in l and not (m == 'open(' and open_seul)]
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
    return {
        'rien': not chemins,
        'accepte': bool(chemins) and not refus,
        'refus': refus,
        'robots': robots_a_relancer(chemins),
    }


def _git(*args: str) -> str:
    return subprocess.run(['git', *args], check=True, capture_output=True, text=True, encoding='utf-8',
                          errors='replace').stdout


def main() -> int:
    secrets = [os.environ.get('EDGAR_UA', '')]
    try:
        chemins = [c for c in _git('diff', '--cached', '--name-only', '--no-renames', '-z').split('\0') if c]
        diff = _git('diff', '--cached', '--no-renames', '--text')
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
    raise SystemExit(main())
