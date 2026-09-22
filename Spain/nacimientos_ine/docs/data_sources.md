# Fuentes de datos: nacimientos en España

Todo sale del INE por su API abierta (`servicios.ine.es/wstempus/js/ES`), sin registro ni
credenciales. El HFD y el HMD aparecen solo como vía para cerrar los dos huecos históricos.

## 1. Numerador: nacimientos por mes

**Operación**: Movimiento Natural de la Población (MNP), Estadística de nacimientos.

| Serie | Tabla | Periodo | Nota |
|---|---|---|---|
| `MNP17521` | 6526 | 1941-1974 | Por lugar de inscripción. Serie histórica. |
| `MNP17451` | 6524 | 1975-2024 | Por lugar de residencia de la madre. |

- Endpoint de una serie: `GET /DATOS_SERIE/{COD}?nult=5000`.
- `FK_Periodo` es el mes (1 a 12) y `Anyo` el año. El total mensual es el dato base.
- Las dos series no se solapan y juntas dan 1.008 meses seguidos.

Comprobaciones: 1941 = 511.157 nacimientos, 1975 = 669.378, 2008 = 519.779, 2024 = 318.005.

## 2. Denominador: mujeres de 15 a 44 años

**Operación**: Estadística Continua de Población (ECP), tabla **56934**
("Población residente por fecha, sexo y edad, desde 1971").

- 30 series de edad simple (15 a 44), nacionales, sexo mujeres.
- `GET /DATOS_TABLA/56934?nult=1` devuelve las 327 series; se filtran las que encajan con
  `Total Nacional. <edad> años. Mujeres.` y se piden una a una.
- Códigos de periodo (`FK_Periodo`) → mes de la observación: 19 → 1 de enero,
  20 → 1 de abril, 21 → 1 de julio, 22 → 1 de octubre.
- Hasta 2001 solo hay enero y julio; desde 2002 los cuatro trimestres. Se interpola
  linealmente entre observaciones para tener un valor por mes.

## 3. Fuentes descartadas o pendientes

- **HFD (humanfertility.org)**: nacimientos mensuales de España desde 1900 y exposición
  femenina por edad desde 1922. La descarga exige cuenta. Cerraría el hueco de 1900-1940.
- **HMD (mortality.org)**: "Births by month" y "Exposure-to-risk" por edad simple desde 1908.
  También exige cuenta. El HMD avisa de problemas de declaración de edad entre 1908 y 1960.
- **Censos del INE (1857-1970)**: solo como publicaciones escaneadas, no como datos. Servirían
  para reconstruir la estructura por edad de 1941 a 1970 a mano, con más riesgo de error.
- **Eurostat y UN WPP**: alternativas para la población por edad, pero sus estimaciones no
  coinciden con el censo español y romperían la continuidad de la serie.

## Avisos

- Antes de 1975 la estadística no cuenta a los recién nacidos que morían en las primeras
  24 horas, así que la serie antigua está ligeramente subestimada.
- La interpolación mensual del denominador suaviza los movimientos dentro del año. Para la
  parte reciente (2002+) el error es pequeño porque la población cambia despacio.
