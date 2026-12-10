'use strict'
function metricTotal(metrics,metric) {
 const lines=String(metrics).split('\n').filter(line=>line.startsWith(metric+' ')||line.startsWith(metric+'{'))
 const values=lines.map(line=>Number((line.includes('}')?line.slice(line.lastIndexOf('}')+1):line.slice(metric.length)).trim().split(/\s+/)[0]))
 return !values.length||values.some(v=>!Number.isFinite(v)||v<0)?null:values.reduce((a,b)=>a+b,0)
}
function kvCachePressure(metrics) {
 const values=String(metrics).split('\n').filter(line=>/^vllm:kv_cache_usage_perc(?:\{|\s)/.test(line)).map(line=>Number(line.replace(/^vllm:kv_cache_usage_perc(?:\{[^}]*\})?\s+/, '').trim().split(/\s+/)[0]))
 return !values.length||values.some(v=>!Number.isFinite(v)||v<0||v>1)?null:Math.max(...values)
}
function generationTokens(metrics,mode='vllm') {
 if(mode==='api'&&!(metricTotal(metrics,'swarm_api_usage_requests_total')>0))return null
 return metricTotal(metrics,mode==='api'?'swarm_api_completion_tokens_total':'vllm:generation_tokens_total')
}
function counterSeries(metrics) {
 const result={}
 for(const line of String(metrics).split('\n')) {
  const match=line.match(/^(vllm:(?:generation_tokens_total|prompt_tokens_total|prompt_tokens_by_source_total))(\{[^}]*\})?\s+(\S+)/)
  if(match){const value=Number(match[3]);if(Number.isFinite(value))result[match[1]+(match[2]||'')]=value}
 }
 return result
}
function seriesChanged(previous,current) {
 if(!previous||!current)return false
 const keys=Object.keys(current)
 return keys.length!==Object.keys(previous).length||keys.some(k=>previous[k]==null||current[k]<previous[k])
}
class OutputRate {
 constructor({url='http://__DGX_LOOPBACK__:8000/metrics',mode='vllm',fetcher=fetch,now=Date.now}={}) {
  Object.assign(this,{url,mode,fetcher,now,previous:null,history:[],samples:[]})
 }
 configure({url,mode}) {if(url!==this.url||mode!==this.mode){this.url=url;this.mode=mode;this.previous=null;this.history=[];this.samples=[];this.lastResult=null}}
 reset(epoch) {if(epoch&&epoch!==this.epoch){this.epoch=epoch;this.previous=null;this.history=[];this.samples=[];this.lastResult=null}}
 sample(){return this.pending ||= this.sampleOnce().finally(()=>{this.pending=null})}
 async sampleOnce() {
  if(this.lastResult&&this.now()-Date.parse(this.lastResult.sampledAt)>=0&&this.now()-Date.parse(this.lastResult.sampledAt)<250)return this.lastResult
  let count=null,engine=null,promptCount=null,prefillCount=null,series=null,coverage=null,cacheHitRate=null,kvCachePressureValue=null,gpus=[];try{gpus=JSON.parse(await require('node:fs/promises').readFile(require('node:path').join(require('node:os').homedir(),'.local/state/swarm-ide/gpu-load.json'),'utf8')).map(g=>({...g,utilization:this.now()-g.sampledAt<10000?g.utilization:null}))}catch{}
  try {const response=await this.fetcher(this.url,{signal:AbortSignal.timeout(5000)});if(response.ok){const metrics=await response.text();count=generationTokens(metrics,this.mode);kvCachePressureValue=this.mode==='vllm'?kvCachePressure(metrics):null;series=this.mode==='vllm'?counterSeries(metrics):null;const hits=metricTotal(metrics,"vllm:prefix_cache_hits_total"),queries=metricTotal(metrics,"vllm:prefix_cache_queries_total");if(hits!==null&&queries>0&&hits<=queries)cacheHitRate=hits/queries;const expected=metricTotal(metrics,'swarm_metrics_replicas_expected'),ready=metricTotal(metrics,'swarm_metrics_replica_up');if(expected!==null)coverage={available:ready||0,expected};if(this.mode==='vllm'){promptCount=metricTotal(metrics,'vllm:prompt_tokens_total');prefillCount=metricTotal(metrics.split('\n').filter(l=>l.includes('source="local_compute"')).join('\n'),'vllm:prompt_tokens_by_source_total')};if(this.mode==='vllm')engine={running:metricTotal(metrics,'vllm:num_requests_running'),waiting:metricTotal(metrics,'vllm:num_requests_waiting')}}}catch{}
  const at=this.now(),previous=this.previous
  if(count===null && this.lastResult?.tokensPerSecond!=null && previous && at-previous.at<=15000) {
   return this.lastResult={...this.lastResult,gpus,state:'stale',sampledAt:new Date(at).toISOString(),lastMeasuredAt:new Date(previous.at).toISOString()}
  }
  let rate=null,promptTokensPerSecond=null,prefillTokensPerSecond=null
  if(count!==null&&previous&&at>previous.at&&at-previous.at<=15000&&count>=previous.count&&!seriesChanged(previous.series,series)) {
   if(this.mode==='api'||this.mode==='vllm') {
    this.samples=this.samples.filter(point=>at-point.at<=(this.mode==='api'?60000:10000))
    const base=this.samples[0]||previous
    const decodeBase=this.mode==='vllm'?previous:base
    rate=(count-decodeBase.count)/((at-decodeBase.at)/1000);const seconds=(at-base.at)/1000;if(promptCount!==null&&base.promptCount!=null&&promptCount>=base.promptCount)promptTokensPerSecond=(promptCount-base.promptCount)/seconds;if(prefillCount!==null&&base.prefillCount!=null&&prefillCount>=base.prefillCount)prefillTokensPerSecond=(prefillCount-base.prefillCount)/seconds
   }else rate=(count-previous.count)/((at-previous.at)/1000)
  }else this.samples=[]
  this.previous=count===null?null:{at,count,promptCount,prefillCount,series}
  if(count!==null)this.samples.push({at,count,promptCount,prefillCount})
  this.history.push({at,rate});this.history=this.history.filter(point=>at-point.at<=300000).slice(-1200)
  return this.lastResult={state:count===null?'unavailable':rate===null?'warming':'measured',tokensPerSecond:rate,gpus,coverage,cacheHitRate,kvCachePressure:kvCachePressureValue,promptTokensPerSecond,prefillTokensPerSecond,engine,sampledAt:new Date(at).toISOString(),history:this.history,
   sampleIntervalMs:rate===null?null:at-(this.mode==='vllm'?previous.at:(this.samples[0]?.at??previous.at)),
   source:this.mode==='api'?'API recorded usage · rolling 60 seconds':'vLLM · live sample',
   mode:this.mode,description:this.mode==='api'?'Completion tokens reported by the API through this proxy; updates when usage arrives, not a live generation-speed measurement.':'Live vLLM generation rate across all inference requests, calculated from the latest two successful counter samples using actual elapsed time. Dashboard samples every 250 ms while visible; no 10-second smoothing.'}
 }
}
function outputShare(agent,agents) {
 if(agent.tokens.cumulative.state==='unavailable')return null
 const total=agents.reduce((sum,a)=>sum+(a.tokens.cumulative.state==='unavailable'?0:a.tokens.cumulative.counts.output),0)
 return total>0?agent.tokens.cumulative.counts.output/total:0
}
module.exports={OutputRate,generationTokens,outputShare,metricTotal,kvCachePressure}
