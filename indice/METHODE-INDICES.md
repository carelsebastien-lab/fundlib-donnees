# Trois indices par méthode (version 1)

## L'essentiel, en une page

Un indice est une liste de sociétés et un nombre, son **niveau**, qui dit ce que la liste a gagné ou perdu depuis le départ. Parti de 100, un niveau de 104 veut
dire : 4 % de plus.

Fundlib suit ainsi trois façons connues de trier les sociétés américaines. Chacune vient d'un auteur. Un programme public applique sa règle, sans choix humain.

| Indice | Ce qu'il calcule | D'après |
|---|---|---|
| **Fundlib Prudence** | Les sociétés qui ont de quoi payer deux fois leurs dettes à court terme (celles de l'année qui vient), aucune perte en dix ans, et un prix modéré par rapport à leur bénéfice | Benjamin Graham |
| **Fundlib Rentabilité** | Les 30 sociétés qui réunissent le mieux deux choses : gagner beaucoup avec peu de capital (l'argent que l'activité immobilise), et coûter peu par rapport à ce qu'elles gagnent | Joel Greenblatt |
| **Fundlib Redressement** | Des sociétés parmi les moins chères par rapport à ce qu'elles possèdent, et dont les comptes s'améliorent | Joseph Piotroski |

- **Départ** : 100, à la clôture (le dernier prix de la journée) du 31 décembre 2026. Rien n'est calculé pour les années d'avant.
- **Même part pour chaque société**, 10 % au plus. S'il y a moins de dix sociétés, le reste n'est pas placé : cette partie ne monte ni ne baisse.
- **La liste est refaite une fois par an**, le dernier jour de bourse de décembre. Entre deux listes, aucune société n'entre.
- **Un niveau par mois**, connu avec quelques semaines de retard : les prix viennent de fichiers gratuits de la SEC, l'autorité de la bourse américaine.
- **Les dividendes** (la part du bénéfice versée aux actionnaires) **ne sont pas comptés.**
- **La règle de choix ne changera jamais.** Une autre idée sera un autre indice.

**Ce n'est pas un conseil.** Aucun indice ne dit d'acheter ou de vendre, et personne n'y met d'argent. Un prix bas a souvent une raison. Avec dix sociétés, un niveau
bouge beaucoup : le nombre de sociétés est toujours écrit à côté. Ce qui s'est passé ne dit rien de la suite.

**La liste n'est pas publiée, sa preuve l'est.** Le jour du départ, une empreinte de chaque liste (un nombre calculé sur le fichier) est publiée : si on la montre un jour, chacun pourra vérifier que rien n'y
a été changé.

Le reste de cette page est pour qui veut refaire le calcul.

## Les sociétés comparées

- Cotées à New York, avec un rapport annuel américain (formulaire 10-K) et des comptes en dollars. Quelques-unes ont leur siège dans un autre pays.
- Une capitalisation (le prix de toutes les actions ensemble) d'au moins 300 millions de dollars, avec une clôture publiée par la SEC et **datée** de 60 jours au plus.
- Un dernier exercice (l'année de comptes d'une société, qui ne finit pas toujours en décembre) terminé depuis moins de 18 mois.
- Une seule ligne par société, même si elle a plusieurs catégories d'actions : celle que la SEC cite en premier. Si une société en avait quand même deux, la plus grande
  capitalisation resterait, puis le premier symbole (le code de l'action en bourse, comme AAPL pour Apple) par ordre alphabétique.

**Une donnée qui manque écarte la société.** Rien n'est supposé. C'est beaucoup de sociétés : le 25 décembre 2026, 2 133 étaient comparées et près de 1 200 ne l'étaient pas
faute d'une capitalisation sûre, dont Berkshire Hathaway, Tesla et Visa. Ces indices ne couvrent donc pas toute la bourse américaine.

## Les règles exactes

**Prudence** : sept critères d'après Benjamin Graham (*L'investisseur intelligent*, édition de 1973, chapitre 14), tous à la fois. Graham en demandait un autre, vingt ans de
dividendes sans interruption : il n'est pas mesuré ici.
1. Capitalisation de 300 millions de dollars au moins.
2. Liquidité courante de 2 au moins : l'actif à court terme (l'argent, les factures à encaisser, les stocks) vaut deux fois les dettes à court terme.
3. Fonds de roulement (l'actif à court terme moins les dettes à court terme) au moins égal à la dette à long terme.
4. Aucune perte sur les 10 derniers exercices.
5. Bénéfice en hausse de 33 % au moins sur 10 ans, en comparant la moyenne des 3 derniers exercices à celle des 3 premiers. C'est le bénéfice de la société entière, pas par action.
6. PER de 15 au plus : le prix de l'action divisé par son bénéfice de l'année. Graham prenait le bénéfice moyen de trois ans.
7. PER multiplié par le prix sur capitaux propres : 22,5 au plus. Les capitaux propres sont ce qui reste aux actionnaires quand on ôte toutes les dettes ; ce prix-là est la capitalisation
   divisée par eux.

Ce sont les critères et les seuils du modèle « Graham, investisseur défensif » de l'appli, qui laisse la taille à régler.

**Rentabilité** : le classement de Joel Greenblatt (*The Little Book That Beats the Market*, 2005).
- Hors finance, immobilier et services aux collectivités (électricité, gaz, eau). Deux classements le disent : le code d'activité que la société déclare à la SEC, et le secteur que montre l'appli. Si l'un des
  deux la range dans un de ces secteurs, ou si aucun ne la connaît, elle est écartée.
- Un premier rang pour la rentabilité du capital : le résultat d'exploitation (ce que rapporte l'activité, avant les intérêts et les impôts) divisé par le capital d'exploitation. Ce capital
  réunit les immobilisations corporelles (bâtiments, machines) et le fonds de roulement d'exploitation : l'actif à court terme sans la trésorerie (l'argent disponible tout de suite), moins les
  dettes à court terme sans les emprunts. Au-delà de 100, la rentabilité compte pour 100.
- **Les biens publiés sur une autre ligne.** Des sociétés publient à part leurs puits de pétrole, leurs mines, le matériel qu'elles louent ou les bâtiments pris en location-financement (un crédit
  sous forme de loyers). Sans eux, leur capital paraîtrait minuscule et leur rentabilité énorme. Ils s'ajoutent quand le reste du bilan (ce que
  la société possède et ce qu'elle doit) prouve qu'ils ne sont pas déjà comptés. S'il reste un doute
  sur plus d'un cinquième des immobilisations, la société n'a pas de rang.
- Un second rang pour le rendement : le même résultat divisé par ce que coûterait la société entière (capitalisation, plus dettes financières, c'est-à-dire les emprunts, moins trésorerie).
- Les deux rangs s'additionnent, et les 30 plus petits totaux sont retenus. À valeur égale, même rang ; à total égal, le plus grand chiffre d'affaires (les ventes de l'année), puis l'ordre alphabétique du
  symbole.
- **Pas de rang avec un capital d'exploitation nul ou négatif.** Certaines sociétés sont payées par leurs clients avant de payer leurs fournisseurs, et n'ont presque pas de machines :
  diviser leur résultat par un nombre négatif n'a pas de sens. Des sociétés connues et rentables ne peuvent pas entrer dans cet indice tant que leur capital reste ainsi : c'était le cas de Booking,
  Adobe et Netflix le 25 décembre 2026.
- Ce jour-là, sur 988 sociétés au résultat d'exploitation positif et d'un secteur permis, 115 n'avaient pas de rang pour cette raison, et 82 parce qu'une donnée manquait ou restait douteuse :
  General Motors et Delta Air Lines, par exemple, et 15 sociétés pour des biens peut-être comptés deux fois.

**Redressement** : la méthode de Joseph Piotroski (*Journal of Accounting Research*, 2000). Les sociétés sont rangées de la moins chère à la plus chère par rapport à leurs capitaux
propres. Dans le cinquième le moins cher, l'indice garde celles dont le score est de 8 ou 9 sur 9 : presque tous ses signaux (bénéfice, trésorerie, dette,
marge…) sont bons. Quand un seul signal ne se mesure pas, le score est donné sur 8 et compte tel quel.

**Pour Rentabilité et Redressement**, une société bénéficiaire dont le PER ne se calcule pas sûrement est écartée. C'est le signe qu'elle a peut-être séparé ou vendu une grande activité depuis
ses derniers comptes : son prix d'aujourd'hui et ses comptes d'hier ne vont plus ensemble. Le 25 décembre 2026, cette règle écartait 63 sociétés. **Son défaut** : elle peut en écarter une à
tort, par exemple quand le bénéfice n'est que de quelques centimes par action.

**Trente sociétés au plus.** Au-delà, Prudence et Redressement gardent les plus grandes par le chiffre d'affaires. Il peut y en avoir très peu, surtout quand la bourse est chère. Avec aucune société,
rien n'est placé : l'indice reste plat, et le zéro est écrit.

Ce sont ces méthodes résumées et adaptées à nos données, pas le travail de leurs auteurs. Ni eux ni leurs éditeurs n'ont de lien avec Fundlib.

## Les cas rares

- **Une clôture qui manque.** La SEC ne donne pas la clôture de chaque titre chaque jour. Le titre prend la plus proche d'avant, de soixante séances au plus (une séance est un jour où la bourse est
  ouverte ; soixante font environ trois mois). À côté de chaque niveau est écrit le nombre de clôtures vieilles de plus de dix séances : plus il y en a, plus le niveau est en retard sur la
  bourse. C'est souvent un titre sur neuf.
- **Au départ aussi.** Le 100 du 31 décembre se pose parfois sur une clôture d'avant : le premier mois contient alors un peu de décembre. Le nombre de ces clôtures est écrit sur la première
  ligne.
- **Un fichier de la SEC qui ne paraît pas.** On l'attend trois mois après la séance. Ensuite, le niveau se calcule avec les clôtures d'avant, qui comptent toutes comme anciennes.
- **Une société rachetée ou retirée de la cote** sort à son dernier cours connu. Sa part va aux autres, selon ce que chacune vaut ce jour-là, sans en porter une au-dessus de 10 % ; ce qui ne tient
  nulle part n'est plus placé. Le niveau n'en bouge pas. Partie avant le départ, elle n'entre pas.
- **Un nouveau symbole, un nouveau numéro.** Une société est suivie par son numéro à la SEC. Il change rarement, après une réorganisation (ExxonMobil en 2026) : le nouveau s'inscrit alors, et la société
  reste la même.
- **Une division d'actions** (deux actions pour une) ne change pas le niveau.
- **Une scission** (la société donne à ses actionnaires des actions d'une activité qu'elle sépare) : la valeur des actions reçues, à leur première clôture publiée, s'ajoute à la part de la société
  d'origine. Le niveau n'en bouge pas, et la nouvelle société n'entre pas dans l'indice.

**Qui le voit, et comment.** Ces événements s'inscrivent à la main, avec leur source. Avant chaque niveau, le programme demande une lecture :
- quand un cours saute (30 % de baisse ou 80 % de hausse d'une clôture à la suivante) ;
- quand le nombre d'actions change de plus de 12 % d'un rapport au suivant ;
- quand la SEC inscrit la société sous un autre symbole ou un autre numéro ;
- quand son dernier rapport a plus de 150 jours : un rapport trimestriel au moins manque.

Sans explication inscrite, pas de niveau. À côté de chaque niveau sont publiés le nombre d'événements inscrits et l'empreinte de leurs fichiers ; les noms deviendront publics avec les listes.

**Une erreur trouvée après coup.** Un niveau publié ne change jamais. Mais chaque niveau est recalculé depuis le départ de l'indice, avec toutes ses listes et tout ce qui a été lu depuis : une erreur se
corrige donc dans le niveau suivant, même si une autre liste a pris la suite. La correction, en points, est écrite à côté : c'est la différence entre le niveau d'avant, recalculé, et celui qui a été
publié. Elle vaut zéro quand rien n'est corrigé.

**Ce qui reste invisible** : une division de moins de 12 % (onze actions pour dix) ; une plus grande qui ne fait pas sauter le cours, jusqu'au rapport trimestriel suivant ; une petite scission. Un rachat
peut aussi passer inaperçu soixante séances : la société garde son dernier cours.

**Un mois sauté** est écrit dans le fichier, et reste sans niveau.

**Un mois de décembre manqué.** Une liste ne se fait que le dernier jour de bourse de décembre, jamais après coup. Si ce jour est manqué, l'ancienne liste continue un an de plus, et les dates des listes
le montrent.

## Ce qui n'est pas compté

- Les dividendes : ces niveaux ne se comparent qu'à des indices sans dividendes.
- Les frais, les impôts et le change entre le dollar et l'euro.
- Ce que les comptes ne disent pas : un produit qui vieillit, un procès, un changement de direction.

## Ce qui peut changer, et ce qui ne changera pas

- **Ne changera jamais** : la règle de choix, les parts, le traitement des sorties, des divisions et des scissions.
- **Peut s'améliorer** : d'où viennent les clôtures, et le rythme du niveau (par exemple un niveau par jour). Un tel changement est annoncé et daté dans le fichier public. Il ne s'applique jamais au passé.
- **Peut être corrigée** : la lecture des comptes publiés à la SEC, quand une erreur y est trouvée. Une liste déjà faite n'en change pas.
- **Si la source s'arrête** et que rien ne la remplace, l'indice s'arrête et le dit.

## L'empreinte et la date

L'empreinte est un nombre de 64 signes calculé sur le fichier exact de la liste (SHA-256). Changer une seule lettre du fichier change toute l'empreinte. Pour vérifier une liste montrée :

    python3 indice/indices_methodes.py verifier liste.json

- **L'empreinte prouve le contenu, pas la date.** Pour la date : le jour même, l'empreinte est aussi publiée sur les comptes publics de Fundlib et dans une archive publique du web.
- **Elle ne garde pas un secret.** Le programme et les données sont publics : quelqu'un de décidé peut refaire la liste. Chaque fichier contient une clé tirée au hasard, pour que l'empreinte seule ne
  permette pas de vérifier une liste devinée.
- Chaque liste garde aussi l'empreinte des données, du programme et de cette page, tels qu'ils étaient ce jour-là.

La liste du départ se fait avec les clôtures que la SEC a publiées à cette date, donc plus anciennes. Le niveau 100, lui, est posé sur les clôtures du 31 décembre, qui paraissent à la fin de janvier.

## Le fichier `indices-methodes.json`

- `format` : 1. Il change si une clé ou une colonne change de nom ou de sens.
- `suivi` : d'où viennent les clôtures et à quel rythme, une version par changement, avec sa date.
- `indices` : pour chacun, son nom, ce qu'il calcule, ses règles, son départ, sa base (100) et :
  - `listes` : la date de chaque liste, les dates des clôtures utilisées pour toutes les sociétés comparées, le nombre de sociétés, l'empreinte, et celle de cette page ;
  - `niveaux` : une ligne par mois, dans l'ordre de `colonnes` : `date`, `niveau`, `correction` (en points ; zéro quand rien n'est corrigé), `societes`, `cloturesAnciennes` (de plus de dix séances),
    `evenements` (inscrits depuis le départ de l'indice), `empreinteEvenements` (celle de leurs fichiers, mis bout à bout dans l'ordre des listes) ;
  - `mois_sans_niveau` : les mois sautés.

Jamais un symbole, un nom de société ni une part.

## Historique

- Version 1, décembre 2026 : première version, écrite avant le départ.
