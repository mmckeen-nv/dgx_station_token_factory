(function(root){
 function trafficDeltas(previous,current,{fresh,now=Date.now()}={}){
  if(!fresh||!previous?.counts||!current?.counts||current.state==='unavailable'||previous.at===current.sampledAt||!Number.isFinite(Date.parse(current.sampledAt))||now-Date.parse(current.sampledAt)>15000)return [];
  return [['request','input'],['output','output'],['reasoning','reasoning']].flatMap(([kind,key])=>{const amount=current.counts[key]-previous.counts[key];return Number.isFinite(amount)&&amount>0?[{kind,amount}]:[];});
 }
 function nativeActivityKind(type){return {'message.start':'request','tool.start':'tool','tool.complete':'result','reasoning.delta':'reasoning','reasoning.available':'reasoning','thinking.delta':'reasoning','message.delta':'output'}[type]||null;}
 function trafficInbound(kind){return kind==='request'||kind==='result';}
 function createStreamCounter(){
  const seen=new Set();
  return e=>{
   const key=e.worker+':'+e.model+':'+e.id.split(':')[0]+':'+e.kind;
   if(seen.has(key))return false;
   seen.add(key);if(seen.size>10000)seen.delete(seen.values().next().value);
   return true;
  };
 }
 function limitParticles(particles,pending,limit=450){
  while(particles.length>limit){
   const removed=particles.shift();
   if(removed.requestId&&pending.get(removed.requestId)===removed)pending.delete(removed.requestId);
  }
 }
 function releaseWaitingPacket(packet,kind,now,duration=1400){
  if(!packet||!packet.waiting||trafficInbound(kind)||kind==='complete')return false;
  packet.releaseElapsed=Math.max(0,now-packet.at);packet.orbitKind=packet.kind;
  packet.waiting=false;packet.kind=kind;packet.at=now;packet.life=duration;
  delete packet.doneAt;delete packet.reconnectExpiresAt;
  return true;
 }
 // Keep the last good scene through short inventory gaps. A legacy inventory is
 // not evidence that the active swarm disappeared.
 function createFleetContinuity(graceMs=30000){
  let previous=[],source=null;const missingSince=new Map();
  return (data,now=Date.now())=>{
   if(!Array.isArray(data.agents)||data.agents.some(a=>!a||typeof a.id!=='string')||new Set(data.agents.map(a=>a.id)).size!==data.agents.length)throw Error('Invalid fleet snapshot');
   if(source==='active-autonomous'&&data.fleetSource!=='active-autonomous')throw Error('Active swarm telemetry unavailable');
   const incoming=new Map(data.agents.map(a=>[a.id,a])),next=[...data.agents];
   for(const a of previous){
    if(incoming.has(a.id)){missingSince.delete(a.id);continue;}
    if(!missingSince.has(a.id))missingSince.set(a.id,now);
    if(now-missingSince.get(a.id)<graceMs)next.push({...a,telemetryStale:true});
    else missingSince.delete(a.id);
   }
   source=data.fleetSource;previous=next;return next;
  };
 }
 function deferWaitingExpiry(pending,now,graceMs=15000){
  for(const packet of pending.values())if(packet.reconnectExpiresAt===undefined)packet.reconnectExpiresAt=now+graceMs;
 }
 if(typeof module==='object')module.exports={trafficDeltas,nativeActivityKind,trafficInbound,createFleetContinuity,deferWaitingExpiry,releaseWaitingPacket,limitParticles,createStreamCounter};else {root.createStreamCounter=createStreamCounter;root.limitParticles=limitParticles;root.releaseWaitingPacket=releaseWaitingPacket;root.createFleetContinuity=createFleetContinuity;root.deferWaitingExpiry=deferWaitingExpiry;root.trafficDeltas=trafficDeltas;root.nativeActivityKind=nativeActivityKind;root.trafficInbound=trafficInbound;}
})(typeof window==='object'?window:this);
