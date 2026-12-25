# fundlib-donnees

Chiffres publics de sociétés cotées, préparés pour l'application Fundlib.

- `comptes-us.json` : sociétés cotées au NYSE et au Nasdaq, six derniers exercices annuels.
  Colonnes : fin d'exercice, ROIC, ROE, marge nette, marge brute, marge EBITDA,
  marge de flux de trésorerie libre, croissance du chiffre d'affaires, dette ÷ capitaux propres
  (loyers compris), liquidité courante, dilution, distribution.
- Source : SEC EDGAR, comptes annuels publics (10-K), données XBRL « companyfacts ».
- `historique-paquets/00.json` à `63.json` (24/12/2026) : tous les exercices lus, et pas seulement les six derniers (les comptes
  balisés commencent en 2009 pour les plus grandes sociétés américaines, en 2010 ou 2011 pour les autres). Un paquet porte
  environ 90 sociétés, rangées comme dans `analyses-paquets/` : l'appli demande un numéro, jamais le symbole de la société
  affichée. Colonnes : fin d'exercice, chiffre d'affaires, résultat net et flux de trésorerie libre (en millions), puis les
  ratios. Ni nombre d'actions ni dilution : les nombres publiés il y a dix ans ne tiennent pas compte des divisions d'actions.
  Écrit par `historique/decouper.py`, que lancent les deux robots des comptes ; s'il perdait plus de 2 % des sociétés ou des
  exercices, rien ne serait publié.
- Colonnes `ca_m` et `fcf_m` (24/12/2026, dans les deux fichiers) : le chiffre d'affaires et le flux de trésorerie libre, en
  millions de la devise des comptes.
- `societes-us.json` : la liste de ces sociétés pour agrandir la base de l'appli (nom, bourse, code de cours, secteur
  d'après le code d'activité SIC déclaré à EDGAR).
- `fiches-us.json` : fiche d'identité de chaque société (présentation en français, création, siège, salariés, secteur, site).
  Sources : Wikidata (données libres, CC0) et, à défaut, le siège déclaré à EDGAR.
- Mise à jour : chaque trimestre, par `edgar/construire_comptes_us.py`.
- Lecture des comptes américains, depuis le 24/12/2026 (`edgar/faits_annuels.py`) : rapport par rapport, dans l'archive que la SEC
  refait chaque nuit (« companyfacts.zip », 1,4 Go, une seule demande ; trois minutes de calcul). Les « frames » lues avant donnent la
  dernière valeur déposée quel que soit le document : une circulaire d'assemblée ou un trimestre pouvait remplacer un chiffre annuel.
  - Seuls les rapports annuels comptent (10-K, 20-F, 40-F et leurs corrections). Le dernier déposé l'emporte, retraitements compris.
  - Le chiffre d'affaires est choisi sur preuve : l'étiquette égale au total que redonne le compte de résultat du même rapport, puis celle
    que confirment les autres exercices. Sans preuve, la case reste vide.
  - Le résultat net est la part du groupe, sans les minoritaires ; un montant démenti par le reste de son rapport cède la place à un autre.
  - Le bilan vient d'un rapport qui porte ce bilan, avec son total ; les rapports au même total se complètent.
  - Une croissance se mesure entre deux années d'un même rapport.
  - Chaque rapport écarté est écrit dans le journal du robot (« écarté »), avec sa raison.
  - Dette financière (`edgar/dettes.py`, 24/12/2026) : la dette lue est au moins aussi grande que chaque dette publiée à part, tient dans le total
    des dettes et explique les intérêts payés ; sinon la case reste vide (Berkshire Hathaway, Ford, beaucoup de banques). Un zéro veut dire
    « pas de dette », jamais « pas lue ».
  - Immobilisations (25/12/2026) : beaucoup de sociétés les publient depuis 2019 sous un nom qui réunit les biens pris en crédit-bail (Alphabet, Meta,
    Home Depot). Il est lu sur preuve : le même ordre de grandeur que sous l'ancien nom à la dernière date où l'on a les deux, sinon brut moins
    amortissements. Elles ne servent qu'à la rentabilité du capital de Greenblatt (`roc_greenblatt`).
  - Biens publiés sur une autre ligne (25/12/2026) : puits de pétrole, mines, matériel donné en location, réseaux électriques, biens pris en
    location-financement… Ils s'ajoutent aux immobilisations quand l'actif à long terme du même bilan le prouve (Permian Resources : 57 millions
    d'immobilisations, 16 249 de puits). Si une ligne de plus d'un cinquième des immobilisations est peut-être déjà dedans, `roc_greenblatt` reste vide.
  - `couverture_fdr`, `liquidite` et `benefice_10` à 50, `roc_greenblatt` à 100 se lisent « au moins » (25/12/2026) : au-delà, la case était vide, et une
    société qui tenait le mieux un critère passait pour une société sans donnée. Les autres chiffres hors de leurs bornes restent vides.
  - Garde-fou : si les comptes se vident par rapport à ceux déjà publiés, rien n'est remplacé (`FORCER=1` pour passer outre, après lecture).
  - Un rapport qui se trompe d'échelle (mille fois trop), ou qui porte les comptes d'une filiale, est écarté.
  - Une fusion où l'acquise prend la place de l'acquéreur (Johnson Controls et Tyco, Aphria et Tilray) : seuls restent les comptes de
    l'entreprise qui continue. Un changement de numéro à la SEC : les années de l'ancien numéro sont reprises, sur preuve (`suite_de`).
  - Les fonds cotés (or, pétrole, devises) n'ont pas de comptes de société : ils n'y sont pas.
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

- `cours-us.json` (24/12/2026) : pour chaque société de `comptes-us.json`, la dernière clôture publiée par la SEC, avec sa date, la
  capitalisation (en millions de dollars), le PER (cours ÷ bénéfice dilué par action du dernier exercice) et la fin de cet exercice. Source : les fichiers
  « Fails-to-Deliver » de la SEC, deux par mois, gratuits, avec deux à cinq semaines de retard : ce n'est jamais le cours du jour.
  Préparé par `edgar/construire_cours_us.py` le 2 et le 17 de chaque mois, puis chaque jour tant que la quinzaine attendue n'est pas parue.
  - Une ligne par symbole, écrit comme dans `comptes-us.json` ; les autres catégories d'actions (GOOG, HEI-A) ont la leur.
  - Une société sans cours sûr n'a pas de ligne : cours de plus de 45 jours, nom que la SEC ne confirme pas, action de préférence ou
    dette cotée. Un titre qu'il a fallu relire à la main est dans `edgar/titres-relus.tsv`, avec la raison.
  - La capitalisation et le PER restent vides au moindre doute : certificats étrangers (ADR, ADS), comptes d'une autre devise, nombre
    d'actions que le dernier rapport ne confirme pas par un second calcul, saut du cours depuis ce rapport (une division d'actions, ou un
    krach : le cours seul ne le dit pas), fusion payée en actions achevée depuis (un S-4, puis un 8-K rubrique 2.01), plus d'un quart de la
    société hors des actions cotées (Blackstone), grande activité vendue depuis les comptes. Une perte n'a pas de PER.
  - Si la SEC ne répond pas à une de ces questions, rien n'est remplacé.
  - Le journal du robot (onglet Actions) dit combien de sociétés ont chaque chiffre et pourquoi les autres ne l'ont pas.
  - Garde-fou : 10 % de sociétés, de capitalisations ou de PER en moins, ou la moitié des capitalisations changées de plus de 40 %, et rien n'est
    remplacé (case « forcer » de `cours-us.yml`, après lecture du message).

- `analyses-ia.json` : sept phrases sans chiffre par société, écrites par une IA (Claude, Anthropic). `ia/decouper.py` les range
  deux fois : `analyses-paquets/00.json` à `63.json` (23/12/2026 ; environ 90 sociétés par fichier, le numéro est un calcul
  sur le symbole), que lit l'appli depuis l'essai 144, pour ne jamais dire à GitHub quelle société est affichée ; et
  `analyses/<symbole>.json`, pour les versions déjà installées. Ne pas changer le calcul du numéro
  (`tests/donnees/numeros-paquets.json` est vérifié aussi dans l'appli) : les analyses ne seraient plus trouvées.
- `portefeuille-fundlib.json` : le Portefeuille Fundlib (méthode : `indice/METHODE.md`), ses révisions, son niveau jour par jour
  depuis le lancement (`niveaux`) et les jours de fermeture des bourses que l'appli lit (`fermetures`, copie de
  `indice/jours-fermes.json`). Voir « Niveau du jour du Portefeuille Fundlib ».
- `indices-methodes.json` (à partir du 31/12/2026) : trois indices par méthode, Prudence (Graham), Rentabilité (Greenblatt) et Redressement (Piotroski) :
  règles, nombre de sociétés, empreinte de chaque liste, niveau de chaque mois avec le nombre d'événements lus à la main (rachats, divisions, scissions…) et
  l'empreinte de leurs fichiers ; jamais la liste elle-même. Un niveau publié ne change pas : une erreur trouvée après coup se corrige dans le suivant, avec la
  correction écrite à côté. Règles et forme du fichier : `indice/METHODE-INDICES.md` ; programme : `indice/indices_methodes.py`. Rentabilité lit aussi le secteur de l'appli dans `indice/secteurs-base.tsv`, une copie de
  son catalogue faite à la main : la comparer au catalogue avant chaque liste de décembre.

## Niveau du jour du Portefeuille Fundlib

Chaque soir de semaine à 22 h 17 et 23 h 47 (UTC), après la clôture de New York, `indice-quotidien.yml` lance
`indice/niveau_quotidien.py`. Le second passage ne fait rien si le premier a publié. Les cours viennent d'un onglet de tableur
publié en CSV, dont l'adresse est dans le secret `FEUILLE_COURS_URL` du dépôt : sans ce secret, le robot le dit et s'arrête.

**Avant de mettre le secret**, remplir les jours déjà passés (plus bas) : la courbe n'aurait sinon que les jours d'après.

L'onglet a une ligne par société de l'indice, et en ligne 1 : `symbole`, `code`, `cours`, `devise`, `cours_eur`, `date_cours`,
`cours_veille`. La colonne `code` ne sert qu'aux formules. Pour la ligne 2 :

| Bourse (suffixe du symbole) | code (B) | cours (C) | devise (D) | cours_eur (E) |
|---|---|---|---|---|
| New York (sans suffixe) | `NASDAQ:ADBE`, `NYSE:ACN` | `=GOOGLEFINANCE(B2;"price")` | `USD` | `=C2*GOOGLEFINANCE("CURRENCY:USDEUR")` |
| Londres (`.L`) | `LON:REL` | `=GOOGLEFINANCE(B2;"price")/100` (Google donne des pence) | `GBP` | `=C2*GOOGLEFINANCE("CURRENCY:GBPEUR")` |
| Milan (`.MI`) | `BIT:MONC` | `=GOOGLEFINANCE(B2;"price")` | `EUR` | `=C2` |
| Stockholm (`.ST`) | `STO:TEL2-B` | `=GOOGLEFINANCE(B2;"price")` | `SEK` | `=C2*GOOGLEFINANCE("CURRENCY:SEKEUR")` |
| Paris, Amsterdam, Bruxelles, Lisbonne, Madrid, Francfort, Helsinki, Vienne, Dublin | `EPA:`, `AMS:`, `EBR:`, `ELI:`, `BME:`, `ETR:`, `HEL:`, `VIE:`, `ISE:` | comme Milan | `EUR` | `=C2` |
| Copenhague (`.CO`), Zurich (`.SW`), Tokyo (`.T`) | `CPH:`, `SWX:`, `TYO:` | comme Stockholm | `DKK`, `CHF`, `JPY` | `DKKEUR`, `CHFEUR`, `JPYEUR` |

`date_cours` (F), la même formule partout : `=TEXT(GOOGLEFINANCE(B2;"tradetime");"yyyy-mm-dd")`, la date du dernier échange.
`cours_veille` (G) : `=GOOGLEFINANCE(B2;"closeyest")`, divisé par 100 à Londres comme le cours. Google ajuste cette clôture d'une division
d'actions : c'est ce qui permet au robot de distinguer une division d'un vrai mouvement. Pas encore vérifié : d'ici là, un cours divisé
ou multiplié par deux environ en une séance se relit à la main (`VEILLE_AJUSTEE_VERIFIEE`, en tête de `indice/niveau_quotidien.py`, dit
quoi regarder à la première division).
Pour la date, jamais `=AUJOURDHUI()` : les deux passages du soir tombent souvent après minuit à Paris, et un jour férié la date serait fausse ;
le robot refuserait le niveau. Google ne donne pas les cours d'Oslo.

À la main, sur une copie du dépôt :

    python3 indice/niveau_quotidien.py clotures.csv --jour 2026-12-14 --source "d'où viennent les clôtures"
    python3 indice/niveau_quotidien.py clotures.csv --jour AAAA-MM-JJ --corriger "la raison"
    python3 indice/niveau_quotidien.py clotures.csv --jour AAAA-MM-JJ --accepter DECK --accepter niveau --raison "la raison"
    python3 indice/niveau_quotidien.py --division DECK 6 --jour AAAA-MM-JJ
    python3 indice/niveau_quotidien.py --verifier

- `clotures.csv` : les colonnes `symbole;cours;devise;cours_eur;date_cours`, `cours_veille` si on l'a, une ligne par société et par séance ; plusieurs
  jours peuvent être dans le même fichier. Un jour où l'une des bourses est fermée se remplit avec un fichier de ce seul jour.
  Un fichier sans `cours` ni `devise` n'est accepté qu'avec `--devises-relues`.
- Une division d'actions s'inscrit avant le niveau de son jour, qui est refusé sinon.
- Un jour de fermeture oublié s'ajoute à `indice/jours-fermes.json` ; le robot du soir le recopie dans `portefeuille-fundlib.json`,
  même un soir sans niveau, et le contrôle de la semaine le dit tant que ce n'est pas fait. Toronto, Sydney, Hong Kong, Séoul et
  Varsovie n'ont qu'une liste partielle, à compléter en janvier 2027. La liste est à relire sur les calendriers officiels chaque
  mois de décembre : le contrôle de la semaine le rappelle un mois avant sa fin.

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
