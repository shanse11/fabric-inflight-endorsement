import csv
import unittest
from pathlib import Path
from statistics import mean
from sim_v32 import (Attempt, backoff, cause, distribution, simulate, trace, transaction)


def writer(i, t=0):
    return transaction(i, t, [0], [0])


class Timing(unittest.TestCase):
    def test_quarter_and_boundary(self):
        for d, service, wait in [(.25,1,.5),(.75,3,0),(1,4,.75)]:
            r = simulate([writer(0,1)], 'G_group', d, blocks=1)
            self.assertEqual((r['p99'], r['mean_slot_ticks'], r['order_wait']),
                             (d+wait, service, wait))

    def test_gate_held_through_pool(self):
        r = simulate([writer(0),writer(1,1)],'BG1',.25,slots=1)
        self.assertEqual((r['gate_wait'],r['resource_wait'],r['invalid']),(.75,0,0))

    def test_expiry_across_commit(self):
        r = simulate([writer(0),writer(1,1)],'G_group',1)
        self.assertEqual((r['inflight_expiry'],r['same_block'],r['backoff_wait']),(1,0,1))

    def test_version_precedence(self):
        a = Attempt(transaction(0,0,[0,1],[]),0)
        a.begin(0,[0,0],8)
        self.assertEqual(cause(a,[1,0],[8,0],8),'same_block')
        for versions, last in [([1,1],[8,4]),([2,0],[8,0])]:
            self.assertEqual(cause(a,versions,last,8),'inflight_expiry')

    def test_slot_release_each_tick(self):
        r = simulate([writer(0),writer(1)],'G_group',.25,slots=1,blocks=1)
        self.assertEqual((r['resource_wait'],r['slot_util'],r['slot_bound']),(.25,.5,.25))

    def test_delayed_order(self):
        r = simulate([writer(0),writer(1)],'G_group',1,cap=1,blocks=1)
        self.assertEqual((r['order_wait'],r['cap_bound'],r['block_util']),(1,1,1))

    def test_age_and_k(self):
        x=[writer(0),writer(1)]
        self.assertEqual(simulate(x,'BG1',3,age=2)['forced'],1)
        self.assertEqual(simulate(x,'BG1',3,age=4)['forced'],0)
        self.assertEqual(simulate(x,'BG1',1,k=2)['same_block'],1)
        self.assertEqual(simulate(x,'BG1',1)['same_block'],0)

    def test_no_force_drains(self):
        r=simulate([writer(i) for i in range(15)],'BG1',2,age=None,blocks=1)
        self.assertEqual((r['forced'],r['success'],r['p99'],r['deadline_misses']),(0,15,30,5))

    def test_retries(self):
        self.assertEqual([backoff('exp',i,0,0) for i in range(1,8)],[4,8,16,32,64,64,64])
        for i in range(1,11):
            base=backoff('exp',i,0,0)
            vals=[backoff('jitter',i,3000,j) for j in range(100)]
            self.assertTrue(min(vals)>=base/2 and max(vals)<=1.5*base)
            self.assertGreater(len(set(vals)),1)
            self.assertEqual(vals[2],backoff('jitter',i,3000,2))
        x=[writer(i) for i in range(12)]
        r=simulate(x,'FIFO',1)
        self.assertEqual((r['abandoned'],r['retries'],r['deadline_misses']),(1,65,2))
        self.assertEqual(simulate(x,'FIFO',1,retry_mode='exp')['p99'],11+15+6*16)

    def test_pairing(self):
        x=trace(3000,1.2,.7)
        y=trace(3000,1.2,.7,.5,aligned=False)
        self.assertEqual([(a.arrival,a.reads,a.writes) for a in x],
                         [(a.arrival//4*4,a.reads,a.writes) for a in y])
        self.assertTrue(any(a.arrival%4 for a in y))
        self.assertNotEqual([a.pred_r for a in x],[a.pred_r for a in y])

    def test_realism(self):
        _,rate,q=distribution(.8,.4,1000,.2,2)
        self.assertAlmostEqual(rate*q,.4)
        x=trace(3001,.8,.4,keys=1000,write_prob=.2,max_reads=2,rate=70)
        self.assertTrue(20000<len(x)<22000)
        self.assertEqual(max(len(a.reads) for a in x),2)
        self.assertGreater(max(max(a.reads) for a in x),900)

    @unittest.skipUnless(Path('order_v32.so').exists(),'optional native orderer')
    def test_native_matches_python(self):
        for keys, cap, d in [(24,5,1.25),(1000,9,.5),(24,64,2)]:
            x=trace(3002,.8,.7,blocks=20,keys=keys,rate=15,aligned=False)
            for mode in ['G_group','BG1']:
                cfg=dict(blocks=20,keys=keys,slots=24,cap=cap,retry_mode='jitter')
                self.assertEqual(simulate(x,mode,d,**cfg),simulate(x,mode,d,fast=True,**cfg))

    def test_v31(self):
        old=Path('../experiment-v31/results_raw.csv')
        expected={}
        if old.exists():
            with old.open() as f:
                for a in csv.DictReader(f):
                    if (a['grid'],a['alpha'],a['rho_hot'])==('main','1.2','0.7'):
                        expected[int(a['seed']),a['policy'],int(a['D'])]=a
        for p,target in [('G_group',.2570),('BG1',.0896)]:
            samples=[]
            for s in range(3000,3030):
                x=trace(s,1.2,.7)
                r=simulate(x,p,1)
                samples.append(r['invalid_rate'])
                if expected:
                    for metric in r.keys() & expected[s,p,1].keys() - {'mean_slot_ticks'}:
                        self.assertAlmostEqual(r[metric],float(expected[s,p,1][metric]))
            self.assertAlmostEqual(mean(samples),target,delta=.0001)


if __name__=='__main__':
    unittest.main()
