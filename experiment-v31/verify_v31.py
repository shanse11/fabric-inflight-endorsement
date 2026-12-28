"""Audit the exported files directly, with no simulator or analysis imports."""
import csv
from collections import defaultdict
from itertools import product
from math import isclose, isfinite, sqrt
from pathlib import Path
from statistics import mean
from PIL import Image

if not __debug__:
    raise RuntimeError('Verification requires assertions')

C = ('BG1', 'BG2', 'RG2', 'CG', 'BG2R')
G = 'G_group'
P = ('FIFO', G) + C
S = range(3000, 3030)
MAIN = set(product([24], [.8, 1.2], [1, 2, 3, 5], [.4, .7]))
GRID = MAIN | {(100, 1.2, d, .7) for d in (1, 3)}
METRICS = """retry_pass retry_hot retry_over_limit arrivals success abandoned blocks_elapsed
submitted endorsements invalid same_block inflight_expiry refreshes retries forced deadline_misses
observed_rho observed_max false_positive false_negative invalid_rate same_rate expiry_rate waste
refresh_share waste_incl_refresh throughput completion abandonment p50 p99 hot_p50 hot_p99
cold_p50 cold_p99 gate_wait resource_wait order_wait total_time admission_share resource_share
avg_retries max_wait max_order_wait deadline_rate mean_window mean_service mean_slot_ticks
peak_slots groups""".split()


def read(name, count):
    with open(name + '.csv', newline='') as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == count, (name, len(rows))
    return rows


def close(x, y):
    assert isclose(float(x), y, rel_tol=1e-11, abs_tol=1e-12), (x, y)


def cell(row):
    n, a, d, r = int(row['keys']), float(row['alpha']), int(row['D']), float(row['rho_hot'])
    assert (n, a, d, r) in GRID
    assert row['grid'] == ('main' if n == 24 else 'density')
    prob = .5 if n == 24 else .3
    assert float(row['write_prob']) == prob and float(row['acc']) == .85
    p = 1/sum(i**(-a) for i in range(1, n+1))
    q = prob * (11*p + 5*(1-(1-p)**2) + 2*(1-(1-p)**3))/18
    close(row['arrival_rate'], r/q)
    return n, a, d, r


def audit(row):
    p, d = row['policy'], int(row['D'])
    v = {k: float(row[k]) for k in METRICS}
    assert all(isfinite(x) and x >= 0 for x in v.values())
    n, ok, bad, sub, e, f, t = (v[k] for k in
        'arrivals success invalid submitted endorsements refreshes total_time'.split())
    assert ok + v['abandoned'] == n and v['blocks_elapsed'] >= 300
    assert bad == v['same_block'] + v['inflight_expiry'] == v['retries'] + v['abandoned']
    assert sub == n + v['retries'] == ok + bad == e - f
    assert v['retries'] <= 10*n and v['abandoned'] <= v['deadline_misses'] <= n
    assert t == e*d + sum(v[k] for k in ('gate_wait','resource_wait','order_wait','retries'))
    assert v['peak_slots'] <= 192 and v['mean_service'] == v['mean_slot_ticks'] == d
    assert v['observed_max'] >= v['observed_rho']
    assert d <= v['p50'] <= v['p99'] and d <= v['hot_p50'] <= v['hot_p99']
    assert d <= v['cold_p50'] <= v['cold_p99']
    assert f <= sub and (p == 'CG' or f == 0) and (d > 1 or f == v['inflight_expiry'] == 0)
    assert (v['groups'] > 0) == (p not in ('FIFO', 'B_admit_1'))
    assert v['retry_over_limit'] <= v['retry_hot'] <= v['retry_pass']
    assert v['retry_pass'] == (sub-n if p == 'BG2R' else 0)
    assert v['forced']*8 <= v['gate_wait'] + v['resource_wait']
    assert p not in ('FIFO', G, 'CG') or v['gate_wait'] == v['forced'] == 0
    if p == 'BG2R':
        assert v['forced'] <= n
    for k, x in dict(invalid_rate=bad/sub, same_rate=v['same_block']/sub,
                     expiry_rate=v['inflight_expiry']/sub, waste=bad/e, refresh_share=f/e,
                     waste_incl_refresh=(bad+f)/e, throughput=ok/v['blocks_elapsed'],
                     completion=ok/n, abandonment=1-ok/n, avg_retries=(sub-n)/n,
                     deadline_rate=v['deadline_misses']/n, mean_window=d+v['order_wait']/sub,
                     admission_share=v['gate_wait']/t, resource_share=v['resource_wait']/t).items():
        close(v[k], x)
    return v


raw = defaultdict(dict)
tags = {}
for row in read('results_raw', 3780):
    key, p, s = cell(row), row['policy'], int(row['seed'])
    n, a, d, r = key
    assert p in P and s in S and s not in raw[key, p]
    raw[key, p][s] = audit(row)
    tag = tuple(row[k] for k in ('trace_id','arrivals','observed_rho','observed_max',
                                 'false_positive','false_negative'))
    assert len(tag[0]) == 64 and tags.setdefault((n, a, r, s), tag) == tag
assert len(set(t[0] for t in tags.values())) == len(tags) == 150
assert all(set(raw[k, p]) == set(S) for k, p in product(GRID, P))

rep = (24, 1.2, 3, .7)
b1 = {}
for row in read('v3_b1', 30):
    s = int(row['seed'])
    assert cell(row) == rep and row['policy'] == 'B_admit_1'
    assert tags[24, 1.2, .7, s][0] == row['trace_id'] and s not in b1
    b1[s] = audit(row)
assert abs(mean(x['invalid_rate'] for x in b1.values()) - .8822) <= .001


def audit_stats(paired=False):
    seen = {}
    name, policies = ('paired_diffs', C) if paired else ('results_summary', P)
    for row in read(name, len(GRID)*len(policies)):
        k, p = cell(row), row['candidate' if paired else 'policy']
        assert (k,p) not in seen and int(row['n']) == 30 and p in policies
        assert not paired or row['baseline'] == G
        stats = {}
        for m in METRICS:
            sample = [raw[k,p][s][m] - (raw[k,G][s][m] if paired else 0) for s in S]
            avg = sum(sample)/30
            half = 2.0452296421327 * sqrt(sum((x-avg)**2 for x in sample)/(29*30))
            for suffix, x in zip(('mean','lo','hi'), (avg, avg-half, avg+half)):
                close(row[m+'_'+suffix], x)
            stats[m] = avg
        seen[k,p] = stats
    return seen


means = audit_stats()
audit_stats(True)
assert abs(means[rep,G]['invalid_rate'] - .7626) <= .001
verdicts = {}
for row in read('decisions', 80):
    k, p = cell(row), row['candidate']
    assert k in MAIN and p in C and row['baseline'] == G and (k,p) not in verdicts
    assert row['scope'] == ('short' if k[2] <= 2 else 'V3')
    x, g = means[k,p], means[k,G]
    for m in ('invalid', 'p99', 'throughput'):
        field = 'invalid_rate' if m == 'invalid' else m
        close(row['g_'+m], g[field])
        close(row['candidate_'+m], x[field])
    close(row['invalid_reduction'], (g['invalid_rate']-x['invalid_rate'])/g['invalid_rate'])
    close(row['p99_change'], (x['p99']-g['p99'])/g['p99'])
    close(row['throughput_diff'], x['throughput']-g['throughput'])
    checks = [x['invalid_rate'] <= .7*g['invalid_rate'], x['p99'] <= 1.2*g['p99'],
              x['throughput'] >= g['throughput']]
    for field, flag in zip(('invalid_ok','p99_ok','throughput_ok','passed'), checks+[all(checks)]):
        assert row[field] == str(flag), (k, p, field)
    verdicts[k,p] = all(checks)

report = Path('REPORT_V31.md').read_text(encoding='utf8')
assert 'NO-GO' in report and '不能推翻' in report and 'crossover' in report
for name in ('sim_v31.py','test_sim_v31.py','run_v31.py','verify_v31.py',
             'report_v31.py','figures_v31.py','reproduce.sh'):
    assert Path(name).stat().st_size > 100
assert Path('reproduce.sh').stat().st_mode & 0o111
for name in ('invalid_vs_delay','tradeoff','density'):
    file = Path(name+'.png')
    assert file.stat().st_size > 10000 and f'({file})' in report
    with Image.open(file) as im:
        assert im.format == 'PNG' and im.info['Title'] == name
        assert im.width >= 1200 and im.height >= 720
        im.verify()
    with Image.open(file) as im:
        assert len(set(im.convert('L').getdata())) > 64

# Compare every Markdown decision row to independently calculated seed means.
scope = None
reviewed = set()
for line in report.splitlines():
    if line.startswith('### D='):
        scope = int(line[6])
    elif line.startswith('##'):
        scope = None
    elif scope and line.startswith(('|0.8|','|1.2|')):
        a, r, p, *rest = line.strip('|').split('|')
        k = (24,float(a),scope,float(r))
        x, g = means[k,p], means[k,G]
        i, l = x['invalid_rate']/g['invalid_rate'], x['p99']/g['p99']
        t = x['throughput']-g['throughput']
        fail = ' '.join(c for c,b in zip('ILT',(i>.7,l>1.2,t<0)) if b)
        assert rest == [f"{g['invalid_rate']:.2%}",f"{x['invalid_rate']:.2%}",f"{1-i:.2%}",
                        f"{g['p99']:.1f}",f"{x['p99']:.1f}",f"{l-1:+.2%}",f"{t:+.4f}",
                        fail or '**通过**'], line
        reviewed.add((k,p))
assert reviewed == set(verdicts)
passed = {k for (k,p),flag in verdicts.items() if flag}
for d in (1,2,3,5):
    n = sum(k[2]==d for k in passed)
    hits = sum(k[2]==d and flag for (k,p),flag in verdicts.items())
    label = '短窗口探索' if d<3 else 'V3 原范围'
    assert f'|{d}|{label}|{n}/4|{hits}/20|' in report
    print(f'D={d}  {n}/4 scenarios passed, {hits}/20 candidate comparisons')
print(f'V3 scope D=3,5  {sum(k[2]>=3 for k in passed)}/8 scenarios passed')
print('Verified 3360 main + 420 sensitivity runs, 126 summaries, 90 paired comparisons, '
      '80 decisions, V3 reproduction, report tables and 3 PNG files.')
