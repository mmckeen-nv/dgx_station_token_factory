'use strict';
const fs=require('fs'),path=require('path'),cp=require('child_process');
const work=path.join(require('os').homedir(),'work'),fleet=path.join(work,'windows-fleet-20261030'),root=path.join(work,'automotive-factory');
const folder=path.join(fleet,'workers/windows-01/workspace/deliverables/job-000000/automotive-factory');
const read=p=>JSON.parse(fs.readFileSync(p,'utf8').replace(/^\uFEFF/,''));
const save=(p,v)=>{fs.writeFileSync(p+'.tmp',JSON.stringify(v));fs.renameSync(p+'.tmp',p)};
let state,view,error='',timer,lastBrief=0;
const improvement=require('./improvement-loop.cjs'),crypto=require('crypto');
function productionConstraints(){
 if(!state?.plan)return null;
 const plan=state.plan,limits=view?.physicalBufferLimits||{};
 return {transporters:plan.transporters??4,declared_routes:(plan.floor.routes||[]).length,conveyors:(plan.conveyors||[]).length,transport_rule:'Edges without a conveyor use existing carriers on declared floor routes; destination capacity and item admission limits still apply.',stations:plan.network.nodes.map(n=>({id:n.id,effective_capacity:Math.min(n.buffer,limits[n.id]??n.buffer),inventory:Object.fromEntries(Object.entries(state.stock[n.id]||{}).filter(([,v])=>v)),input_limits:n.input_limits||{},recipe_batch_units:[...new Set(plan.network.recipes.filter(r=>r.node===n.id).map(r=>Object.values(r.input).reduce((a,b)=>a+b,0)))],completed_cycles:(state.cycles[n.id]||0)-(state.jobs[n.id]?1:0)}))};
}
function improvementTick(hold){
 const now=Date.now()/1000;let previous=null,receipt=null;
 try{previous=read(path.join(root,'improvement-loop-state.json'))}catch{}
 try{receipt=read(path.join(root,'improvement-loop-receipt.json'))}catch{}
 const hash=crypto.createHash('sha256');
 for(const name of ['automotive-plan.json','capacity-decision.json']){try{hash.update(fs.readFileSync(path.join(folder,name)))}catch{}}
 hash.update(JSON.stringify(state?.lastEdit||null));
 const observation=state&&view?{layout:state.layout,sim_second:state.time,shipped:state.shipped,dispatch_pace:view.vehicleSales?.dispatch_pace,finance:view.factoryFinance,last_edit:state.lastEdit,due_supplier_orders:(state.openPO||[]).filter(p=>p.remaining>0&&p.due<=state.time).length,raw_received:state.received,active_stations:(view.jobs||[]).map(j=>j.node),pending_experiment:view.pendingExperiment?.candidate_layout,production_constraints:productionConstraints()}:
 {commissioning:true,validation_error:error,operating_factory:false,instruction:'No operating baseline exists yet. Author or repair YOUR initial plan using installed schemas and local validation; publish a valid affordable plan. Do not request a live replay or wait for missing old work. All design and funding decisions remain yours.'};
 const next=improvement.advance(previous,{now,adjustment:hash.digest('hex'),paused:hold,receipt,observation});
 next.observed_at=now;save(path.join(root,'improvement-loop-state.json'),next);
 if(view)view.selfImprovementLoop={interval_seconds:120,paused:next.paused,last_adjustment_at:next.last_adjustment_at,next_due_at:next.next_due_at,pending_id:next.pending?.id||null,last_delivered_at:next.last_delivered_at||null,last_delivered_id:next.last_delivered_id||null};
}
function paused(){
 const drain=path.join(work,'autonomous-fleet-20261027/DRAIN');
 let permit={};try{permit=read(path.join(root,'resume.json'))}catch{}
 const held=['STOP','DRAIN'].some(x=>fs.existsSync(path.join(fleet,x)))||fs.existsSync(path.join(work,'autonomous-fleet-20261027/STOP'));
 const newDrain=fs.existsSync(drain)&&(!permit.authorized||Math.abs(fs.statSync(drain).mtimeMs-permit.drain_mtime_ms)>=1);
 return held||newDrain||!read(path.join(fleet,'deployment-state.json')).start_workers||Number(read(path.join(fleet,'control/windows-01.json')).until)>Date.now()/1000;
}
function feedback(){
 if(Date.now()-lastBrief<15000)return;lastBrief=Date.now();
 const file=path.join(fleet,'operator-feedback.json'),all=read(file);
 const snapshot=view?{revision:state.revision,layout:state.layout,time:state.time,orders:state.orders,shipped:state.shipped,active:view.jobs.map(j=>j.node),dispatch_pace:view.vehicleSales?.dispatch_pace,details:'Read the live API and diagnose tools for current inventory, recipes, transport, purchasing and finance.'}:null;
 all['windows-01']=fs.readFileSync(path.join(root,'worker-commission.txt'),'utf8')+'\n\nCURRENT AUTOMOTIVE HOST VALIDATION: '+(error||view?.warning||'valid')+'\nCURRENT AUTOMOTIVE PLANT: '+JSON.stringify(snapshot);
 if(snapshot&&!view.paused){
  const steer='LIVE FACTORY CONTROL\nCurrent observations; follow the factory assignment below. Full measurements are available through diagnose.cmd and the live API. Honor operator holds.\nHost validation: '+(error||view.warning||'valid')+'\nCurrent plant: ';
  const current={revision:state.revision,operatingUnits:view.operatingUnits,orders:state.orders,shipped:state.shipped,layout:state.layout,production_constraints:productionConstraints()};
  all['windows-01']=steer+JSON.stringify(current)+'\n\n[BACKGROUND FACTORY ASSIGNMENT]'+all['windows-01'];
 }
 save(file,all);
}
function playbackSeconds(hold){
 if(hold)return 6;
 const file=path.join(root,'playback-control.json');
 try{
  const c=read(file);
  if(c.mode!=='startup-fast-forward')return 6;
  const fundingBlocked=view?.factoryFinance?.available_to_spend===0&&(state?.openPO||[]).some(po=>po.remaining>0&&po.due<=state.time);
  const done=fundingBlocked||Date.now()/1000>=c.expires_at||(state&&state.time>=c.max_sim_time)||(state&&state.shipped>c.start_shipped);
  if(done){save(file,{...c,mode:'normal',restored_at:Date.now()/1000,reason:fundingBlocked?'supplier receipts blocked by reserve':state?.shipped>c.start_shipped?'shipment observed':'startup bound reached'});return 6;}
  return Math.min(600,Math.max(6,Math.floor(c.seconds_per_tick||6)));
 }catch{return 6;}
}
// Keep one writer for the plant while HTTP continues serving its last completed view.
let operations=Promise.resolve();
function serialize(operation){
 const result=operations.then(operation);
 operations=result.catch(()=>{});
 return result;
}
function runEngine(input){
 return new Promise((resolve,reject)=>{
  const child=cp.execFile('python3',[path.join(root,'engine.py')],{encoding:'utf8',timeout:8000,maxBuffer:20*1024*1024},(failure,stdout,stderr)=>{
   if(failure){reject(Error((stderr||failure.message).trim().split('\n').pop()));return;}
   try{resolve(JSON.parse(stdout));}catch(error){reject(error);}
  });
  child.stdin.on('error',error=>{if(error.code!=='EPIPE')reject(error);});
  child.stdin.end(JSON.stringify(input));
 });
}
async function step(){try{
 if(!state&&fs.existsSync(path.join(root,'live-state.json')))state=read(path.join(root,'live-state.json'));
 const hold=paused(),seconds=playbackSeconds(hold);
 const out=await runEngine({folder,state,paused:hold,seconds});
 state=out.state;view={...out.view,speed:seconds,playback_mode:seconds>6?'startup-fast-forward':'normal',paused:hold,warning:out.held||'',decision:null,action:null};error='';
 try{const d=read(path.join(folder,'decision.json'));if(d.control_revision===state.revision){view.decision=d.reason;view.action=d.intended_action}}catch{}
 try{const w=read(path.join(fleet,'status/windows-01.json'));view.worker={turn:w.turn,phase:w.phase,seen:w.heartbeat_at}}catch{}
 improvementTick(hold);save(path.join(root,'live-state.json'),state);save(path.join(root,'latest-view.json'),view);feedback();
 }catch(e){error=e.message.startsWith('FileNotFoundError:')?'Awaiting Hermes to publish automotive-plan.json in its automotive-factory output folder.':e.message;try{if(!state)improvementTick(paused());feedback()}catch{}}}
function start(){
 if(timer)return;
 let scheduled=false;
 function tick(){
  if(scheduled)return;
  scheduled=true;
  serialize(step).finally(()=>{scheduled=false;}).catch(e=>{error=e.message;});
 }
 timer=setInterval(tick,1000);timer.unref();tick();
}
async function handle(req,res,url,auth){
 if(url.pathname==='/result-preview.html'&&url.searchParams.get('agent')==='windows-01'){
 res.writeHead(200,{'Content-Type':'text/html','Cache-Control':'no-store'});res.end(fs.readFileSync(path.join(root,'automotive-live.html')));return true;}
 if(url.pathname!=='/api/factory-live')return false;
 const reply=(n,v)=>{res.writeHead(n,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify(v));return true};
 if(req.method==='POST'){
 if(!['http://'+req.headers.host,'https://'+req.headers.host].includes(req.headers.origin)||!await auth(req))return reply(403,{error:'Operator session required'});
 if(!state)return reply(409,{error:'Awaiting worker baseline'});
 let b='';for await(const q of req){b+=q;if(b.length>1024)return reply(413,{error:'Too large'})}let c;try{c=JSON.parse(b)}catch{return reply(400,{error:'Invalid JSON'})}
 return serialize(async()=>{
 if(c.revision!==state.revision)return reply(409,{error:'Revision changed'});
 if(c.operation==='customer_order'){
 let out;
 try{out=await runEngine({folder,state,operation:c.operation,revision:c.revision,model:c.model,color:c.color,quantity:c.quantity});}
 catch(e){return reply(400,{error:e.message});}
 state=out.state;view={...view,...out.view};save(path.join(root,'live-state.json'),state);lastBrief=0;feedback();return reply(200,{...view,order:out.order});
 }
 if(!state.plan.raw_materials[c.material]||![[c.demand,800],[c.supply,200],[c.absence,100]].every(([n,m])=>Number.isInteger(n)&&n>=0&&n<=m))return reply(400,{error:'Invalid controls'});
 state.controls={demand:c.demand,material:c.material,supply:c.supply,absence:c.absence};state.revision++;save(path.join(root,'live-state.json'),state);lastBrief=0;feedback();return reply(200,{...view,controls:state.controls,revision:state.revision});
 });
 }
 if(req.method!=='GET')return reply(405,{error:'Method not supported'});
 if(!view)return reply(200,{commissioning:true,error:error||'Awaiting agent-authored automotive plan'});
 return reply(200,{...view,warning:error||view.warning});
}
module.exports={start,handle};
