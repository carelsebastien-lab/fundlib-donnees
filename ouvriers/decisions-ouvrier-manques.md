# Ouvrier « manques » : décisions prises pendant la construction

Ce fichier garde les choix faits par Claude, au nom de Sébastien, pendant la construction de l'ouvrier du lundi
(`.github/workflows/ouvrier-manques.yml`, consigne `ouvriers/manques.md`, garde `outils/garde_ouvrier.py`).
Chaque ligne dit ce qui a été décidé et ce que cela coûte si c'était le mauvais choix. Rien ici n'est secret.

## Décisions

- **P1** : la garde calcule la liste des robots à relancer même quand elle refuse un changement (pour le dire dans le
  ticket).
- **A1** : les tests se lancent depuis la racine du dépôt.
- **A2** : trois tâches séparées.
  - `travail` : lecture seule, Claude y travaille.
  - `controle` : lecture seule, la garde et les tests.
  - `publication` : la seule à écrire, sans jamais lancer le code de l'ouvrier.
- **A3** : les tests tournent sans aucun secret et sans cache.
- **A4** : Claude travaille en mode « accepter les modifications », avec une liste d'outils fermée.
- **A5 à A7** : dans `tests/`, une liste de mots et une liste fermée d'imports.
- **A8** : `compile(` n'est cherché que nu, et seulement dans `tests/`.
- **A9** : risque restant accepté. Une aide de téléchargement peut être appelée par un test.
- **A10** : un fichier `.py` hors de `tests/` n'entre jamais seul. Il part sur une branche avec un ticket « changement de
  code à relire ».
- **A11** : entrer seul dans `main` exige que l'étape Claude ait réussi et que le compte rendu existe. Sinon, la
  correction attend avec sa raison. Coût si faux : une correction juste attend une relecture de plus.
- **A12** : les tests ne tournent que si la garde a accepté le changement. Ils tournent dans un conteneur sans réseau,
  avec le dépôt en lecture seule et sans sudo, pour qu'aucun code de l'ouvrier ne puisse toucher au cache des chiffres
  européens. Coût si faux : une tâche un peu plus longue.
- **A13** : l'adresse e-mail contenue dans `EDGAR_UA` est un secret à elle seule, même suivie d'une ponctuation. Elle ne
  peut finir ni dans le dépôt, ni dans une branche, un ticket ou un commit. Coût si faux : un faux refus rarissime.
- **A14** : le bac à sable de Claude Code est installé et vérifié avant chaque passage. Bubblewrap et socat sont
  installés, puis une sonde arrête tout si le bac à sable ne démarre pas.
  - Réseau limité à quatre sources : data.sec.gov, www.sec.gov, filings.xbrl.org et query.wikidata.org.
  - Commandes hors bac à sable interdites.
  - Le nettoyage des secrets de l'environnement (`CLAUDE_CODE_SUBPROCESS_ENV_SCRUB`) reste en place, et ne doit jamais
    être retiré.
- **A15** : les commandes git lancées hors du bac à sable après Claude n'exécutent ni crochet ni fsmonitor, et refusent
  `file://`.
- **A16** : la configuration git est sauvée avant Claude et remise octet pour octet après lui, même en cas d'échec. Les
  filtres et les pilotes de diff de `.gitattributes` sont neutralisés.
- **A17** : écart assumé à la règle « une seule vague de corrections ». Claude pouvait remplacer le programme de contrôle
  par un « git replace ».
  - Le contrôle est copié à l'abri avant Claude.
  - Git ignore les remplacements.
  - Le dossier `.git` est interdit en écriture, au bac à sable comme aux outils de fichiers.
- **A18** : les outils de fichiers de Claude ne peuvent pas écrire hors du dépôt. Les copies mises à l'abri sont vérifiées
  par empreinte (sha256) avant usage, et le moindre écart arrête tout. Le contrôle tourne avec le Python du système, qui
  appartient à root.
- **A19** : les deux étapes qui suivent Claude n'utilisent que les programmes du système (`PATH=/usr/bin:/bin`, bash sans
  fichiers de démarrage). Un compte rendu qui est un lien est refusé. Les outils de lecture de Claude ne lisent rien hors
  du dépôt : la clé `blockFileToolReadsOutsideWorkingDirectories` a été choisie parce que l'autre clé bloquerait aussi
  `python3 -c`.

- **A20** (après les deux premiers passages réels du 15/12) : au démarrage, le bac à sable de Claude Code crée des
  bouchons vides :
  - dans `.git` : un `commondir` d'un octet et des dossiers vides ;
  - à la racine : `.env*`, `package.json`, fichiers de verrouillage…

  Les entrées présentes avant le passage sont notées avec leur empreinte. Après le passage, seuls les nouveaux bouchons
  sont retirés : vides, ou d'un octet au plus dans `.git`. Toute autre nouveauté dans `.git` arrête le passage. Coût si
  faux : un faux arrêt de plus, du côté sûr.
- **Pause** (15/12) : le compte API n'a plus de crédit (« Credit balance is too low »). Le workflow est désactivé sur
  GitHub jusqu'au choix de Sébastien : crédit API plafonné, ou jeton de son forfait Max (`claude setup-token`, secret
  `CLAUDE_CODE_OAUTH_TOKEN`, entrée `claude_code_oauth_token`). Pour le relancer : `gh workflow enable
  ouvrier-manques.yml`.

## Petits points laissés pour plus tard

- Intégrité des fichiers de verdict entre tâches.
- `outils/` importable par les tests.
- Formulation « sans rien exécuter » du LISEZMOI.
- Motif `from.x` de la garde.
- Recherche des tickets limitée aux 100 premiers.
- `EDGAR_UA` absent sans message.
- Faux refus possible sur un secret court écrit sur plusieurs lignes.
- `tests/.gitkeep` refusé.
- Fichier créé par une correction annulée.
- La règle des tables refuse aussi un extrait de test raccourci (`tests/donnees/`). Elle échoue du côté sûr.
- Si l'image de test ne se construit pas, le ticket dit « tests en échec ».
- `python:3.12-slim` et pytest ne sont pas épinglés à une version.
- Les étapes JavaScript qui suivent Claude, et le code de l'action qui trouve git par le PATH, ne sont protégés que par
  les deux barrières d'écriture.
- `BASH_ENV` et `LD_PRELOAD` à vider dans « Remettre » et « Préparer ».
- La clé `blockFileToolReadsOutsideWorkingDirectories` n'est pas documentée : à surveiller si Claude Code change.
- Dans le relevé des entrées, le séparateur tabulation laisse `read` retirer une tabulation en bord de nom. C'est sans
  effet, car `.git` est fermé à l'écriture. Le séparateur `/` le fermerait.
- Aucun passage complet n'a encore été vu : une entrée inattendue dans `.git` arrêterait le passage, du côté sûr, et
  serait nommée dans l'erreur.

## Premier passage à la main

La liste à vérifier au premier « Run workflow » est dans le LISEZMOI, section ouvrier manques.
