import unittest
from random import Random

import sim_v3 as s


def tx(i, t=0, k=0, write=True, correct=True):
    return s.transaction(i, t, [k], [k] if write else [], correct)


def attempt(x, start=0):
    a = s.Attempt(x, start)
    a.begin(start, [0]*s.KEYS, 1)
    return a


class SimulationTests(unittest.TestCase):
    def test_same_block_reader_and_fresh_retry(self):
        r = s.simulate([tx(0), tx(1, write=False)], 'FIFO', 1, 1)
        self.assertEqual((r['same_block'], r['inflight_expiry'], r['p99']), (1, 0, 3))
        self.assertEqual(r['retries'], 1)

    def test_inflight_at_start_not_end(self):
        r = s.simulate([tx(0), tx(1, 1, write=False)], 'FIFO', 3, 2)
        self.assertEqual((r['inflight_expiry'], r['same_block'], r['p99']), (1, 0, 7))

    def test_mixed_earlier_change_wins(self):
        a = attempt(s.transaction(0, 0, [0, 1], [0]))
        self.assertEqual(s.cause(a, [1, 1], [3, 2], 3), 'inflight_expiry')
        self.assertEqual(s.cause(a, [2, 0], [3, -1], 3), 'inflight_expiry')
        self.assertEqual(s.cause(a, [1, 0], [3, -1], 3), 'same_block')

    def test_atomic_failure(self):
        x = s.transaction(1, 0, (0, 1), (0, 1))
        r = s.simulate([tx(0), x, tx(2, k=1, write=False)], 'FIFO', 1, 1)
        self.assertEqual(r['invalid'], 1)

    def test_threshold_and_age(self):
        a = attempt(s.transaction(0, 0, (0, 2), (0, 2)))
        for k in (1, 2, 3):
            self.assertEqual(s.admission(a, [0, 0, k-1], k, 0), 'allow')
            self.assertEqual(s.admission(a, [0, 0, k], k, s.AGE-1), 'defer')
            self.assertEqual(s.admission(a, [0, 0, k], k, s.AGE), 'force')
        r = s.simulate([tx(0), tx(1)], 'B_admit_1', 10, 1)
        self.assertEqual((r['gate_wait'], r['forced']), (s.AGE, 1))

    def test_order_pool_still_counts(self):
        r = s.simulate([tx(0, k=8), tx(1), tx(2, 1)], 'B_admit_1', 1, 2, cap=1)
        self.assertEqual((r['gate_wait'], r['invalid']), (1, 0))

    def test_abandonment_backoff_and_cap(self):
        r = s.simulate([tx(i) for i in range(12)], 'FIFO', 1, 1)
        self.assertEqual((r['success'], r['abandoned'], r['blocks_elapsed']), (11, 1, 21))
        self.assertEqual(r['retries'], sum(range(11))+10)
        self.assertEqual(r['deadline_misses'], 2)

    def test_shared_immutable_trace(self):
        a = s.trace(1, .8, .7, blocks=20)
        for p in s.POLICIES:
            r = s.simulate(a, p, 3, 20)
            self.assertEqual(r['arrivals'], len(a))
            self.assertEqual(a, s.trace(1, .8, .7, blocks=20))
        b = s.trace(1, .8, .7, 1, True, 20)
        signature = lambda z: [(x.arrival, x.reads, x.writes) for x in z]
        self.assertEqual(signature(a), signature(b))
        self.assertTrue(all(x.pred_r == x.rmask and x.pred_w == x.wmask for x in b))

    def test_conservation(self):
        data = s.trace(17, 1.2, 1.3, .7, True, 35)
        for p in s.POLICIES:
            r = s.simulate(data, p, 3, 35, cap=4, slots=6)
            self.assertEqual(r['success'] + r['abandoned'], len(data))
            self.assertEqual(r['endorsements'], r['success'] + r['same_block']
                             + r['inflight_expiry'] + r['refreshes'])
            self.assertLessEqual(r['peak_slots'], 6)
            self.assertAlmostEqual(r['same_rate']+r['expiry_rate'], r['invalid_rate'])

    def test_misclassification_routes(self):
        fn, fp = attempt(tx(0, correct=False)), attempt(tx(1, k=7, correct=False))
        self.assertEqual(s.priority(fn, 'A_sched'), 1)
        self.assertEqual(s.priority(fp, 'AB'), 0)
        self.assertEqual(s.admission(fn, [1]*5, 1, 0), 'allow')
        self.assertEqual(s.admission(fp, [1]*5, 1, 0), 'defer')
        self.assertEqual(s.simulate([tx(0), fp.tx], 'B_admit_1', 3, 1)['gate_wait'], 3)
        self.assertEqual(s.simulate([tx(0), fn.tx], 'B_admit_1', 3, 1)['gate_wait'], 0)

    def test_group_age_prevents_starvation(self):
        old = attempt(tx(0, k=7))
        fresh = attempt(tx(1, k=7, write=False), 3)
        self.assertEqual(s.groups([fresh, old], 4, 1), ([[old]], [fresh]))
        self.assertEqual(s.groups([old, fresh], 4, 2), ([[old], [fresh]], []))

    def test_group_shared_read(self):
        a, b, c = [attempt(tx(i, write=(i == 2))) for i in range(3)]
        self.assertEqual(s.groups([c, a, b], 1, 3), ([[a, b], [c]], []))

    def test_scan_defers_without_refresh(self):
        r = s.simulate([tx(0), tx(1)], 'F_scan', 1, 1)
        self.assertEqual((r['same_block'], r['inflight_expiry'], r['max_order_wait']), (0, 1, 1))

    def test_scan_matches_greedy(self):
        rng, q, pool = Random(9), s.Scan(), []
        for x in s.trace(9, 0, .95, blocks=100):
            a = attempt(x)
            q.add(a)
            pool.append(a)
            if rng.random() < .2:
                selected, left = [], []
                r = w = 0
                for b in pool:
                    if len(selected) == 7 or b.tx.rmask & w or b.tx.wmask & r:
                        left.append(b)
                    else:
                        selected.append(b)
                        r |= b.tx.rmask
                        w |= b.tx.wmask
                self.assertEqual(q.take(7), selected)
                pool = left

    def test_resource_wait(self):
        r = s.simulate([tx(0), tx(1)], 'FIFO', 3, 1, slots=1)
        self.assertEqual((r['resource_wait'], r['invalid'], r['p99']), (3, 0, 6))

    def test_refresh_charged(self):
        r = s.simulate([tx(0), tx(1, 1)], 'C_refresh', 3, 2)
        self.assertEqual((r['refreshes'], r['endorsements'], r['invalid']), (1, 3, 0))
        self.assertEqual(r['waste_incl_refresh'], 1/3)

    def test_uniform_calibration(self):
        _, rate, eff = s.distribution(0, .7)
        p = 1/s.KEYS
        expected = .5*(11*p/18 + 5*(2*p-p*p)/18 + (1-(1-p)**3)/9)
        self.assertAlmostEqual(rate * expected, .7)
        self.assertAlmostEqual(eff, .7*s.KEYS*sum(1-(1-p)**j for j in (1,2,3))/3)


if __name__ == '__main__':
    unittest.main()
