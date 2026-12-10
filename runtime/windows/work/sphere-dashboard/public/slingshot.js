(function(root){
 // Choose once per packet: azimuth and plane normal vary independently.
 // Avoid perfectly edge-on projections, which would collapse into a line.
 function randomOrbit(random=Math.random){
  const tilt=random()*Math.PI*2,normal=random()*2-1;
  return {tilt,flatten:Math.sign(normal||1)*(.12+Math.abs(normal)*.82)};
 }
 // A shared trajectory for the orbiting head and its tail: the release position
 // and tangent are continuous, and the endpoint is recomputed from the live card.
 function slingshotPoint(progress,center,target,{radius=110,tilt=-.4,inbound=false,depthScale=radius*2,flatten=.55,orbitShare=.42,orbitArc=Math.PI*1.5,aimTangent=false}={}){
  const t=Math.max(0,Math.min(1,inbound?1-progress:progress));
  if(t===1)return target.z===undefined?{x:target.x,y:target.y}:{x:target.x,y:target.y,z:target.z*depthScale};
  const dx=target.x-center.x,dy=target.y-center.y,c=Math.cos(tilt),s=Math.sin(tilt);
  const along=dx*c+dy*s, across=-dx*s+dy*c;
  const release=aimTangent?Math.atan2(-along,across/flatten):Math.atan2(across/flatten,along)-.8;
  const orbit=a=>({x:center.x+radius*(Math.cos(a)*c-Math.sin(a)*flatten*s),y:center.y+radius*(Math.cos(a)*s+Math.sin(a)*flatten*c),z:radius*Math.sin(a)*Math.sqrt(1-flatten*flatten)});
  if(t<=orbitShare)return orbit(release-(1-t/orbitShare)*orbitArc);
  const start=orbit(release), tangent={x:-Math.sin(release)*c-Math.cos(release)*flatten*s,y:-Math.sin(release)*s+Math.cos(release)*flatten*c,z:Math.cos(release)*Math.sqrt(1-flatten*flatten)};
  // Match orbital velocity at the join to the cubic's initial derivative.
  const handle=aimTangent?radius*orbitArc*(1-orbitShare)/(3*orbitShare):radius*1.8;
  const a={x:start.x+tangent.x*handle,y:start.y+tangent.y*handle,z:start.z+tangent.z*handle};
  const b={x:target.x-dx*.17,y:target.y-dy*.17,z:(target.z||0)*depthScale},u=(t-orbitShare)/(1-orbitShare),v=1-u;
  return {x:v*v*v*start.x+3*v*v*u*a.x+3*v*u*u*b.x+u*u*u*target.x,y:v*v*v*start.y+3*v*v*u*a.y+3*v*u*u*b.y+u*u*u*target.y,z:v*v*v*start.z+3*v*v*u*a.z+3*v*u*u*b.z+u*u*u*(target.z||0)*depthScale};
 }
 // Enter at the same tangent as the inbound slingshot, then keep orbiting
 // until a correlated response arrives. Elapsed time is never wrapped on entry.
 function waitingPoint(elapsed,center,target,{radius=110,tilt=-.4,depthScale=radius*2,flatten=.55,entry=900,orbitMs=2200}={}){
  if(elapsed<=entry)return slingshotPoint(Math.max(0,elapsed)/entry*.58,center,target,{radius,tilt,depthScale,flatten,inbound:true});
  const dx=target.x-center.x,dy=target.y-center.y,c=Math.cos(tilt),s=Math.sin(tilt);
  const release=Math.atan2((-dx*s+dy*c)/flatten,dx*c+dy*s)-.8;
  const a=release-(elapsed-entry)/orbitMs*Math.PI*2;
  return {x:center.x+radius*(Math.cos(a)*c-Math.sin(a)*flatten*s),y:center.y+radius*(Math.cos(a)*s+Math.sin(a)*flatten*c),z:radius*Math.sin(a)*Math.sqrt(1-flatten*flatten)};
 }
 // Continue from the exact waiting-orbit position and velocity when a real
 // response arrives, rather than fading one packet and starting elsewhere.
 function releasedPoint(progress,elapsed,center,target,options={}){
  const t=Math.max(0,Math.min(1,progress)),duration=options.duration||1400;
  if(t===1)return {x:target.x,y:target.y,z:(target.z||0)*(options.depthScale||options.radius*2||220)};
  const start=waitingPoint(elapsed,center,target,options);
  if(t===0)return start;
  const before=waitingPoint(Math.max(0,elapsed-1),center,target,options),after=waitingPoint(elapsed+1,center,target,options);
  const step=elapsed<1?1:2,depthScale=options.depthScale||options.radius*2||220;
  const end={x:target.x,y:target.y,z:(target.z||0)*depthScale};
  const velocityScale=duration/(3*step);
  const control1={x:start.x+(after.x-before.x)*velocityScale,y:start.y+(after.y-before.y)*velocityScale,z:start.z+(after.z-before.z)*velocityScale};
  const control2={x:end.x-(end.x-center.x)*.17,y:end.y-(end.y-center.y)*.17,z:end.z};
  const v=1-t;
  const a=v*v*v,b=3*v*v*t,c=3*v*t*t,d=t*t*t;
  return {x:a*start.x+b*control1.x+c*control2.x+d*end.x,y:a*start.y+b*control1.y+c*control2.y+d*end.y,z:a*start.z+b*control1.z+c*control2.z+d*end.z};
 }
 if(typeof module==='object')module.exports={slingshotPoint,waitingPoint,releasedPoint,randomOrbit};else{root.randomOrbit=randomOrbit;root.releasedPoint=releasedPoint;root.slingshotPoint=slingshotPoint;root.waitingPoint=waitingPoint;}
})(typeof window==='object'?window:this);
