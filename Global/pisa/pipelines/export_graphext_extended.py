"""Extend the 27-column descriptive export with 46 curated fields; never overwrite inputs."""
import argparse
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq


GROUPS = {
    '07 · Inteligencia artificial': {
        'ST438Q01DA': 'IA — resumir textos', 'ST438Q02DA': 'IA — investigar un tema',
        'ST438Q03DA': 'IA — redactar trabajos', 'ST438Q04DA': 'IA — ayudar a aprender',
        'IC170Q10DA': 'IA — uso en el centro', 'IC171Q10DA': 'IA — uso fuera del centro',
        'ST436Q16DA': 'IA — evaluar la calidad de sus respuestas en clase',
        'IC182Q05DA': 'IA — interés en aprender sobre IA y aprendizaje automático',
        'AIUSESCH': 'IA — índice de uso en el centro',
    },
    '08 · Entorno y hábitos digitales': {
        'ICTSCH': 'Disponibilidad de TIC en el centro', 'ICTHOME': 'Disponibilidad de TIC fuera del centro',
        'ICTQUAL': 'Calidad del acceso a TIC', 'ICTFEED': 'Apoyo y feedback mediante TIC',
        'ICTOUT': 'TIC para tareas escolares fuera del aula', 'ICTWKDY': 'Actividad digital entre semana',
        'ICTWKEND': 'Actividad digital en fin de semana', 'ICTREG': 'Opinión sobre regular las TIC',
        'ICTINFO': 'Prácticas ante la información en Internet', 'ICTDISTR': 'Malestar por contenido online y ciberacoso',
        'ICTRES': 'Recursos TIC del hogar', 'ICTAVSCH': 'Disponibilidad y uso de TIC en el centro',
    },
    '09 · Hábitos y expectativas': {
        'ST255Q01JA': 'Libros en casa', 'ST296Q04JA': 'Tiempo diario de deberes — todas las materias',
        'ST322Q02JA': 'Desactivar notificaciones para dormir', 'SKIPPING': 'Faltar a clases o días de colegio',
        'TARDYSD': 'Llegar tarde al colegio', 'EXERPRAC': 'Frecuencia semanal de ejercicio o deporte',
        'BSMJ': 'Estatus ocupacional de la profesión esperada — ISEI', 'SISCO': 'Idea clara de la profesión futura',
    },
    '10 · Motivación y autorregulación': {
        'PERSEV': 'Perseverancia', 'CURIO': 'Curiosidad', 'ENPROBS': 'Disfrutar resolviendo problemas',
        'COGABIL': 'Adaptabilidad cognitiva', 'GOALSET': 'Establecer objetivos', 'SELFREG': 'Autorregulación',
        'DIGINTLRN': 'Interés en aprender sobre recursos digitales', 'INTICT': 'Interés por las TIC',
    },
    '11 · Aula y aprendizaje por materia': {
        'FEELSAFE': 'Seguridad percibida', 'TEACHSUP': 'Apoyo del profesor',
        'DISCLISCI': 'Clima disciplinario en ciencias', 'JOYSCIE': 'Disfrutar de las ciencias',
        'EFFSCIE': 'Autoeficacia en ciencias', 'ANXMAT': 'Ansiedad ante las matemáticas',
        'ST273Q06JA': 'Distracción digital en clase de matemáticas',
        'ST097Q06DA': 'Distracción digital en clase de ciencias',
    },
}

def numbered(labels, start=1):
    return dict(enumerate(labels, start))

FREQUENCY = numbered(['Nunca o casi nunca', 'Una o dos veces al año', 'Una o dos veces al mes',
                      'Una o dos veces por semana', 'Todos o casi todos los días'])
CATEGORIES = {f'ST438Q0{i}DA': FREQUENCY for i in range(1, 5)}
CATEGORIES.update({
    'IC170Q10DA': numbered(['Nunca o casi nunca', 'Una o dos veces al mes', 'Una o dos veces por semana', 'Todos o casi todos los días', 'Varias veces al día', 'No disponible en el centro']),
    'IC171Q10DA': numbered(['Nunca o casi nunca', 'Una o dos veces al mes', 'Una o dos veces por semana', 'Todos o casi todos los días', 'Varias veces al día', 'No disponible fuera del centro']),
    'ST436Q16DA': numbered(['Nunca o casi nunca', 'A veces', 'A menudo', 'Muy a menudo']),
    'IC182Q05DA': numbered(['Muy en desacuerdo', 'En desacuerdo', 'De acuerdo', 'Muy de acuerdo']),
    'ST255Q01JA': numbered(['Ningún libro', '1–10 libros', '11–25 libros', '26–100 libros', '101–200 libros', '201–500 libros', 'Más de 500 libros']),
    'ST296Q04JA': numbered(['Hasta 30 minutos', 'Más de 30 minutos y hasta 1 hora', 'Más de 1 y hasta 2 horas', 'Más de 2 y hasta 3 horas', 'Más de 3 y hasta 4 horas', 'Más de 4 horas']),
    'ST322Q02JA': numbered(['Nunca o casi nunca', 'Menos de la mitad de las veces', 'La mitad de las veces', 'Más de la mitad de las veces', 'Siempre o casi siempre', 'No aplicable']),
    'SKIPPING': numbered(['No faltó', 'Faltó al menos una vez'], 0),
    'TARDYSD': numbered(['No llegó tarde', 'Ocasionalmente', 'Frecuentemente'], 0),
    'EXERPRAC': {i: ('Ninguna vez' if i == 0 else '10 o más veces' if i == 10 else f'{i} veces') for i in range(11)},
    'SISCO': numbered(['No tiene una idea clara', 'Tiene una idea clara'], 0),
    'ST273Q06JA': numbered(['En todas las clases', 'En la mayoría de las clases', 'En algunas clases', 'Nunca o casi nunca']),
    'ST097Q06DA': numbered(['En todas las clases', 'En la mayoría de las clases', 'En algunas clases', 'Nunca o casi nunca']),
})


def decode(values, mapping):
    raw = values.to_pylist()
    unknown = {v for v in raw if v is not None and v not in mapping}
    if unknown:
        raise ValueError(f'Unexpected values: {unknown}')
    decoded = pa.array([None if v is None else mapping[v] for v in raw], type=pa.string())
    inverse = {label: code for code, label in mapping.items()}
    assert len(inverse) == len(mapping)
    assert [None if v is None else inverse[v] for v in decoded.to_pylist()] == raw
    return decoded


def export(source, basic, output):
    output.mkdir(parents=True, exist_ok=True)
    full = pq.read_table(source)
    table = pq.read_table(basic / 'pisa_espana_basico.parquet')
    original_basic = table
    base_receipt = json.loads((basic / 'validacion.json').read_text())
    sha = hashlib.sha256(source.read_bytes()).hexdigest()
    assert base_receipt['source_sha256'] == sha
    assert table.num_rows == full.num_rows
    assert table['fila_origen'].to_pylist() == list(range(full.num_rows))
    assert table['pisa_year'].equals(full['pisa_year'])
    metadata = {y: json.loads((source.parent / f'spain_{y}_metadata.json').read_text()) for y in (2022, 2025)}
    dictionary = list(csv.DictReader((basic / 'diccionario_basico.csv').open()))
    for group, fields in GROUPS.items():
        for code, title in fields.items():
            values = full[code]
            if code in CATEGORIES:
                # Check declared categories against both official codebooks where applicable.
                for y in metadata:
                    labels = metadata[y]['value_labels'].get(code, {})
                    if labels:
                        assert set(CATEGORIES[code]) <= {float(k) for k in labels}
                values = decode(values, CATEGORIES[code])
            variants = [(code, values, title)]
            if code == 'TEACHSUP':
                variants = [(f'TEACHSUP_{y}', pc.if_else(pc.equal(full['pisa_year'], y), values, None),
                             f'Apoyo del profesor — {subject} ({y})') for y, subject in [(2022, 'matemáticas'), (2025, 'ciencias')]]
            for name, arr, label in variants:
                table = table.append_column(name, arr)
                definition = ' '.join(f'OCDE {y}: {metadata[y]["labels"][code]}.' for y in metadata if code in metadata[y]['labels'])
                caution = ('Variable categórica: etiquetas en español, no tratar los códigos como cantidades. ' if code in CATEGORIES else 'Índice original: misma denominación no garantiza equivalencia de escala entre ciclos. ')
                if code == 'TEACHSUP':
                    caution += 'Separada por materia y ciclo; NO comparar ambas como una misma escala. '
                dictionary.append(dict(codigo=name, nombre=label, descripcion=caution + definition,
                                       grupo=group, columnas_origen=code))
    assert table.num_columns == 73
    assert table.select(original_basic.column_names).equals(original_basic)
    tags, coverage = defaultdict(list), []
    parts = {y: table.filter(pc.equal(table['pisa_year'], y)) for y in metadata}
    for row in dictionary:
        n = row['codigo']
        counts = {y: parts[y].num_rows - parts[y][n].null_count for y in parts}
        assert sum(counts.values()) > 0
        label = 'Ambos ciclos' if all(counts.values()) else 'Solo 2025' if counts[2025] else 'Solo 2022'
        tags[row['grupo']].append(n)
        tags['Cobertura · ' + label].append(n)
        row['descripcion'] += ' Cobertura no nula: ' + '; '.join(f'{y}: {counts[y]}/{parts[y].num_rows}' for y in parts) + '.'
        if label != 'Ambos ciclos':
            row['nombre'] += f' [{label}]'
            row['descripcion'] += ' El ciclo sin observaciones NO representa uso cero ni respuesta negativa.'
        coverage.append(dict(codigo=n, no_nulos_2022=counts[2022], no_nulos_2025=counts[2025], cobertura=label))
    target = output / 'pisa_espana_73_variables.parquet'
    pq.write_table(table, target, compression='zstd')
    assert pq.read_table(target).equals(table)
    assert not any(pa.types.is_large_string(f.type) for f in table.schema)
    dump = lambda v: json.dumps(v, ensure_ascii=False)
    lines = [f'cast(ds.{n}, {{"type": "list[category]", "separator": "|", "brackets": "[]"}}) -> (ds.{n})' for n in ['recursos_hogar', 'posesiones_hogar', 'apoyo_familiar']]
    lines.append('configure_dataset_metadata(ds, ' + dump({'label': 'PISA España · 73 variables con IA', 'description': 'Exploración 2022/2025. IA no medida en 2022: no interpretar nulos como ausencia de uso. Targets descriptivos, no notas individuales; no inferir causalidad.'}) + ')')
    lines.append('configure_tagged_columns(ds, ' + dump(dict(tags)) + ')')
    for row in dictionary:
        lines.append(f'configure_column_metadata(ds.{row["codigo"]}, ' + dump({'label': row['nombre'], 'description': row['descripcion']}) + ')')
    priority = ['pisa_year', 'math_exploracion', 'read_exploracion', 'scie_exploracion'] + list(GROUPS['07 · Inteligencia artificial']) + ['ESCS', 'nivel_socioeconomico', 'sexo', 'origen']
    lines.append('configure_columns_order(' + ', '.join('ds.' + n for n in priority) + ', {"for": "dataTable"})')
    config = '\n\n'.join(lines) + '\n'
    (output / 'graphext_config_73.txt').write_text(config)
    (output / 'graphext_receta_73.txt').write_text(config + '\ncreate_project(ds)\n')
    for filename, rows in [('diccionario_73.csv', dictionary), ('cobertura_por_ciclo.csv', coverage)]:
        with (output / filename).open('w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    (output / 'categorias.json').write_text(dump({'etiquetas_es': CATEGORIES, 'originales_por_ciclo': {y: {n: metadata[y]['value_labels'].get(n) for n in CATEGORIES} for y in metadata}}))
    receipt = dict(rows=table.num_rows, columns=table.num_columns, bytes=target.stat().st_size,
                   source_sha256=sha, output_sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
                   base_27_preserved=True, category_conversion_reversible=True, graphext_engine_tested=False,
                   groups={k: len(v) for k, v in tags.items()})
    (output / 'validacion.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2))
    (output / 'LEEME.md').write_text('''# PISA España: 73 variables, con IA

Sube pisa_espana_73_variables.parquet y pega graphext_config_73.txt antes del create_project(ds) final. Mantén la importación que proporciona ds. No uses junto con las configuraciones anteriores. La alternativa graphext_receta_73.txt incluye el create_project final para un proyecto nuevo. La receta convierte los tres bloques del hogar/familia a listas; sin ella se ven como texto.

Conserva exactamente las 27 columnas básicas y añade 46. Nueve variables de IA permanecen separadas: resumir, investigar, redactar, aprender, uso dentro/fuera del centro, evaluación de respuestas en clase, interés e índice AIUSESCH. Las categorías se traducen al español preservando nulos y códigos de origen en categorias.json. Nunca se confunde No disponible con Nunca. Uso cero no equivale exactamente a Nunca o casi nunca.

Los grupos adicionales cubren TIC, hábitos/expectativas, motivación y aula. La selección responde a utilidad temática y cobertura, no a correlaciones escogidas por su significación. No hay columnas completamente vacías. Se etiquetan por cobertura observada: Ambos ciclos, Solo 2022 o Solo 2025. Esto no garantiza comparabilidad conceptual. La cobertura de los tres bloques multivaluados cuenta contenedores: pueden contener respuestas Sin dato; los porcentajes por ítem constan en la validación de la versión básica.

## Límites importantes

- IA: sin observaciones en 2022; no imputar Nunca ni cero. Analizar asociaciones dentro de 2025 no prueba que la IA causara el descenso entre ciclos. No se ha reproducido la cifra del tuit.
- TEACHSUP se separa en matemáticas 2022 y ciencias 2025. También se mantienen separadas distracción en matemáticas 2022 y en ciencias 2025. No interpretar esos pares como cambios temporales comparables.
- Los índices nuevos de motivación y varios índices TIC solo tienen datos en 2025. ANXMAT solo tiene datos en 2022. Los títulos lo señalan. No se han unido escalas anteriores con nombres parecidos.
- Los tres targets son medias de diez valores plausibles para exploración descriptiva, NO notas individuales ni sustitutos del diseño PISA. Graphext no pondera automáticamente al incluir W_FSTUWT. Para inferencia usar todos los valores plausibles y pesos de réplica del fichero completo.
- Se mantienen las cautelas de la versión básica: categorías de sexo distintas entre ciclos, ESCS/cuatriles relativos por año, escalas no necesariamente comparables, nulos de apoyo familiar que incluyen cuestionarios no administrados. Cataluña está en el total nacional, pero no publicar resultados separados según la advertencia OCDE documentada en el proyecto.
- No incluir IDs, pesos o el propio target como predictores. Hay variables relacionadas entre sí (índices y preguntas), por lo que no deben interpretarse como factores independientes sin comprobarlo.

## Auditoría

diccionario_73.csv incluye definiciones OCDE y procedencia. cobertura_por_ciclo.csv detalla observaciones por ciclo. categorias.json conserva mapeos y codebooks originales. validacion.json incluye hashes y comprobaciones. Los originales y las entregas previas no se modifican. Verificación local, no ejecutada en el motor Graphext.

Exportador reproducible: Global/pisa/pipelines/export_graphext_extended.py --source FICHERO_COMPLETO --basic CARPETA_BASICA --output CARPETA_NUEVA.
Sintaxis oficial: https://docs.graphext.com/api-docs/prepare/transform/cast y https://docs.graphext.com/api-docs/report/configure_ui/configure_column_metadata
''')
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--basic', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(export(args.source, args.basic, args.output), ensure_ascii=False, indent=2))
