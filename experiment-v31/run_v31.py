"""Fixed Fabric V3.1 design. Run after tests, or rebuild from CSV with --analyze."""
import argparse
import csv
from hashlib import sha256
from itertools import product
from math import sqrt
from statistics import fmean, stdev
from sim_v31 import CANDIDATES, POLICIES, distribution, simulate, trace

SEEDS = range(3000, 3030)
DELAYS = (1, 2, 3, 5)
BASE = 'G_group'
DESIGN = [('main', a, r, 24, .5, DELAYS) for a, r in product((.8, 1.2), (.4, .7))]
DESIGN.append(('density', 1.2, .7, 100, .3, (1, 3)))
FIELDS = ('grid', 'alpha', 'D', 'rho_hot', 'keys', 'write_prob', 'acc', 'arrival_rate')
T95 = 2.045229642132703


def save(filename, data):
    with open(filename, 'w', newline='') as out:
        writer = csv.DictWriter(out, fieldnames=data[0])
        writer.writeheader()
        writer.writerows(data)


def generate():
    rows, checks = [], []
    for grid, alpha, rho, keys, prob, delays in DESIGN:
        rate = distribution(alpha, rho, keys, prob)[1]
        for seed in SEEDS:
            txs = trace(seed, alpha, rho, keys=keys, write_prob=prob)
            tag = sha256(repr(txs).encode()).hexdigest()
            for d in delays:
                meta = dict(zip(FIELDS, (grid, alpha, d, rho, keys, prob, .85, rate)),
                            seed=seed, trace_id=tag)
                for policy in POLICIES:
                    result = simulate(txs, policy, d, keys=keys)
                    rows.append(dict(meta, policy=policy, **result))
                if (keys, alpha, d, rho) == (24, 1.2, 3, .7):
                    checks.append(dict(meta, policy='B_admit_1', **simulate(txs, 'B_admit_1', d)))
        print(f'{len(rows)} runs completed, {grid} alpha={alpha} rho={rho}', flush=True)
    save('results_raw.csv', rows)
    save('v3_b1.csv', checks)


def intervals(metrics, runs, base=None):
    out = {}
    for k in metrics:
        values = [float(runs[s][k]) - (float(base[s][k]) if base else 0) for s in SEEDS]
        m = fmean(values)
        half = T95 * stdev(values) / sqrt(len(values))
        out.update({k+'_mean': m, k+'_lo': m-half, k+'_hi': m+half})
    return out


def decision(meta, policy, c, g):
    drop = 1 - c['invalid_rate_mean']/g['invalid_rate_mean']
    rise = c['p99_mean']/g['p99_mean'] - 1
    delta = c['throughput_mean'] - g['throughput_mean']
    tests = dict(invalid_ok=drop >= .30, p99_ok=rise <= .20, throughput_ok=delta >= 0)
    return dict(meta, candidate=policy, baseline=BASE,
                scope='V3' if int(meta['D']) >= 3 else 'short',
                g_invalid=g['invalid_rate_mean'], candidate_invalid=c['invalid_rate_mean'],
                g_p99=g['p99_mean'], candidate_p99=c['p99_mean'],
                g_throughput=g['throughput_mean'], candidate_throughput=c['throughput_mean'],
                invalid_reduction=drop, p99_change=rise, throughput_diff=delta,
                **tests, passed=all(tests.values()))


def analyze():
    cells = {}
    with open('results_raw.csv', newline='') as f:
        reader = csv.DictReader(f)
        metrics = reader.fieldnames[len(FIELDS)+3:]
        for row in reader:
            key = tuple(row[k] for k in FIELDS)
            runs = cells.setdefault(key, {}).setdefault(row['policy'], {})
            seed = int(row['seed'])
            assert seed not in runs
            runs[seed] = row
    summaries, pairs, decisions = [], [], []
    for key, policies in cells.items():
        meta = dict(zip(FIELDS, key))
        stats = {}
        for p in POLICIES:
            stats[p] = intervals(metrics, policies[p])
            summaries.append(dict(meta, policy=p, n=len(SEEDS), **stats[p]))
        for p in CANDIDATES:
            pairs.append(dict(meta, candidate=p, baseline=BASE, n=len(SEEDS),
                              **intervals(metrics, policies[p], policies[BASE])))
            if meta['grid'] == 'main':
                decisions.append(decision(meta, p, stats[p], stats[BASE]))
    save('results_summary.csv', summaries)
    save('paired_diffs.csv', pairs)
    save('decisions.csv', decisions)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--analyze', action='store_true')
    args = parser.parse_args()
    if not args.analyze:
        generate()
    analyze()
