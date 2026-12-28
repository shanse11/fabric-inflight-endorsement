"""Adapted from ../experiment/sim_v3.py (Fabric V3).
Block-boundary discrete event simulation. No mutable state in an arrival trace."""
from bisect import bisect_left
from collections import defaultdict, deque
from dataclasses import dataclass
from functools import lru_cache
from itertools import accumulate
from math import ceil, log
from random import Random

KEYS, HOT, WRITE_PROB = 24, 5, .5
BLOCKS, CAPACITY, SLOTS = 300, 64, 192
AGE, RETRIES, DEADLINE, SIGMA = 8, 10, 20, .6
CANDIDATES = ('BG1', 'BG2', 'RG2', 'CG', 'BG2R')
POLICIES = ('FIFO', 'G_group') + CANDIDATES
LIMIT = dict(B_admit_1=1, BG1=1, BG2=2, RG2=2, BG2R=2)
HOT_MASK = (1 << HOT) - 1


@lru_cache(None)
def distribution(alpha, rho, keys=KEYS, write_prob=WRITE_PROB):
    if keys <= HOT or not 0 < write_prob <= 1 or rho <= 0:
        raise ValueError("Need cold keys, positive rho and a write probability in (0,1].")
    weights = [i ** -alpha for i in range(1, keys + 1)]
    p = [v / sum(weights) for v in weights]
    read = [sum(1 - (1-x)**m for m in (1, 2, 3))/3 for x in p]
    write = [write_prob * sum(sum(1 - (1-x)**j for j in range(1, m+1))/m
                              for m in (1, 2, 3))/3 for x in p]
    rate = rho / write[0]
    return tuple(accumulate(p)), rate, rate * sum(r*w for r, w in zip(read, write))


@dataclass(frozen=True, slots=True)
class Tx:
    uid: int
    arrival: int
    reads: tuple
    writes: tuple
    hot: bool
    gates: tuple
    read_gates: tuple
    rmask: int
    wmask: int
    pred_r: int
    pred_w: int
    delays: tuple = ()


def transaction(uid, arrival, reads, writes, correct=True, proxy=0, delays=(), keys=KEYS):
    assert reads and set(writes) <= set(reads)
    reads, writes = tuple(sorted(set(reads))), tuple(sorted(set(writes)))
    r = sum(1 << k for k in reads)
    w = sum(1 << k for k in writes)
    hot = bool((w or r) & HOT_MASK)
    pr, pw = r, w
    if not correct:
        # Replace missed hot keys with a cold proxy, or add a spurious hot key.
        if hot:
            bit = 1 << (HOT + proxy % (keys-HOT))
            pr = (r & ~HOT_MASK) | bit
            if w:
                pw = (w & ~HOT_MASK) | bit
        else:
            bit = 1 << (proxy % HOT)
            pr |= bit
            if w:
                pw |= bit
    gates = tuple(k for k in range(HOT) if pw & (1 << k))
    read_gates = tuple(k for k in range(HOT) if pr & (1 << k))
    return Tx(uid, arrival, reads, writes, hot, gates, read_gates, r, w, pr, pw, delays)


def trace(seed, alpha, rho, acc=.85, lognormal=False, blocks=BLOCKS,
          keys=KEYS, write_prob=WRITE_PROB):
    """Poisson process binned by block. Independent streams for labels and service."""
    cdf, rate, _ = distribution(alpha, rho, keys, write_prob)
    rng, labels, service = Random(seed), Random(seed+10**6), Random(seed+2*10**6)
    t = rng.expovariate(rate)
    out = []
    while t < blocks:
        draws = [bisect_left(cdf, rng.random()) for _ in range(rng.randint(1, 3))]
        writes = draws[:rng.randint(1, len(draws))] if rng.random() < write_prob else ()
        delays = ()
        if lognormal:
            delays = tuple(service.lognormvariate(log(3)-SIGMA**2/2, SIGMA)
                           for _ in range(2*(RETRIES+1)))
        out.append(transaction(len(out), int(t), draws, writes, labels.random() < acc,
                               labels.randrange(HOT*(keys-HOT)), delays, keys))
        t += rng.expovariate(rate)
    return tuple(out)


class Attempt:
    __slots__ = ('tx', 'eligible', 'retry', 'refresh', 'start', 'snap', 'ready', 'duration')

    def __init__(self, tx, eligible, retry=0, refresh=0):
        self.tx, self.eligible = tx, eligible
        self.retry, self.refresh = retry, refresh

    def begin(self, t, versions, delay):
        self.start = t
        self.snap = tuple(versions[k] for k in self.tx.reads)
        # Pair service draws by logical transaction, client attempt and refresh.
        d = self.tx.delays[2*self.retry+self.refresh] if self.tx.delays else delay
        self.duration = d
        self.ready = t + ceil(d)


def cause(a, versions, last, block):
    """A version jump >=2 must include an earlier block (one valid write/key/block)."""
    same = False
    for i, k in enumerate(a.tx.reads):
        diff = versions[k] - a.snap[i]
        if diff:
            if last[k] < block or diff > 1:
                return 'inflight_expiry'
            same = True
    return 'same_block' if same else None


def gate_keys(tx, policy):
    return tx.read_gates if policy == 'RG2' else tx.gates


def admission(a, counts, policy, t):
    if policy == 'BG2R' and a.retry:
        return 'retry'
    limit = LIMIT.get(policy)
    if limit and any(counts[k] >= limit for k in gate_keys(a.tx, policy)):
        return 'force' if t-a.eligible >= AGE else 'defer'
    return 'allow'


def groups(pool, t, cap):
    """Stable greedy independent sets, serialized in creation order."""
    remaining = sorted(pool, key=lambda a: (-( (t-a.ready)//3 ),
                                             bool(a.tx.pred_w), a.tx.pred_r.bit_count()))
    selected = []
    while remaining and cap:
        group, rest = [], []
        r = w = 0
        for a in remaining:
            x = a.tx
            if cap and not (r & x.pred_w or w & x.pred_r):
                group.append(a)
                r |= x.pred_r
                w |= x.pred_w
                cap -= 1
            else:
                rest.append(a)
        selected.append(group)
        remaining = rest
    # Preserve original insertion order for future age ties.
    taken = {a for g in selected for a in g}
    return selected, [a for a in pool if a not in taken]


def quantile(values, q):
    return values[ceil(q*len(values))-1] if values else float('nan')


def simulate(txs, policy, delay, blocks=BLOCKS, cap=CAPACITY, slots=SLOTS, keys=KEYS):
    assert policy in (*POLICIES, "B_admit_1") and delay >= 1 and min(slots, cap) > 0
    versions, last, counts = [0]*keys, [-1]*keys, [0]*HOT
    limit = LIMIT.get(policy)
    wait = deque()
    service, retry_due = defaultdict(list), defaultdict(list)
    pool = []
    retry_pass = retry_hot = retry_over_limit = 0
    n = len(txs)
    lat = ([], [])
    offered = [0]*keys
    for x in txs:
        for k in x.writes:
            offered[k] += 1
    idx = t = busy = peak = 0
    starts = submitted = same = expired = dropped = retries = refreshed = 0
    forced = gated = queued = max_wait = order_wait = max_order = 0
    durations = 0.0
    windows = service_ticks = late = lifetime = group_count = 0
    settled = 0
    while t < blocks or settled < n:
        # Finish endorsements before block t. Refresh checks the pre-block ledger.
        ready = service.pop(t, ())
        busy -= len(ready)
        for a in ready:
            if policy == 'CG' and not a.refresh and cause(a, versions, last, t):
                refreshed += 1
                wait.append(Attempt(a.tx, t, a.retry, 1))
            else:
                pool.append(a)
        if policy in ('FIFO', 'B_admit_1'):
            batch, pool = pool[:cap], pool[cap:]
        else:
            lanes, pool = groups(pool, t, cap)
            group_count += len(lanes)
            batch = [a for g in lanes for a in g]
        for a in batch:
            x = a.tx
            submitted += 1
            windows += t-a.start
            order_wait += t-a.ready
            max_order = max(max_order, t-a.ready)
            if limit:
                for k in gate_keys(x, policy):
                    counts[k] -= 1
            why = cause(a, versions, last, t)
            if why:
                same += why == 'same_block'
                expired += why == 'inflight_expiry'
                if a.retry < RETRIES:
                    retries += 1
                    retry_due[t+1].append(Attempt(x, t+1, a.retry+1))
                    continue
                dropped += 1
                late += 1
            else:
                for k in x.writes:
                    assert last[k] != t
                    versions[k] += 1
                    last[k] = t
                lat[x.hot].append(t-x.arrival)
                late += t-x.arrival > DEADLINE
            settled += 1
            lifetime += t-x.arrival

        # Post-block snapshots see all writes at t. Release slots before admission.
        for a in retry_due.pop(t, ()):
            wait.append(a)
        while idx < n and txs[idx].arrival == t:
            a = Attempt(txs[idx], t)
            wait.append(a)
            idx += 1
        deferred = []
        while wait and busy < slots:
            a = wait.popleft()
            if limit:
                gates = gate_keys(a.tx, policy)
                action = admission(a, counts, policy, t)
                if action == 'defer':
                    deferred.append(a)
                    gated += 1
                    continue
                if action == 'retry':
                    retry_pass += 1
                    retry_hot += bool(gates)
                    retry_over_limit += any(counts[k] >= limit for k in gates)
                forced += action == 'force'
                # Even exempt retries occupy slots and count against first attempts.
                for k in gates:
                    counts[k] += 1
            queued += t-a.eligible
            max_wait = max(max_wait, t-a.eligible)
            a.begin(t, versions, delay)
            starts += 1
            busy += 1
            durations += a.duration
            service_ticks += a.ready-t
            service[a.ready].append(a)
        wait.extendleft(reversed(deferred))
        peak = max(peak, busy)
        t += 1

    elapsed = max(blocks, t-1)
    cold, hot = sorted(lat[0]), sorted(lat[1])
    all_lat = sorted(cold + hot)
    ok, bad = len(all_lat), same+expired
    assert n == ok+dropped == idx and submitted == ok+bad == n+retries
    assert starts == submitted+refreshed and not any(counts) and not busy
    assert lifetime == queued+service_ticks+order_wait+retries and gated <= queued
    assert retry_pass == (retries if policy == 'BG2R' else 0)
    return dict(retry_pass=retry_pass, retry_hot=retry_hot, retry_over_limit=retry_over_limit,
                arrivals=n, success=ok, abandoned=dropped, blocks_elapsed=elapsed,
                submitted=submitted, endorsements=starts, invalid=bad,
                same_block=same, inflight_expiry=expired, refreshes=refreshed,
                retries=retries, forced=forced, deadline_misses=late,
                observed_rho=offered[0]/blocks, observed_max=max(offered)/blocks,
                false_positive=sum(not x.hot and bool((x.pred_w or x.pred_r)&HOT_MASK)
                                   for x in txs),
                false_negative=sum(x.hot and not ((x.pred_w or x.pred_r)&HOT_MASK)
                                   for x in txs),
                invalid_rate=bad/submitted, same_rate=same/submitted,
                expiry_rate=expired/submitted, waste=bad/starts,
                refresh_share=refreshed/starts, waste_incl_refresh=(bad+refreshed)/starts,
                throughput=ok/elapsed, completion=ok/n, abandonment=dropped/n,
                p50=quantile(all_lat,.5), p99=quantile(all_lat,.99),
                hot_p50=quantile(hot,.5), hot_p99=quantile(hot,.99),
                cold_p50=quantile(cold,.5), cold_p99=quantile(cold,.99),
                gate_wait=gated, resource_wait=queued-gated, order_wait=order_wait,
                total_time=lifetime, admission_share=gated/lifetime,
                resource_share=(queued-gated)/lifetime, avg_retries=retries/n,
                max_wait=max_wait, max_order_wait=max_order, deadline_rate=late/n,
                mean_window=windows/submitted, mean_service=durations/starts, mean_slot_ticks=service_ticks/starts,
                peak_slots=peak, groups=group_count)
