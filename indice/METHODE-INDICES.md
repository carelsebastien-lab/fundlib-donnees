# Trois indices par méthode : comment ils sont calculés (version 1)

Fundlib suit dans le temps trois façons publiées de trier des sociétés. Chaque indice est une liste de sociétés américaines, choisies par une
règle écrite d'avance et appliquée par un programme public (`indice/indices_methodes.py`).

**Ce n'est pas un conseil.** Aucun de ces indices ne dit d'acheter ou de vendre. Ce ne sont pas des fonds : personne n'y met d'argent. Un niveau
passé ne dit rien des niveaux à venir.

## Ce que chaque indice calcule

| Indice | Ce qu'il calcule | D'où viennent les critères |
|---|---|---|
| **Fundlib Prudence** | Les sociétés solides, sans perte depuis dix ans, à un prix modéré | Benjamin Graham, *L'investisseur intelligent*, édition de 1973, chapitre 14 : l'investisseur défensif |
| **Fundlib Rentabilité** | Les 30 sociétés qui réunissent le mieux une forte rentabilité du capital et un prix bas par rapport à ce qu'elles gagnent | Joel Greenblatt, *The Little Book That Beats the Market*, 2005 |
| **Fundlib Redressement** | Parmi les sociétés les moins chères par rapport à leurs capitaux propres, celles dont les comptes s'améliorent | Joseph Piotroski, étude parue dans le *Journal of Accounting Research* en 2000 |

Ce sont leurs critères résumés et adaptés à nos données, pas leur travail lui-même : ni ces auteurs ni leurs éditeurs n'ont de lien avec Fundlib.

## Les sociétés comparées

- Cotées à New York, avec un rapport annuel américain (formulaire 10-K) et des comptes en dollars. Quelques-unes ont leur siège dans un autre pays.
- Une clôture publiée par la SEC, l'autorité de la bourse américaine, depuis 60 jours au plus.
- Une capitalisation d'au moins 300 millions de dollars, calculée avec cette clôture.
- Un dernier exercice clos depuis moins de 18 mois.
- Une seule ligne par société, même si elle a plusieurs catégories d'actions : celle que la SEC cite en premier. Si une société en avait quand
  même deux, la plus grande capitalisation resterait, puis le premier symbole par ordre alphabétique.

**Une donnée qui manque écarte la société.** Rien n'est supposé. C'est beaucoup de sociétés : le 25 décembre 2026, 2 133 étaient comparées et près de 1 200
ne l'étaient pas faute d'une capitalisation sûre, dont Berkshire Hathaway, Tesla et Visa. Ces indices ne couvrent donc pas toute la bourse américaine.

## Les règles de chacun

**Prudence** : les sept critères à la fois.
1. Capitalisation de 300 millions de dollars au moins.
2. Liquidité courante de 2 au moins : l'actif à court terme vaut deux fois les dettes à court terme.
3. Fonds de roulement au moins égal à la dette à long terme.
4. Aucune perte sur les 10 derniers exercices.
5. Bénéfice en hausse de 33 % au moins sur 10 ans, en comparant la moyenne des 3 derniers exercices à celle des 3 premiers.
6. PER de 15 au plus.
7. PER multiplié par le cours sur capitaux propres : 22,5 au plus.

Ce sont les critères du modèle « Graham, investisseur défensif » de l'appli, avec les mêmes seuils. L'appli laisse la taille à régler ; l'indice la fixe.

**Rentabilité** : hors finance, immobilier et services aux collectivités. Deux classements le disent : le code d'activité que la société déclare à la SEC, et
le secteur que montre l'appli. Il suffit que l'un des deux la range dans un de ces secteurs pour qu'elle soit écartée ; si
aucun des deux ne la connaît, elle l'est aussi. Chaque société dont le résultat d'exploitation est positif reçoit un rang pour sa rentabilité du capital (ce résultat divisé par le fonds de roulement d'exploitation et les
immobilisations corporelles) et un rang pour son rendement d'exploitation (ce même résultat divisé par la capitalisation, dettes financières
comprises, trésorerie déduite). Les deux rangs s'additionnent ; les 30 plus petits totaux sont retenus. À valeur égale, même rang ; à total égal, le
plus grand chiffre d'affaires, puis l'ordre alphabétique du symbole.

**Redressement** : les sociétés sont rangées de la moins chère à la plus chère par rapport à leurs capitaux propres. Dans le cinquième le moins cher,
l'indice garde celles dont le score de Piotroski est de 8 ou 9 : presque tous ses signaux (bénéfice, trésorerie, dette, marge…) sont bons. Quand
un seul des neuf signaux ne se mesure pas, le score est donné sur 8 et compte tel quel.

**Pour Rentabilité et Redressement, le cours et les comptes doivent aller ensemble.** Une société bénéficiaire dont le PER ne se calcule pas sûrement est
écartée. C'est le signe qu'elle a peut-être séparé ou vendu une grande activité, ou divisé ses actions, depuis ses derniers comptes : la comparer à son prix
d'aujourd'hui donnerait un chiffre faux. Le 25 décembre 2026, cette règle écartait 63 sociétés. **Son défaut** : elle peut en écarter une à tort, par exemple
quand son bénéfice n'est que de quelques centimes par action.

**Trente sociétés au plus.** Au-delà, Prudence et Redressement gardent les plus grandes par le chiffre d'affaires. Il peut y en avoir beaucoup moins :
avec dix sociétés, un indice bouge beaucoup. Le nombre est toujours écrit à côté du niveau.

## Le suivi

- **Départ** : 100 à la clôture du 31 décembre 2026, avec la même part pour chaque société. Jamais de passé reconstitué : la courbe commence ce jour-là.
- **Une liste par an**, refaite le dernier jour de bourse de décembre. Entre deux listes, rien n'est ajouté.
- **Un niveau par mois**, à la dernière séance. Il vient des clôtures que la SEC publie gratuitement, avec plusieurs semaines de retard : celle du
  dernier jour d'un mois paraît vers la fin du mois suivant.
- **Une clôture qui manque** : la SEC ne donne pas la clôture de chaque titre chaque jour. Le titre prend alors la plus proche d'avant, de soixante
  séances au plus (environ trois mois). Au-delà, l'indice n'a pas de niveau ce mois-là. À côté de chaque niveau sont écrits le nombre de sociétés et le
  nombre de clôtures vieilles de plus de dix séances : plus il y en a, plus le niveau est en retard sur la bourse. Dans nos mesures, c'est environ un
  titre sur neuf à une fin de mois.
- **Une société rachetée ou retirée de la cote** sort à son dernier cours connu. Sa part va aux autres, selon ce que chacune vaut ce jour-là : le niveau
  n'en bouge pas. Partie avant le départ, elle n'entre pas dans le calcul. Sa sortie est inscrite à la main, avec la source ; d'ici là, elle garde son
  dernier cours.
- **Une division d'actions** ne change pas le niveau. Quand un cours saute, le programme cherche dans les rapports déposés ensuite à la SEC si les
  mêmes périodes y sont republiées avec un autre nombre d'actions, et y lit le rapport de la division. S'il ne trouve pas de preuve, il refuse de
  donner un niveau tant qu'une personne n'a pas lu ce qui s'est passé et inscrit la source.
- **Un niveau publié ne change plus.** Rien ne s'ajoute avant le dernier. Un mois sauté est écrit dans le fichier, et reste sans niveau.
- **Une règle publiée ne change plus.** Une nouvelle idée est un nouvel indice.

## Ce qui n'est pas compté

- Les dividendes. Un indice qui les compte monterait plus vite : ces niveaux ne se comparent qu'à des indices sans dividendes.
- Les frais, les impôts et le change entre le dollar et l'euro.
- Pour Prudence, deux demandes de Graham : vingt ans de dividendes sans interruption, et un PER calculé sur le bénéfice moyen de trois ans. Le
  bénéfice sur 10 ans est celui de la société entière, pas par action.
- Ce que les comptes ne disent pas : un produit qui vieillit, un procès, un changement de direction. Un prix bas a souvent une raison.
- Ce qui s'est passé depuis le dernier rapport annuel, sauf quand le doute sur le PER l'a fait voir.

## La liste, et son empreinte

La liste de chaque indice n'est pas publiée. Le jour du départ, `indices-methodes.json` donne les règles, le nombre de sociétés et une **empreinte** :
un nombre de 64 signes calculé sur le fichier exact de la liste (SHA-256). Changer une seule lettre du fichier change toute l'empreinte. Le jour
où une liste est montrée, chacun peut refaire l'empreinte et voir que c'est bien celle qui existait ce jour-là :

    python3 indice/indices_methodes.py verifier liste.json

**La limite, à savoir** : le programme et les données sont publics. Quelqu'un de décidé peut donc refaire la liste sans attendre. L'empreinte prouve une
date, elle ne garde pas un secret. Chaque liste contient une clé tirée au hasard, pour que l'empreinte seule ne permette pas de vérifier une liste devinée.

La liste du départ se fait avec les clôtures que la SEC a publiées à cette date, donc plus anciennes ; leurs dates sont écrites. Le niveau 100, lui, est posé
sur les clôtures du 31 décembre dès qu'elles paraissent.

## Le fichier `indices-methodes.json`

- `format` : 1. Il change si une clé ou une colonne change de nom ou de sens.
- `indices` : pour chacun, son nom, ce qu'il calcule, ses règles, son départ, sa base (100) et :
  - `listes` : la date de chaque liste, les dates des clôtures utilisées pour toutes les sociétés comparées, le nombre de sociétés et l'empreinte ;
  - `niveaux` : une ligne par mois, dans l'ordre de `colonnes` : `date`, `niveau`, `societes`, `cloturesAnciennes` (de plus de dix séances) ;
  - `mois_sans_niveau` : les mois sautés.

Jamais un symbole, un nom de société ni une part.

## Historique

- Version 1, décembre 2026 : première version, écrite avant le départ.
