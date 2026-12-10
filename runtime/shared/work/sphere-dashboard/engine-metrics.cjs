'use strict';
const LATENCY_METRICS={timeToFirstToken:'time_to_first_token_seconds',interToken:'inter_token_latency_seconds',endToEnd:'e2e_request_latency_seconds',requestQueue:'request_queue_time_seconds',prefill:'request_prefill_time_seconds',decode:'request_decode_time_seconds'};
function parseCounters(text){
 const values=name=>text.split('\n').filter(l=>l.startsWith(name+'{')||l.startsWith(name+' ')).map(l=>Number(l.trim().split(/\s+/)[1])).filter(Number.isFinite);
 const sum=name=>{const v=values(name);return v.length?v.reduce((a,b)=>a+b,0):null;};
 const totalDecodeTokens=sum('vllm:generation_tokens_total'),hits=sum('vllm:prefix_cache_hits_total'),queries=sum('vllm:prefix_cache_queries_total'),kv=values('vllm:kv_cache_usage_perc');
 const timingCounters={};
 for(const [key,metric] of Object.entries(LATENCY_METRICS)){
  const name='vllm:'+metric,buckets={};
  for(const line of text.split('\n'))if(line.startsWith(name+'_bucket{')){const bound=/\ble="([^"]+)"/.exec(line)?.[1],value=Number(line.trim().split(/\s+/).at(-1));if(bound&&Number.isFinite(value))buckets[bound]=(buckets[bound]||0)+value;}
  timingCounters[key]={count:sum(name+'_count'),sum:sum(name+'_sum'),buckets};
 }
 return {timingCounters,requests:{running:sum('vllm:num_requests_running'),waiting:sum('vllm:num_requests_waiting'),preemptionsTotal:sum('vllm:num_preemptions_total')},totalDecodeTokens,cacheHitRate:queries>0&&hits!==null?Math.max(0,Math.min(1,hits/queries)):null,kvCachePressure:kv.length?kv.reduce((a,b)=>a+b,0)/kv.length:null,sampledAt:new Date().toISOString()};
}
function latencyWindow(sample,baseline,windowSeconds){
 const result={state:baseline?'measured':'warming',windowSeconds:baseline?windowSeconds:null,scope:'Model engine only; excludes harness queues, routing classification, retries and tool execution',percentiles:'Histogram bucket upper bounds, not exact per-request percentiles'};
 for(const key of Object.keys(LATENCY_METRICS)){
  const current=sample.timingCounters[key],old=baseline?.timingCounters[key];
  const count=old&&Number.isFinite(current.count)&&Number.isFinite(old.count)?current.count-old.count:null;
  const total=old&&Number.isFinite(current.sum)&&Number.isFinite(old.sum)?current.sum-old.sum:null;
  const valid=count!==null&&count>=0&&total!==null&&total>=0;
  const buckets=valid?Object.entries(current.buckets).map(([bound,value])=>[Number(bound.replace('Inf','Infinity')),value-(old.buckets[bound]||0)]).sort((a,b)=>a[0]-b[0]):[];
  const upper=q=>{if(!valid||!count)return null;const bound=buckets.find(([_,n])=>n>=count*q)?.[0];return Number.isFinite(bound)?bound:null;};
  result[key]={observations:valid?count:0,meanSeconds:valid&&count?total/count:null,p50UpperBoundSeconds:upper(.5),p95UpperBoundSeconds:upper(.95)};
 }
 return result;
}
function combine(models){
 const both=key=>models.every(m=>Number.isFinite(m[key]));
 return {models,tokensPerSecond:both('tokensPerSecond')?models.reduce((n,m)=>n+m.tokensPerSecond,0):null,totalDecodeTokens:both('totalDecodeTokens')?models.reduce((n,m)=>n+m.totalDecodeTokens,0):null,cacheHitRate:both('cacheHitRate')?models.reduce((n,m)=>n+m.cacheHitRate,0)/models.length:null,kvCachePressure:both('kvCachePressure')?models.reduce((n,m)=>n+m.kvCachePressure,0)/models.length:null,state:models.some(m=>m.state==='unavailable')?'unavailable':models.some(m=>m.state==='warming')?'warming':'measured',sampledAt:new Date().toISOString()};
}
function createSampler({fetcher=fetch,now=Date.now}={}){
 let pending,cached,at=-Infinity;const previous=new Map(),history=new Map();
 const endpoints=[['beam',process.env.SWARM_BEAM_METRICS||'http://__DGX_LOOPBACK__:8005/metrics'],['flint',process.env.SWARM_FLINT_METRICS||'http://__DGX_LOOPBACK__:8007/metrics']];
 return async function snapshot(){
  if(cached&&now()-at<2500)return cached;if(pending)return pending;
  pending=Promise.all(endpoints.map(async([model,url])=>{
   try{
    const r=await fetcher(url,{signal:AbortSignal.timeout(3000)});if(!r.ok)throw Error('Unavailable');
    const sample=parseCounters(await r.text()),stamp=now(),old=previous.get(model);
    if(sample.totalDecodeTokens===null)throw Error('Missing counter');
    const valid=old&&stamp>old.at&&stamp-old.at<=15000&&sample.totalDecodeTokens>=old.tokens;
    const tokensPerSecond=valid?(sample.totalDecodeTokens-old.tokens)*1000/(stamp-old.at):null;
    let points=history.get(model)||[];if(old&&sample.totalDecodeTokens<old.tokens)points=[];
    points=points.filter(point=>stamp-point.at<=60000);const baseline=points[0];
    const latency=latencyWindow(sample,baseline?.sample,baseline?(stamp-baseline.at)/1000:null);
    points.push({at:stamp,sample});history.set(model,points);previous.set(model,{tokens:sample.totalDecodeTokens,at:stamp});
    const {timingCounters,...publicSample}=sample;
    return {model,...publicSample,latency,tokensPerSecond,state:valid?'measured':'warming'};
   }catch{previous.delete(model);history.delete(model);return {model,state:'unavailable',tokensPerSecond:null,totalDecodeTokens:null,cacheHitRate:null,kvCachePressure:null};}
  })).then(models=>{cached=combine(models);at=now();return cached;}).finally(()=>pending=null);
  return pending;
 };
}
module.exports={snapshot:createSampler(),createSampler,parseCounters,combine,latencyWindow};
