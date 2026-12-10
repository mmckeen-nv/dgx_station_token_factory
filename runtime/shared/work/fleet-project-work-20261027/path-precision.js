// Render saved state interpolation without uploading astronomical coordinates to WebGL.
// This changes only tessellation. Rows, epochs and the worker's simulation stay intact.
function precisionPathVertices(rows, origin, unit, options={}) {
 const outer=Math.max(32,options.halfExtent||100000008),inner=options.innerExtent||32;
 const tolerance=options.tolerance||.001,vertices=[];
 const anchorTime=options.anchorTime,anchorOffset=(options.anchorOffsetKm||[0,0,0]).map(x=>x/unit);
 if(!Array.isArray(rows)||rows.length<2||!Number.isFinite(unit)||unit<=0)return new Float32Array();
 const mix=(a,b,f)=>a.map((x,k)=>x+(b[k]-x)*f);
 const outside=(c)=>[0,1,2].some(k=>c.every(p=>p[k]<-outer)||c.every(p=>p[k]>outer));
 function interval(a,b,r){
  let lo=0,hi=1;
  for(let k=0;k<3;k++){
   const d=b[k]-a[k];
   if(d===0){if(Math.abs(a[k])>r)return null;continue;}
   let x=(-r-a[k])/d,y=(r-a[k])/d;if(x>y)[x,y]=[y,x];
   lo=Math.max(lo,x);hi=Math.min(hi,y);if(lo>hi)return null;
  }
  return [lo,hi];
 }
 // Nested cubes keep near-view endpoints small while retaining far-field lines.
 // Drawing independent segments prevents joins across a clipped-out interval.
 function chord(a,b){
  let previous=null;
  for(let radius=inner;;radius=Math.min(outer,radius*16)){
   const current=interval(a,b,radius);
   if(current){
    const ranges=previous?[[current[0],previous[0]],[previous[1],current[1]]]:[current];
    for(const [lo,hi] of ranges)if(hi>lo){
     const p=mix(a,b,lo),q=mix(a,b,hi);
     if(p.every(Number.isFinite)&&q.every(Number.isFinite))vertices.push(...p,...q);
    }
    previous=current;
    if(current[0]===0&&current[1]===1)break;
   }
   if(radius===outer)break;
  }
 }
 function flatness(c){
  const d=c[3].map((x,k)=>x-c[0][k]),length=Math.hypot(...d);
  if(!length)return Math.max(...c.slice(1,3).map(p=>Math.hypot(...p.map((x,k)=>x-c[0][k]))));
  const n=d.map(x=>x/length);
  return Math.max(...c.slice(1,3).map(p=>{const v=p.map((x,k)=>x-c[0][k]),dot=Math.max(0,Math.min(length,v.reduce((s,x,k)=>s+x*n[k],0)));return Math.hypot(...v.map((x,k)=>x-dot*n[k]));}));
 }
 function curve(c,depth=0){
  if(outside(c))return;
  // Screen-space error decreases with distance. The bounding-box distance is
  // conservative; a distant curve that loops through the camera is subdivided.
  const lower=Math.hypot(...[0,1,2].map(k=>{const lo=Math.min(...c.map(p=>p[k])),hi=Math.max(...c.map(p=>p[k]));return lo>0?lo:hi<0?-hi:0;}));
  if(depth>=48||flatness(c)<=tolerance*Math.max(1,lower/8)){chord(c[0],c[3]);return;}
  const a=mix(c[0],c[1],.5),b=mix(c[1],c[2],.5),d=mix(c[2],c[3],.5),e=mix(a,b,.5),f=mix(b,d,.5),m=mix(e,f,.5);
  curve([c[0],a,e,m],depth+1);curve([m,f,d,c[3]],depth+1);
 }
 function anchored(a,b,h,f){
  // Taylor coefficients of the SAME cubic Hermite state around the selected
  // time. No subtraction of two ~4e13 km absolute positions near the craft.
  const coeff=[0,1,2].map(k=>{
   const delta=b[k+1]-a[k+1],v0=h*a[k+4],v1=h*b[k+4];
   const B=3*delta-2*v0-v1,C=-2*delta+v0+v1;
   return [(v0+2*B*f+3*C*f*f)/unit,(B+3*C*f)/unit,C/unit];
  });
  const point=s=>coeff.map(([A,B,C],k)=>anchorOffset[k]+s*(A+s*(B+s*C)));
  const derivative=s=>coeff.map(([A,B,C])=>A+s*(2*B+3*C*s));
  for(const [l,r] of [[-f,0],[0,1-f]]){
   if(r<=l)continue;
   const p=point(l),q=point(r),dl=derivative(l),dr=derivative(r),width=(r-l)/3;
   curve([p,p.map((x,k)=>x+width*dl[k]),q.map((x,k)=>x-width*dr[k]),q]);
  }
 }
 function span(i){
  const a=rows[i],b=rows[i+1],h=b[0]-a[0];
  if(!(h>0)||!a.slice(1,4).every(Number.isFinite)||!b.slice(1,4).every(Number.isFinite))return;
  const velocity=a.length>=7&&b.length>=7&&a.slice(4,7).every(Number.isFinite)&&b.slice(4,7).every(Number.isFinite);
  if(velocity&&Number.isFinite(anchorTime)&&anchorTime>=a[0]&&anchorTime<=b[0]){anchored(a,b,h,(anchorTime-a[0])/h);return;}
  const p=a.slice(1,4).map((x,k)=>(x-origin[k])/unit),q=b.slice(1,4).map((x,k)=>(x-origin[k])/unit);
  if(velocity)curve([p,p.map((x,k)=>x+h*a[k+4]/(3*unit)),q.map((x,k)=>x-h*b[k+4]/(3*unit)),q]);
  else chord(p,q);
 }
 for(let i=0;i<rows.length-1;i++)span(i);
 return new Float32Array(vertices);
}
