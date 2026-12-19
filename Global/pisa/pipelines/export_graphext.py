"""Lossless PISA export and documented Graphext UI recipe (no upload)."""
import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq


CURATED = {
    'pisa_year': ('Año de PISA', 'Ciclo de evaluación: 2022 o 2025. Son muestras distintas, no un panel de alumnos.'),
    'sexo': ('Sexo — clasificación armonizada', 'Varón / No varón. En 2025, No varón puede incluir femenino u otra categoría; no equivale exactamente a niñas en ambos ciclos.'),
    'origen': ('Origen migratorio', 'Clasificación armonizada: origen nativo, primera o segunda generación, o sin dato. No identifica nacionalidad.'),
    'educacion_familiar': ('Educación familiar — nivel armonizado', 'Nivel educativo parental agrupado con reglas específicas por ciclo. Preferir esta variable a comparar directamente HISCED.'),
    'repeticion': ('Repetición de curso', 'Clasificación derivada de REPEAT; consultar los códigos originales por ciclo.'),
    'region': ('Comunidad o ciudad autónoma', 'Región armonizada. REGION cambia de codificación entre ciclos. Cataluña se conserva para el total nacional, pero no debe publicarse por separado conforme a la advertencia de exclusión de la OCDE usada en este proyecto.'),
    'sector': ('Titularidad del centro', 'Público / Privado-concertado, derivado del estrato muestral.'),
    'nivel_socioeconomico': ('Nivel socioeconómico — cuartil nacional', 'Cuartiles ponderados de ESCS calculados por separado en cada ciclo para España. Son posiciones relativas, no tramos fijos de renta. Sin dato se conserva.'),
    'ESCS': ('Índice socioeconómico y cultural — ESCS', 'Índice de estatus económico, social y cultural. No es renta monetaria. Revisar la comparabilidad entre ciclos antes de interpretar diferencias absolutas.'),
    'HISCED': ('Educación parental — código original', 'ATENCIÓN: la codificación cambia entre ciclos. Usar educacion_familiar para los tres niveles armonizados y el diccionario para los códigos de cada año.'),
    'PAREDINT': ('Educación parental — años', 'Años de educación del progenitor o tutor con mayor nivel educativo, según la definición del ciclo.'),
    'HISEI': ('Estatus ocupacional parental — ISEI', 'Mayor estatus ocupacional parental en la escala ISEI. No equivale al salario familiar.'),
    'HOMEPOS': ('Posesiones del hogar', 'Índice WLE de posesiones del hogar; revisar definición y comparabilidad por ciclo.'),
    'ICTRES': ('Recursos tecnológicos del hogar', 'Índice WLE de recursos TIC.'),
    'FAMSUP': ('Apoyo familiar percibido', 'Índice WLE de percepción de apoyo familiar. Comprobar cobertura por ciclo.'),
    'AGE': ('Edad del estudiante', 'Edad del estudiante en años.'),
    'GRADE': ('Curso respecto al modal', 'Curso del estudiante respecto al curso modal nacional; no es una nota académica.'),
    'REGION': ('Región — código original', 'ATENCIÓN: los códigos regionales cambian entre ciclos; usar region para comparaciones.'),
    'W_FSTUWT': ('Peso final del estudiante', 'Peso muestral final: usar en estimaciones poblacionales. No usar como predictor socioeconómico.'),
}
for code, label in [('01', 'Progreso escolar'), ('05', 'Problemas en el colegio'), ('08', 'Interés por el aprendizaje'), ('09', 'Educación futura'), ('10', 'Qué hizo hoy en el colegio')]:
    CURATED[f'apoyo_ST300Q{code}JA'] = (f'Apoyo familiar — {label}', 'Frecuencia agrupada: semanal o diario / menos de semanal / sin dato. La falta de datos difiere mucho entre ciclos e incluye cuestionarios no administrados; no interpretarla como ausencia de apoyo.')


def standard_strings(table):
    fields = [pa.field(f.name, pa.string() if pa.types.is_large_string(f.type) else f.type,
                       nullable=f.nullable) for f in table.schema]
    return table.cast(pa.schema(fields), safe=True)


def group_for(name, label):
    if name.startswith('W_') or name in {'SENWT', 'VER_DAT'}:
        return '90 · Pesos y control técnico'
    if re.match(r'^PV\d+', name):
        return '02 · Resultados — valores plausibles'
    if name in {'pisa_year', 'CNT', 'CNTRYID', 'CNTSCHID', 'CNTSTUID', 'CYC', 'STRATUM', 'NatCen', 'SUBNATIO'}:
        return '01 · Ciclo e identificadores'
    if name in {'sexo', 'origen', 'AGE', 'MALE', 'IMMIG', 'ST004D01T'}:
        return '03 · Demografía'
    if name in {'educacion_familiar', 'nivel_socioeconomico', 'ESCS', 'HISCED', 'PAREDINT', 'HISEI', 'HOMEPOS', 'ICTRES', 'MISCED', 'FISCED'}:
        return '04 · Situación socioeconómica y hogar'
    if name.startswith('apoyo_') or name.startswith('ST300') or name == 'FAMSUP':
        return '05 · Apoyo familiar'
    if name in {'region', 'REGION', 'sector', 'repeticion', 'REPEAT', 'GRADE'}:
        return '06 · Centro y trayectoria escolar'
    # These broad families are search aids, not a claim of measurement equivalence.
    for words, group in [
        (r'parent|mother|father|guardian|home possession|socio.?economic|occupation|household', '04 · Situación socioeconómica y hogar'),
        (r'immigra|birth|gender|sex |language.*home', '03 · Demografía'),
        (r'well.being|anxiety|belong|bully|life satisfaction', '07 · Bienestar y convivencia'),
        (r'computer|digital|ict |internet', '08 · Tecnología'),
        (r'school|teacher|classroom|grade repetition', '06 · Centro y trayectoria escolar'),
    ]:
        if re.search(words, label, re.I):
            return group
    return '09 · Otros cuestionarios e índices'


def export(source, output):
    output.mkdir(parents=True, exist_ok=True)
    original = pq.read_table(source)
    table = standard_strings(original)
    metadata = {y: json.loads((source.parent / f'spain_{y}_metadata.json').read_text()) for y in (2022, 2025)}
    by_year = {y: table.filter(pc.equal(table['pisa_year'], y)) for y in metadata}
    rows, tags = [], defaultdict(list)
    for name in table.column_names:
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', name):
            raise ValueError(f'Column not safe for dotted recipe reference: {name}')
        labels = {y: metadata[y]['labels'].get(name) for y in metadata}
        raw_label = labels[2025] or labels[2022] or name
        label, description = CURATED.get(name, (raw_label, ''))
        if name.startswith('PV'):
            match = re.fullmatch(r'PV(\d+)(MATH|READ|SCIE)', name)
            if match:
                label = f"{ {'MATH': 'Matemáticas', 'READ': 'Lectura', 'SCIE': 'Ciencias'}[match[2]]} — valor plausible {match[1]}"
            description = 'Valor plausible, no nota individual observada. Para estimación inferencial combinar los diez valores plausibles y los pesos de réplica; no usar solo PV1 ni una media individual como nota real.'
        if name.startswith('W_FSTURWT'):
            label = f'Peso de réplica {name.removeprefix("W_FSTURWT")}'
            description = 'Peso de réplica para estimar incertidumbre con el diseño PISA. No es una variable predictora.'
        coverage = {y: by_year[y].num_rows - by_year[y][name].null_count for y in metadata}
        codebooks = {y: metadata[y]['value_labels'].get(name, {}) for y in metadata}
        conflict = bool(codebooks[2022] and codebooks[2025] and codebooks[2022] != codebooks[2025])
        pieces = [description] if description else []
        for y, text in labels.items():
            if text:
                pieces.append(f'Definición OCDE {y}: {text}.')
        pieces.append('No nulos: ' + '; '.join(f'{y}: {coverage[y]}/{by_year[y].num_rows}' for y in metadata) + '.')
        if conflict:
            pieces.append('Los diccionarios de valores difieren entre ciclos: consultar el diccionario adjunto antes de comparar códigos.')
        pieces.append(f'Código original: {name}. La presencia en ambos años no garantiza comparabilidad.')
        group = group_for(name, raw_label)
        tags[group].append(name)
        availability = ('Ambos ciclos' if all(coverage.values()) else 'Solo 2022' if coverage[2022] else 'Solo 2025' if coverage[2025] else 'Sin valores observados')
        tags['Cobertura · ' + availability].append(name)
        rows.append({'codigo': name, 'nombre': f'{label} [{name}]', 'grupo': group,
                     'descripcion': ' '.join(pieces), 'tipo': str(table[name].type),
                     'no_nulos_2022': coverage[2022], 'no_nulos_2025': coverage[2025],
                     'etiquetas_originales': json.dumps(labels, ensure_ascii=False),
                     'codigos_por_ciclo': json.dumps(codebooks, ensure_ascii=False)})
    priority = ['pisa_year'] + [f'PV1{d}' for d in ('MATH', 'READ', 'SCIE')] + list(CURATED)
    priority = list(dict.fromkeys(n for n in priority if n in table.column_names))
    names = priority + [r['codigo'] for r in sorted(rows, key=lambda r: (r['grupo'], r['codigo'])) if r['codigo'] not in priority]
    table = table.select(names)
    path = output / 'pisa_espana_2022_2025_graphext.parquet'
    if path.resolve() == source.resolve():
        raise ValueError('Refusing to overwrite source')
    pq.write_table(table, path, compression='zstd')
    roundtrip = pq.read_table(path)
    assert roundtrip.select(original.column_names).equals(standard_strings(original)), 'Roundtrip values changed'
    assert not any(pa.types.is_large_string(f.type) for f in roundtrip.schema)
    j = lambda obj: json.dumps(obj, ensure_ascii=False)
    lines = [f'configure_dataset_metadata(ds, {j({"label": "PISA España · 2022 y 2025", "description": "Microdatos de estudiantes: dos muestras independientes. Exploración descriptiva, no causal. Usar pesos y todos los valores plausibles para inferencia. Consultar LEEME y diccionario.", "info_source": "https://www.oecd.org/en/about/programmes/pisa.html"})})']
    lines.append(f'configure_tagged_columns(ds, {j(dict(sorted(tags.items())))})')
    for row in rows:
        lines.append(f'configure_column_metadata(ds.{row["codigo"]}, {j({"label": row["nombre"], "description": row["descripcion"]})})')
    lines.append('configure_columns_order(' + ', '.join('ds.' + n for n in priority) + ', {"for": "dataTable"})')
    lines.append('configure_columns_order(' + ', '.join('ds.' + n for n in priority) + ', {"for": "crossFilter"})')
    fragment = '\n\n'.join(lines) + '\n'
    (output / 'graphext_config.txt').write_text(fragment)
    (output / 'graphext_receta_completa.txt').write_text(fragment + '\ncreate_project(ds)\n')
    with (output / 'diccionario_variables.csv').open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    result = {'rows': table.num_rows, 'columns': table.num_columns,
              'rows_by_year': {y: t.num_rows for y, t in by_year.items()},
              'types': dict(Counter(str(f.type) for f in table.schema)),
              'groups': {k: len(v) for k, v in sorted(tags.items())},
              'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
              'output_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
              'output_bytes': path.stat().st_size, 'all_values_preserved': True,
              'graphext_engine_tested': False}
    (output / 'validacion.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    (output / 'LEEME.md').write_text('''# PISA España para Graphext

1. Sube `pisa_espana_2022_2025_graphext.parquet` como un nuevo dataset.
2. En el editor Code de la receta, conserva la importación que crea `ds`.
3. Pega `graphext_config.txt` antes del `create_project(ds)` final. No dupliques esa llamada. Si tu dataset tiene otro identificador, sustituye las referencias a `ds`.
4. Alternativamente, para un proyecto nuevo sin transformaciones, usa `graphext_receta_completa.txt` como cuerpo de receta una vez que la importación proporciona `ds`.

Estos TXT contienen código low-code para pegar, no archivos JSON para importar. La receta completa no configura un modelo, clustering ni grafo. Los nombres son etiquetas de interfaz: los códigos internos permanecen intactos. No hay recodificación global de categorías: algunas tienen significados distintos en cada ciclo.

El Parquet conserva todas las filas, columnas, nulos y valores originales. Solo convierte Arrow large_string a string y ordena las columnas. Se han verificado los valores tras volver a leerlo. La receta usa sintaxis oficial y referencias locales válidas, pero no se ha ejecutado en el motor de Graphext: no es una validación integral de la importación.

Todas las columnas tienen etiqueta y descripción. Las principales tienen nombres explicativos en español; las restantes conservan el texto OCDE en inglés y el código original. Los grupos temáticos de los cuestionarios secundarios se asignan por palabras clave y son orientativos. Las etiquetas de cobertura indican valores no nulos, no equivalencia conceptual entre años. El CSV contiene los diccionarios originales separados por ciclo.

## Interpretación

- Resultados: se conservan todos los valores plausibles, incluidos los diez de matemáticas, lectura y ciencias. PV1 aparece primero por comodidad, pero no es una nota observada ni basta para inferencia.
- Conservar W_FSTUWT y los 80 pesos de réplica. Las medias sin ponderar de Graphext no son estimaciones oficiales; esta receta no hace que sus cálculos sean automáticamente ponderados.
- HISCED y REGION cambian de códigos: para exploración conjunta usa educacion_familiar y region. No mezcles códigos originales sin mirar el año.
- Los cuartiles socioeconómicos son relativos a cada ciclo, no niveles fijos de renta. No varón no equivale exactamente a niñas en los dos ciclos.
- La falta de respuesta en apoyo familiar incluye cuestionarios no administrados. No interpretarla como falta de apoyo.
- Cataluña se mantiene dentro del total español; no publicar sus resultados por separado según la advertencia OCDE recogida en este proyecto.
- Las asociaciones demográficas no prueban causas del descenso. Los ciclos son muestras independientes.

## Sintaxis oficial consultada

- Grupos: https://docs.graphext.com/api-docs/report/configure_ui/configure_tagged_columns
- Etiquetas y descripciones: https://docs.graphext.com/api-docs/report/configure_ui/configure_column_metadata
- Orden: https://docs.graphext.com/api-docs/report/configure_ui/configure_columns_order
- Dataset: https://docs.graphext.com/api-docs/report/configure_ui/configure_dataset_metadata
- Receta: https://docs.graphext.com/concepts/graphext-concepts/recipe
''')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(export(args.source, args.output), ensure_ascii=False, indent=2))
