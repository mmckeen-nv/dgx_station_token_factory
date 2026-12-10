'use strict';
const fs=require('node:fs/promises');
const {estimateTokenCost,estimateDaysToROI,tokenPricing}=require('./token-cost.cjs');
function createCostPeriod(file,activeCost){
 async function read(){try{return JSON.parse(await fs.readFile(file,'utf8'));}catch(e){if(e.code==='ENOENT')return null;throw e;}}
 function hint(s){return s.engineMetrics?.cacheHitRate??s.outputRate?.cacheHitRate??null;}
 function raw(s){return {cloudCost:estimateTokenCost(s.aggregateTokens,tokenPricing,hint(s)),powerCost:s.powerCost,totalInputTokens:s.aggregateTokens?.counts?.input??null,totalDecodeTokens:s.aggregateTokens?.counts?.output??null};}
 async function reset(s){
  const c=raw(s);if(activeCost){const usage=await activeCost.since(null);c.cloudCost=estimateTokenCost(usage,tokenPricing,hint(s));c.totalInputTokens=usage.counts.input;c.totalDecodeTokens=usage.counts.output;}if(!Number.isFinite(c.cloudCost?.usd)||!Number.isFinite(c.powerCost?.usd))throw Error('Cost readings unavailable. Try again when telemetry is connected.');
  const baseline={resetAt:new Date().toISOString(),epoch:s.telemetryEpoch,powerEpoch:s.powerCost.startedAt,cloud:c.cloudCost.usd,power:c.powerCost.usd,input:c.totalInputTokens,decode:c.totalDecodeTokens};
  await fs.writeFile(file+'.tmp',JSON.stringify(baseline),{mode:0o600});await fs.rename(file+'.tmp',file);return baseline;
 }
 async function view(s){
  const baseline=await read(),c=raw(s);let startedAt=s.telemetryEpoch;
  if(baseline){
   startedAt=baseline.resetAt;
   c.totalInputTokens=Number.isFinite(baseline.input)&&Number.isFinite(c.totalInputTokens)&&baseline.epoch===s.telemetryEpoch&&c.totalInputTokens>=baseline.input?c.totalInputTokens-baseline.input:null;
   c.totalDecodeTokens=Number.isFinite(baseline.decode)&&Number.isFinite(c.totalDecodeTokens)&&baseline.epoch===s.telemetryEpoch&&c.totalDecodeTokens>=baseline.decode?c.totalDecodeTokens-baseline.decode:null;
   c.cloudCost=c.cloudCost&&baseline.epoch===s.telemetryEpoch&&c.cloudCost.usd>=baseline.cloud?{...c.cloudCost,usd:c.cloudCost.usd-baseline.cloud}:null;
   c.powerCost=c.powerCost&&baseline.powerEpoch===s.powerCost.startedAt&&c.powerCost.usd>=baseline.power?{...c.powerCost,usd:c.powerCost.usd-baseline.power,startedAt}:null;
  }
  if(activeCost){
   const usage=await activeCost.since(baseline?.resetAt||null);
   c.cloudCost=estimateTokenCost(usage,tokenPricing,hint(s));c.totalInputTokens=usage.counts.input;c.totalDecodeTokens=usage.counts.output;startedAt=usage.startedAt;
   if(c.cloudCost)c.cloudCost.source='active-swarm';
  }
  return {...c,roi:estimateDaysToROI(c.cloudCost,{startedAt,asOf:s.refreshedAt,localCost:c.powerCost?.usd}),costResetAt:baseline?.resetAt||null};
 }
 return {reset,view};
}
module.exports={createCostPeriod};
