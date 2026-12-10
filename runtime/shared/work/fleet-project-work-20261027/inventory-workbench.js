'use strict';
const data=JSON.parse(document.getElementById('receipt').textContent);
const el=id=>document.getElementById(id);
const fmt=(value,digits=0)=>new Intl.NumberFormat('en-US',{maximumFractionDigits:digits}).format(value);
const signed=value=>(value>0?'+':'')+fmt(value,1);
function text(id,value){el(id).textContent=value;}
function node(tag,value){const n=document.createElement(tag);if(value!==undefined)n.textContent=value;return n;}
function metric(value,label){const d=node('div');d.append(node('strong',value),node('span',label));return d;}
function table(headers,rows){
 const head=node('tr');for(const h of headers)head.append(node('th',h));el('thead').replaceChildren(head);
 el('tbody').replaceChildren(...rows.map(row=>{const tr=node('tr');row.forEach(v=>tr.append(node('td',v)));return tr;}));
}
for(const source of data.sources){const a=node('a',source.path);a.href=source.href;el('sources').append(a);}
const ink='#205942',lime='#8ca845',orange='#c3642e';
Chart.defaults.animation=false;Chart.defaults.font.family='system-ui,sans-serif';Chart.defaults.color='#53685b';
const xAxis={grid:{color:'#e5e9de'},ticks:{maxTicksLimit:6}};
let plot;
function chart(config){if(plot)plot.destroy();plot=new Chart(el('chart'),config);}
function simulateRule(version,point,lead,batch){
 const stocks=new Map(),demands=new Map(),incoming=new Map(),onOrder=new Map();
 const events=version.events,first=events[0][0],last=events.at(-1)[0];
 for(const [day,sku,kind,qty,order,filled,after] of events){
  if(!stocks.has(sku)&&after!=null)stocks.set(sku,kind==='arrival'?after-qty:after+(filled||0));
  if(kind==='demand'){
   if(!demands.has(day))demands.set(day,new Map());
   const forDay=demands.get(day);forDay.set(sku,(forDay.get(sku)||0)+order);
  }
 }
 let missing=0,total=0,closing=0;
 for(let day=first;day<=last;day++){
  for(const [sku,qty] of incoming.get(day)||[]){stocks.set(sku,stocks.get(sku)+qty);onOrder.set(sku,(onOrder.get(sku)||0)-qty);}
  for(const [sku,stock] of stocks){
   const demand=demands.get(day)?.get(sku)||0,filled=Math.min(stock,demand),left=stock-filled;
   total+=demand;missing+=demand-filled;closing+=left;stocks.set(sku,left);
   if(left+(onOrder.get(sku)||0)<=point){
    if(!incoming.has(day+lead))incoming.set(day+lead,[]);
    incoming.get(day+lead).push([sku,batch]);onOrder.set(sku,(onOrder.get(sku)||0)+batch);
   }
  }
 }
 return {missing,total,mean:closing/(last-first+1)};
}
function stockroom(){
 text('title','Stockroom replay');text('dek','Follow each stock item through demand, replenishment and shortages in the worker’s simulation.');
 text('leftTitle','Inventory floor');el('versionbox').hidden=false;
 const label=v=>v.expiry!=null?'Reservation expiry · '+v.expiry+' days':v.version===2?'Reservation pool · v2':'Ledger · v'+v.version;
 data.versions.forEach((v,i)=>el('version').add(new Option(label(v),i)));
 const eventNames={demand:'Customer demand',reorder:'Replenishment ordered',order:'Forecast order',arrival:'Stock received',reservation_cancel:'Reservation expired'};
 let curr,skus,days,series,byDay,focus,day,peak,shortages,timer,tiles;
 function stop(){clearInterval(timer);timer=null;text('play','▶ Replay');}
 function selectPolicy(index){
  stop();curr=data.versions[index];days=[...new Set(curr.events.map(r=>r[0]))].sort((a,b)=>a-b);
  skus=[...new Set(curr.events.map(r=>r[1]))].sort();byDay=new Map();peak=1;shortages=[];
  for(const row of curr.events){const key=row[0]+'|'+row[1];if(!byDay.has(key))byDay.set(key,[]);byDay.get(key).push(row);
   if(row[2]==='demand'&&row[4]>row[5])shortages.push({day:row[0],sku:row[1]});}
  series=new Map(skus.map(s=>{let last=null;const points=days.map(t=>{const events=byDay.get(t+'|'+s)||[];
   for(const r of events)if(r[6]!=null)last=r[6];
   const demand=events.filter(r=>r[2]==='demand');
   const point={x:t,y:last,request:demand.reduce((v,r)=>v+r[4],0),filled:demand.reduce((v,r)=>v+r[5],0),events};
   peak=Math.max(peak,last||0);return point;});return [s,points];}));
  const misses=curr.events.filter(r=>r[2]==='demand'&&r[4]>r[5]);
  const lost=misses.reduce((sum,r)=>sum+r[4]-r[5],0);
  text('dek',lost?fmt(lost)+' units went unfilled across '+new Set(misses.map(r=>r[0])).size+' days. Replay the stock movements or test a different reorder rule.':'This run fulfilled all recorded demand. Replay the stock movements or test a different reorder rule.');
  text('trial-result','');
  focus=skus.includes(focus)?focus:(shortages[0]?.sku||skus[0]);day=Math.max(0,Math.min(day??0,days.length-1));
  el('day').max=days.length-1;el('exception').disabled=!shortages.length;
  text('meta',data.task+' / '+days.length+' simulation days');text('leftMeta',skus.length+' SKUs');
  tiles=new Map();el('racks').replaceChildren();
  for(const s of skus){const b=node('button');b.className='rack';const id=node('span',s);id.className='id';const value=node('b');const slots=node('div');slots.className='slots';
   for(let j=0;j<8;j++)slots.append(node('i'));b.append(id,value,slots);b.onclick=()=>{stop();focus=s;draw();};tiles.set(s,{b,value,slots});el('racks').append(b);}
  draw();
 }
 function draw(){
  const at=days[day];el('day').value=day;text('daylabel','Day '+at+' / '+days.at(-1));
  for(const [s,t] of tiles){const pt=series.get(s)[day];t.b.setAttribute('aria-pressed',String(s===focus));t.b.setAttribute('aria-label',s+', '+(pt.y??'unknown')+' units on hand');
   t.b.classList.toggle('short',pt.request>pt.filled);t.value.textContent=pt.y??'—';Array.from(t.slots.children).forEach((n,j)=>n.classList.toggle('full',j<Math.ceil((pt.y||0)/peak*8)));}
  const points=series.get(focus),p=points[day];text('rightTitle',focus);text('rightMeta','Day '+at);text('big',p.y==null?'—':fmt(p.y));text('biglabel','units on hand at close');
  el('metrics').replaceChildren(metric(fmt(p.request),'Demand today'),metric(fmt(p.filled),'Fulfilled today'),metric(fmt(p.request-p.filled),'Unfilled today'));
  el('chart').setAttribute('aria-label',focus+' closing stock by day. Day '+at+': '+p.y+' units');
  chart({type:'line',data:{datasets:[{label:'Closing stock',data:points.map(v=>({x:v.x,y:v.y})),stepped:true,pointRadius:0,borderWidth:2,borderColor:ink,backgroundColor:'#dce6bb',fill:true},{type:'scatter',label:'Selected day',data:p.y==null?[]:[{x:at,y:p.y}],pointRadius:5,backgroundColor:orange,borderColor:'white',borderWidth:1,order:-1}]},options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false}},scales:{x:{...xAxis,type:'linear',title:{display:true,text:'Simulation day'}},y:{beginAtZero:true,ticks:{maxTicksLimit:4},grid:{color:'#e4e8de'}}}}});
  text('tabletitle','Movement journal');text('tablesub',focus+' / Day '+at);
  text('tablenote',p.request>p.filled?(p.request-p.filled)+' units of demand went unfilled on this day.':'Events in the order recorded by the worker.');
  table(['Event','Quantity','Recorded outcome'],p.events.length?p.events.map(r=>[eventNames[r[2]],fmt(r[2]==='demand'?r[4]:r[3])+' units',r[2]==='demand'?fmt(r[5])+' fulfilled · '+fmt(r[4]-r[5])+' unfilled':r[7]!=null?'Due day '+r[7]:r[6]!=null?fmt(r[6])+' on hand':'Released by expiry']):[['No recorded movement','—','—']]);
 }
 el('trial').hidden=false;
 el('run-trial').onclick=()=>{
  const params=['point','lead','batch'].map(k=>el(k).valueAsNumber);
  if(!['point','lead','batch'].every(k=>el(k).reportValidity())||!params.every(Number.isInteger))return;
  const s=simulateRule(curr,...params);
  const actual=curr.events.reduce((sum,r)=>sum+(r[2]==='demand'?r[4]-r[5]:0),0);
  const m=node('div');m.className='metrics';
  m.append(metric(fmt(s.missing),'Unfilled units in trial'),metric(fmt(actual),'Unfilled in recorded run'),metric(fmt(s.mean,1),'Mean total closing stock'));
  const n=node('p','Simulated '+fmt(s.total)+' units of demand across '+skus.length+' stock items.');n.className='note';el('trial-result').replaceChildren(m,n);
 };
 for(const id of ['point','lead','batch'])el(id).oninput=()=>text('trial-result','');
 el('version').onchange=e=>selectPolicy(Number(e.target.value));
 el('day').oninput=e=>{stop();day=Number(e.target.value);draw();};
 el('play').onclick=()=>{if(timer){stop();return;}if(day===days.length-1)day=0;text('play','Ⅱ Pause');draw();timer=setInterval(()=>{if(day>=days.length-1){stop();return;}day++;draw();},620);};
 el('exception').onclick=()=>{stop();const pos=shortages.find(e=>e.day>days[day])||shortages[0];if(pos){focus=pos.sku;day=days.indexOf(pos.day);draw();}};
 document.addEventListener('visibilitychange',()=>{if(document.hidden)stop();});selectPolicy(0);
}
function policyTrials(){
 el('stock').hidden=true;el('policy').hidden=false;
 text('meta',data.task+' / Study '+data.study);text('title','Demand stress test');
 text('dek','See when the adaptive reservation policy activated and how its cost compared with the fixed policy.');
 text('leftTitle','Policy activations');text('leftMeta',data.scenarios+' paired scenarios');
 const buttons=data.levels.map((v,i)=>{const b=node('button');b.className='case';b.append(node('strong',fmt((v.scale-1)*100,2)+'%'));b.onclick=()=>select(i);el('cases').append(b);return b;});
 function select(i){
  const d=data.levels[i];buttons.forEach((b,j)=>b.setAttribute('aria-pressed',String(i===j)));
  text('fires',d.fired+' / '+d.runs);text('fireline','runs activated the trigger at '+fmt((d.scale-1)*100,2)+'% excess demand.');
  el('dots').replaceChildren(...Array.from({length:d.runs},(_,j)=>{const n=node('i');if(j<d.fired)n.className='lit';return n;}));
  text('rightTitle','Cost difference');text('rightMeta','Adaptive − fixed');text('big',signed(d.cost));text('biglabel','mean cost units per 360-day run · lower favors adaptive');
  el('metrics').replaceChildren(metric(signed(d.lo),'95% CI lower'),metric(signed(d.hi),'95% CI upper'),metric(fmt(d.runs),'Paired runs'));
  el('chart').setAttribute('aria-label','Mean '+signed(d.cost)+' with interval '+signed(d.lo)+' to '+signed(d.hi));
  const min=Math.min(0,d.lo),max=Math.max(0,d.hi),pad=(max-min)*.12||1;
  chart({type:'scatter',data:{datasets:[{label:'95% interval',data:[{x:d.lo,y:0},{x:d.hi,y:0}],showLine:true,borderColor:ink,borderWidth:5,pointStyle:'line',pointRotation:90,pointRadius:8},{label:'Mean difference',data:[{x:d.cost,y:0}],pointRadius:8,borderColor:'#fff',borderWidth:2,backgroundColor:orange,order:-1},{label:'Equal cost',data:[{x:0,y:-.5},{x:0,y:.5}],showLine:true,pointRadius:0,borderColor:'#67786c',borderDash:[3,4]}]},options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false}},scales:{x:{...xAxis,type:'linear',min:min-pad,max:max+pad,ticks:{maxTicksLimit:5,callback:v=>fmt(v,0)},title:{display:true,text:'Cost difference · 95% confidence interval'}},y:{display:false,min:-.6,max:.6}}}});
 }
 text('tabletitle','Decision gates');text('tablesub','Recorded verdict · '+data.gates.verdict);
 text('tablenote','The worker evaluated the pooled result against three pre-registered thresholds.');
 const rule=data.gates,at=r=>data.levels.find(x=>Math.abs(x.scale-r)<.00001);
 table(['Criterion','Observed','Result'],[
 ['Mean difference at +1% demand ≤ 0',signed(at(1.01)?.cost),rule.gate_A_pooled_1_01x_le0??rule['gate_A_pooled_1.01x_le0']],
 ['Upper confidence limit at +1% demand < +40',signed(rule.gate_B_ci_hi_value),rule.gate_B_ci_hi_excludes_plus40],
 ['Mean difference at +2% demand ≤ −500',signed(at(1.02)?.cost),rule['gate_C_pooled_1.02x_le_minus500']]].map(([a,b,c])=>[a,b,c===true?'Pass':c===false?'Fail':'Unreported']));
 const i=data.levels.findIndex(l=>Math.abs(l.scale-1.02)<.00001);select(i<0?0:i);
}
if(data.mode==='stock')stockroom();else policyTrials();
