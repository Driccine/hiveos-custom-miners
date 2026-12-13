// Test-only CUDA API stub. Checks ABI, round geometry and headers, no GPU execution.
// Only loaded in isolated offline tests. Never ship this library with the miner.
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <cstdlib>
#include <cstdio>
#include "tcash_eh_blake3.h"
#include "tcash_round0.cuh"
#include "eqcuda.hpp"
using S = Geometry<false>::State;
static S* device;
static unsigned stage;
static uint32_t reference[512];
static bool initialized;
static bool check_state(const void* ptr) {
    uint8_t input[140];
    tcash_eh_blake3_v1_input(input);
    tcash_eh_blake3_ctx h;
    tcash_eh_blake3_init_input(&h,input);
    return !memcmp(ptr,h.cv2,32) && !memcmp((const uint8_t*)ptr+32,h.tail,12);
}
extern "C" {
int cuInit(unsigned){return 0;}
int cuDeviceGetCount(int* n){*n=1;return 0;}
int cuDeviceGet(int* out,int n){*out=n;return n!=0;}
int cuDeviceGetAttribute(int* v,int which,int){*v=which==75?8:6;return 0;}
int cuDeviceGetName(char *p, int n,int){snprintf(p,n,"Offline test GPU");return 0;}
int cuDeviceGetUuid(void* p,int){memset(p,0x33,16);return 0;}
int cuCtxCreate_v2(void** p,unsigned,int){*p=(void*)1;return 0;}
int cuCtxDestroy_v2(void*){free(device);return 0;}
int cuModuleLoadData(void** p,const void* bytes){
    *p=(void*)1;return memcmp(bytes,"\x50\xed\x55\xba",4)!=0;
}
int cuModuleGetFunction(void** f,void*,const char* name){
    if (!strcmp(name,"blake3_check_kernel")) *f=(void*)11;
    else if (!strncmp(name,"round",5)) *f=(void*)(uintptr_t)(1+atoi(name+5));
    else return 1;
    return 0;
}
int cuMemAlloc_v2(void** p,size_t bytes) {
    if(bytes!=sizeof(S))return 1;
    *p=device=(S*)calloc(1,bytes);
    if(!device)return 1;
    FILE *src=fopen(getenv("TCASH_MOCK_INDICES"),"rb");
    if(!src || fread(reference,4,512,src)!=512)return 1;
    fclose(src);
    return 0;
}
int cuMemcpyHtoD_v2(void* p,const void* src,size_t size){memcpy(p,src,size);return 0;}
int cuMemcpyDtoH_v2(void* p,const void* src,size_t size){memcpy(p,src,size);return 0;}
int cuMemsetD8_v2(void* p,unsigned char b,size_t size) {
    if(p!=&device->edata || size!=sizeof(device->edata))return 1;
    memset(p,b,size);return 0;
}
int cuLaunchKernel(void* f,unsigned grid,unsigned,unsigned,unsigned threads,unsigned,unsigned,
                   unsigned,void*,void** args,void**){
    unsigned k=(uintptr_t)f-1;
    if(k==10){
        if(!check_state(*(void**)args[0]))return 1;
        auto list=*(uint32_t**)args[1],out=*(uint32_t**)args[2];
        for(unsigned i=0;i<4;i++){
            if(list[i]!=TCASH_EH_BLAKE3_V1_G[i])return 1;
            uint32_t words[16]{}, buckets[2], slots[2][8];
            memcpy(words,TCASH_EH_BLAKE3_V1_OUT[i],50);
            tcash_r0_entries(words,list[i],buckets,slots);
            memcpy(out+31*i,words,50);
            memcpy(out+31*i+13,buckets,8);
            memcpy(out+31*i+15,slots,64);
        }
        initialized=true;
        return 0;
    }
    const unsigned grids[]={8192,4096,2048,2048,2048,2048,2048,2048,2048,4096};
    const unsigned dims[]={128,512,640,640,640,640,512,512,512,128};
    if(!initialized || k!=stage || grid!=grids[k] || threads!=dims[k] ||
       *(S**)args[0]!=device || !check_state(device->blake_h32))return 1;
    stage=(stage+1)%10;
    if(k==9){
        device->edata.srealcont.nsols=1;
        memcpy(device->edata.srealcont.sols,reference,sizeof(reference));
    }
    return 0;
}
}

