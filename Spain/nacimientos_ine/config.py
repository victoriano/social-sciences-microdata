"""Configuration for the INE births dataset pipeline.

Dataset: monthly births per day per 100,000 women aged 15-44 in Spain.

Sources (all INE, open API, no credentials needed):

- **Monthly births** — Movimiento Natural de la Población (MNP). Two series cover
  the whole run without overlap:

  ========== ===== ===================================================
  Serie      Table Period        Note
  ========== ===== ===================================================
  MNP17521   6526  1941-1974     by place of registration
  MNP17451   6524  1975-2024     by mother's place of residence
  ========== ===== ===================================================

- **Women aged 15-44** — Estadística Continua de Población (ECP), table 56934
  ("Población residente por fecha, sexo y edad, desde 1971"). 30 single-age series
  (15 to 44). Before 2002 there are two observations per year (1 January and
  1 July); from 2002 onwards it is quarterly. Values are linearly interpolated to
  get one figure per month.

Data never lives in git: the processed files go to HuggingFace (see
``PROCESSED_DATA_REPO``), which is the convention used by the other sources in
this repository.
"""

from pathlib import Path

# ---------------------------------------------------------------- HuggingFace
PROCESSED_DATA_REPO = "victoriano/social-sciences-microdata"
PROCESSED_DATA_PATH = "spain/nacimientos_ine"

# ----------------------------------------------------------------------- INE
INE_API = "https://servicios.ine.es/wstempus/js/ES"

#: Monthly national births series. ``COD`` is the INE series identifier.
BIRTHS_SERIES = {
    "MNP17521": {"table": 6526, "years": "1941-1974", "note": "place of registration"},
    "MNP17451": {"table": 6524, "years": "1975-2024", "note": "mother's place of residence"},
}

#: Population table (ECP) and the age band used as denominator.
WOMEN_TABLE = 56934
AGE_MIN, AGE_MAX = 15, 44

#: INE period codes for table 56934 -> month of the observation.
PERIOD_MONTH = {19: 1, 20: 4, 21: 7, 22: 10}

# --------------------------------------------------------------------- paths
REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data" / "Spain" / "nacimientos_ine"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"

BIRTHS_RAW_FILE = RAW_DIR / "nacimientos_mensuales_ine.csv"
WOMEN_RAW_FILE = RAW_DIR / "mujeres_15_44_ecp.json"

# ------------------------------------------------------------------- outputs
DATASET_CSV = PROCESSED_DIR / "nacimientos_por_100k_mujeres_mensual.csv"
DATASET_PARQUET = PROCESSED_DIR / "nacimientos_por_100k_mujeres_mensual.parquet"
BIRTHS_CSV = PROCESSED_DIR / "nacimientos_mensuales_ine.csv"
