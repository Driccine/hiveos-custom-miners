// Experimental Argon2id v1.3, m=4096, t=1, p=1. One CUDA thread per candidate.
// Host constructs first two blocks and finalizes BLAKE2b-long.
#include <cuda_runtime.h>
#include <stdint.h>
using U = uint64_t;
__device__ U rot(U x,int n){return (x>>n)|(x<<(64-n));}
__device__ U add(U a,U b){return a+b+2ULL*(uint32_t)a*(uint32_t)b;}
__device__ void g(U &a,U &b,U &c,U &d){
 a=add(a,b); d=rot(d^a,32); c=add(c,d); b=rot(b^c,24);
 a=add(a,b); d=rot(d^a,16); c=add(c,d); b=rot(b^c,63);
}
__device__ void round16(U *x,int *i){
 g(x[i[0]],x[i[4]],x[i[8]],x[i[12]]);
 g(x[i[1]],x[i[5]],x[i[9]],x[i[13]]);
 g(x[i[2]],x[i[6]],x[i[10]],x[i[14]]);
 g(x[i[3]],x[i[7]],x[i[11]],x[i[15]]);
 g(x[i[0]],x[i[5]],x[i[10]],x[i[15]]);
 g(x[i[1]],x[i[6]],x[i[11]],x[i[12]]);
 g(x[i[2]],x[i[7]],x[i[8]],x[i[13]]);
 g(x[i[3]],x[i[4]],x[i[9]],x[i[14]]);
}
__device__ void fill(const U *a,const U *b,U *out){
 U z[128],r[128]; int i[16];
 for(int j=0;j<128;j++) z[j]=r[j]=a[j]^b[j];
 for(int k=0;k<8;k++){for(int j=0;j<16;j++)i[j]=16*k+j;round16(z,i);}
 for(int k=0;k<8;k++){for(int j=0;j<16;j++)i[j]=16*(j/2)+2*k+j%2;round16(z,i);}
 for(int j=0;j<128;j++)out[j]=z[j]^r[j];
}
__global__ void kernel(U *mem,const U *initial,U *last,int n){
 int tid=blockIdx.x*blockDim.x+threadIdx.x;
 if(tid>=n)return;
 U *m=mem+(size_t)tid*4096*128;
 for(int j=0;j<256;j++)m[j]=initial[(size_t)tid*256+j];
 U zero[128]={},input[128]={},address[128];
 input[2]=0;input[3]=4096;input[4]=1;input[5]=2;
 for(int s=0;s<4;s++){
  int start=s==0?2:0;
  input[1]=0;input[2]=s;input[6]=0;
  for(int j=start;j<1024;j++){
   int pos=s*1024+j; U pseudo;
   if(s<2){
    if(j==start || j%128==0){input[6]++;fill(zero,input,address);fill(zero,address,address);}
    pseudo=address[j%128];
   } else pseudo=m[(size_t)(pos-1)*128];
   U x=(uint32_t)pseudo; x=(x*x)>>32;
   U area=pos-1; U ref=area-1-((area*x)>>32);
   fill(m+(size_t)(pos-1)*128,m+(size_t)ref*128,m+(size_t)pos*128);
  }
 }
 for(int j=0;j<128;j++)last[(size_t)tid*128+j]=m[(size_t)4095*128+j];
}
extern "C" int blun_count(){int n=0;return cudaGetDeviceCount(&n)==cudaSuccess?n:-1;}
extern "C" int blun_fill(int device,int n,const void *initial,void *last){
 U *m=nullptr,*a=nullptr,*b=nullptr;cudaError_t e;
 if(n<1||n>256)return -1;
 if((e=cudaSetDevice(device))!=cudaSuccess)return (int)e;
 if((e=cudaDeviceSetLimit(cudaLimitStackSize,32768))!=cudaSuccess)return (int)e;
 if((e=cudaMalloc(&m,(size_t)n*4096*1024))!=cudaSuccess)goto end;
 if((e=cudaMalloc(&a,(size_t)n*2048))!=cudaSuccess)goto end;
 if((e=cudaMalloc(&b,(size_t)n*1024))!=cudaSuccess)goto end;
 if((e=cudaMemcpy(a,initial,(size_t)n*2048,cudaMemcpyHostToDevice))!=cudaSuccess)goto end;
 kernel<<<(n+31)/32,32>>>(m,a,b,n);
 if((e=cudaGetLastError())!=cudaSuccess)goto end;
 if((e=cudaDeviceSynchronize())!=cudaSuccess)goto end;
 e=cudaMemcpy(last,b,(size_t)n*1024,cudaMemcpyDeviceToHost);
 end: cudaFree(b);cudaFree(a);cudaFree(m);return (int)e;
}
