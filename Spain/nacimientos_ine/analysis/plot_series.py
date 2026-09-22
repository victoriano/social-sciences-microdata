#!/usr/bin/env python3
"""Control chart for the births dataset.

Two panels: births per day since 1941 (the numerator) and the rate per 100,000
women aged 15-44 since 1971 (the dataset itself). The thin line is the monthly
series and the thick one a 12-month rolling mean.

Usage::

    uv run python -m Spain.nacimientos_ine.analysis.plot_series
"""

from __future__ import annotations

import csv

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MultipleLocator

from Spain.nacimientos_ine.config import DATASET_CSV, PROCESSED_DIR


def rolling_mean(values: list[float], window: int = 12) -> list[float]:
    out: list[float] = []
    acc: list[float] = []
    for value in values:
        acc.append(value)
        if len(acc) > window:
            acc.pop(0)
        out.append(sum(acc) / len(acc))
    return out


def main() -> None:
    rows = list(csv.DictReader(DATASET_CSV.open()))
    x = [int(r["anio"]) + (int(r["mes_num"]) - 0.5) / 12 for r in rows]
    per_day = [float(r["nacimientos_por_dia"]) for r in rows]
    rate = [float(r["tasa_por_100k_mujeres_dia"]) if r["tasa_por_100k_mujeres_dia"] else None for r in rows]

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11.5, 8), sharex=True,
                                   gridspec_kw={"height_ratios": [1, 1.25], "hspace": 0.18})
    fig.patch.set_facecolor("#f7f6f3")

    for ax in (ax1, ax2):
        ax.set_facecolor("#f7f6f3")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.grid(axis="y", color="#e2e0da", lw=0.8)
        ax.tick_params(colors="#555", labelsize=9)

    ax1.plot(x, per_day, color="#b9bfc9", lw=0.7, label="por mes")
    ax1.plot(x, rolling_mean(per_day), color="#2f6fd0", lw=2.1, label="media de 12 meses")
    ax1.set_ylabel("nacimientos por día", fontsize=10, color="#333")
    ax1.set_title("España: nacimientos por día, 1941-2024", fontsize=12.5, loc="left", pad=10)
    ax1.legend(frameon=False, fontsize=9, loc="upper right")

    rate_x = [xi for xi, v in zip(x, rate) if v is not None]
    rate_y = [v for v in rate if v is not None]
    ax2.plot(rate_x, rate_y, color="#e0b3a8", lw=0.7, label="por mes")
    ax2.plot(rate_x, rolling_mean(rate_y), color="#c0392b", lw=2.3, label="media de 12 meses")
    ax2.set_ylabel("por cada 100.000 mujeres\nde 15 a 44 años, al día", fontsize=10, color="#333")
    ax2.set_title("Tasa de nacimientos, 1971-2024", fontsize=12.5, loc="left", pad=10)
    ax2.legend(frameon=False, fontsize=9, loc="upper right")
    ax2.xaxis.set_major_locator(MultipleLocator(5))
    ax2.set_xlim(1940, 2026)
    ax2.set_ylim(0, max(rate_y) * 1.15)
    ax1.set_ylim(0, max(per_day) * 1.15)

    fig.text(0.075, 0.015,
             "Fuente: INE, Movimiento Natural de la Población (nacimientos mensuales) y "
             "Estadística Continua de Población (mujeres de 15 a 44 años).",
             fontsize=8, color="#777")
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    out = PROCESSED_DIR / "grafico_nacimientos.png"
    fig.savefig(out, dpi=150, facecolor=fig.get_facecolor())
    print(f"gráfico: {out}")


if __name__ == "__main__":
    main()
