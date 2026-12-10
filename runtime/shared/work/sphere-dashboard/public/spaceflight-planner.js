export const DAY=86400, AU=149597870.7, MU=132712440041.2794;
export const EPOCH=Date.UTC(2026,10,3), END=Date.UTC(2041,10,3);
const planets=['mercury','venus','earth','mars','jupiter','saturn','uranus','neptune'];
const days={mercury:110,venus:150,earth:240,mars:260,jupiter:900,saturn:1600,uranus:2800,neptune:3900};
export function parsePrompt(prompt){
 const s=prompt.trim().toLowerCase();
 if(!s||s.length>500)throw Error('Describe your mission in 1–500 characters.');
 if(/\b(?:orbit(?:er|al|ing)?|land(?:er|ing)?|capture|return|round.trip|rendezvous|gravity assist|slingshot|proxima|interstellar)\b/.test(s))throw Error('Manual mode currently plans direct planet flybys. Ask for a flyby without landing, orbit insertion, or intermediate stops.');
 const mentions=[...s.matchAll(new RegExp('\\b('+planets.join('|')+')\\b','g'))].map(m=>m[1]);
 if(mentions.length<1||mentions.length>2)throw Error('Name one destination planet and, optionally, one departure planet.');
 const explicitOrigin=s.match(new RegExp('\\bfrom\\s+('+planets.join('|')+')\\b'))?.[1];
 const explicitTarget=s.match(new RegExp('\\b(?:to|past|of|by)\\s+('+planets.join('|')+')\\b'))?.[1];
 if(/\b(?:moon|titan|europa|io|ganymede|ceres|pluto|asteroid|comet|via)\b/.test(s))throw Error('Choose a planet as the destination and omit intermediate stops.');
 if(mentions.length===1&&explicitOrigin&&!explicitTarget)throw Error('Name the planet you want to fly past.');
 const origin=explicitOrigin||(mentions.length===1?'earth':mentions.find(p=>p!==explicitTarget)||mentions[0]);
 const target=explicitTarget||mentions.find(p=>p!==origin)||mentions.at(-1);
 if(origin===target)throw Error('Departure and destination must be different planets.');
 const dates=[...s.matchAll(/\b\d{4}-\d{2}-\d{2}\b/g)].map(x=>x[0]);
 const time=[...s.matchAll(/\b(\d+(?:\.\d+)?)\s*(days?|months?|years?)\b/g)];
 if(dates.length>2||time.length>1||(dates.length===2&&time.length))throw Error('Use one launch date plus a duration, or a launch and arrival date.');
 const rest=s.replace(/\b\d{4}-\d{2}-\d{2}\b/g,'');
 if(/\b(?:launch|depart|arrival|arrive|leaving)\b[^.!?]*?\b20\d{2}\b/.test(rest)||/\b(?:january|february|march\s+\d|april|may\s+\d|june|july|august|september|october|november|december)\b/.test(rest))throw Error('Use YYYY-MM-DD for calendar dates.');
 const parseDate=d=>{const t=Date.parse(d+'T00:00:00Z');if(!Number.isFinite(t)||new Date(t).toISOString().slice(0,10)!==d)throw Error('Use a valid calendar date.');return t;};
 const launch=dates.length?parseDate(dates[0]):EPOCH;
 const duration=time.length?Number(time[0][1])*({d:1,m:30.4375,y:365.25}[time[0][2][0]]):days[target];
 const arrival=dates.length===2?parseDate(dates[1]):launch+Math.round(duration)*86400000;
 const flightDays=(arrival-launch)/86400000;
 if(launch<EPOCH||arrival>END||flightDays<30)throw Error('Use at least 30 flight days within 2026-11-03 to 2041-11-03.');
 return {origin,target,launch,arrival,flightDays};
}
const add=(a,b)=>a.map((x,i)=>x+b[i]), sub=(a,b)=>a.map((x,i)=>x-b[i]), scale=(a,k)=>a.map(x=>x*k);
const dot=(a,b)=>a.reduce((n,x,i)=>n+x*b[i],0), norm=a=>Math.hypot(...a);
const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
export function state(vectors,t){
 let lo=0,hi=vectors.length-1;
 if(t<vectors[lo][0]||t>vectors[hi][0])throw Error('Date is outside the saved ephemeris.');
 while(hi-lo>1){const m=(lo+hi)>>1;if(vectors[m][0]>t)hi=m;else lo=m;}
 const a=vectors[lo],b=vectors[hi],h=b[0]-a[0],u=(t-a[0])/h,u2=u*u,u3=u2*u;
 const pos=[1,2,3].map(i=>(2*u3-3*u2+1)*a[i]+(u3-2*u2+u)*h*a[i+3]+(-2*u3+3*u2)*b[i]+(u3-u2)*h*b[i+3]);
 const vel=[1,2,3].map(i=>(6*u2-6*u)/h*(a[i]-b[i])+(3*u2-4*u+1)*a[i+3]+(3*u2-2*u)*b[i+3]);
 return {pos,vel};
}
function stump(z){
 if(Math.abs(z)<1e-5)return [.5-z/24+z*z/720,1/6-z/120+z*z/5040];
 const q=Math.sqrt(Math.abs(z));return z>0?[(1-Math.cos(q))/z,(q-Math.sin(q))/q**3]:[(Math.cosh(q)-1)/(-z),(Math.sinh(q)-q)/q**3];
}
export function lambert(a,b,dt){
 const r=norm(a),s=norm(b),cos=Math.max(-1,Math.min(1,dot(a,b)/r/s));
 const A=Math.sign(dot(cross(a,b),[0,-.3978,.9175]))*Math.sqrt(r*s*(1+cos));
 if(Math.abs(A)<1||1-cos<1e-10)throw Error('Transfer geometry is degenerate. Try another launch date.');
 const evalAt=z=>{const [C,S]=stump(z),y=r+s+A*(z*S-1)/Math.sqrt(C);return [y>=0?(y/C)**1.5*S+A*Math.sqrt(y)-Math.sqrt(MU)*dt:NaN,y];};
 let lo,hi,prev=null;
 for(let i=0;i<=1000;i++){
  const z=-39.47+i*(78.94/1000),[f]=evalAt(z);
  if(!Number.isFinite(f))continue;
  if(prev&&prev[1]<=0&&f>=0){lo=prev[0];hi=z;break;}prev=[z,f];
 }
 if(lo===undefined)throw Error('No direct prograde transfer found for those dates. Try a longer flight or another launch date.');
 for(let i=0;i<58;i++){const m=(lo+hi)/2;if(evalAt(m)[0]>0)hi=m;else lo=m;}
 const y=evalAt((lo+hi)/2)[1],g=A*Math.sqrt(y/MU);
 return {start:scale(sub(b,scale(a,1-y/r)),1/g),end:scale(sub(scale(b,1-y/s),a),1/g)};
}
export function plan(spec,objects){
 const lookup=new Map(objects.map(o=>[o.id,o.vectors]));
 const t=(spec.launch-EPOCH)/1000,dt=spec.flightDays*DAY;
 const helio=(id,at)=>{const p=state(lookup.get(id),at),s=state(lookup.get('sun'),at);return {pos:sub(p.pos,s.pos),vel:sub(p.vel,s.vel)};};
 const a=helio(spec.origin,t),b=helio(spec.target,t+dt),v=lambert(a.pos,b.pos,dt);
 // Independent fixed-step RK4 propagation and an explicit endpoint residual.
 const accel=r=>scale(r,-MU/norm(r)**3);
 let p=a.pos,u=v.start;const points=[p],from=[a.pos],to=[helio(spec.target,t).pos],samples=240,n=Math.max(8,Math.ceil(dt/(samples*10800))),h=dt/(samples*n);
 for(let i=1;i<=samples;i++){
  for(let j=0;j<n;j++){
   const a1=accel(p),u2=add(u,scale(a1,h/2)),a2=accel(add(p,scale(u,h/2)));
   const u3=add(u,scale(a2,h/2)),a3=accel(add(p,scale(u2,h/2)));
   const u4=add(u,scale(a3,h)),a4=accel(add(p,scale(u3,h)));
   p=add(p,scale(add(add(u,scale(add(u2,u3),2)),u4),h/6));
   u=add(u,scale(add(add(a1,scale(add(a2,a3),2)),a4),h/6));
   if(norm(p)<695700)throw Error('This transfer intersects the Sun. Try another date or duration.');
  }
  points.push(p);from.push(helio(spec.origin,t+dt*i/samples).pos);to.push(helio(spec.target,t+dt*i/samples).pos);
 }
 const residual=norm(sub(p,b.pos));
 if(!Number.isFinite(residual)||residual>1000)throw Error('The propagated path missed the target by more than 1,000 km. Try a different launch date or duration.');
 return {...spec,points,from,to,residual,departureSpeed:norm(sub(v.start,a.vel)),arrivalSpeed:norm(sub(v.end,b.vel))};
}
