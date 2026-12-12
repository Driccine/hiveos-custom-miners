// Experimental one-block solo gateway, not an unattended pool miner.
import { readFileSync, mkdirSync, openSync, closeSync, writeFileSync, existsSync } from 'node:fs';
import { execFile, execFileSync } from 'node:child_process';
import { promisify } from 'node:util';
import { randomBytes, createHash } from 'node:crypto';
import { resolve, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
const run=promisify(execFile), root=dirname(fileURLToPath(import.meta.url));
const args=process.argv.slice(2);
if(args.length!==2 || args[0]!=='--live' || !args[1].startsWith('blk1')) {
 console.error('Usage: node gateway.mjs --live blk1... (unique unused W-OTS+ address; stops after one candidate submission)');
 process.exit(2);
}
if(Object.keys(process.env).some(k=>k.startsWith('BLOKUN_TEST_'))) throw Error('Test overrides forbidden');
const upstream=resolve(root,'upstream');
const revision='ebb9d34768fd3dbc904f869e40f8e2c8f935ffad';
if(execFileSync('git',['-C',upstream,'rev-parse','HEAD'],{encoding:'utf8'}).trim()!==revision)throw Error('Incorrect upstream revision');
if(execFileSync('git',['-C',upstream,'status','--porcelain'],{encoding:'utf8'}).trim())throw Error('Upstream tree must be clean');
const load=p=>import(pathToFileURL(resolve(upstream,p)).href);
const {Chain,memoryChainStore}=await load('src/core/chain.js');
const {NET}=await load('src/core/params.js');
const {addressFromText}=await load('src/core/address.js');
const {base32Decode,bytesEqual}=await load('src/core/bytes.js');
const {encodeBlock,targetBytes,powHash,hashMeetsTarget}=await load('src/core/block.js');
const {NostrSync}=await load('src/transport/nostr.js');
globalThis.nobleSchnorr=new Function(readFileSync(resolve(upstream,'src/vendor/noble-schnorr.js'),'utf8')+';return nobleSchnorr;')();
if(NET.id!=='blokun-1'||NET.pow.algo!=='argon2id'||NET.pow.memoryKiB!==4096||NET.pow.time!==1||NET.pow.parallelism!==1)throw Error('Wrong network or PoW');
const wallet=args[1].toLowerCase(), addr=await addressFromText(wallet);
if(base32Decode(wallet.slice(NET.hrp.length))[0]!==1)throw Error('Only plain W-OTS+ payout addresses are supported');
const state=resolve(root,'state');mkdirSync(state,{recursive:true,mode:0o700});
const marker=resolve(state,createHash('sha256').update(wallet).digest('hex')+'.submitted');
if(existsSync(marker))throw Error('This address already has a local submission marker; do not reuse it');
const scanner=resolve(root,'src/scan.py');
const abort=new AbortController();
for(const sig of ['SIGINT','SIGTERM'])process.on(sig,()=>abort.abort());
const pause=ms=>new Promise(r=>setTimeout(r,ms));
const scan=async a=>JSON.parse((await run('python3',[scanner,...a],{signal:abort.signal,timeout:120000,maxBuffer:2**20})).stdout);
console.log(JSON.stringify(await scan(['--self-test'])));
const chain=await new Chain(memoryChainStore(),{net:NET}).init();
const sync=new NostrSync(chain);
const hex=x=>Buffer.from(x).toString('hex');
const used=()=>[...chain.allOutputs.values()].some(list=>list.some(out=>bytesEqual(out.addr,addr)));
let success=false;
sync.start();
try {
 while(!abort.signal.aborted){
  if(!sync.verifiedTip || !sync.connected || sync.blockQueue.length || sync.applyingBlocks){
   console.log(JSON.stringify({status:'sync_wait',height:chain.height,connected:sync.connected}));
   await pause(5000);continue;
  }
  if(used())throw Error('Payout address already present in chain; choose a fresh unused address');
  const tip=chain.tipHex,tpl=await chain.template(addr,'BLUN CUDA reference');
  if(tip!==chain.tipHex || !sync.verifiedTip)continue;
  let next=BigInt('0x'+randomBytes(6).toString('hex'))<<16n;
  const deadline=Date.now()+25000;
  while(!abort.signal.aborted&&tip===chain.tipHex&&sync.verifiedTip&&Date.now()<deadline){
   // next is sent as decimal to Python, never rounded by JavaScript.
   const data=await scan(['--header',hex(tpl.headerBytes),'--target',hex(targetBytes(tpl.target)),'--start',next.toString(),'--batch','32']);
   console.log(JSON.stringify({status:'scanned',height:tpl.height,gpus:data.devices.map(({gpu,hashes,hs})=>({gpu,hashes,hs}))}));
   next+=32n*BigInt(data.devices.length);
   if(tip!==chain.tipHex||!sync.verifiedTip||Date.now()>=deadline)break;
   for(const hit of data.devices.flatMap(d=>d.found)){
    const header=Uint8Array.from(Buffer.from(hit.header,'hex'));
    if(header.length!==81||hex(header.slice(0,73))!==hex(tpl.headerBytes.slice(0,73)))throw Error('Invalid candidate header');
    if(!hashMeetsTarget(await powHash(header,NET),tpl.target))throw Error('Upstream rejected candidate PoW');
    if(tip!==chain.tipHex||!sync.verifiedTip||used())break;
    // Reserve this payout address before submission; fail closed on restart.
    const fd=openSync(marker,'wx',0o600);
    try{writeFileSync(fd,JSON.stringify({height:tpl.height,header:hit.header,time:new Date().toISOString()}));}finally{closeSync(fd);}
    const block=encodeBlock({...tpl.header,nonce:header.slice(73,81)},tpl.txs);
    const result=await chain.addBlock(block);
    console.log(JSON.stringify({status:'local_validation',result}));
    if(result.status!=='aceito'||!result.tipChanged)throw Error('Candidate not accepted locally; address reserved');
    const end=Date.now()+60000;
    while(!sync.published.has(result.hex)&&Date.now()<end&&!abort.signal.aborted)await pause(500);
    success=sync.published.has(result.hex);
    console.log(JSON.stringify({status:success?'relay_ack':'relay_ack_unconfirmed',hash:result.hex,height:tpl.height,note:'Relay acknowledgement is not confirmation or payment maturity'}));
    break;
   }
   if(existsSync(marker))break;
  }
  if(existsSync(marker))break;
 }
} finally { sync.destroy(); }
process.exit(success?0:1);
