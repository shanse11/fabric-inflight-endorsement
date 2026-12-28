"""Reconstruct design and statistics independently, without importing project modules."""
import csv
from collections import defaultdict, Counter
from itertools import product
from math import isclose, fsum
from pathlib import Path
import numpy as np
from PIL import Image


def records(name):
    with open(name+'.csv') as f:
        return list(csv.DictReader(f))


def check(v,w):
    assert isclose(float(v),float(w),abs_tol=1e-10,rel_tol=2e-12),(v,w)


def key(r):
    return tuple(r[k] for k in ('experiment','arm','D','alpha','rho','acc','k','age','retry'))


def design():
    out=set()
    def add(e,arm,d,a=1.2,r=.7,acc=.85,k=1,age=8,retry='fixed'):
        out.add(tuple(map(str,('E'+str(e),arm,d,a,r,acc,k,age,retry))))
    for d in [.25,.5,.75,1,1.25,1.5,2]:
        for arm in ['aligned','tick']:
            add(1,arm,d)
    for d,a,r in product([1,2],[0,.8,1.2,1.6],[.2,.4,.7,.95]):
        add(2,'map',d,a,r)
    for acc in [.5,.6,.7,.8,.85,.9,.95,1]:
        add(3,'accuracy',1,acc=acc)
    for d in (1,2):
        for k,age in product([1,2,3,4,6,10],[2,4,8,16,32,'off']):
            if k==1:
                add(4,'aging',d,age=age)
            if age==8:
                add(4,'threshold',d,k=k)
            if d==2 and k!=1 and age!=8:
                add(4,'interaction',2,k=k,age=age)
        for retry in ['fixed','exp','jitter']:
            add(5,'retry',d+1,retry=retry)
    for arm,d,a,r in product(['stress','nominal'],[.5,1,2],[.8,1.2],[.4,.7]):
        add(6,arm,d,a,r)
    return out


raw=records('results_raw')
sums=records('results_summary')
pairs=records('paired_diffs')
dec=records('decisions')
assert (len(raw),len(sums),len(pairs),len(dec))==(7980,266,133,133)
expected=design()
assert set(map(key,dec))==set(map(key,pairs))==set(map(key,raw))==expected
summaries={(key(r),r['policy']):r for r in sums}
assert len(summaries)==266
diffs={key(r):r for r in pairs}
names=list(raw[0])
metrics=names[names.index('trace_id')+1:]
assert set('invalid_rate expiry_rate same_rate waste throughput hot_p50 cold_p50 hot_p99 cold_p99 p50 p99 forced abandonment deadline_rate slot_util block_util'.split())<=set(metrics)
cells=defaultdict(dict)
traces={}
for r in raw:
    label=key(r),r['policy']
    s=int(r['seed'])
    assert s not in cells[label]
    cells[label][s]=r
    tkey=tuple(r[k] for k in ('alpha','rho','acc','keys','arrival_bin','arrival_rate','seed'))
    assert len(r['trace_id'])==64 and traces.setdefault(tkey,r['trace_id'])==r['trace_id']
    v={k:float(r[k]) for k in metrics}
    n,bad,total=v['arrivals'],v['invalid'],v['submitted']
    assert total==v['endorsements']==n+v['retries']==bad+v['success']
    assert bad==v['same_block']+v['inflight_expiry'] and n==v['abandoned']+v['success']
    assert v['total_time']==sum(v[k] for k in ('order_wait','backoff_wait','resource_wait','gate_wait'))+total*float(r['D'])
    for k,num,den in [('invalid_rate',bad,total),('same_rate',v['same_block'],total),
                      ('expiry_rate',v['inflight_expiry'],total),('waste',bad,total),
                      ('throughput',v['success'],v['blocks_elapsed']),('abandonment',v['abandoned'],n),
                      ('deadline_rate',v['deadline_misses'],n)]:
        check(v[k],num/den)
    assert all(0<=v[k]<=1 for k in ('cap_bound','slot_bound','block_util','slot_util'))
    assert v['peak_slots']<=int(r['slots'])
    if r['age']=='off' or r['policy']=='G_group':
        assert v['forced']==0
    if r['retry']=='fixed':
        assert v['backoff_wait']==v['retries']
assert set(cells)==set(summaries)
seeds=set(range(3000,3030))


def validate(table,arr):
    assert table['n']=='30' and np.isfinite(arr).all()
    mu=arr.mean(axis=0)
    ci=2.045229642132703*arr.std(axis=0,ddof=1)/np.sqrt(30)
    for suffix,vector in [('mean',mu),('lo',mu-ci),('hi',mu+ci)]:
        np.testing.assert_allclose([float(table[m+'_'+suffix]) for m in metrics],
                                   vector,atol=1e-9,rtol=1e-11)


def avg(rows,k):
    return fsum(float(r[k]) for r in rows.values())/30


passes=[]
for r in dec:
    k=key(r)
    p='BG'+r['k']
    assert r['candidate']==diffs[k]['candidate']==p and r['baseline']==diffs[k]['baseline']=='G_group'
    g,b=cells[k,'G_group'],cells[k,p]
    assert set(g)==set(b)==seeds
    real=r['experiment']=='E6'
    cfg=(1000,.2,2,50,64) if real else (24,.5,3,64,192)
    assert tuple(float(r[z]) for z in ('keys','write_prob','max_reads','capacity','slots'))==cfg
    assert r['arrival_bin']==('tick' if real or r['arm']=='tick' else 'block')
    top=1/sum(i**(-float(r['alpha'])) for i in range(1,cfg[0]+1))
    q=cfg[1]*sum(sum(1-(1-top)**j for j in range(1,m+1))/m for m in range(1,cfg[2]+1))/cfg[2]
    check(r['arrival_rate'],float(r['rho'])*(100 if r['arm']=='stress' else 1/q))
    check(r['target_hot'],q*float(r['arrival_rate']))
    for x in [*g.values(),*b.values(),summaries[k,p],summaries[k,'G_group'],diffs[k]]:
        assert all(x[name]==r[name] for name in names[:names.index('policy')])
    for s in seeds:
        assert all(g[s][a]==b[s][a] for a in ('trace_id','arrivals','observed_rho','false_negative','false_positive'))
    ga,ba=[np.array([[runs[s][m] for m in metrics] for s in sorted(seeds)],float) for runs in (g,b)]
    validate(summaries[k,'G_group'],ga)
    validate(summaries[k,p],ba)
    validate(diffs[k],ba-ga)
    for metric,col in [('invalid_rate','invalid'),('p99','p99'),('throughput','throughput')]:
        check(r['g_'+col],avg(g,metric))
        check(r['candidate_'+col],avg(b,metric))
    drop=1-avg(b,'invalid_rate')/avg(g,'invalid_rate')
    rise=avg(b,'p99')/avg(g,'p99')-1
    delta=avg(b,'throughput')-avg(g,'throughput')
    for col,v in zip(['invalid_reduction','p99_change','throughput_diff'],[drop,rise,delta]):
        check(r[col],v)
    flags=[drop>=.3,rise<=.2,delta>=0]
    assert [r[f] for f in ('invalid_ok','p99_ok','throughput_ok','passed')]==list(map(str,flags+[all(flags)]))
    if all(flags):
        passes.append(k)

print('All grid keys, 7980 runs, 266 summaries, 133 paired CIs and decisions verified.')
print('Passed by arm:',Counter(k[:2] for k in passes))
old=Path('../experiment-v31/results_raw.csv')
if old.exists():
    matched=0
    with old.open() as f:
        for rec in csv.DictReader(f):
            if (rec['grid'],rec['alpha'],rec['rho_hot'])!=('main','1.2','0.7'):
                continue
            if rec['D'] not in ('1','2') or rec['policy'] not in ('BG1','G_group'):
                continue
            k=next(k for k in expected if k[:3]==('E1','aligned',rec['D']))
            run=cells[k,rec['policy']][int(rec['seed'])]
            for m in set(metrics).intersection(rec)-{'mean_slot_ticks'}:
                check(run[m],rec[m])
            matched+=1
    assert matched==120
    print('V3.1 matched for 120 aligned runs at D=1 and D=2.')
for code in ('E1','E2','E3','E4','E5','E6'):
    path=Path(code+'.png')
    assert path.stat().st_size>30000
    with Image.open(path) as im:
        assert im.format=='PNG' and im.width>=1600 and im.height>=800
        assert im.info['Title'].startswith(code+' ') and '30 paired seeds' in im.info['Description']
        assert np.asarray(im.convert('L')).std()>10
print('Six PNGs verified.')

report=Path('REPORT_V32.md').read_text(encoding='utf-8')
bullets=[line for line in report.splitlines() if line.startswith('- **E')]
assert len(bullets)==6
for i,line in enumerate(bullets,1):
    assert line.startswith(f'- **E{i} ') and f'(E{i}.png)' in report


def subset(e,**kw):
    return [r for r in dec if r['experiment']==e and all(r[k]==str(v) for k,v in kw.items())]


def passed(rows):
    return [r for r in rows if key(r) in passes]


def fraction(rows):
    return f'{len(passed(rows))}/{len(rows)}'


def rate(r,k='invalid_reduction'):
    return f'{float(r[k]):.2%}'


for arm in ['tick','aligned']:
    region=subset('E1',arm=arm)
    assert [float(r['D']) for r in passed(region)]==[.25,.5,.75,1]
    x=region[3]
    if arm=='aligned':
        for m,target in [('g_invalid',.2570),('candidate_invalid',.0896)]:
            assert abs(float(x[m])-target)<=.01 and rate(x,m) in bullets[0]
    else:
        assert all(rate(r) in bullets[0] for r in region[3:5])
        assert rate(x,'g_invalid')+' 和 '+rate(x,'candidate_invalid') in report
assert 'D=1.00 通过、1.25 失效' in bullets[0]
for d in (1,2):
    grid=subset('E2',D=d)
    assert f'D={d} 通过 '+fraction(grid) in bullets[1]
    assert '、'.join(f"({r['alpha']}, {r['rho']})" for r in passed(grid)) in report
    for a in (0,.8,1.2,1.6):
        entries=[f"{float(r['invalid_reduction']):.1%} / {float(r['p99_change']):+.1%} / "+
                 ('通过' if key(r) in passes else '未过') for r in subset('E2',D=d,alpha=a)]
        assert '|'+str(a)+'|'+'|'.join(entries)+'|' in report
lowest=min(passed(subset('E3')),key=lambda r:float(r['acc']))
assert '准确率为 '+lowest['acc'] in bullets[2] and rate(lowest) in bullets[2]
assert rate(lowest,'p99_change') in bullets[2]
assert [r['k'] for r in passed(subset('E4',D=1,arm='threshold'))]==['1']
aging=subset('E4',D=1,arm='aging')
assert {r['age'] for r in aging if float(r['candidate_invalid'])==min(float(v['candidate_invalid']) for v in aging)}=={'16','32','off'}
combos=list({(r['age'],r['k']):r for r in subset('E4',D=2)}.values())
for rows,line in [(combos,bullets[3]),(subset('E5'),bullets[4])]:
    assert fraction(rows) in line and rate(max(rows,key=lambda r:float(r['invalid_reduction']))) in line
stress=subset('E6',arm='stress')
assert all(fraction(group) in bullets[5] for group in [stress,subset('E6',arm='nominal')])
values=[float(r['candidate_invalid']) for r in stress]
assert f'{min(values):.2%}–{max(values):.2%}' in bullets[5]
assert [(r['alpha'],r['arrival_rate'],r['D']) for r in passed(stress)]==[('0.8','40.0','1')]
sample,=subset('E6',arm='stress',alpha=.8,rho=.7,D=1)
for m in ('slot_util','block_util','slot_bound','cap_bound'):
    u=avg(cells[key(sample),'BG1'],m)
    assert u>.95 and f'{u:.2%}' in report

# Independently check each numerical comparison and the highlighted paired CIs.
for r in dec:
    if r['experiment']=='E2':
        continue
    if r['arm']=='interaction':
        assert rate(r) in report
        continue
    flag='通过' if key(r) in passes else '未过'
    tail=(f"|{rate(r,'g_invalid')}|{rate(r,'candidate_invalid')}|{rate(r)}|"
          f"{float(r['g_p99']):.2f} → {float(r['candidate_p99']):.2f}|"
          f"{float(r['p99_change']):+.2%}|{float(r['throughput_diff']):+.5f}|{flag}|")
    assert tail in report,tail
ci_lines=[line for line in report.splitlines() if line.startswith('|E') and '[' in line]
assert len(ci_lines)==10
for line in ci_lines:
    label,*parts=line.strip('|').split('|')
    e=label[:2]
    candidates=[]
    for row in subset(e):
        record=diffs[key(row)]
        vals=[]
        for m,scale,precision in [('invalid_rate',100,2),('p99',1,2),('throughput',1,5)]:
            a,b,c=[f"{float(record[m+'_'+stat])*scale:+.{precision}f}" for stat in ('mean','lo','hi')]
            vals.append(f'{a} [{b}, {c}]')
        candidates.append(vals)
    assert parts in candidates,label
print('All six report conclusions, grid comparisons, utilization and key paired intervals verified.')
