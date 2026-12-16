#include "gpu/blake3/tcash_blake3_batch4.h"
#include "gpu/tcash_distinct.h"
#include <algorithm>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <random>
#include <array>
static bool reference(const uint32_t* p) {
    std::array<uint32_t,512> copy;
    std::copy(p,p+512,copy.begin());
    std::sort(copy.begin(),copy.end());
    return std::adjacent_find(copy.begin(),copy.end()) == copy.end();
}
int main() {
    std::mt19937 rng(0x66cc);
    for(int trial=0;trial<1000;trial++) {
        uint8_t input[140]; for(auto& c:input)c=static_cast<uint8_t>(rng());
        tcash_eh_blake3_ctx ctx;
        tcash_eh_blake3_init_input(&ctx,input);
        uint32_t group[4]; for(auto& g:group)g=rng()&0xfffff;
        if(trial==0){group[0]=0;group[1]=0xfffff;group[2]=0;group[3]=0xfffff;}
        uint8_t out[4][64], scalar[64];
        tcash_batch::call4(&ctx,group,out);
        for(int i=0;i<4;i++){tcash_eh_blake3_call_len(&ctx,group[i],scalar,64);assert(memcmp(out[i],scalar,64)==0);}
    }
    std::array<uint32_t,512> idx;
    for(int trial=0;trial<10000;trial++) {
        for(auto& x:idx)x=rng();
        if(trial%3==0)for(auto& x:idx)x&=0x1fffff;
        if(trial%3==1)idx[trial%512]=idx[(trial+1)%512];
        assert(tcash_distinct512(idx.data())==reference(idx.data()));
    }
    for(unsigned i=0;i<idx.size();i++)idx[i]=0xffffffffu-i;
    assert(tcash_distinct512(idx.data()));
    idx.back()=idx.front(); assert(!tcash_distinct512(idx.data()));
    // Deliberately clustered hash positions and full-range sentinel.
    for(unsigned i=0;i<idx.size();i++)idx[i]=uint32_t(i)*uint32_t(0x400000u);
    assert(tcash_distinct512(idx.data())==reference(idx.data()));
    printf("PASS: 4000 scalar/SSE2 full 64-byte list calls, 10000 exact duplicate checks and edge cases\n");
}
