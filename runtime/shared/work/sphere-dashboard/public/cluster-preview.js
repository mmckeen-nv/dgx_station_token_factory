'use strict';
const canvas=document.getElementById('scene'),ctx=canvas.getContext('2d'),$=id=>document.getElementById(id);
const colors=['#a69aff','#65e9c2'],models=[$('beam'),$('flint')],targets=[];
for(let i=0;i<6;i++){const node=document.createElement('div');node.className='target';node.style.setProperty('--route',colors[i%2]);node.innerHTML='<strong><i></i>'+['Hermes','OpenCode','OpenClaw'][i%3]+' '+String(Math.floor(i/3)+1).padStart(2,'0')+'</strong><small>Illustrative agent route</small>';$('targets').append(node);targets.push(node);}
let W,H,dpr,yaw=0,pitch=0,zoom=1,drag=null,paused=matchMedia('(prefers-reduced-motion: reduce)').matches,time=0,last=0;
function size(){W=innerWidth;H=innerHeight;dpr=Math.min(devicePixelRatio,2);canvas.width=W*dpr;canvas.height=H*dpr;ctx.setTransform(dpr,0,0,dpr,0,0);}addEventListener('resize',size);size();
const turn=(x,y,z)=>{const a=x*Math.cos(yaw)+z*Math.sin(yaw),b=z*Math.cos(yaw)-x*Math.sin(yaw);return {x:a,y:y*Math.cos(pitch)-b*Math.sin(pitch),z:y*Math.sin(pitch)+b*Math.cos(pitch)};};
function place(node,p,width,height,scale=1){node.style.left=p.x-width/2+'px';node.style.top=p.y-height/2+'px';node.style.transform=`scale(${scale})`;}
addEventListener('pointerdown',e=>{if(e.target.closest('a,button'))return;drag={x:e.clientX,y:e.clientY,yaw,pitch};});
addEventListener('pointermove',e=>{if(!drag)return;yaw=drag.yaw+(e.clientX-drag.x)*.004;pitch=Math.max(-Math.PI/2,Math.min(Math.PI/2,drag.pitch+(e.clientY-drag.y)*.004));});
addEventListener('pointerup',()=>drag=null);addEventListener('pointercancel',()=>drag=null);
addEventListener('wheel',e=>{e.preventDefault();zoom=Math.max(.7,Math.min(1.4,zoom-e.deltaY*.0006));},{passive:false});
function motionLabel(){$('motion').textContent=paused?'Play preview':'Pause preview';$('motion').setAttribute('aria-pressed',String(paused));}motionLabel();$('motion').onclick=()=>{paused=!paused;motionLabel();};$('reset').onclick=()=>{yaw=0;pitch=0;zoom=1;};
function packet(point,progress,color,body,radius){
 const head=point(progress);ctx.save();
 if(head.z<0){ctx.beginPath();ctx.rect(0,0,W,H);ctx.moveTo(body.x+radius,body.y);ctx.arc(body.x,body.y,radius,0,Math.PI*2);ctx.clip('evenodd');}
 ctx.lineWidth=1.8;ctx.strokeStyle=color;
 for(let i=0;i<8;i++){const t=progress-(8-i)*.012;if(t<0)continue;const a=point(t),b=point(t+.012);ctx.globalAlpha=(i+1)/12;ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);ctx.stroke();}
 ctx.globalAlpha=1;const glow=ctx.createRadialGradient(head.x,head.y,0,head.x,head.y,11);glow.addColorStop(0,color);glow.addColorStop(.25,color+'bb');glow.addColorStop(1,color+'00');ctx.fillStyle=glow;ctx.fillRect(head.x-11,head.y-11,22,22);ctx.fillStyle='#e5fff9';ctx.beginPath();ctx.arc(head.x,head.y,2.4,0,Math.PI*2);ctx.fill();ctx.restore();
}
function draw(now){requestAnimationFrame(draw);if(!last)last=now;if(!paused&&!document.hidden)time+=Math.min(now-last,100);last=now;ctx.clearRect(0,0,W,H);
 const scale=Math.min(1,(W-40)/780,(H-170)/470)*zoom,c={x:W/2,y:H*.52},outer=195*scale;
 place($('shell'),c,390,390,scale);
 // Transparent cluster boundary and projected equatorial traces.
 ctx.strokeStyle='#769ac325';ctx.lineWidth=.7;
 for(let ring=0;ring<3;ring++){ctx.beginPath();for(let i=0;i<=100;i++){const a=i/100*Math.PI*2,p=turn(Math.cos(a),Math.sin(a)*Math.cos(ring*1.05),Math.sin(a)*Math.sin(ring*1.05));const x=c.x+p.x*outer,y=c.y+p.y*outer;i?ctx.lineTo(x,y):ctx.moveTo(x,y);}ctx.stroke();}
 const bodies=[-1,1].map(sign=>{const p=turn(sign*80,0,0);return {x:c.x+p.x*scale,y:c.y+p.y*scale,z:p.z};});
 const router={x:c.x,y:c.y+132*scale};place($('router'),router,190,51,Math.max(.75,scale));
 bodies.forEach((p,i)=>{place(models[i],p,132,132,scale);models[i].style.zIndex='3';models[i].querySelector('.lattice').style.transform=`rotate(${yaw*35}deg) translate(${Math.sin(time/5000)*4}px,${pitch*20}px)`;ctx.strokeStyle=colors[i]+'70';ctx.beginPath();ctx.moveTo(router.x,router.y-22*scale);ctx.quadraticCurveTo(router.x,p.y+70*scale,p.x,p.y+64*scale);ctx.stroke();});
 const states=[false,false];
 targets.forEach((node,i)=>{
  const a=-Math.PI/2+i*Math.PI/3+.28,p=turn(Math.cos(a)*340,Math.sin(a)*220,Math.sin(a*2)*55),target={x:c.x+p.x*scale,y:c.y+p.y*scale,z:p.z/340};
  place(node,target,W<700?112:148,49,Math.max(.75,scale));
  const which=i%2,body=bodies[which],color=colors[which],phase=(time+i*1050)%8200;
  const anchor={x:target.x+(body.x-target.x)*.13,y:target.y+(body.y-target.y)*.13,z:target.z};
  ctx.strokeStyle=color+'27';ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(body.x,body.y);ctx.quadraticCurveTo((body.x+anchor.x)/2,(body.y+anchor.y)/2-35*scale,anchor.x,anchor.y);ctx.stroke();
  const opts={radius:79*scale,tilt:which?-.6:.5};
  if(phase<3100){states[which]=true;packet(t=>waitingPoint(t*2200,body,anchor,opts),phase/2200,color,body,66*scale);}
  let landed=false;
  for(let j=0;j<9;j++){const age=(phase-3100-j*260)/1700;if(age>=0&&age<=1)packet(t=>slingshotPoint(t,body,anchor,opts),age,color,body,66*scale);if(age>1&&age<1.14)landed=true;}
  node.classList.toggle('hit',landed);node.querySelector('small').textContent=(which?'Flint':'Beam')+' · '+(phase<3100?'request / waiting':'streamed response');
 });
 bodies.forEach((_,i)=>models[i].querySelector('.model-state').textContent=states[i]?'Request orbit · waiting':'Response stream');
}
requestAnimationFrame(draw);
