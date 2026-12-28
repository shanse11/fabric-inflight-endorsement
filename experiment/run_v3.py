"""Reproducible batch runner and paired analysis. Run through reproduce.sh."""
import csv
import hashlib
import io
import math
import os
from pathlib import Path
import statistics as stats
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from itertools import product

import sim_v3 as s

SEEDS = range(3000, 3030)
CONFIG = ('grid', 'alpha', 'D', 'rho_hot', 'acc', 'delay_dist')
GRID = [('main', a, d, r, .85, 'fixed')
        for a, d, r in product((0., .8, 1.2), (1, 3, 5), (.4, .7, .95))]
GRID += [('overload', 1.2, 3, 1.3, .85, 'fixed')]
GRID += [('accuracy', 1.2, d, .7, acc, 'fixed')
         for d, acc in product((3, 5), (.70, .95, 1.))]
GRID += [('sensitivity', 1.2, 3, .7, .85, 'lognormal')]


def records(index):
    grid = GRID[index]
    _, a, d, rho, acc, dist = grid
    _, rate, eff = s.distribution(a, rho)
    for seed in SEEDS:
        txs = s.trace(seed, a, rho, acc, dist == 'lognormal')
        ident = hashlib.sha256(repr([(x.arrival, x.reads, x.writes) for x in txs]).encode()).hexdigest()
        for p in s.POLICIES:
            r = s.simulate(txs, p, d)
            theory = -math.expm1(-eff*r['mean_window'])
            yield dict(zip(CONFIG, grid), policy=p, seed=seed, trace_id=ident,
                       offered_rate=rate, lambda_eff=eff, **r, theory=theory,
                       theory_error=theory-r['invalid_rate'])


def emit(stream, rows):
    rows = iter(rows)
    first = next(rows)
    writer = csv.DictWriter(stream, list(first), lineterminator='\n')
    writer.writeheader()
    writer.writerow(first)
    writer.writerows(rows)


def save(name, rows):
    with open(name, 'w', newline='') as out:
        emit(out, rows)


def worker(index):
    data = subprocess.check_output([sys.executable, '-B', __file__, '--cell', str(index)],
                                   text=True)
    return list(csv.DictReader(io.StringIO(data)))


def full():
    data = []
    with ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
        for i, cell in enumerate(pool.map(worker, range(len(GRID)))):
            assert len(cell) == len(SEEDS)*len(s.POLICIES)
            data.extend(cell)
            print(f'{i+1}/{len(GRID)} {GRID[i]}', flush=True)
    save('results_raw.csv', data)


def interval(values):
    assert len(values) == 30 and all(map(math.isfinite, values))
    mean = stats.fmean(values)
    half = 2.045229642132703 * math.sqrt(math.fsum((x-mean)**2 for x in values)/29/30)
    return mean, mean-half, mean+half


def summarize(data, metrics):
    out = {}
    for key in metrics:
        for suffix, value in zip(('_mean','_lo','_hi'), interval([r[key] for r in data])):
            out[key+suffix] = value
    return out


def analysis():
    with open('results_raw.csv', newline='') as src:
        reader = csv.DictReader(src)
        metrics = reader.fieldnames[reader.fieldnames.index('trace_id')+1:]
        rows = {}
        traces = {}
        for row in reader:
            cell = tuple(row[k] for k in CONFIG)
            seed = int(row['seed'])
            key = (cell, row['policy'], seed)
            assert key not in rows
            trace_key = row['alpha'], row['rho_hot'], seed
            assert traces.setdefault(trace_key, row['trace_id']) == row['trace_id']
            rows[key] = {m: float(row[m]) for m in metrics}
    assert len(rows) == len(GRID)*len(s.POLICIES)*len(SEEDS)
    summary, paired, theory, decisions = [], [], [], []
    for grid in GRID:
        cell = tuple(map(str, grid))
        keys = dict(zip(CONFIG, grid))
        samples = {p: [rows[cell,p,i] for i in SEEDS] for p in s.POLICIES}
        means = {}
        for p, data in samples.items():
            summ = summarize(data, metrics)
            summary.append(dict(keys, policy=p, n=len(data), **summ))
            means[p] = {m:summ[m+'_mean'] for m in metrics}
            if grid[0] == 'main' and p in ('FIFO','F_scan'):
                theory.append(dict(keys, policy=p, **{m:means[p][m] for m in
                                  ('lambda_eff','mean_window','invalid_rate','theory','theory_error')}))
        def rank(p):
            m = means[p]
            return m['invalid_rate'], m['p99'], -m['throughput']
        base = min(s.BASES, key=rank)
        passes = []
        comps = {}
        for c, b in product(s.CANDIDATES, s.BASES):
            left, right = means[c], means[b]
            reduction = 1-left['invalid_rate']/right['invalid_rate']
            growth = left['p99']/right['p99']-1
            gain = left['throughput']-right['throughput']
            hit = reduction >= .3 and growth <= .2 and gain >= 0
            diffs = [{m:l[m]-r[m] for m in metrics} for l,r in zip(samples[c],samples[b])]
            comp = dict(keys, candidate=c, baseline=b, best_baseline=b==base,
                        n=len(SEEDS), reduction=reduction, p99_growth=growth,
                        throughput_gain=gain, meets_thresholds=hit, **summarize(diffs, metrics))
            paired.append(comp)
            if b == base:
                comps[c] = comp
                if hit:
                    passes.append(c)
        if grid[0] == 'main':
            chosen = min(passes or s.CANDIDATES, key=rank)
            best = min(s.CANDIDATES, key=rank)
            decisions.append(dict(keys, eligible=grid[1]>0 and grid[2]>=3,
                                  baseline=base, candidate=chosen,
                                  max_reduction=comps[best]['reduction'],
                                  **{k:comps[chosen][k] for k in ('reduction','p99_growth',
                                                                'throughput_gain','meets_thresholds')},
                                  passing_policies=' '.join(passes)))
    save('results_summary.csv', summary)
    save('paired_diffs.csv', paired)
    save('theory.csv', theory)
    save('decisions.csv', decisions)
    return summary, paired, decisions, theory


if __name__ == '__main__':
    if sys.argv[1:2] == ['--cell']:
        emit(sys.stdout, records(int(sys.argv[2])))
    else:
        if '--analyze' not in sys.argv:
            full()
        results = analysis()
        if '--data-only' not in sys.argv:
            from report_v3 import render
            render(*results)
