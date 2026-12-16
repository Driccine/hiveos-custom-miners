// Exercise actual host scheduler with fake independent solver contexts; no GPU or network.
#define main tcashminer_main
#include "src/main.cpp"
#undef main
#include <array>
#include <cassert>
struct Fake { int d; std::thread::id owner; bool pending=false; int polls=0; };
static std::mutex mock_lock;
static std::set<std::thread::id> submitters;
static std::set<std::string> nonces;
static std::array<int,6> completions{};
static int creates=0,destroys=0,drained=0,block_calls=0;
static bool fallback=false, inject_error=false;
static void record_nonce(Fake* f,const uint8_t* h,const uint8_t* n) {
    assert(f->owner==std::this_thread::get_id());
    std::lock_guard<std::mutex> l(mock_lock);
    assert(nonces.insert(to_hex(h,108)+to_hex(n,32)).second);
    submitters.insert(f->owner);
    assert(n[0]==42 && n[1]==f->d); // extranonce and unique lane index
}
static void finish(Fake* f) {
    std::lock_guard<std::mutex> l(mock_lock);
    completions[f->d]++;
    if(std::all_of(completions.begin(),completions.end(),[](int n){return n>=4;}))g_running=false;
}
extern "C" {
void* tg_create(int d){std::lock_guard<std::mutex> l(mock_lock);++creates;return new Fake{d,std::this_thread::get_id()};}
void tg_destroy(void* p){auto*f=(Fake*)p;assert(f->owner==std::this_thread::get_id());std::lock_guard<std::mutex> l(mock_lock);++destroys;if(f->pending)++drained;delete f;}
int tg_async_ready(void*){return !fallback;}
int tg_submit(void* p,const uint8_t* h,const uint8_t* n){auto*f=(Fake*)p;assert(!f->pending);record_nonce(f,h,n);f->pending=true;f->polls=0;return 0;}
int tg_poll(void* p,uint32_t*,int* n,double* ms){auto*f=(Fake*)p;assert(f->pending && f->owner==std::this_thread::get_id());if(inject_error&&f->d==0)return -2;if(++f->polls<3)return 1;f->pending=false;*n=0;*ms=1;finish(f);return 0;}
int tg_solve(void* p,const uint8_t* h,const uint8_t* n,uint32_t*,int* nc,double* ms){auto*f=(Fake*)p;record_nonce(f,h,n);{std::lock_guard<std::mutex> l(mock_lock);++block_calls;}*nc=0;*ms=1;finish(f);std::this_thread::sleep_for(std::chrono::microseconds(100));return 0;}
int tg_device_count(){return 6;}
const char* tg_name(void*){return "mock";}
const char* tg_last_error(void*){return "mock error";}
int tg_compute_capability(void*){return 75;}
int tg_sm_count(void*){return 1;}
uint64_t tg_memory(void*){return 8ull<<30;}
uint64_t tg_memory_used(void*){return 500ull<<20;}
const char* tg_layout(){return "mock";}
void tg_set_kernel_path(const char*){}
void tg_set_sched(int,int){}
int tg_sched(void*){return TG_SCHED_BLOCKING;}
const char* tg_image(void*){return "mock";}
int tg_mode(void*){return 1;}
int tg_device_info(int,char*,int,int*,int*,uint64_t*){return -1;}
int tg_device_bus(int,char*,int){return -1;}
uint64_t tg_memory_needed(int){return 500ull<<20;}
}
static void reset() {
    g_stats.clear();for(int i=0;i<6;i++)g_stats.emplace_back(new GpuStat());
    g_running=true;g_gpu_failed=0;g_clean_seq=0;g_paused=false;g_shares.clear();
    auto job=std::make_shared<PoolJob>();job->seq=1;job->xn_len=1;job->xn[0]=42;g_job=job;
    creates=destroys=drained=block_calls=0;completions.fill(0);submitters.clear();nonces.clear();
}
static void test_groups(int workers,bool use_fallback,bool fail) {
    reset();fallback=use_fallback;inject_error=fail;
    Config cfg;cfg.host_workers=workers;cfg.poll_us=100;
    auto groups=group_assignments({0,1,2,3,4,5},workers);
    assert(groups.size()==(size_t)workers);
    // Guard test from hanging if any lane is starved or never finishes.
    auto start=Clock::now();
    std::vector<std::thread> th;
    for(auto g:groups)th.emplace_back(grouped_worker,std::cref(cfg),g);
    while(g_running && Clock::now()-start<std::chrono::seconds(10))
      std::this_thread::sleep_for(std::chrono::milliseconds(1));
    assert(!g_running);
    for(auto& t:th)t.join();
    assert(creates==destroys);
    for(auto& st:g_stats)assert(!st->alive);
    if(fail){assert(g_gpu_failed==1 && drained>0);return;}
    assert(!g_gpu_failed && submitters.size()==(size_t)(use_fallback?6:workers));
    assert((block_calls>0)==use_fallback);
    for(int i=0;i<6;i++)assert(completions[i]>=4 && g_stats[i]->runs==uint64_t(completions[i]));
}
static void test_proof_path(){
    reset();
    auto j=std::make_shared<PoolJob>();j->seq=3;j->job_id="test";j->xn_len=4;memset(j->target,0xff,32);
    uint8_t h[EQ_HEADER_BYTES],sol[EQ_SOL_BYTES];uint32_t idx[EQ_SOL_INDICES];
    assert(vec_header(EQ_VECTORS[0],true,h));
    assert(hex_to_bytes(EQ_VECTORS[0].sols[0],sol,EQ_SOL_BYTES));eq_expand(sol,idx);
    complete_nonce(0,0,j,h,idx,1,1);
    assert(g_stats[0]->sols==1 && g_stats[0]->shares==1 && g_shares.size()==1);
    assert(g_shares.front().job==j && g_shares.front().nonce2_hex==to_hex(h+112,28));
    g_clean_seq=4;
    complete_nonce(0,0,j,h,idx,1,1);
    assert(g_stats[0]->sols==2 && g_stats[0]->shares==1 && g_shares.size()==1);
    idx[2]^=1;complete_nonce(0,0,j,h,idx,1,1);
    assert(g_stats[0]->bad==1 && g_stats[0]->sols==2);
}
int main(){
    Config c;assert(apply_option(c,"host_workers","1") && c.host_workers==1);
    assert(!apply_option(c,"host_workers","-1") && !apply_option(c,"poll_us","0"));
    assert(apply_option(c,"poll_us","700") && c.poll_us==700);
    test_groups(1,false,false);test_groups(2,false,false);test_groups(1,true,false);
    test_groups(1,false,true);test_proof_path();
    puts("PASS: six simulated solvers on 1/2 host threads, unique nonces, fair progress, dedicated fallback, failure drain, valid share and stale/corrupt proof handling");
}
