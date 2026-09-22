#!/usr/bin/env python3
"""Download the raw INE series used by the births dataset.

Writes:

- ``data/Spain/nacimientos_ine/raw/nacimientos_mensuales_ine.csv``
  (``mes,nacimientos``, 1941-01 to 2024-12)
- ``data/Spain/nacimientos_ine/raw/mujeres_15_44_ecp.json``
  (population of women aged 15-44 on each available date)

Usage::

    uv run python -m Spain.nacimientos_ine.pipelines.download_raw
"""

from __future__ import annotations

import csv
import json
import urllib.request
from typing import Any

from Spain.nacimientos_ine.config import (
    AGE_MAX,
    AGE_MIN,
    BIRTHS_RAW_FILE,
    BIRTHS_SERIES,
    INE_API,
    WOMEN_RAW_FILE,
    WOMEN_TABLE,
    RAW_DIR,
)

TIMEOUT = 90
UA = {"User-Agent": "social-sciences-microdata/1.0 (INE open data client)"}


def _get_json(url: str) -> Any:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return json.loads(resp.read())


def _series_data(cod: str, nult: int = 5000) -> list[dict]:
    """Return the ``Data`` list of a single INE series."""
    payload = _get_json(f"{INE_API}/DATOS_SERIE/{cod}?nult={nult}")
    if isinstance(payload, dict):
        payload = [payload]
    if not payload:
        raise RuntimeError(f"serie {cod} sin datos")
    return payload[0].get("Data", [])


def download_births() -> int:
    """Download the two monthly-births series and write one tidy CSV."""
    rows: set[tuple[str, int]] = set()
    for cod, meta in BIRTHS_SERIES.items():
        data = _series_data(cod)
        print(f"  {cod} (tabla {meta['table']}, {meta['years']}): {len(data)} puntos", flush=True)
        for item in data:
            if item.get("Valor") is None:
                continue
            year, month = int(item["Anyo"]), int(item["FK_Periodo"])
            rows.add((f"{year}-{month:02d}", int(item["Valor"])))
    ordered = sorted(rows)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    with BIRTHS_RAW_FILE.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["mes", "nacimientos"])
        writer.writerows(ordered)
    print(f"  -> {BIRTHS_RAW_FILE} ({len(ordered)} meses, {ordered[0][0]} a {ordered[-1][0]})")
    return len(ordered)


def download_women() -> int:
    """Download the 30 single-age series of women aged 15-44 (ECP)."""
    table = _get_json(f"{INE_API}/DATOS_TABLA/{WOMEN_TABLE}?nult=1")
    selected = []
    for series in table:
        name = series.get("Nombre", "")
        parts = name.split(".")
        if len(parts) < 3 or not parts[0].strip().startswith("Total Nacional"):
            continue
        age_token = parts[1].strip().replace(" años", "")
        if not age_token.isdigit():
            continue
        age = int(age_token)
        if AGE_MIN <= age <= AGE_MAX and parts[2].strip() == "Mujeres":
            selected.append((age, series["COD"]))
    if len(selected) != AGE_MAX - AGE_MIN + 1:
        raise RuntimeError(f"esperaba {AGE_MAX - AGE_MIN + 1} series de edad, encontre {len(selected)}")

    observations: dict[str, dict[int, float]] = {}
    for age, cod in sorted(selected):
        for item in _series_data(cod):
            if item.get("Valor") is None:
                continue
            key = f"{item['Anyo']}|{item['FK_Periodo']}"
            observations.setdefault(key, {})[age] = item["Valor"]
    with WOMEN_RAW_FILE.open("w") as fh:
        json.dump(observations, fh, indent=1)
    print(f"  -> {WOMEN_RAW_FILE} ({len(observations)} fechas, {len(selected)} edades)")
    return len(observations)


def main() -> None:
    print("Descargando nacimientos mensuales (INE, MNP)...")
    download_births()
    print("Descargando mujeres de 15 a 44 anos (INE, ECP)...")
    download_women()
    print("Listo.")


if __name__ == "__main__":
    main()
