import {DAY,EPOCH,END,MU,state,lambert} from './spaceflight-planner.js';

const bodies={mercury:[2439.7,22032],venus:[6051.8,324859],earth:[6378.1,398600.4],mars:[3396.2,42828.4],jupiter:[71492,126686534],saturn:[60268,37931207],uranus:[25559,5793951],neptune:[24764,6835099]};
const plus=(a,b)=>a.map((x,i)=>x+b[i]), minus=(a,b)=>a.map((x,i)=>x-b[i]), mul=(a,k)=>a.map(x=>x*k);
const norm=a=>Math.hypot(...a), dot=(a,b)=>a.reduce((n,x,i)=>n+x*b[i],0);
const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
const unit=a=>mul(a,1/norm(a));
const date=t=>new Date(EPOCH+t*1000).toISOString().slice(0,10);
function seconds(value){
 const ms=Date.parse(value+'T00:00:00Z');
 if(!/^\d{4}-\d{2}-\d{2}$/.test(value)||!Number.isFinite(ms)||new Date(ms).toISOString().slice(0,10)!==value||ms<EPOCH||ms>END)throw Error('Mission dates must be within the saved ephemeris.');
 return (ms-EPOCH)/1000;
}
function integrate(leg){
 const count=240, step=(leg.end-leg.start)/count, n=Math.max(8,Math.ceil(step/5400)), h=step/n;
 const accel=p=>mul(p,-MU/norm(p)**3);
 let p=leg.from.pos, v=leg.velocity.start;
 const rows=[[leg.start,...p,...v]];
 for(let i=1;i<=count;i++){
  for(let j=0;j<n;j++){
   const a=accel(p), v2=plus(v,mul(a,h/2)), b=accel(plus(p,mul(v,h/2)));
   const v3=plus(v,mul(b,h/2)), c=accel(plus(p,mul(v2,h/2)));
   const v4=plus(v,mul(c,h)), d=accel(plus(p,mul(v3,h)));
   p=plus(p,mul(plus(plus(v,mul(plus(v2,v3),2)),v4),h/6));
   v=plus(v,mul(plus(plus(a,mul(plus(b,c),2)),d),h/6));
   if(norm(p)<695700)throw Error('A transfer leg intersects the Sun.');
  }
  rows.push([leg.start+i*step,...p,...v]);
 }
 const residual=norm(minus(p,leg.to.pos));
 if(!Number.isFinite(residual)||residual>500)throw Error('The simulated leg did not converge. Try another launch window.');
 return {rows,residual};
}
export function simulate(spec,objects){
 if(spec.mode==='unsupported')throw Error(typeof spec.reason==='string'?spec.reason.slice(0,240):'Hermes supports one gravity assist or circular orbit insertion.');
 if(!['orbit','assist'].includes(spec.mode)||![spec.origin,spec.target].every(p=>Object.hasOwn(bodies,p))||spec.origin===spec.target)throw Error('Hermes returned an unsupported route.');
 const vectors=new Map(objects.map(o=>[o.id,o.vectors]));
 const helio=(id,t)=>{
  const p=state(vectors.get(id),t),s=state(vectors.get('sun'),t);
  return {pos:minus(p.pos,s.pos),vel:minus(p.vel,s.vel)};
 };
 const start=seconds(spec.launch);
 const max=(END-EPOCH)/1000;
 const duration=spec.durationDays==null?null:Number(spec.durationDays)*DAY;
 if(duration!==null&&(!Number.isFinite(duration)||duration<30*DAY))throw Error('Use a flight duration of at least 30 days.');
 const fixedEnd=spec.arrival?seconds(spec.arrival):duration!==null?start+duration:null;
 if(fixedEnd!==null&&(fixedEnd-start<30*DAY||fixedEnd>max))throw Error('Arrival must be at least 30 days after launch and within the saved ephemeris.');
 const from=helio(spec.origin,start);
 const makeLeg=(a,b,p,q)=>({start:a,end:b,from:p,to:q,velocity:lambert(p.pos,q.pos,b-a)});
 let legs, event, note, orbit, insertionBurn;
 if(spec.mode==='orbit'){
  const end=fixedEnd??start*1+({mercury:110,venus:150,earth:240,mars:260,jupiter:900,saturn:1600,uranus:2800,neptune:3900}[spec.target])*DAY;
  const altitude=Number(spec.altitudeKm??500),[radius,gm]=bodies[spec.target],r=radius+altitude;
  if(!Number.isFinite(altitude)||altitude<100||altitude>100000||end+DAY>max)throw Error('Use an orbit altitude of 100–100,000 km and leave one day of ephemeris after arrival.');
  const planet=helio(spec.target,end);
  const seed=makeLeg(start,end,from,planet);
  const incoming=unit(minus(seed.velocity.end,planet.vel));
  const axis=Math.abs(incoming[2])>.9?[0,1,0]:[0,0,1];
  const radial=unit(cross(incoming,axis));
  const peri={pos:plus(planet.pos,mul(radial,r)),vel:planet.vel};
  const leg=makeLeg(start,end,from,peri);
  const vinf=minus(leg.velocity.end,planet.vel), transverse=minus(vinf,mul(radial,dot(vinf,radial)));
  const tangent=unit(transverse),vc=Math.sqrt(gm/r),omega=vc/r;
  const burn=Math.abs(Math.sqrt(norm(vinf)**2+2*gm/r)-vc);
  insertionBurn={time_s:end,delta_v_km_s:burn,vector_km_s:mul(tangent,-burn)};
  const period=2*Math.PI/omega, playback=Math.min(period,DAY);
  orbit=Array.from({length:241},(_,i)=>{
   const dt=playback*i/240,t=end+dt,p=helio(spec.target,t),a=omega*dt;
   return [t,...plus(p.pos,mul(plus(mul(radial,Math.cos(a)),mul(tangent,Math.sin(a))),r)),
    ...plus(p.vel,mul(plus(mul(radial,-Math.sin(a)),mul(tangent,Math.cos(a))),vc))];
  });
  legs=[leg];event=end;
  note=altitude.toLocaleString()+' km circular orbit · estimated insertion Δv '+burn.toFixed(2)+' km/s · period '+(period/3600).toFixed(2)+' h. Patched-conic estimate. Fuel and engine capability are unspecified.';
 }else{
  if(!Object.hasOwn(bodies,spec.assist)||[spec.origin,spec.target].includes(spec.assist))throw Error('Choose a distinct planet for the gravity assist.');
  const [radius,gm]=bodies[spec.assist];
  const first=spec.assistDate?seconds(spec.assistDate):null;
  const grid=Array.from({length:28},(_,i)=>Math.round(50*1.16**i)*DAY);
  let best;
  for(const offset of first===null?grid:[first-start]){
   const t=start+offset;
   if(offset<25*DAY||t>=max)continue;
   const planet=helio(spec.assist,t);
   let a;try{a=makeLeg(start,t,from,planet);}catch{continue;}
   const vin=minus(a.velocity.end,planet.vel);
   for(const dt of fixedEnd===null?grid:[fixedEnd-t]){
    const end=t+dt;
    if(dt<25*DAY||end>max)continue;
    let b;try{b=makeLeg(t,end,planet,helio(spec.target,end));}catch{continue;}
    const vout=minus(b.velocity.start,planet.vel),v1=norm(vin),v2=norm(vout);
    const turn=Math.acos(Math.max(-1,Math.min(1,dot(vin,vout)/v1/v2)));
    const peri=gm/((v1+v2)**2/4)*(1/Math.sin(turn/2)-1), mismatch=Math.abs(v1-v2);
    const score=mismatch+.001*norm(minus(a.velocity.start,from.vel));
    if(Number.isFinite(peri)&&peri>radius+300&&peri<radius*100&&(!best||score<best.score))best={a,b,peri,turn,mismatch,score,t};
   }
  }
  if(!best||best.mismatch>.25)throw Error('No unpowered assist met the clearance and 0.25 km/s speed-match limits. Try another date or leave the encounter and arrival dates open.');
  legs=[best.a,best.b];event=best.t;
  note='Assist at '+spec.assist+' on '+date(event)+' · estimated clearance '+Math.round(best.peri-radius).toLocaleString()+' km · turn '+(best.turn*180/Math.PI).toFixed(1)+'° · speed mismatch '+best.mismatch.toFixed(3)+' km/s. Patched-conic approximation. The viewer joins the legs at the planet center.';
 }
 const solved=legs.map(integrate), segments=solved.map(x=>x.rows);
 if(orbit)segments.push(orbit);
 return {mode:spec.mode,origin:spec.origin,target:spec.target,focus:spec.mode==='assist'?spec.assist:spec.target,
  start,end:segments.at(-1).at(-1)[0],event,segments,note,insertionBurn,residual:Math.max(...solved.map(x=>x.residual)),
  departureSpeed:norm(minus(legs[0].velocity.start,from.vel)), arrivalSpeed:norm(minus(legs.at(-1).velocity.end,legs.at(-1).to.vel))};
}
