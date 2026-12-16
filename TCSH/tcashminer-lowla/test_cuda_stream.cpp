#include "gpu/tg_engine.cpp"
#include <cassert>
#include <array>
#include <set>
#include <utility>
struct CUctx_st {};
static CUcontext current=nullptr;
struct CUfunc_st { unsigned id; };
struct CUstream_st {
    unsigned flags;
    CUcontext owner;
    std::vector<std::string> ops;
    const void* delayed_src = nullptr;
    void* delayed_dst = nullptr;
    size_t size = 0;
    CUdeviceptr state = 0;
};
static std::set<void*> pins;
static std::set<CUstream> streams;
static unsigned hsync=0, hasync=0, frees=0, syncs=0;
static int fail_kernel=-1;
static bool fail_pin=false, fail_dev=false, query_ready=false, query_error=false;
static bool pinnedptr(const void* ptr) { for (auto p:pins) if (ptr==p || ptr==static_cast<unsigned char*>(p)+64) return true; return false; }
static int mrctx(CUcontext ctx) {current=ctx; return 0;}
static int mrpin(void** p, size_t n,unsigned flags){assert(flags==0 && n>18436);if(fail_pin)return 2;*p=calloc(1,n);pins.insert(*p);return 0;}
static int mrpinfree(void* p){assert(pins.erase(p)==1); free(p);frees++;return 0;}
static int mrstreamcreate(CUstream* s,unsigned flags){*s=new CUstream_st{};(*s)->flags=flags;(*s)->owner=current;streams.insert(*s);return 0;}
static int mrstreamdestroy(CUstream s){assert(current==s->owner);assert(streams.erase(s)==1);delete s;return 0;}
static int mrmemalloc(CUdeviceptr* dst,size_t n){if(fail_dev)return 2;*dst=(CUdeviceptr)calloc(1,n);return 0;}
static int mrmemfree(CUdeviceptr p){free((void*)p);return 0;}
static int mrhtod(CUdeviceptr dst,const void* src,size_t n){assert(n==44 && !pinnedptr(src));memcpy((void*)dst,src,n);++hsync;return 0;}
static int mrhtodasync(CUdeviceptr dst,const void* src,size_t n,CUstream s){assert(current==s->owner && s->flags==1 && pinnedptr(src) && n==44);s->ops.push_back("HtoD");s->delayed_src=src;s->state=dst;s->size=n;++hasync;return 0;}
static int mrms(CUdeviceptr,unsigned value,size_t,CUstream s){assert(current==s->owner && value==0);s->ops.push_back("memset");return 0;}
static int mrlaunch(CUfunction f,unsigned gx,unsigned gy,unsigned gz,unsigned bx,unsigned by,unsigned bz,unsigned sm,CUstream s,void** args,void** extra) {
  assert(current==s->owner && gy==1 && gz==1 && by==1 && bz==1 && sm==0 && args && !extra);
  const unsigned grid[]={8192,4096,2048,2048,2048,2048,2048,2048,2048,4096};
  const unsigned block[]={128,512,640,640,640,640,512,512,512,128};
  assert(grid[f->id]==gx && block[f->id]==bx);
  s->ops.push_back("kernel"+std::to_string(f->id));
  if ((int)f->id==fail_kernel) return 7;
  return 0;
}
static int mrdtohasync(void* dst,CUdeviceptr,size_t bytes,CUstream s){assert(current==s->owner && bytes==(9*512+1)*4);assert((s->flags==1)==pinnedptr(dst));s->ops.push_back("DtoH");s->delayed_dst=dst;return 0;}
static void complete_mock(CUstream s){
  assert(current==s->owner);
  if(s->delayed_src){memcpy((void*)s->state,s->delayed_src,s->size);s->delayed_src=nullptr;}
  if(s->delayed_dst){
    uint32_t* out=static_cast<uint32_t*>(s->delayed_dst);
    for(unsigned i=0;i<512;i++)out[i]=i;
    out[9*512]=1;
    s->delayed_dst=nullptr;
  }
}
static int mrsync(CUstream s){syncs++;complete_mock(s);s->ops.push_back("sync");return 0;}
static int mrquery(CUstream s){
  assert(current==s->owner);
  s->ops.push_back("query");
  if(query_error) return 7;
  if(!query_ready) return 600;
  complete_mock(s);return 0;
}
static void mock_setup(){
  cu.CtxSetCurrent=mrctx;cu.MemHostAlloc=mrpin;cu.MemFreeHost=mrpinfree;cu.StreamCreate=mrstreamcreate;cu.StreamDestroy=mrstreamdestroy;
  cu.MemAlloc=mrmemalloc;cu.MemFree=mrmemfree;
  cu.MemcpyHtoD=mrhtod;cu.MemcpyHtoDAsync=mrhtodasync;
  cu.MemsetD32Async=mrms;cu.LaunchKernel=mrlaunch;cu.MemcpyDtoHAsync=mrdtohasync;cu.StreamSynchronize=mrsync;stream_query=mrquery;
}
int main(){
 mock_setup();
 std::string empty_what; assert(pick_image(75,empty_what)==nullptr); // empty image library
 Image a; a.kind=0;a.arch=70;g_images.push_back(a);a.arch=75;g_images.push_back(a);a.arch=80;g_images.push_back(a);a.arch=86;g_images.push_back(a);a.kind=1;a.arch=50;g_images.push_back(a);
 std::string what;
 assert(pick_image(75,what)->arch==75 && what=="cubin sm_75");
 assert(pick_image(86,what)->arch==86 && what=="cubin sm_86");
 assert(pick_image(87,what)->arch==86 && what=="cubin sm_86");
 assert(pick_image(89,what)->arch==86 && what=="cubin sm_86"); // exact 89 absent from synthetic image set
 assert(pick_image(90,what)->kind==1 && what.find("PTX compute_50")!=std::string::npos);
 CUctx_st ctx1,ctx2; Dev dev;dev.ctx=&ctx1;dev.ordinal=0; dev.mode=1;dev.refs=1;dev.layout[0]=30000;dev.layout[1]=0;dev.layout[2]=64;dev.layout[3]=64;dev.layout[4]=128;dev.layout[5]=18436;
 std::array<CUfunc_st,11> f;for(unsigned i=0;i<11;i++){f[i].id=i;dev.f[i]=&f[i];}
 g_devs[0]=&dev;
 unsetenv("TCASH_CUDA_PINNED");
 auto* normal=static_cast<TgCtx*>(tg_create(0));assert(normal && !normal->pinned && normal->st->flags==0 && pins.empty());
 tg_destroy(normal);
 setenv("TCASH_CUDA_PINNED","1",1);
 auto* a1=static_cast<TgCtx*>(tg_create(0));auto* a2=static_cast<TgCtx*>(tg_create(0));
 assert(a1 && a2 && a1->pinned && a2->pinned && a1->pinned!=a2->pinned && a1->st!=a2->st && a1->eq!=a2->eq);
 uint8_t header[108]={},nonce[32]={};uint32_t sols[16*512]={};int ns=0;double ms=0;
 std::vector<std::string> expected={"HtoD","memset"};for(int i=0;i<10;i++)expected.push_back("kernel"+std::to_string(i));expected.push_back("DtoH");expected.push_back("sync");
 for(auto c:{a1,a2}){
   assert(tg_solve(c,header,nonce,sols,&ns,&ms)==0 && ns==1 && c->st->ops==expected);
   for(unsigned k=0;k<512;k++) assert(sols[k]==k);
   assert(c->st->delayed_src==nullptr && c->st->delayed_dst==nullptr);
 }
 assert(hasync==2 && hsync==0);
 a1->st->ops.clear();fail_kernel=3;
 assert(tg_solve(a1,header,nonce,sols,&ns,&ms)==-2);
 assert(a1->st->ops==std::vector<std::string>({"HtoD","memset","kernel0","kernel1","kernel2","kernel3","sync"}));
 fail_kernel=-1;
 tg_destroy(a1);tg_destroy(a2);assert(pins.empty() && streams.empty() && frees==2);
 fail_pin=true;auto* legacy=static_cast<TgCtx*>(tg_create(0));assert(legacy && !legacy->pinned && legacy->st->flags==0);
 assert(tg_solve(legacy,header,nonce,sols,&ns,&ms)==0 && ns==1 && hsync==1);
 expected.erase(expected.begin());assert(legacy->st->ops==expected);
 tg_destroy(legacy);assert(pins.empty()&&streams.empty());
 fail_pin=false;fail_dev=true;assert(tg_create(0)==nullptr && pins.empty() && streams.empty() && frees==3);
 fail_dev=false;
 Dev dev2=dev;dev2.ctx=&ctx2;dev2.ordinal=1;g_devs[1]=&dev2;
 auto* a3=static_cast<TgCtx*>(tg_create(0));auto* a4=static_cast<TgCtx*>(tg_create(1));
 assert(a3 && a4 && tg_async_ready(a3) && tg_async_ready(a4));
 unsigned before=syncs;
 assert(tg_submit(a3,header,nonce)==0 && tg_submit(a4,header,nonce)==0);
 assert(a3->in_flight && a4->in_flight && syncs==before);
 assert(tg_submit(a3,header,nonce)==-2); // cannot overwrite a pending nonce
 ns=-1;assert(tg_poll(a3,sols,&ns,&ms)==1 && ns==-1 && a3->in_flight);
 query_ready=true;
 assert(tg_poll(a4,sols,&ns,&ms)==0 && ns==1 && !a4->in_flight && a3->in_flight);
 assert(tg_poll(a3,sols,&ns,&ms)==0 && ns==1 && !a3->in_flight);
 assert(syncs==before); // both completed without a blocking stream wait
 for(unsigned k=0;k<512;k++) assert(sols[k]==k);
 assert(tg_poll(a4,sols,&ns,&ms)==-1);
 assert(tg_submit(a3,header,nonce)==0);
 query_error=true;assert(tg_poll(a3,sols,&ns,&ms)==-2 && a3->in_flight);
 tg_destroy(a3);tg_destroy(a4);
 assert(pins.empty() && streams.empty() && frees==5);
 assert(dev.refs==1 && dev2.refs==1);g_devs.clear();
 printf("PASS: SM75/86 image dispatch; exact ten-kernel mapping; isolated pinned streams; async order; failure drain; allocation fallback/cleanup. CUDA calls mocked, no GPU performance claim.\n");
}
