"""Fixed paired design, independent workers partitioned by seed."""
import argparse
import csv
import os
import subprocess
import sys
from collections import defaultdict
from hashlib import sha256
from itertools import product
from math import sqrt
from pathlib import Path
from statistics import fmean, stdev
from tempfile import TemporaryDirectory
from sim_v32 import distribution, simulate, trace

SEEDS = range(3000,3030)
T95 = 2.045229642132703
G = 'G_group'


def cell(experiment, arm, D, alpha=1.2, rho=.7, acc=.85, k=1, age=8, retry='fixed'):
    real = experiment == 'E6'
    keys, wp, reads, cap, slots = (1000,.2,2,50,64) if real else (24,.5,3,64,192)
    rate, q1 = distribution(alpha,rho,keys,wp,reads)[1:]
    if arm == 'stress':
        rate = 100*rho
    return dict(experiment=experiment,arm=arm,D=D,alpha=alpha,rho=rho,acc=acc,k=k,
                age='off' if age is None else age,retry=retry,keys=keys,write_prob=wp,
                max_reads=reads,capacity=cap,slots=slots,arrival_rate=rate,
                target_hot=rate*q1,arrival_bin='tick' if real or arm=='tick' else 'block')


def design():
    for arm,d in product(('aligned','tick'),(.25,.5,.75,1,1.25,1.5,2)):
        yield cell('E1',arm,d)
    for d,a,r in product((1,2),(0,.8,1.2,1.6),(.2,.4,.7,.95)):
        yield cell('E2','map',d,a,r)
    for acc in (.5,.6,.7,.8,.85,.9,.95,1):
        yield cell('E3','accuracy',1,acc=acc)
    ks, ages = (1,2,3,4,6,10),(2,4,8,16,32,None)
    for d in (1,2):
        for k in ks:
            yield cell('E4','threshold',d,k=k)
        for age in ages:
            yield cell('E4','aging',d,age=age)
    for k,age in product(ks[1:],ages):
        if age != 8:
            yield cell('E4','interaction',2,k=k,age=age)
    for d,retry in product((2,3),('fixed','exp','jitter')):
        yield cell('E5','retry',d,retry=retry)
    for arm,a,d,r in product(('stress','nominal'),(.8,1.2),(.5,1,2),(.4,.7)):
        yield cell('E6',arm,d,a,r)


def save(filename, rows):
    with open(filename,'w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def one_seed(seed):
    bundled=defaultdict(list)
    result=[]
    for c in design():
        bundled[tuple(c[k] for k in ('alpha','rho','acc','keys','write_prob','max_reads',
                                      'arrival_bin','arrival_rate'))].append(c)
    for (a,r,acc,keys,wp,m,binning,rate),cells in bundled.items():
        txs=trace(seed,a,r,acc,keys=keys,write_prob=wp,max_reads=m,
                  aligned=binning=='block',rate=rate)
        tag=sha256(repr(txs).encode()).hexdigest()
        cache={}
        for c in cells:
            for p in (G,'BG1'):
                k,age=(1,8) if p==G else (c['k'],c['age'])
                key=(p,c['D'],c['retry'],k,age)
                if key not in cache:
                    cache[key]=simulate(txs,p,c['D'],keys=keys,slots=c['slots'],cap=c['capacity'],
                                        k=k,age=None if age=='off' else age,
                                        retry_mode=c['retry'],seed=seed,fast=True)
                policy=G if p==G else f'BG{k}'
                result.append(dict(c,policy=policy,seed=seed,trace_id=tag,**cache[key]))
    return result


def generate(jobs):
    rows=[]
    with TemporaryDirectory(dir='.') as tmp:
        workers=[subprocess.Popen([sys.executable,'-B',__file__,'--worker',tmp,str(i),str(jobs)])
                 for i in range(jobs)]
        codes=[p.wait() for p in workers]
        if any(codes):
            raise RuntimeError(codes)
        for seed in SEEDS:
            with open(Path(tmp)/str(seed)) as f:
                rows.extend(csv.DictReader(f))
    save('results_raw.csv',rows)


def stats(metrics, runs, base=None):
    out={}
    for k in metrics:
        v=[float(runs[s][k])-(float(base[s][k]) if base else 0) for s in SEEDS]
        m=fmean(v)
        h=T95*stdev(v)/sqrt(len(SEEDS))
        out.update({k+'_mean':m,k+'_lo':m-h,k+'_hi':m+h})
    return out


def analyze():
    cells={}
    fields=list(next(design()))
    with open('results_raw.csv') as f:
        reader=csv.DictReader(f)
        metrics=reader.fieldnames[len(fields)+3:]
        for row in reader:
            key=tuple(row[k] for k in fields)
            runs=cells.setdefault(key,{}).setdefault(row['policy'],{})
            s=int(row['seed'])
            assert s not in runs
            runs[s]=row
    summaries,pairs,decisions=[],[],[]
    for c in design():
        runs=cells.pop(tuple(map(str,c.values())))
        p='BG'+str(c['k'])
        means={}
        for name in (G,p):
            means[name]=stats(metrics,runs[name])
            summaries.append(dict(c,policy=name,n=30,**means[name]))
        meta=dict(c,candidate=p,baseline=G,n=30)
        pairs.append(dict(meta,**stats(metrics,runs[p],runs[G])))
        v,g=means[p],means[G]
        drop=1-v['invalid_rate_mean']/g['invalid_rate_mean']
        rise=v['p99_mean']/g['p99_mean']-1
        delta=v['throughput_mean']-g['throughput_mean']
        tests=dict(invalid_ok=drop>=.30,p99_ok=rise<=.20,throughput_ok=delta>=0)
        decisions.append(dict(meta,g_invalid=g['invalid_rate_mean'],candidate_invalid=v['invalid_rate_mean'],
                              g_p99=g['p99_mean'],candidate_p99=v['p99_mean'],
                              g_throughput=g['throughput_mean'],candidate_throughput=v['throughput_mean'],
                              invalid_reduction=drop,p99_change=rise,throughput_diff=delta,
                              **tests,passed=all(tests.values())))
    assert not cells
    save('results_summary.csv',summaries)
    save('paired_diffs.csv',pairs)
    save('decisions.csv',decisions)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--analyze',action='store_true')
    parser.add_argument('--worker',nargs=3)
    parser.add_argument('--jobs',type=int,default=4,choices=range(1,31))
    args=parser.parse_args()
    if args.worker:
        tmp,i,jobs=args.worker
        for s in SEEDS[int(i)::int(jobs)]:
            rows=one_seed(s)
            save(Path(tmp)/str(s),rows)
            print(f'Seed {s} finished, {len(rows)} rows',flush=True)
    else:
        if not args.analyze:
            generate(args.jobs)
        analyze()
