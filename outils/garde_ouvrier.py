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
    if not chemin or chemin.startswith('/') or '..' in chemin.split('/'):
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


def secrets_dans_le_diff(diff: str, secrets: list[str]) -> list[str]:
    """Rend des motifs de refus, jamais la valeur d'un secret. Seules les lignes ajoutées comptent."""
    ajoutees = [l[1:] for l in diff.splitlines() if l.startswith('+') and not l.startswith('+++')]
    motifs = []
    if any(MOTIF_CLE_ANTHROPIC in l for l in ajoutees):
        motifs.append(f'clé Anthropic (« {MOTIF_CLE_ANTHROPIC} ») dans une ligne ajoutée')
    for i, s in enumerate(secrets or [], 1):
        if s and s.strip() and any(s in l for l in ajoutees):
            motifs.append(f'valeur du secret n°{i} recopiée dans une ligne ajoutée')
    return motifs


def analyser(chemins: list[str], diff: str = '', secrets: list[str] | None = None) -> dict:
    refus = [f'chemin non permis : {c}' for c in chemins if not chemin_permis(c)]
    refus += secrets_dans_le_diff(diff, secrets or [])
    return {
        'rien': not chemins,
        'accepte': bool(chemins) and not refus,
        'refus': refus,
        'robots': robots_a_relancer(chemins),
    }


def _git(*args: str) -> str:
    return subprocess.run(['git', *args], check=True, capture_output=True, text=True).stdout


def main() -> int:
    chemins = [l for l in _git('diff', '--cached', '--name-only', '--no-renames').splitlines() if l]
    diff = _git('diff', '--cached', '--no-renames')
    r = analyser(chemins, diff, [os.environ.get('EDGAR_UA', '')])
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
