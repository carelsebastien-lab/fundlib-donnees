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
- Sociétés étrangères cotées à New York (11/12/2026) : celles qui déposent un rapport 20-F ou 40-F (ASML, TSMC, Novo
  Nordisk, SAP, Toyota…) sont ajoutées par `edgar/construire_comptes_etrangers.py`, dans leur devise (`devise`,
  `normes`, `etranger`) ; leur nombre d'actions (`actions_m`) est laissé vide, car une action cotée à New York représente
  souvent plusieurs actions d'origine.

- `comptes-europe.json` : sociétés européennes de la base de l'appli (`esef/societes-europe.csv`), derniers
  exercices annuels publiés au format ESEF (IFRS), recueillis par filings.xbrl.org (XBRL International) ; mêmes
  colonnes. Pays présents : France, Pays-Bas, Belgique, Italie, Espagne, Portugal, pays nordiques, Autriche,
  Pologne, Royaume-Uni ; Allemagne, Irlande et Suisse n'y publient pas.
- Colonne `net_m` (11/12/2026, dans les deux fichiers) : le résultat net part du groupe, en millions de la devise des
  comptes ; avec `cp_m` et `actions_m`, l'appli trace le PER et le cours sur valeur comptable dans le temps.

- `taux-directeurs.json` : taux de la facilité de dépôt de la BCE et objectif de la Fed (haut de la fourchette),
  depuis 1999, seulement les changements. Chaque lundi, par `taux/construire_taux_directeurs.py`.

- `calendrier-us.json` : pour chaque société de `comptes-us.json`, la date de la dernière publication de résultats
  et la prochaine date probable (`prochain`), d'après la liste des dépôts EDGAR : communiqués 8-K rubrique 2.02
  (`base` = `communique`), à défaut 10-Q et 10-K (`trimestriel`), ou 20-F et 40-F (`annuel`). La prochaine date
  est une estimation (la même publication un an plus tôt, 52 semaines plus tard). Chaque dimanche, par
  `edgar/construire_calendrier_us.py`.

## codes-google-us.tsv

Sociétés américaines de `societes-us.json` absentes de la base de l'appli, avec leur code GOOGLEFINANCE
(symbole, code, devise ; sans en-tête). Les actions de préférence, bons de souscription, droits et unités
sont laissés de côté. Sert à remplir l'onglet `Appli_base` d'une feuille Google (fonction IMPORTDATA).

Ce sont des constats chiffrés tirés des comptes publiés, pas des conseils d'investissement.
Un chiffre absent ou hors des bornes habituelles est laissé vide plutôt que deviné.

## Contrôle de la semaine

Chaque lundi, `outils/verifier_donnees.py` vérifie que les fichiers sont frais et assez remplis, et que le dernier passage
de chaque robot a réussi. S'il y a un point à regarder, un ticket « Contrôle des données : à regarder » s'ouvre (GitHub
prévient par courriel ou dans l'application) ; il se referme tout seul quand tout est revenu en ordre.
