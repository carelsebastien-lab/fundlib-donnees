# fundlib-donnees

Chiffres publics de sociétés cotées, préparés pour l'application Fundlib.

- `comptes-us.json` : sociétés cotées au NYSE et au Nasdaq, six derniers exercices annuels.
  Colonnes : fin d'exercice, ROIC, ROE, marge nette, marge brute, marge EBITDA,
  marge de flux de trésorerie libre, croissance du chiffre d'affaires, dette ÷ capitaux propres
  (loyers compris), liquidité courante, dilution, distribution.
- Source : SEC EDGAR, comptes annuels publics (10-K), données XBRL « frames ».
- `societes-us.json` : la liste de ces sociétés pour agrandir la base de l'appli (nom, bourse, code de cours, secteur
  d'après le code d'activité SIC déclaré à EDGAR).
- `fiches-us.json` : fiche d'identité de chaque société (présentation en français, création, siège, salariés, secteur, site).
  Sources : Wikidata (données libres, CC0) et, à défaut, le siège déclaré à EDGAR.
- Mise à jour : chaque trimestre, par `edgar/construire_comptes_us.py`.
- Le bilan est lu à la date de clôture de l'exercice. Quand cette date ne porte aucun total du bilan (exercices de 52 ou
  53 semaines, balisés parfois à un jour voisin), les postes d'**une** date voisine (10 jours au plus) sont repris
  seulement si les deux dates ont deux postes communs non nuls de même valeur, pris dans deux groupes différents (la
  dette, les loyers, la trésorerie…) et de valeurs différentes, ou un seul qui n'est pas un compte rond
  (multiple d'un million) et pèse au moins 1 % de l'actif courant : la preuve que c'est le même bilan (12/12/2026).
  Chaque bilan ainsi réuni est écrit dans le journal du robot (« bilan réuni »).
- Pas de ROIC quand les capitaux propres ne sont pas lus (aux États-Unis comme en Europe) : ils comptaient pour zéro
  avant le 12/12/2026.
- Sociétés étrangères cotées à New York (11/12/2026) : celles qui déposent un rapport 20-F ou 40-F (ASML, TSMC, Novo
  Nordisk, SAP, Toyota…) sont ajoutées par `edgar/construire_comptes_etrangers.py`, dans leur devise (`devise`,
  `normes`, `etranger`) ; leur nombre d'actions (`actions_m`) est laissé vide, car une action cotée à New York représente
  souvent plusieurs actions d'origine.

- `comptes-europe.json` : sociétés européennes de la base de l'appli (`esef/societes-europe.csv`), derniers
  exercices annuels publiés au format ESEF (IFRS), recueillis par filings.xbrl.org (XBRL International) ; mêmes
  colonnes. Pays présents : France, Pays-Bas, Belgique, Italie, Espagne, Portugal, pays nordiques, Autriche,
  Pologne, Royaume-Uni ; Allemagne, Irlande et Suisse n'y publient pas.
- Une société de la base est reliée à ses rapports par son identifiant LEI : son symbole boursier sur une bourse de son
  pays (Wikidata), sinon son nom officiel (une seule correspondance), sinon (12/12/2026) son symbole sur la bourse de son
  suffixe (Grafton, irlandaise, cotée à Londres) ou, sur les bourses nordiques, son symbole sans la lettre de catégorie
  d'actions (ATCO-A : ATCO), à condition qu'un seul LEI corresponde, que la société dépose ses rapports dans le pays de
  cette bourse et que son dernier exercice publié soit clos depuis moins de 30 mois. Jamais sur un nom seulement
  ressemblant.
- Total des dettes (`dettes_m`) : le total balisé ; sinon total de l'actif moins les capitaux propres ; sinon
  (12/12/2026) dettes courantes + dettes non courantes, comme dans les bilans britanniques présentés en « actif net ».
  Ce sont toujours des totaux publiés dans le bilan.
- Ces règles de lecture IFRS servent aussi aux sociétés étrangères de `comptes-us.json` qui publient en IFRS
  (`edgar/construire_comptes_etrangers.py` reprend le lecteur européen).
- Publication (12/12/2026) : les rapports lus sont gardés en entier dans le cache du robot (faits numériques sans
  dimension, « esefb- ») ; une nouvelle règle de lecture ne demande donc pas de tout relire. Une société dont un rapport
  n'a pas pu être lu garde ses comptes déjà publiés, marqués `non_relu` (raison `rapport_non_lu` dans
  `manques-europe.json` ; une réponse vide ou illisible n'est pas gardée en cache et compte aussi comme non lue) ; une
  société dont le dernier rapport, lu, ne donne aucune ligne (ni chiffre d'affaires ni bénéfice) les garde aussi, marqués
  `sans_ligne` (raison `rapport_sans_ligne`). Le contrôle du lundi demande une relance du robot pour `non_relu`, et
  signale `sans_ligne` comme un problème de rapport ou de règle de lecture. Une entrée gardée est remise dans l'ordre des
  colonnes actuelles, par nom ; une colonne ajoutée depuis y reste vide. Jamais un exercice plus ancien présenté comme le
  dernier.
- Fin d'exercice (12/12/2026) : prise dans les faits du rapport (la dernière fin des périodes d'un an) quand aucune
  période du rapport ne finit à la date que lui donne la liste de filings.xbrl.org, par exemple le jour de sa
  publication (Unilever). Un rapport ainsi daté ne remplace jamais le rapport annuel du même exercice. Un rapport
  intermédiaire (semestre, trimestre, exercice de transition : des périodes finissent à sa date, aucune d'un an) ne
  donne pas de ligne et n'est pas signalé. Si `comptes-europe.json` ou `societes-europe.json` perdait plus de 2 % de ses sociétés, rien
  n'est publié (les trois fichiers restent) et le robot échoue.
- Colonne `net_m` (11/12/2026, dans les deux fichiers) : le résultat net part du groupe, en millions de la devise des
  comptes ; avec `cp_m` et `actions_m`, l'appli trace le PER et le cours sur valeur comptable dans le temps.

- `taux-directeurs.json` : taux de la facilité de dépôt de la BCE et objectif de la Fed (haut de la fourchette),
  depuis 1999, seulement les changements. Chaque lundi, par `taux/construire_taux_directeurs.py`.

- `calendrier-us.json` : pour chaque société de `comptes-us.json`, la date de la dernière publication de résultats
  et la prochaine date probable (`prochain`), d'après la liste des dépôts EDGAR : communiqués 8-K rubrique 2.02
  (`base` = `communique`), à défaut 10-Q et 10-K (`trimestriel`), ou 20-F et 40-F (`annuel`). La prochaine date
  est une estimation (la même publication un an plus tôt, 52 semaines plus tard). Chaque dimanche, par
  `edgar/construire_calendrier_us.py`.

- `portefeuille-fundlib.json` : le Portefeuille Fundlib (méthode : `indice/METHODE.md`), ses révisions et, dans `niveaux`,
  son niveau jour par jour depuis le lancement. Chaque soir de semaine, par `indice/niveau_quotidien.py` (workflow
  `indice-quotidien.yml`), avec les cours d'une feuille dont l'adresse est dans le secret `FEUILLE_COURS_URL` du dépôt : sans
  ce secret, le robot le dit et s'arrête. La feuille donne un tableau CSV aux colonnes `symbole`, `per`, `cap_md_eur`,
  `cours_eur` (le cours en euros) et `date_cours` (la date de sa séance) ; `per` et `cap_md_eur` peuvent rester vides.
  Un jour manqué se remplit à la main : `python3 indice/niveau_quotidien.py clotures.csv --jour AAAA-MM-JJ --source "…"`.
  Un jour de fermeture oublié s'ajoute à `indice/jours-fermes.json` (à relire chaque mois de décembre).

## codes-google-us.tsv

Sociétés américaines de `societes-us.json` absentes de la base de l'appli, avec leur code GOOGLEFINANCE
(symbole, code, devise ; sans en-tête). Les actions de préférence, bons de souscription, droits et unités
sont laissés de côté. Sert à remplir l'onglet `Appli_base` d'une feuille Google (fonction IMPORTDATA).

Ce sont des constats chiffrés tirés des comptes publiés, pas des conseils d'investissement.
Un chiffre absent ou hors des bornes habituelles est laissé vide plutôt que deviné.

## Tests des lecteurs

`python3 -m pytest tests indice` : les règles de lecture des comptes (EDGAR, ESEF) sur de petits extraits réels des sources
(`tests/donnees/`), dont des cas où le chiffre doit rester vide.

## Contrôle de la semaine

Chaque lundi, `outils/verifier_donnees.py` vérifie que les fichiers sont frais et assez remplis, et que le dernier passage
de chaque robot a réussi. S'il y a un point à regarder, un ticket « Contrôle des données : à regarder » s'ouvre (GitHub
prévient par courriel ou dans l'application) ; il se referme tout seul quand tout est revenu en ordre.

## Ouvrier manques

Chaque lundi à 7 h 31 (UTC), après le contrôle de la semaine, le workflow `ouvrier-manques.yml` confie à Claude une cause
de données manquantes (`manques-us.json`, `manques-europe.json`). Claude la corrige en suivant la consigne
`ouvriers/manques.md`, ajoute le cas de test et note son passage dans `ouvriers/journal-manques.md`. Il travaille sans
aucun droit d'écriture, et ses commandes tournent dans un bac à sable (bubblewrap) dont le réseau n'atteint que les
sources des robots : `data.sec.gov`, `www.sec.gov`, `filings.xbrl.org` et `query.wikidata.org`. Ensuite, le contrôle
juge le changement avec `outils/garde_ouvrier.py` sur une copie neuve ; seulement s'il l'accepte, les tests tournent
dans un conteneur sans réseau ni secret, la copie en lecture seule. La publication sur `main`, elle, n'exécute rien de
ce que Claude a écrit.

- Ce qui entre seul sur `main` : des fichiers de données d'`edgar/`, `esef/`, `monde/` (les tables `.csv`, `.tsv`…),
  des tests et leurs extraits (`tests/`), et le journal, sans secret recopié, et dont tous les tests passent. Le robot
  qui reconstruit les fichiers touchés est alors relancé : `comptes-us.yml`, `comptes-europe.yml` ou `fiches-monde.yml`.
- Il faut aussi que le passage de Claude soit allé au bout : son étape réussie et son compte rendu écrit. Un passage
  coupé (erreur, limite de tours ou de temps) ou sans compte rendu attend toujours une relecture.
- Une table qui perd une ligne (une société ou un lien en moins), ou une liste de base (`esef/societes-europe.csv`,
  `monde/societes-monde.csv`) qui gagne une société, attend une relecture. Une ligne corrigée (même symbole) et un lien
  ajouté à `edgar/codes-google-corriges.tsv` entrent seuls.
- Le code des robots (les `.py` d'`edgar/`, `esef/`, `monde/` et `comptes_communs.py`) n'entre jamais seul : il tourne
  ensuite avec un jeton qui peut écrire sur le dépôt, il attend donc toujours une relecture. Un test (`tests/*.py`)
  n'entre seul que s'il est petit (80 lignes ajoutées au plus), n'ajoute ni adresse web ni appel au système, et n'importe
  que `json`, `pathlib`, `sys`, `os`, `pytest` et les modules du dépôt ; il peut lire son extrait avec `open(`.
- Sinon, le changement attend sur une branche `ouvrier/manques-AAAA-MM-JJ`, et le ticket « Ouvrier manques : correction
  en attente » s'ouvre (ou reçoit un commentaire) avec le compte rendu de Claude, les motifs du refus et le lien pour
  comparer la branche avec `main`. Un changement refusé n'a pas fait tourner ses tests : à lancer à la relecture.
- Tant que la branche d'une correction en attente existe, l'ouvrier laisse sa cause de côté et le note dans son
  journal. Pour la refuser : supprimer la branche, la cause redevient permise au passage suivant. Pour l'accepter :
  la fusionner dans `main`, et relancer à la main le robot concerné s'il ne repart pas seul (onglet Actions).
- Si un secret apparaît dans le changement ou dans le compte rendu (la valeur de `EDGAR_UA`, ou son adresse seule),
  rien n'est déposé ni poussé : le ticket le dit, sans la valeur. Les fichiers de passage (artefacts) sont effacés à la
  fin de chaque passage.
- Le compte rendu de chaque passage est aussi dans le résumé du passage (onglet Actions). Le contrôle de la semaine suit
  ce workflow comme les robots : un passage en échec y apparaît.
- Pour le lancer à la main : onglet Actions, « Ouvrier manques (chaque lundi) », bouton « Run workflow ».
- Pour l'arrêter : même page, menu « … » puis « Disable workflow » (« Enable workflow » pour le reprendre).
- Garde-fous de coût : 60 tours et 90 minutes au plus, un seul passage à la fois ; payé avec la clé `ANTHROPIC_API_KEY`
  du dépôt.
- Le bac à sable ne se retire jamais. Si l'étape « Installer le bac à sable des commandes de Claude » échoue, il faut
  la réparer : retirer `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB` ou les réglages `sandbox` donnerait au code lancé par Claude la
  clé `ANTHROPIC_API_KEY` et tous les droits sur la machine.

### Premier passage : à lancer à la main juste après la fusion, en lisant le journal

Le workflow ne tourne que depuis `main` : son premier passage réel suit la fusion. Le lancer à la main (« Run
workflow ») plutôt que d'attendre le lundi, puis vérifier, dans le journal du passage (onglet Actions) :

1. **Bac à sable.** L'étape « Installer le bac à sable des commandes de Claude » est verte et finit par « Bac à sable
   prêt : bubblewrap … ». Dans « L'ouvrier travaille (Claude) », aucune ligne `bwrap:` et pas de « Refusing to start
   without a working sandbox ». Si l'une apparaît : réparer l'installation, jamais retirer le bac à sable.
2. **SEC atteint à travers le bac à sable.** Le compte rendu (résumé du passage, ou ticket) cite des sociétés relues
   dans la source. S'il conclut « rien trouvé » parce que la source est inaccessible (refus du proxy, `403`, erreur
   `urlopen`), `python3` n'atteint pas `data.sec.gov` : comparer l'hôte refusé à la liste `allowedDomains` du workflow,
   et vérifier que `EDGAR_UA` est bien rangé dans les secrets du dépôt.
3. **Points de montage du bac à sable ôtés.** Le bac à sable de Claude Code laisse des entrées vides : dans `.git`
   (`commondir` d'un octet, dossiers `worktrees`, `lfs`, `modules`…), et en haut de la copie (`.env…`,
   `package.json`, `.gitmodules`…). L'étape « Remettre la configuration git… » les ôte et les nomme sur la ligne
   « Points de montage vides du bac à sable ôtés : … » : la lire. Elle s'arrête si `.git` reçoit autre chose (dossier
   non vide, fichier de plus d'un octet, lien, type changé) et nomme l'entrée ; si c'est un nouveau point de montage
   du bac à sable, il faut l'ajouter à la règle, jamais retirer la vérification. Ensuite, la ligne « Fichiers changés :
   N » de « Préparer le dépôt du changement » donne un nombre plausible, et le commit ou la branche ne contient aucun
   de ces fichiers vides ni autre nom inattendu.
4. **Allé au bout.** Le compte rendu est écrit et l'étape de Claude est verte ; le nombre de tours utilisés reste sous
   60. Sa section « Vérifié » dit que `python3 -m pytest -q` passe : des tests qui n'échouent que chez Claude (écriture
   refusée dans un dossier temporaire, par exemple) viennent d'un réglage du bac à sable, à corriger sans le retirer.
5. **Tests isolés.** Dans le job « controle », l'étape « Préparer l'image des tests » est verte ; si le changement est
   accepté, « Lancer les tests » montre la sortie de `pytest` venue du conteneur.
6. **Coût.** Lire la ligne de consommation du passage. Conseillé : une clé Anthropic propre à ce workflow, avec une
   limite de dépense mensuelle.
7. **Réglages de Claude chargés.** Dans « L'ouvrier travaille (Claude) », aucune ligne « These settings did not load »,
   « were skipped », « matches no known tool » ni « is not matched by file permission checks » : sinon les règles du
   bac à sable et des permissions ne s'appliquent pas, et le passage doit être arrêté.
8. **Les commandes git de Claude passent.** Le journal de Claude ou son compte rendu montre que `git log --remotes=…`
   (les corrections en attente), `git diff`, `git show` et `git status` ont répondu, malgré `.git` en lecture seule
   dans le bac à sable.
9. **Le compte rendu s'écrit.** `.ouvrier/compte-rendu.md` est écrit (il paraît dans le résumé du passage) : les
   outils de fichiers de Claude n'écrivent que dans la copie de travail, et ce fichier en fait partie. Les étapes
   « Remettre la configuration git… » et « Préparer… » ne signalent aucune empreinte changée.
10. **Aucune lecture hors de la copie.** Dans « L'ouvrier travaille (Claude) », aucune ligne « Reads outside the
    working directories are blocked » : Claude n'a eu besoin de lire (Read, Grep, Glob) aucun fichier hors de la copie
    de travail. Ses commandes (`python3`, `git`), dans le bac à sable, lisent toujours comme avant.
