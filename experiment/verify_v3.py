"""Independent CSV audit. No simulator or batch-runner imports."""
import csv
import math
from collections import defaultdict
from itertools import product
from pathlib import Path
from statistics import fmean, stdev


def read(path, n):
    with open(path, newline='') as f:
        data = list(csv.DictReader(f))
    assert len(data) == n, (path, len(data))
    return data


def cell(r):
    return r['grid'], float(r['alpha']), int(r['D']), float(r['rho_hot']), float(r['acc']), r['delay_dist']


def near(value, expected):
    assert math.isclose(float(value), expected, abs_tol=1e-10, rel_tol=1e-11), (value, expected)


def check_ci(row, metric, values):
    avg = fmean(values)
    d = stdev(values)*2.045229642132703/math.sqrt(30)
    for end, target in zip(('_mean', '_lo', '_hi'), (avg, avg-d, avg+d)):
        near(row[metric+end], target)


def audit():
    bases = ('F_scan', 'G_group')
    candidates = ('A_sched', 'B_admit_1', 'B_admit_2', 'B_admit_3', 'AB')
    policies = ('FIFO', 'C_refresh') + bases + candidates
    main = {('main', a, d, r, .85, 'fixed') for a,d,r in
            product([0,.8,1.2], [1,3,5], [.4,.7,.95])}
    other = {('accuracy', 1.2, d, .7, acc, 'fixed') for d,acc in product([3,5],[.7,.95,1.])}
    other.update([('overload',1.2,3,1.3,.85,'fixed'),('sensitivity',1.2,3,.7,.85,'lognormal')])
    raw = read('results_raw.csv', 9450)
    groups, traces = defaultdict(dict), {}
    for r in raw:
        g, p, i = cell(r), r['policy'], int(r['seed'])
        assert i not in groups[g,p]
        k = (g[1],g[3],i)
        assert r['trace_id'] == traces.setdefault(k, r['trace_id'])
        m = {name:float(v) for name,v in list(r.items())[9:]}
        assert all(math.isfinite(v) for v in m.values())
        groups[g,p][i] = m
        assert m['success']+m['abandoned'] == m['arrivals']
        assert m['invalid'] == m['same_block']+m['inflight_expiry']
        assert m['success']+m['invalid'] == m['submitted'] == m['endorsements']-m['refreshes']
        assert m['retries'] == m['invalid']-m['abandoned'] <= 10*m['arrivals']
        assert m['peak_slots'] <= 192 and m['blocks_elapsed'] >= 300
        if p == 'F_scan':
            assert m['same_block'] == 0
        if g[4] == 1:
            assert m['false_positive'] == m['false_negative'] == 0
        for ratio, num, denom in [('invalid_rate','invalid','submitted'),('waste','invalid','endorsements'),
                                  ('throughput','success','blocks_elapsed'),('completion','success','arrivals'),
                                  ('deadline_rate','deadline_misses','arrivals'),('admission_share','gate_wait','total_time')]:
            near(m[ratio], m[num]/m[denom])
        near(m['theory'], 1-math.exp(-m['lambda_eff']*m['mean_window']))
    assert set(groups) == set(product(main|other,policies))
    assert all(set(v) == set(range(3000,3030)) for v in groups.values())
    metrics = list(m)
    focus = ['invalid_rate','p99','throughput']
    summary = read('results_summary.csv',315)
    assert {(cell(r),r['policy']) for r in summary} == set(groups)
    avg = {}
    for r in summary:
        k = cell(r),r['policy']
        for j in metrics:
            check_ci(r,j,[m[j] for m in groups[k].values()])
        avg[k] = {j:fmean(m[j] for m in groups[k].values()) for j in metrics}
    def rank(g,p):
        m = avg[g,p]
        return m['invalid_rate'],m['p99'],-m['throughput']
    paired = read('paired_diffs.csv',350)
    assert {(cell(r),r['candidate'],r['baseline']) for r in paired} == set(product(main|other,candidates,bases))
    gains, hits = {}, defaultdict(list)
    for r in paired:
        g,c,b = cell(r),r['candidate'],r['baseline']
        for j in focus + ['same_rate','expiry_rate','abandonment','waste']:
            check_ci(r,j,[groups[g,c][i][j]-groups[g,b][i][j] for i in range(3000,3030)])
        best = min(bases,key=lambda p:rank(g,p))
        assert str(b == best) == r['best_baseline']
        x,y = avg[g,c],avg[g,b]
        gain = 1-x['invalid_rate']/y['invalid_rate']
        growth = x['p99']/y['p99']-1
        delta = x['throughput']-y['throughput']
        hit = gain >= .3 and growth <= .2 and delta >= 0
        assert str(hit) == r['meets_thresholds']
        for name,v in zip(('reduction','p99_growth','throughput_gain'), (gain,growth,delta)):
            near(r[name],v)
        if b == best:
            gains[g,c] = gain,growth,delta
            if hit:
                hits[g].append(c)
    decisions = read('decisions.csv',27)
    assert {cell(r) for r in decisions} == main
    eligible = []
    for r in decisions:
        g = cell(r)
        required = g[1] != 0 and g[2] != 1
        assert str(required) == r['eligible']
        if required:
            eligible.append(g)
        c = min(hits[g] or candidates,key=lambda p:rank(g,p))
        assert c == r['candidate'] and r['baseline'] == min(bases,key=lambda p:rank(g,p))
        assert str(bool(hits[g])) == r['meets_thresholds']
        assert set(hits[g]) == set(r['passing_policies'].split())
        near(r['max_reduction'],max(gains[g,p][0] for p in candidates))
        for name,v in zip(('reduction','p99_growth','throughput_gain'), gains[g,c]):
            near(r[name],v)
    theory = read('theory.csv',54)
    assert {(cell(r),r['policy']) for r in theory} == set(product(main,['FIFO','F_scan']))
    for r in theory:
        for j in ('lambda_eff','mean_window','invalid_rate','theory','theory_error'):
            near(r[j],avg[cell(r),r['policy']][j])
    assert len(eligible) == 12
    for f in ['invalid_vs_delay.png','tradeoff.png','accuracy.png','theory.png']:
        data = Path(f).read_bytes()
        assert data.startswith(b'\x89PNG\r\n\x1a\n') and len(data) > 10000
    assert Path('REPORT.md').stat().st_size > 1000
    print('CSV, pairing, decisions and artifact checks passed.')
    print('Eligible hits',sum(bool(hits[g]) for g in eligible),'/ 12')
    print('Max non-overload reduction', max(gains[g,p][0] for g in main for p in candidates))


if __name__ == '__main__':
    audit()
