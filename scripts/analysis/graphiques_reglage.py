"""Graphiques de l'étude de réglage du z-score, pour le rapport.

Produit, dans docs/tests/ :
  - reglage_compromis.png : fausses alertes par heure et dérive prévenue, pour les 16 réglages simulés
    (tableau de docs/tests/simulation_reglage.md) ;
  - reglage_avance.png : avance de la détection sur la limite d'avertissement, mesurée sur Docker
    (scénario 2) pour trois réglages (fichiers docs/tests/run3, run7, run8 et ci-run*).

Usage (depuis la racine du dépôt) : python scripts/analysis/graphiques_reglage.py
Dépendance : matplotlib.
"""
import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TESTS = ROOT / "docs" / "tests"


def num(cell):
    """Premier nombre d'une cellule de tableau Markdown (virgule décimale, gras, unités acceptés)."""
    m = re.search(r"-?\d+(?:[.,]\d+)?", cell.replace("*", ""))
    return float(m.group(0).replace(",", ".")) if m else None


def lire_simulation():
    rows = []
    for line in (TESTS / "simulation_reglage.md").read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 7 and re.match(r"^\*{0,2}\d", cells[0]):
            z, skip, conf, fa, prevenue = (num(c) for c in cells[:5])
            rows.append({"z": z, "skip": int(skip), "conf": int(conf), "fa": fa, "prevenue": prevenue,
                         "retenu": cells[0].startswith("**"), "initial": "actuel" in cells[0]})
    return rows


def graphique_compromis(rows):
    fig, ax = plt.subplots(figsize=(8, 5))
    for r in rows:
        couleur = "#1f9d55" if r["retenu"] else ("#d6322f" if r["initial"] else "#8d96a6")
        taille = 130 if (r["retenu"] or r["initial"]) else 50
        ax.scatter(r["fa"], r["prevenue"], s=taille, color=couleur, zorder=3)
        intermediaire = r["z"] == 3.5 and r["skip"] == 10 and r["conf"] == 2      # réglage testé sur Docker
        if r["retenu"] or r["initial"] or intermediaire:
            ax.annotate(f"Z {r['z']:g}, réf. {r['skip']}, conf. {r['conf']}", (r["fa"], r["prevenue"]),
                        textcoords="offset points", xytext=(10, -14 if intermediaire else 8), fontsize=8)
    ax.set_xlabel("fausses alertes par heure (3 machines, simulation)")
    ax.set_ylabel("dérive prévenue avant la limite fixe (%)")
    ax.set_title("Compromis du détecteur statistique : 16 réglages")
    ax.set_ylim(0, 105)
    ax.grid(alpha=0.3)
    ax.text(0.98, 0.04, "meilleur : en haut à gauche", transform=ax.transAxes, ha="right", fontsize=8, color="grey")
    ax.scatter([], [], color="#d6322f", s=60, label="réglage initial (Z 3, réf. 10, conf. 2)")
    ax.scatter([], [], color="#1f9d55", s=60, label="réglage retenu (Z 3,5, réf. 20, conf. 2)")
    ax.legend(loc="lower right", fontsize=8, bbox_to_anchor=(0.98, 0.1))
    fig.tight_layout()
    fig.savefig(TESTS / "reglage_compromis.png", dpi=130)
    plt.close(fig)


def avances(fichier):
    """Avance (s) sur la limite d'avertissement, un nombre par essai ; négatif = détection après la limite."""
    texte = (TESTS / fichier).read_text(encoding="utf-8")
    return [float(v) for v in re.findall(r"'avance_sur_limite_warn_s': (-?\d+(?:\.\d+)?)", texte)]


def graphique_avance():
    groupes = [
        ("Z 3, réf. 10\n(réglage initial)", avances("run3_scenario2_apres_attente.md"), "#d6322f"),
        ("Z 3,5, réf. 10", avances("run7_derive_z35.md"), "#e08a00"),
        ("Z 3,5, réf. 20\n(retenu, local)", avances("run8_derive_z35_skip20.md"), "#1f9d55"),
        ("Z 3,5, réf. 20\n(retenu, GitHub)", sum((avances(f"{d}/scenarios_results.md")
                                                  for d in ("ci-run1", "ci-run2-a", "ci-run3-b")), []), "#2563eb"),
    ]
    fig, ax = plt.subplots(figsize=(8, 5))
    for i, (nom, vals, couleur) in enumerate(groupes):
        xs = [i + (k - (len(vals) - 1) / 2) * 0.08 for k in range(len(vals))]
        ax.scatter(xs, vals, s=60, color=couleur, zorder=3)
        if vals:
            ax.hlines(sum(vals) / len(vals), i - 0.25, i + 0.25, color=couleur, linewidth=2)
    ax.axhline(0, color="black", linewidth=1)
    ax.text(len(groupes) - 0.55, 1.2, "limite fixe d'avertissement franchie", fontsize=8, ha="right")
    ax.set_xticks(range(len(groupes)))
    ax.set_xticklabels([g[0] for g in groupes], fontsize=8)
    ax.set_ylabel("avance de la détection sur la limite (s)\n(négatif : détectée après la limite)")
    ax.set_title("Dérive de vibration : avance mesurée sur Docker (un point par essai, trait = moyenne)")
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(TESTS / "reglage_avance.png", dpi=130)
    plt.close(fig)
    return {g[0].replace("\n", " "): g[1] for g in groupes}


if __name__ == "__main__":
    rows = lire_simulation()
    if len(rows) != 16:
        sys.exit(f"tableau de simulation illisible : {len(rows)} lignes au lieu de 16")
    graphique_compromis(rows)
    details = graphique_avance()
    print("écrit : docs/tests/reglage_compromis.png et docs/tests/reglage_avance.png")
    for nom, vals in details.items():
        print(f"  {nom}: {vals}")
