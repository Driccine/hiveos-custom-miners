#include "wait.hpp"
#include "tune.h"
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cmath>

struct Sim {
    long long elapsed = 0, lag = 0;
    int queries = 0;
    unsigned hint = 0;
    void run(int latency, unsigned target, int end = 0) {
        long long start = elapsed;
        auto now = [&]() {return elapsed-start;};
        auto query = [&]() {++queries; return now() >= latency ? end : 34;};
        auto sleep = [&](unsigned us) {assert(us && us <= 250000); elapsed += us;};
        int state = powm_wait::adaptive(query,sleep,now,34,2000,hint);
        assert(state == end);
        if (!end) hint = powm_wait::update_hint(hint,now(),target);
        lag += now()-latency;
        assert(now() >= latency);
    }
};
int main(int argc, char **argv) {
    assert(argc == 3);
    int target=std::atoi(argv[1]);
    assert(std::abs(PMH_TUNE_TARGET_S*1000-target)<0.0001);
    assert(std::abs(PMH_TUNE_MAX_S*1000-std::atoi(argv[2]))<0.0001);
    assert(pmh_tune_per_thread(1000000,1000)==unsigned(target));
    assert(pmh_tune_per_thread(1000,10000)==1);
    assert(powm_wait::update_hint(0,123000,120000)==120000);
    assert(powm_wait::update_hint(100000,500000,120000)==105000);
    assert(powm_wait::update_hint(105000,75000,120000)==75000);
    assert(powm_wait::update_hint(80000,100,120000)==0);
    Sim a,b;
    for (int i=0;i<1000;++i) {
        int work=117000+(i*997)%6001;
        a.run(work,0);
        b.run(work,120000);
    }
    assert(b.queries < a.queries);
    assert(b.lag < a.lag);
    if (target==120) std::printf("Simulation 1000 cycles identiques, 117-123 ms, poll 2000 us. Classic / adaptive: %d / %d queries, mean lag %.1f / %.1f us\n",a.queries,b.queries,a.lag/1000.,b.lag/1000.);
    int before=b.queries;
    b.run(0,120000,99);
    assert(b.queries==before+1);
    b.run(115000,120000,99);
    b.run(60000,120000);
    b.run(135000,120000);
    b.run(135000,0);
    assert(b.hint==0);
}
