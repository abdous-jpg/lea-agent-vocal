"""Redessine resultats_hpc.png à partir de resultats_hpc.json, sans relancer les calculs.
Ajoute le modèle à deux vitesses de cœurs : S(p) = min(p, P) + e * max(p - P, 0)."""
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

R = json.load(open("resultats_hpc.json", encoding="utf-8"))
N = R["coeurs"]
P = R["coeurs_perf_eff"][0] if R.get("coeurs_perf_eff") else N

ps = np.array([x["coeurs"] for x in R["forte"]])
ss = np.array([x["acceleration"] for x in R["forte"]])
modele = lambda p, e: np.minimum(p, P) + e * np.maximum(p - P, 0)
es = np.linspace(0.1, 1.0, 901)
e = float(es[np.argmin([np.sum((ss - modele(ps, x)) ** 2) for x in es])])
f = R["amdahl_f"]
amdahl = lambda p: 1 / ((1 - f) + f / p)
err_m = np.sqrt(np.mean((ss - modele(ps, e)) ** 2))
err_a = np.sqrt(np.mean((ss - amdahl(ps)) ** 2))
print(f"modèle deux vitesses : e = {e:.2f} (un cœur efficacité = {100*e:.0f} % d'un cœur performance), écart moyen {err_m:.3f}")
print(f"Amdahl f = {f:.3f}, écart moyen {err_a:.3f}")

fig, ax = plt.subplots(2, 2, figsize=(13, 9))
noms = {"python": "Python pur", "numpy": "NumPy", "numba_1": "Numba\n1 cœur", "numba_n": f"Numba\n{N} cœurs"}
a = ax[0, 0]
v = [R["versions"][k]["acceleration"] for k in noms]
a.bar(list(noms.values()), v, color=["#999", "#5b8def", "#f39c4a", "#e4572e"])
a.set_yscale("log"); a.set_ylabel("accélération par rapport à Python")
a.set_title("Même simulation, quatre versions")
for i, x in enumerate(v):
    a.text(i, x, f"x{x:.0f}", ha="center", va="bottom")

a = ax[0, 1]
a.plot(ps, ss, "o-", label="threads, découpage statique")
if "forte_dynamique" in R:
    a.plot(ps, [x["acceleration"] for x in R["forte_dynamique"]], "s-", label="threads, découpage dynamique")
a.plot(ps, ps, "--", color="gray", label="idéal")
pp = np.linspace(1, ps.max(), 200)
a.plot(pp, modele(pp, e), "-", color="black", lw=1, label=f"{P} cœurs perf. + {e:.2f} × cœurs eff.")
a.plot(pp, amdahl(pp), ":", label=f"Amdahl, f = {f:.3f}")
a.axvline(P, color="red", alpha=0.3)
a.set_xlabel("cœurs"); a.set_ylabel("accélération"); a.set_title("Scalabilité forte"); a.legend(fontsize=8)

a = ax[1, 0]
pf = [x["coeurs"] for x in R["faible"]]
a.plot(pf, [100 * x["efficacite"] for x in R["faible"]], "o-", label="mesuré")
a.plot(pf, [100 * modele(np.array(p), e) / p for p in pf], "--", color="black", lw=1, label="modèle deux vitesses")
a.axhline(100, ls="--", color="gray"); a.set_ylim(0, 110)
a.set_xlabel("cœurs (travail par cœur constant)"); a.set_ylabel("efficacité (%)")
a.set_title("Scalabilité faible"); a.legend()

a = ax[1, 1]
couleurs = {10: "#1f77b4", 20: "#2ca02c", 30: "#9467bd"}
for cle, d in R["dimensionnement"].items():
    c = d["courbe"]
    a.plot([x["restaurants"] for x in c], [100 * x["blocage_service"] for x in c],
           "--" if d["burst"] else "-", color=couleurs[d["limite"]], lw=2 if d["burst"] else 1.5,
           label=f"{cle} : {d['n_max']} restos")
a.axhline(1, color="red", lw=0.8); a.set_ylim(0, 10)
a.annotate("Creator + burst = Scale\n(même capacité : 30 lignes)", xy=(255, 5.0), xytext=(20, 8.6),
           fontsize=8, arrowprops=dict(arrowstyle="->", lw=0.8))
a.set_xlabel("nombre de restaurants"); a.set_ylabel("appels perdus pendant le service (%)")
a.set_title("Dimensionnement par abonnement (seuil 1 %)"); a.legend(fontsize=8, loc="center right")

fig.suptitle(f"Léa multi-restaurants : Monte-Carlo parallèle ({R['machine'].split('-')[0]}, {N} cœurs : {P} perf. + {N - P} eff.)")
fig.tight_layout(); fig.savefig("resultats_hpc.png", dpi=130)
print("resultats_hpc.png redessiné")
