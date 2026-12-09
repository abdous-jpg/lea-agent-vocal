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
pip install numba matplotlib mpi4py mpich
python bench.py --rapide        # vérification en une minute
python bench.py                 # mesures complètes, 5 à 10 minutes
mpirun -n 4 python mpi_lea.py 300 20 40000
```

`bench.py` écrit `resultats_hpc.json` et `resultats_hpc.png` : accélération des versions, scalabilité forte avec ajustement d'Amdahl, scalabilité faible, et nombre maximal de restaurants par abonnement.

Les notebooks GPU (dossier `notebooks/`) tournent sur Kaggle (accélérateur GPU T4 ou P100).
