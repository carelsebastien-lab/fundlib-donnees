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

Ce sont des constats chiffrés tirés des comptes publiés, pas des conseils d'investissement.
Un chiffre absent ou hors des bornes habituelles est laissé vide plutôt que deviné.
