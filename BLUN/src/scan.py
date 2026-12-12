#!/usr/bin/env python3
"""GPU Argon2id reference scanner. JSON output; never submits a block."""
import argparse, ctypes as C, hashlib, json, struct, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
SALT=b"blokun/pow/v1"
def le(*v): return struct.pack("<"+"I"*len(v),*v)
def h(data,n): return hashlib.blake2b(data,digest_size=n).digest()
def long_hash(data,n):
    data=le(n)+data
    if n<=64: return h(data,n)
    v=h(data,64); out=bytearray()
    while n-len(out)>64:
        out.extend(v[:32])
        if n-len(out)>64: v=h(v,64)
    return bytes(out)+h(v,n-len(out))
def initial(header):
    pre=h(le(1,32,4096,1,19,2,len(header))+header+le(len(SALT))+SALT+le(0,0),64)
    return b"".join(long_hash(pre+le(i,0),1024) for i in range(2))
def ref(header):
    lib=C.CDLL("libargon2.so.1")
    f=lib.argon2id_hash_raw
    f.argtypes=[C.c_uint32,C.c_uint32,C.c_uint32,C.c_void_p,C.c_size_t,C.c_void_p,C.c_size_t,C.c_void_p,C.c_size_t]
    f.restype=C.c_int
    out=C.create_string_buffer(32)
    if f(1,4096,1,header,len(header),SALT,len(SALT),out,32): raise RuntimeError("CPU reference failure")
    return out.raw
def gpu(lib,device,headers):
    start=time.monotonic()
    inp=b"".join(initial(x) for x in headers)
    out=C.create_string_buffer(len(headers)*1024)
    rc=lib.blun_fill(device,len(headers),inp,out)
    if rc: raise RuntimeError("CUDA error %d on device %d"%(rc,device))
    hashes=[long_hash(out.raw[i*1024:(i+1)*1024],32) for i in range(len(headers))]
    return hashes, len(headers)/max(time.monotonic()-start,1e-9)
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--self-test",action="store_true"); p.add_argument("--header")
    p.add_argument("--target"); p.add_argument("--start",type=int,default=0)
    p.add_argument("--batch",type=int,default=64); p.add_argument("--devices",default="")
    a=p.parse_args()
    lib=C.CDLL(str(Path(__file__).resolve().parent/"libblun.so"))
    lib.blun_fill.argtypes=[C.c_int,C.c_int,C.c_void_p,C.c_void_p]
    lib.blun_fill.restype=C.c_int
    count=lib.blun_count()
    if count<=0: raise RuntimeError("No CUDA device")
    devices=list(map(int,a.devices.split(","))) if a.devices else list(range(count))
    if not devices or len(set(devices))!=len(devices) or any(d<0 or d>=count for d in devices): p.error("invalid devices")
    if not 1<=a.batch<=256: p.error("batch 1..256")
    if a.self_test:
        headers=[bytes(range(81)),bytes(81),bytes([255])*81]
        expected=[bytes.fromhex(x) for x in [
            "54d6a278fe1f7977bb7d3e7795a5b6d6e1cd7ad40436b1af073a6fd0d581c251",
            "73f3737d77d3b6e61f3ce16dbdcfdff5075f2c5b6634cad19e67dfca29df6182",
            "bfecfa6c26dfbe06c396be40c7f3e060e83d56f2a240687c0277135991b69ada"]]
        if [ref(x) for x in headers]!=expected: raise RuntimeError("CPU reference differs from fixed vectors")
        for d in devices:
            hashes,_=gpu(lib,d,headers)
            if hashes!=expected: raise RuntimeError("GPU differs from fixed vectors on GPU %d"%d)
        print(json.dumps({"self_test":"ok","devices":devices}));return
    if not a.header or not a.target:p.error("header and target required")
    base=bytes.fromhex(a.header);target=bytes.fromhex(a.target)
    if len(base)!=81 or len(target)!=32 or not 0<=a.start or a.start+a.batch*len(devices)>2**64:p.error("invalid job")
    def work(pair):
        i,d=pair
        headers=[base[:73]+n.to_bytes(8,"big") for n in range(a.start+i*a.batch,a.start+(i+1)*a.batch)]
        hashes,rate=gpu(lib,d,headers)
        found=[]
        for header,digest in zip(headers,hashes):
            if digest<=target:
                if ref(header)!=digest:raise RuntimeError("candidate failed independent CPU verification")
                found.append({"header":header.hex(),"pow":digest.hex(),"gpu":d})
        return {"gpu":d,"hashes":len(headers),"hs":rate,"found":found}
    with ThreadPoolExecutor(max_workers=len(devices)) as ex: results=list(ex.map(work,enumerate(devices)))
    print(json.dumps({"devices":results,"next":a.start+a.batch*len(devices)}))
if __name__=="__main__":main()
