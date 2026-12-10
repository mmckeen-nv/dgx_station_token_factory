'use strict';
// Standard API arithmetic mean: GPT-6 Astra + Claude Fable 5.1, verified 2026-10-27.
const tokenPricing=Object.freeze({currency:'USD',unit:1000000,inputRate:10,cachedInputRate:.625,cacheWriteRate:12.5,outputRate:50,label:'GPT-6 Astra / Claude Fable 5.1 average'});
function estimateTokenCost(usage,pricing,cacheHint=null){
 if(!usage||usage.state==='unavailable'||!usage.counts)return null;
 const {input,output}=usage.counts;if(![input,output].every(n=>Number.isFinite(n)&&n>=0))return null;
 const known=usage.counts.cacheKnownInput||0,reported=usage.counts.cachedInput||0,unknown=Math.max(0,input-known);
 if(unknown>0&&(!Number.isFinite(cacheHint)||cacheHint<0||cacheHint>1))return null;
 const cached=Math.min(input,reported+unknown*(cacheHint||0)),uncached=input-cached;
 // Conservative scenario: cache misses incur a standard short-lived cache write.
 const inputUsd=(uncached*pricing.cacheWriteRate+cached*pricing.cachedInputRate)/pricing.unit,outputUsd=output*pricing.outputRate/pricing.unit;
 const usd=inputUsd+outputUsd;
 return {usd,inputUsd,outputUsd,inputRate:pricing.inputRate,cachedInputRate:pricing.cachedInputRate,cacheWriteRate:pricing.cacheWriteRate,outputRate:pricing.outputRate,cachedTokens:cached,uncachedTokens:uncached,cacheFraction:input?cached/input:0,cacheEstimated:unknown>0,cacheWriteEstimated:true,partial:true};
}
function estimateDaysToROI(cloud,{startedAt,asOf,systemPrice=280000,localCost}={}){
 const start=Date.parse(startedAt),end=Date.parse(asOf),usd=cloud?.usd;
 if(!Number.isFinite(start)||!Number.isFinite(end)||end<=start||!Number.isFinite(usd)||!Number.isFinite(localCost)||localCost<0||systemPrice<=0)return null;
 const elapsedDays=(end-start)/86400000,netSavings=usd-localCost;if(netSavings<=0)return null;
 return {days:systemPrice/(netSavings/elapsedDays),dailyNetSavings:netSavings/elapsedDays,dailyCloudCost:usd/elapsedDays,systemPrice,elapsedDays,shortSample:elapsedDays<1,partial:true};
}
module.exports={tokenPricing,estimateTokenCost,estimateDaysToROI};
