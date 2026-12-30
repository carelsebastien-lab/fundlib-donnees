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
  souvent plusieurs actions d'origine. Il est rempli à part, sous le symbole d'origine (`comptes-deux-places.json`).

- `redonnes` (29/12/2026, `comptes-europe.json` et les paquets d'historique) : les fins d'exercice d'une société qui viennent du rapport de l'année
  suivante, faute de ligne tirée de leur propre rapport (premier rapport publié, année sautée). Ce sont les chiffres tels que redonnés un an plus tard,
  retraités le cas échéant (une activité vendue depuis en est sortie) : sur la même base que l'année suivante, pas toujours ceux publiés à l'époque.
  La clé est absente quand il n'y en a pas.
- Cases complétées sur preuve (29/12/2026) : le résultat d'exploitation non publié vaut ventes - charges quand le même compte de résultat le prouve
  (ventes - charges + résultat hors exploitation = résultat avant impôt), jamais si une autre année de la société le dément ; les capitaux propres des
  sociétés de personnes sont la part des associés quand elle boucle le bilan. Aucun chiffre déjà lu n'est remplacé.
- `comptes-deux-places.json` (29/12/2026, `edgar/construire_deux_places.py`) : les sociétés étrangères qui déposent leurs comptes à la SEC, rangées sous
  leur symbole d'origine (SAP.DE, NOVN.SW, 7203.T, RY.TO) ; mêmes comptes et mêmes colonnes que `comptes-us.json`, `new_york` dit sous quel symbole. La
  table `edgar/deux-places.tsv` est relue à la main et tient au numéro CIK. Dans les paquets d'historique, leur source est `new_york`. Une société que
  `comptes-europe.json` donne déjà n'y est pas.
  - Nombre d'actions (30/12/2026, `edgar/actions_deux_places.py`) : `actions_m` en actions d'ORIGINE, moyen de l'exercice (dilué d'abord, de base
    sinon), refait chaque dimanche dans l'archive de la SEC. Une case n'est remplie que si le même rapport donne un bénéfice qui, divisé par ce nombre,
    redonne le bénéfice par action publié : à 0,5 % près, ou, arrondi au nombre de décimales publié, exactement, avec 2 % d'écart au plus. Le
    bénéfice est la part du groupe, sinon le montant des seules actions ordinaires (dividendes de préférence, obligations perpétuelles).
  - Jamais un PER faux : l'appli calcule `net_m` ÷ `actions_m`. Si ce quotient et le bénéfice par action publié (du rapport qui donne le nombre,
    dilué d'abord) sont de signes opposés, ou si leur rapport sort de [0,67 ; 1,5], `actions_m` est vide pour l'exercice, relevés compris (au
    30/12/2026 : 8306.T 2023, AGN.AS 2022, BCE.TO 2024, MFC.TO 2022). Le robot les écrit dans son journal.
  - La page de garde (ou une ligne « origine ») doit montrer que ce nombre compte des actions d'origine et non des certificats (ADS).
  - Échelle : la même que `comptes-us.json`. Chaque exercice porte le nombre du dernier rapport déposé qui le donne, tel qu'écrit : après une
    division, les derniers exercices redonnés sont à la nouvelle échelle, les plus anciens à l'ancienne, et l'appli les accorde. Si ce dernier
    rapport ne prouve pas l'exercice, un rapport plus ancien ne sert que s'il est prouvé à la même échelle.
  - `divisions` (dans la société, quand il y en a) : `[{"date", "actions_multipliees_par", "preuve"}]` (5 : division 5 pour 1 ; 0,1 : regroupement 1 pour 10 ; l'inverse du `facteur`
    d'une division dans l'appli), les divisions et regroupements lus
    dans un rapport déposé, à leur jour d'effet (`AAAA-MM` si le jour n'est pas lu) ; `preuve` : la phrase du rapport. Absent ne veut pas dire
    qu'il n'y en a jamais eu. L'élément gratuit d'une augmentation de capital (Mesoblast, 2023) n'est pas une division : il n'y est pas.
  - `edgar/deux-places-actions.tsv`, relu à la main, chaque ligne avec la phrase du rapport et son adresse : `origine`, `releve` (un exercice que
    l'archive ne donne pas : bénéfice en millions | actions en millions | bénéfice par action, preuve refaite), `division` (« exercice » : le jour d'effet,
    « valeur » : le facteur, publiée dans `divisions` ; le robot écrit dans son journal une division vue dans les rapports et sans ligne), `vide`. **Les relevés ne se mettent pas à jour** : après la saison des rapports, les compléter ; après une division d'une
    société sans nombre balisé (Brookfield Asset Management, Wise), ajouter une ligne `division`.
  - Rien n'est écrit si les sociétés avec actions baissent de plus de 2 %, ou les exercices avec actions de plus de 5 %.
  - Sociétés à actions de préférence (banques, sociétés canadiennes) : `net_m` comprend les dividendes de ces actions, le bénéfice par action
    recalculé peut dépasser le publié de quelques pour cent. L'écart vient aussi des exercices retraités depuis (`net_m` est celui du premier rapport).
  - QSR.TO : le nombre exclut les parts échangeables (comme `net_m` et les capitaux propres) ; la capitalisation qui en découle est celle des
    seules actions ordinaires. `comptes-us.json` garde l'autre nombre pour QSR (parts échangeables comprises).
- À faire, « le dernier rapport l'emporte » pour les sociétés étrangères (essayé le 30/12/2026, commit `bb91d52`, non pris) :
  - quatre familles de colonnes se dégradent : chiffre d'affaires des assureurs passés à IFRS 17 (MFC 2022 : seule la ligne « Other revenue ») ;
    flux libre quand le flux d'exploitation et les investissements n'ont pas le même périmètre (TECK 2023) ; activités cédées, retraitées sur les
    dernières années seulement (TECK, KGC) ; trésorerie dont la définition change (KB, SHG, WF, AEG).
  - règle qu'il faudrait : ne reprendre une valeur redonnée que si c'est le même poste et le même périmètre.
- Canadien National dépose ses comptes annuels audités dans un 6-K : `edgar/construire_comptes_etrangers.py` les y lit (`COMPTES_EN_6K`).
- `raisons-us.json` : pour chaque société américaine, pourquoi chaque case vide du dernier exercice l'est (`edgar/raisons.py`).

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

- Sociétés allemandes (29/12/2026) : filings.xbrl.org ne reçoit pas leurs rapports. `esef/comptes_allemagne.py` lit ceux qu'elles publient sur leur propre
  site (`esef/rapports-allemagne.tsv` : adresse et empreinte de chaque fichier ; lecteur `esef/lire_ixbrl.py`), avec les règles de lecture européennes, et les
  ajoute à `comptes-europe.json` (`source` : `site`, `rapport` : adresse du dernier). Le robot européen garde ces entrées (30 mois au plus après le dernier
  exercice) : **il ne les met pas à jour**. Après la saison des rapports : ajouter les lignes au tableau, puis `python3 esef/comptes_allemagne.py`.
  Une société dont le site ne donne pas l'exercice 2025 n'est pas publiée. Les autres raisons de manque sont dans `esef/raisons-allemagne.tsv`.

- Grandes sociétés allemandes et suisses lues dans leurs rapports en PDF (29/12/2026) : 24 sociétés, `"source": "site"`, 94 exercices dans
  `comptes-europe.json` et 15 plus anciens pour l'historique. Sources : les rapports annuels (et, pour certaines, les séries sur plusieurs années) publiés par
  les sociétés elles-mêmes, lus et vérifiés page par page. Pour chaque nombre, `esef/releves_pluriannuels.spec` et `.json` gardent le document, la page, le
  libellé et le texte écrit. Chaîne : `esef/relever.py`, `esef/verifier_releves.py`, `esef/comptes_pluriannuels.py`, avec les PDF dans un dossier hors du
  dépôt. Le robot européen garde ces entrées mais **ne les met pas à jour** (30 mois au plus après le dernier exercice). Refus et rapports non trouvés :
  `esef/raisons-pluriannuel.tsv`. Une société de `edgar/deux-places.tsv` n'est pas écrite ici (Fresenius Medical Care : relevée, mais ses comptes viennent
  de la SEC, plus complets).
  Limites :
  - Six exercices au plus, et moins pour beaucoup de sociétés ; les plus anciens sont souvent partiels. Une grandeur douteuse ou absente reste vide
    (raison dans la spécification) : pas de chiffre d'affaires pour les assureurs ni pour Deutsche Börse, pas de résultat d'exploitation quand seul un montant
    ajusté est publié.
  - La relecture du même montant à un second endroit du document n'existe pas pour toutes les sociétés.
  - Changements de périmètre (cessions, scissions) : pas de croissance ni de cumul d'un périmètre à l'autre ; marge vide quand une activité absente des
    ventes la déplace d'au moins 0,1 point ; ni ROE ni distribution quand l'activité abandonnée fait plus de la moitié du résultat net. Les bilans
    antérieurs ne sont pas retraités, les séries anciennes de l'historique juxtaposent des périmètres différents, et `fcf_m` peut comprendre les flux
    d'une activité cédée alors que la marge de flux libre est vide.
  - Flux d'exploitation des activités poursuivies pour certaines sociétés, total publié pour d'autres. Holcim 2025 : le résultat net porte le gain de la
    scission d'Amrize.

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

- `cours-paquets/00.json` à `63.json` (29/12/2026) : le passé du cours de chaque société de `comptes-us.json`, une clôture par semaine depuis 2007 au plus tôt
  (`c`), à l'échelle des actions d'aujourd'hui, et son cours au premier et au dernier jour de chaque crise (`k`, crises de `marches.json`). Source : les fichiers
  « Fails-to-Deliver » de la SEC, deux à six semaines de retard. Rangés comme `analyses-paquets/`. Programme : `edgar/construire_historique_cours_us.py`,
  règles dans `edgar/historique_cours.py`. Refait en entier le 18 de chaque mois, par `historique-cours.yml` : une division d'actions change tout le passé.
  - Une division compte quand les rapports de la société la prouvent, ou quand le saut est un rapport rond que rien ne dément.
  - Une série s'arrête à un saut que rien n'explique : mieux vaut un passé court qu'un passé faux.
  - Une semaine sans donnée de la SEC reste vide ; l'appli relie les points voisins, elle n'invente pas de cours.
- `edgar/scissions.json` (29/12/2026) : les activités données aux actionnaires (AbbVie par Abbott, GE Vernova par GE). Le cours baisse ce jour-là sans que
  l'actionnaire perde rien : les cours d'avant sont multipliés par `facteur`. Chaque ligne porte le document de la SEC, sa phrase et les cours qui la confirment
  à 6 % près (`confirmation_faible`, `hors_tolerance` disent quand ce n'est pas le cas). Les cas non prouvés sont dans `ecartees` : leur baisse reste dans la
  courbe, ou l'arrête. Programme : `edgar/scissions.py`, chaque mois avec les cours ; une scission prouvée n'est jamais retirée par le robot.
- `trimestres-paquets/00.json` à `63.json` et `nouveautes.json` (29/12/2026) : les comptes trimestriels des sociétés américaines (10-Q et 10-K), chaque matin, et la
  liste de celles qui ont publié dans les trois dernières semaines. `deduit` = 1 : quatrième trimestre obtenu par différence. Programme :
  `edgar/construire_trimestres_us.py` (`trimestres-us.yml`).
- `marches.json` (29/12/2026) : ce qui se compare à une action. S&P 500, or et argent (fonds SPY, GLD, SLV, d'après la SEC), Brent et cuivre (Banque mondiale,
  CC BY 4.0), taux de change (BCE), et les crises : chaque baisse d'au moins 15 % du S&P 500. Chaque lundi, par `marches/construire_marches.py`.
- `pays.json` (29/12/2026) : dette et solde publics de chaque année finie, en part du PIB. Eurostat pour l'Union européenne, OCDE pour les autres. Chaque lundi.
  À partir de l'essai 162, l'appli ne le lit plus (`budgets.json` donne la dette, voir plus bas) ; il reste publié et à jour pour l'essai 161, qui le lit.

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

## Les budgets des pays et les prix des matières premières

Écrits par `economie/construire_economie.py`, chaque mercredi (`.github/workflows/economie.yml`). Rien n'est estimé, prolongé ni prévu : une année qui ne passe pas les
contrôles est absente, et le journal du robot dit pourquoi. Une source vide ou coupée ne retire rien : une année de dépenses ou de recettes, un total (dépenses, recettes, habitants, PIB, dette) ou un taux de change publié la
veille et absent aujourd'hui est gardé tel quel, noté dans la clé `gardees` du fichier, dit dans la sortie du robot et par le contrôle quotidien. Rien n'est écrit du
tout si un pays disparaît, change de source ou de monnaie, si sa liste de parts s'appauvrit ou change en perdant des années, si les fiches de second niveau perdent plus
de 2 % de leurs valeurs, ou si une série de prix raccourcit. À la main, après lecture des raisons : `--accepter-moins` (rien n'est alors repris).

- `budgets.json` : les dépenses et les recettes de l'ensemble des administrations publiques (État, collectivités, sécurité sociale), depuis 1995, en millions de la
  monnaie du pays. Sources : Eurostat (Union européenne, zone euro `EA`, `EU`, Islande, Norvège, Suisse ; réutilisation autorisée avec mention de la source) et, pour
  les autres, OCDE (comptes nationaux et dette du secteur public, CC BY 4.0). Clés ISO à deux lettres.
  - Dépenses, d'après la nomenclature COFOG : `retraites` (vieillesse et survivants, GF1002 et GF1003), `sante` (GF07), `aides` (le reste de la protection sociale),
    `ecole` (GF09), `economie` (GF04), `securite` (défense et ordre public, GF02 et GF03), `dette` (GF0107, les intérêts et frais de la dette), `reste` (les autres
    services généraux, environnement, logement, culture et loisirs). Quand le pays ne publie pas le détail : `social` (toute la protection sociale) au lieu de
    `retraites` et `aides`, et `administration` (tous les services généraux, dette comprise) au lieu de `dette`.
  - Recettes : `cotisations` (cotisations sociales, y compris celles que l'employeur est réputé verser), `revenu` et `societes` (impôts sur le revenu des ménages et
    sur les sociétés), ou `impots` quand la source ne les sépare pas (Espagne, zone euro, Union européenne, Japon…), `tva`, `production` (autres impôts sur la
    production), `consommation` (autres impôts sur les produits), ou `indirects` quand la TVA n'est pas publiée à part, `patrimoine` (autres impôts courants et impôts
    en capital), `autres` (le total moins ce qui précède : ventes, revenus de la propriété, transferts).
  - `totaux` : dépenses, recettes, habitants, PIB, dette au 31 décembre. `totaux.depenses` vient des comptes ; la somme des parts, lues par fonction, peut s'en écarter
    de 1,5 % au plus. La dette est la dette publique observée au sens de Maastricht (Eurostat `gov_10dd_edpt1` ; pour l'OCDE, statistiques de la dette du secteur
    public, `DF_PSD_D1D4`, mesure `GD`, quatrième trimestre). La Suisse et la Norvège ne sont pas dans la dette d'Eurostat : la leur vient de
    ce même jeu de l'OCDE, même mesure (clé `detteSource` du pays). La dette de l'Islande n'est pas publiée : le même jeu montre un creux anormal fin 2024
    (1 989 215 millions de couronnes, entre 2 919 084 au trimestre d'avant et 2 378 573 au trimestre d'après), la série entière est retirée. Elle manque aussi quand
    la source ne la publie pas (Israël, Chili, Colombie, Costa Rica) : aucune estimation ne la remplace.
  - `change` : combien d'unités de chaque monnaie autre que l'euro pour un euro, moyenne de l'année (Eurostat, `ert_bil_eur_a`) ; une année absente reste absente (shekel avant 2000, won avant 1998 : pas de cours, donc pas de comparaison).
    Les pays de la zone euro d'aujourd'hui sont en euros pour toutes les années : c'est la série en monnaie nationale d'Eurostat (`MIO_NAC`), qui convertit tout le
    passé au taux fixé à l'entrée dans l'euro, et qui ne saute donc pas à cette date (Croatie 2023, Bulgarie 2026…). Ces euros-là ne sont pas ceux de l'époque : pour
    comparer deux pays une année d'avant l'euro, diviser le montant par `changeAvantEuro[pays][année]` (là où l'écart passe 0,5 % ; Bulgarie 1995 : de plus de vingt
    fois). Comparaison : montant ÷ (`changeAvantEuro[pays][année]`, sinon `change[monnaie][année]`, sinon 1 pour l'euro).
  - Contrôles : la somme des fonctions fait leur total publié ; la dépense par fonction est à 1,5 % au plus de la dépense des comptes (les deux ne sortent pas toujours de la même publication) ; recettes moins dépenses fait le solde publié à 0,2 %
    de la dépense près.
  - Limites : un pays n'a qu'une liste de parts, la plus détaillée qui garde au moins 80 % de ses années ; les années sans ce détail manquent (souvent 1995 à 2000).
    Des années peuvent manquer au milieu d'une série. Une part qui saute de plus de 8 points d'une année sur l'autre est gardée et signalée dans le journal : ce
    n'est pas forcément un fait (changement de classement, publication incomplète), à vérifier avant de la commenter. Les derniers chiffres sont provisoires.
- `budgets-details/XX.json` : pour chaque part des dépenses, ses fonctions de second niveau (`GF0701`…), pour les pays qui les publient ; `null` quand la fonction
  n'est pas publiée cette année-là. Une source écrit parfois 0 pour « non publié » : quand les fonctions d'une division, ensemble, sont à plus de 5 % de son total,
  aucune n'est tenue pour publiée (et l'année compte comme une année sans ce détail). Mêmes sources et mêmes licences.
- `matieres.json` : le prix moyen du mois, en dollars courants, depuis 1960 : `BRENT`, `GAZ` (gaz naturel en Europe), `OR`, `ARGENT`, `CUIVRE`, `BLE` (blé américain HRW),
  `CAFE` (arabica). Source : Banque mondiale, Commodity Price Data, « Pink Sheet » (CC BY 4.0). `EURUSD` : dollars pour un euro, moyenne du mois depuis 1999, Banque
  centrale européenne (réutilisation avec mention de la source). Une valeur par mois depuis `debut` ; le mois en cours n'y est pas.
  - Brent : le classeur publie la colonne `Crude oil, Brent` depuis janvier 1960 et la définit ainsi (feuille « Description ») : « Crude oil, UK Brent 38` API ». Avant
    janvier 1979 elle est identique mois par mois à la moyenne des bruts et au Dubaï : le Brent ne se cotait pas encore, l'appli ne doit pas le présenter comme un cours
    du Brent.
  - Gaz : la définition change dans le temps (prix à l'importation, puis, depuis avril 2015, le marché néerlandais TTF).

## Tests des lecteurs

`python3 -m pytest tests indice` : les règles de lecture des comptes (EDGAR, ESEF) sur de petits extraits réels des sources
(`tests/donnees/`), dont des cas où le chiffre doit rester vide.

## Contrôle du jour

Chaque jour, deux passages :

- `outils/verifier_comptes.py` passe **toutes** les sociétés publiées à des règles que des comptes justes respectent toujours (échelle, dette, comptes
  jumeaux). Ce qu'il trouve va dans `a-verifier.json`, avec la date où on l'a vu la première fois ;
- `outils/verifier_donnees.py` vérifie que les fichiers sont frais et assez remplis, que le dernier passage de chaque robot a réussi, et que rien
  n'attend dans `a-verifier.json` depuis plus de sept jours.

S'il y a un point à regarder, un ticket « Contrôle des données : à regarder » s'ouvre ; son texte est l'état du jour, et il se referme tout seul quand
tout est revenu en ordre. Un point se règle de deux façons : corriger la lecture, ou écrire dans `outils/anomalies-jugees.tsv` pourquoi le chiffre est juste.

## Le classement des portefeuilles reste éveillé

Le classement de l'appli est tenu par une base Supabase en offre gratuite (projet « appli-patrimoine. ») : sans activité pendant une semaine,
Supabase la met en pause, et ni le classement ni « Quitter le classement » ne répondent plus dans l'appli tant qu'elle n'est pas rallumée à la main
(tableau de bord Supabase, bouton « Resume project » ; rien n'est perdu pendant la pause). `eveil-classement.yml` lance `outils/eveiller_classement.py`
deux fois par jour : une lecture, celle que fait l'appli sans compte, avec la clé publique livrée dans l'appli. Elle ne demande qu'une date : ni
pseudonyme ni performance n'est lu, et rien de la réponse n'est écrit dans le journal. Supabase ne garantit pas que cela suffise : si la base est
quand même en pause, le robot échoue et le contrôle du jour ouvre son ticket. À retirer le jour où la base passe à une offre payante.

## Une société européenne et ses comptes

`esef/repertoire.py` relie chaque action cotée à sa société par le code ISIN (liste des titres de Cboe Europe, table ISIN-LEI de la GLEIF) :
`esef/cotations-europe.tsv`. `esef/dettes_ifrs.py` lit la dette, ou la dit inconnue ; `esef/etiquettes-dette.tsv` range les noms que des sociétés lui donnent.
`esef/raccord.py` vérifie les rapports successifs l'un par l'autre (échelle, chiffre démenti, nombre d'actions).
Une échelle ne l'emporte que si la majorité des rapports la confirme, ou le bilan de deux semestres voisins ; sinon la société n'est pas publiée. Une société qui change de monnaie
ne garde que ses rapports dans la dernière. Un trimestre déposé avec les douze derniers mois dedans n'est pas un exercice. Ce que rien ne départage dans les rapports est jugé un par
un, avec sa raison, dans `esef/echelles-jugees.tsv` (rapport entier, nombre d'actions ou monnaie).
Là où le nombre d'actions manque encore, `completer_actions` en ajoute un quand il est prouvé, sans toucher aux cases déjà remplies : le nombre que le
rapport suivant redonne ; ou le bénéfice revenant aux actionnaires divisé par le bénéfice par action (dilué d'abord, de base sinon ; activités poursuivies
seulement si aucune n'a été abandonnée), arrondi compris à 2 % près, d'après l'écriture du rapport. La case reste vide si la preuve est ambiguë : deux
numérateurs possibles (minoritaires) ou des activités abandonnées sans second témoin, PER faux qu'en tirerait l'appli, écart de plus d'une fois et demie
avec l'exercice voisin, ou, faute de tout nombre déjà lu, centimes ou milliers possibles. Quand le rapport suivant redit un autre bénéfice par action,
c'est lui qui fait foi. Avec des titres hybrides ou de préférence, rien n'est ajouté sans la part des actionnaires ordinaires.
Quelques règles défont aussi des cases déjà lues : la part des actionnaires ordinaires balisée, ou un autre témoin à plus de 2 %, quand le rapport nomme
des titres hybrides ou de préférence ; des pence écrits pour des livres, ou un bénéfice par action cent fois trop petit, prouvés ; un nombre balisé que son
rapport dément (dilué et de base sans rapport, échelle impossible).
Un dilué et un de base de signes opposés vident le nombre déduit, sauf si le bénéfice de base a le signe du résultat et reste précis à 2 % près (IGD,
Havila). Des balises posées l'une pour l'autre (un nombre d'actions écrit comme bénéfice par action, ou l'inverse, au chiffre près : Altareit) sont
écartées. Enfin, aucun nombre nul n'est publié, et un nombre changé de plus de dix fois ne remplace pas celui en ligne que l'exercice voisin confirme.
Pour les sociétés à titres perpétuels ou à actions de préférence, `net_m` comprend leurs coupons.
Leur nombre d'actions publié est le vrai quand un rapport le prouve, sinon celui que donne le bénéfice par action publié (le PER de l'appli reste juste, la
capitalisation peut être gonflée).
Reste à faire : publier le bénéfice revenant aux seuls actionnaires ordinaires.
`outils/verifier_comptes.py` compare aussi chaque jour les comptes à ce que la société pèse et échange en bourse (listes du jour de Cboe Europe, lues en mémoire : ni cours ni volume n'est
publié) ; une liste vide ou coupée laisse les points de la veille.
