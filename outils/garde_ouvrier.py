"""Garde de l'ouvrier « manques » : dit si le changement préparé par Claude peut entrer seul sur main.

Lit l'index Git (l'appelant a fait `git add -A`), écrit `rien`, `accepte` et `robots` dans $GITHUB_OUTPUT
et les motifs de refus dans .ouvrier/refus.md. Rend toujours le code 0 : c'est le workflow qui décide.
"""
import os
import subprocess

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


def analyser(chemins: list[str], diff: str = '', secrets: list[str] | None = None) -> dict:
    refus = []
    for n, c in enumerate(chemins, 1):
        if _motifs_dans([c], secrets, 'un nom de fichier'):
            refus.append(f'nom de fichier n°{n} contenant un secret (masqué)')
        elif not chemin_permis(c):
            refus.append(f'chemin non permis : {_nettoyer(c)}')
    refus += secrets_dans_le_diff(diff, secrets or [])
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
        r = analyser(chemins, diff, secrets)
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
