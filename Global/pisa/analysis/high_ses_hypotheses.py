"""Exploratory hypotheses on Spain's Q4 PISA decline: PV/BRR survey analysis.

Read-only inputs. No causal identification; all selection/threshold choices are explicit.
Fay=0.5, 80 replicates, 10 PVs. Trend CIs omit linking error. Difference-in-gap
contrasts cancel a common additive linking error. Quartile thresholds held fixed
in replicates; alternative SES definitions test sensitivity, not scale invariance.
"""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import norm
from statsmodels.stats.multitest import multipletests
from threadpoolctl import threadpool_limits
from spain_cycle_change import mean_draws, summarize, difference, WEIGHTS, DOMAINS, DATA

AI = {f'ST438Q0{i}DA': label for i,label in enumerate(['Resumir textos','Investigar un tema','Redactar trabajos','Ayudar a aprender'],1)}
DOMAIN_NAMES={'MATH':'Matemáticas','READ':'Lectura','SCIE':'Ciencias'}
BEHAVIORS = {
 'ST326Q01JA': ('Digital para aprender en el centro >3 h/día',1,9,lambda x:x>=5,'Digital'),
 'ST326Q02JA': ('Digital para estudiar fuera del centro >3 h/día',1,9,lambda x:x>=5,'Digital'),
 'ST326Q05JA': ('Ocio digital fuera del centro >3 h/día',1,9,lambda x:x>=5,'Digital'),
 'IC177Q05JA': ('Redes y comunicación >3 h/día',1,6,lambda x:x>=4,'Digital'),
 'ST296Q04JA': ('Deberes de todas las materias >2 h/día',1,6,lambda x:x>=4,'Hábitos'),
 'ST322Q02JA': ('Siempre o casi siempre silencia avisos al dormir',1,5,lambda x:x==5,'Hábitos'),
 'ST062Q01TA': ('Ha faltado algún día completo en dos semanas',1,4,lambda x:x>=2,'Hábitos'),
 'ST331Q01JA': ('Esfuerzo en PISA ≤5 sobre 10',1,10,lambda x:x<=5,'Esfuerzo'),
 'EFFORT1': ('Esfuerzo ≤5 justo después de la prueba',1,10,lambda x:x<=5,'Esfuerzo'),
 'ST331Q03JA': ('Esfuerzo en cuestionario ≤5 sobre 10',1,10,lambda x:x<=5,'Esfuerzo'),
 'ST300Q01JA': ('Familia: progreso escolar, semanal o diario',1,5,lambda x:x>=4,'Familia'),
 'ST300Q05JA': ('Familia: problemas escolares, semanal o diario',1,5,lambda x:x>=4,'Familia'),
 'ST300Q08JA': ('Familia: interés por aprendizaje, semanal o diario',1,5,lambda x:x>=4,'Familia'),
 'ST300Q09JA': ('Familia: educación futura, semanal o diario',1,5,lambda x:x>=4,'Familia'),
 'ST300Q10JA': ('Familia: qué hizo hoy, semanal o diario',1,5,lambda x:x>=4,'Familia'),
}


def interval(draws):
    p,se=summarize(draws)
    return dict(estimate=p,se=se,lo=p-1.96*se,hi=p+1.96*se,p=2*norm.sf(abs(p/se)) if se else 1.)


def trend(a,b):
    v,se,lo,hi=difference(a,b)
    return dict(estimate=v,se=se,lo=lo,hi=hi,p=2*norm.sf(abs(v/se)) if se else 1.)


def add_bh(frame):
    if 'p' in frame:
        frame['q_bh']=multipletests(frame.p,method='fdr_bh')[1]
    return frame


def quartiles(x,w):
    valid=x.notna() & w.gt(0)
    order=np.argsort(x[valid].to_numpy(),kind='stable')
    vals=x[valid].to_numpy()[order];weights=w[valid].to_numpy()[order]
    cuts=np.interp([.25,.5,.75],weights.cumsum()/weights.sum(),vals)
    out=pd.Series('Sin dato',index=x.index)
    out.loc[valid]=['Q'+str(i+1) for i in np.searchsorted(cuts,x[valid],side='right')]
    return out,cuts


def controls(f, mode='full'):
    x=pd.DataFrame(index=f.index)
    x['ESCS']=f.ESCS; x['ESCS2']=f.ESCS**2
    if mode!='escs':
        x['AGE']=f.AGE-15.8
        dims=['sexo','origen']+(['region','sector'] if mode=='full' else [])
        x=pd.concat([x,pd.get_dummies(f[dims].fillna('Sin dato'),drop_first=True,dtype=float)],axis=1)
    return x


def wls_draws(x,y,w,school=None):
    """Solve all 30 PV outcomes for each final/replicate weight; optional school FE.

    Weighted within-school projection is recomputed per replicate, avoiding
    unweighted demeaning or treating schools as independent students.
    """
    x=np.asarray(x,float);y=np.asarray(y,float)
    assert np.isfinite(x).all() and np.isfinite(y).all()
    result=[]
    if school is not None:
        groups,_=pd.factorize(school,sort=True); ng=int(groups.max()+1)
    for r in range(w.shape[1]):
        weight=w[:,r]/w[:,r].sum()
        xx=x;yy=y
        if school is not None:
            den=np.bincount(groups,weights=weight,minlength=ng)
            xm=np.stack([np.bincount(groups,weights=weight*x[:,j],minlength=ng) for j in range(x.shape[1])],axis=1)
            ym=np.stack([np.bincount(groups,weights=weight*y[:,j],minlength=ng) for j in range(y.shape[1])],axis=1)
            xm=np.divide(xm,den[:,None],out=np.zeros_like(xm),where=den[:,None]>0)
            ym=np.divide(ym,den[:,None],out=np.zeros_like(ym),where=den[:,None]>0)
            xx=x-xm[groups];yy=y-ym[groups]
        a=xx.T@(weight[:,None]*xx); b=xx.T@(weight[:,None]*yy)
        # Constant or absent dummy columns are removed by the caller.
        if np.linalg.matrix_rank(a)<a.shape[0]:
            raise ValueError('Rank deficient weighted regression')
        result.append(np.linalg.solve(a,b))
    return np.stack(result)


def composition(frames,dims):
    """Exact symmetric Kitagawa decomposition within Q4; point estimates only."""
    fs={y:f[f.nivel_socioeconomico.eq('Q4')].copy() for y,f in frames.items()}
    keys={y:f[list(dims)].fillna('Sin dato').astype(str).agg(' | '.join,axis=1) for y,f in fs.items()}
    counts={y:k.value_counts() for y,k in keys.items()}
    retain={k for k in set(keys[2022])|set(keys[2025]) if min(counts[2022].get(k,0),counts[2025].get(k,0))>=100}
    keys={y:k.where(k.isin(retain),'Celdas pequeñas agrupadas') for y,k in keys.items()}
    cells=sorted(set(keys[2022])|set(keys[2025]))
    rows=[]
    for domain in DOMAINS:
        mu={};share={}
        for y,f in fs.items():
            w=f.W_FSTUWT.to_numpy(); pv=f[[f'PV{i}{domain}' for i in range(1,11)]].to_numpy()
            mu[y]=[];share[y]=[]
            for cell in cells:
                mask=keys[y].eq(cell).to_numpy()
                assert mask.any()
                mu[y].append(np.average(pv[mask],axis=0,weights=w[mask]).mean())
                share[y].append(w[mask].sum()/w.sum())
            mu[y]=np.array(mu[y]);share[y]=np.array(share[y])
        c=((share[2025]-share[2022])*(mu[2025]+mu[2022])/2).sum()
        v=((share[2025]+share[2022])*(mu[2025]-mu[2022])/2).sum()
        direct=sum(sign*np.average(fs[y][[f'PV{i}{domain}' for i in range(1,11)]],axis=0,weights=fs[y].W_FSTUWT).mean() for y,sign in [(2022,-1),(2025,1)])
        assert np.isclose(c+v,direct,atol=1e-9)
        rows.append(dict(specification=' + '.join(dims),domain=domain,composition=c,within=v,total=direct,cells=len(cells),n2022=len(fs[2022]),n2025=len(fs[2025])))
    return rows


def run(output):
    output.mkdir(parents=True,exist_ok=True)
    source=DATA/'spain_2022_2025_full.parquet'
    d=pd.read_parquet(source)
    assert not d.duplicated(['pisa_year','CNTSCHID','CNTSTUID']).any()
    f={y:d[d.pisa_year.eq(y)].reset_index(drop=True) for y in (2022,2025)}
    for frame in f.values():
        assert frame[WEIGHTS].notna().all().all() and (frame[WEIGHTS]>=0).all().all()
        assert frame.W_FSTUWT.gt(0).all()
    def save(name,rows,bh=False):
        frame=pd.DataFrame(rows)
        if bh: frame=add_bh(frame)
        frame.to_csv(output/(name+'.csv'),index=False)
        return frame
    # 1. Reproduce the premise and its sensitivity to high/low definitions.
    groups=[]; contrasts=[]; details=[]
    definitions={'ESCS':'ESCS','Ocupación parental':'HISEI','Posesiones del hogar':'HOMEPOS'}
    for label,col in definitions.items():
        qs={}
        for y,fr in f.items():
            qs[y],cuts=quartiles(fr[col],fr.W_FSTUWT)
            if col=='ESCS':
                assert qs[y].equals(fr.nivel_socioeconomico)
            for q in ['Q1','Q2','Q3','Q4']:
                mask=qs[y].eq(q)
                details.append(dict(definition=label,year=y,quartile=q,n=int(mask.sum()),share=fr.loc[mask,'W_FSTUWT'].sum()/fr.W_FSTUWT.sum(),cuts=json.dumps(cuts.tolist())))
        for domain in DOMAINS:
            samples={}
            for q in ['Q1','Q2','Q3','Q4']:
                draws={}
                for y,fr in f.items():
                    mask=qs[y].eq(q);a=fr[mask]
                    draws[y]=mean_draws(a[[f'PV{i}{domain}' for i in range(1,11)]].to_numpy(),a[WEIGHTS].to_numpy())
                samples[q]=draws
                groups.append(dict(definition=label,quartile=q,domain=domain,mean2022=summarize(draws[2022])[0],mean2025=summarize(draws[2025])[0],**trend(draws[2022],draws[2025])))
            contrasts.append(dict(definition=label,domain=domain,**trend(samples['Q4'][2022]-samples['Q1'][2022],samples['Q4'][2025]-samples['Q1'][2025])))
    save('quartile_changes',groups); save('high_low_contrasts',contrasts,True);save('group_definition_audit',details)
    print('Quartile pattern and alternative definitions complete',flush=True)
    # 2. Composition shifts within Q4, multiple alternative groupings, not additive.
    decomps=[]
    for dims in [('sexo','origen'),('sexo','origen','sector'),('region',),('region','sexo','origen'),('educacion_familiar',)]:
        decomps+=composition(f,dims)
    save('q4_composition',decomps)
    # 3. Behavioral prevalence and missingness, Q1 vs Q4 on identical wording/codes.
    behaviors=[]; behavior_changes=[]; effort=[]
    for code,(label,lo,hi,fn,kind) in BEHAVIORS.items():
        records={}
        for q in ['Q1','Q4']:
            records[q]={}
            for y,fr in f.items():
                a=fr[fr.nivel_socioeconomico.eq(q)]
                valid=a[code].between(lo,hi)
                dr=mean_draws(fn(a.loc[valid,code]).to_numpy(float),a.loc[valid,WEIGHTS].to_numpy())
                records[q][y]=dr
                cov=a.loc[valid,'W_FSTUWT'].sum()/a.W_FSTUWT.sum()
                behaviors.append(dict(variable=code,label=label,kind=kind,quartile=q,year=y,n=int(valid.sum()),coverage=cov,**interval(dr)))
                if kind=='Esfuerzo':
                    effort.append(dict(variable=code,quartile=q,year=y,n=int(valid.sum()),coverage=cov,**interval(mean_draws(a.loc[valid,code].to_numpy(),a.loc[valid,WEIGHTS].to_numpy()))))
            behavior_changes.append(dict(variable=code,label=label,kind=kind,quartile=q,**trend(records[q][2022],records[q][2025])))
        behavior_changes.append(dict(variable=code,label=label,kind=kind,quartile='Q4 menos Q1',**trend(records['Q4'][2022]-records['Q1'][2022],records['Q4'][2025]-records['Q1'][2025])))
    save('behavior_prevalence',behaviors);save('behavior_changes',behavior_changes,True);save('effort_means',effort)
    print('Composition and behavioral changes complete',flush=True)
    # 4. AI adoption and adjusted performance associations, no fictitious 2022 zeros.
    adoption=[]; associations=[]; samples=[]
    fr=f[2025]
    for code,label in AI.items():
        assert f[2022][code].isna().all()
        for q in ['Q1','Q2','Q3','Q4']:
            a=fr[fr.nivel_socioeconomico.eq(q)];valid=a[code].between(1,5)
            for metric,fn in [('Semanal o diario',lambda v:v>=4),('Diario',lambda v:v==5),('Nunca o casi nunca',lambda v:v==1)]:
                dr=mean_draws(fn(a.loc[valid,code]).to_numpy(float),a.loc[valid,WEIGHTS].to_numpy())
                adoption.append(dict(variable=code,purpose=label,quartile=q,metric=metric,n=int(valid.sum()),coverage=a.loc[valid,'W_FSTUWT'].sum()/a.W_FSTUWT.sum(),**interval(dr)))
        for population,mode,school in [('España','escs',False),('España','full',False),('Q4','full',False),('Q4','within',True)]:
            valid=fr[code].between(1,5)&fr.ESCS.notna()&fr.AGE.notna()
            if population=='Q4':valid &= fr.nivel_socioeconomico.eq('Q4')
            a=fr[valid].copy()
            x=controls(a,mode)
            x.insert(0,'semanal',a[code].ge(4).astype(float))
            x.insert(1,'ocasional',a[code].between(2,3).astype(float))
            # Same labels reused as reference, no artificial numeric scale assumption.
            x=x.loc[:,x.nunique()>1]
            if not school:x.insert(0,'intercept',1.)
            y=a[[f'PV{i}{dom}' for dom in DOMAINS for i in range(1,11)]].to_numpy()
            dr=wls_draws(x,y,a[WEIGHTS].to_numpy(),a.CNTSCHID if school else None)
            samples.append(dict(variable=code,population=population,model='Mismo centro' if school else mode,n=len(a),schools=a.CNTSCHID.nunique(),never=int(a[code].eq(1).sum()),weekly=int(a[code].ge(4).sum()),columns=' | '.join(x.columns)))
            for domidx,dom in enumerate(DOMAINS):
                for term in ['semanal','ocasional']:
                    coef=dr[:,x.columns.get_loc(term),domidx*10:(domidx+1)*10]
                    associations.append(dict(variable=code,purpose=label,population=population,model='Mismo centro' if school else mode,frequency=term,domain=dom,n=len(a),**interval(coef)))
        print('AI models complete:',label,flush=True)
    save('ai_adoption',adoption);save('ai_associations',associations,True);save('regression_samples',samples)
    # 5. Does reported test effort account statistically for the extra Q4 decline?
    sensitivity=[]
    for effort_code in ['ST331Q01JA','EFFORT1']:
        model_draws={}
        for model in ['Misma muestra, sin esfuerzo','Misma muestra, con esfuerzo']:
            model_draws[model]={}
            for y,fr in f.items():
                valid=fr.nivel_socioeconomico.isin(['Q1','Q4'])&fr[effort_code].between(1,10)&fr.AGE.notna()
                a=fr[valid]
                x=pd.get_dummies(a[['sexo','origen','region','sector']],drop_first=True,dtype=float)
                x['AGE']=a.AGE-15.8
                x.insert(0,'q4',a.nivel_socioeconomico.eq('Q4').astype(float))
                if model.endswith('con esfuerzo'):
                    cats=pd.Categorical(a[effort_code],categories=list(range(1,11)))
                    extras=pd.get_dummies(cats,prefix='effort',drop_first=True,dtype=float); extras.index=a.index
                    x=pd.concat([x,extras],axis=1)
                x=x.loc[:,x.nunique()>1];x.insert(0,'intercept',1.)
                dr=wls_draws(x,a[[f'PV{i}{dom}' for dom in DOMAINS for i in range(1,11)]].to_numpy(),a[WEIGHTS].to_numpy())
                model_draws[model][y]=dr[:,x.columns.get_loc('q4'),:]
            for domidx,dom in enumerate(DOMAINS):
                sl=slice(domidx*10,(domidx+1)*10)
                sensitivity.append(dict(variable=effort_code,model=model,domain=dom,**trend(model_draws[model][2022][:,sl],model_draws[model][2025][:,sl])))
        # Difference of adjusted/unadjusted contrasts, retaining within-year covariance.
        for domidx,dom in enumerate(DOMAINS):
            sl=slice(domidx*10,(domidx+1)*10)
            diff={y:model_draws['Misma muestra, con esfuerzo'][y][:,sl]-model_draws['Misma muestra, sin esfuerzo'][y][:,sl] for y in (2022,2025)}
            sensitivity.append(dict(variable=effort_code,model='Atenuación al ajustar esfuerzo',domain=dom,**trend(diff[2022],diff[2025])))
    save('effort_sensitivity',sensitivity,True)
    metadata=dict(source=str(source),sha256=hashlib.sha256(source.read_bytes()).hexdigest(),rows_by_year={y:len(a) for y,a in f.items()},hypotheses=['Measurement/definition','Composition','AI adoption/use type','Digital/family habits','Test effort'],design='10 PV; 80 Fay BRR replicates (Fay=.5); independent cycles; conditional quartile boundaries; no linking error in absolute trend CIs; no causal identification')
    (output/'analysis_metadata.json').write_text(json.dumps(metadata,indent=2))
    print('Complete:',output,flush=True)


def run_ai_sensitivity(output):
    """Targeted sensitivity, not a search across all questionnaire columns.

    Compare Q4 with Q1 using paired replicate draws; separate every frequency;
    and mutually adjust the four AI purposes plus reported effort in Q4.
    These remain cross-sectional associations, never an estimate of the trend
    caused by AI. Added after reviewing the primary purpose-specific models.
    """
    output.mkdir(parents=True,exist_ok=True)
    # The individual cycle file is raw: use the already harmonised union.
    f=pd.read_parquet(DATA/'spain_2022_2025_full.parquet')
    f=f[f.pisa_year.eq(2025)].reset_index(drop=True)
    rows=[]; interactions=[]; adoption_gaps=[]
    for code,label in AI.items():
        binary={}; rates={}; sizes={}
        for q in ['Q1','Q4']:
            valid=f.nivel_socioeconomico.eq(q)&f[code].between(1,5)&f.ESCS.notna()&f.AGE.notna()
            a=f[valid];x=controls(a,'within')
            x.insert(0,'semanal',a[code].ge(4).astype(float));x.insert(1,'ocasional',a[code].between(2,3).astype(float))
            x=x.loc[:,x.nunique()>1]
            dr=wls_draws(x,a[[f'PV{i}{dom}' for dom in DOMAINS for i in range(1,11)]].to_numpy(),a[WEIGHTS].to_numpy(),a.CNTSCHID)
            binary[q]=dr[:,x.columns.get_loc('semanal'),:]
            rates[q]=mean_draws(a[code].ge(4).to_numpy(float),a[WEIGHTS].to_numpy())
            sizes[q]=len(a)
        adoption_gaps.append(dict(variable=code,purpose=label,**interval(rates['Q4']-rates['Q1'])))
        for j,dom in enumerate(DOMAINS):
            sl=slice(j*10,(j+1)*10)
            for q in ['Q1','Q4']:
                rows.append(dict(variable=code,purpose=label,population=q,model='Mismo centro: semanal frente a nunca',frequency='Semanal o diario',domain=dom,n=sizes[q],**interval(binary[q][:,sl])))
            interactions.append(dict(variable=code,purpose=label,domain=dom,**interval(binary['Q4'][:,sl]-binary['Q1'][:,sl])))
        # Dose categories: no linearity or equal spacing assumption.
        valid=f.nivel_socioeconomico.eq('Q4')&f[code].between(1,5)&f.ESCS.notna()&f.AGE.notna()
        a=f[valid];x=controls(a,'within')
        freqs={2:'1–2 veces/año',3:'1–2 veces/mes',4:'1–2 veces/semana',5:'A diario o casi'}
        for v in freqs:x['dose'+str(v)]=a[code].eq(v).astype(float)
        x=x.loc[:,x.nunique()>1]
        dr=wls_draws(x,a[[f'PV{i}{dom}' for dom in DOMAINS for i in range(1,11)]].to_numpy(),a[WEIGHTS].to_numpy(),a.CNTSCHID)
        for j,dom in enumerate(DOMAINS):
            for v,frequency in freqs.items():
                rows.append(dict(variable=code,purpose=label,population='Q4',model='Mismo centro: frecuencias separadas',frequency=frequency,domain=dom,n=len(a),**interval(dr[:,x.columns.get_loc('dose'+str(v)),j*10:(j+1)*10])))
        print('AI sensitivity:',label,flush=True)
    # Matched complete-case sample for separate vs simultaneous purposes+effort.
    valid=f.nivel_socioeconomico.eq('Q4')&f.ESCS.notna()&f.AGE.notna()&f.EFFORT1.between(1,10)
    for code in AI:valid &= f[code].between(1,5)
    a=f[valid]
    for model in ['Cada finalidad, muestra común','Cuatro finalidades y esfuerzo, muestra común']:
        for code,label in AI.items():
            x=controls(a,'within')
            for c in (AI if model.startswith('Cuatro') else [code]):
                x[c+'_weekly']=a[c].ge(4).astype(float);x[c+'_occasional']=a[c].between(2,3).astype(float)
            if model.startswith('Cuatro'):
                extra=pd.get_dummies(a.EFFORT1.astype(int).astype(str),prefix='effort',drop_first=True,dtype=float)
                x=pd.concat([x,extra],axis=1)
            x=x.loc[:,x.nunique()>1]
            dr=wls_draws(x,a[[f'PV{i}{dom}' for dom in DOMAINS for i in range(1,11)]].to_numpy(),a[WEIGHTS].to_numpy(),a.CNTSCHID)
            for j,dom in enumerate(DOMAINS):
                rows.append(dict(variable=code,purpose=label,population='Q4',model=model,frequency='Semanal o diario',domain=dom,n=len(a),**interval(dr[:,x.columns.get_loc(code+'_weekly'),j*10:(j+1)*10])))
    add_bh(pd.DataFrame(rows)).to_csv(output/'ai_sensitivity.csv',index=False)
    add_bh(pd.DataFrame(interactions)).to_csv(output/'ai_q4_q1_interactions.csv',index=False)
    add_bh(pd.DataFrame(adoption_gaps)).to_csv(output/'ai_adoption_gaps.csv',index=False)
    print('AI sensitivities complete',flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True)
    p.add_argument('--ai-sensitivity-only',action='store_true');a=p.parse_args()
    with threadpool_limits(limits=1):
        if a.ai_sensitivity_only: run_ai_sensitivity(a.output)
        else: run(a.output)
