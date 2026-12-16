const cv=$('#space'),ctx=cv.getContext('2d'),tau=2*Math.PI
// CSS zoom changes client coordinates but leaves the canvas layout in CSS pixels.
function displayScale(){return Number(getComputedStyle(document.documentElement).getPropertyValue('--display-scale'))||1}
let beamX=0, width=0,height=0,dpr=1,cx,cy,r,links=[],base,routeMask,core=[],stamp=0
function rnd(seed){return ()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/4294967296)}
function glow(g,x,y,s,color){
 const q=g.createRadialGradient(x,y,0,x,y,s);q.addColorStop(0,color);q.addColorStop(1,'transparent');g.fillStyle=q;g.fillRect(x-s,y-s,s*2,s*2)
}
function circle(g,x,y,r,col){g.fillStyle=col;g.beginPath();g.arc(x,y,r,0,tau);g.fill()}
function ring(g,x,y,rx,ry,a,c,w=1){g.strokeStyle=c;g.lineWidth=w;g.beginPath();g.ellipse(x,y,rx,ry,a,0,tau);g.stroke()}
function texture(sz){
 const c=document.createElement('canvas');c.width=c.height=sz;return c
}
function sphere(seed){
 let c=texture(740),g=c.getContext('2d'),rand=rnd(seed)
 g.translate(370,370);g.scale(2.82,2.82)
 // Project a wavy grid on the front and back of a sphere. Densely packed points at the limb make the light.
 for(let back of [true,false]){
  for(let j=0;j<95;j++){
   let v=Math.PI*((j+.5)/95-.5),breath=rand()
   const col=j%4===0?'173,255,204':j%5===0?'201,255,77':'109,255,128'
   for(let i=0;i<226;i++){
    let a=tau*i/226
    let vv=v+(.094*Math.sin(3*a+2*v+seed)+.057*Math.cos(5*a-6*v)+.021*Math.sin(7*a+12*v))*Math.cos(v)
    let rad=95+2.8*Math.sin(v*8+a*2)+1.4*Math.cos(a*9-v*4)
    let x=rad*Math.cos(vv)*Math.cos(a),y=rad*Math.sin(vv),z=rad*Math.cos(vv)*Math.sin(a)
    const z2=z*.94+y*.341
    if((z2<0)!==back)continue
    y=y*.94-z*.341
    let rr=Math.sqrt(x*x+y*y)/100
    let alpha=(back?.26:1)*clamp((rr-.51)*1.9,.02,.98)*(.28+.6*breath+.45*rand())
    let size=.45+rand()*.72
    g.fillStyle='rgba('+col+','+alpha.toFixed(2)+')';g.fillRect(x,y,size,size)
   }
  }
 }
 for(let i=0;i<2800;i++){
  let a=tau*rand(),rr=97+(rand()-.43)*rand()*33,x=rr*Math.cos(a),y=rr*Math.sin(a),s=.16+rand()**3*.74
  circle(g,x,y,s,'rgba(168,255,115,'+(.13+.77*rand())+')')
 }
 return c
}
function layout(){
 const scene=$('#universe')
 if(scene.hidden)return
 let w=scene.clientWidth,h=scene.clientHeight
 if(!w||!h)return
 width=w;height=h;dpr=Math.min(2,devicePixelRatio*displayScale())
 cv.width=Math.round(w*dpr);cv.height=Math.round(h*dpr)
 cx=w/2+tx;cy=h/2-5+ty
 const nodes=$$('.node'),n=nodes.length,packed=n>12,mobile=w<630
 let rx=Math.min(w*(mobile?.373:.408),h*1.04)*zoom
 let ry=Math.min(h/2-(mobile?84:81),w*(mobile?.74:.355))*zoom
 let sz=clamp(Math.min(w/16,h/10.8),42,79)*zoom
 r=clamp(Math.min(w*.102,h*.162),48,160)*zoom
 if(packed){r*=.8;sz*=n>18?.60:.79}
 if(mobile){sz*=.85;r*=.92}
 if(packed){ry=Math.min(ry,(h/2-(mobile?83:98))*zoom);if(mobile){sz=Math.min(sz,25*zoom);r=Math.min(r,37*zoom)}}
 if(n===16&&!mobile)sz=Math.min(sz,Math.max(24,(h-196)/5-38)*zoom)

 if(n===30&&mobile)sz=clamp((h-164)/8-31,16,29)*zoom

 // Keep the fleet centered while splitting the two inference destinations.
 const center=cx
 cloudX=center;cloudR=0
 if(cloudVisible){
 const gap=Math.min(r*1.48,rx*(packed?.29:.34))
 r=Math.min(r*.93,gap*.79)
 cx=center-gap*.84
 cloudX=center+gap*1.12
 cloudR=r*.84
 }
 if(linux){
  const gap=Math.min(r*1.26,rx*(cloudVisible?.195:.30))
  r=Math.min(r,gap*.82)
  cx=center-gap*(cloudVisible?2:1);beamX=center+gap*(cloudVisible?0:1)
  if(cloudVisible){cloudX=center+gap*2;cloudR=r*.89}
  Object.assign($('#beamHub').style,{left:beamX+'px',top:cy+'px',width:r*1.55+'px',height:r*1.55+'px',fontSize:clamp(r*.23,10,28)+'px'})
 }
 const cloudEl=$('#cloudHub')
 Object.assign(cloudEl.style,{left:cloudX+'px',top:cy+'px',width:cloudR*2+'px',height:cloudR*2+'px',fontSize:clamp(cloudR*.21,9,24)+'px'})
 cloudEl.classList.toggle('compact',cloudR<55)
 const hub=$('#hub')
 Object.assign(hub.style,{left:cx+'px',top:cy+'px'})
 hub.style.setProperty('--sz',r*1.54+'px');hub.style.setProperty('--fs',clamp(r*.198,10,31)+'px')
 links=[]
 nodes.forEach((b,i)=>{
 let a=i*tau/n-Math.PI/2, x=rx*Math.cos(a),y=ry*Math.sin(a)
 let fs=clamp(sz*.23,12,16.5)
 if(n===12){
 const dx=[0,.503,.863,1,.863,.503,0,-.503,-.863,-1,-.863,-.503],dy=[-1,-.847,-.507,0,.507,.847,1,.847,.507,0,-.507,-.847]
 x=rx*dx[i];y=ry*dy[i]
 if(mobile||w<830||h<520){x=rx*[0,.57,.95,1,.95,.57,0,-.57,-.95,-1,-.95,-.57][i];y=ry*[-1,-.83,-.47,0,.47,.83,1,.83,.47,0,-.47,-.83][i]}
 }else{
 if(n===7){
 x=rx*[-.68,0,.68,-1,1,-.62,.62][i];y=ry*[-.72,-1,-.72,0,0,.81,.81][i]
 }else{
 const grid=mobile?(n===30?[4,4,4,2,2,2,4,4,4]:[4,3,2,3,4]):(n===30?[6,5,4,4,5,6]:[4,2,2,2,2,4])
 let row=0,col=i
 while(col>=grid[row]){col-=grid[row];row++}
 let cols=grid[row],dy=(2*row/(grid.length-1)-1)
 let dx=cols===2?[-1,1][col]:cols===4&&n===30&&!mobile?[-1,-.61,.61,1][col]:2*col/(cols-1)-1

 if(mobile&&n===16&&cols===3)dy*=1.23
 if(!mobile&&cols===5)dx*=.95
 if(mobile&&n===30&&cols===4)dx*=.99

 if(!mobile&&Math.abs(dy)===1)dx*=n===30?.93:.78
 if(!mobile&&cols===2&&Math.abs(dy)>.5)dx*=.88
 x=rx*dx;y=ry*dy*(1-(mobile?.02:.065)*dx*dx)
 fs=mobile?10:Math.min(14,w/(n>18?77:65),h/42)
 }
 }
 b.classList.toggle('compact',mobile&&packed)
  const px=center+x,py=cy+y
 x=px-cx
 b.style.left=px+'px';b.style.top=py+'px';b.style.setProperty('--sz',sz+'px');b.style.setProperty('--fs',Math.max(9.8,fs)+'px')
 let name=byId(b.dataset.id).name
 b.querySelector('strong').textContent=n>18||mobile?name.replace('Robotics Control','Robotics').replace('Warehouse Robotics','Warehouse').replace('Earth Observation','Earth').replace('Automotive Works','Automotive').replace('Drug Discovery','Discovery'):name
 const len=Math.hypot(x,y),bend0=Math.min(63,len*.176)
 const bend=cloudVisible?clearance(x,y,cloudX-cx,cloudR,bend0):bend0
 const bx=-y/len*bend,by=x/len*bend
 links.push({id:b.dataset.id,x,y,bx,by,px,py,idx:i,sz})
 })
 $('#scale').textContent=Math.round(zoom*100)+'%'
 base=document.createElement('canvas');base.width=cv.width;base.height=cv.height;const g=base.getContext('2d');g.scale(dpr,dpr)
 const rand=rnd(519)
 for(let i=0;i<w*h/540;i++){
 let X=rand()*w,Y=rand()*h,p=rand()**4
 if(p>.96)glow(g,X,Y,5,'#71b8ee40')
 circle(g,X,Y,.35+.72*p,'rgba(169,209,247,'+(.10+p*.59)+')')
 }
 glow(g,cx,cy,r*2.35,'#47ff7340')
 for(let j=0;j<4;j++){
 let v=[.67,.84,1,1.19][j]
 g.setLineDash(j%2?[2,6]:[])
 ring(g,center,cy,rx*v,ry*v,0,j===2?'#648eaa43':'#749abb32',.85)
 }
 g.setLineDash([])
 for(let j=0;j<2;j++)ring(g,center,cy,rx*.83,ry*.56,j?.38:-.38,'#769ac01d',.85)
 // Static paths, highlights and moving traffic share the same silhouette.
 routeMask=new Path2D()
 routeMask.rect(0,0,w,h)
 for(const [x,radius] of [[cx,r],[cloudX,cloudR],[beamX,linux?r:0]]){
 if(radius<=0)continue
 routeMask.moveTo(x+radius,cy)
 routeMask.arc(x,cy,radius,0,tau)
 routeMask.closePath()
 }
 g.save()
 g.clip(routeMask,'evenodd')
 for(let l of links)drawPath(g,l,false)
 g.restore()
 if(cloudVisible){
 glow(g,cloudX,cy,cloudR*2.6,'#3288ff32')
 ring(g,cloudX,cy,cloudR*1.13,cloudR*1.13,0,'#6aafff40')
 }
 for(let j=0;j<6;j++){
 let a=j*1.29
 ring(g,cx,cy,r*(1.22+.11*Math.cos(a)),r*(.48+.43*Math.sin(a)**2),a,'#98ffae40',.7)
 }
 glow(g,cx,cy,r*1.5,'#89ff7b70')
 const fill=g.createRadialGradient(cx,cy-r*.12,r*.34,cx,cy,r*1.03)
 for(let [off,col] of [[0,'#07181b'],[.55,'#0d3027'],[.8,'#19562e'],[.94,'#60bb3680'],[1,'#51b97a00']])fill.addColorStop(off,col)
 circle(g,cx,cy,r*1.03,fill)
 if(!core.length)core=[sphere(.6),sphere(2.8)]
 draw()
}
// A quadratic path projected onto its chord. Only increase the bend
// when the opposite destination would obscure a packet.
function clearance(dx,dy,offset,radius,bend){
 const len=Math.hypot(dx,dy),along=offset*dx/len,across=-offset*dy/len
 const limit=radius*1.15+5
 if(along<0||along>len||Math.abs(across)>limit+Math.abs(bend)*.5)return bend
 const side=across===0?Math.sign(bend):-Math.sign(across)
 let needed=0
 for(let i=1;i<60;i++){
 const u=i/60,d=u*len-along
 if(Math.abs(d)>=limit)continue
 needed=Math.max(needed,(Math.sqrt(limit*limit-d*d)-Math.abs(across))/(2*u*(1-u)))
 }
 return side*Math.max(needed,Math.abs(bend))
}
function pos(l,u){let v=2*u*(1-u);return [cx+l.x*u+l.bx*v,cy+l.y*u+l.by*v]}
function drawPath(g,l,hi){
 let p=g.createLinearGradient(cx,cy,l.px,l.py)
 p.addColorStop(0,hi?'#adff6d':'#8ed4ad88');p.addColorStop(1,hi?'#c7ffad':byId(l.id).c+'70')
 g.strokeStyle=p;g.lineWidth=hi?1.8:1;g.beginPath();g.moveTo(cx,cy);g.quadraticCurveTo(cx+l.x/2+l.bx,cy+l.y/2+l.by,l.px,l.py);g.stroke()
}
function comet(x,y,col,size=2.3){
 glow(ctx,x,y,size*5,col+'80');circle(ctx,x,y,size,col);circle(ctx,x,y,size*.55,'#ffffff')
}
function draw(){
 if(!base||view)return
 ctx.setTransform(1,0,0,1,0,0);ctx.clearRect(0,0,cv.width,cv.height);ctx.drawImage(base,0,0)
 ctx.setTransform(dpr,0,0,dpr,0,0)
 ctx.save()
 ctx.clip(routeMask,'evenodd')
 let hi=links.find(l=>l.id===hover)
 if(hi)drawPath(ctx,hi,true)
 if(cloudVisible)drawCloud()
 for(let l of links){
 let len=Math.hypot(l.x,l.y)
 for(const e of flights)if(e.worker===l.id&&(e.model==='flint'||linux&&e.model==='beam')){
 const beam=e.model==='beam',offset=beam?beamX-cx:0
 const path=beam?{...l,x:l.x-offset}:l
 if(beam)ctx.translate(offset,0)

 let u=(t-e.at)/(e.reply?2.72:2.15)
 if(u>=0&&u<1)packet(path,e.reply?u:1-u,e.reply?1:-1,e.reply?'#b1f968':'#66beff',Math.hypot(path.x,path.y))
 if(beam)ctx.translate(-offset,0)
 }
 }
 ctx.restore()
 // Composite the rotating local model last. The cloud is a DOM overlay.
 if(linux){
 ctx.save();ctx.translate(beamX,cy);circle(ctx,0,0,r,'#10213c')
 ctx.rotate(-t*.09);ctx.filter='hue-rotate(88deg)';ctx.drawImage(core[0],-1.35*r,-1.35*r,2.7*r,2.7*r)
 ctx.restore()
 }
 ctx.save();ctx.translate(cx,cy);ctx.globalCompositeOperation='lighter'
 for(let i=0;i<2;i++){
 ctx.save();ctx.rotate((i?-.93:.51)+t*(i?-.065:.095));ctx.globalAlpha=i?.45:.96;let s=r*(i?1.36:1.34);ctx.drawImage(core[i],-s,-s,2*s,2*s);ctx.restore()
 }
 for(let j=0;j<8;j++){
 ctx.save();ctx.rotate(j*.72+t*(j%2?.08:-.075));ctx.beginPath();ctx.ellipse(0,0,r*(.93+.009*j),r*(.79+j*.02),0,0,Math.PI*(1.2+j*.1));ctx.strokeStyle=j%2?'#b0ff7260':'#65ffb890';ctx.lineWidth=.75;ctx.stroke();ctx.restore()
 }
 ctx.restore()
 for(let j=0;j<7;j++){
 let a=j*1.29,u=t*(.37+j*.019)+j*2.41,dx=Math.cos(u)*r*(1.22+.11*Math.cos(a)),dy=Math.sin(u)*r*(.48+.43*Math.sin(a)**2)
 if(Math.hypot(dx,dy)>r*.88)comet(cx+dx*Math.cos(a)-dy*Math.sin(a),cy+dy*Math.cos(a)+dx*Math.sin(a),'#b3ff76',1.9)
 }

}
function boundary(radius,len,bend){
 let f=radius/len
 for(let i=0;i<3;i++)f=radius/Math.hypot(len,2*(1-f)*bend)
 return f
}
function packet(l,u,d,col,len){
 const a=cloudVisible?boundary(r*.98,len,Math.hypot(l.bx,l.by)):r*.98/len
 const b=1-(cloudVisible?boundary(l.sz*.46,len,Math.hypot(l.bx,l.by)):l.sz*.46/len)
 let v=a+(b-a)*u
 if(v<0||v>1)return
 let [x,y]=pos(l,v),[x1,y1]=pos(l,clamp(v-d*33/len,a,b))
 const grad=ctx.createLinearGradient(x1,y1,x,y);grad.addColorStop(0,col+'00');grad.addColorStop(1,col+'ee')
 ctx.beginPath();ctx.moveTo(x1,y1);ctx.lineTo(x,y);ctx.strokeStyle=grad;ctx.lineWidth=1.9;ctx.stroke();comet(x,y,col,2.85)
}
function frame(ms){
 let dt=Math.min((ms-stamp)*.001,.1)
 if(dt>.024){
 if(!paused&&!$('dialog').open&&!document.hidden){t=live?performance.now()/1000:(t+dt)%90;metrics()}
 if(live&&cloudVisible&&!policy?.config.enabled&&performance.now()/1000>drainUntil)syncCloud()
 if(!document.hidden&&!$('#workerView')&&!$('dialog').open&&(!paused||needsDraw)){
 if(!view)draw()
 if(view===1)paintYard()
 }
 stamp=ms;needsDraw=false
 }
 requestAnimationFrame(frame)
}
let needsDraw=true,cloudVisible=false,cloudX=0,cloudR=0,drainUntil=0
let railSample=-Infinity
const railPositions=new Map()
const hostedNames=new Map(cloudModels),isHosted=model=>hostedNames.has(model)
function syncCloud(){
 const show=!!policy?.config.enabled||(live&&performance.now()/1000<drainUntil)
 if(cloudVisible!==show){
 cloudVisible=show
 $('#cloudHub').hidden=!show
 layout()
 }
 needsDraw=true
}
function drawCloud(){
 const el=$('#cloudHub'),now=t,active=[],names=hostedNames
 if(live){
 for(const e of flights)if(isHosted(e.model)&&now>=e.at&&now-e.at<3)active.push(e)
 }
 const last=active.at(-1),small=el.classList.contains('compact')
 el.classList.toggle('busy',!!last)
 const count=cloudModels.reduce((sum,[id])=>sum+(observed[id]||0),0)
 const label=!policy?.config.enabled?'Finishing':live&&!feedUp?'Reconnecting':last?names.get(last.model):small?'On':live?(lastStats?count+' req · 5m':'Enabled'):count+' req · replay'
 const detail=el.querySelector('span')
 if(detail.textContent!==label)detail.textContent=label
 const hint=(last?(byId(last.worker)?.title||last.worker)+' · '+names.get(last.model)+' · ':'')+'View NVIDIA Cloud routes in Switchyard'
 if(el.title!==hint)el.title=hint
 if(!last)return
 const paths=new Map()
 if(performance.now()-railSample>250){
 railPositions.clear();railSample=performance.now()
 const top=cv.getBoundingClientRect().top,scale=displayScale()
 for(const row of $$('.item')){
 const box=row.getBoundingClientRect(),y=(box.y+box.height/2-top)/scale
 if(box.left/scale>=width-1&&y>85&&y<height-64)railPositions.set(row.dataset.id,y)
 }
 }
 // Route directly to the worker. For workers outside the selected group,
 // use the fleet rail as the endpoint instead of attributing it to a visible agent.
 for(const e of active){
 let route=paths.get(e.worker)
 if(!route){
 const l=links.find(v=>v.id===e.worker)
 const idx=ordered.findIndex(v=>v.id===e.worker)
 let px=l?.px??width+4,py=l?.py??height*(.23+.54*Math.max(idx,0)/ordered.length)
 if(!l){
 const row=railPositions.get(e.worker)
 py=row??py
 }
 const dx=px-cloudX,dy=py-cy,len=Math.hypot(dx,dy)
 if(len<1)continue
 const bend=clearance(dx,dy,cx-cloudX,r,Math.min(76,len*.18)*Math.sign(dy||1))
 const bx=cloudX+dx*.5-dy*bend/len,by=cy+dy*.5+dx*bend/len
 route={len,point:u=>[(1-u)**2*cloudX+2*u*(1-u)*bx+u*u*px,(1-u)**2*cy+2*u*(1-u)*by+u*u*py],a:boundary(cloudR*.98,len,bend),b:1-boundary((l?.sz??0)*.46,len,bend)}
 paths.set(e.worker,route)
 ctx.beginPath();ctx.moveTo(cloudX,cy);ctx.quadraticCurveTo(bx,by,px,py)
 ctx.lineWidth=1.45;ctx.strokeStyle='#76c9ff9a';ctx.stroke()
 }
 const {point,len,a,b}=route
 const u=(now-e.at)/3,v=a+(b-a)*(e.reply?u:1-u)
 const [x,y]=point(v),[x0,y0]=point(clamp(v+(e.reply?-1:1)*33/len,a,b))
 const color=e.reply?'#b1f968':'#66beff'
 const gradient=ctx.createLinearGradient(x0,y0,x,y)
 gradient.addColorStop(0,color+'00');gradient.addColorStop(1,color)
 ctx.beginPath();ctx.moveTo(x0,y0);ctx.lineTo(x,y);ctx.strokeStyle=gradient;ctx.lineWidth=2.3;ctx.stroke()
 comet(x,y,color,3.45)
 }
 ring(ctx,cloudX,cy,cloudR*(1.04+.09*Math.sin(t*4)),cloudR*(1.04+.09*Math.sin(t*4)),0,'#8acfff9c',1.3)
}
if(linux){
 const b=$('#hub').cloneNode(true);b.id='beamHub';b.querySelector('span').textContent='Beam';b.onclick=()=>tab(2)
 $('#universe').append(b);$('#grafana').href='/grafana/d/linux-swarm/linux-swarm-telemetry'
}
init()
