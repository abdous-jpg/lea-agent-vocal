"""
Dimensionnement multi-restaurants de Léa : simulation Monte-Carlo parallèle.

Question : combien de restaurants une seule installation de Léa peut-elle servir
avant de perdre des appels, avec la limite d'appels simultanés de l'abonnement ?

Modèle
- N restaurants. Chacun reçoit un processus de Poisson non homogène (taux par plage).
  Les restaurants n'ont pas la même taille : multiplicateur lognormal (moyenne 1).
  La somme de processus de Poisson indépendants est un processus de Poisson :
  on simule directement le trafic cumulé, de taux M * facteur_jour * taux(t),
  avec M = somme des multiplicateurs.
- Facteur du jour de la semaine, commun à tous les restaurants (samedi plus chargé).
- Durée d'un appel : loi lognormale.
- Système à perte M/G/C/C. C = limite d'appels simultanés (avec burst : 3 x la limite).
  Les appels servis au-delà de la limite de base sont comptés à part (facturés double).

Une seule fonction simule une journée. Elle est compilée trois fois à partir du même
code source : Python pur (référence), Numba CPU (multithread) et Numba CUDA (GPU).
Le générateur aléatoire (xorshift64*, une graine par journée) est le même partout :
le résultat ne dépend ni du nombre de cœurs ni de la machine.
"""
import math
import os
import time

import numpy as np

try:
    from numba import cuda
except ImportError:
    cuda = None

# ---------------------------------------------------------------- hypothèses
HYP = {
    # plages horaires (début, fin, appels par heure pour un restaurant moyen)
    "plages": [(10.0, 17.5, 1.0), (17.5, 23.0, 1.5), (23.0, 25.0, 0.3)],
    # facteur de charge : mardi, mercredi, jeudi, vendredi, samedi
    "facteurs_jour": [0.7, 0.8, 0.9, 1.3, 1.5],
    "duree_moy_min": 3.0,   # durée moyenne d'un appel (minutes)
    "duree_cv": 0.5,        # coefficient de variation de la durée
    "taille_cv": 0.5,       # dispersion de la taille des restaurants
}
MAXC = 128                  # limite maximale de lignes (taille du tableau sur GPU)
NSORTIES = 5                # offerts, perdus, servis en burst, offerts au service, perdus au service


def erlang_b(charge, c):
    """Probabilité de blocage M/G/c/c (formule d'Erlang B, récurrente)."""
    b = 1.0
    for k in range(1, c + 1):
        b = charge * b / (k + charge * b)
    return b


def parametres(n_restos, c_base, burst=False, graine=2026, plages=None, facteurs=None):
    """Tableaux passés aux noyaux de calcul."""
    rng = np.random.default_rng(graine)
    cv = HYP["taille_cv"]
    s2 = math.log(1 + cv ** 2)
    mult = rng.lognormal(-s2 / 2, math.sqrt(s2), n_restos)
    plages = HYP["plages"] if plages is None else plages
    facteurs = HYP["facteurs_jour"] if facteurs is None else facteurs
    m = HYP["duree_moy_min"] / 60.0
    d2 = math.log(1 + HYP["duree_cv"] ** 2)
    return dict(
        M=float(mult.sum()),
        debuts=np.array([p[0] for p in plages]),
        fins=np.array([p[1] for p in plages]),
        taux=np.array([p[2] for p in plages]),
        facteurs=np.array(facteurs, dtype=np.float64),
        mu=math.log(m) - d2 / 2,
        sigma=math.sqrt(d2),
        c_base=int(c_base),
        C=int(3 * c_base if burst else c_base),
        graine=int(graine),
    )


# ------------------------------------------------- noyau commun (une journée)
def construire(jit, alloc=None, F=np.float64):
    """Compile le même code source avec un décorateur donné.
    jit : identité (Python pur), numba.njit (CPU) ou cuda.jit(device=True) (GPU)
    F   : type des réels, np.float64 (par défaut) ou np.float32 (GPU rapide)."""
    U64 = np.uint64
    C1, C2, C3 = U64(0x9E3779B97F4A7C15), U64(0xBF58476D1CE4E5B9), U64(0x94D049BB133111EB)
    MULT = U64(0x2545F4914F6CDD1D)
    S12, S25, S27, S30, S31, S11 = U64(12), U64(25), U64(27), U64(30), U64(31), U64(11)
    INV53 = F(1.0 / 9007199254740992.0)
    MOINS2, DEUXPI, MOINS1, ZERO = F(-2.0), F(6.283185307179586), F(-1.0), F(0.0)

    @jit
    def graine_jour(graine, jour, etat):
        # splitmix64 : une graine indépendante par journée
        z = U64(graine) + U64(jour + 1) * C1
        z = (z ^ (z >> S30)) * C2
        z = (z ^ (z >> S27)) * C3
        z = z ^ (z >> S31)
        if z == U64(0):
            z = C1
        etat[0] = z

    @jit
    def uniforme(etat):
        # xorshift64* ; renvoie un réel dans ]0, 1]
        x = etat[0]
        x = x ^ (x >> S12)
        x = x ^ (x << S25)
        x = x ^ (x >> S27)
        etat[0] = x
        return F(float((x * MULT) >> S11)) * INV53 + INV53

    @jit
    def simuler_jour(jour, M, debuts, fins, taux, facteurs, mu, sigma,
                     c_base, C, graine, fins_lignes, etat, sortie, i):
        graine_jour(graine, jour, etat)
        f = facteurs[jour % facteurs.shape[0]]
        for k in range(C):
            fins_lignes[k] = MOINS1
        offerts = 0
        perdus = 0
        burst = 0
        off_service = 0
        perdus_service = 0
        for p in range(debuts.shape[0]):
            lam = M * f * taux[p]
            if lam <= ZERO:
                continue
            t = debuts[p]
            while True:
                t += -math.log(uniforme(etat)) / lam      # arrivée suivante
                if t >= fins[p]:
                    break
                # durée lognormale (Box-Muller)
                u1 = uniforme(etat)
                u2 = uniforme(etat)
                z = math.sqrt(MOINS2 * math.log(u1)) * math.cos(DEUXPI * u2)
                d = math.exp(mu + sigma * z)
                # ligne qui se libère le plus tôt, et nombre de lignes occupées
                kmin = 0
                occupees = 0
                for k in range(C):
                    if fins_lignes[k] > t:
                        occupees += 1
                    if fins_lignes[k] < fins_lignes[kmin]:
                        kmin = k
                offerts += 1
                if p == 1:
                    off_service += 1
                if fins_lignes[kmin] <= t:
                    fins_lignes[kmin] = t + d
                    if occupees >= c_base:
                        burst += 1
                else:
                    perdus += 1
                    if p == 1:
                        perdus_service += 1
        sortie[i, 0] = offerts
        sortie[i, 1] = perdus
        sortie[i, 2] = burst
        sortie[i, 3] = off_service
        sortie[i, 4] = perdus_service

    return simuler_jour


# ------------------------------------------------------- 1. Python pur
_jour_py = construire(lambda f: f, None)


def simuler_python(P, jours, premier=0):
    sortie = np.zeros((jours, NSORTIES), dtype=np.int64)
    lignes = np.empty(P["C"])
    etat = np.zeros(1, dtype=np.uint64)
    with np.errstate(over="ignore"):
        for i in range(jours):
            _jour_py(premier + i, P["M"], P["debuts"], P["fins"], P["taux"], P["facteurs"],
                     P["mu"], P["sigma"], P["c_base"], P["C"], P["graine"],
                     lignes, etat, sortie, i)
    return sortie


# ------------------------------------------------------- 2. NumPy vectorisé
def simuler_numpy(P, jours, premier=0):
    """Toutes les journées avancent ensemble : boucle sur le rang de l'appel,
    opérations vectorielles sur les journées. Autre générateur (NumPy) :
    résultats statistiquement équivalents, pas identiques."""
    rng = np.random.default_rng([P["graine"], premier])
    idx = np.arange(premier, premier + jours)
    f = P["facteurs"][idx % len(P["facteurs"])]
    blocs, plage_de = [], []
    for p in range(len(P["taux"])):
        lam = P["M"] * f * P["taux"][p]
        n = rng.poisson(lam * (P["fins"][p] - P["debuts"][p]))
        nmax = int(n.max()) if jours else 0
        t = rng.uniform(P["debuts"][p], P["fins"][p], (jours, nmax))
        t[np.arange(nmax)[None, :] >= n[:, None]] = np.inf
        blocs.append(t)
        plage_de.append(np.full(nmax, p))
    T = np.concatenate(blocs, axis=1)
    pl = np.broadcast_to(np.concatenate(plage_de), T.shape)
    ordre = np.argsort(T, axis=1)
    T = np.take_along_axis(T, ordre, axis=1)
    pl = np.take_along_axis(pl, ordre, axis=1)
    D = rng.lognormal(P["mu"], P["sigma"], T.shape)
    lignes = np.full((jours, P["C"]), -1.0)
    sortie = np.zeros((jours, NSORTIES), dtype=np.int64)
    lig = np.arange(jours)
    for k in range(T.shape[1]):
        t = T[:, k]
        valide = np.isfinite(t)
        if not valide.any():
            break
        kmin = lignes.argmin(axis=1)
        libre = lignes[lig, kmin] <= t
        occ = (lignes > t[:, None]).sum(axis=1)
        ok = valide & libre
        lignes[lig[ok], kmin[ok]] = t[ok] + D[ok, k]
        service = valide & (pl[:, k] == 1)
        sortie[:, 0] += valide
        sortie[:, 1] += valide & ~libre
        sortie[:, 2] += ok & (occ >= P["c_base"])
        sortie[:, 3] += service
        sortie[:, 4] += service & ~libre
    return sortie


# ------------------------------------------------------- 3. Numba CPU
_numba_cache = {}


def _noyaux_numba():
    if "lot" not in _numba_cache:
        from numba import njit, prange
        jour = construire(njit, None)

        @njit(parallel=True)
        def lot(premier, jours, M, debuts, fins, taux, facteurs, mu, sigma, c_base, C, graine):
            sortie = np.zeros((jours, NSORTIES), dtype=np.int64)
            for i in prange(jours):
                lignes = np.empty(C)
                etat = np.zeros(1, dtype=np.uint64)
                jour(premier + i, M, debuts, fins, taux, facteurs, mu, sigma,
                     c_base, C, graine, lignes, etat, sortie, i)
            return sortie

        _numba_cache["lot"] = lot
    return _numba_cache["lot"]


def simuler_numba(P, jours, premier=0, threads=None, morceau=0):
    """morceau = 0 : découpage statique (chaque thread reçoit une part égale).
    morceau = k > 0 : distribution dynamique par paquets de k journées,
    utile quand les cœurs n'ont pas la même vitesse (cœurs performance / efficacité)."""
    import numba
    lot = _noyaux_numba()
    if threads:
        numba.set_num_threads(threads)
    numba.set_parallel_chunksize(morceau)
    return lot(premier, jours, P["M"], P["debuts"], P["fins"], P["taux"], P["facteurs"],
               P["mu"], P["sigma"], P["c_base"], P["C"], P["graine"])


# ------------------------------------------------------- 4. multiprocessing
def _travail(args):
    P, premier, jours = args
    import numba
    numba.set_num_threads(1)
    return simuler_numba(P, jours, premier)


def simuler_processus(P, jours, processus):
    from multiprocessing import get_context
    morceaux = np.array_split(np.arange(jours), processus)
    taches = [(P, int(m[0]), len(m)) for m in morceaux if len(m)]
    with get_context("spawn").Pool(processus) as pool:
        return np.concatenate(pool.map(_travail, taches))


# ------------------------------------------------------- 5. GPU (Numba CUDA)
def _noyau_gpu(C, fp32):
    """Un noyau compilé par (taille du tableau des lignes, précision)."""
    cle = ("gpu", C, fp32)
    if cle not in _numba_cache:
        F = np.float32 if fp32 else np.float64
        jour = construire(cuda.jit(device=True), F=F)

        @cuda.jit
        def noyau(ordre, premier, M, debuts, fins, taux, facteurs, mu, sigma,
                  c_base, Cr, graine, sortie):
            i = cuda.grid(1)
            if i < ordre.shape[0]:
                lignes = cuda.local.array(C, dtype=F)
                etat = cuda.local.array(1, dtype=np.uint64)
                j = ordre[i]
                jour(j, M, debuts, fins, taux, facteurs, mu, sigma,
                     c_base, Cr, graine, lignes, etat, sortie, j - premier)

        _numba_cache[cle] = noyau
    return _numba_cache[cle]


def simuler_gpu(P, jours, premier=0, threads_par_bloc=128, trier=False, taille_exacte=False, fp32=False):
    """trier         : les threads d'un même warp simulent le même jour de la semaine
                       (charge semblable, moins de divergence).
    taille_exacte : tableau des lignes de taille C au lieu de MAXC (moins de mémoire locale).
    fp32          : calcul en simple précision (le T4 est 32 fois plus lent en double).
    Les deux premières options ne changent pas le résultat. fp32 le change un peu."""
    assert P["C"] <= MAXC
    C = P["C"] if taille_exacte else MAXC
    noyau = _noyau_gpu(C, fp32)
    F = np.float32 if fp32 else np.float64
    idx = np.arange(premier, premier + jours, dtype=np.int64)
    if trier:
        idx = idx[np.argsort(idx % len(P["facteurs"]), kind="stable")]
    d = {k: cuda.to_device(P[k].astype(F)) for k in ("debuts", "fins", "taux", "facteurs")}
    sortie = cuda.device_array((jours, NSORTIES), dtype=np.int64)
    blocs = (jours + threads_par_bloc - 1) // threads_par_bloc
    noyau[blocs, threads_par_bloc](cuda.to_device(idx), premier, F(P["M"]), d["debuts"], d["fins"],
                                   d["taux"], d["facteurs"], F(P["mu"]), F(P["sigma"]),
                                   P["c_base"], P["C"], P["graine"], sortie)
    cuda.synchronize()
    return sortie.copy_to_host()


def simuler_multi_gpu(P, jours, **options):
    """Répartit les journées entre tous les GPU visibles (deux T4 sur Kaggle)."""
    n = len(cuda.gpus)
    morceaux = np.array_split(np.arange(jours), n)
    resultats = [None] * n
    import threading

    def travail(g, m):
        with cuda.gpus[g]:
            resultats[g] = simuler_gpu(P, len(m), premier=int(m[0]), **options)

    fils = [threading.Thread(target=travail, args=(g, m)) for g, m in enumerate(morceaux) if len(m)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    return np.concatenate([r for r in resultats if r is not None])


# ------------------------------------------------------- résumé
def resumer(sortie):
    s = sortie.sum(axis=0)
    return dict(
        appels=int(s[0]),
        blocage=s[1] / max(s[0], 1),
        burst=s[2] / max(s[0], 1),
        blocage_service=s[4] / max(s[3], 1),
        pire_jour=float((sortie[:, 1] / np.maximum(sortie[:, 0], 1)).max()),
    )


def chrono(f, *a, **k):
    t0 = time.perf_counter()
    r = f(*a, **k)
    return r, time.perf_counter() - t0
