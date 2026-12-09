"""
Simulation Monte Carlo des appels entrants d'un restaurant
avec et sans agent vocal (Léa).

Modèle :
- Arrivées d'appels : processus de Poisson non homogène (taux par plage horaire).
- Sans Léa : une seule ligne ; un appel est décroché avec une probabilité
  qui dépend de la plage (resto fermé, service, fin de soirée) et si la ligne est libre.
- Avec Léa : système à perte M/G/c/c (c lignes simultanées). Un appel est perdu
  seulement si les c lignes sont occupées. Validation par la formule d'Erlang B.
- Un appel décroché devient une réservation avec une probabilité q ;
  taille du groupe et ticket moyen donnent le chiffre d'affaires récupéré.
- Parallélisation du Monte Carlo avec multiprocessing (mesure d'accélération).

Toutes les hypothèses sont dans HYP : à remplacer par les vraies valeurs du resto.
"""
import heapq
import math
import time
from multiprocessing import Pool

import numpy as np

HYP = {
    # plages horaires (heure début, heure fin, appels par heure, proba de décrocher sans Léa)
    "plages": [
        (10.0, 17.5, 1.0, 0.0),   # journée, resto fermé : personne ne décroche
        (17.5, 23.0, 1.5, 0.5),   # service : l'équipe décroche une fois sur deux
        (23.0, 25.0, 0.3, 0.3),   # fin de soirée (jusqu'à 1 h)
    ],
    "duree_moy_min": 3.0,          # durée moyenne d'un appel (minutes)
    "duree_cv": 0.5,               # coefficient de variation de la durée (loi lognormale)
    "proba_reservation": 0.5,      # part des appels décrochés qui finissent en réservation
    "proba_rappel": 0.5,           # part des clients sans réponse qui rappellent ou réservent autrement
    "taille_groupe": ([2, 3, 4, 5, 6, 8, 10], [0.35, 0.15, 0.25, 0.10, 0.08, 0.05, 0.02]),
    "ticket_par_personne": 25.0,   # euros
    "jours_par_mois": 30,
}


def erlang_b(charge, c):
    """Probabilité de blocage d'un système M/G/c/c (formule d'Erlang B, récurrente)."""
    b = 1.0
    for k in range(1, c + 1):
        b = charge * b / (k + charge * b)
    return b


def tirer_appels(rng):
    """Instants d'arrivée (en heures) et proba de décrocher sans Léa, pour une journée."""
    instants, p_dec = [], []
    for debut, fin, taux, p in HYP["plages"]:
        n = rng.poisson(taux * (fin - debut))
        t = np.sort(rng.uniform(debut, fin, n))
        instants.append(t)
        p_dec.append(np.full(n, p))
    t = np.concatenate(instants)
    p = np.concatenate(p_dec)
    ordre = np.argsort(t)
    return t[ordre], p[ordre]


def tirer_durees(rng, n):
    m, cv = HYP["duree_moy_min"] / 60.0, HYP["duree_cv"]
    s2 = math.log(1 + cv ** 2)
    return rng.lognormal(math.log(m) - s2 / 2, math.sqrt(s2), n)


def servir(arrivees, durees, c, accepte=None):
    """File à perte : renvoie un masque des appels servis avec c lignes."""
    fins = []  # tas des heures de fin des appels en cours
    servi = np.zeros(len(arrivees), dtype=bool)
    for i, (t, d) in enumerate(zip(arrivees, durees)):
        while fins and fins[0] <= t:
            heapq.heappop(fins)
        if accepte is not None and not accepte[i]:
            continue
        if len(fins) < c:
            heapq.heappush(fins, t + d)
            servi[i] = True
    return servi


def simuler_jours(args):
    """Simule n_jours ; renvoie les totaux (appels, servis sans/avec Léa, CA récupéré, réservations récupérées)."""
    n_jours, c_lea, graine = args
    rng = np.random.default_rng(graine)
    tailles, poids = HYP["taille_groupe"]
    tot = np.zeros(5)
    for _ in range(n_jours):
        t, p = tirer_appels(rng)
        d = tirer_durees(rng, len(t))
        decroche = rng.random(len(t)) < p
        sans = servir(t, d, 1, accepte=decroche)
        avec = servir(t, d, c_lea)
        resa = rng.random(len(t)) < HYP["proba_reservation"]
        # un client sans réponse qui rappelle n'est pas une perte : on ne compte que les vrais perdus
        perdu_pour_de_bon = rng.random(len(t)) >= HYP["proba_rappel"]
        couverts = rng.choice(tailles, size=len(t), p=poids)
        ca = couverts * HYP["ticket_par_personne"] * resa
        gain = ca[avec & ~sans & perdu_pour_de_bon].sum()
        tot += [len(t), sans.sum(), avec.sum(), gain, (resa & avec & ~sans & perdu_pour_de_bon).sum()]
    return tot


def monte_carlo(n_jours, c_lea, n_proc=1, graine=42):
    graines = np.random.SeedSequence(graine).spawn(n_proc)
    morceaux = [(n_jours // n_proc + (i < n_jours % n_proc), c_lea, g) for i, g in enumerate(graines)]
    if n_proc == 1:
        res = [simuler_jours(morceaux[0])]
    else:
        with Pool(n_proc) as pool:
            res = pool.map(simuler_jours, morceaux)
    return np.sum(res, axis=0)


def validation_erlang(c, n_jours=20000):
    """Compare le blocage simulé en service à la formule d'Erlang B."""
    rng = np.random.default_rng(1)
    debut, fin, taux, _ = HYP["plages"][1]
    charge = taux * HYP["duree_moy_min"] / 60.0
    bloques = total = 0
    for _ in range(n_jours):
        n = rng.poisson(taux * (fin - debut))
        t = np.sort(rng.uniform(debut, fin, n))
        servi = servir(t, tirer_durees(rng, n), c)
        bloques += (~servi).sum()
        total += n
    return bloques / total, erlang_b(charge, c)


def distribution_mensuelle(n_mois, c_lea, graine=7):
    """CA et réservations récupérés, mois par mois, pour un intervalle de confiance."""
    rng = np.random.SeedSequence(graine).spawn(n_mois)
    with Pool() as pool:
        res = pool.map(simuler_jours, [(HYP["jours_par_mois"], c_lea, g) for g in rng])
    res = np.array(res)
    return res[:, 3], res[:, 4]


if __name__ == "__main__":
    import os
    J = HYP["jours_par_mois"]

    print("1. Validation du modèle (période de service)")
    valid = []
    for c in (1, 2, 3):
        sim, th = validation_erlang(c)
        valid.append((c, sim, th))
        print(f"   {c} ligne(s) : blocage simulé {sim:.4%}  |  Erlang B {th:.4%}")

    print("\n2. Dimensionnement (100 000 journées simulées)")
    taux = []
    for c in (1, 2, 3):
        appels, sans, avec, ca, resa = monte_carlo(100_000, c)
        k = J / 100_000
        taux.append(avec / appels)
        print(f"   {c} ligne(s) : appels/mois {appels*k:.0f} | décrochés sans Léa {sans/appels:.0%} | "
              f"avec Léa {avec/appels:.1%}")

    print("\n3. Gain mensuel avec 2 lignes (2 000 mois simulés)")
    ca_mois, resa_mois = distribution_mensuelle(2000, 2)
    p5, p50, p95 = np.percentile(ca_mois, [5, 50, 95])
    r5, r50, r95 = np.percentile(resa_mois, [5, 50, 95])
    print(f"   Réservations récupérées : médiane {r50:.0f} (intervalle 90 % : {r5:.0f} à {r95:.0f})")
    print(f"   Chiffre d'affaires récupéré : médiane {p50:,.0f} € (intervalle 90 % : {p5:,.0f} à {p95:,.0f} €)")

    print("\n4. Accélération du Monte Carlo (multiprocessing)")
    n = 200_000
    t0 = time.perf_counter(); monte_carlo(n, 2, n_proc=1); t1 = time.perf_counter() - t0
    acc = [(1, 1.0)]
    for p in sorted({2, os.cpu_count() or 2}):
        t0 = time.perf_counter(); monte_carlo(n, 2, n_proc=p); tp = time.perf_counter() - t0
        acc.append((p, t1 / tp))
        print(f"   {p} processus : {tp:.1f} s (séquentiel {t1:.1f} s) -> accélération x{t1/tp:.2f}")

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(1, 3, figsize=(15, 4.2))
        ax[0].bar([str(c) for c in (1, 2, 3)], [100 * x for x in taux], color="#2a9d8f")
        ax[0].set_ylim(80, 100.5); ax[0].set_xlabel("Lignes simultanées pour Léa")
        ax[0].set_ylabel("Appels décrochés (%)"); ax[0].set_title("2 lignes suffisent")
        ax[1].hist(ca_mois, bins=40, color="#264653")
        ax[1].axvline(p50, color="#e76f51", label=f"médiane {p50:,.0f} €")
        ax[1].axvspan(p5, p95, color="#e9c46a", alpha=0.3, label="intervalle 90 %")
        ax[1].set_xlabel("CA récupéré par mois (€)"); ax[1].set_title("Gain mensuel (2 000 mois simulés)")
        ax[1].legend()
        cs = [c for c, _, _ in valid]
        ax[2].semilogy(cs, [s for _, s, _ in valid], "o", label="simulation")
        ax[2].semilogy(cs, [t for _, _, t in valid], "-", label="Erlang B")
        ax[2].set_xticks(cs); ax[2].set_xlabel("Lignes"); ax[2].set_ylabel("Taux de blocage (service)")
        ax[2].set_title("Validation du modèle"); ax[2].legend()
        fig.tight_layout(); fig.savefig("resultats_simulation.png", dpi=150)
        print("\nFigure : resultats_simulation.png")
    except ImportError:
        print("\n(matplotlib absent : pas de figure)")
