#include "src/eq_host.h"
#include "src/eq_vectors.h"
#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <random>
#include <array>
#include <algorithm>
#include <vector>
void old_eq_compress(const uint32_t*, uint8_t*);
void old_eq_expand(const uint8_t*, uint32_t*);
bool old_eq_distinct(const uint32_t*);
bool old_eq_validate(const uint8_t*, const uint32_t*, std::string*);
int old_eq_blake3_selftest();
static std::vector<uint8_t> unhex(const std::string& s) {
  std::vector<uint8_t> out;
  for(size_t i=0;i<s.size();i+=2) out.push_back(std::stoi(s.substr(i,2),nullptr,16));
  return out;
}
struct Vec { std::vector<uint8_t> hdr; std::array<uint32_t, EQ_SOL_INDICES> idx; };
int main(){
 assert(eq_blake3_selftest()==0 && old_eq_blake3_selftest()==0);
 std::mt19937 rng(123);
 uint32_t idx[EQ_SOL_INDICES], a[EQ_SOL_INDICES], b[EQ_SOL_INDICES];
 uint8_t x[EQ_SOL_BYTES], y[EQ_SOL_BYTES];
 for(int i=0;i<1000;i++){
   for(auto& k:idx)k=rng();
   eq_compress(idx,x); old_eq_compress(idx,y); assert(!memcmp(x,y,sizeof x));
   eq_expand(x,a); old_eq_expand(x,b); assert(!memcmp(a,b,sizeof a));
   assert(old_eq_distinct(a)==eq_distinct(a));
   for(auto& k:x)k=(uint8_t)rng();
   eq_expand(x,a); old_eq_expand(x,b); assert(!memcmp(a,b,sizeof a));
   eq_compress(a,y); assert(!memcmp(x,y,sizeof x));
 }
 std::vector<Vec> vectors;
 int proofs=0, mutations=0;
 for(const auto& v:EQ_VECTORS){
   auto hdr=unhex(std::string(v.header)+v.nonce);
   for(int i=0;i<v.nsols;i++){
      auto sol=unhex(v.sols[i]);
      assert(hdr.size()==EQ_HEADER_BYTES && sol.size()==EQ_SOL_BYTES);
      eq_expand(sol.data(),idx);old_eq_expand(sol.data(),b);assert(!memcmp(idx,b,sizeof idx));
      assert(eq_validate(hdr.data(),idx) && old_eq_validate(hdr.data(),idx,nullptr));
      eq_compress(idx,x);assert(!memcmp(sol.data(),x,sizeof x));
      Vec v2; v2.hdr=hdr;std::copy(idx,idx+EQ_SOL_INDICES,v2.idx.begin());vectors.push_back(v2);
      proofs++;
      for(int m=0;m<10;m++){
        auto ix=v2.idx;ix[rng()%EQ_SOL_INDICES] ^= (1u<<(rng()%EQ_INDEX_BITS));
        std::string why1,why2;
        bool c=eq_validate(hdr.data(),ix.data(),&why1);bool d=old_eq_validate(hdr.data(),ix.data(),&why2);
        assert(c==d && why1==why2 && !c);mutations++;
      }
   }
 }
 printf("PASS: 1000 randomized compression/expansion + %d official proofs + %d corrupted proofs (same rejection reason)\n",proofs,mutations);
 using Clock=std::chrono::steady_clock;
 for(int k=0;k<3;k++){
   auto t=Clock::now();
   for(int i=0;i<2000;i++){auto& v=vectors[i%vectors.size()];assert(old_eq_validate(v.hdr.data(),v.idx.data(),nullptr));old_eq_compress(v.idx.data(),y);}
   auto orig=std::chrono::duration<double>(Clock::now()-t).count();
   t=Clock::now();
   for(int i=0;i<2000;i++){auto& v=vectors[i%vectors.size()];assert(eq_validate(v.hdr.data(),v.idx.data()));eq_compress(v.idx.data(),y);}
   auto opt=std::chrono::duration<double>(Clock::now()-t).count();
   printf("CPU check+compress %d proofs: original %.3f s; optimized %.3f s (%.1f%% less time)\n",2000,orig,opt,100*(orig-opt)/orig);
 }
}
