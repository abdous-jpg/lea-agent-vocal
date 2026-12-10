# Léa : agent vocal de réservation pour restaurants

Le soir, en plein service, personne ne peut décrocher le téléphone du restaurant. Les clients raccrochent et réservent ailleurs. Léa répond à leur place : elle prend la réservation, vérifie la date, respecte les règles de la maison et inscrit tout dans un Google Sheet.

Je travaille le soir aux Brunettes, un bar à tapas de Perpignan, d'où l'idée. Je suis en Master 2 CHPS (Calcul Haute Performance et Simulation) à l'Université de Perpignan. Le projet a donc deux faces :

1. **L'agent** : un produit qui marche, évalué comme un système, avec des tests et des intervalles de confiance.
2. **La simulation** : un modèle de files d'attente pour dimensionner l'installation, accéléré jusqu'à ×304 sur GPU.

Le restaurant a donné son accord pour apparaître dans le projet. Les numéros de téléphone et les valeurs métier (capacité, horaires de test) sont des valeurs de simulation.

## Architecture

```mermaid
flowchart LR
    A[Client au téléphone] --> B[Léa<br/>ElevenLabs Agents<br/>LLM GLM 5.2]
    B -- verifier_date --> C[n8n<br/>code JavaScript<br/>jours fériés, Pâques]
    B -- enregistrer_reservation --> D[n8n<br/>capacité + anti-doublon]
    D --> E[(Google Sheet)]
    B -- transfert --> F[Responsable]
```

| Brique | Outil | Rôle |
|---|---|---|
| Agent vocal | ElevenLabs Agents | Comprend l'appelant, applique les règles, parle |
| Modèle de langage | GLM 5.2 | Le raisonnement de Léa, latence sous la seconde |
| `verifier_date` | webhook n8n | Vrai jour de la semaine, jours fériés, ouverture |
| `enregistrer_reservation` | webhook n8n | Capacité de 100 couverts, détection des doublons, écriture |
| Stockage | Google Sheets | Une ligne par réservation |
| Sécurité | en-tête secret | Les webhooks refusent toute requête sans la clé |

Pourquoi un outil pour les dates : les modèles de langage se trompent sur les jours de la semaine (« mardi 19 décembre » alors que c'est un samedi). Le calcul est confié à du code, jamais au modèle.

## Évaluation de l'agent

Un banc de 15 scénarios joués par un client simulé, notés sur des critères écrits à l'avance : réservation simple, jour fermé, heure impossible, groupes, numéro incomplet, deux réservations dans un appel, tentative de manipulation, questions au milieu d'une réservation. Détails dans [`evaluation/banc_essai.md`](evaluation/banc_essai.md).

| Mesure | Résultat |
|---|---|
| Tests 01 à 10, 3 passes | 30 réussites sur 30 |
| Intervalle de confiance à 95 % (Clopper-Pearson) | 88,4 % à 100 % |
| GLM 5.2 contre DeepSeek Flash 4.1 | même réussite, DeepSeek 21 % moins cher |
| Latence du modèle par tour | 130 à 600 ms en général |

Les tests ont trouvé de vrais bugs, corrigés puis vérifiés : un jour calculé de tête, une réservation acceptée à 23 h, un menu « classique » inventé pour une table à la carte, une même réservation enregistrée quatre fois.

## Dimensionnement et calcul haute performance

**Question** : combien de restaurants une seule installation peut-elle servir ? La plateforme vocale limite le nombre d'appels simultanés selon l'abonnement (10, 20 ou 30).

**Modèle** : trafic cumulé de N restaurants (processus de Poisson non homogène, tailles de restaurants lognormales, samedi plus chargé), appels de durée lognormale, système à perte M/G/C/C. Validé contre la formule d'Erlang B à 0,001 près.

| Abonnement | Restaurants servis (moins de 1 % d'appels perdus pendant le service) |
|---|---|
| 10 appels simultanés | 40 |
| 20 appels simultanés | 110 |
| 30 appels simultanés | 190 |

Le « burst » (dépassement facturé double) multiplie la capacité par 4 environ, mais 70 à 80 % des appels passent alors au tarif double : mieux vaut changer d'abonnement.

**Une seule fonction, compilée pour quatre cibles.** La journée simulée est écrite une fois, puis compilée en Python pur, en Numba CPU multithread et en Numba CUDA. La version MPI répartit les journées entre processus. Le générateur aléatoire (une graine par journée) est le même partout : Python, CPU, MPI et GPU donnent **exactement** les mêmes résultats, quel que soit le nombre de cœurs.

| Version (300 restaurants) | Accélération |
|---|---|
| Python pur | ×1 |
| NumPy vectorisé | ×19 |
| Numba, 1 cœur | ×51 |
| Numba, 8 cœurs (Mac Apple Silicon) | ×283 |

**Scalabilité sur un Mac à 4 cœurs performance et 4 cœurs efficacité** : ×3,74 sur 4 cœurs, ×5,98 sur 8. Un modèle à deux vitesses (4 cœurs + 0,51 × cœurs efficacité) décrit la courbe : un cœur efficacité vaut la moitié d'un cœur performance. Une hypothèse de déséquilibre de charge a été testée (ordonnancement dynamique) et rejetée par la mesure.

**MPI sur le même Mac** (40 000 journées, 215 452 546 appels simulés), deux séries lancées à quelques minutes d'écart :

| Processus | Série 1 | Série 2 | Threads Numba, pour comparer |
|---|---|---|---|
| 1 | 31,4 s | 33,5 s | 31,5 s |
| 2 | 16,2 s (×1,94) | 16,2 s (×2,07) | 15,7 s (×2,01) |
| 4 | 9,3 s (×3,38) | 11,2 s (×2,98) | 8,4 s (×3,74) |
| 6 | 7,0 s (×4,50) | 8,2 s (×4,10) | 6,2 s (×5,11) |
| 8 | 6,4 s (×4,95) | 6,4 s (×5,23) | 5,3 s (×5,98) |

Le nombre d'appels et la part des appels perdus (29,803 %) sont identiques de 1 à 8 processus. Le déséquilibre entre processus reste sous 3,4 % alors que les cœurs efficacité sont deux fois plus lents : macOS déplace les processus d'un type de cœur à l'autre.

Une même mesure varie jusqu'à 20 % d'une série à l'autre (9,3 s contre 11,2 s sur 4 processus) sur un ordinateur portable. L'écart entre MPI et threads est du même ordre : il faudrait répéter chaque mesure et prendre la médiane pour conclure.

Sur une machine qui a plusieurs MPI (par exemple Open MPI de Homebrew et MPICH de pip), il faut lancer avec le `mpiexec` de la bibliothèque utilisée par mpi4py, sinon l'initialisation échoue.

![Résultats HPC](hpc/resultats/resultats_hpc.png)

**Optimisation GPU** (Kaggle, 2 × Tesla T4, 400 000 journées, comparé aux 4 cœurs CPU de la machine) :

| Étape | Temps | Accélération |
|---|---|---|
| GPU de base | 5,10 s | ×21 |
| + jours de même type regroupés par warp (moins de divergence) | 3,73 s | ×29 |
| + tableau de travail à la taille exacte | 3,76 s | ×29, aucun gain |
| + simple précision | 0,59 s | ×186 |
| + deux GPU | 0,36 s | ×304 |

![Optimisation GPU](hpc/resultats/gpu_optim.png)

La simple précision ne change pas les statistiques (0,398 %, 0,610 %, 0,971 % d'appels perdus, ±0,001 %, en simple comme en double). Le million de journées par point sert à trancher près du seuil de 1 %.

## Contenu du dépôt

| Dossier | Contenu |
|---|---|
| `agent/` | prompt système, outils, questionnaire à faire remplir par chaque restaurateur |
| `n8n/` | les deux workflows exportés (sans identifiants) et leur code JavaScript |
| `evaluation/` | les 15 scénarios de test, les résultats, la comparaison des modèles |
| `simulation/` | première simulation Monte-Carlo pour un restaurant (gain en réservations) |
| `hpc/` | simulation multi-restaurants : Python, NumPy, Numba, MPI, CUDA, banc de mesure, notebooks Kaggle |

## Lancer la partie calcul

```bash
cd hpc
pip install -r requirements.txt
python bench.py --rapide        # vérification en une minute
python bench.py                 # mesures complètes
mpiexec -n 4 python mpi_lea.py 300 20 40000   # le mpiexec de la même bibliothèque que mpi4py
```

Les notebooks GPU tournent sur Kaggle avec l'accélérateur GPU T4.

## Remettre l'agent en route

1. Importer les deux fichiers de `n8n/` (Import from File), créer un identifiant « Header Auth » avec une clé secrète, relier le Google Sheet.
2. Créer l'agent ElevenLabs, coller `agent/prompt_systeme.md`, déclarer les outils décrits dans `agent/outils.md` avec la même clé en en-tête.
3. Remplir le questionnaire de `agent/questionnaire_restaurateur.md` et adapter le prompt.

Aucune clé, URL de webhook ni donnée client ne se trouve dans ce dépôt.

## Auteur

Abdou Sakirou Salifou, Master 2 CHPS, Université de Perpignan Via Domitia.
