#!/usr/bin/env python3
"""Build the births dataset: births per day per 100,000 women aged 15-44.

Reads the raw files produced by ``download_raw.py`` and writes, in
``data/Spain/nacimientos_ine/processed/``:

- ``nacimientos_por_100k_mujeres_mensual.csv`` — the dataset (CSV)
- ``nacimientos_por_100k_mujeres_mensual.parquet`` — the dataset (Parquet)
- ``nacimientos_mensuales_ine.csv`` — births only, from 1941

Metric::

    rate = (births in month / days in month) / (women 15-44 / 100,000)

The denominator is only available from 1971 onwards, so months before that keep
the births counts but leave the rate empty (column ``tiene_poblacion`` flags it).

Usage::

    uv run python -m Spain.nacimientos_ine.pipelines.build_dataset
"""

from __future__ import annotations

import calendar
import csv
import json

from Spain.nacimientos_ine.config import (
    BIRTHS_CSV,
    BIRTHS_RAW_FILE,
    DATASET_CSV,
    DATASET_PARQUET,
    PERIOD_MONTH,
    PROCESSED_DIR,
    WOMEN_RAW_FILE,
)

FIRST_YEAR_WITH_POPULATION = 1971


def load_births() -> dict[tuple[int, int], float]:
    births: dict[tuple[int, int], float] = {}
    with BIRTHS_RAW_FILE.open() as fh:
        for row in csv.DictReader(fh):
            year, month = row["mes"].split("-")
            births[(int(year), int(month))] = float(row["nacimientos"])
    return births


def load_women() -> list[tuple[int, int, float]]:
    """Return (year, month, women 15-44) sorted, using the INE period codes."""
    observations = json.loads(WOMEN_RAW_FILE.read_text())
    points = []
    for key, ages in observations.items():
        year, period = (int(v) for v in key.split("|"))
        month = PERIOD_MONTH.get(period)
        if month is None:
            continue
        points.append((year, month, float(sum(ages.values()))))
    return sorted(points)


def interpolate(points: list[tuple[int, int, float]]):
    """Linear interpolation of the denominator to any (year, month)."""

    def women(year: int, month: int) -> float:
        x = year * 12 + (month - 1)
        axis = [yy * 12 + (mm - 1) for yy, mm, _ in points]
        if x <= axis[0]:
            return points[0][2]
        if x >= axis[-1]:
            return points[-1][2]
        for i in range(1, len(points)):
            if axis[i] >= x:
                x0, x1 = axis[i - 1], axis[i]
                y0, y1 = points[i - 1][2], points[i][2]
                return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
        return points[-1][2]

    return women


def main() -> None:
    births = load_births()
    points = load_women()
    women = interpolate(points)
    print(f"nacimientos: {len(births)} meses | poblacion: {len(points)} fechas")

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    for (year, month) in sorted(births):
        days = calendar.monthrange(year, month)[1]
        per_day = births[(year, month)] / days
        has_population = year >= FIRST_YEAR_WITH_POPULATION
        denominator = women(year, month)
        rows.append({
            "mes": f"{year}-{month:02d}",
            "anio": year,
            "mes_num": month,
            "nacimientos": int(births[(year, month)]),
            "dias_del_mes": days,
            "nacimientos_por_dia": round(per_day, 2),
            "mujeres_15_44": round(denominator, 0) if has_population else "",
            "tasa_por_100k_mujeres_dia": round(per_day / (denominator / 100000), 3) if has_population else "",
            "tiene_poblacion": int(has_population),
        })

    with DATASET_CSV.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"  -> {DATASET_CSV} ({len(rows)} filas)")

    try:
        import polars as pl

        pl.DataFrame(rows).write_parquet(DATASET_PARQUET)
        print(f"  -> {DATASET_PARQUET}")
    except ImportError:
        print("  (polars no instalado: se omite el Parquet)")

    with BIRTHS_CSV.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["mes", "nacimientos"])
        for (year, month) in sorted(births):
            writer.writerow([f"{year}-{month:02d}", int(births[(year, month)])])
    print(f"  -> {BIRTHS_CSV}")

    complete = [r for r in rows if r["tiene_poblacion"]]
    print(f"serie completa: {len(complete)} meses ({complete[0]['mes']} a {complete[-1]['mes']})")


if __name__ == "__main__":
    main()
