# Portefeuille Fundlib — méthode (version 4)

Un indice public : une liste de 20 sociétés et leurs poids, choisis par des règles écrites d'avance et appliquées par
un robot dont le code est public (`indice/portefeuille_fundlib.py`). Ce n'est pas un fonds : personne n'y met d'argent.
Ce n'est pas un conseil : chacun décide de s'en servir ou non. Les performances passées ne préjugent pas des
performances futures.

## Dates

- Lancement : 11 décembre 2026, base 100 aux cours de clôture de ce jour (composition publiée dans la journée, parts
  fixées après la clôture).
- Révision chaque trimestre, le premier jour ouvré de janvier, avril, juillet et octobre (première : 4 janvier 2027).
- La composition est publiée le jour de la révision, avant que la performance qui suit ne soit connue. Chaque
  publication est un commit daté du dépôt public ; l'historique n'est jamais réécrit.

## Les sociétés notées

Toutes les sociétés de la base Fundlib dont les comptes annuels sont publiés (SEC EDGAR pour les États-Unis, rapports
ESEF pour l'Europe), avec à la date de révision :

- des comptes publiés (clôture plus trois mois) depuis moins de 18 mois et au moins 5 exercices ;
- aucune perte sur 10 ans (sur 5 ans quand 10 ans de comptes ne sont pas publiés, comme pour l'Europe), un bénéfice et
  un résultat d'exploitation positifs au dernier exercice ;
- une rentabilité du capital investi d'au moins 15 % en moyenne sur 5 ans, et jamais sous 5 % une année ;
- une marge nette d'au moins 8 % au dernier exercice, et une marge qui varie peu : l'écart entre la meilleure et la
  moins bonne des 5 dernières années ne dépasse pas 60 % de leur moyenne (ce qui écarte les sociétés cycliques) ;
- des dettes financières et loyers d'au plus une fois les fonds propres, et au plus 0,5 % d'actions en plus sur l'année ;
- une capitalisation d'au moins 2 milliards d'euros et un PER entre 0 et 100 ;
- hors banques, assurances et foncières (la rentabilité du capital et la dette n'y ont pas le même sens) : d'après le code
  d'activité américain (SIC 6000 à 6411 et 6500 à 6799) quand il existe, sinon les secteurs Finance et Immobilier.

Le secteur de chaque société est celui de la base de l'appli ; à défaut, celui de la liste des sociétés américaines.

## La note qualité et prix

Le PER et la capitalisation viennent, à chaque révision, d'une feuille de cours tenue par l'éditeur ; ils servent au
calcul et ne sont pas publiés.

Chaque mesure est transformée en centile (de 0 pour la moins bonne à 1 pour la meilleure, parmi les sociétés notées ;
à valeur égale, même centile).

- **Qualité** : moitié solidité financière, moitié traces chiffrées d'un avantage durable.
  - Solidité financière : moyenne des centiles de la rentabilité du capital investi (moyenne sur 5 ans), de la marge
    nette, de la marge de flux de trésorerie disponible (3 derniers exercices), de la dilution et de la dette (moins,
    c'est mieux), du score de Piotroski, de la croissance du chiffre d'affaires sur 5 ans et de la régularité de la marge
    (moins elle varie, mieux c'est). Au moins 5 de ces 8 mesures sont nécessaires.
  - Traces d'avantage durable (un avantage concurrentiel est un jugement ; ses traces dans les comptes se mesurent) :
    moyenne des centiles de la persistance de la rentabilité (part des 10 derniers exercices, 5 au moins, avec une
    rentabilité du capital investi d'au moins 15 %), de la marge brute et de sa régularité sur 5 ans (un prix que la
    société peut fixer), de la résistance pendant la crise de 2020 (marge nette de l'exercice clos entre avril 2020 et
    mars 2021 rapportée à celle des deux exercices d'avant) et de la conversion du bénéfice en trésorerie (flux de
    trésorerie disponible ÷ bénéfice, moyenne sur 3 ans, plafonnée à 2). Il en faut au moins 2 ; sinon la qualité est
    la seule solidité financière.
- **Prix** : moyenne de deux centiles : le rendement du résultat d'exploitation sur la valeur d'entreprise
  (capitalisation estimée par PER × bénéfice, plus les dettes financières, moins la trésorerie, dans la devise des
  comptes ; sans dette ni trésorerie connues : l'inverse du PER), et le prix sur flux de trésorerie disponible
  (PER × marge nette ÷ marge de flux disponible ; moins, c'est mieux).
- **Note** = moyenne de la qualité et du prix. À note égale, l'ordre alphabétique du symbole.

## Le choix des 20

- Une société déjà dans l'indice y reste tant qu'elle est dans les 25 premières.
- Les places libres vont d'abord aux nouvelles classées dans les 15 premières, puis aux suivantes dans l'ordre.
- Au lancement : les 20 premières.

## Les poids

- Selon la place dans la liste (1 à 20) : poids proportionnel à 20 − place + 10. La première pèse environ 2,9 fois la
  dernière (de 7,4 % à 2,6 % avant plafonds).
- Plafond de 30 % par secteur, tenu par la sélection : tant qu'un secteur dépasserait 30 % avec ces poids, sa société
  la moins bien classée cède sa place à la suivante du classement (avec les mêmes marges d'entrée et de sortie). Les
  poids restent ainsi toujours décroissants avec le rang.
- Plafond de 10 % par société (jamais atteint avec ces poids) ; si le plafond de secteur ne pouvait pas être tenu par la
  sélection, faute de sociétés, ce qui dépasse serait réparti entre les autres au prorata de leur poids.
- Entre deux révisions, la liste ne change pas ; les poids bougent avec les cours.

## La valeur de l'indice

À chaque révision, chaque société reçoit un nombre de parts : poids × valeur de l'indice ÷ cours (en euros). La valeur de
l'indice est la somme des parts multipliées par les cours en euros. Chacun peut refaire ce calcul avec ses propres cours.
Indice de prix : les dividendes ne sont pas réinvestis.

## Le niveau de chaque jour

`portefeuille-fundlib.json` publie le niveau de l'indice jour par jour (`niveaux` : date, niveau), le même pour tous. Il est
ajouté chaque soir de semaine, après la clôture de New York, par `indice/niveau_quotidien.py`.

- **Quels jours** : du lundi au vendredi, chaque jour où au moins une des bourses des 20 sociétés a coté. Un jour où elles
  sont toutes fermées (Noël, le Vendredi saint) n'a pas de niveau.
- **Quels cours** : la dernière clôture de chaque société, en euros au taux de change relevé le soir du niveau, le même soir pour
  toutes. Une société dont la bourse est fermée ce jour-là compte pour sa clôture d'avant, elle aussi au taux de ce soir-là :
  son cours ne bouge pas, sa valeur en euros suit le change. Les jours de fermeture sont dans `indice/jours-fermes.json`.
- **Le jour d'une révision** (et du lancement) : le niveau publié avec la révision, celui qui a servi à fixer les parts.
- **Ce qui empêche un niveau** : un cours qui manque ; un cours plus ancien que la dernière séance de sa bourse ; une devise
  qui n'est pas celle de la bourse, ou un cours en euros à plus de 4 % du cours converti au taux de référence de la BCE ; une
  société dont le cours ne suit pas son repère ; un niveau qui bouge trop. Rien n'est alors publié pour ce jour : jamais un
  niveau estimé. Un écart vrai se relit à la main et se publie avec sa raison (`ecarts_relus`).
- **Une société suit-elle son repère ?** Ce qui sépare son cours du repère de la séance d'avant doit être, à 12 % près, la
  variation du jour que donne la feuille (cours ÷ clôture de la veille). Une hausse de 40 % sur des résultats passe : les deux
  la disent. Une division d'actions ou une erreur de devise non : la clôture de la veille est ajustée d'une division, le repère
  ne l'est pas. Sans clôture de la veille, ou après des jours sans repère : une société au-delà de −30 % ou de +40 % depuis son
  repère se relit à la main. Tant que personne n'a vu Google ajuster la clôture de la veille un jour de division, un cours divisé
  ou multiplié par deux environ, ou plus, en une séance se relit aussi, même si la feuille dit la même chose.
- **Un niveau bouge trop** au-delà de 5 % × √n, où n est le nombre de séances depuis le dernier niveau publié : 5 % pour une
  séance, 7,1 % pour deux, 11,2 % pour cinq, 19,4 % pour quinze.
- **Un soir refusé n'en fait pas refuser d'autres** : les repères des sociétés dont le cours de ce soir-là est sûr sont gardés
  quand même. Une fois la cause disparue (une division inscrite, une devise corrigée, la BCE qui répond), le soir suivant passe.
- **Un jour manqué** n'arrête pas les suivants : il reste sans niveau, le contrôle de la semaine le dit, et il se remplit à la
  main. Un jour rempli après coup est dit, avec la source de ses clôtures (`remplis_apres_coup`).
- **Rien ne se réécrit** : un niveau publié ne change plus. Une erreur se corrige à la demande, et la correction est publiée
  avec l'ancien niveau, le nouveau, la raison et la date (`corrections`).
- **Une division d'actions** entre deux révisions (6 actions pour 1, par exemple) : le nombre de parts de la société est
  multiplié par ce rapport à partir du jour de la division. Le niveau ne bouge pas ; la division est publiée avec sa date et
  son rapport (`divisions`). Même règle pour un regroupement (rapport inférieur à 1).
- Les cours des sociétés ne sont jamais publiés. Pour repérer une division d'actions d'un soir à l'autre, le fichier garde
  seulement l'écart de chaque société depuis la révision, arrondi à 5 % (`reperes` : date, écart). Avec les parts, un écart plus
  précis redonnerait chaque jour le cours de chaque société.

## Ce qui peut changer

Une nouvelle version de la méthode est annoncée et datée avant de s'appliquer ; elle ne change jamais le passé. Une
erreur corrigée est publiée avec sa date et sa raison.

## Historique de la méthode

- Version 1, 11/12/2026 au matin : première composition publiée.
- Version 2, 11/12/2026, avant la fixation de la base 100 : ajout des règles de durabilité (10 ans sans perte,
  rentabilité régulière, marge stable) et des seuils de qualité (rentabilité 15 %, marge nette 8 %, dette, dilution),
  et du prix sur flux de trésorerie disponible. Raison : la version 1 retenait des sociétés cycliques en haut de cycle
  (énergie, charbon, engrais), dont les bénéfices du moment ne disent rien de la durée.
- Correction du 11/12/2026, avant la fixation de la base 100 : le secteur de la base de l'appli passe avant celui de la
  liste américaine (Deckers était rangé en Matériaux au lieu de Consommation discrétionnaire), et l'exclusion des banques
  et assurances suit le code d'activité (les sociétés de paiement ne sont pas des banques).
- Version 3, 11/12/2026, avant la fixation de la base 100 : la qualité compte pour moitié les traces chiffrées d'un
  avantage durable (persistance de la rentabilité, marge brute et sa régularité, résistance en 2020, conversion du
  bénéfice en trésorerie). Raison : se rapprocher de l'avantage concurrentiel, que la version 2 ne mesurait pas.
- Version 4, 11/12/2026, avant la fixation de la base 100 : le plafond de 30 % par secteur est tenu par la sélection et
  non plus en réduisant les poids. Raison : avec la version 3, la Technologie et la Consommation discrétionnaire, au
  plafond, voyaient leurs sociétés réduites, si bien qu'une société moins bien classée pouvait peser plus qu'une mieux
  classée. Les poids suivent maintenant toujours le rang.
- Précision du 23/12/2026 (la méthode ne change pas) : le niveau de l'indice est publié jour par jour, avec la règle des jours
  fériés (« Le niveau de chaque jour »). Avant, seul le niveau du lancement était publié et chacun recalculait la suite.
