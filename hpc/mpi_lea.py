"""
Version MPI : les journées sont réparties entre les processus MPI,
chaque processus calcule son morceau avec Numba, puis on additionne (Reduce).

Sur le Mac :      mpirun -n 4 python mpi_lea.py 300 20 40000
Sur un cluster :  srun -n 64 python mpi_lea.py 300 20 4000000
Arguments : nombre de restaurants, limite de lignes, nombre de journées.
"""
import sys
import time

import numpy as np
from mpi4py import MPI

from lea_hpc import erlang_b, parametres, resumer, simuler_numba

comm = MPI.COMM_WORLD
rang, taille = comm.Get_rank(), comm.Get_size()

n_restos = int(sys.argv[1]) if len(sys.argv) > 1 else 300
c = int(sys.argv[2]) if len(sys.argv) > 2 else 20
jours = int(sys.argv[3]) if len(sys.argv) > 3 else 40000

P = parametres(n_restos, c)
# découpage en blocs contigus : chaque journée a sa graine, le résultat ne dépend
# donc pas du nombre de processus
morceau = np.array_split(np.arange(jours), taille)[rang]
simuler_numba(P, 2, threads=1)            # compilation hors chrono

comm.Barrier()
t0 = MPI.Wtime()
local = simuler_numba(P, len(morceau), premier=int(morceau[0]), threads=1) if len(morceau) else np.zeros((0, 5), np.int64)
somme_locale = local.sum(axis=0)
t_calcul = MPI.Wtime() - t0
somme = np.zeros_like(somme_locale)
comm.Reduce(somme_locale, somme, op=MPI.SUM, root=0)
t_max = comm.reduce(t_calcul, op=MPI.MAX, root=0)
t_min = comm.reduce(t_calcul, op=MPI.MIN, root=0)
comm.Barrier()
t_total = MPI.Wtime() - t0

if rang == 0:
    s = somme
    print(f"{taille} processus MPI | {n_restos} restaurants | {c} lignes | {jours} journées")
    print(f"appels simulés : {s[0]:,}".replace(",", " "))
    print(f"appels perdus pendant le service : {100 * s[4] / s[3]:.3f} %")
    print(f"temps total : {t_total:.2f} s | calcul le plus long : {t_max:.2f} s | "
          f"le plus court : {t_min:.2f} s | déséquilibre : {100 * (t_max - t_min) / t_max:.1f} %")
