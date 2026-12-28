<p align="center">
  <img src="logo/ucad.jpeg" alt="Université Cheikh Anta Diop de Dakar" height="110">
  &nbsp;&nbsp;&nbsp;&nbsp;
  <img src="logo/edmi.jpeg" alt="École doctorale Mathématiques et Informatique (EDMI)" height="110">
</p>

<p align="center"><b>Français</b> · <a href="README.en.md">English</a></p>

# Framework de réplication multi-maître avec stratégie hybride de résolution de conflits

Version française de l'article d'Ousmane Sankhare, accompagnée du prototype
Python qui produit les mesures présentées.

## Résumé

La réplication multi-maître permet de poursuivre les écritures sur plusieurs
répliques, au prix de conflits lorsque des modifications sont concurrentes.
L'article étudie un mécanisme qui choisit une méthode de résolution selon les
propriétés de la donnée et les exigences de l'application. Il combine règles
métiers, types de données répliqués sans conflit (CRDT), information causale
et horodatage. Un prototype évalué par simulation à événements discrets
compare ce mécanisme à trois configurations à stratégie dominante unique
(LWW, horloges vectorielles, CRDT).

Les conclusions portent sur les scénarios simulés et dépendent des règles
déclarées pour les clés.

## Contenu du dépôt

| Chemin | Contenu |
|---|---|
| `main.tex` | Source de l'article |
| `Framework de réplication multi-maître avec stratégie hybride de résolution de conflits.pdf` | Article compilé |
| `logo/` | Logos de l'UCAD et de l'EDMI |
| `arima/` | Même article au format de la revue ARIMA (`article-arima.tex`, `article-arima.pdf`, classe et logos de la revue) |
| `rapport_verification.md` | Vérification scientifique : cohérence entre l'article et le code, campagnes, tests, limites des garanties, références consultées |
| `correction article.txt` | Décision et avis reçus pour la soumission précédente |
| `main_avant_revision.tex`, `main_avant_revision.pdf` | Version longue antérieure à la révision |
| `plan.tex`, `mail_encadreur.md` | Documents de travail |
| `prototype/` | Simulateur, expériences, résultats et tests |
| `prototype.zip` | Archive du dossier `prototype/`, sans environnement virtuel ni caches |

## Compiler l'article

    pdflatex main.tex
    pdflatex main.tex

La bibliographie est incluse dans `main.tex`. Deux passes suffisent pour
résoudre les références croisées. La compilation produit `main.pdf`, que le
dépôt ignore ; le PDF suivi est une copie renommée avec le titre de l'article.

## Prototype

Le prototype n'utilise que la bibliothèque standard de Python (3.10 ou plus
récent). Seul `pytest` est nécessaire pour exécuter les tests. Sa structure
est décrite dans `prototype/README.md`.

### Interface graphique

    cd prototype
    python interface.py

La fenêtre simule des ventes concurrentes d'un même article sur plusieurs
nœuds. Elle compare le stock final de chaque réplique au stock attendu, pour
un mode de résolution ou pour les quatre, avec ou sans partition réseau.
Elle utilise Tkinter, fourni avec Python sous Windows.

![Fenêtre de l'interface après une simulation des quatre modes à trois nœuds](prototype/assets/capture-interface.png)

Dans cet exemple, trois nœuds vendent chacun cinq articles sur un stock
initial de 20. Les modes CRDT et hybride retrouvent le stock attendu de 5 ;
les modes LWW et horloges vectorielles affichent 15.

![Fenêtre de l'interface avec la partition activée](prototype/assets/capture-interface-partition.png)

Ici, huit nœuds vendent chacun vingt articles sur un stock initial de 165,
avec la case « Partition : isoler le nœud 0 » cochée. Les modes CRDT et
hybride retrouvent le stock attendu de 5 sur les huit nœuds ; les modes LWW
et horloges vectorielles affichent 145. Sans partition, les stocks finaux
sont les mêmes.

### Tests

    cd prototype
    python -m pytest -q

### Reproduire les campagnes de l'article

Depuis le dossier `prototype` :

    python -m experiments.run_experiments --scenarios reference,s1,s2,s3,s4,s5 --sizes 3 --reps 5 --out results/verification_current
    python -m experiments.run_experiments --scenarios scale --sizes 8,16 --ops-per-node 3334 --reps 5 --out results/verification_scale_current

Chaque dossier de résultats contient un fichier JSON par exécution et un
résumé `summary.csv`. Les résultats utilisés dans l'article sont fournis dans
`prototype/results/verification_current` (120 exécutions à 3 nœuds) et
`prototype/results/verification_scale_current` (40 exécutions à 8 et 16 nœuds).

### Validation locale multiprocessus

    python -m experiments.local_process_validation --reps 3 --nodes 3 --writes 60 --interval-ms 1 --out results/local_process_validation.json

Ce banc exécute le prototype dans trois processus reliés par des files
locales. Il ne teste ni réseau physique, ni persistance, ni panne.

## Portée et limites

- Les tableaux de l'article proviennent de la diffusion directe. Le mode de
  propagation par anti-entropie présent dans le prototype a été ajouté
  ensuite et n'a pas servi à les calculer.
- Les tests de convergence et les vérifications des lois algébriques des CRDT
  couvrent des espaces finis. Ils ne constituent pas une preuve pour tout
  historique d'exécution.
- La convergence ne garantit pas la préservation d'invariants métier.

Le détail figure dans `rapport_verification.md`.
