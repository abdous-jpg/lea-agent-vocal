"""
Banc de mesure du volet HPC. À lancer sur le Mac :

    python bench.py            # complet (quelques minutes)
    python bench.py --rapide   # version courte pour vérifier que tout marche

Produit resultats_hpc.json et resultats_hpc.png.
"""
import json
import os
import platform
import subprocess
import sys

import numpy as np

from lea_hpc import (chrono, erlang_b, parametres, resumer, simuler_numba, simuler_numpy,
                     simuler_processus, simuler_python)

RAPIDE = "--rapide" in sys.argv
NCOEURS = os.cpu_count()


def coeurs_mac():
    """Cœurs performance / efficacité sur Apple Silicon (None ailleurs)."""
    try:
        p = int(subprocess.check_output(["sysctl", "-n", "hw.perflevel0.physicalcpu"], stderr=subprocess.DEVNULL))
        e = int(subprocess.check_output(["sysctl", "-n", "hw.perflevel1.physicalcpu"], stderr=subprocess.DEVNULL))
        return p, e
    except Exception:
        return None


def titre(t):
    print(f"\n=== {t} ===")



def main():
    R = {"machine": platform.platform(), "processeur": platform.processor(),
         "coeurs": NCOEURS, "coeurs_perf_eff": coeurs_mac()}
    print("Machine :", R["machine"], "| cœurs logiques :", NCOEURS, "| perf/eff :", R["coeurs_perf_eff"])

    # ------------------------------------------------------------ 1. validation
    titre("1. Validation contre Erlang B (taux constant)")
    R["validation"] = []
    for lam_h, c in [(150, 10), (300, 20), (600, 30)]:
        V = parametres(1, c, plages=[(0.0, 200.0, lam_h)], facteurs=[1.0])
        V["M"] = 1.0
        r = resumer(simuler_numba(V, 50 if RAPIDE else 400))
        charge = lam_h * 3 / 60
        eb = erlang_b(charge, c)
        R["validation"].append(dict(charge=charge, c=c, simulation=r["blocage"], erlang_b=eb))
        print(f"charge {charge:5.1f} Erl, c = {c:2d} : simulation {r['blocage']:.4f} | Erlang B {eb:.4f}")

    # ------------------------------------------------------------ 2. versions
    titre("2. Même calcul, quatre versions (300 restaurants, 20 lignes)")
    P = parametres(300, 20)
    simuler_numba(P, 4, threads=1)                       # compilation hors chrono
    jours = {"python": 5 if RAPIDE else 20, "numpy": 200 if RAPIDE else 2000,
             "numba_1": 500 if RAPIDE else 5000, "numba_n": 2000 if RAPIDE else 20000}
    t = {}
    _, t["python"] = chrono(simuler_python, P, jours["python"])
    _, t["numpy"] = chrono(simuler_numpy, P, jours["numpy"])
    _, t["numba_1"] = chrono(simuler_numba, P, jours["numba_1"], threads=1)
    _, t["numba_n"] = chrono(simuler_numba, P, jours["numba_n"], threads=NCOEURS)
    par_jour = {k: t[k] / jours[k] for k in t}
    R["versions"] = {k: dict(jours=jours[k], secondes=t[k], ms_par_jour=1e3 * par_jour[k],
                             acceleration=par_jour["python"] / par_jour[k]) for k in t}
    for k, v in R["versions"].items():
        print(f"{k:8s} : {v['ms_par_jour']:9.3f} ms par journée simulée | x{v['acceleration']:8.1f} vs Python")

    # ------------------------------------------------------------ 3. scalabilité forte
    titre("3. Scalabilité forte (problème fixe, plus de cœurs)")
    J = 4000 if RAPIDE else 40000
    liste = sorted({1, 2, 4, 6, 8, 10, 12, 16, NCOEURS} & set(range(1, NCOEURS + 1)))
    t1 = None
    R["forte"] = []
    for p in liste:
        _, tp = chrono(simuler_numba, P, J, threads=p)
        t1 = t1 or tp
        R["forte"].append(dict(coeurs=p, secondes=tp, acceleration=t1 / tp, efficacite=t1 / tp / p))
        print(f"{p:2d} threads : {tp:7.2f} s | accélération x{t1 / tp:5.2f} | efficacité {100 * t1 / tp / p:5.1f} %")

    # même mesure avec distribution dynamique (paquets de 16 journées)
    R["forte_dynamique"] = []
    for p in liste:
        _, tp = chrono(simuler_numba, P, J, threads=p, morceau=16)
        R["forte_dynamique"].append(dict(coeurs=p, secondes=tp, acceleration=t1 / tp, efficacite=t1 / tp / p))
        print(f"{p:2d} threads, dynamique : {tp:7.2f} s | accélération x{t1 / tp:5.2f} | efficacité {100 * t1 / tp / p:5.1f} %")

    # loi d'Amdahl : S(p) = 1 / ((1 - f) + f / p), on cherche f
    ps = np.array([x["coeurs"] for x in R["forte"]])
    ss = np.array([x["acceleration"] for x in R["forte"]])
    fs = np.linspace(0.5, 1.0, 5001)
    err = [np.sum((ss - 1 / ((1 - f) + f / ps)) ** 2) for f in fs]
    R["amdahl_f"] = float(fs[int(np.argmin(err))])
    print(f"Ajustement d'Amdahl : part parallèle f = {R['amdahl_f']:.4f}")

    # multiprocessing pour comparer (processus au lieu de threads)
    R["processus"] = []
    for p in [x for x in liste if x in (1, 2, 4, NCOEURS)]:
        _, tp = chrono(simuler_processus, P, J, p)
        R["processus"].append(dict(coeurs=p, secondes=tp))
        print(f"{p:2d} processus : {tp:7.2f} s (lancement des processus compris)")

    # ------------------------------------------------------------ 4. scalabilité faible
    titre("4. Scalabilité faible (le problème grandit avec les cœurs)")
    J1 = 1000 if RAPIDE else 10000
    R["faible"] = []
    for p in liste:
        _, tp = chrono(simuler_numba, P, J1 * p, threads=p)
        R["faible"].append(dict(coeurs=p, jours=J1 * p, secondes=tp))
    t_ref = R["faible"][0]["secondes"]
    for x in R["faible"]:
        x["efficacite"] = t_ref / x["secondes"]
        print(f"{x['coeurs']:2d} threads, {x['jours']:6d} jours : {x['secondes']:6.2f} s | efficacité {100 * x['efficacite']:5.1f} %")

    # ------------------------------------------------------------ 5. dimensionnement
    titre("5. Combien de restaurants par abonnement ? (seuil : 1 % d'appels perdus pendant le service)")
    plans = [("Creator", 10), ("Pro", 20), ("Scale", 30)]
    Ns = list(range(10, 210, 10)) + list(range(220, 820, 20))
    JD = 300 if RAPIDE else 3000
    R["dimensionnement"] = {}
    for nom, c in plans:
        for burst in (False, True):
            cle = f"{nom}{' + burst' if burst else ''}"
            courbe = []
            for n in Ns:
                r = resumer(simuler_numba(parametres(n, c, burst=burst), JD, threads=NCOEURS))
                courbe.append(dict(restaurants=n, blocage_service=r["blocage_service"],
                                   burst=r["burst"], blocage=r["blocage"]))
                if r["blocage_service"] > 0.2:
                    break
            ok = [x["restaurants"] for x in courbe if x["blocage_service"] <= 0.01]
            nmax = max(ok) if ok else 0
            part_burst = next((x["burst"] for x in courbe if x["restaurants"] == nmax), 0.0)
            R["dimensionnement"][cle] = dict(limite=c, burst=burst, n_max=nmax,
                                             part_appels_burst=part_burst, courbe=courbe)
            extra = f" | {100 * part_burst:.1f} % des appels en burst (facturés double)" if burst else ""
            print(f"{cle:16s} : jusqu'à {nmax:4d} restaurants{extra}")

    json.dump(R, open("resultats_hpc.json", "w"), indent=2, ensure_ascii=False, default=float)

    # ------------------------------------------------------------ figure
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(2, 2, figsize=(13, 9))
    noms = {"python": "Python pur", "numpy": "NumPy", "numba_1": "Numba\n1 cœur", "numba_n": f"Numba\n{NCOEURS} cœurs"}
    a = ax[0, 0]
    v = [R["versions"][k]["acceleration"] for k in noms]
    a.bar(list(noms.values()), v, color=["#999", "#5b8def", "#f39c4a", "#e4572e"])
    a.set_yscale("log")
    a.set_ylabel("accélération par rapport à Python")
    a.set_title("Même simulation, quatre versions")
    for i, x in enumerate(v):
        a.text(i, x, f"x{x:,.0f}".replace(",", " "), ha="center", va="bottom")

    a = ax[0, 1]
    a.plot(ps, ss, "o-", label="threads, découpage statique")
    a.plot(ps, [x["acceleration"] for x in R["forte_dynamique"]], "s-", label="threads, découpage dynamique")
    a.plot(ps, ps, "--", color="gray", label="idéal")
    pp = np.linspace(1, ps.max(), 100)
    f = R["amdahl_f"]
    a.plot(pp, 1 / ((1 - f) + f / pp), ":", label=f"Amdahl, f = {f:.3f}")
    if R["coeurs_perf_eff"]:
        a.axvline(R["coeurs_perf_eff"][0], color="red", alpha=0.3, label="fin des cœurs performance")
    a.set_xlabel("cœurs")
    a.set_ylabel("accélération")
    a.set_title("Scalabilité forte")
    a.legend()

    a = ax[1, 0]
    a.plot([x["coeurs"] for x in R["faible"]], [100 * x["efficacite"] for x in R["faible"]], "o-")
    a.axhline(100, ls="--", color="gray")
    a.set_ylim(0, 110)
    a.set_xlabel("cœurs (travail par cœur constant)")
    a.set_ylabel("efficacité (%)")
    a.set_title("Scalabilité faible")

    a = ax[1, 1]
    couleurs = {10: "#1f77b4", 20: "#2ca02c", 30: "#9467bd"}
    for cle, d in R["dimensionnement"].items():
        c = d["courbe"]
        a.plot([x["restaurants"] for x in c], [100 * x["blocage_service"] for x in c],
               "--" if d["burst"] else "-", color=couleurs[d["limite"]], lw=2 if d["burst"] else 1.5,
               label=f"{cle} : {d['n_max']} restos")
    a.axhline(1, color="red", lw=0.8)
    a.set_ylim(0, 10)
    a.set_xlabel("nombre de restaurants")
    a.set_ylabel("appels perdus pendant le service (%)")
    a.set_title("Dimensionnement par abonnement (seuil 1 %)")
    a.legend(fontsize=8)

    fig.suptitle(f"Léa multi-restaurants : Monte-Carlo parallèle ({R['machine'].split('-')[0]}, {NCOEURS} cœurs)")
    fig.tight_layout()
    fig.savefig("resultats_hpc.png", dpi=130)
    print("\nFichiers écrits : resultats_hpc.json, resultats_hpc.png")


if __name__ == "__main__":
    main()
