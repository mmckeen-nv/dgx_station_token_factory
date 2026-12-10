'use strict'
// Orthogonal visibility grid: ports and gutters keep every route outside cards.
function routeFlow(a,b,nodes) {
 const boxes=nodes.map(n=>({x:n.x,y:n.y,w:n.w||188,h:n.h||58}))
 const xs=[...new Set([8,992,...boxes.flatMap(n=>[n.x-n.w/2-18,n.x+n.w/2+18])])].sort((a,b)=>a-b)
 const ys=[...new Set([8,a.y,b.y,...boxes.flatMap(n=>[n.y-n.h/2-18,n.y+n.h/2+18])])].sort((a,b)=>a-b)
 const inside=(x,y)=>boxes.some(n=>x>n.x-n.w/2-6&&x<n.x+n.w/2+6&&y>n.y-n.h/2-6&&y<n.y+n.h/2+6)
 const clear=(p,q)=>!boxes.some(n=>p.x===q.x?p.x>n.x-n.w/2-6&&p.x<n.x+n.w/2+6&&Math.max(p.y,q.y)>n.y-n.h/2-6&&Math.min(p.y,q.y)<n.y+n.h/2+6:p.y>n.y-n.h/2-6&&p.y<n.y+n.h/2+6&&Math.max(p.x,q.x)>n.x-n.w/2-6&&Math.min(p.x,q.x)<n.x+n.w/2+6)
 const port=(n,side)=>({x:n.x+side*((n.w||188)/2+18),y:n.y})
 const starts=[port(a,-1),port(a,1)],ends=[port(b,-1),port(b,1)]
 const key=p=>p.i+','+p.j+','+p.dir
 const cost=new Map(),previous=new Map(),open=[]
 for(const p of starts){const q={...p,i:xs.indexOf(p.x),j:ys.indexOf(p.y),dir:'h',g:0};q.key=key(q);cost.set(q.key,0);open.push(q)}
 let found
 while(open.length){
  let best=0;const score=n=>n.g+Math.min(...ends.map(e=>Math.abs(e.x-n.x)+Math.abs(e.y-n.y)))
  for(let i=1;i<open.length;i++)if(score(open[i])<score(open[best]))best=i
  const p=open.splice(best,1)[0];if(p.g!==cost.get(p.key))continue
  if(ends.some(e=>e.x===p.x&&e.y===p.y)){found=p;break}
  for(const [di,dj] of [[1,0],[-1,0],[0,1],[0,-1]]){
   const i=p.i+di,j=p.j+dj;if(i<0||j<0||i>=xs.length||j>=ys.length)continue
   const q={x:xs[i],y:ys[j],i,j,dir:di?'h':'v'};if(inside(q.x,q.y)||!clear(p,q))continue
   q.g=p.g+Math.abs(q.x-p.x)+Math.abs(q.y-p.y)+(q.dir===p.dir?0:14);q.key=key(q)
   if(q.g>=(cost.get(q.key)??Infinity))continue
   cost.set(q.key,q.g);previous.set(q.key,p);open.push(q)
  }
 }
 if(!found)return ''
 let points=[];for(let p=found;p;p=previous.get(p.key))points.unshift({x:p.x,y:p.y})
 points.unshift({x:a.x+Math.sign(points[0].x-a.x)*(a.w||188)/2,y:a.y})
 points.push({x:b.x+Math.sign(points.at(-1).x-b.x)*(b.w||188)/2,y:b.y})
 points=points.filter((p,i)=>i===0||i===points.length-1||!((points[i-1].x===p.x&&p.x===points[i+1].x)||(points[i-1].y===p.y&&p.y===points[i+1].y)))
 let d=`M${points[0].x},${points[0].y}`
 for(let i=1;i<points.length-1;i++){
  const p=points[i],prev=points[i-1],next=points[i+1],r=Math.min(10,Math.hypot(p.x-prev.x,p.y-prev.y)/2,Math.hypot(next.x-p.x,next.y-p.y)/2)
  const before={x:p.x-Math.sign(p.x-prev.x)*r,y:p.y-Math.sign(p.y-prev.y)*r},after={x:p.x+Math.sign(next.x-p.x)*r,y:p.y+Math.sign(next.y-p.y)*r}
  d+=` L${before.x},${before.y} Q${p.x},${p.y} ${after.x},${after.y}`
 }
 return d+` L${points.at(-1).x},${points.at(-1).y}`
}
module.exports={routeFlow}
