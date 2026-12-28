# Vérification scientifique de main.tex

## Résultat

La sélection et le mode CRDT ont été rapprochés du code courant. La description
du repli LWW et de l'accès aux versions a été corrigée. Les chiffres de la campagne précédente provenaient de la révision 2898d73.
Une nouvelle campagne a depuis été exécutée sur ea8f0da et intégrée à l'article.

## Nouvelle campagne

Les 120 exécutions de référence et S1 à S5 sont dans
prototype/results/verification_current. Les 40 exécutions à 8 et 16 nœuds
sont dans prototype/results/verification_scale_current. Chaque groupe
comprend cinq répétitions par mode. Les 160 résultats indiquent
converged=true selon le critère du simulateur.

À partir du dossier prototype, les commandes utilisées sont

    python -m experiments.run_experiments --scenarios reference,s1,s2,s3,s4,s5 --sizes 3 --reps 5 --out results/verification_current
    python -m experiments.run_experiments --scenarios scale --sizes 8,16 --ops-per-node 3334 --reps 5 --out results/verification_scale_current

Les répertoires contiennent les JSON individuels et les résumés CSV.
Les volumes à 8 et 16 nœuds sont inférieurs au volume de référence à
3 nœuds. Le compteur des résolutions instrumentées ne couvre pas les
arbitrages temporels directs de l'hybride. Les proportions correspondantes
excluent donc cette branche.

## Cohérence avec le prototype

- `conflict/resolver.py` choisit règle métier, CRDT, vecteur si
  `causality_required`, puis LWW. `loss_tolerant` qualifie la perte et ne
  constitue pas directement le test de sélection.
- `core/replica_node.py` conserve une antichaîne pour les clés causales.
  `read` renvoie la valeur gagnante. Les autres versions sont accessibles par
  `storage.versions` ou `storage.siblings`. Une application complète doit
  prendre en charge leur traitement.
- En mode CRDT, les clés non fusionnables portent une horloge vectorielle pour
  la détection, tandis que le résolveur utilise LWW. Les deux mécanismes doivent
  être distingués.
- Les fichiers `results/full/summary.csv` et `results/full_scale/summary.csv`
  sont des archives. Les valeurs de référence à trois nœuds sont des moyennes
  sur cinq répétitions. Les tailles et les temps CPU dépendent des conventions
  du simulateur. Les nouvelles campagnes sont décrites ci-dessus.

## Validation locale multiprocessus

Le banc prototype/experiments/local_process_validation.py exécute le
prototype dans trois processus Python reliés par des files locales. Depuis
prototype, la commande suivante reproduit la campagne avec un nouveau
nom de fichier de sortie :

    python -m experiments.local_process_validation --reps 3 --nodes 3 --writes 60 --interval-ms 1 --out results/local_process_validation.json

Les résultats enregistrés dans prototype/results/local_process_validation.json
indiquent 12 convergences sur 12 exécutions, soit trois graines pour chacun
des quatre modes. Les compteurs CRDT et hybride correspondent aux sommes
attendues 3, 34 et 36 sur toutes les répliques. Les modes LWW et vectoriel
convergent aussi, avec des valeurs qui diffèrent parfois de ces sommes.
Les 4 320 livraisons ont été comptabilisées sans doublon.

La comparaison porte sur les instantanés produits par le prototype. Les
délais mesurés correspondent au temps entre émission et réception dans les
files locales. Le banc conserve un ordonnanceur de délais synthétiques et
ne teste ni réseau physique, ni persistance, ni panne. Cette campagne
limitée ne constitue pas une preuve générale de convergence.

## Lois algébriques des CRDT

Le fichier prototype/tests/test_crdt_algebra_exhaustive.py vérifie les
trois lois de fusion sur de petits espaces finis de compteurs G et PN,
d'ensembles à suppression observée et de registres LWW à rangs distincts.
Chaque espace est parcouru par état, paire et triplet. Un test supplémentaire
couvre la réception d'une suppression avant son ajout et un ajout concurrent.
La suite complète donne 112 tests réussis avec python -m pytest -q.

Le test tests/test_causal_front_prefixes.py compare également le front
stocké aux maxima calculés indépendamment après chaque préfixe des
120 permutations de cinq versions, avec livraisons répétées, pour les
trois modes utilisant les horloges vectorielles sur cette clé.

La preuve abstraite repose sur le maximum composante par composante ou
l'union d'ensembles. Pour LWW, un rang doit identifier une valeur unique.
Les tests finis ne démontrent pas que tous les chemins du programme
respectent les hypothèses pour un historique arbitraire.

## Règle métier de fidélité

La règle loyalty_first sélectionne le minimum lexicographique de
(-fidélité, date, identifiant du nœud, séquence). Cette lecture suppose
des dates comparables, des champs immuables et des identifiants uniques.
Le minimum sur un ordre total est associatif, commutatif et idempotent.
Le test tests/test_business_order.py vérifie ces propriétés sur un
échantillon fini comprenant les deux statuts de fidélité et plusieurs
dates. La sélection sur le front ne garantit pas un invariant métier global.

## Tests et propagation

La suite initiale comptait 73 réussites et 6 échecs. Le mode optionnel
anti-entropie était absent. Il a été ajouté au simulateur, avec un échange
périodique de vecteurs et d'opérations, une limitation des sessions en vol et
une déduplication à la réception. Les tests initiaux passent désormais.

La suite complète, enrichie de 15 cas de régression, donnait **94 réussites**.
Commande : python -B -m pytest -p no:cacheprovider -q.

Une vérification complémentaire ajoute sept tests paramétrés dans
prototype/tests/test_bounded_convergence.py. La suite donne maintenant
**101 réussites**. Ces tests comprennent 200 simulations de charges mixtes
avec partition et duplication, ainsi que 360 permutations de cinq versions
causales. Ils vérifient les instantanés du simulateur et, pour les
permutations, les identifiants des versions maximales attendues.
Ils ne couvrent pas tous les historiques possibles.

Les résultats de campagne dans l'article concernent la diffusion directe à la
révision ea8f0da. Les changements locaux ultérieurs ajoutent un mode distinct.
Ils n'ont pas été utilisés pour recalculer les tableaux de l'article.

L'anti-entropie suppose ici des identifiants de séquence contigus par source
et la livraison éventuelle des messages retenus. Le simulateur utilise un
compteur global pour arrêter les rondes. Les journaux et historiques d'envoi
restent en mémoire. Ces choix limitent la portée de la validation.

## Garanties

### Résultats conditionnels

Pour un compteur G, chaque composante est un entier croissant et appartient
à une seule origine. La fusion prend le maximum composante par composante.
Le maximum est associatif, commutatif et idempotent. Le compteur PN applique
la même fusion aux composantes d'incrément et de décrément, puis soustrait
leurs sommes à la lecture. Deux répliques ayant reçu les mêmes contributions
atteignent donc le même état, sous réserve de l'unicité des origines et de
la livraison des contributions nécessaires.

Pour un ensemble observé, la représentation conserve les identifiants des
ajouts et les identifiants retirés. La fusion réunit les deux ensembles
d'identifiants de chaque catégorie. L'union possède les trois propriétés
précédentes. La lecture ignore les identifiants retirés. Cette conclusion
suppose des identifiants d'ajout uniques et la conservation des informations
de retrait nécessaires aux livraisons tardives.

Pour un registre à ordre total, prendre le maximum selon un rang unique
donne également une jointure associative, commutative et idempotente.
La convergence de ce registre ne garantit pas la conservation des valeurs
écartées ni le respect de l'ordre causal avec des horloges physiques.

Pour une antichaîne causale, soit M(X) l'ensemble des éléments maximaux
de X. La fusion de deux antichaînes A et B est M(A union B). Sur un
ensemble fini muni d'un ordre partiel, éliminer un élément dominé ne change
pas les maxima d'une union ultérieure. Par conséquent
M(M(A union B) union C) = M(A union B union C).
La commutativité découle de celle de l'union et l'idempotence du fait que
M(A) = A pour une antichaîne. Une lecture déterministe de cette
représentation donne le même résultat lorsque les états maximaux sont égaux.
Cette démonstration porte sur la représentation abstraite.

### Limites de la démonstration

Pour relier ces résultats au programme entier, il faudrait établir que chaque
écriture locale, chaque réception et chaque changement de représentation
préserve les invariants du modèle. Il faudrait aussi couvrir les règles
métiers enregistrées et leur contexte. Les tests exécutés apportent des
éléments empiriques, sans démontrer ces propriétés pour tout historique.

La jointure associative, commutative et idempotente d'états compatibles
permet l'indépendance de l'ordre et des répétitions. Il faut aussi des mises à
jour compatibles avec l'ordre des états et une livraison finale suffisante.
Pour les antichaînes, le maximum causal d'une union définit une jointure si
la relation causale est correctement représentée. Le gagnant affiché doit
être choisi de manière déterministe.

Le choix stable de méthode ne prouve pas, à lui seul, la convergence du
prototype entier. Les règles métiers arbitraires peuvent être non
associatives ou dépendre d'un état externe. Les tests de permutations couvrent
des cas finis. Les écritures locales, la propagation des contextes, les
répétitions et les changements de politique nécessitent une justification
complète pour une garantie générale. La convergence ne garantit pas la
préservation d'invariants métier ni la résolution humaine des versions.

## Références consultées

### Positionnement approfondi

Les références RedBlue, Indigo et la confluence des invariants ont été
ajoutées à l'article. Elles situent la sélection par clé par rapport aux
travaux qui distinguent les opérations selon leurs besoins de cohérence.
Le prototype ne met pas en œuvre leur analyse ni leurs mécanismes de
coordination. La proposition ne revendique pas leur garantie d'invariants.

- [Li et al., OSDI 2012](https://www.usenix.org/conference/osdi12/technical-sessions/presentation/li)
- [Balegas et al., EuroSys 2015](https://doi.org/10.1145/2741948.2741972)
- [Bailis et al., PVLDB 2015](https://www.vldb.org/pvldb/vol8/p185-bailis.pdf)

La proposition conditionnelle et sa démonstration sont désormais présentées
dans le corps de l'article. La comptabilité des signalements a également été
précisée. Un signalement observé pendant l'exécution ne prouve pas que la
version reste disponible à la fin.

Les notices ont été rapprochées des publications ou des pages des auteurs
lorsque disponibles. Certaines notices ont seulement été corroborées par des
répertoires bibliographiques. Leur consultation intégrale reste nécessaire
pour une revue exhaustive de la littérature.

- Lamport, 1978, [article de l'auteur](https://lamport.azurewebsites.net/pubs/time-clocks.pdf).
- Fidge, 1988, [article](https://www.cs.uky.edu/~manivann/cs570/Fidge.pdf).
- Mattern, 1989, [notice de l'auteur](https://people.inf.ethz.ch/mattern/publ.html).
- Charron-Bost, 1991, [notice de l'éditeur](https://www.sciencedirect.com/science/article/abs/pii/002001909190055M).
- Shapiro et al., 2011, [article CRDT](https://doi.org/10.1007/978-3-642-24550-3_29).
  Le rapport RR-7506 est une publication distincte.
- Almeida et al., 2018, [notice de l'auteur](https://cbaquero.github.io/web/papers/delta-state-crdts/).
- Kleppmann et Beresford, 2017, [notice de l'auteur](https://martin.kleppmann.com/2017/04/24/json-crdt.html).
- Kulkarni et al., 2014, [rapport de l'université](https://cse.buffalo.edu/tech-reports/2014-04.pdf).
  Orthographe de Madeppa corrigée.
- DeCandia et al., 2007, [article Dynamo](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf).
- Terry et al., 1995, [article Bayou](https://dsf.berkeley.edu/cs286/papers/bayou-sosp1995.pdf).
- Saito et Shapiro, 2005, [DOI](https://doi.org/10.1145/1057977.1057980).
- Ellis et Gibbs, 1989, [notice bibliographique](https://dblp.org/rec/conf/sigmod/EllisG89.html).
- Sun et Ellis, 1998, [DOI](https://doi.org/10.1145/289444.289469).
