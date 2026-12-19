"""Small, explicitly exploratory PISA dataset; source remains untouched."""
import argparse
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from export_graphext import CURATED, standard_strings


BLOCKS = {
    'recursos_hogar': ('Recursos del hogar', {
        'ST250Q01JA': 'Habitación propia', 'ST250Q02JA': 'Ordenador para estudiar',
        'ST250Q03JA': 'Aplicaciones educativas', 'ST250Q04JA': 'Móvil propio con Internet',
        'ST250Q05JA': 'Internet en casa sin contar móviles',
    }, {1: 'Sí', 2: 'No'}),
    'posesiones_hogar': ('Posesiones del hogar — cantidades', {
        'ST251Q01JA': 'Coches o furgonetas', 'ST251Q03JA': 'Baños con ducha o bañera',
        'ST251Q04JA': 'Habitaciones con inodoro', 'ST251Q06JA': 'Instrumentos musicales',
        'ST251Q07JA': 'Obras de arte',
    }, {1: 'Ninguno', 2: 'Uno', 3: 'Dos', 4: 'Tres o más'}),
    'apoyo_familiar': ('Apoyo familiar — frecuencia por tema', {
        'ST300Q01JA': 'Progreso escolar', 'ST300Q05JA': 'Problemas en el colegio',
        'ST300Q08JA': 'Interés por el aprendizaje', 'ST300Q09JA': 'Educación futura',
        'ST300Q10JA': 'Qué hizo hoy en el colegio',
    }, {1: 'Nunca o casi nunca', 2: 'Una o dos veces al año', 3: 'Una o dos veces al mes',
        4: 'Una o dos veces por semana', 5: 'Todos o casi todos los días'}),
}

KEEP = ['pisa_year', 'sexo', 'AGE', 'origen', 'region', 'sector', 'GRADE', 'repeticion',
        'educacion_familiar', 'nivel_socioeconomico', 'ESCS', 'PAREDINT', 'HISEI', 'HOMEPOS',
        'FAMSUP', 'BELONG', 'BULLIED', 'ST016Q01NA', 'W_FSTUWT']


def pack_block(table, columns, values):
    arrays = [table[n].to_pylist() for n in columns]
    result = []
    for row in zip(*arrays):
        labels = []
        for label, value in zip(columns.values(), row):
            if value is not None and value not in values:
                raise ValueError(f'Unexpected category {label}: {value}')
            labels.append(label + ': ' + (values[value] if value is not None else 'Sin dato'))
        assert all('|' not in label for label in labels)
        result.append('[' + '|'.join(labels) + ']')
    return pa.array(result, type=pa.string())


def export(source, output):
    output.mkdir(parents=True, exist_ok=True)
    full = standard_strings(pq.read_table(source))
    result, dictionary = {}, []
    def add(name, values, label, description, group, sources):
        result[name] = values
        dictionary.append(dict(codigo=name, nombre=label, descripcion=description,
                               grupo=group, columnas_origen=', '.join(sources)))

    add('fila_origen', pa.array(np.arange(full.num_rows)), 'Fila en el fichero completo',
        'Índice de fila base cero del fichero fuente cuyo SHA256 consta en validacion.json. Identificador técnico, no predictor; permite recuperar todos los valores plausibles y pesos.', '06 · Diseño muestral', [])
    add('CNTSCHID', full['CNTSCHID'], 'Identificador del centro',
        'Identificador original del centro; usar junto con el año. Puede estar suprimido y no identifica por sí solo una escuela longitudinal.', '06 · Diseño muestral', ['CNTSCHID'])
    for domain, label in [('MATH', 'Matemáticas'), ('READ', 'Lectura'), ('SCIE', 'Ciencias')]:
        sources = [f'PV{i}{domain}' for i in range(1, 11)]
        matrix = np.column_stack([full[n].to_numpy() for n in sources])
        mean = np.mean(matrix, axis=1)
        add(domain.lower() + '_exploracion', pa.array(mean, from_pandas=True), label + ' — resumen exploratorio',
            'Media aritmética de los diez valores plausibles; nula si falta alguno. Solo resumen descriptivo para explorar grupos: NO es una nota individual observada ni sustituye todos los valores plausibles y pesos de réplica para inferencia. No comparar varianzas ni clasificar alumnos con ella.',
            '01 · Resultados exploratorios', sources)
    extra = {
        'BELONG': ('Pertenencia al centro', 'Índice WLE de pertenencia al centro; comprobar comparabilidad de escala entre ciclos.'),
        'BULLIED': ('Acoso escolar declarado', 'Índice WLE de acoso declarado; comprobar comparabilidad de escala entre ciclos.'),
        'ST016Q01NA': ('Satisfacción con la vida — 0 a 10', 'Respuesta de 0 a 10 sobre satisfacción general con la vida; mantener nulos como falta de dato.'),
    }
    for name in KEEP:
        label, description = CURATED.get(name, extra.get(name, (name, name)))
        group = ('06 · Diseño muestral' if name == 'W_FSTUWT' else
                 '05 · Bienestar' if name in extra else
                 '04 · Familia y hogar' if name == 'FAMSUP' else
                 '03 · Situación socioeconómica' if name in {'educacion_familiar', 'nivel_socioeconomico', 'ESCS', 'PAREDINT', 'HISEI', 'HOMEPOS'} else
                 '02 · Perfil y escolarización')
        add(name, full[name], label, description, group, [name])
    for name, (label, columns, values) in BLOCKS.items():
        description = ('Campo multivaluado de pares tema: respuesta. Cada alumno conserva una respuesta para cada uno de los cinco temas, incluidos los Sin dato. No contar listas como cinco alumnos. ' +
                       ('La cobertura de estos ítems pasa de aproximadamente 43% en 2022 a 88% en 2025; los nulos incluyen cuestionarios no administrados y no indican falta de apoyo.' if name == 'apoyo_familiar' else
                        'No equivale a renta; las cantidades se mantienen como categorías, sin convertir Tres o más en un número exacto.'))
        add(name, pack_block(full, columns, values), label, description, '04 · Familia y hogar', list(columns))
    table = pa.table(result)
    target = output / 'pisa_espana_basico.parquet'
    pq.write_table(table, target, compression='zstd')
    assert pq.read_table(target).equals(table)
    for name in KEEP + ['CNTSCHID']:
        assert table[name].equals(full[name])
    for name, (_, columns, values) in BLOCKS.items():
        # Decode all packed responses and verify item-level reversibility including nulls.
        inverse = {v: k for k, v in values.items()} | {'Sin dato': None}
        packed = table[name].to_pylist()
        for idx, column in enumerate(columns):
            restored = [inverse[v[1:-1].split('|')[idx].split(': ', 1)[1]] for v in packed]
            assert restored == full[column].to_pylist()
    tags = defaultdict(list)
    for row in dictionary:
        tags[row['grupo']].append(row['codigo'])
    dump = lambda v: json.dumps(v, ensure_ascii=False)
    lines = [f'cast(ds.{n}, {{"type": "list[category]", "separator": "|", "brackets": "[]"}}) -> (ds.{n})' for n in BLOCKS]
    lines += ['configure_dataset_metadata(ds, ' + dump({'label': 'PISA España · Básico 2022/2025', 'description': '27 variables para exploración descriptiva. Tres resúmenes de resultados NO son notas individuales. Medias de Graphext no automáticamente ponderadas. Consultar LEEME.'}) + ')',
              'configure_tagged_columns(ds, ' + dump(dict(tags)) + ')']
    for row in dictionary:
        lines.append(f'configure_column_metadata(ds.{row["codigo"]}, ' + dump({'label': row['nombre'], 'description': row['descripcion']}) + ')')
    config = '\n\n'.join(lines) + '\n'
    (output / 'graphext_config_basico.txt').write_text(config)
    (output / 'graphext_receta_basico.txt').write_text(config + '\ncreate_project(ds)\n')
    with (output / 'diccionario_basico.csv').open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(dictionary[0]))
        writer.writeheader()
        writer.writerows(dictionary)
    coverage = {}
    for year in (2022, 2025):
        part = table.filter(pc.equal(table['pisa_year'], year))
        coverage[year] = {n: round(100 * (1-part[n].null_count / part.num_rows), 2) for n in table.column_names if n not in BLOCKS}
        for name, (_, columns, _) in BLOCKS.items():
            raw = full.filter(pc.equal(full['pisa_year'], year))
            coverage[year].update({c: round(100*(1-raw[c].null_count/raw.num_rows), 2) for c in columns})
    receipt = dict(rows=table.num_rows, columns=table.num_columns, bytes=target.stat().st_size,
                   source=str(source.resolve()), source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                   output_sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
                   retained_columns_equal=True, packed_items_reversible=True, coverage_percent=coverage,
                   graphext_engine_tested=False)
    (output / 'validacion.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2))
    (output / 'LEEME.md').write_text('''# PISA básico: 27 columnas

Conserva los 60.766 estudiantes. Es una selección para explorar, NO un reemplazo del fichero completo para inferencia estadística. No se borra ni modifica ningún original.

## Uso

Sube pisa_espana_basico.parquet. Pega graphext_config_basico.txt antes de create_project(ds), conservando la importación que proporciona ds. O usa graphext_receta_basico.txt como cuerpo completo para un proyecto nuevo. No combinar con la configuración de 1.755 variables.

Para evitar depender de la importación de tipos anidados, los tres campos multivaluados viajan como texto string estándar. Las primeras tres líneas de la receta los convierten a list[category], con separador | y corchetes []. Sin ejecutar la receta se verán como texto, no como listas. Sintaxis oficial: https://docs.graphext.com/api-docs/prepare/transform/cast

Ejemplos de elementos filtrables: Habitación propia: Sí; Ordenador para estudiar: No; Instrumentos musicales: Dos; Progreso escolar: Una o dos veces por semana. Cada bloque contiene cinco elementos por alumno. Sin dato se conserva explícitamente y nunca equivale a No. No explotar las listas a filas para calcular porcentajes de alumnos. Las pruebas locales verifican todos los elementos y referencias; no se ha ejecutado en Graphext.

## Selección

- Tres targets: medias de los diez valores plausibles por materia, solo para resúmenes exploratorios. No son notas individuales reales. No sirven para medir varianza de puntuaciones, clasificar estudiantes ni obtener errores estándar válidos.
- Perfil: ciclo, sexo, edad, origen migratorio, región, sector, curso y repetición.
- Situación socioeconómica: educación familiar armonizada, cuartil nacional, ESCS, años de educación parental, ISEI y posesiones del hogar.
- Familia: índice FAMSUP y tres bloques de cinco preguntas cada uno (recursos, posesiones, apoyo).
- Bienestar: pertenencia, acoso y satisfacción vital.
- Técnicas: peso final, ID del centro y fila_origen. No usar como predictores. fila_origen es un índice base cero que permite recuperar datos del fichero fuente exacto indicado en validacion.json.

Se excluyen duplicados conceptuales/códigos originales ya armonizados, cuestionarios extensos, campos vacíos y específicos de un solo ciclo. ICTRES, por ejemplo, tiene 0% de cobertura en España 2022. En su lugar se mantienen preguntas concretas de recursos disponibles en ambos años. No se han combinado sexo, origen o educación en una sola variable: deben poder cruzarse independientemente.

## Precauciones

Las medias exploratorias con peso final pueden orientar comparaciones descriptivas, pero Graphext NO las pondera automáticamente mediante esta configuración. Para resultados inferenciales recuperar los diez valores plausibles y los 80 pesos de réplica del fichero completo. No atribuir causas a las asociaciones.

La cobertura de apoyo familiar pasa de aproximadamente 43% a 88%; el cambio puede reflejar administración del cuestionario. Cada bloque preserva Sin dato. El fichero validacion.json detalla cobertura de cada campo en cada ciclo.

Los índices con nombre común no garantizan escala equivalente entre ciclos. Los cuartiles ESCS son relativos a cada año. La variable No varón no significa exactamente niñas en ambos ciclos. region y educacion_familiar están armonizadas; no se incluyen REGION y HISCED originales. Cataluña se mantiene en el total nacional, pero no publicar su resultado separado conforme a la advertencia OCDE documentada en el proyecto.

## Reproducción y auditoría

Exportador: Global/pisa/pipelines/export_graphext_basic.py, con --source y --output. El diccionario detalla las columnas origen. El notebook verificar_basico.ipynb contiene comprobaciones reproducibles. Los ficheros de esta carpeta son derivados y no alteran el original.
''')
    cells = [dict(cell_type='markdown', metadata={}, source=['# Verificación de PISA básico\nCobertura por ciclo, unicidad de fila_origen y bloques multivaluados.']),
             dict(cell_type='code', execution_count=None, outputs=[], metadata={}, source=[
                 'from pathlib import Path\nimport json\nimport pyarrow.parquet as pq\n',
                 f'p = Path({str(output.resolve())!r})\n',
                 't = pq.read_table(p / "pisa_espana_basico.parquet")\n',
                 'assert len(set(t["fila_origen"].to_pylist())) == t.num_rows\n',
                 'assert t.num_columns == 27\n',
                 'for n in ["recursos_hogar", "posesiones_hogar", "apoyo_familiar"]:\n    assert all(len(v[1:-1].split("|")) == 5 for v in t[n].to_pylist())\n',
                 'json.loads((p / "validacion.json").read_text())["coverage_percent"]\n'])]
    (output / 'verificar_basico.ipynb').write_text(json.dumps(dict(cells=cells, metadata={'kernelspec': {'display_name': 'Python 3', 'language': 'python', 'name': 'python3'}}, nbformat=4, nbformat_minor=4), ensure_ascii=False, indent=2))
    return {k: v for k, v in receipt.items() if k != 'coverage_percent'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(export(args.source, args.output), indent=2))
