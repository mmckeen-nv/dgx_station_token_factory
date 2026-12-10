'use strict';
const d=JSON.parse(document.getElementById('receipt').textContent),el=id=>document.getElementById(id),num=n=>new Intl.NumberFormat('en-US',{maximumFractionDigits:3}).format(n);
function text(id,v){el(id).textContent=v;}
function node(tag,value,cls){const n=document.createElement(tag);if(value!==undefined)n.textContent=value;if(cls)n.className=cls;return n;}
function timing(ms){if(ms===0)return '0 ms';if(ms<.001)return num(ms*1e6)+' ns';if(ms<1)return num(ms*1000)+' μs';return num(ms)+' ms';}
function pairs(values){el('summary').replaceChildren(...values.map(([k,v])=>{const line=node('div',undefined,'pair');line.append(node('dt',k),node('dd',v));return line;}));}
function switcher(labels,fn){const buttons=labels.map((label,i)=>{const b=node('button',label);b.onclick=()=>fn(i);el('switch').append(b);return b;});return i=>buttons.forEach((b,j)=>b.setAttribute('aria-pressed',String(i===j)));}
function sources(){for(const s of d.sources){const a=node('a',s.path);a.href=s.href;el('sources').append(a);}}
function cacheReplay(){
 text('meta',d.task+' / Recorded experiment');text('title','Cache replay');text('dek','Trace a lookup from the cache to the returned result. Select an attempt to compare its path and measured duration.');
 text('chartTitle','Execution path');text('chartMeta',d.runs.length+' recorded attempts');text('detailTitle','Recorded duration');
 const setSwitch=switcher(d.runs.map(r=>r.label),draw);
 function draw(i){
  const r=d.runs[i];setSwitch(i);const lane=node('div',undefined,'lane');
  const route=r.hit?'Reuse cache':r.recompute||r.result!=null||r.recovery!=null?'Compute':'Cache miss';
  [['LOOKUP','Read entry'],['DISPATCH',route],['OUTPUT','Return result']].forEach(([k,v],j)=>{if(j)lane.append(node('i',undefined,'wire'));const box=node('div',undefined,'pathNode '+(j===1?(r.hit?'hit':'hot'):''));box.append(node('small',k),node('b',v));lane.append(box);});
  const bars=node('div',undefined,'bars');const max=Math.max(...d.runs.map(x=>x.ms),.000001);
  d.runs.forEach((v,j)=>{const row=node('div',undefined,'bar'+(i===j?' active':'')),track=node('div',undefined,'track'),fill=node('div',undefined,'fill');fill.style.width=100*v.ms/max+'%';track.append(fill);row.append(node('span',v.label),track,node('span',timing(v.ms),'num'));bars.append(row);});
  el('scene').replaceChildren(lane,bars);text('sceneNote','Each bar is the elapsed time for one complete attempt.');
  text('big',timing(r.ms));text('biglabel',r.label);const items=[['Cache lookup',r.hit?'Hit':'Miss']];
  if(r.recompute!=null)items.push(['Recomputed',r.recompute?'Yes':'No']);
  if(r.recovery!=null)items.push(['Recovery time',timing(r.recovery)]);
  if(r.result!=null){items.push(['Returned value',r.result]);if(d.runs[0].result!=null)items.push(['Matches first result',r.result===d.runs[0].result?'Yes':'No']);}
  if(r.error)items.push(['Recorded error',r.error]);pairs(items);
 }
 const recoveryIndex=d.runs.findIndex(r=>['recover','recovery','after_corruption','new'].includes(r.key));
 draw(recoveryIndex<0?0:recoveryIndex);
 const hit=d.runs.find(r=>r.hit),recovered=d.runs[recoveryIndex];
 if(hit&&recovered&&hit!==recovered)text('dek','A cache hit took '+timing(hit.ms)+'. The recovery attempt took '+timing(recovered.ms)+'. Select an attempt to inspect the returned value.');
 text('lowerTitle','Run a cache benchmark');text('lowerNote','Compute a sum of squares in this browser, reuse the cached answer, then evict it and measure the rebuild. Each result shows the median of seven samples. Cached timing averages 20,000 lookups per sample.');
 const bar=node('div',undefined,'bench'),label=node('label','Workload '),select=node('select');
 for(const n of [25000,100000,200000])select.add(new Option(num(n)+' terms',n,n===100000,n===100000));
 label.append(select);const run=node('button','Run benchmark', 'action primary'),status=node('span','','detail');status.setAttribute('role','status');bar.append(label,run,status);
 const result=node('div',undefined,'localResult');el('lower').append(bar,result);
 run.onclick=async()=>{
  const n=Number(select.value);run.disabled=true;status.textContent='Measuring three attempts…';result.replaceChildren();
  try{
   const cache=new Map(),labels=['Cold compute','Cached lookup','After eviction'];
   const measurements=labels.map(()=>[]),answers=[];
   function compute(){let value=0;for(let j=1;j<=n;j++)value+=j*j;cache.set(n,value);return value;}
   for(let sample=0;sample<7;sample++){
    await new Promise(res=>setTimeout(res,12));cache.clear();
    let at=performance.now();answers[0]=compute();measurements[0].push(performance.now()-at);
    at=performance.now();let last;
    for(let j=0;j<20000;j++)last=cache.get(n);
    measurements[1].push((performance.now()-at)/20000);answers[1]=last;
    cache.delete(n);at=performance.now();answers[2]=compute();measurements[2].push(performance.now()-at);
   }
   const attempts=measurements.map((times,i)=>[labels[i],i===1?'Hit':'Miss',times.sort((a,b)=>a-b)[3],answers[i]]);
   const table=node('table');const head=node('tr');['Browser attempt','Lookup','Median time','Sum of squares'].forEach(v=>head.append(node('th',v)));table.append(head);
   attempts.forEach(([label,hit,ms,value])=>{const row=node('tr');[label,hit,ms===0?'Below timer resolution':timing(ms),num(value)].forEach(v=>row.append(node('td',v)));table.append(row);});
   result.append(table);status.textContent='Completed locally · '+num(n)+' terms';
  }finally{run.disabled=false;}
 };
}
function traversal(){
 text('meta',d.task+' / Run '+d.turn);text('title','Traversal inspector');text('dek','Reverse the cache scan and see which entries finish one observation step early. Each square is one position in the recorded traversal.');
 text('chartTitle','Cache census');text('chartMeta',d.count+' positions');text('detailTitle','Selected position');
 let reverse=true,pos=d.reverse[0]??0;const setSwitch=switcher(['Forward','Reversed'],i=>{reverse=Boolean(i);draw();});
 const grid=node('div',undefined,'positionGrid');grid.setAttribute('role','group');grid.setAttribute('aria-label','Traversal positions, use arrow keys to move');const cells=[];
 for(let j=0;j<d.count;j++){const b=node('button',undefined,'cell');b.onclick=()=>{pos=j;draw();};cells.push(b);grid.append(b);}
 grid.onkeydown=e=>{const step={ArrowRight:1,ArrowLeft:-1,ArrowDown:20,ArrowUp:-20}[e.key];if(!step)return;e.preventDefault();pos=Math.max(0,Math.min(d.count-1,pos+step));draw();cells[pos].focus();};
 const legend=node('div',undefined,'legend');for(const [cls,label] of [['early','Early'],['','Typical'],['censored','Not observed']]){const item=node('span');item.append(node('i',undefined,'sw '+cls),document.createTextNode(label));legend.append(item);}
 el('scene').append(grid,legend);text('sceneNote','Positions and registry ranks are zero-based. Select a square to inspect its measurement.');
 const next=node('button','Next early position →','action');next.onclick=()=>{const early=reverse?d.reverse:d.forward;pos=early.find(p=>p>pos)??early[0];draw();};el('asideActions').append(next);
 function draw(){
  setSwitch(reverse?1:0);const early=new Set(reverse?d.reverse:d.forward),cut=new Set(reverse?d.censoredReverse:d.censoredForward);
  cells.forEach((b,j)=>{const label=cut.has(j)?'Not observed':early.has(j)?'Early':'Typical';b.className='cell '+(cut.has(j)?'censored':early.has(j)?'early':'')+(j===pos?' sel':'');b.tabIndex=j===pos?0:-1;b.setAttribute('aria-label','Position '+j+', '+label);b.setAttribute('aria-pressed',String(j===pos));});
  text('big',String(pos).padStart(3,'0'));text('biglabel',reverse?'Reversed traversal':'Forward traversal');
  pairs([['Registry rank',reverse?d.count-1-pos:pos],['Observation',cut.has(pos)?'Not observed':early.has(pos)?'Early':'Typical'],['Census depth',cut.has(pos)?'—':early.has(pos)?d.early:d.usual],['Early positions',early.size+' / '+d.count]]);
 }
 text('lowerTitle','What changed when the scan reversed?');text('lowerNote','The worker recorded '+d.forward.length+' early entries in each direction. '+d.overlap+' registry entries were early in both. The reversed cell took '+num(d.elapsed)+' seconds.');
 draw();
}
sources();if(d.mode==='cache')cacheReplay();else traversal();
