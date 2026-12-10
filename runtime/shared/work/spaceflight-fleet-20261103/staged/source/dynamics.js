// Saved state interpolation only. Burns are separate segments; never interpolate across a burn.
export function state(o,t){const v=o.vectors;if(t<v[0][0]||t>v.at(-1)[0])return null;let lo=0,hi=v.length-1;while(hi-lo>1){let m=(lo+hi)>>1;if(v[m][0]<=t)lo=m;else hi=m}let a=v[lo],b=v[hi],f=(t-a[0])/(b[0]-a[0]),h=(b[0]-a[0])*(o.timescale==='TDB'?86400:1),p=[],vel=[];for(let k=1;k<=3;k++){p.push((2*f**3-3*f*f+1)*a[k]+(f**3-2*f*f+f)*h*a[k+3]+(-2*f**3+3*f*f)*b[k]+(f**3-f*f)*h*b[k+3]);vel.push((6*f*f-6*f)/h*a[k]+(3*f*f-4*f+1)*a[k+3]+(-6*f*f+6*f)/h*b[k]+(3*f*f-2*f)*b[k+3])}return [...p,...vel]}
export const magnitude=v=>Math.hypot(...v);
export function missionState(m,t){return state({vectors:t<0?m.inbound:m.outbound},t)}
// Analytic ray/sphere test for labels. WebGL uses the depth buffer for geometry.
export function occluded(point,camera,center,radius){const d=point.map((x,i)=>x-camera[i]),c=camera.map((x,i)=>x-center[i]);const a=d.reduce((s,x)=>s+x*x,0),b=2*c.reduce((s,x,i)=>s+x*d[i],0),k=c.reduce((s,x)=>s+x*x,0)-radius*radius,disc=b*b-4*a*k;if(disc<0)return false;const t=(-b-Math.sqrt(disc))/(2*a);return t>0&&t<.99999}
