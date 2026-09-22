# Nacimientos en España por cada 100.000 mujeres de 15 a 44 años

Serie **mensual** de nacimientos en España, expresada como **nacimientos por día por cada
100.000 mujeres de 15 a 44 años**, de 1941 a 2024 (tasa completa desde 1971).

Responde a la visualización clásica que compara la natalidad de varias décadas: el número
absoluto de nacimientos engaña porque la población de mujeres en edad fértil cambia mucho,
así que se normaliza por el número de mujeres que podrían tener hijos.

## Datos

| Fichero procesado | Qué contiene |
|---|---|
| `nacimientos_por_100k_mujeres_mensual.csv` / `.parquet` | El dataset. Un registro por mes: nacimientos, días del mes, nacimientos por día, mujeres de 15 a 44 y la tasa. |
| `nacimientos_mensuales_ine.csv` | Solo los nacimientos por mes (el numerador), 1941-2024. |

Copia consumible en HuggingFace:

```python
from huggingface_hub import hf_hub_download
import polars as pl

path = hf_hub_download(
    repo_id="victoriano/social-sciences-microdata",
    filename="spain/nacimientos_ine/nacimientos_por_100k_mujeres_mensual.parquet",
    repo_type="dataset",
)
df = pl.read_parquet(path)
```

## Fuentes (todas del INE, API abierta)

- **Nacimientos mensuales**: Movimiento Natural de la Población.
  - 1941-1974: tabla 6526, serie nacional `MNP17521` (por lugar de inscripción).
  - 1975-2024: tabla 6524, serie nacional `MNP17451` (por lugar de residencia de la madre).
- **Mujeres de 15 a 44 años**: Estadística Continua de Población, tabla 56934
  ("Población residente por fecha, sexo y edad, desde 1971"), sumando las 30 edades simples.
  Hasta 2001 hay dos observaciones al año (1 de enero y 1 de julio) y desde 2002 es
  trimestral; se interpola linealmente para obtener un valor por mes.

## Métrica

```
tasa = (nacimientos del mes / días del mes) / (mujeres de 15 a 44 / 100.000)
```

## Uso

```bash
uv run python -m Spain.nacimientos_ine.pipelines.download_raw    # descarga del INE
uv run python -m Spain.nacimientos_ine.pipelines.build_dataset   # construye el dataset
uv run python -m Spain.nacimientos_ine.analysis.plot_series      # gráfico de control
uv run python -m Spain.nacimientos_ine.pipelines.upload_hf       # publica en HuggingFace
```

Los datos crudos y procesados viven en `data/Spain/nacimientos_ine/` (fuera de git, como el
resto de fuentes del repositorio).

## Validación

- Los totales anuales coinciden con las cifras oficiales: 1941 = 511.157, 1975 = 669.378,
  2008 = 519.779, 2024 = 318.005 nacimientos.
- La tasa reproduce el perfil demográfico conocido: 25,6 en 1971, mínimo en 1998-2000,
  repunte hasta 14,3 en 2008 y 10,1 en 2024.

## Huecos conocidos

1. **Nacimientos mensuales 1900-1940.** El INE los publicó en los volúmenes del MNP, pero no
   están en la API. El HFD los tiene digitalizados (1900-2023) y el HMD tiene su fichero
   "Births by month"; ambos requieren cuenta gratuita.
2. **Mujeres de 15 a 44 años para 1941-1970.** La estructura por edad del INE empieza en 1971.
   El HMD aporta exposición por edad simple desde 1908 (y el HFD su versión derivada).

## Avisos de calidad

- Antes de 1975 los nacimientos no incluyen a los bebés que morían en las primeras 24 horas.
- El HMD advierte de problemas de declaración de edad entre 1908 y 1960.
- La población por edad es anual (trimestral desde 2002); el detalle mensual es interpolado.
