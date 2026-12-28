// Stable G grouping for large pools. Equivalent to repeated greedy scans:
// place each attempt in the first lane compatible with all earlier attempts.
// Only the first cap lanes can possibly be submitted in this block.
#include <algorithm>
#include <array>
#include <cstdint>
#include <vector>
using namespace std;
struct Entry {int uid, ready;};
struct Keys {int nr, nw, r[4], w[4];};
struct Pool {
    vector<Entry> queue;
    vector<int> lanes[64], bins[10];
    vector<unsigned char> taken;
    vector<uint64_t> readers, writers;
};
extern "C" Pool* make_pool(int keys) {
    auto p = new Pool;
    p->readers.resize(keys);
    p->writers.resize(keys);
    return p;
}
extern "C" void destroy_pool(Pool* p) {delete p;}
extern "C" int submit(Pool* p, const Keys* tx, const int* ids, int n,
                      int t, int ticks, int cap, int* out) {
    auto& q = p->queue;
    for (int i=0; i<n; ++i) q.push_back({ids[i], t});
    auto& r=p->readers;
    auto& w=p->writers;
    fill(r.begin(),r.end(),0);
    fill(w.begin(),w.end(),0);
    p->taken.assign(q.size(),0);
    for (int i=0;i<cap;i++) p->lanes[i].clear();
    int pos=0, size=q.size();
    while (pos<size && int(p->lanes[0].size())<cap) {
        int age=(t-q[pos].ready)/(3*ticks);
        for (auto& v:p->bins) v.clear();
        do {
            auto& x=tx[q[pos].uid];
            p->bins[(x.nw ? 5 : 0)+x.nr].push_back(pos++);
        } while(pos<size && (t-q[pos].ready)/(3*ticks)==age);
        for (auto& v:p->bins) for(int j:v) {
            auto& x=tx[q[j].uid];
            uint64_t bad=0;
            for(int k=0;k<x.nr;k++) bad |= w[x.r[k]];
            for(int k=0;k<x.nw;k++) bad |= r[x.w[k]];
            if (!~bad) continue;
            int lane=__builtin_ctzll(~bad);
            if(lane>=cap) continue;
            uint64_t bit=uint64_t(1)<<lane;
            for(int k=0;k<x.nr;k++) r[x.r[k]] |= bit;
            for(int k=0;k<x.nw;k++) w[x.w[k]] |= bit;
            p->lanes[lane].push_back(j);
        }
    }
    int count=0, groups=0;
    for(int i=0;i<cap && count<cap && !p->lanes[i].empty();i++){
        ++groups;
        for(int j:p->lanes[i]){
            p->taken[j]=1;
            out[count++]=q[j].uid;
            if(count==cap) break;
        }
    }
    int dst=0;
    for(int i=0;i<size;i++) if(!p->taken[i]) q[dst++]=q[i];
    q.resize(dst);
    return groups;
}
