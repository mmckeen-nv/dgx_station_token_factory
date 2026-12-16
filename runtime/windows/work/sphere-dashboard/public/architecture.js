(()=>{'use strict';
 const stage=document.getElementById('universe'),nav=document.getElementById('scene-navigation');if(!stage||!nav)return;
 const button=document.createElement('button');button.id='architecture-view-toggle';button.textContent='Architecture';button.setAttribute('aria-pressed','false');nav.append(button);
 const monitoring=document.createElement('button');monitoring.type='button';monitoring.id='station-grafana-button';monitoring.className=button.className;monitoring.textContent='Grafana';monitoring.setAttribute('aria-label','Open Windows Station Grafana');monitoring.onpointerdown=e=>e.stopPropagation();monitoring.onclick=()=>{const url=new URL('/grafana/d/windows-swarm/windows-station-swarm-telemetry',location.href);
 if(location.protocol==='http:' && !localStation()){
  url.protocol='https:';
  url.port=document.querySelector('meta[name="operator-port"]')?.content || '24400';
 }
 location.assign(url.href)};nav.append(monitoring);

 const world=document.createElement('section');world.id='architecture-world';world.hidden=true;world.tabIndex=-1;world.setAttribute('aria-label','Software and hardware architecture');
 world.innerHTML=`<div class="arch-status"><span class="arch-status-dot" aria-hidden="true"></span><span id="arch-live">Waiting for routing telemetry</span></div><div class="arch-drawing"><svg viewBox="0 0 1440 790" preserveAspectRatio="xMidYMin meet" role="group" aria-labelledby="arch-title arch-description"><title id="arch-title">Token Factory software and hardware architecture</title><desc id="arch-description">Thirty independent workers: eighteen OpenShell sandboxes, six Ubuntu desktops and six Windows desktops. NVIDIA Switchyard routes local-first to Muse-Glimmer or distributed Beam, with optional NVIDIA Cloud escalation and overflow. Beam's two tensor-parallel ranks communicate through ConnectX-8 SuperNICs.</desc><defs><pattern id="arch-grid" width="32" height="32" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r=".65" fill="#8ba6bd" opacity=".1"/></pattern><filter id="arch-glow" x="-150%" y="-150%" width="400%" height="400%"><feGaussianBlur stdDeviation="4"/></filter><linearGradient id="arch-card" x2="0" y2="1"><stop stop-color="#142331"/><stop offset="1" stop-color="#0d1722"/></linearGradient></defs><rect width="1440" height="790" fill="url(#arch-grid)"/><g class="arch-wires"></g><g class="arch-packets" aria-hidden="true"></g><g class="arch-nodes"></g></svg></div><div class="arch-legend" aria-label="Request colors"><span style="--c:#76d640">Incoming request</span><span style="--c:#59b5ff">Local primary</span><span style="--c:#f4d15e">Beam routing</span><span style="--c:#ff5b6c">Escalation</span><span style="--c:#ff994b">Cloud overflow</span><span style="--c:#ee83dd">Capability match</span></div><aside class="arch-inspector" hidden aria-label="Component details"><div><strong id="arch-detail-title"></strong><p id="arch-detail-copy"></p></div><button type="button" aria-label="Close component details">×</button></aside>`;stage.append(world);
 const svg=world.querySelector('svg'),NS='http://www.w3.org/2000/svg',nodes=world.querySelector('.arch-nodes'),wires=world.querySelector('.arch-wires'),packets=world.querySelector('.arch-packets');
 const make=(tag,attrs={},text)=>{const e=document.createElementNS(NS,tag);for(const[k,v]of Object.entries(attrs))e.setAttribute(k,v);if(text!==undefined)e.textContent=text;return e;};
 let cloudVisible=window.ExternalInferenceUI?.isEnabled()===true;
 let localRouterCopy='Starts local requests on Muse-Glimmer. Observed tool, response or validation failures escalate to Beam; subsequent steps return to Muse. Context and availability guards remain active.';
 const details={
  workers:['30 independent workers','18 OpenShell sandbox workers, six Ubuntu VMs and six Windows VMs. Hermes, OpenCode and OpenClaw execute independent tasks; the VM workers use Hermes with desktop control. Each VM has 16 GiB of system RAM.'],
  router:['NVIDIA Switchyard','Routes requests by model capability, task difficulty and available capacity. Muse-Glimmer is the local primary; Beam provides a stronger local tier. Enabled NVIDIA Cloud endpoints provide additional capabilities, escalation and overflow. Vision requires a compatible model.'],
  station1:['DGX Station 1','Hosts Muse-Glimmer, Beam tensor-parallel rank 0, the 18 sandbox workers, three Ubuntu VMs and the control and web services. Colocated workloads share GPU and system memory.'],
  station2:['DGX Station 2','Hosts Beam tensor-parallel rank 1, three Ubuntu VMs and all six Windows VMs. Its Beam rank participates in the same distributed inference service as Station 1.'],
  flint:['Muse-Glimmer · 29.6B','The local primary model uses vLLM and NVFP4 with tensor parallelism 1. Configured for 128K context and 30 request slots. Actual simultaneous capacity depends on request length and available KV cache.'],
  beam0:['Beam · 501B total / 23B active','One NVFP4 vLLM service spans both stations with tensor parallelism 2. It is configured for 128K context and 10 shared request slots. Both ranks participate in each request; these are not two independent endpoints.'],
  beam1:['Beam · tensor-parallel rank 1','The second rank of the same distributed Beam service. The two ranks synchronize over the inter-station fabric; context and request-slot limits apply to the shared service.'],
  nic0:['ConnectX-8 SuperNIC · Station 1','The Station 1 fabric interface for high-speed communication with Station 2. The cyan link represents physical inter-station connectivity, distinct from request-routing animations.'],
  nic1:['ConnectX-8 SuperNIC · Station 2','The Station 2 fabric interface. Beam uses the inter-station connection for tensor-parallel communication and coordinated model execution.'],
  cloud:['NVIDIA Cloud','Optional inference through authenticated, server-side endpoints. Only enabled and available models receive routed requests. Provider context limits and rate limits still apply. Credentials stay on the server.']
 };
 function card(id,x,y,w,h,title,lines,accent='#8ba8bf',small=false){
  const g=make('g',{class:'arch-node'+(small?' compact':''),transform:`translate(${x} ${y})`,tabindex:'0',role:'button','aria-label':details[id]?.[0]||title,'aria-expanded':'false','data-node':id});
  g.append(make('rect',{width:w,height:h,rx:12,fill:'url(#arch-card)',stroke:accent+'50'}),make('rect',{x:0,y:18,width:3,height:22,rx:1.5,fill:accent,opacity:.85}),make('text',{x:w/2,y:small?27:34,'text-anchor':'middle',class:'arch-node-title',fill:accent},title));
  lines.forEach((line,i)=>g.append(make('text',{x:w/2,y:(small?50:62)+i*23,'text-anchor':'middle',class:'arch-node-copy'},line)));
  g.append(make('title',{},details[id]?.[1]||title));g.addEventListener('click',()=>select(id));g.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select(id);}});nodes.append(g);return g;
 }
 const inspector=world.querySelector('.arch-inspector');
 function clearSelection(){for(const n of nodes.querySelectorAll('.arch-node')){n.classList.remove('selected');n.setAttribute('aria-expanded','false');}inspector.hidden=true;}
 function select(id){const detail=id==='router'&&!cloudVisible?['NVIDIA Switchyard',localRouterCopy]:details[id];if(!detail)return;for(const n of nodes.querySelectorAll('.arch-node')){n.classList.toggle('selected',n.dataset.node===id);n.setAttribute('aria-expanded',String(n.dataset.node===id));}world.querySelector('#arch-detail-title').textContent=detail[0];world.querySelector('#arch-detail-copy').textContent=detail[1];inspector.hidden=false;window.OrbitalMotion?.noteInteraction();}
 inspector.querySelector('button').onclick=()=>{const selected=nodes.querySelector('.selected');clearSelection();selected?.focus();};
 function label(x,y,text){const n=make('text',{x,y,class:'arch-layer-label'},text);nodes.append(n);return n;}
 label(30,49,'01 / WORKERS');label(30,242,'02 / ROUTING');label(30,400,'03 / LOCAL COMPUTE');label(950,400,'OPTIONAL / NVIDIA CLOUD').classList.add('arch-external');
 card('workers',360,26,720,118,'30 Workers',['OpenShell Sandbox Fleet · VM desktops','Hermes · OpenCode · OpenClaw'],'#b5cfe3');
 nodes.append(make('text',{x:720,y:172,'text-anchor':'middle',class:'arch-allocation'},'18 sandboxes  ·  6 Ubuntu desktops  ·  6 Windows desktops'));
 const router=card('router',240,220,960,132,'NVIDIA Switchyard',['Local-first inference orchestration','Capability matching · difficulty escalation · capacity-aware overflow'],'#76b900');
 nodes.append(make('text',{x:720,y:379,'text-anchor':'middle',class:'arch-policy-order'},'Muse-Glimmer  →  Beam  →  Enabled NVIDIA Cloud endpoints'));
 card('station1',30,425,430,325,'DGX Station 1',['GB300 · local inference + orchestration'],'#9eb8cd');
 card('station2',490,425,430,325,'DGX Station 2',['GB300 · distributed inference + desktops'],'#9eb8cd');
 card('flint',50,515,390,62,'Muse-Glimmer',['29.6B · NVFP4 · 128K context · 30 slots'],'#59b5ff',true);
 // This annotation explains the shared service; it is not another endpoint.
 nodes.append(make('text',{x:705,y:540,'text-anchor':'middle',class:'arch-service-title'},'One distributed Beam service'));
 nodes.append(make('text',{x:705,y:565,'text-anchor':'middle',class:'arch-node-copy arch-service-copy'},'128K context · 10 shared request slots'));
 card('beam0',50,595,390,64,'Beam · rank 0',['501B total / 23B active · NVFP4 · TP2'],'#f4d15e',true);
 card('beam1',510,595,390,64,'Beam · rank 1',['501B total / 23B active · NVFP4 · TP2'],'#f4d15e',true);
 card('nic0',50,683,390,52,'ConnectX-8 SuperNIC',['High-speed fabric'],'#73c7c5',true);
 card('nic1',510,683,390,52,'ConnectX-8 SuperNIC',['Tensor-parallel communication'],'#73c7c5',true);
 nodes.append(make('path',{d:'M245 659 L245 683 M440 709 L510 709 M705 683 L705 659',fill:'none',stroke:'#73c7c5','stroke-width':1.5,'vector-effect':'non-scaling-stroke',opacity:.8,'aria-hidden':'true'}));
 nodes.append(make('path',{d:'M466 705 L462 709 L466 713 M484 705 L488 709 L484 713',fill:'none',stroke:'#73c7c5','stroke-width':1.25,'vector-effect':'non-scaling-stroke',opacity:.85,'aria-hidden':'true'}));
 for(const id of ['nic0','nic1']){const n=nodes.querySelector('[data-node='+id+']');n.querySelector('.arch-node-title').setAttribute('y','23');n.querySelector('.arch-node-copy').setAttribute('y','43');}
 for(const id of ['workers','router']){const n=nodes.querySelector('[data-node='+id+']');n.querySelector('.arch-node-title').setAttribute('y',id==='workers'?'39':'42');n.querySelectorAll('.arch-node-copy').forEach((t,i)=>t.setAttribute('y',String((id==='workers'?70:76)+i*24)));}
 card('cloud',950,425,460,325,'NVIDIA Cloud',['Policy-controlled external inference'],'#b6a6d8').classList.add('arch-external');
 const catalog=window.ModelCatalog||{};
 for(const [i,key]of ['glm','gpt_oss','kimi','deepseek','nemotron'].entries()){
  const model=catalog[key]||{name:{glm:'GLM 5.3',gpt_oss:'GPT-OSS 120B',kimi:'Kimi K2.6',deepseek:'DeepSeek V4 Pro',nemotron:'Nemotron 3 Ultra'}[key]};
  nodes.append(make('text',{x:982,y:523+i*33,class:'arch-cloud-model arch-external'},model.name));
  if(model.total)nodes.append(make('text',{x:1378,y:523+i*33,'text-anchor':'end',class:'arch-cloud-parameters arch-external'},model.total));
 }
 const cloudState=make('text',{x:1180,y:715,'text-anchor':'middle',class:'arch-cloud-state arch-external'},'Waiting for routing policy');nodes.append(cloudState);
 const localGroup=make('g',{class:'arch-local-compute'});nodes.append(localGroup);
 for(const id of ['station1','station2','flint','beam0','beam1','nic0','nic1'])localGroup.append(nodes.querySelector('[data-node='+id+']'));
 for(const n of nodes.querySelectorAll('.arch-service-title,.arch-service-copy,path'))localGroup.append(n);
 for(const n of world.querySelectorAll('.arch-legend span'))if(n.textContent==='Cloud overflow')n.classList.add('arch-external');

 function applyRegistry(data){
  if(!['spark','windows-dgx-station'].includes(data?.deployment))return;
  const primary=data.flint,secondary=data.beam;
  const describe=(id,title,lines)=>{const n=nodes.querySelector('[data-node='+id+']');if(!n)return;n.querySelector('.arch-node-title').textContent=title;n.querySelectorAll('.arch-node-copy').forEach((x,i)=>x.textContent=lines[i]||'');n.setAttribute('aria-label',title);n.querySelector('title').textContent=lines.join('. ');};
  localRouterCopy='Switchyard Stage reads recent tool outcomes for difficulty escalation. The deployment admission policy uses measured TTFT, latency, queue depth and cache pressure. External inference and overflow obey their operator switches. ' + (secondary.configured?'Both local models share the GB300 GPU.':primary.name+' serves local requests on the GB300 GPU.');
  if(data.router.mode==='local-passthrough')localRouterCopy='Switchyard forwards local requests to '+primary.name+'. One model is available.';
  details.workers=['30 independent workers','Hermes, OpenCode and OpenClaw run in isolated workspaces in one dedicated WSL environment.'];
  details.station1=['DGX Station','NVIDIA Switchyard runs on native Windows. vLLM inference, constellation and isolated CPU workers run in WSL2 on this Station.'];
  details.flint=[primary.name,`${primary.total} parameters · ${primary.dtype||'NVFP4'} · ${primary.context||'Unknown'} context tokens. Identity is read from installed model metadata.`];
  details.router=['NVIDIA Switchyard',localRouterCopy];
  describe('workers','30 Workers',['Isolated workspaces · dedicated WSL','Hermes · OpenCode · OpenClaw']);
  world.querySelector('.arch-allocation').textContent='CPU workloads + vLLM in WSL2 · Switchyard on Windows';
  describe('station1','DGX Station',['Windows on ARM · local inference + orchestration']);
  describe('flint',primary.name,[`${primary.total} · ${primary.dtype||'NVFP4'} · ${primary.context||'—'} context tokens`]);
  describe('router','NVIDIA Switchyard',['Local inference orchestration',data.router.mode==='local-passthrough'?'Pass-through · one local destination':'Configured local routing']);
  world.querySelector('.arch-policy-order').textContent=data.models.map(m=>m.name).join('  ·  ');
  svg.querySelector('desc').textContent='Thirty isolated local workers use NVIDIA Switchyard for inference on DGX Station with '+data.models.map(m=>m.name).join(', ')+'.';
  for(const id of ['station2','beam1','nic0','nic1'])nodes.querySelector('[data-node='+id+']').style.display='none';
  for(const n of localGroup.querySelectorAll('.arch-service-title,.arch-service-copy,path'))n.style.display='none';
  const station=nodes.querySelector('[data-node=station1]');station.querySelector('rect').setAttribute('width','890');station.querySelectorAll('text').forEach(x=>x.setAttribute('x','445'));
  nodes.querySelector('[data-node=flint]').setAttribute('transform','translate(280 535)');
  const second=nodes.querySelector('[data-node=beam0]');second.style.display=secondary.configured?'':'none';second.setAttribute('transform','translate(280 625)');
  describe('beam0',secondary.name,[`${secondary.total} · NVFP4 · ${secondary.context||'—'} context tokens`]);details.beam0=[secondary.name,'Second independent local vLLM endpoint on the same GB300 GPU; assigned workers route through NVIDIA Switchyard.'];
  for(const i of [3,4,5])world.querySelectorAll('.arch-legend span')[i].hidden=true;
  const legend=world.querySelectorAll('.arch-legend span');legend[2].hidden=!secondary.configured;legend[2].textContent=secondary.name+' routing';
 }
 addEventListener('model-registry-change',e=>applyRegistry(e.detail));
 addEventListener('fleet-provider-registry',({detail})=>{
  const rows=detail.models;
  nodes.querySelectorAll('.arch-cloud-model').forEach((el,i)=>{el.textContent=rows[i]?.label||rows[i]?.id||'';});
  nodes.querySelectorAll('.arch-cloud-parameters').forEach((el,i)=>{el.textContent=rows[i]?.context_window?Math.round(rows[i].context_window/1024)+'K context':'';});
  if(detail.provider_preset==='custom'){
   const label=nodes.querySelector('[data-node="cloud"] .arch-node-title')||nodes.querySelector('[data-node="cloud"] text');
   if(label)label.textContent='Inference provider';
  }
 });
 function applyCloudVisibility(){
  cloudVisible=window.ExternalInferenceUI?.isEnabled()===true;
  for(const n of world.querySelectorAll('.arch-external'))n.setAttribute('aria-hidden',String(!cloudVisible));
  world.querySelector('[data-node=cloud]').setAttribute('tabindex',cloudVisible?'0':'-1');
  localGroup.setAttribute('transform',cloudVisible?'translate(0 0)':'translate(245 0)');
  world.querySelector('.arch-policy-order').textContent=cloudVisible?'Muse-Glimmer  →  Beam  →  Enabled NVIDIA Cloud endpoints':'Muse-Glimmer  →  Beam';
  router.querySelectorAll('.arch-node-copy')[1].textContent=cloudVisible?'Capability matching · difficulty escalation · capacity-aware overflow':'Muse first · Beam for observed failures and recovery';
  router.querySelector('title').textContent=cloudVisible?details.router[1]:localRouterCopy;
  svg.querySelector('desc').textContent=cloudVisible?"Thirty independent workers: eighteen OpenShell sandboxes, six Ubuntu desktops and six Windows desktops. NVIDIA Switchyard routes local-first to Muse-Glimmer or distributed Beam, with optional NVIDIA Cloud escalation and overflow. Beam's two tensor-parallel ranks communicate through ConnectX-8 SuperNICs.":"Thirty independent workers use NVIDIA Switchyard for local inference through Muse-Glimmer and Beam. Beam spans two DGX Stations connected through ConnectX-8 SuperNICs.";
  applyRegistry(window.ActiveModelRegistry);
  if(!cloudVisible&&nodes.querySelector('[data-node=cloud].selected'))clearSelection();
  if(nodes.querySelector('[data-node=router].selected'))select('router');
 }
 addEventListener('external-inference-visibility',applyCloudVisibility);applyCloudVisibility();
 let opened=false,busy=false,lastGood=0;
 // The architecture view is a static reference diagram; telemetry still updates.
 const reduced=()=>true;
 async function show(next){if(busy||opened===next)return;busy=true;window.OrbitalMotion?.noteInteraction();if(next){await window.SwitchyardUI?.close();await window.CloudUI?.close();}const fade=document.createElement('div');fade.className='arch-transition';stage.append(fade);try{if(!reduced())await fade.animate([{opacity:0},{opacity:1}],{duration:90,fill:'forwards'}).finished;opened=next;clearSelection();world.hidden=!next;document.body.classList.toggle('architecture-focused',next);button.textContent=next?'Return to Station View':'Architecture';button.setAttribute('aria-pressed',String(next));for(const n of document.querySelectorAll('#windows,#core,.orbit-controls'))n.inert=next;history.replaceState(null,'',location.pathname+location.search+(next?'#architecture':''));if(next)world.focus({preventScroll:true});packets.replaceChildren();if(!reduced())await fade.animate([{opacity:1},{opacity:0}],{duration:90,fill:'forwards'}).finished;}finally{fade.remove();busy=false;}}
 window.ArchitectureUI={isOpen:()=>opened,close:()=>show(false)};button.onclick=()=>show(!opened);
 for(const id of ['cloud-view-toggle','switchyard-view-toggle']){const b=document.getElementById(id),old=b.onclick;b.onclick=async e=>{if(opened)await show(false);return old?.call(b,e);};}
 world.addEventListener('pointerdown',e=>e.stopPropagation());world.addEventListener('wheel',e=>e.stopPropagation(),{passive:true});world.addEventListener('keydown',e=>{if(e.key!=='Escape')e.stopPropagation();});addEventListener('keydown',e=>{if(opened&&e.key==='Escape'){if(!inspector.hidden)clearSelection();else show(false);}});
 // Only status labels refresh. This view does not animate observed requests.
 addEventListener('switchyard-observed-batch',({detail:d})=>{
  lastGood=Date.now();world.dataset.telemetry=d.streamReady?'live':'waiting';
  world.querySelector('#arch-live').textContent=d.streamReady?(d.policy?.enabled?'Live · observed routing':'Live · pass-through'):'Waiting for routing telemetry';
  const enabled=cloudVisible;
  cloudState.textContent=enabled?'ENABLED · POLICY-CONTROLLED':'EXTERNAL ROUTING OFF';
  cloudState.setAttribute('fill',enabled?'#b5da8b':'#98abc2');
 });
 setInterval(()=>{if(opened&&lastGood&&Date.now()-lastGood>8000){world.querySelector('#arch-live').textContent='Routing telemetry disconnected';world.dataset.telemetry='stale';}},2000);
 if(location.hash==='#architecture')show(true);
})();
