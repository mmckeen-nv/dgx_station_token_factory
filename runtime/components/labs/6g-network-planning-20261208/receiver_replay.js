function receiverReplay(plan,evidence,selectReceiver,scrub,range){
  const get=id=>document.getElementById(id);
  const history=plan.history;
  const picker=get('receiver'),chart=get('signalChart');
  function linkAt(step,receiver){
    if(receiver===null)return null;
    const row=history[step],tower=evidence.serving[step][receiver];
    const site=tower<0?-1:row.sites[tower];
    return {receiver,tower,site,mw:tower<0?0:row.mw[tower],paths:site<0?[]:evidence.paths[site][receiver]};
  }
  // Open on an actual handoff or recovery with visible propagation paths.
  let initial=null,best=-Infinity;
  for(let id=0;id<plan.receivers.length;id++){
    picker.add(new Option('Receiver '+String(id+1).padStart(3,'0'),String(id)));
    const [firstStep,last]=range();
    const end=linkAt(last,id);
    if(!end.paths.length)continue;
    const first=linkAt(firstStep,id), final=history[last],begin=history[firstStep];
    const poweredAtStart=first.tower>=0;
    const handoff=poweredAtStart&&first.tower!==end.tower;
    const improvement=poweredAtStart?Math.min(30,Math.max(0,final.dbm[id]-begin.dbm[id])):0;
    const score=Number(final.served[id])*200+Number(!begin.served[id])*100+
      Number(end.paths.some(p=>p.bounces.length))*50+Number(handoff)*40+improvement+Math.min(5,end.paths.length);
    if(score>best){initial=id;best=score}
  }
  if(initial===null && plan.receivers.length)initial=0;
  picker.onchange=()=>selectReceiver(picker.value===''?null:Number(picker.value));
  const dbm=db=>db.toFixed(1)+' dBm';
  let chartBounds=null;
  function drawHistory(step,receiver){
    const w=chart.clientWidth,h=chart.clientHeight,dpr=Math.min(devicePixelRatio||1,2);
    if(!w||!h)return;
    chart.width=Math.round(w*dpr);chart.height=Math.round(h*dpr);
    const ctx=chart.getContext('2d');ctx.scale(dpr,dpr);
    const [first,last]=range();
    const ys=history.slice(first,last+1).map((row,i)=>evidence.serving[first+i][receiver]<0?null:row.dbm[receiver]);
    const active=ys.filter(y=>y!==null);
    const lo=Math.floor((Math.min(plan.threshold,...active)-3)/10)*10;
    const hi=Math.ceil((Math.max(plan.threshold,...active)+3)/10)*10;
    const l=32,r=w-10,top=10,bottom=h-23;
    const x=i=>l+(r-l)*i/Math.max(1,last-first);
    const y=v=>top+(hi-v)/(hi-lo)*(bottom-top);
    chartBounds={left:l,right:r};
    ctx.font='10px system-ui';ctx.lineWidth=1;
    for(const level of [hi,lo]){
      ctx.fillStyle='#bfd0c9';ctx.fillText(String(level),1,y(level)+3);
      ctx.strokeStyle='#384a46';ctx.beginPath();ctx.moveTo(l,y(level));ctx.lineTo(r,y(level));ctx.stroke();
    }
    ctx.setLineDash([3,3]);ctx.strokeStyle='#ad9670';ctx.beginPath();ctx.moveTo(l,y(plan.threshold));ctx.lineTo(r,y(plan.threshold));ctx.stroke();ctx.setLineDash([]);
    ctx.beginPath();ctx.strokeStyle='#81dcbd';ctx.lineWidth=2;
    for(let i=0;i<ys.length;i++){
      if(ys[i]===null)continue;
      if(i && ys[i-1]!==null){ctx.lineTo(x(i),y(ys[i-1]));ctx.lineTo(x(i),y(ys[i]));}
      else ctx.moveTo(x(i),y(ys[i]));
    }
    ctx.stroke();
    for(let i=0;i<ys.length;i++){
      ctx.fillStyle=ys[i]===null?'#db907e':'#81dcbd';
      if(ys[i]===null)ctx.fillRect(x(i)-1,bottom+3,2,3);
      else{ctx.beginPath();ctx.arc(x(i),y(ys[i]),1.5,0,Math.PI*2);ctx.fill()}
    }
    ctx.strokeStyle='#f6f4dc';ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(x(step-first),top);ctx.lineTo(x(step-first),bottom+5);ctx.stroke();
    ctx.fillStyle='#f6f4dc';ctx.beginPath();ctx.arc(x(step-first),ys[step-first]===null?bottom+4:y(ys[step-first]),3.5,0,Math.PI*2);ctx.fill();
    ctx.fillStyle='#bfd0c9';ctx.fillText('Start',l,h-3);ctx.textAlign='right';ctx.fillText('Step '+(last-first),r,h-3);
  }
  chart.addEventListener('click',event=>{
    if(!chartBounds)return;
    const {left,right}=chartBounds;
    const fraction=Math.max(0,Math.min(1,(event.clientX-chart.getBoundingClientRect().left-left)/(right-left)));
    const [first,last]=range();
    scrub(first+Math.round(fraction*(last-first)));
  });
  function update(step,link){
    picker.value=link===null?'':String(link.receiver);
    get('signalBody').hidden=!link;get('receiverHint').hidden=!!link;
    if(!link){chartBounds=null;return}
    const {receiver,tower,site,mw,paths}=link,r=history[step],connected=tower>=0;
    const [first,last]=range();
    const startConnected=evidence.serving[first][receiver]>=0;
    get('rxSignal').textContent=connected?dbm(r.dbm[receiver]):'No path';
    get('rxStatus').textContent=r.served[receiver]?'Served':'Below target';
    get('rxStatus').dataset.served=String(r.served[receiver]);
    const difference=r.dbm[receiver]-history[first].dbm[receiver];
    get('rxDelta').textContent=startConnected&&connected
      ? (difference>0?'+':'')+difference.toFixed(1)+' dB from '+dbm(history[first].dbm[receiver])+' at start'
      : startConnected?'Start '+dbm(history[first].dbm[receiver]):'No signal at the starting deployment';
    get('rxTower').textContent=connected?'Tower '+(tower+1)+' · site '+(site+1):'—';
    get('rxTransmit').textContent=connected?mw+' mW':'—';
    get('rxSinr').textContent=connected?r.sinr[receiver].toFixed(1)+' dB':'—';
    get('rxRole').textContent=(plan.placement_study ? plan.placement_study.holdout_indices.includes(receiver) : receiver%5===0)?'Held-out street':'Search street';
    get('rxGate').textContent='Dashed line at '+plan.threshold+' dBm';
    get('rayCount').textContent=paths.length+' serving '+(paths.length===1?'path':'paths');
    get('rayDetails').hidden=!connected;
    get('noRays').hidden=connected;
    get('rayList').replaceChildren(...[...paths].sort((a,b)=>b.gain-a.gain).map(p=>{
      const row=document.createElement('li');
      const label=document.createElement('span'),amount=document.createElement('span');
      label.textContent=p.bounces.length===0?'Direct':p.bounces.length===1?'1 reflection':p.bounces.length+' reflections';
      label.className=p.bounces.length?'reflected':'direct';
      amount.textContent=dbm(10*Math.log10(mw*p.gain))+' · '+p.delay_ns.toFixed(0)+' ns';
      row.append(label,amount);return row;
    }));
    chart.setAttribute('aria-label','Receiver '+(receiver+1)+' signal history in dBm. Step '+(step-first)+' of '+(last-first)+', '+get('rxSignal').textContent);
    drawHistory(step,receiver);
  }
  return {initial,linkAt,update};
}
