"""Read archival fixed-width/SPSS files without executing SPSS control code."""
import json
import re
from pathlib import Path
import pandas as pd
import pyreadstat

ROOT = Path(__file__).resolve().parents[3]
RAW = ROOT / 'data/Global/pisa/historical_raw'
OUT = ROOT / 'data/Global/pisa/processed/historical_spain'


def layout(control):
    text = control.read_text(encoding='utf-8-sig', errors='replace')
    fields = []
    for line in text.splitlines():
        m = re.match(r'^\s*/?([A-Za-z][\w]*)\s+(\d+)\s*-\s*(\d+)\s*(\([^)]*\))?\s*\.?\s*$', line)
        if m:
            fields.append((m[1].upper(), int(m[2])-1, int(m[3]), 'A' in (m[4] or '').upper()))
    assert len(fields) > 50 and len({f[0] for f in fields}) == len(fields)
    names = [f[0] for f in fields]
    missing = {}
    for statement in re.findall(r'MISSING\s+VALUES\s+(.*?)(?:\.\s*(?:\n|$))', text, re.I | re.S):
        for variables, vals in re.findall(r'([^()]+)\(([^()]+)\)', statement):
            toks = re.findall(r'[A-Za-z][\w]*', variables.upper())
            expanded, i = [], 0
            while i < len(toks):
                if i+2 < len(toks) and toks[i+1] == 'TO':
                    expanded += names[names.index(toks[i]):names.index(toks[i+2])+1]
                    i += 3
                else:
                    expanded.append(toks[i]); i += 1
            numbers = re.findall(r'-?\d+(?:\.\d+)?', vals)
            for n in expanded:
                if n in names:
                    missing[n] = numbers
    label_section = re.search(r'VARIABLE\s+LABELS\s+(.*?)(?:VALUE\s+LABELS|MISSING\s+VALUES)', text, re.I | re.S)
    labels = {}
    if label_section:
        for m in re.finditer(r'^\s*/?([\w]+)\s+[\'"](.+?)[\'"]\s*\.?\s*$', label_section[1], re.M):
            labels[m[1].upper()] = m[2]
    return fields, missing, labels


def fixed(source, control):
    fields, missing, labels = layout(control)
    country = next((f for f in fields if f[0] == 'CNT'), None) or next(f for f in fields if f[0] == 'COUNTRY')
    rows = []
    with source.open(encoding='latin1') as handle:
        for line in handle:
            if line[country[1]:country[2]].strip() in ('ESP', '724'):
                # Archives omit trailing padding in the final field.
                assert len(line.rstrip('\r\n')) >= max(f[1] for f in fields)
                line = line.rstrip('\r\n').ljust(max(f[2] for f in fields))
                rows.append([line[a:b].strip() for n,a,b,s in fields])
    frame = pd.DataFrame(rows, columns=[f[0] for f in fields])
    assert len(frame)
    for n,a,b,string in fields:
        if string:
            frame[n] = frame[n].replace([''] + missing.get(n, []), None)
        else:
            frame[n] = pd.to_numeric(frame[n].replace('', None), errors='raise')
            frame[n] = frame[n].mask(frame[n].isin([float(v) for v in missing.get(n, [])]))
    return frame, {'labels': labels, 'missing': missing, 'source': str(source), 'control': str(control)}


def sav(source):
    cnt, _ = pyreadstat.read_sav(str(source), usecols=['CNT'])
    indices = cnt.index[cnt.CNT.eq('ESP')].to_numpy()
    import numpy as np
    frames = []
    for run in np.split(indices, np.flatnonzero(np.diff(indices) != 1)+1):
        f, meta = pyreadstat.read_sav(str(source), row_offset=int(run[0]), row_limit=len(run))
        assert f.CNT.eq('ESP').all()
        frames.append(f)
    frame = pd.concat(frames, ignore_index=True)
    frame.columns = frame.columns.str.upper()
    return frame, {'labels': {k.upper():v for k,v in meta.column_names_to_labels.items()},
                   'value_labels': {k.upper():v for k,v in meta.variable_value_labels.items()}, 'source': str(source)}


def run():
    OUT.mkdir(parents=True, exist_ok=True)
    for year in [2000,2003,2006,2009,2012,2015,2018]:
        if (OUT / f'spain_{year}.parquet').exists() and (OUT / f'spain_{year}_metadata.json').exists():
            print('cached', year, flush=True); continue
        folder = RAW / str(year)
        if year == 2000:
            frames = {}
            metas = {}
            for domain, name in [('READ','reading'),('MATH','mathematics'),('SCIE','science')]:
                path = folder / 'student_questionnaire'
                f,m = fixed(path / f'intstud_{domain.lower()}_v3.txt', path / f'PISA2000_SPSS_student_{name}.txt')
                keys = ['COUNTRY','SCHOOLID','STIDSTD']
                assert not f.duplicated(keys).any()
                f[f'PESO_{domain}'] = f['W_FSTUWT']
                frames[domain] = f; metas[domain] = m
            frame = frames['READ']
            for domain in ['MATH','SCIE']:
                f = frames[domain]
                cols = [c for c in f if re.fullmatch(r'PV\d+'+domain,c)] + [f'PESO_{domain}']
                assert set(map(tuple,f[keys].to_numpy())) <= set(map(tuple,frame[keys].to_numpy()))
                frame = frame.merge(f[keys+cols], on=keys, how='left', validate='one_to_one')
            meta = dict(metas['READ']); meta['domains'] = metas
        elif year >= 2015:
            source = next(folder.rglob('*STU_QQQ.sav'))
            frame, meta = sav(source)
        else:
            control = next(p for p in folder.rglob('*.txt') if 'SPSS' in p.name)
            source = next(p for p in folder.rglob('*.txt') if p != control and p.name.startswith('INT_'))
            frame, meta = fixed(source,control)
        keys = ['CNTSCHID','CNTSTUID'] if year >= 2015 else ['SCHOOLID','STIDSTD']
        assert not frame.duplicated(keys).any() and not frame[keys].isna().any().any()
        frame.to_parquet(OUT / f'spain_{year}.parquet', index=False)
        (OUT / f'spain_{year}_metadata.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2))
        print(year,len(frame),len(frame.columns),flush=True)


if __name__ == '__main__':
    run()
