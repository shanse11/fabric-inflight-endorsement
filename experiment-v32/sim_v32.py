"""Fabric V3.2, adapted from ../experiment-v31/sim_v31.py.
Times inside the event loop and Tx.arrival are ticks. Public durations are blocks.
"""
from bisect import bisect_left
from collections import defaultdict, deque
from dataclasses import dataclass
from functools import lru_cache
from itertools import accumulate, groupby
from math import ceil
from random import Random

KEYS, HOT, WRITE_PROB = 24, 5, .5
BLOCKS, CAPACITY, SLOTS = 300, 64, 192
AGE, RETRIES, DEADLINE = 8, 10, 20
HOT_MASK = (1 << HOT) - 1


@lru_cache(None)
def distribution(alpha, rho, keys=KEYS, write_prob=WRITE_PROB, max_reads=3):
    """Return rank CDF, calibrated arrival rate per block and top write probability."""
    assert keys > HOT and 0 < write_prob <= 1 and rho > 0 and max_reads >= 1
    weights = [i ** -alpha for i in range(1, keys + 1)]
    total = sum(weights)
    p = [w / total for w in weights]
    q1 = write_prob * sum(sum(1 - (1-p[0])**j for j in range(1, m+1))/m
                          for m in range(1, max_reads+1))/max_reads
    return tuple(accumulate(p)), rho/q1, q1


@dataclass(frozen=True, slots=True)
class Tx:
    uid: int
    arrival: int
    reads: tuple
    writes: tuple
    hot: bool
    gates: tuple
    pred_r: int
    pred_w: int


def transaction(uid, arrival, reads, writes, correct=True, proxy=0, keys=KEYS):
    assert reads and set(writes) <= set(reads)
    reads, writes = tuple(sorted(set(reads))), tuple(sorted(set(writes)))
    r = sum(1 << k for k in reads)
    w = sum(1 << k for k in writes)
    hot = bool((w or r) & HOT_MASK)
    if not correct:
        if hot:
            bit = 1 << (HOT + proxy % (keys-HOT))
            r = (r & ~HOT_MASK) | bit
            if w:
                w = (w & ~HOT_MASK) | bit
        else:
            bit = 1 << (proxy % HOT)
            r |= bit
            if w:
                w |= bit
    gates = tuple(k for k in range(HOT) if w & (1 << k))
    return Tx(uid, arrival, reads, writes, hot, gates, r, w)


def trace(seed, alpha, rho, acc=.85, blocks=BLOCKS, keys=KEYS,
          write_prob=WRITE_PROB, max_reads=3, ticks=4, aligned=True, rate=None):
    """One continuous Poisson stream. Bin into blocks (V3.1) or individual ticks."""
    cdf, nominal, _ = distribution(alpha, rho, keys, write_prob, max_reads)
    rate = nominal if rate is None else rate
    assert rate > 0 and 0 <= acc <= 1
    rng, labels = Random(seed), Random(seed+10**6)
    t = rng.expovariate(rate)
    out = []
    while t < blocks:
        draws = [bisect_left(cdf, rng.random()) for _ in range(rng.randint(1, max_reads))]
        writes = draws[:rng.randint(1, len(draws))] if rng.random() < write_prob else ()
        arrival = int(t)*ticks if aligned else int(t*ticks)
        out.append(transaction(len(out), arrival, draws, writes, labels.random() < acc,
                               labels.randrange(HOT*(keys-HOT)), keys))
        t += rng.expovariate(rate)
    return tuple(out)


class Attempt:
    __slots__ = ('tx', 'eligible', 'retry', 'start', 'snap', 'ready')

    def __init__(self, tx, eligible, retry=0):
        self.tx, self.eligible, self.retry = tx, eligible, retry

    def begin(self, t, versions, duration):
        self.start = t
        self.snap = tuple(versions[k] for k in self.tx.reads)
        self.ready = t + duration


def cause(a, versions, last, t):
    same = False
    for i, k in enumerate(a.tx.reads):
        diff = versions[k] - a.snap[i]
        if diff:
            if last[k] < t or diff > 1:
                return 'inflight_expiry'
            same = True
    return 'same_block' if same else None


def groups(pool, t, cap, ticks=4):
    """Stable greedy independent sets. Stop reading younger tiers once full.
    The deque is already ordered by ready time. Restore all skipped entries
    in insertion order, including entries seen in more than one round.
    """
    batch, rounds = [], 0
    while pool and len(batch) < cap:
        rounds += 1
        seen, taken = [], set()
        r = w = 0
        for _, tier in groupby(pool, lambda a: (t-a.ready)//(3*ticks)):
            part = list(tier)
            seen.extend(part)
            part.sort(key=lambda a: (bool(a.tx.pred_w), a.tx.pred_r.bit_count()))
            for a in part:
                x = a.tx
                if not (r & x.pred_w or w & x.pred_r):
                    batch.append(a)
                    taken.add(a)
                    r |= x.pred_r
                    w |= x.pred_w
                    if len(batch) == cap:
                        break
            if len(batch) == cap:
                break
        for a in seen:
            pool.popleft()
        pool.extendleft(a for a in reversed(seen) if a not in taken)
    return batch, rounds


def backoff(mode, retry, seed, uid, ticks=4):
    """Retry is one-based. Pair jitter by logical client and retry index."""
    if mode == 'fixed':
        return ticks
    delay = ticks * min(16, 2**(retry-1))
    if mode == 'exp':
        return delay
    if mode != 'jitter':
        raise ValueError(mode)
    rng = Random((seed << 48) + (uid << 8) + retry)
    return delay + rng.randint(-(delay//2), delay//2)


def quantile(values, q, ticks):
    return values[ceil(q*len(values))-1]/ticks if values else float('nan')


def simulate(txs, policy, delay, blocks=BLOCKS, cap=CAPACITY, slots=SLOTS, keys=KEYS,
             ticks=4, k=1, age=AGE, retry_mode='fixed', seed=0, fast=False):
    assert policy in ('G_group', 'BG1', 'BG2', 'FIFO') and min(slots, cap, ticks, k) > 0
    assert delay*ticks == int(delay*ticks) > 0 and (age is None or age >= 0)
    duration = int(delay*ticks)
    limit = 2 if policy == 'BG2' else k if policy == 'BG1' else 0
    versions, last, counts = [0]*keys, [-1]*keys, [0]*HOT
    wait = deque()
    pool = FastPool(txs, keys, ticks, cap) if fast and policy != 'FIFO' else deque()
    service, due = defaultdict(list), defaultdict(list)
    n = len(txs)
    assert n
    lat = ([], [])
    offered = [0]*keys
    for x in txs:
        for key in x.writes:
            offered[key] += 1
    idx = t = busy = peak = settled = 0
    starts = submitted = same = expired = dropped = retries = 0
    forced = gated = queued = max_wait = order_wait = max_order = 0
    late = lifetime = group_count = backoffs = 0
    active_slots = active_submits = cap_bound = slot_bound = 0
    horizon = blocks*ticks
    while t < horizon or settled < n:
        ready = service.pop(t, ())
        busy -= len(ready)
        pool.extend(ready)
        if t % ticks == 0 and pool:
            if t <= horizon:
                cap_bound += len(pool) > cap
            if policy == 'FIFO':
                batch = [pool.popleft() for _ in range(min(cap, len(pool)))]
            else:
                batch, rounds = pool.select(t) if fast else groups(pool, t, cap, ticks)
                group_count += rounds
            submitted += len(batch)
            if t <= horizon:
                active_submits += len(batch)
            for a in batch:
                x = a.tx
                order_wait += t-a.ready
                max_order = max(max_order, t-a.ready)
                if limit:
                    for key in x.gates:
                        counts[key] -= 1
                why = cause(a, versions, last, t)
                if why:
                    same += why == 'same_block'
                    expired += why == 'inflight_expiry'
                    if a.retry < RETRIES:
                        retries += 1
                        pause = backoff(retry_mode, a.retry+1, seed, x.uid, ticks)
                        backoffs += pause
                        due[t+pause].append(Attempt(x, t+pause, a.retry+1))
                        continue
                    dropped += 1
                    late += 1
                else:
                    for key in x.writes:
                        assert last[key] != t
                        versions[key] += 1
                        last[key] = t
                    lat[x.hot].append(t-x.arrival)
                    late += t-x.arrival > DEADLINE*ticks
                settled += 1
                lifetime += t-x.arrival

        wait.extend(due.pop(t, ()))
        while idx < n and txs[idx].arrival == t:
            wait.append(Attempt(txs[idx], t))
            idx += 1
        deferred = []
        while wait and busy < slots:
            a = wait.popleft()
            if limit:
                gates = a.tx.gates
                if any(counts[key] >= limit for key in gates):
                    if age is None or t-a.eligible < age*ticks:
                        deferred.append(a)
                        gated += 1
                        continue
                    forced += 1
                for key in gates:
                    counts[key] += 1
            queued += t-a.eligible
            max_wait = max(max_wait, t-a.eligible)
            a.begin(t, versions, duration)
            busy += 1
            starts += 1
            service[a.ready].append(a)
        if t < horizon:
            active_slots += busy
            slot_bound += bool(wait) and busy == slots
        wait.extendleft(reversed(deferred))
        # No force required: a blocked request always has a live holder.
        assert not wait or busy or pool
        peak = max(peak, busy)
        t += 1

    elapsed = max(blocks, (t-1)/ticks)
    cold, hot = sorted(lat[0]), sorted(lat[1])
    all_lat = sorted(cold + hot)
    ok, bad = len(all_lat), same+expired
    assert n == ok+dropped == idx and submitted == ok+bad == n+retries
    assert starts == submitted and not any(counts) and not busy
    assert lifetime == queued+duration*starts+order_wait+backoffs and gated <= queued
    return dict(arrivals=n, success=ok, abandoned=dropped, blocks_elapsed=elapsed,
                submitted=submitted, endorsements=starts, invalid=bad,
                same_block=same, inflight_expiry=expired, refreshes=0,
                retries=retries, forced=forced, deadline_misses=late,
                observed_rho=offered[0]/blocks, observed_max=max(offered)/blocks,
                false_positive=sum(not x.hot and bool((x.pred_w or x.pred_r)&HOT_MASK)
                                   for x in txs),
                false_negative=sum(x.hot and not ((x.pred_w or x.pred_r)&HOT_MASK)
                                   for x in txs),
                invalid_rate=bad/submitted, same_rate=same/submitted,
                expiry_rate=expired/submitted, waste=bad/starts, refresh_share=0,
                waste_incl_refresh=bad/starts, throughput=ok/elapsed,
                completion=ok/n, abandonment=dropped/n,
                p50=quantile(all_lat,.5,ticks), p99=quantile(all_lat,.99,ticks),
                hot_p50=quantile(hot,.5,ticks), hot_p99=quantile(hot,.99,ticks),
                cold_p50=quantile(cold,.5,ticks), cold_p99=quantile(cold,.99,ticks),
                gate_wait=gated/ticks, resource_wait=(queued-gated)/ticks,
                order_wait=order_wait/ticks, backoff_wait=backoffs/ticks,
                total_time=lifetime/ticks, admission_share=gated/lifetime,
                resource_share=(queued-gated)/lifetime, avg_retries=retries/n,
                max_wait=max_wait/ticks, max_order_wait=max_order/ticks,
                deadline_rate=late/n, mean_window=delay+order_wait/ticks/submitted,
                mean_service=delay, mean_slot_ticks=duration, peak_slots=peak, groups=group_count,
                block_util=active_submits/(cap*blocks), slot_util=active_slots/(horizon*slots),
                cap_bound=cap_bound/blocks, slot_bound=slot_bound/horizon)


@lru_cache(None)
def library():
    import ctypes as c
    from pathlib import Path
    lib = c.CDLL(str(Path(__file__).with_name('order_v32.so').resolve()))
    lib.make_pool.restype = c.c_void_p
    lib.destroy_pool.argtypes = [c.c_void_p]
    lib.destroy_pool.restype = None
    lib.submit.argtypes = [c.c_void_p]*3 + [c.c_int]*4 + [c.c_void_p]
    return lib


class FastPool:
    """One live attempt per uid. The native queue keeps only ids and ready ticks."""
    def __init__(self, txs, keys, ticks, cap):
        import ctypes as c
        from array import array
        self.lib = library()
        self.ticks, self.cap = ticks, cap
        assert 1 <= cap <= 64
        data = array('i')
        for i, x in enumerate(txs):
            assert i == x.uid and x.pred_r.bit_length() <= keys and x.pred_w & ~x.pred_r == 0
            assert x.pred_r.bit_count() <= 4
            data.extend((x.pred_r.bit_count(), x.pred_w.bit_count()))
            for mask in (x.pred_r, x.pred_w):
                for j in range(4):
                    bit = mask & -mask
                    data.append(bit.bit_length()-1)
                    mask ^= bit
        self.data = data
        self.out = (c.c_int*cap)()
        self.pending = {}
        self.new = array('i')
        self.handle = self.lib.make_pool(keys)

    def __del__(self):
        if hasattr(self, 'handle'):
            self.lib.destroy_pool(self.handle)

    def extend(self, items):
        for a in items:
            self.pending[a.tx.uid] = a
            self.new.append(a.tx.uid)

    def __len__(self):
        return len(self.pending)

    def select(self, t):
        nr = self.lib.submit(self.handle, self.data.buffer_info()[0],
                             self.new.buffer_info()[0], len(self.new), t, self.ticks,
                             self.cap, self.out)
        del self.new[:]
        return [self.pending.pop(self.out[i]) for i in range(min(self.cap,len(self)))], nr
