# Léa multi-restaurants : simulation Monte-Carlo parallèle

Léa est un agent vocal qui prend les réservations d'un restaurant. Ce dossier répond à une question de dimensionnement : **combien de restaurants une seule installation peut-elle servir avant de perdre des appels ?** La plateforme vocale limite le nombre d'appels simultanés selon l'abonnement (10, 20 ou 30, et jusqu'à 3 fois plus en « burst », facturé double).

## Modèle

- N restaurants de tailles différentes (multiplicateur lognormal). Chacun reçoit un processus de Poisson non homogène par plage horaire. La somme de processus de Poisson indépendants est un processus de Poisson : on simule directement le trafic cumulé.
- Facteur du jour de la semaine commun à tous (le samedi est plus chargé) : c'est lui qui crée les pics simultanés.
- Durée d'appel lognormale (moyenne 3 min).
- Système à perte M/G/C/C. Validation contre la formule d'Erlang B (écart inférieur à 0,001).

Toutes les hypothèses sont dans `HYP`, en haut de `lea_hpc.py`.

## Une fonction, quatre cibles

La journée simulée est écrite une seule fois (`construire`) et compilée pour :

| Version | Parallélisme |
|---|---|
| Python pur | aucun (référence) |
| NumPy | vectorisé sur les journées |
| Numba CPU | threads (`prange`), une journée par itération |
| Numba CUDA | un thread GPU par journée |
| MPI (`mpi_lea.py`) | processus, réduction finale avec `Reduce` |

Le générateur aléatoire (xorshift64*, une graine splitmix64 par journée) est le même partout. Le résultat ne dépend donc ni du nombre de threads, ni du nombre de processus MPI, ni de la machine. C'est vérifié : Python = Numba 1 thread = Numba N threads = MPI.

## Lancer

```bash
pip install -r requirements.txt
python bench.py --rapide        # vérification en une minute
python bench.py                 # mesures complètes, 5 à 10 minutes
python figure.py                # redessine la figure à partir du JSON, sans recalculer
mpiexec -n 4 python mpi_lea.py 300 20 40000
```

`bench.py` écrit `resultats_hpc.json` et `resultats_hpc.png` : accélération des versions, scalabilité forte avec ajustement d'Amdahl, scalabilité faible, et nombre maximal de restaurants par abonnement.

Les notebooks GPU (dossier `notebooks/`) tournent sur Kaggle (accélérateur GPU T4 ou P100).

Si plusieurs MPI sont installés (Open MPI de Homebrew et MPICH de pip, par exemple), lancer avec le `mpiexec` de la bibliothèque qu'utilise mpi4py. Sinon l'initialisation échoue avec « unsupported PMI version PMIx ». Avec MPICH installé par pip : `$(dirname $(which python))/mpiexec.hydra`.

## Notebooks Kaggle (GPU)

- `notebooks/01_cpu_contre_gpu.ipynb` : résultats identiques CPU et GPU, taille des blocs, CPU contre GPU selon la taille du problème, intervalles de confiance sur un million de journées.
- `notebooks/02_optimisation_gpu.ipynb` : quatre optimisations mesurées une par une (jours regroupés par warp, tableau à la taille exacte, simple précision, deux GPU).

Les deux sont enregistrés avec leurs sorties, exécutés sur 2 × Tesla T4.

## Résultats

- `resultats/resultats_hpc.json` et `.png` : bench complet sur Mac (4 cœurs performance + 4 efficacité).
- `resultats/resultats_mpi_mac.txt` : MPI de 1 à 8 processus.
- `resultats/gpu_optim.png`, `resultats/cpu_gpu.png` : figures des notebooks.

Options GPU de `simuler_gpu` : `trier=True` (jours de même type dans un warp), `taille_exacte=True`, `fp32=True`. `simuler_multi_gpu` répartit les journées entre les GPU visibles.
