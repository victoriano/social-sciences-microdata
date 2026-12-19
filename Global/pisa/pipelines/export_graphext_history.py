"""Append all Spanish PISA cycles, using conservative explicit historical mappings."""
import argparse
import csv
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from extract_historical_spain import OUT, RAW, layout

YEARS = [2000,2003,2006,2009,2012,2015,2018,2022,2025]
# Reviewed construct-level matches; these do NOT establish scale invariance.
NUMERIC = ['AGE','ESCS','HISEI','HOMEPOS','GRADE','BELONG','BSMJ','ANXMAT','ICTRES']


def weighted_quartile(x,w):
    out = pd.Series(None,index=x.index,dtype=object)
    valid = x.between(-10,10) & w.notna() & (w>0)
    if valid.any():
        order = np.argsort(x[valid].to_numpy(),kind='stable')
        xx,ww = x[valid].to_numpy()[order],w[valid].to_numpy()[order]
        cuts = np.interp(np.array([.25,.5,.75])*ww.sum(),ww.cumsum(),xx)
        out.loc[valid] = ['Q'+str(i+1) for i in np.searchsorted(cuts,x[valid],side='right')]
    return out


def export(recent,output):
    output.mkdir(parents=True,exist_ok=True)
    base = pq.read_table(recent/'pisa_espana_73_variables.parquet')
    recent_df = base.to_pandas()
    cols = list(base.column_names)
    for domain in ['math','read','scie']:
        recent_df[f'numero_pv_{domain}'] = 10.
        recent_df[f'peso_{domain}'] = recent_df.W_FSTUWT
        cols += [f'numero_pv_{domain}',f'peso_{domain}']
    recent_df['aviso_ciclo'] = 'Muestras independientes; revisar comparabilidad de cada variable'
    cols += ['aviso_ciclo']
    frames, mappings, sources = [], [], []
    for year in YEARS[:-2]:
        path = OUT/f'spain_{year}.parquet'
        raw = pd.read_parquet(path)
        meta = json.loads((OUT/f'spain_{year}_metadata.json').read_text())
        if not meta['labels']:
            _,_,meta['labels'] = layout(RAW/'2000/student_questionnaire/PISA2000_SPSS_student_reading.txt')
        f = pd.DataFrame(index=range(len(raw)),columns=cols)
        def put(target,values,source,rule):
            f[target] = values
            mappings.append(dict(year=year,target=target,source=source,rule=rule,
                                 source_label=meta['labels'].get(source,'')))
        put('pisa_year',year,'constant','Ciclo')
        put('fila_origen',np.arange(len(raw)),'row','Fila base cero en el extracto histórico del ciclo; ver fuentes.json')
        school = 'CNTSCHID' if 'CNTSCHID' in raw else 'SCHOOLID'
        put('CNTSCHID',raw[school].astype('string'),school,'ID solo dentro del ciclo')
        put('W_FSTUWT',raw.W_FSTUWT,'W_FSTUWT','Peso general; en 2000 usar peso específico por materia')
        for domain in ['MATH','READ','SCIE']:
            pvs = sorted([n for n in raw if re.fullmatch(r'PV\d+'+domain,n)],key=lambda n:int(re.search(r'\d+',n)[0]))
            assert len(pvs) == (10 if year>=2015 else 5), (year,domain,pvs)
            matrix = raw[pvs].to_numpy(dtype=float)
            values = np.mean(matrix,axis=1)
            # PISA plausible values can be negative; this only catches unreplaced 9997 sentinels.
            assert np.all(np.abs(values[np.isfinite(values)])<9000), (year,domain)
            put(domain.lower()+'_exploracion',values,','.join(pvs),'Media de todos los PV; nula si falta alguno; no es nota individual')
            put('numero_pv_'+domain.lower(),float(len(pvs)),','.join(pvs),'Número de PV por diseño, no número de respuestas')
            weight = 'PESO_'+domain if year==2000 else 'W_FSTUWT'
            put('peso_'+domain.lower(),raw[weight],weight,'Peso del archivo de la materia en 2000; peso final en el resto')
        for n in NUMERIC:
            if n in raw:
                val = raw[n]
                if n=='AGE' and year==2000:
                    val = val/12
                put(n,val,n,'Mismo constructo, índice original NO reescalado entre ciclos' if n!='AGE' else 'Edad en años; en 2000 meses / 12')
        gender = 'ST03Q01' if year in (2000,2003) else 'ST004D01T' if year>=2015 else 'ST04Q01'
        assert set(raw[gender].dropna().unique()) <= {1,2}
        put('sexo',raw[gender].map({1:'No varón',2:'Varón'}),gender,'1 femenino / 2 masculino; No varón no tiene idéntica definición en 2025')
        if 'IMMIG' in raw:
            assert set(raw.IMMIG.dropna().unique()) <= {1,2,3}
            put('origen',raw.IMMIG.map({1:'Origen nativo',2:'Segunda generación',3:'Primera generación'}),'IMMIG','Clasificación migratoria; nulos preservados')
        if 'HISCED' in raw:
            assert set(raw.HISCED.dropna().unique()) <= set(range(7))
            put('educacion_familiar',raw.HISCED.map({0:'Hasta secundaria inferior',1:'Hasta secundaria inferior',2:'Hasta secundaria inferior',3:'Secundaria superior/postsecundaria',4:'Secundaria superior/postsecundaria',5:'Terciaria',6:'Terciaria'}),'HISCED','ISCED anterior: 0–2 bajo, 3–4 medio, 5–6 terciario; no comparar códigos con 2022/2025')
        if 'PARED' in raw:
            put('PAREDINT',raw.PARED,'PARED','Años de educación parental; escalas de equivalencia pueden cambiar')
        if 'REPEAT' in raw:
            assert set(raw.REPEAT.dropna().unique()) <= {0,1}
            # Match the existing derived categories exactly, not arbitrary new spellings.
            put('repeticion',raw.REPEAT.map({0:'No repetidor',1:'Repetidor'}),'REPEAT','0 no / 1 sí; verificar nombres frente a la versión reciente')
        if 'ESCS' in raw:
            put('nivel_socioeconomico',weighted_quartile(raw.ESCS,raw.W_FSTUWT),'ESCS,W_FSTUWT','Cuartiles ponderados dentro del ciclo; no renta ni puntos de corte fijos')
        warning = ('Matemáticas 2000 y ciencias 2000/2003 no enlazables directamente con las escalas posteriores; 2000 tiene submuestras y pesos por materia' if year in [2000,2003] else
                   'España 2018: incidencias de administración; cautela en comparación nacional en las tres materias' if year==2018 else
                   'Índices originales no reescalados; comprobar comparabilidad antes de interpretar tendencias')
        put('aviso_ciclo',warning,'methodology','Advertencia visible')
        for col in cols:
            if f[col].isna().all():
                mappings.append(dict(year=year,target=col,source='',rule='No integrado: ausente o correspondencia histórica no validada; NO equivale a cero',source_label=''))
        frames.append(f)
        sources.append(dict(year=year,rows=len(raw),extract=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),raw_source=meta.get('source'),control=meta.get('control'),domains=meta.get('domains')))
    frames.append(recent_df)
    combined = pd.concat(frames,ignore_index=True)
    # Enforce the original Arrow schema; no large_string columns from pandas.
    schema = pa.schema(list(base.schema)+[pa.field(n,pa.string() if n=='aviso_ciclo' else pa.float64()) for n in cols if n not in base.column_names])
    result = pa.Table.from_pandas(combined,schema=schema,preserve_index=False,safe=True)
    assert result.num_columns==80
    assert result.slice(result.num_rows-base.num_rows).select(base.column_names).equals(base)
    assert not combined.duplicated(['pisa_year','fila_origen']).any()
    target=output/'pisa_espana_2000_2025.parquet'
    pq.write_table(result,target,compression='zstd')
    assert pq.read_table(target).equals(result)
    dictionary=list(csv.DictReader((recent/'diccionario_73.csv').open()))
    for row in dictionary:
        row['nombre']=re.sub(r' \[Solo 20\d\d\]','',row['nombre'])
        row['descripcion']=row['descripcion'].split(' Cobertura no nula:')[0]
        if row['codigo']=='fila_origen':
            row['descripcion']='Fila base cero: para 2000–2018 en el extracto histórico del ciclo; para 2022/2025 en el fichero completo conjunto. Usar con pisa_year y fuentes.json, nunca como predictor.'
        if row['codigo'].endswith('_exploracion'):
            row['descripcion']='Media de los 5 PV (2000–2012) o 10 PV (desde 2015). No nota individual ni estimador de incertidumbre. Usar peso de la materia, especialmente en 2000. Revisar aviso_ciclo.'
    for n in cols:
        if n not in base.column_names:
            dictionary.append(dict(codigo=n,nombre=n.replace('_',' '),descripcion='Control de diseño; no predictor. Ver LEEME y aviso_ciclo.',grupo='06 · Diseño muestral',columnas_origen='Ver correspondencias_historicas.csv'))
    tags=defaultdict(list); coverage=[]
    for row in dictionary:
        n=row['codigo']; available=[]
        for y in YEARS:
            chunk=combined[combined.pisa_year==y]
            count=int(chunk[n].notna().sum())
            coverage.append(dict(year=y,column=n,observed=count,total=len(chunk),percent=round(count/len(chunk)*100,2)))
            if count: available.append(str(y))
        row['descripcion']+=' Años con valores integrados: '+', '.join(available)+'. Ausencia puede ser falta de medición o de correspondencia validada; no equivale a cero.'
        tags[row['grupo']].append(n)
        tags['Cobertura · '+' / '.join(available)].append(n)
    dump=lambda o:json.dumps(o,ensure_ascii=False)
    lines=[f'cast(ds.{n}, {{"type":"list[category]","separator":"|","brackets":"[]"}}) -> (ds.{n})' for n in ['recursos_hogar','posesiones_hogar','apoyo_familiar']]
    lines.append('configure_dataset_metadata(ds, '+dump({'label':'PISA España · Historia 2000–2025','description':'Nueve ciclos; 80 columnas. Correspondencias conservadoras. Ver avisos: España 2018, escalas previas y pesos 2000. IA solo 2025.'})+')')
    lines.append('configure_tagged_columns(ds, '+dump(dict(tags))+')')
    for row in dictionary:
        lines.append(f'configure_column_metadata(ds.{row["codigo"]}, '+dump({'label':row['nombre'],'description':row['descripcion']})+')')
    config='\n\n'.join(lines)+'\n'
    (output/'graphext_config_historico.txt').write_text(config)
    (output/'graphext_receta_historico.txt').write_text(config+'\ncreate_project(ds)\n')
    for filename,rows in [('diccionario.csv',dictionary),('cobertura_por_ciclo.csv',coverage),('correspondencias_historicas.csv',mappings)]:
        with (output/filename).open('w',newline='') as h:
            w=csv.DictWriter(h,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    sources.append(dict(years=[2022,2025],source=str(recent/'pisa_espana_73_variables.parquet'),sha256=hashlib.sha256((recent/'pisa_espana_73_variables.parquet').read_bytes()).hexdigest()))
    (output/'fuentes.json').write_text(json.dumps(sources,ensure_ascii=False,indent=2))
    summary=combined.groupby('pisa_year').size().to_dict()
    receipt=dict(rows=len(combined),columns=result.num_columns,counts=summary,bytes=target.stat().st_size,recent_73_unchanged=True,roundtrip_equal=True,graphext_engine_tested=False)
    (output/'validacion.json').write_text(json.dumps(receipt,indent=2))
    print(json.dumps(receipt,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--recent',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();export(a.recent,a.output)
