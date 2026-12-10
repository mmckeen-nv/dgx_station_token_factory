'use strict';
// Finalized one-second telemetry, presented three seconds late for stable look-ahead.
// Counters remain current; chart samples are never synthesized from activity.
window.swarmActivity=(()=>{
 const colors={request:'#6edbff',tool:'#ffcb72',output:'#58e7b0',reasoning:'#c190ff',result:'#ff8caa'},labels={request:'Requests',tool:'Tool calls',output:'Model replies',reasoning:'Reasoning streams',result:'Tool results sent'};
 const totals=Object.fromEntries(Object.keys(colors).map(k=>[k,0])),buckets=new Map(),firstStreamEventInitial=createStreamCounter();let firstStreamEvent=firstStreamEventInitial,telemetryResetAt=0,online=false,workers=[],fleetAt=0;
 const el=id=>document.getElementById(id),svg='http://www.w3.org/2000/svg';
 const paths={},width=472,windowSeconds=60,presentationDelay=3,step=width/windowSeconds;
 for(const kind of Object.keys(colors)){
  const row=document.createElement('div');row.className='activity-row';
  const label=document.createElement('span');label.textContent=labels[kind];label.title=kind==='output'?'Successful replies in the last 60 seconds. A green ball orbits the serving model on the first token, then flies to its agent. Every 64 additional generated tokens can launch another. Batched updates share a ball. Each completed reply counts once.':kind==='result'?'Requests carrying tool results from a worker to a model in the last 60 seconds. Pink shows delivery. Pale orbits show requests awaiting a reply.':kind==='tool'?'Distinct tool calls issued in completed model responses during the last 60 seconds. Counts calls, not argument fragments; does not certify execution success.':'Distinct request/model streams first observed in the last 60 seconds; fragments are grouped.';label.style.setProperty('--activity-color',colors[kind]);
  const value=document.createElement('strong');value.id='activity-'+kind;value.textContent='0';row.append(label,value);el('activity-counts').append(row);
  const path=document.createElementNS(svg,'path');path.setAttribute('stroke',colors[kind]);path.setAttribute('fill','none');path.setAttribute('stroke-width','1.6');path.setAttribute('vector-effect','non-scaling-stroke');path.setAttribute('stroke-linecap','round');path.setAttribute('stroke-linejoin','round');el('activity-lines').append(path);paths[kind]=path;
 }
 // Monotone cubic interpolation rounds peaks without inventing overshoot.
 function smoothTimeline(values){
  const h=step,delta=values.slice(1).map((y,i)=>(y-values[i])/h);
  const slopes=values.map((_,i)=>{
   if(i===0)return delta[0];
   if(i===values.length-1)return delta[delta.length-1];
   const a=delta[i-1],b=delta[i];
   return a*b<=0?0:2*a*b/(a+b);
  });
  const f=n=>n.toFixed(2);let d='M0,'+f(values[0]);
  for(let i=1;i<values.length;i++){
   const x=(i-1)*h;
   d+=' C'+f(x+h/3)+','+f(values[i-1]+slopes[i-1]*h/3)+' '+f(x+2*h/3)+','+f(values[i]-slopes[i]*h/3)+' '+f(i*h)+','+f(values[i]);
  }
  return d;
 }
 function renderPanels(now){
  for(const key of buckets.keys())if(key<now-90)buckets.delete(key);
  const samples=Array.from({length:60},(_,i)=>buckets.get(now-59+i)||{}),peak=Math.max(1,...samples.flatMap(b=>Object.values(b))),sum=samples.reduce((sum,b)=>sum+Object.values(b).reduce((a,n)=>a+n,0),0);
  for(const kind of Object.keys(colors)){
   el('activity-'+kind).textContent=samples.reduce((sum,b)=>sum+(b[kind]||0),0).toLocaleString();
  }
  el('activity-peak').textContent=peak+' / sec';el('activity-total').textContent=sum.toLocaleString();el('activity-feed').textContent=online?'Live stream':'Reconnecting';el('activity-feed').classList.toggle('online',online);
  el('activity-status').replaceChildren();
  const fresh=Date.now()-fleetAt<12000,vmWorkers=workers.filter(w=>w.viewKind==='vm-desktop');
  const summary=document.createElement('div');summary.className='activity-fleet-total';summary.textContent=fresh?workers.filter(w=>w.executionHost==='wsl').length+' WSL workers · '+workers.filter(w=>w.executionHost==='hyperv').length+' Windows VM':'Fleet status unavailable';summary.title='System Status counts isolated local workers by their actual agent harness. Running agents are not necessarily making inference requests.';el('activity-status').append(summary);
  for(const [prefix,label,vm] of [['hermes','Hermes',false],['openclaw','OpenClaw',false],['opencode','OpenCode',false]]){
   const group=workers.filter(w=>w.runtime===prefix),reported=group.filter(w=>!w.telemetryStale&&w.status!=='delayed'),active=reported.filter(w=>w.active_requests>0).length,running=reported.filter(w=>w.status==='working').length;
   const pending=reported.filter(w=>w.requests>0&&!w.active_requests).length,checking=reported.filter(w=>w.status==='checking').length,between=reported.some(w=>w.status==='thinking');
   const row=document.createElement('div');row.className='activity-runtime';row.dataset.group=prefix;
   const name=document.createElement('span');name.textContent=vm&&group.length&&group.every(w=>w.viewKind==='native-runtime')?label.replace(' VMs',' workloads'):label;
   const status=document.createElement('span');status.className=fresh&&(vm?running:active)?'active':'';
   status.textContent=!fresh?'Unavailable':!group.length?'Offline':vm?(reported.length<group.length?reported.length+'/'+group.length+' reporting':running+'/'+group.length+' running')+(active?' · '+active+' inferring':''):active?active+'/'+group.length+' inferring':group.length+' workers · '+(!reported.length?'Status delayed':reported.some(w=>w.status==='resource-hold'||w.status==='lease-wait')?'On hold':pending?pending+' awaiting inference':checking?checking+' checking':running?running+' working':between?'Between turns':'Idle');
   row.title=vm?'Running counts agents with current VM heartbeats. Inferring uses live request status when available; running alone does not imply inference.':'Current sandbox workers: inferring, awaiting inference, working with tools, checking results, or between turns.';
   row.append(name,status);el('activity-status').append(row);
  }
 }
 // Keep one full sample before the left edge and two after the right edge.
 // Every tangent visible in the viewport therefore uses finalized neighbors.
 // Shared world-time geometry is unchanged when the integer anchor advances.
 let chartAnchor=0,targetPeak=1,scalePeak=1,lastFrame=null;
 function rebuildChart(second){
  chartAnchor=second-presentationDelay;
  const timeline=Array.from({length:windowSeconds+4},(_,i)=>buckets.get(chartAnchor-windowSeconds-1+i)||{});
  targetPeak=Math.max(1,...timeline.flatMap(b=>Object.values(b)));
  for(const kind of Object.keys(colors))paths[kind].setAttribute('d',smoothTimeline(timeline.map(b=>-(b[kind]||0))));
 }
 const chart=el('activity-lines').ownerSVGElement;
 if(chart)chart.setAttribute('aria-label','Observed calls and streams over a sixty-second window ending three seconds ago; counters are current.');
 let renderedSecond=Math.floor(Date.now()/1000);renderPanels(renderedSecond);rebuildChart(renderedSecond);scalePeak=targetPeak;
 function animateTimeline(frameTime){
  const now=Date.now()/1000,second=Math.floor(now);
  if(second!==renderedSecond){renderedSecond=second;renderPanels(second);rebuildChart(second);}
  const dt=lastFrame===null?0:Math.max(0,Math.min(.1,(frameTime-lastFrame)/1000));lastFrame=frameTime;
  // Look-ahead gives the vertical range time to settle before a new peak enters.
  const tau=targetPeak > scalePeak ? .65 : 1.8;
  scalePeak=Math.exp(Math.log(scalePeak)+(Math.log(targetPeak)-Math.log(scalePeak))*(-Math.expm1(-dt/tau)));
  const fraction=now-presentationDelay-chartAnchor,offset=-(1+fraction)*step;
  el('activity-lines').setAttribute('transform','translate('+offset.toFixed(6)+' 74) scale(1 '+(64/Math.max(1,scalePeak)).toFixed(6)+')');
  requestAnimationFrame(animateTimeline);
 }
 addEventListener('telemetry-reset',({detail})=>{if(!detail?.at||detail.at<=telemetryResetAt)return;telemetryResetAt=detail.at;buckets.clear();firstStreamEvent=createStreamCounter();for(const kind of Object.keys(totals))totals[kind]=0;const now=Math.floor(Date.now()/1000);renderedSecond=now;renderPanels(now);rebuildChart(now);scalePeak=targetPeak=1;});
 requestAnimationFrame(animateTimeline);
 return {connection(value){online=value;},fleet(value){workers=value;fleetAt=Date.now();},event(e){if(e.at<telemetryResetAt||e.kind==='tool')return;const kind=e.kind==='tool_call'?'tool':e.kind;if(!(kind in totals)||(e.kind!=='tool_call'&&!firstStreamEvent(e)))return;const second=Math.floor(Date.now()/1000),bucket=buckets.get(second)||{};bucket[kind]=(bucket[kind]||0)+1;buckets.set(second,bucket);}};
})();
