# Conception du prototype : framework de réplication multi-maître hybride (simulation mono-processus)

Date : 2026-10-16
Auteur du besoin : Ousmane Sankhare (doctorant EDMI / UCAD)
Référence : `main.tex`, sections IV (framework), V (stratégie hybride), VI (implémentation), VII (évaluation)

## 1. Intention et pourquoi

L'article `main.tex` décrit un framework de réplication multi-maître dont le moteur de
résolution de conflits choisit, conflit par conflit, entre quatre stratégies (règle métier,
CRDT, horloges vectorielles, LWW). La section VII contient des résultats expérimentaux qui sont
aujourd'hui des **valeurs de référence inventées** (blocs `% >>> MESURES À REMPLACER`). Aucun
prototype n'existe. L'article n'est donc pas défendable.

Ce projet construit le prototype réel, en **simulation à événements discrets dans un seul
processus Python**, afin de produire de vraies mesures pour les tableaux de la section VII.
Une phase ultérieure (hors périmètre ici) remplacera le réseau simulé par ZeroMQ entre
processus pour mesurer les latences réseau réelles.

## 2. Objectifs

- O1. Implémenter fidèlement les composants décrits dans l'article : horloges vectorielles,
  détecteur de conflits (algorithme 1), gestionnaire de métadonnées, moteur hybride
  (algorithme 5, arbre de décision figure « decision_tree »), stratégies LWW (algorithme 3),
  horloges vectorielles avec vecteur dominant (algorithme 4), CRDT (G-Counter, PN-Counter,
  OR-Set, LWW-Register), règles métiers.
- O2. Offrir un mode « stratégie forcée » produisant les trois lignes de base LWW-pur,
  VC-pur, CRDT-pur, avec le même code et la même charge que l'hybride.
- O3. Simuler un cluster de 3 à 32 nœuds avec latence, gigue, dérive d'horloge et partition
  réseau, de façon déterministe (graine fixe).
- O4. Exécuter la charge et les scénarios S1 à S5 de la section VII et produire les métriques
  du tableau « metrics » sous forme de CSV, plus un export des lignes LaTeX des tableaux
  `tab:res_loss`, `tab:strategy_mix`, `tab:res_scale`, `tab:res_business`,
  `tab:res_partition`, et le coût de résolution par stratégie (`tab:strategy_mix`, colonne
  coût médian).
- O5. Vérifier par tests (pytest) les propriétés attendues : commutativité, associativité,
  idempotence des fusions (condition C2), détection correcte des conflits, convergence de
  toutes les répliques en fin de simulation.

## 3. Non-objectifs et anti-objectifs

- Pas de réseau réel, pas de ZeroMQ, aiohttp, websockets, Redis, SQLite dans cette phase.
  Le stockage est en mémoire. Les listings de l'article qui citent ces technologies seront
  ajustés plus tard ou gardés pour la phase réseau.
- Pas de mesure de latence p50/p95 en millisecondes « réseau » : on mesure le **coût CPU**
  de résolution par conflit (microsecondes, `time.perf_counter_ns`) et le **débit CPU**
  (opérations traitées par seconde de temps réel). Le document de l'article devra
  l'indiquer honnêtement.
- Pas de résolution « automatique » par apprentissage (l'article la déclare hors périmètre).
- Pas de transactions multi-clés, pas de pannes byzantines.
- Anti-objectif : un prototype qui « fabrique » les chiffres de l'article. Les résultats
  sont ce qu'ils sont ; si une hypothèse H1 à H4 est infirmée, c'est un résultat.
- Anti-objectif : du code non déterministe. Deux exécutions avec la même graine doivent
  donner exactement les mêmes CSV.

## 4. Contraintes

- Python 3.10+, bibliothèque standard uniquement pour le prototype ; `pytest` pour les tests.
  Mon choix : évite toute friction d'installation et rend les résultats reproductibles.
- Emplacement : `Article_CRDT/prototype/`. Arborescence calquée sur le listing
  `lst:arborescence` de l'article, avec `communication/` remplacé par un réseau simulé :

```
prototype/
|-- core/            replica_node.py, storage.py, metadata.py, clocks.py, operation.py
|-- replication/     manager.py (publication, file de réception)
|-- conflict/        detector.py, resolver.py, strategies/{lww,vector,crdt,business}.py
|-- simulation/      simnet.py (réseau simulé), cluster.py, workload.py, metrics.py
|-- experiments/     run_experiments.py, scenarios.py, export_latex.py
|-- tests/
|-- examples/        demo_ecommerce.py
|-- results/         CSV produits (non versionnés comme « vérité », regénérables)
|-- config.py
```

- Le dossier n'est pas un dépôt git. Le prototype doit pouvoir être initialisé comme dépôt
  public plus tard sans réorganisation.

## 5. Décisions de conception (telles que prises)

### 5.1 Modèle de données

`Operation` (dataclass immuable) : `key`, `value`, `timestamp` (HLC : tuple (physique_ms,
compteur logique)), `vector_clock` (dict nœud → entier, représentation éparse), `source_node`,
`op_id` (unique, déterministe : `(source_node, séquence)`), `kind` (`"register"`,
`"counter_delta"`, `"set_add"`, `"set_remove"`, `"reservation"`).

Pour les CRDT, la valeur transportée est un **delta d'état** du type correspondant (ex. pour
PN-Counter : `{inc: {node: n}, dec: {node: m}}`), de sorte que la fusion soit un join de
demi-treillis et reste idempotente sous duplication.

### 5.2 Métadonnées par clé (condition C1)

`KeyMetadata` : `data_type` ∈ {`opaque`, `counter`, `set`, `register`}, `business_rule`
(nom ou None), `causality_required` (bool, **vrai par défaut**, conforme à
`CAUSALITY_BY_DEFAULT = True` du listing de configuration). Une clé opaque avec
`causality_required = False` est dite **tolérante à la perte** (télémétrie, cache, journaux).
Déclarées à la construction du cluster,
identiques sur tous les nœuds, jamais modifiées pendant l'exécution. L'heuristique « taux de
conflit observé localement » de l'article viole C1 : elle n'est **pas** implémentée dans la
sélection (fidèle au paragraphe « Portée et limites »).

### 5.3 Horloges

- `VectorClock` éparse : `increment(node)`, `merge(other)`, comparaison retournant
  `BEFORE`, `AFTER`, `EQUAL`, `CONCURRENT`.
- Horloge physique simulée par nœud : `physical_now = sim_time + drift_node`, où
  `drift_node` est tiré par la graine dans ±`clock_drift_ms` (50 ms par défaut, valeur citée
  par l'article).
- `HybridLogicalClock` par nœud (règle d'envoi et de réception de Kulkarni et al.), utilisé
  par la branche LWW de l'hybride et par CRDT-pur. Départage : (HLC, `source_node`).
- **Décision (mon choix, validée par l'auteur) : LWW-pur horodate avec l'horloge physique
  dérivée seule**, sans règle de réception, comme le LWW classique de Cassandra. C'est la
  seule configuration structurellement capable d'inversions causales. L'hybride, qui
  utilise un HLC, n'en produit pas par construction ; CRDT-pur non plus (détection
  vectorielle). Si le tableau `tab:res_loss` de l'article affiche 71 inversions pour
  CRDT-pur, il sera corrigé à 0 : c'est un résultat.

### 5.4 Détection

Algorithme 1 de l'article. Deux modes :
- `vector_clock` : comparaison des horloges vectorielles (VC-pur, CRDT-pur, Hybride).
- `timestamp` : comparaison HLC seule (LWW-pur). C'est ce mode qui produit les
  **inversions causales** : une opération causalement postérieure mais horodatée plus tôt (à
  cause de la dérive) est écartée.

**Portée des horloges vectorielles dans l'hybride (décision de l'auteur, question 1 du
relecteur).** L'horloge vectorielle est **par clé et éparse** (entrées des seuls nœuds ayant
écrit la clé, conforme à `T.vecteur[key]` de l'algorithme 2), et n'est transportée que pour
les clés où elle sert :

| Type de clé (hybride) | Métadonnées transportées | Détection |
|---|---|---|
| opaque, `causality_required = True` | HLC + VC éparse par clé | vectorielle |
| opaque, tolérante à la perte | HLC seul (8 octets) | horodatage : LWW, perte silencieuse **assumée et déclarée** |
| counter / set / register (CRDT) | HLC + delta d'état CRDT (pas de VC) | fusion directe, pas de détection |
| règle métier | HLC + VC éparse par clé | vectorielle |

Conséquences : H3 est réellement testable (l'hybride ne paie le coût vectoriel que sur une
fraction des clés), et H1 se reformule ainsi : « l'hybride ne perd aucune écriture sur les
clés non déclarées tolérantes à la perte ». Les pertes sur les clés tolérantes sont comptées à
part dans une colonne dédiée.

VC-pur transporte une horloge vectorielle **par nœud, dense** (8 octets × N), ce qui
correspond à la croissance linéaire décrite dans l'article ; CRDT-pur transporte une VC
dense pour les clés non fusionnables et le delta CRDT sinon. Le comptage d'octets est la
taille réelle de la sérialisation (encodage compact commun à toutes les configurations,
documenté dans `metrics.py`), sans aucune correction « comme déployé ».

Une inversion causale est comptée lorsque l'opération écartée est causalement postérieure
(au sens des horloges vectorielles, que le simulateur calcule toujours en interne, même en
mode LWW-pur, à titre d'oracle) à l'opération conservée.

### 5.5 Stratégies et sémantique de « perte »

Vocabulaire des métriques, par conflit détecté :
- **fusion sans perte** : les deux versions sont combinées (CRDT, ou règle métier qui
  combine).
- **conflit signalé** : une version est exposée comme valeur courante, l'autre conservée
  comme *sibling* accessible à l'application (`storage.siblings(key)`).
- **perte silencieuse** : une version est écartée sans fusion ni sibling.

Comportement par configuration (mon choix, l'article étant implicite sur ce point) :

| Configuration | Branche | Devenir de la perdante |
|---|---|---|
| LWW-pur | LWW | perte silencieuse |
| VC-pur | vecteur dominant | perte silencieuse |
| CRDT-pur | CRDT si type fusionnable, sinon LWW | fusion / perte silencieuse |
| Hybride | règle métier | selon la règle (gagnant choisi : la perdante est **signalée**) |
| Hybride | CRDT | fusion |
| Hybride | vecteur dominant | signalée (sibling) |
| Hybride | LWW sur clé causale (repli) | signalée (sibling) |
| Hybride | LWW sur clé tolérante à la perte | perte silencieuse, comptée à part |

Ainsi l'hybride n'a de perte silencieuse que sur les clés déclarées tolérantes ou si une
règle métier en provoque une explicitement. Le tableau de l'article (1 129 signalés ≈ VC 899 + LWW 229) est cohérent avec
ce choix.

### 5.6 Règles métiers

Registre nommé `business.RULES`. Règle fournie : `loyalty_first` (membre fidélité gagne,
sinon premier horodatage HLC, départage par `source_node`), conforme au listing
`lst:reservation_rule`. Les règles sont des fonctions pures `(op1, op2, ctx) -> Resolution`.
Un utilitaire de test `check_commutativity(rule, samples)` soumet la règle à des permutations
aléatoires (le « mode de test » annoncé dans l'article).

### 5.7 Résolveur hybride et mode forcé

`HybridResolver.resolve(local_version, incoming_op)` suit l'algorithme 5 :
règle métier → CRDT → causalité requise → LWW. Paramètre `forced_strategy` ∈
{None, `lww`, `vector`, `crdt`}. Chaque résolution retourne `Resolution(value, strategy,
outcome)` avec `outcome` ∈ {`merged`, `signaled`, `silent_loss`} et le temps CPU mesuré.

Pour VC-pur, la détection est vectorielle et l'arbitrage par score (somme des composantes),
départage par `source_node`. Pour CRDT-pur, repli LWW silencieux sur les clés non
fusionnables (conforme à la description de l'article).

### 5.8 Réseau simulé

`SimNetwork` : file d'événements (`heapq`) ordonnée par `(temps_livraison, séquence)`.
`send(src, dst, op)` planifie la livraison à `now + latency + jitter`, tirés par un
`random.Random(seed)`. Partition : ensemble de paires bloquées pendant un intervalle ;
les messages émis pendant la partition sont **mis en attente et livrés au rétablissement**
(anti-entropie simplifiée), ce qui garantit C3.

Diffusion : chaque écriture locale est envoyée à tous les pairs (diffusion directe, pas de
gossip) ; les livraisons dupliquées sont tolérées grâce à l'idempotence.

**Temps de service (décision de l'auteur, question 3 du relecteur).** Chaque nœud est modélisé
comme un serveur à file FIFO : un message livré à l'instant `t` est traité à
`max(t, fin_du_traitement_précédent)` et occupe le nœud pendant un temps de service constant
dépendant du type de traitement (`SERVICE_US` dans `config.py` : écriture locale,
application directe, résolution LWW, vectorielle, CRDT, règle métier). Ces constantes sont
**calibrées une fois** à partir des coûts CPU médians mesurés par `pytest`/un script de
calibration, puis figées dans la configuration ; la simulation reste ainsi déterministe. Le
temps de convergence simulé, le débit simulé et la colonne S5 deviennent comparables entre
configurations. L'article devra présenter cette hypothèse de modélisation dans la section
« Environnement expérimental ».

### 5.9 Charge de travail

`workload.py` : générateur déterministe. Paramètres par défaut : 100 000 opérations,
50 % lectures, 10 000 clés, Zipf θ = 0,99 (échantillonnage par table cumulative précalculée),
affectation des clés : 20 % type CRDT (moitié compteurs, moitié ensembles), 10 % avec règle
métier (type `reservation`), 70 % registres opaques (dont une fraction `causality_required`,
paramètre par défaut 25 %, mon choix, à exposer dans la config). Les opérations sont
réparties uniformément entre nœuds, émises à intervalle simulé régulier (débit cible
configurable), chaque nœud ayant 32 « clients » logiques.

**Attribution des types aux clés (décision de l'auteur, question 4 du relecteur) : aléatoire
uniforme**, indépendante du rang de Zipf. Un variant optionnel `hot_counters=True` concentre
les compteurs sur les clés les plus chaudes, réservé à une analyse de sensibilité ; il n'est
pas la charge de référence.

**Volume (mon choix, question 6)** : la charge par nœud est constante, comme dans l'article :
`ops_per_node = 100000 / 3` à N = 3, donc le total croît avec N. L'option `--quick` divise le
volume par 10 et ne fait qu'une répétition. Les scénarios S1 à S3 sont des charges
mono-type (respectivement compteurs seuls, registres opaques seuls, ensembles seuls) de
10 000 opérations sur 100 clés chaudes et 3 nœuds ; ils alimentent le CSV générique et
servent surtout de validation ciblée de chaque branche, sans tableau dédié dans l'article.

### 5.10 Métriques et sorties

`metrics.py` collecte par exécution : conflits détectés, pertes silencieuses, fusions,
signalés, inversions causales, répartition des stratégies, coût CPU de résolution par
stratégie (liste des durées, pour médiane et p95), octets de métadonnées par opération
répliquée (taille réelle de la sérialisation `struct`/JSON compact des champs `timestamp` +
`vector_clock` + identifiants), temps de convergence simulé (dernier événement d'écriture
→ instant où tous les nœuds exposent le même état), débit CPU.

**Répétitions et graines (mon choix, question 5)** : la répétition `r` utilise la graine
`base_seed + r`, **partagée par les quatre configurations**, de sorte que chaque stratégie
voit exactement la même séquence d'opérations à répétition égale, tout en donnant une
variance réelle entre répétitions. L'article dira « même graine par répétition » plutôt que
« même graine ». Le critère de reproductibilité exclut les colonnes de temps CPU.

Sorties : `results/<scenario>_<config>_<N>_<rep>.json` et un `results/summary.csv` agrégé
(moyenne et IC 95 % Student sur les répétitions). `export_latex.py` imprime les lignes des
tableaux de l'article.

### 5.11 Scénarios (section VII)

S1 compteur concurrent, S2 registre opaque, S3 ensemble partagé, S4 réservation arbitrée
(1 000 instances, mesure de correction sémantique = le membre fidélité l'emporte sur toutes
les répliques), S5 partition 3–2 pendant 30 s simulées sur 5 nœuds, plus la charge de
référence mixte (tous types) utilisée pour QE1 à QE3, et le balayage N ∈ {3, 8, 16, 32}.

## 6. Ce qui est laissé au constructeur

- Structure interne exacte des classes, nommage des fichiers de tests.
- Encodage précis des métadonnées pour le comptage d'octets, pourvu qu'il soit le même pour
  toutes les configurations et documenté dans `metrics.py`.
- Choix de l'échantillonneur Zipf (précalcul ou rejet), pourvu qu'il soit déterministe.
- Format exact des JSON de résultats.
- Débit cible de la charge simulée et durée simulée, pourvu que la charge de référence à
  3 nœuds produise un taux de conflits non nul et rapporté.

## 7. Critères de réussite

- `pytest` vert, y compris un test de convergence sur un cluster simulé de 8 nœuds avec
  partition et duplication de messages.
- `python -m experiments.run_experiments --quick` tourne en moins de 5 minutes et produit
  `results/summary.csv`.
- Deux exécutions avec la même graine produisent des fichiers identiques, hors colonnes de
  temps CPU.
- `export_latex.py` produit des lignes directement collables dans `main.tex`.
