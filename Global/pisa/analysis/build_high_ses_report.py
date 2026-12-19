"""Aggregate-only canonical report and executed companion notebook.

Presentation belongs to the packaged Data Analytics reader, not custom HTML.
The narrative is deliberately pinned to this reviewed source snapshot.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import shutil

import nbformat as nbf
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
SUBJECTS = {'MATH': 'Matemáticas', 'READ': 'Lectura', 'SCIE': 'Ciencias'}
BLUE_ORANGE = [('Q1', 'Q1 · nivel bajo', 'blue'), ('Q4', 'Q4 · nivel alto', 'orange')]


def build(out):
    def read(name): return pd.read_csv(out / (name + '.csv'))
    q = read('quartile_changes'); gap = read('high_low_contrasts')
    comp = read('q4_composition'); behavior = read('behavior_changes')
    prevalence = read('behavior_prevalence'); ai = read('ai_adoption')
    ais = read('ai_sensitivity'); effort = read('effort_sensitivity')
    metadata = json.loads((out / 'analysis_metadata.json').read_text())
    # Guard factual prose against silently rebuilding it on a different release.
    assert np.isclose(q.query("definition == 'ESCS' and quartile == 'Q4' and domain == 'READ'").estimate.iloc[0], -33.0192, atol=.001)
    assert np.isclose(ais.query("variable == 'ST438Q01DA' and population == 'Q4' and domain == 'READ' and model == 'Mismo centro: semanal frente a nunca'").estimate.iloc[0], -31.8413, atol=.001)
    assert metadata['rows_by_year'] == {'2022': 30800, '2025': 29966}
    title = 'PISA 2025 · Por qué cae más el grupo socioeconómico alto en España'
    blocks, charts, tables, datasets, contracts, plot_sources = [], [], [], {}, [], []
    database = sqlite3.connect(out / 'agregados-informe.sqlite')
    q.to_sql('quartile_changes', database, if_exists='replace', index=False)
    q = pd.read_sql_query('SELECT * FROM quartile_changes;', database)
    stamp = datetime.now(timezone.utc).isoformat()

    def prose(key, body, source=True):
        block = {'id': key, 'type': 'markdown', 'body': body}
        if source: block['sourceId'] = 'analysis'
        blocks.append(block)

    def dataset(key, frame):
        # Keep full numeric precision in the analytical CSV; 3 decimals in the reader.
        frame.round(3).to_sql(key, database, if_exists='replace', index=False)
        query = f'SELECT * FROM "{key}";'
        served = pd.read_sql_query(query, database)
        datasets[key] = json.loads(served.to_json(orient='records'))
        plot_sources.append({'id': 'data_' + key, 'label': 'Agregado verificado · ' + key,
            'path': 'agregados-informe.sqlite',
            'query': {'engine': 'SQLite', 'language': 'sql', 'sql': query,
                'description': 'Consulta ejecutada sobre agregados-informe.sqlite. Esta capa sirve agregados: los pesos, PV, BRR y regresiones se calculan en codigo/high_ses_hypotheses.py y se reproducen en el cuaderno. No son estimadores calculados por esta consulta SQL.',
                'tables_used': [key], 'executed_at': stamp,
                'filters': ['España', '2022/2025 o solo 2025 según gráfico', 'Solo agregados, ningún registro individual']}})

    def table(key, title, frame, columns):
        dataset(key, frame)
        tables.append({'id': key, 'title': title, 'dataset': key, 'sourceId': 'data_' + key,
            'columns': [{'field': field, 'label': label, 'format': 'number'} for field, label in columns],
            'density': 'comfortable'})
        blocks.append({'id': key + '_block', 'type': 'table', 'tableId': key})

    def chart(key, title, subtitle, frame, category, series, question, rationale, unit='puntos', kind='horizontalBar'):
        frame = frame.rename(columns={field: label for field, label, _ in series})
        dataset(key, frame)
        tooltip = [{'field': c, 'label': c, 'type': 'quantitative'} for c in frame if c.startswith(('lo_', 'hi_', 'n_', 'coverage_'))]
        spec = {'id': key, 'title': title, 'subtitle': subtitle, 'showDescription': True,
            'type': kind, 'intent': 'decomposition' if kind == 'horizontalStackedBar' else 'comparison',
            'question': question, 'rationale': rationale, 'dataset': key, 'sourceId': 'data_' + key,
            'valueFormat': 'number', 'unit': unit, 'layout': 'full',
            'encodings': {'x': {'field': category, 'type': 'nominal', 'label': 'Grupo'},
                          'y': {'fields': [s[1] for s in series], 'type': 'quantitative', 'label': unit},
                          'tooltip': tooltip},
            'palette': {'kind': 'categorical'},
            'settings': {'groupMode': 'stacked' if kind == 'horizontalStackedBar' else 'grouped',
                         'orientation': 'horizontal' if kind.startswith('horizontal') else 'vertical',
                         'sort': 'none', 'showValues': True, 'categoryLabelPolicy': 'wrap'},
            'labels': {'values': 'all'}, 'legend': {'position': 'bottom', 'sort': 'spec'},
            'referenceLines': [{'axis': 'y', 'value': 0, 'color': 'neutral', 'lineStyle': 'solid'}]}
        charts.append(spec)
        blocks.append({'id': key + '_block', 'type': 'chart', 'chartId': key})
        contracts.append({'id': key, 'question': question, 'family': kind, 'rationale': rationale,
                          'unit': unit, 'source': 'analysis', 'denominator': subtitle,
                          'uncertainty': 'PV/BRR intervals in adjacent tables, text and underlying data; decomposition has point estimates only'})

    def wide(frame, category, group, value='estimate', order=None, multiplier=1):
        rows = []
        for label in (order if order is not None else frame[category].drop_duplicates()):
            row = {category: label}
            for _, r in frame[frame[category].eq(label)].iterrows():
                g = str(r[group]); row[g] = float(r[value]) * multiplier
                for extra in ['lo', 'hi', 'n', 'coverage', 'mean2022', 'mean2025', 'q_bh']:
                    if extra in r:
                        row[extra + '_' + g] = float(r[extra]) * (multiplier if extra in ['lo', 'hi'] else 1)
            rows.append(row)
        return pd.DataFrame(rows)

    def ci(frame, scale=1):
        f = frame.copy()
        f['IC95'] = [f'{lo*scale:.1f} a {hi*scale:.1f}' for lo, hi in zip(f.lo, f.hi)]
        f['estimate'] *= scale
        return f

    prose('title', '# ' + title, False)
    prose('summary', '''## Executive Summary

- **La premisa se confirma en lectura y matemáticas.** El cuarto con ESCS más alto pierde 33,0 puntos de lectura, frente a 15,1 en el cuarto bajo: una diferencia de evolución de 18,0 puntos. En ciencias, la diferencia entre ambos no es concluyente al 95%.
- **La hipótesis más sugerente es qué se hace con la IA, no simplemente usarla.** En 2025, resumir o redactar con IA semanalmente se asocia con unos 30 puntos menos de lectura dentro del grupo alto, incluso comparando alumnos del mismo centro. La asociación es más negativa que en el grupo bajo, pero no mide puntos perdidos por culpa de la IA.
- **Hay una alerta de medición importante.** La caída diferencial es muy fuerte al ordenar por posesiones del hogar y no concluyente al ordenar por ocupación parental. «Rentas altas» es una etiqueta demasiado precisa para estas variables.
- **Varias explicaciones simples no encajan bien.** El cambio de composición observada apenas pesa; el ocio digital intenso declarado baja; y ajustar por esfuerzo en PISA casi no atenúa la caída diferencial. Menos deberes y más absentismo merecen investigación, pero no distinguen de forma clara a Q4 frente a Q1.

Lectura recomendada: el patrón inicial y la hipótesis de IA; después, las seis comprobaciones que limitan o ponen a prueba esa interpretación.''')
    prose('scope', '''## Primero: qué estamos comparando

España, **PISA 2025 frente a PISA 2022**, dos muestras distintas de alumnos de 15 años: 29.966 y 30.800 registros. No es «este año frente al anterior» ni un seguimiento de las mismas familias. Q1 y Q4 son, respectivamente, el cuarto inferior y superior del ESCS observado, calculados con pesos dentro de España en cada ciclo.

ESCS combina estudios y ocupación de los padres y posesiones del hogar. **No tenemos aquí renta familiar en euros.** Las posesiones incluyen recursos materiales y culturales; tampoco son renta pura. Véase el [marco de evaluación de la OCDE](https://www.oecd.org/content/dam/oecd/en/publications/reports/2026/05/pisa-2025-assessment-and-analytical-framework_3abce6d6/86c36975-en.pdf).

Todas las puntuaciones y regresiones usan diez valores plausibles por materia y 80 pesos replicados BRR, además del peso final. En las barras se muestran estimaciones puntuales; los intervalos del 95% aparecen en tablas y texto. Los agregados de cada gráfico conservan los campos de incertidumbre. Las diferencias se expresan en puntos PISA o puntos porcentuales (pp), nunca se confunden ambas unidades.''')
    f = q[q.definition.eq('ESCS')].copy(); f['materia'] = f.domain.map(SUBJECTS)
    chart('score_quartiles', 'Cambio de puntuación por cuartil socioeconómico',
          'España · 2025 menos 2022 · Q1 bajo, Q4 alto · puntos PISA',
          wide(f, 'quartile', 'materia', order=['Q1', 'Q2', 'Q3', 'Q4']), 'quartile',
          [('Lectura', 'Lectura', 'blue'), ('Matemáticas', 'Matemáticas', 'orange'), ('Ciencias', 'Ciencias', 'neutral')],
          '¿Es realmente mayor la caída del grupo alto y en qué materias?',
          'Barras agrupadas: cuatro categorías y tres materias, sin interpolación temporal.', kind='bar')
    prose('pattern_read', '''El grupo alto pasa de **518,4 a 485,4 puntos de lectura**; el bajo, de 437,8 a 422,8. Q4 sigue obteniendo mejores resultados, pero pierde más ventaja. La diferencia de evolución Q4−Q1 es −18,0 puntos en lectura (IC95%: −26,9 a −9,0) y −13,7 en matemáticas. No basta con observar que dos barras tienen distinta altura: los contrastes siguientes incorporan su covarianza dentro de cada ciclo.

El patrón en ciencias es más incierto: su intervalo incluye cero. Los contrastes entre grupos cancelan un error de enlace común aditivo; los intervalos de cambios absolutos no incorporan ese error. Los límites de los cuartiles se mantienen fijos durante las réplicas.''')
    f = ci(gap[gap.definition.eq('ESCS')]); f['materia'] = f.domain.map(SUBJECTS)
    table('gap_ci', 'Cambio de la ventaja Q4 sobre Q1', f,
          [('materia', 'Materia'), ('estimate', 'Cambio (puntos)'), ('IC95', 'IC 95%'), ('q_bh', 'q FDR')])

    prose('h_ai', '''## 1. IA: sustituir práctica de lectura y escritura

**Hipótesis:** si parte del alumnado con más recursos delega en IA resumir textos o redactar trabajos, podría practicar menos esas habilidades. Es una predicción más específica que «las pantallas son malas».

**Qué esperaríamos:** mayor uso de esas finalidades en Q4; asociación negativa con lectura; señal que no desaparezca al comparar alumnos del mismo centro; y, si explica una caída especialmente alta, una asociación más negativa en Q4 que en Q1. Las preguntas distinguen resumir, investigar, redactar y ayudar a aprender, como describe el [capítulo de la OCDE sobre vida escolar y uso de IA](https://www.oecd.org/en/publications/pisa-2025-results-volume-i_73451bc5-en/full-report/student-school-life-and-beyond_861e5904.html).

**Lo observado:** Q4 declara algo más de uso semanal o diario para resumir (41,5% frente a 37,5%) y redactar (35,4% frente a 30,1%). Las diferencias son de 3,9 y 5,3 pp; no estamos ante una tecnología utilizada solo por el grupo alto.''')
    f = ai[ai.metric.eq('Semanal o diario') & ai.quartile.isin(['Q1', 'Q4'])]
    chart('ai_adoption', 'Uso semanal o diario de IA según finalidad',
          'España · 2025 · porcentaje ponderado entre quienes responden a cada pregunta',
          wide(f, 'purpose', 'quartile', multiplier=100), 'purpose', BLUE_ORANGE,
          '¿Usa Q4 más IA para cada actividad?',
          'Barras pareadas por finalidad; Q1 azul y Q4 naranja en todos los gráficos de grupos.', unit='%')
    prose('ai_adoption_read', '''La mayor brecha de adopción —unos 10 pp— está en investigar y ayudar a aprender, no en resumir o redactar. Esto limita la explicación basada únicamente en «más acceso». La cobertura de las preguntas es aproximadamente 90–91% en Q1 y 94–95% en Q4; los porcentajes excluyen respuestas ausentes, no las convierten en «nunca».''')
    f = ais[ais.model.eq('Mismo centro: semanal frente a nunca') & ais.domain.eq('READ')]
    chart('ai_associations', 'Lectura y uso de IA, comparando alumnos del mismo centro',
          'España · 2025 · asociación ajustada: semanal/diario frente a nunca/casi nunca · puntos de lectura',
          wide(f, 'purpose', 'population'), 'purpose', BLUE_ORANGE,
          '¿Qué finalidades se asocian con lectura y es diferente el patrón entre Q1 y Q4?',
          'Barras agrupadas alrededor de cero, referencia de no uso explícita. Son asociaciones, no tendencias ni efectos.')
    prose('ai_association_read', '''Para **resumir**, la asociación es −31,8 puntos en Q4 frente a −11,5 en Q1. La diferencia entre esas asociaciones es −20,4 puntos (IC95%: −32,0 a −8,8). Para **redactar**, es −30,3 frente a −14,9, con diferencia de −15,4 (IC95%: −27,7 a −3,1). Ambos contrastes mantienen q FDR <0,05 en la familia de 12 contrastes entre cuartiles.

Los modelos se estiman por separado dentro de Q1 y Q4, ajustando por ESCS, ESCS², edad, sexo y origen, con efectos fijos de centro. Comparar dentro del mismo centro elimina diferencias constantes entre esos centros, **no** diferencias previas de habilidad, motivación o prácticas familiares dentro de ellos. El grupo de referencia nunca/casi nunca puede estar seleccionado.

Investigar y ayudar a aprender no muestran una asociación negativa concluyente en Q4 con esta especificación. Sus intervalos incluyen cero; «no concluyente» no significa equivalencia probada.''')
    f = ci(f[f.population.eq('Q4')])
    table('ai_q4_ci', 'Asociaciones en Q4: lectura y uso semanal/diario de IA', f,
          [('purpose', 'Finalidad'), ('estimate', 'Puntos frente a nunca'), ('IC95', 'IC 95%'), ('n', 'Alumnos del modelo')])
    f = ais[ais.model.eq('Mismo centro: frecuencias separadas') & ais.domain.eq('READ') & ais.variable.isin(['ST438Q01DA', 'ST438Q03DA'])]
    chart('ai_dose', 'Lectura según frecuencia de IA para resumir o redactar',
          'Q4 · España 2025 · asociación ajustada dentro del centro frente a nunca/casi nunca',
          wide(f, 'frequency', 'purpose', order=['1–2 veces/año', '1–2 veces/mes', '1–2 veces/semana', 'A diario o casi']), 'frequency',
          [('Resumir textos', 'Resumir textos', 'blue'), ('Redactar trabajos', 'Redactar trabajos', 'orange')],
          '¿Se mantiene la señal al no juntar uso semanal y diario?',
          'Frecuencias como categorías, no una escala temporal numérica ni una recta de dosis causal.')
    prose('ai_dose_read', '''Las estimaciones son más negativas para uso diario: −38,4 puntos al resumir y −35,9 al redactar. Pero ya hay asociaciones negativas entre usuarios muy ocasionales: esto también es compatible con **selección previa o causalidad inversa**, no solo con una acumulación de daño por uso. No se ha probado una diferencia significativa entre cada par de frecuencias.

Otra comprobación usa los mismos 6.615 alumnos de Q4 en ambos modelos. Al introducir conjuntamente las cuatro finalidades y el esfuerzo declarado, las asociaciones de resumir y redactar siguen cerca de **−28 puntos**. Investigar y ayudar a aprender pasan a asociaciones positivas. Esto refuerza la importancia de distinguir usos, pero también demuestra que los coeficientes dependen de qué otras prácticas se controlan; no son efectos independientes que se puedan sumar.

**Balance: hipótesis prioritaria y compatible con varias predicciones, no causa demostrada.** No hay estas preguntas de IA en 2022; no conocemos la evolución individual ni la habilidad anterior al uso. La pregunta mide frecuencia y finalidad declarada, no si el alumno copió, dejó de leer o utilizó la respuesta críticamente. Por tanto, no convertimos estas asociaciones en «X de los 33 puntos explicados».''')

    prose('h_definition', '''## 2. «Nivel alto» puede ocultar diferencias entre recursos materiales y culturales

**Hipótesis:** parte del patrón depende de qué dimensión de la ventaja familiar usamos para clasificar al alumnado, o de cómo se mide entre ciclos. Si fuese un fenómeno uniforme de las «familias ricas», esperaríamos resultados parecidos con distintas aproximaciones al estatus.

Recalculamos cuartiles nacionales ponderados con el índice compuesto ESCS, la ocupación parental HISEI y las posesiones del hogar HOMEPOS. Son tres clasificaciones distintas, no los mismos alumnos renombrados.''')
    f = gap[gap.domain.eq('READ')].copy(); f['Cambio Q4−Q1'] = f.estimate
    chart('ses_definition', 'Cambio de la ventaja lectora según indicador familiar',
          'España · 2025 menos 2022 · cambio de la diferencia entre grupos alto y bajo',
          f, 'definition', [('Cambio Q4−Q1', 'Cambio de ventaja', 'blue')],
          '¿Es robusta la caída diferencial a otra definición del nivel familiar?',
          'Tres contrastes en la misma unidad; intervalos adyacentes evitan interpretar toda diferencia como concluyente.')
    prose('definition_read', '''Con **ocupación parental**, el grupo alto cae 25,9 puntos y el bajo 20,4: su diferencia de evolución es −5,5 puntos y no es concluyente. Con **posesiones del hogar**, las caídas son 41,6 y 4,1 puntos: la diferencia es −37,5. Con ESCS queda en −18,0.

**Balance: fuerte sensibilidad a la definición, no prueba de un error de PISA.** HOMEPOS también recoge recursos culturales y no es una medición pura de riqueza. Las ocupaciones tienen muchos empates y los grupos no representan exactamente el 25% del total. Tampoco hemos reconstruido un índice de posesiones con idéntica cesta de preguntas y parámetros entre ciclos. El siguiente paso útil sería esa armonización, separando recursos materiales y culturales. No afirmamos que un cambio de cuestionario haya causado la caída.''')
    table('definition_ci', 'Incertidumbre de las tres definiciones', ci(f),
          [('definition', 'Indicador'), ('estimate', 'Cambio Q4−Q1'), ('IC95', 'IC 95%'), ('q_bh', 'q FDR')])

    prose('h_composition', '''## 3. Cambió quién entra en el grupo alto

**Hipótesis:** la caída podría ser en parte aparente si Q4 de 2025 incluye una mezcla de alumnos distinta —por sexo, origen, centro, territorio o educación parental— a la de 2022.

Separamos contablemente el cambio de peso de los grupos y el cambio de puntuación dentro de ellos. Cada fila es una descomposición alternativa del mismo descenso; no se pueden sumar sus componentes entre filas.''')
    f = comp[comp.domain.eq('READ') & ~comp.specification.eq('region')].copy()
    f['modelo'] = f.specification.map({'sexo + origen': 'Sexo y origen', 'sexo + origen + sector': 'Sexo, origen y sector',
        'region + sexo + origen': 'Territorio, sexo y origen', 'educacion_familiar': 'Educación parental'})
    chart('composition', 'Componentes del cambio lector dentro de Q4',
          'España · 2025 menos 2022 · descomposición simétrica · estimaciones puntuales, sin intervalos',
          f, 'modelo', [('composition', 'Cambio de composición', 'orange'), ('within', 'Cambio dentro de grupos', 'blue')],
          '¿Cuánto de los 33 puntos se debe a cambios en la composición observada de Q4?',
          'Barras apiladas con signo: la suma algebraica en cada fila coincide exactamente con −33,0.', kind='horizontalStackedBar')
    prose('composition_read', '''Sexo, origen y sector aportan solo **−0,08 puntos de composición**, frente a −32,94 dentro de esos grupos. Territorio, sexo y origen aportan +0,21: el cambio de mezcla incluso compensaría ligeramente la caída. Educación parental aporta −0,65 puntos, con cautela por cambios de codificación y respuesta.

**Balance: la composición observada no es una explicación suficiente.** El resultado no implica que las familias sean iguales en aspectos no medidos. Es una identidad descriptiva, no una estimación causal. Las celdas con menos de 100 alumnos en cualquiera de los dos ciclos se agrupan; los resultados pueden ocultar diferencias dentro de esas celdas.''')

    prose('h_screens', '''## 4. Más horas de pantallas y redes

**Hipótesis:** Q4 habría aumentado especialmente el tiempo digital de ocio, desplazando lectura o descanso. Para contrastarla usamos respuestas concretas y umbrales estables, no comparamos directamente índices digitales estandarizados entre años.''')
    names = {'ST326Q01JA': 'Aprender en el centro >3 h', 'ST326Q02JA': 'Estudiar fuera del centro >3 h',
             'ST326Q05JA': 'Ocio fuera del centro >3 h', 'IC177Q05JA': 'Redes y comunicación >3 h'}
    f = behavior[behavior.variable.isin(names) & behavior.quartile.isin(['Q1', 'Q4'])].copy(); f['actividad'] = f.variable.map(names)
    chart('screens', 'Cambio en el uso digital intenso declarado',
          'España · 2025 menos 2022 · cambio en porcentaje de respuestas por encima de 3 horas diarias',
          wide(f, 'actividad', 'quartile', multiplier=100), 'actividad', BLUE_ORANGE,
          '¿Sube más la exposición digital intensa en Q4 que en Q1?',
          'Barras pareadas de cambios en puntos porcentuales, todos con el mismo umbral diario.', unit='pp')
    prose('screens_read', '''El ocio digital de más de tres horas baja de **30,8% a 22,5% en Q4** (−8,2 pp), y de 28,5% a 22,6% en Q1 (−5,9 pp). El uso intenso de redes cambia +1,3 pp en Q4 y +2,5 pp en Q1; no hay una diferencia clara entre grupos. La exposición digital para estudiar también baja.

**Balance: los datos contradicen la versión simple de «Q4 cayó porque aumentó más sus horas».** No descartan cambios en el contenido, interrupciones, sueño o sustitución de tareas por IA. Las respuestas son autodeclaradas y los ejemplos de plataformas cambian —Facebook/TikTok— en la pregunta de redes. La cobertura de esa pregunta también baja; no es una medida objetiva del uso real.''')

    prose('h_study', '''## 5. Menos práctica escolar y más absentismo

**Hipótesis:** la ventaja del grupo alto podría erosionarse si disminuye especialmente su trabajo escolar o asistencia. Es un mecanismo distinto de la mera duración de las pantallas, y podría estar relacionado con IA o con otros cambios educativos.''')
    names = {'ST296Q04JA': 'Deberes >2 horas al día', 'ST062Q01TA': 'Algún día completo de ausencia'}
    f = behavior[behavior.variable.isin(names) & behavior.quartile.isin(['Q1', 'Q4'])].copy(); f['indicador'] = f.variable.map(names)
    chart('study_habits', 'Cambio en deberes y ausencias declaradas',
          'España · 2025 menos 2022 · ausencias en las últimas dos semanas · cambio en puntos porcentuales',
          wide(f, 'indicador', 'quartile', multiplier=100), 'indicador', BLUE_ORANGE,
          '¿Se deterioran más en Q4 la práctica escolar y la asistencia?',
          'Dos proporciones, no horas medias ni tasas anuales de abandono; signo e interpretación separados.', unit='pp')
    prose('study_read', '''En Q4, hacer más de dos horas de deberes pasa de **37,4% a 27,0%**; en Q1, de 32,7% a 25,4%. Haber faltado algún día completo pasa de **22,2% a 29,9%** en Q4 y de 33,8% a 39,2% en Q1.

La dirección encaja con menor implicación escolar, pero el deterioro adicional de Q4 frente a Q1 no es concluyente: −3,2 pp para deberes (IC95%: −6,8 a +0,3) y +2,3 pp para ausencias (−1,1 a +5,8). Menos horas de deberes puede reflejar menor carga, mayor eficiencia o desinterés; más no equivale automáticamente a aprender más. La cobertura de deberes cae, especialmente en Q1.

**Balance: pista secundaria plausible, sin apoyo diferencial suficiente para explicar por qué Q4 cae más.** Haría falta relacionar cambios en tareas y asistencia con aprendizaje previo, no solo con la puntuación simultánea.''')

    prose('h_effort', '''## 6. Los alumnos se esforzaron menos al hacer PISA

**Hipótesis:** puede haber menos motivación para una prueba sin consecuencias académicas, sin que toda la caída represente pérdida de competencia. La hipótesis diferencial exige que eso explique especialmente el cambio de Q4.

Se usan dos mediciones del esfuerzo declarado, ambas de 1 a 10. Para cada medición se compara exactamente la misma muestra de respuestas válidas antes y después de ajustar; no se mezcla el efecto del ajuste con un cambio de alumnos.''')
    f = effort[effort.domain.eq('READ') & ~effort.model.str.startswith('Atenuación')].copy()
    f['medida'] = f.variable.map({'ST331Q01JA': 'Esfuerzo en el cuestionario', 'EFFORT1': 'Esfuerzo al terminar la prueba'})
    f['ajuste'] = f.model.map({'Misma muestra, sin esfuerzo': 'Sin esfuerzo', 'Misma muestra, con esfuerzo': 'Con esfuerzo'})
    chart('effort_adjustment', 'Cambio de la ventaja lectora con y sin ajustar por esfuerzo',
          'España · 2025 menos 2022 · cambio Q4−Q1 · muestra común dentro de cada fila',
          wide(f, 'medida', 'ajuste'), 'medida', [('Sin esfuerzo', 'Solo composición observada', 'neutral'), ('Con esfuerzo', 'Además, esfuerzo declarado', 'blue')],
          '¿Se atenúa la caída diferencial de Q4 al ajustar por esfuerzo en la prueba?',
          'Barras pareadas de dos modelos sobre idénticos casos; los dos instrumentos se mantienen separados.')
    prose('effort_read', '''Con la pregunta del cuestionario, el cambio ajustado de ventaja pasa de −13,65 a −13,96 puntos al incluir esfuerzo: no se atenúa. Con el indicador al terminar la prueba pasa de −14,64 a −14,19: solo **0,45 puntos de atenuación**, IC95% de −1,18 a +2,08.

El porcentaje que declara esfuerzo ≤5 al terminar la prueba crece prácticamente lo mismo: +4,0 pp en Q1 y +4,0 en Q4. Los modelos también ajustan por edad, sexo, origen, territorio y sector, y permiten relaciones no lineales con el esfuerzo mediante categorías.

**Balance: el esfuerzo autodeclarado no explica la caída diferencial.** No descarta otros problemas de motivación o administración de la prueba. Es una respuesta posterior al examen, puede estar influida por cómo le fue al alumno, y no identifica causalmente un efecto del esfuerzo.''')

    prose('h_family', '''## 7. Menos acompañamiento de las familias

**Hipótesis:** las familias más favorecidas habrían reducido especialmente la conversación y seguimiento escolar, erosionando una ventaja previa. Elegimos tres preguntas sobre problemas, aprendizaje y actividad diaria; se conservan las otras dos en los resultados descargables.''')
    names = {'ST300Q05JA': 'Hablar de problemas escolares', 'ST300Q08JA': 'Interesarse por lo que aprende', 'ST300Q10JA': 'Preguntar qué hizo en clase'}
    f = behavior[behavior.variable.isin(names) & behavior.quartile.isin(['Q1', 'Q4'])].copy(); f['actividad'] = f.variable.map(names)
    chart('family', 'Cambio en conversación familiar semanal o diaria',
          'España · 2025 menos 2022 · cambio en porcentaje entre respuestas observadas',
          wide(f, 'actividad', 'quartile', multiplier=100), 'actividad', BLUE_ORANGE,
          '¿Disminuye especialmente en Q4 el acompañamiento familiar?',
          'Comparación de cambios por pregunta, con advertencia contigua sobre la cobertura no equivalente.', unit='pp')
    prose('family_read', '''Hablar de problemas escolares cae **9,9 pp en Q4 y 8,2 en Q1**. Interesarse por lo aprendido cae 4,9 y 6,3 pp; preguntar qué hizo en clase cae 4,8 y 8,6. No hay un patrón consistente de mayor deterioro en Q4; las diferencias entre grupos no superan la corrección FDR.

La limitación decisiva es la cobertura: en problemas escolares, solo se observa aproximadamente el **44–46% del peso muestral en 2022**, frente al **90–93% en 2025**. Incluye diferencias de administración/no aplicabilidad, no solo falta de respuesta. Comparar a quienes responden no convierte esas muestras en equivalentes.

**Balance: indicio descriptivo de menor conversación entre respondentes, insuficiente para explicar la caída extra del grupo alto.** No se atribuye desinterés a las familias con datos ausentes ni se convierten estos cambios en puntos de lectura.''')
    f = prevalence[prevalence.variable.eq('ST300Q05JA')].copy(); f['cobertura_pct'] = f.coverage * 100
    table('family_coverage', 'Cobertura de la pregunta sobre problemas escolares', f,
          [('quartile', 'Grupo'), ('year', 'Ciclo'), ('n', 'Respuestas observadas'), ('cobertura_pct', 'Cobertura ponderada (%)')])

    prose('takeaways', '''## Qué investigaría a continuación

1. **Práctica sustituida por IA.** Es la hipótesis con más predicciones compatibles en estos datos. Buscaría habilidad lectora previa, historial de tareas y medición del uso real; distinguiría generar el trabajo, recibir ayuda y evaluar críticamente respuestas. Los controles actuales no resuelven selección ni causalidad inversa.
2. **Recursos materiales frente a capital cultural.** Reconstruiría índices con preguntas idénticas entre ciclos y estudiaría libros, recursos educativos y ocupación por separado. La sensibilidad a HOMEPOS/HISEI aconseja hacerlo antes de titular «han caído los ricos».
3. **Práctica escolar y asistencia.** Contrastaría carga de deberes y absentismo con resultados anteriores o variación longitudinal a nivel de centro. No utilizaría el número de horas como sinónimo automático de aprendizaje.

No hay base para repartir causalmente los 33 puntos entre IA, familias y pantallas. Los factores se solapan, se miden con error y pueden ser consecuencias de dificultades previas. La conclusión útil es una **priorización de hipótesis con sus pruebas en contra**, no una explicación causal cerrada.''')
    prose('limits', '''## Métodos, incertidumbre y límites de uso

- **Población y selección.** Alumnos escolarizados elegibles para PISA en España, no toda la población joven. Q4 ESCS contiene 7.742 registros en 2022 y 7.292 en 2025; Q1, 6.814 y 6.647. Los cuartiles se calculan entre ESCS observado; el grupo sin índice no se clasifica como pobre ni rico.
- **Diseño muestral.** Medias y regresiones se calculan para cada uno de los diez valores plausibles y cada peso. Varianza BRR de Fay con 80 réplicas y coeficiente 0,5; combinación de la varianza de imputación entre PV. No se trata la media de PV de cada alumno como una nota individual cierta. Los cuartiles se mantienen fijos en las réplicas: incertidumbre condicional a esos umbrales.
- **Ciclos independientes.** Se suman las varianzas de 2022 y 2025. Los cambios absolutos omiten error de enlace y no deben utilizarse como intervalos completos de tendencia. Los contrastes de cambios de brecha cancelan el error común aditivo de enlace; ello no elimina diferencias de cuestionario, selección o escala.
- **Regresiones de IA.** MCO ponderados, ESCS y su cuadrado, edad, sexo y origen; la especificación principal compara dentro de centros. El centrado ponderado por centro se recalcula en cada réplica. No implica que cada alumno se empareje con otro idéntico. Las especificaciones de control completas sin efectos de centro añaden territorio y sector. Faltantes categóricos se conservan como categoría; el resultado corresponde a respuestas válidas en las variables numéricas requeridas.
- **Exploración y multiplicidad.** Hipótesis seleccionadas por interés sustantivo tras ver la caída, no preregistradas. Benjamini–Hochberg se aplica por familia: nueve contrastes de definiciones/materias; 45 cambios conductuales; 96 asociaciones primarias de IA; 12 interacciones Q4−Q1; cuatro brechas de adopción; 96 asociaciones de sensibilidad; 18 contrastes de esfuerzo. Los IC95% son marginales, no intervalos simultáneos ajustados. Las sensibilidades de IA se añadieron tras revisar los modelos primarios.
- **Comparabilidad.** Sexo en 2022 equivale a mujeres/varones; en 2025 el indicador español permite varón/no varón, no una categoría femenina idéntica. Cambian códigos de educación parental y territorio; se utilizan las etiquetas armonizadas del repositorio. Los centros no se emparejan longitudinalmente. Cataluña se mantiene en la cifra nacional, sin publicar aquí sus resultados separados.
- **Cobertura y preguntas.** IA solo está medida en 2025, no es cero en 2022. Los indicadores digitales usan preguntas y umbrales explícitos; redes cambia ejemplos de plataformas. Las preguntas familiares tienen cobertura muy desigual. No se comparan directamente escalas de apoyo docente referidas a matemáticas en 2022 y ciencias en 2025.
- **Descomposición.** Kitagawa simétrica dentro de Q4; estimaciones puntuales, sin prueba de significación de componentes. Celdas pequeñas agrupadas. Las descomposiciones alternativas no se suman y no identifican efectos.
- **Estado de la fuente.** Extracto local de microdatos de la OCDE descargado el 8 de septiembre de 2026. El PUF español de 2025 tiene una observación menos que la cifra de la nota publicada; el motivo sigue sin resolverse. El análisis usa los 29.966 registros realmente disponibles, sin fabricar el que falta.

Se mantienen junto al informe las tablas completas, cobertura, especificaciones, código y cuaderno reproducible. El HTML contiene **solo agregados**; no incluye registros de estudiantes. Las pruebas de regresión se contrastan con una implementación independiente de MCO ponderados y con efectos de centro explícitos.''', False)
    runner = '''from pathlib import Path
import sys
sys.path.insert(0, str(Path("Global/pisa/analysis")))
from high_ses_hypotheses import run, run_ai_sensitivity
from threadpoolctl import threadpool_limits
out = Path("outputs/hipotesis_socioeconomicas")
with threadpool_limits(limits=1):
    run(out)
    run_ai_sensitivity(out)
'''
    source = {'id': 'analysis', 'label': 'Cálculos propios: PISA España 2022/2025 · pesos, PV y BRR',
        'path': 'Global/pisa/analysis/high_ses_hypotheses.py',
        'query': {'language': 'sql', 'engine': 'SQLite', 'sql': 'SELECT * FROM quartile_changes;',
            'description': 'Consulta de la tabla agregada de cuartiles en agregados-informe.sqlite. Las estimaciones de todas las figuras proceden del script Python high_ses_hypotheses.py, basado en spain_2022_2025_full.parquet y los PUF CY08MSP_STU_QQQ.SAV / CY09_MS_STU_PUF.sav. Código y cuaderno acompañan al informe. SHA256 de la entrada: ' + metadata['sha256'],
            'tables_used': ['quartile_changes'],
            'filters': ['España', 'Ciclos 2022 y 2025', 'Q1/Q4 relativos entre ESCS observado, salvo figuras que incluyen Q2/Q3 o definiciones alternativas'],
            'metric_definitions': ['Puntuaciones: media sobre 10 PV de estimadores ponderados', 'Porcentajes: denominador de respuestas válidas ponderadas por pregunta', 'Coeficientes de IA: asociaciones transversales, no cambios ni efectos causales'],
            'executed_at': stamp}}
    artifact = {'surface': 'report', 'manifest': {'version': 1, 'surface': 'report', 'title': title,
        'description': 'Siete hipótesis, diez gráficos y pruebas de sensibilidad. España, PISA 2025 frente a 2022.',
        'generatedAt': stamp, 'blocks': blocks, 'charts': charts, 'tables': tables, 'sources': [source] + plot_sources},
        'snapshot': {'version': 1, 'status': 'ready', 'generatedAt': stamp, 'datasets': datasets}, 'sources': [source] + plot_sources}
    database.close()
    (out / 'reproducir-desde-repositorio.py').write_text(runner)
    (out / 'codigo').mkdir(exist_ok=True)
    for filename in ['high_ses_hypotheses.py', 'spain_cycle_change.py', 'build_high_ses_report.py']:
        shutil.copy2(Path(__file__).with_name(filename), out / 'codigo' / filename)
    shutil.copy2(ROOT / 'tests/test_pisa_high_ses.py', out / 'codigo/test_pisa_high_ses.py')
    assert len(charts) == 10
    (out / 'artifact.json').write_text(json.dumps(artifact, ensure_ascii=False, indent=2))
    (out / 'lectura-del-informe.md').write_text('\n\n'.join(b['body'] for b in blocks if b['type'] == 'markdown') + '\n')
    (out / 'chart-contracts.json').write_text(json.dumps(contracts, ensure_ascii=False, indent=2))
    (out / 'report-notes.md').write_text('''Audience: Spanish general stakeholder. Purpose: exploratory mechanism triage, not causal attribution.
Skill path: metric diagnostics -> visualize data -> build report; companion notebook and data validation.
Spine: verified premise -> AI purpose/frequency -> SES measurement sensitivity -> composition -> screens -> study/absence -> effort -> family -> next tests and limits.
Seven hypotheses and ten native charts. The repeated bar family is intentional: all figures compare a small set of categories, estimates or alternative specifications. Do not interpolate across two independent samples or order nominal categories as a time series. Composition alone uses signed stacked bars. No dashboard or custom HTML renderer.
Q1 blue, Q4 orange consistently where those groups are series. Exact effects and uncertainty are given alongside graphics; marginal intervals are not FDR-adjusted. Rich plot datasets retain lower/upper limits and samples where defined. Supporting CSV files are the full precision source. No error-bar encoding is invented beyond the shared chart contract.
Primary narrative pinned by numeric assertions. Supplemental AI models added after initial model review; disclose exploratory status. Do not add nonidentifiable causal shares, mediation fractions, or a fictitious 2022 AI baseline.
''')
    # Companion notebook executes the full calculation again in a separate folder,
    # checks a second direct weighted estimate, then reconciles saved aggregates.
    nb = nbf.v4.new_notebook()
    nb.metadata['kernelspec'] = {'name': 'python3', 'display_name': 'Python 3', 'language': 'python'}
    nb.cells = [
        nbf.v4.new_markdown_cell('''# PISA 2025: siete hipótesis sobre la caída de Q4 en España

## tl;dr

Lectura cae 33,0 puntos en Q4 ESCS y 15,1 en Q1. La finalidad del uso de IA presenta asociaciones distintas y más negativas en Q4 al resumir/redactar. No hay medición de IA en 2022 para atribuir causalmente la caída. La clasificación familiar importa; composición, más horas de ocio y esfuerzo declarado no bastan como explicación.

## Context & Methods

Dos cortes transversales (2022/2025), España. Diez valores plausibles por materia, 80 pesos BRR de Fay (.5). Cuartiles relativos, límites fijos en réplicas. Intervalos absolutos sin error de enlace; no causalidad. El informe HTML contiene los gráficos nativos; este cuaderno reproduce los cálculos, no una segunda versión gráfica.
'''),
        nbf.v4.new_code_cell(f'''from pathlib import Path
import sys, json, tempfile
import numpy as np
import pandas as pd
from IPython.display import display
REPO = Path({str(ROOT)!r})
REPORT = Path({str(out)!r})
sys.path.insert(0, str(REPO / 'Global/pisa/analysis'))
import high_ses_hypotheses as h
from threadpoolctl import threadpool_limits
INPUT = REPO / 'data/Global/pisa/processed/analysis_ready/spain_2022_2025_full.parquet'
'''),
        nbf.v4.new_markdown_cell('## Data\n\nLa base contiene todas las variables originales de España de ambos ciclos y etiquetas armonizadas. Aquí se leen únicamente identificadores, pesos, ESCS y PV para una comprobación independiente. IA ausente en 2022 no significa no uso.'),
        nbf.v4.new_code_cell('''cols = ['pisa_year', 'CNTSCHID', 'CNTSTUID', 'nivel_socioeconomico', 'ESCS', 'ST438Q01DA'] + h.WEIGHTS + [f'PV{i}{dom}' for dom in h.DOMAINS for i in range(1,11)]
d = pd.read_parquet(INPUT, columns=cols)
assert not d.duplicated(['pisa_year', 'CNTSCHID', 'CNTSTUID']).any()
assert d[h.WEIGHTS].notna().all().all() and (d[h.WEIGHTS] >= 0).all().all()
assert d[d.pisa_year.eq(2022)].ST438Q01DA.isna().all()
display(d.groupby('pisa_year').agg(alumnos=('CNTSTUID', 'size'), centros=('CNTSCHID', 'nunique'), escs_observado=('ESCS','count')))
'''),
        nbf.v4.new_markdown_cell('## Results\n\nPrimero se ejecuta el análisis completo y sus sensibilidades en una carpeta temporal nueva. Ningún dato de entrada ni resultado entregado se sobrescribe.'),
        nbf.v4.new_code_cell('''REPRO = Path(tempfile.mkdtemp(prefix='pisa-high-ses-verification-'))
with threadpool_limits(limits=1):
    h.run(REPRO)
    h.run_ai_sensitivity(REPRO)
for expected in REPORT.glob('*.csv'):
    actual = REPRO / expected.name
    if actual.exists():
        pd.testing.assert_frame_equal(pd.read_csv(expected), pd.read_csv(actual), check_exact=False, atol=1e-8, rtol=1e-8)
print('Tablas reproducidas y reconciliadas con la entrega.')
'''),
        nbf.v4.new_code_cell('''# Cálculo independiente de la media (sin la función mean_draws).
means = {}
for year in [2022, 2025]:
    a = d[d.pisa_year.eq(year) & d.nivel_socioeconomico.eq('Q4')]
    means[year] = sum(np.average(a[f'PV{i}READ'], weights=a.W_FSTUWT) for i in range(1,11)) / 10
q = pd.read_csv(REPRO / 'quartile_changes.csv')
estimate = q.query("definition == 'ESCS' and quartile == 'Q4' and domain == 'READ'").estimate.iloc[0]
assert np.isclose(means[2025]-means[2022], estimate, atol=1e-10)
display(q.query("definition == 'ESCS' and domain == 'READ'"))
display(pd.read_csv(REPRO / 'high_low_contrasts.csv'))
'''),
        nbf.v4.new_code_cell('''ai = pd.read_csv(REPRO / 'ai_sensitivity.csv')
display(ai.query("domain == 'READ' and model == 'Mismo centro: semanal frente a nunca'"))
display(pd.read_csv(REPRO / 'ai_q4_q1_interactions.csv').query("domain == 'READ'"))
display(ai.query("domain == 'READ' and model == 'Cuatro finalidades y esfuerzo, muestra común'"))
'''),
        nbf.v4.new_code_cell('''composition = pd.read_csv(REPRO / 'q4_composition.csv')
assert np.allclose(composition.composition + composition.within, composition.total)
display(composition.query("domain == 'READ'"))
display(pd.read_csv(REPRO / 'behavior_changes.csv').query("quartile == 'Q4 menos Q1'"))
display(pd.read_csv(REPRO / 'effort_sensitivity.csv').query("domain == 'READ'"))
'''),
        nbf.v4.new_markdown_cell('''## Takeaways

1. IA para resumir/redactar merece seguimiento longitudinal; no se atribuyen puntos de la caída a esas asociaciones.
2. Separar recursos materiales, culturales y ocupación parental antes de hablar de renta.
3. No confundir cambios de respuestas y cobertura con cambios reales en las familias.

Validación: unicidad, pesos, ausencia de IA en 2022, reproducción completa, reconciliación de tablas y una media independiente. Pruebas de regresión en `tests/test_pisa_high_ses.py`. El informe explica multiplicidad, errores de enlace, falta de causalidad y límites de comparabilidad. La carpeta temporal de reproducción se conserva para auditoría.
''')]
    if not (out / 'analisis-reproducible.ipynb').exists():
        nbf.write(nb, out / 'analisis-reproducible.ipynb')
    print(json.dumps({'artifact': str(out / 'artifact.json'), 'charts': len(charts), 'tables': len(tables), 'notebook': str(out / 'analisis-reproducible.ipynb')}, ensure_ascii=False))


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('output', type=Path)
    build(p.parse_args().output)
