# Mail à l'encadreur

**Objet :** Article — Framework de réplication multi-maître avec stratégie hybride de résolution de conflits (version complète pour relecture)

---

Bonjour Professeur [NOM DE L'ENCADREUR],

J'espère que vous allez bien.

Je vous transmets ci-joint la version complète de mon article intitulé
« **Framework de réplication multi-maître avec stratégie hybride de résolution de
conflits** », pour relecture et remarques.

Le document (51 pages) est structuré selon le format IMRaD et comporte :

- un résumé structuré en français ainsi qu'un *abstract* et des mots-clés en anglais ;
- un état de l'art positionnant la contribution par rapport à LWW, aux horloges
  vectorielles, aux CRDT et à la transformation opérationnelle, avec un tableau
  comparatif face à Bayou, Dynamo, Cassandra, AntidoteDB et Spanner ;
- la description du framework proposé et du moteur de résolution hybride, accompagnée
  d'une proposition formelle de convergence (conditions C1–C3) ;
- l'implémentation d'un prototype Python (~4 000 lignes) couvrant l'intégralité du
  framework ;
- un protocole expérimental fondé sur quatre hypothèses testables (H1–H4), cinq
  scénarios de conflit et des clusters de 3 à 32 nœuds, comparé à trois lignes de base
  mono-stratégie ;
- une discussion incluant les menaces à la validité et les travaux futurs ;
- une bibliographie de 22 références citées dans le texte.

**Un point demande votre attention :** les valeurs numériques de la section
« Évaluation expérimentale » sont encore des valeurs de référence. Les campagnes de
mesure sur le prototype sont en cours et ces chiffres seront remplacés par les résultats
réels dans la prochaine version. Le protocole, les métriques et la grille d'analyse sont
en revanche définitifs, ce qui me permet de recueillir dès maintenant vos remarques sur
le fond et sur la structure.

Je souhaiterais en particulier avoir votre avis sur :

1. la pertinence et la solidité de la formulation de la Proposition 1 ;
2. le positionnement de la contribution par rapport à l'état de l'art ;
3. la revue visée pour la soumission, afin que j'adapte le format en conséquence
   (IEEE et ACM imposent un gabarit double colonne de 8 à 10 pages, Springer LNCS
   de 12 à 16 pages).

Je reste bien entendu disponible pour en discuter de vive voix au moment qui vous
conviendra.

En vous remerciant par avance du temps que vous consacrerez à cette lecture, je vous
prie d'agréer, Professeur, l'expression de ma respectueuse considération.

Ousmane Sankhare
Doctorant — École Doctorale Mathématiques et Informatique (EDMI)
Université Cheikh Anta Diop de Dakar

**Pièce jointe :** main.pdf (51 pages)
