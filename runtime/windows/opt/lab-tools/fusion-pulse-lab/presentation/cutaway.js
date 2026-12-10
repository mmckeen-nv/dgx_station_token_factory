// Solved snapshots retain their own timestamp; do not fabricate intermediate B fields.
function currentOrbitSnapshot(key){
  const record=orbitRecord?.arms[key];
  if(!record?.frames?.length)return record;
  const heatTime=typeof frameIndex==='number' ? r.arms[key].t_s[frameIndex] : 0;
  let frame=record.frames[0];
  for(const next of record.frames){if(next.time_s>heatTime)break;frame=next}
  return frame.snapshot;
}
function ctx(canvas){const w=Math.max(1,canvas.clientWidth),h=Math.max(1,canvas.clientHeight),ratio=Math.min(2,window.devicePixelRatio||1);if(canvas.width!==Math.round(w*ratio)||canvas.height!==Math.round(h*ratio)){canvas.width=Math.round(w*ratio);canvas.height=Math.round(h*ratio)}const c=canvas.getContext('2d');c.setTransform(ratio,0,0,ratio,0,0);c.clearRect(0,0,w,h);return [c,w,h]}
function heatColor(f){const u=Math.min(1,Math.max(0,f))*(heat.length-1),i=Math.floor(u),b=Math.min(i+1,heat.length-1);
const rgb=[1,3,5].map(pos=>Math.round(blend(parseInt(heat[i].slice(pos,pos+2),16),parseInt(heat[b].slice(pos,pos+2),16),u-i)));return 'rgb('+rgb.join(',')+')'}
// Orthographic cut through the front of the torus. Both faces sample the same radial solution.
const tau=2*Math.PI;
function project(phi,theta,radius,kappa=1){
  const ring=1+radius*Math.cos(theta), depth=ring*Math.sin(phi), z=kappa*radius*Math.sin(theta);
  return [ring*Math.cos(phi),.49*depth-.872*z,.872*depth+.49*z];
}
function shell(c,minor=.36,kappa=1,snap=null){
  if(snap?.equilibrium_surfaces)return solvedShell(c,snap);
  const surfaces=[];
  const first=2.42, span=tau-1.72, count=66, sides=28;
  for(let j=0;j<count;j++){
    const p=first+j*span/count, q=first+(j+1)*span/count;
    for(let i=0;i<sides;i++){
      const u=i*tau/sides,v=(i+1)*tau/sides;
      const coil=j%8<2, rad=minor*(coil?1.106:1);
      const pts=[project(p,u,rad,kappa),project(q,u,rad,kappa),project(q,v,rad,kappa),project(p,v,rad,kappa)];
      const light=.52+.45*Math.sin((u+v)/2)-.13*Math.cos((p+q)/2)*Math.cos((u+v)/2);
      const tone=Math.max(.14,Math.min(1,light)),metal=coil?[179,125,78]:[84,115,130];
      surfaces.push({pts,depth:pts.reduce((s,v)=>s+v[2],0)/4,color:'rgb('+metal.map(v=>Math.round(v*tone)).join(',')+')'});
    }
  }
  surfaces.sort((a,b)=>a.depth-b.depth);
  for(const {pts,color} of surfaces){
    c.beginPath();pts.forEach(([x,y],i)=>i?c.lineTo(x,y):c.moveTo(x,y));c.closePath();
    c.fillStyle=c.strokeStyle=color;c.lineWidth=.003;c.fill();c.stroke();
  }
}
function fieldSlice(c,a,vals,frac,showSource,kappa=1){
  const gradient=c.createRadialGradient(0,0,0,0,0,1);
  a.rho_norm.forEach((rho,i)=>gradient.addColorStop(Math.min(1,rho),heatColor(vals[i]/scales[field])));
  c.fillStyle=gradient;c.beginPath();c.arc(0,0,1,0,tau);c.fill();
  // TORAX's analytic geometry ramps elongation from unity on-axis to kappa at the edge.
  if(kappa!==1){
    for(let i=vals.length-1;i>0;i--){
      const rho=a.rho_norm[i],vertical=rho*(1+rho*(kappa-1))/kappa;
      c.fillStyle=heatColor((vals[i]+vals[i-1])/(2*scales[field]));
      c.beginPath();c.ellipse(0,0,rho,vertical,0,0,tau);c.fill();
    }
  }
  c.beginPath();c.arc(0,0,1,0,tau);
  const g=a.config?.sources?.generic_heat;
  if(g && showSource && frac>.001){
    const band=c.createRadialGradient(0,0,0,0,0,1);
    for(let i=0;i<=64;i++){
      const radius=i/64, intensity=Math.exp(-.5*((radius-g.gaussian_location)/g.gaussian_width)**2);
      band.addColorStop(radius,'rgba(83,247,232,'+(.64*frac*intensity)+')');
    }
    c.fillStyle=band;c.fill();
  }
  c.lineWidth=.012;c.strokeStyle='#9cb4bd';c.stroke();
}
const shells=new WeakMap();
function cross(arm,vals){
  const canvas=arm.el.querySelector('.field'),[c,w,h]=ctx(canvas);
  const snap=currentOrbitSnapshot(arm.key), shaped=r.experiment==='burn' && snap;
  const minor=shaped?snap.a_m/snap.R_m:.36, kappa=shaped?snap.elongation:1, gap=shaped?snap.gap_m/snap.R_m:0;
  const size=Math.min(w*.207,h*.47/(.50+minor*kappa*.88)),cx=w*.31,cy=h*.51;
  let layer=shells.get(canvas);
  if(!layer||layer.width!==canvas.width||layer.height!==canvas.height||layer.fieldSnapshot!==snap){
    layer=document.createElement('canvas');layer.width=canvas.width;layer.height=canvas.height;
    const base=layer.getContext('2d');base.scale(layer.width/w,layer.height/h);base.translate(cx,cy);base.scale(size,size);shell(base,minor+gap,(minor*kappa+gap)/(minor+gap),snap);layer.fieldSnapshot=snap;shells.set(canvas,layer);
  }
  c.save();c.globalAlpha=showOrbits && orbitRecord ? .47 : 1;c.drawImage(layer,0,0,w,h);c.restore();
  const fraction=value(arm.data,'heating_MW',t)/peakPower;
  for(const phi of [2.42,.70]){
    const [x,y]=project(phi,0,0);
    c.save();c.translate(cx+size*x,cy+size*y);
    c.transform(size*minor*Math.cos(phi),size*minor*.49*Math.sin(phi),0,-size*minor*.872*kappa,0,0);
    if(snap?.equilibrium_surfaces)solvedSlice(c,snap,arm.data,vals,fraction,kappa);else fieldSlice(c,arm.data,vals,fraction,showHeating,kappa);c.restore();
  }
  if((showOrbits || (shaped && showMagnetic)) && orbitRecord) drawOrbits(c,arm.key,cx,cy,size);
  const x=w*.792,y=cy,R=Math.min(w*.164,h*.355);
  c.strokeStyle='#79919a';c.lineWidth=.8;c.setLineDash([2,3]);c.beginPath();
  c.moveTo(cx+size*1.04,cy+size*.34);c.lineTo(x-R,y);c.stroke();c.setLineDash([]);
  c.save();c.translate(x,y);c.scale(R/Math.max(1,kappa),R*Math.min(1,kappa));if(snap?.equilibrium_surfaces)solvedSlice(c,snap,arm.data,vals,fraction,kappa);else fieldSlice(c,arm.data,vals,fraction,showHeating,kappa);c.restore();
  if(wallDesign){
    const wall=orbitRecord.arms[arm.key].wall, minor=orbitRecord.arms[arm.key].a_m;
    const inner=wall.inboard_mm/(1000*minor),outer=wall.outboard_mm/(1000*minor),top=wall.vertical_mm/(1000*minor);
    c.strokeStyle='#f9c990';c.lineWidth=2;c.beginPath();c.ellipse(x+R*(outer-inner)/2,y,R*(1+(inner+outer)/2),R*(1+top),0,0,tau);c.stroke();
  }
  c.font='11px system-ui';c.textAlign='center';c.fillStyle='#b9d0d2';
  c.fillText(snap?.equilibrium_surfaces?'Solved field · '+snap.launch_s.toFixed(2)+' s':'Cutaway vessel',cx,h-8);c.fillText('Plasma slice',x,h-8);
}
function drawOrbits(c,key,x,y,scale){
  const snapshot=currentOrbitSnapshot(key),sample=orbitFraction()*orbitRecord.duration_us/orbitRecord.sample_us;
  function screen([px,py,pz]){
    const radial=Math.hypot(px,py);
    const minor=r.experiment==='burn'?snapshot.a_m/snapshot.R_m:.36;
    const normalized=1+minor*(radial-snapshot.R_m)/snapshot.a_m;
    return [x+scale*normalized*px/radial,y+scale*(.49*normalized*py/radial-.872*minor*pz/snapshot.a_m)];
  }
  if(r.experiment==='burn' && showMagnetic){
    c.save();c.strokeStyle='#66bfff';c.globalAlpha=.72;c.lineWidth=1;
    for(const line of snapshot.field_lines){c.beginPath();line.forEach((v,i)=>i?c.lineTo(...screen(v)):c.moveTo(...screen(v)));c.stroke()}
    c.restore();
  }
  if(!showOrbits)return;
  snapshot.tracks.forEach((track,k)=>{
    const points=track.xyz_m, last=points.length-1, cursor=Math.min(sample,last), index=Math.floor(cursor);
    if(!points.length)return;
    const exited=track.exit?.xyz_m && sample*orbitRecord.sample_us>=track.exit.time_us;
    if(exited){
      const [mx,my]=screen(track.exit.xyz_m);c.save();c.strokeStyle='#ff8f81';c.lineWidth=2;
      c.beginPath();c.moveTo(mx-4,my-4);c.lineTo(mx+4,my+4);c.moveTo(mx+4,my-4);c.lineTo(mx-4,my+4);c.stroke();c.restore();return;
    }
    c.save();c.strokeStyle=c.fillStyle=trackColors[k];c.lineJoin='round';c.lineCap='round';
    // The muted trace shows the calculated orbit; the moving trail ends at the replay time.
    if(!track.path || track.size!==scale || track.x!==x || track.y!==y){
      track.path=new Path2D();track.size=scale;track.x=x;track.y=y;
      points.forEach((v,j)=>{if(j%3===0){const pos=screen(v);if(j)track.path.lineTo(...pos);else track.path.moveTo(...pos)}});
    }
    c.globalAlpha=.32;c.lineWidth=1.1;c.stroke(track.path);
    c.globalAlpha=.96;c.lineWidth=2;c.beginPath();
    for(let j=Math.max(0,index-65);j<=index;j++){const pos=screen(points[j]);if(j===Math.max(0,index-65))c.moveTo(...pos);else c.lineTo(...pos)}
    const head=screen(points[index].map((v,i)=>blend(v,points[Math.min(last,index+1)][i],cursor-index)));
    c.lineTo(...head);c.stroke();c.shadowBlur=7;c.shadowColor=trackColors[k];
    c.beginPath();c.arc(...head,3.2,0,tau);c.fill();c.restore();
  });
}

// Revolve the computed closed-flux boundary, not the requested ellipse.
function solvedShell(c,snap){
 const loop=snap.equilibrium_surfaces.at(-1).rz_m, faces=[],N=64;
 const projectPoint=(p,phi)=>[p[0]/snap.R_m*Math.cos(phi),.49*p[0]/snap.R_m*Math.sin(phi)-.872*p[1]/snap.R_m,.872*p[0]/snap.R_m*Math.sin(phi)+.49*p[1]/snap.R_m];
 for(let j=0;j<N;j++)for(let i=0;i<loop.length;i++){
  const p=2.42+j*(tau-1.72)/N,q=2.42+(j+1)*(tau-1.72)/N;
  const a=loop[i],b=loop[(i+1)%loop.length],pts=[projectPoint(a,p),projectPoint(a,q),projectPoint(b,q),projectPoint(b,p)];
  const light=.45+.3*Math.sin(i/loop.length*tau),col=j%8<2?[179,125,78]:[84,115,130];
  faces.push({pts,z:pts.reduce((v,p)=>v+p[2],0)/4,col:'rgb('+col.map(v=>Math.round(v*light)).join(',')+')'});
 }
 faces.sort((a,b)=>a.z-b.z);for(const f of faces){c.beginPath();f.pts.forEach((p,i)=>i?c.lineTo(p[0],p[1]):c.moveTo(p[0],p[1]));c.closePath();c.fillStyle=c.strokeStyle=f.col;c.lineWidth=.003;c.fill();c.stroke()}
}
function solvedSlice(c,snap,a,vals,fraction,kappa){
 // Toroidal flux coordinate comes from integrating the solved safety factor.
 for(const surface of [...snap.equilibrium_surfaces].reverse()){
  const rho=surface.rho_norm,idx=a.rho_norm.findIndex(v=>v>=rho),v=vals[Math.max(0,idx)];
  c.beginPath();surface.rz_m.forEach(([R,Z],i)=>{const x=(R-snap.R_m)/snap.a_m,y=Z/(snap.a_m*kappa);i?c.lineTo(x,y):c.moveTo(x,y)});c.closePath();c.fillStyle=heatColor(v/scales[field]);c.fill();
  const g=a.config?.sources?.generic_heat;if(showHeating&&g&&fraction>.001){const intensity=Math.exp(-.5*((rho-g.gaussian_location)/g.gaussian_width)**2);c.fillStyle='rgba(83,247,232,'+(.28*fraction*intensity)+')';c.fill()}
  c.strokeStyle='rgba(119,204,231,.16)';c.lineWidth=.006;c.stroke();
 }
}
