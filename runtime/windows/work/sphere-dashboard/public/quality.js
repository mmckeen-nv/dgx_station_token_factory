(()=>{'use strict';
 const el=id=>document.getElementById(id),number=n=>Number.isFinite(n)?Math.round(n).toLocaleString():'—',percent=n=>Number.isFinite(n)?n.toFixed(1)+'%':'—';
 const card=document.querySelector('.quality-card');let routesGood=0,qualityGood=0,resetAt=0,resetBusy=false;
 const resetButton=el('reset-telemetry'),resetStatus=el('telemetry-reset-status');
 function acceptReset(value){if(!value?.at||value.at<=resetAt)return;resetAt=value.at;for(const id of ['routing-beam-count','routing-flint-count','quality-escalations'])el(id).textContent='0';dispatchEvent(new CustomEvent('telemetry-reset',{detail:value}));}
 resetButton.onclick=async()=>{if(resetBusy)return;resetBusy=true;resetButton.disabled=true;resetStatus.textContent='Resetting…';try{const r=await fetch('/api/telemetry/reset',{method:'POST',headers:{'X-Swarm-Action':'reset-telemetry'},signal:AbortSignal.timeout(15000)}),d=await r.json();if(!r.ok)throw Error(d.error||'Reset failed');acceptReset(d.telemetryReset);resetStatus.textContent='Telemetry reset';}catch(e){resetStatus.textContent=e.message;}finally{resetBusy=false;resetButton.disabled=false;}};
 fetch('/api/telemetry',{signal:AbortSignal.timeout(7000)}).then(r=>{if(!r.ok)throw Error();return r.json();}).then(d=>{acceptReset(d.telemetryReset);resetButton.disabled=d.can_manage!==true;}).catch(()=>{resetStatus.textContent='Reset unavailable';});
 function freshness(){const stale=Date.now()-routesGood>15000||Date.now()-qualityGood>30000;card.classList.toggle('stale',stale);el('quality-freshness').textContent=stale?(routesGood||qualityGood?'Stale · retrying':'Connecting'):'Live';}
 addEventListener('switchyard-observed-batch',({detail:data})=>{
  if((data.telemetryReset?.at||0)<resetAt)return;acceptReset(data.telemetryReset);
  if(!data.streamReady||!data.stats?.routesByModel){routesGood=0;freshness();return;}
  for(const model of ['beam','flint']){
   const node=el('routing-'+model+'-count');node.textContent=number(data.stats.routesByModel[model]);
   node.parentElement.title=data.coverage+'. Routed attempts to '+(window.ModelCatalog?.[model]?.name||model)+'; excludes classifier decisions and token chunks. A retry or escalation can produce another routed attempt.';
  }
  routesGood=data.updatedAt;freshness();
 });
 async function poll(){try{
  const r=await fetch('/api/quality',{signal:AbortSignal.timeout(7000)});if(!r.ok)throw Error();const data=await r.json();
  if((data.telemetryReset?.at||0)<resetAt)return;acceptReset(data.telemetryReset);
  if(!Number.isFinite(Date.parse(data.updatedAt)))throw Error();
  el('quality-escalations').textContent=number(data.escalations);
  const overflow=el('quality-overflow-percentage');overflow.textContent=percent(data.overflow?.percentage);
  overflow.parentElement.title=`Last 5 minutes: ${number(data.overflow?.numerator)} cloud overload/unavailability deliveries ÷ ${number(data.overflow?.denominator)} successful completed routed requests. Failed attempts are excluded.`;
  qualityGood=Date.parse(data.updatedAt);
 }catch{qualityGood=0;}finally{freshness();setTimeout(poll,10000);}}
 setInterval(freshness,5000);poll();
})();
