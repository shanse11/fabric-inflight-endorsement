import unittest
from statistics import mean

from sim_v31 import (Attempt, POLICIES, admission, cause, distribution, groups,
                     simulate, trace, transaction)


def writer(i, t=0):
    return transaction(i, t, [0], [0])


class Semantics(unittest.TestCase):
    def test_bg_stacks_grouping_and_gate(self):
        txs = (writer(0), writer(1), transaction(2, 0, [0], []))
        bg = simulate(txs, 'BG1', 1)
        self.assertEqual((bg['gate_wait'], bg['invalid'], bg['groups']), (1, 0, 3))
        for other in ('G_group', 'B_admit_1', 'BG2'):
            self.assertEqual(simulate(txs, other, 1)['invalid'], 1)

    def test_rg_counts_readers_and_blocks_writers(self):
        txs = (transaction(0, 0, [0], []), transaction(1, 0, [0], []), writer(2))
        self.assertEqual(simulate(txs, 'RG2', 3)['gate_wait'], 3)
        self.assertEqual(simulate(txs, 'BG2', 3)['gate_wait'], 0)
        self.assertEqual(simulate(txs[::-1], 'RG2', 3)['gate_wait'], 3)

    def test_rg_hot_secondary_read(self):
        a = Attempt(transaction(0, 0, [5, 1], [5]), 0)
        self.assertEqual(admission(a, [0, 2], 'RG2', 0), 'defer')
        self.assertEqual(admission(a, [0, 2], 'BG2', 0), 'allow')

    def test_refresh_charged_and_limited(self):
        txs = (writer(0), transaction(1, 1, [0], []), writer(2, 2))
        # Stale at t=3, stale again at t=5, retry at t=6, success t=8.
        r = simulate(txs, 'CG', 2)
        self.assertEqual((r['refreshes'], r['inflight_expiry'], r['retries']), (1, 1, 1))
        self.assertEqual((r['endorsements'], r['waste'], r['waste_incl_refresh']), (5, .2, .4))
        self.assertEqual(r['p99'], 7)

    def test_refresh_per_client_attempt(self):
        txs = [writer(i, t) for i, t in enumerate((0, 2, 5))] + [transaction(4, 1, [0], [])]
        r = simulate(sorted(txs, key=lambda x: x.arrival), 'CG', 2)
        self.assertEqual((r['refreshes'], r['retries']), (2, 1))

    def test_retry_exemption_and_force(self):
        for retry, expected in [(0, 'force'), (1, 'retry')]:
            self.assertEqual(admission(Attempt(writer(0), 0, retry), [2], 'BG2R', 8), expected)
        txs = tuple(writer(i) for i in range(5))
        r = simulate(txs, 'BG2R', 3)
        self.assertGreater(r['retry_over_limit'], 0)
        self.assertEqual(r['retry_pass'], r['retries'])
        self.assertEqual(r['forced'], 0)
        self.assertEqual(simulate(txs, 'BG2', 3)['retry_pass'], 0)

    def test_age_and_resource_limit(self):
        txs = [writer(0), writer(1)]
        r = simulate(txs, 'BG1', 10)
        self.assertEqual((r['forced'], r['gate_wait']), (1, 8))
        r = simulate(txs, 'BG1', 10, slots=1)
        self.assertEqual((r['forced'], r['resource_wait']), (0, 10))

    def test_in_pool_counts_until_validation(self):
        x = (writer(0), transaction(1, 0, [5], []), writer(2, 1))
        self.assertEqual(simulate(x, 'BG1', 1, cap=1)['gate_wait'], 1)

    def test_mvcc_precedence(self):
        a = Attempt(transaction(0, 0, [0, 1], []), 0)
        a.begin(0, [0, 0], 3)
        self.assertIsNone(cause(a, [0, 0], [-1, -1], 3))
        self.assertEqual(cause(a, [1, 0], [3, -1], 3), 'same_block')
        self.assertEqual(cause(a, [1, 1], [3, 2], 3), 'inflight_expiry')
        self.assertEqual(cause(a, [2, 0], [3, -1], 3), 'inflight_expiry')

    def test_group_age(self):
        old, new = Attempt(writer(0), 0), Attempt(transaction(1, 3, [0], []), 3)
        old.ready, new.ready = 1, 4
        self.assertEqual(groups([new, old], 4, 1), ([[old]], [new]))

    def test_retry_cap(self):
        r = simulate([writer(i) for i in range(12)], 'FIFO', 1)
        self.assertEqual((r['success'], r['abandoned'], r['p99']), (11, 1, 21))
        self.assertEqual((r['retries'], r['deadline_misses']), (65, 2))

    def test_prediction_errors(self):
        fn = transaction(0, 0, [0], [0], False)
        fp = transaction(1, 0, [7], [], False)
        self.assertEqual((fn.gates, fn.read_gates, fp.gates, fp.read_gates), ((), (), (), (0,)))
        self.assertEqual(admission(Attempt(fp, 0), [2], 'RG2', 1), 'defer')

    def test_density_calibration_and_pairing(self):
        self.assertAlmostEqual(distribution(1.2, .7, 100, .3)[1] * .3,
                               distribution(1.2, .7, 100, .5)[1] * .5)
        x = trace(3001, 1.2, .7, keys=100, write_prob=.3)
        self.assertTrue(24 <= max(max(t.reads) for t in x) < 100)
        for p in POLICIES:
            r = simulate(x, p, 3, keys=100)
            self.assertEqual(r['success'] + r['abandoned'], len(x))
            self.assertEqual(r['endorsements'], len(x) + r['retries'] + r['refreshes'])
        self.assertEqual(x, trace(3001, 1.2, .7, keys=100, write_prob=.3))

    def test_v3_defaults(self):
        traces = [trace(i, 1.2, .7) for i in range(3000, 3030)]
        self.assertEqual(traces[0], trace(3000, 1.2, .7, keys=24, write_prob=.5))
        for policy, target in [('G_group', .7626), ('B_admit_1', .8822)]:
            actual = mean(simulate(x, policy, 3)['invalid_rate'] for x in traces)
            self.assertAlmostEqual(actual, target, delta=.001)


if __name__ == '__main__':
    unittest.main()
