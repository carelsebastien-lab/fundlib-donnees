# Ouvrier « manques » : un Claude planifié sur GitHub qui comble les données manquantes

Conception courte, approuvée par Sébastien le 12/12/2026 à 10 h 26 (« Ça me va »).

## Intention
Sébastien veut que des Claude tournent seuls, « comme des ouvriers », et que leur travail entre dans l'appli Fundlib sans
attendre une séance. Jusqu'ici les agents écrivaient dans une feuille Google que personne ne relisait. Ce dépôt est lu
directement par l'appli (`comptes-*.json`, `manques-*.json`…) : un ouvrier qui le corrige nourrit l'appli tout seul.

## Buts
- Chaque semaine, après le contrôle du lundi, réduire les manques (`manques-us.json`, `manques-europe.json`) en corrigeant
  la **cause** : règle de lecture des comptes (`edgar/`, `esef/`, `comptes_communs.py`) ou table de liens
  (`esef/societes-europe.csv`, `edgar/codes-google-corriges.tsv`).
- La correction entre seule quand ses garde-fous passent ; sinon elle attend, avec son compte rendu.
- Les fichiers publiés se reconstruisent ensuite, sans attendre le passage trimestriel.

## Non-buts
- Ajouter des sociétés à la base : c'est le second ouvrier, plus tard. Il faudra d'abord que l'appli lise une liste
  de sociétés ajoutées dans ce dépôt, et que leurs cours arrivent sans ligne à saisir.
- Les méthodes de tri Buffett et Munger : elles viendront après l'architecture B de l'appli.
- Toucher la feuille Google, l'appli, ou toute donnée personnelle.

## Anti-buts (échec même si « ça marche »)
- Un chiffre deviné ou recopié d'ailleurs pour remplir un trou. La règle du dépôt tient : un chiffre absent n'est jamais
  deviné.
- Une correction qui fait baisser les fichiers publiés : moins de sociétés, ou plus de manques.
- Un ouvrier qui modifie ses propres règles, les workflows ou les secrets.

## Contraintes
- Le dépôt est public : aucune donnée personnelle, aucun montant privé. Les secrets restent dans les secrets GitHub.
- Paiement : la clé `ANTHROPIC_API_KEY` déjà rangée dans le dépôt, payée à l'usage (choix de Sébastien). Le forfait
  Max (`CLAUDE_CODE_OAUTH_TOKEN`) reste possible plus tard : c'est un seul secret à changer.
- Règles d'écriture du dépôt : pas de chiffre sans source, un cas de test par correspondance ajoutée (voir l'en-tête de
  `tests/test_comptes_europe.py`).
- GitHub ne relance pas les workflows sur un push fait avec le jeton du workflow. Seuls `workflow_dispatch` et
  `repository_dispatch` passent : la reconstruction doit donc être lancée explicitement.

## Approches considérées
1. **Retenue : `anthropics/claude-code-action@v1` planifié dans ce dépôt.** Claude travaille dans une copie du dépôt
   avec les tests à côté, et sa correction passe par une proposition (PR) contrôlée avant d'entrer. Limite : pas de
   feuille Google ni d'agenda, ce dont cet ouvrier n'a pas besoin.
2. Tâche planifiée Claude (côté claude.ai) qui pousse dans le dépôt : elle tourne hors du dépôt, sans les tests sous la
   main. Les tâches de ce genre n'ont pas tourné le 08/12, et c'est la façon de faire qu'on quitte.
3. Script Python seul, sans IA : il ne sait pas trouver une cause nouvelle (balise XBRL inconnue, nom de société
   différent). C'est justement le travail de jugement qu'on veut confier.

## Le dessin
- **Déclenchement :** chaque lundi, après `controle-donnees.yml` (6 h 47 UTC), plus un lancement à la main.
- **Lecture d'abord :**
  - le ticket ouvert « Contrôle des données : à regarder » s'il existe ;
  - les deux fichiers `manques-*.json` ;
  - le journal des passages précédents.
  Si le contrôle signale une baisse causée par la correction de la semaine passée, l'ouvrier commence par l'annuler.
- **Une cause par passage :** la plus grosse, c'est-à-dire celle qui touche le plus de sociétés et n'a pas déjà été
  tentée sans succès selon le journal. Il corrige la cause, ajoute le cas de test, et lance `python3 -m pytest tests/`.
- **Fichiers permis :** `edgar/`, `esef/`, `monde/`, `comptes_communs.py`, `tests/` et un journal des passages. Jamais
  `.github/`, ni les `*.json` publiés (les robots les fabriquent), ni la consigne de l'ouvrier.
- **Compte rendu :** court. Il donne la cause, le nombre de sociétés concernées, ce qui a été vérifié et ce qui reste.
  Il est ajouté au journal.
- **Entrée automatique :** si les tests passent et que le changement ne touche que des fichiers permis, il entre
  directement sur `main`, comme pour les robots actuels. Ensuite le robot de reconstruction concerné est lancé
  (`gh workflow run comptes-us.yml` ou `comptes-europe.yml`).
- **Sinon :** le changement attend sur une branche `ouvrier/manques-AAAA-MM-JJ`, et un ticket « Ouvrier manques :
  correction en attente » porte le compte rendu et le motif du refus.
- *Choix de Claude à la rédaction du plan, à la place d'une PR.* Ouvrir une PR depuis un workflow exige un réglage du
  dépôt (« Allow GitHub Actions to create and approve pull requests »). Branche et ticket ne demandent ni ce réglage ni
  l'appli GitHub de Claude.
- **Aucune action de Sébastien :** pas d'appli GitHub de Claude à installer (le jeton du workflow suffit), pas de réglage
  à changer. Premier passage : lundi 14/12 au matin, ou à la main depuis l'onglet Actions de GitHub (« Run workflow »).
- **Garde-fous de coût :** nombre de tours limité, durée limitée, un seul passage à la fois.
- **Ce que voit Sébastien :** les PR et le ticket de contrôle sur GitHub (avec les courriels de GitHub). Claude les lit en
  séance. Le briefing du mardi pourra les citer plus tard.

## Laissé au constructeur
Modèle et nombre de tours, nom des branches, forme exacte du journal, texte de la consigne, manière de vérifier que la PR
ne touche que des fichiers permis, heure exacte du lundi, et choix du robot à relancer selon les fichiers changés.
