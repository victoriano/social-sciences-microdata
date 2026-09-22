#!/usr/bin/env python3
"""Publish the births dataset to HuggingFace Hub.

The processed files go to the shared dataset repository used by every source in
this project (``victoriano/social-sciences-microdata``), under
``spain/nacimientos_ine/``:

- ``nacimientos_por_100k_mujeres_mensual.parquet`` — the dataset
- ``nacimientos_por_100k_mujeres_mensual.csv`` — same data, CSV
- ``nacimientos_mensuales_ine.csv`` — births only, since 1941

Consume it with::

    from huggingface_hub import hf_hub_download
    import polars as pl

    path = hf_hub_download(
        repo_id="victoriano/social-sciences-microdata",
        filename="spain/nacimientos_ine/nacimientos_por_100k_mujeres_mensual.parquet",
        repo_type="dataset",
    )
    df = pl.read_parquet(path)

Authentication comes from ``HF_TOKEN`` or a previous ``hf auth login``.

Usage::

    uv run python -m Spain.nacimientos_ine.pipelines.upload_hf
"""

from __future__ import annotations

import argparse

from Spain.nacimientos_ine.config import (
    BIRTHS_CSV,
    DATASET_CSV,
    DATASET_PARQUET,
    PROCESSED_DATA_PATH,
    PROCESSED_DATA_REPO,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="solo comprobar los ficheros")
    args = parser.parse_args()

    files = [DATASET_PARQUET, DATASET_CSV, BIRTHS_CSV]
    for path in files:
        size_kb = path.stat().st_size / 1024 if path.exists() else 0
        print(f"  {'OK ' if path.exists() else 'FALTA'} {path.name} ({size_kb:.0f} KB)")
    missing = [p.name for p in files if not p.exists()]
    if missing:
        raise SystemExit(f"faltan ficheros: {missing}. Ejecuta antes build_dataset.py")

    if args.dry_run:
        print("dry-run: no se sube nada")
        return

    from huggingface_hub import HfApi

    api = HfApi()
    who = api.whoami()
    print(f"autenticado como: {who.get('name')}")
    api.create_repo(PROCESSED_DATA_REPO, repo_type="dataset", private=False, exist_ok=True)

    for path in files:
        api.upload_file(
            path_or_fileobj=str(path),
            path_in_repo=f"{PROCESSED_DATA_PATH}/{path.name}",
            repo_id=PROCESSED_DATA_REPO,
            repo_type="dataset",
        )
        print(f"  subido: {PROCESSED_DATA_PATH}/{path.name}")
    print(f"https://huggingface.co/datasets/{PROCESSED_DATA_REPO}/tree/main/{PROCESSED_DATA_PATH}")


if __name__ == "__main__":
    main()
