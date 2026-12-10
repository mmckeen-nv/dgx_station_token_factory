(()=>{'use strict';
 const button=document.getElementById('restart-muse'),status=document.getElementById('muse-watchdog-status'),feedback=document.getElementById('muse-restart-status');if(!button)return;
 let pending=null,busy=false,lastState=null;
 async function refresh(){try{
  const response=await fetch('/api/muse/watchdog',{signal:AbortSignal.timeout(7000)}),data=await response.json();if(!response.ok)throw Error(data.error||'Watchdog unavailable');lastState=data;
  const labels={healthy:'Monitoring token progress',idle:'Ready · no pending requests',startup:'Primary model is loading and warming up',restarting:'Restarting primary model',held:'Paused by operator hold',cooldown:'Stall detected · restart cooldown active','metrics-unavailable':'Waiting for engine metrics',stopped:'Primary model is stopped','restart-failed':'Restart failed','watchdog-error':'Watchdog check needs attention'};
  status.textContent=data.available?(labels[data.phase]||data.phase)+' · Automatic recovery '+(data.automatic?'on':'off'):'Watchdog status is stale';
  status.title='Restarts after '+data.stall_seconds+' seconds without prompt or output progress while requests are pending. Startup grace '+data.startup_grace_seconds+' seconds; automatic restart cooldown '+data.cooldown_seconds+' seconds.';
  if(pending&&data.last_manual?.id===pending){
   if(data.last_manual.state==='complete'){feedback.textContent='Primary model restarted; waiting for inference readiness.';pending=null;}
   else if(data.last_manual.state==='failed'){feedback.textContent=data.last_manual.error||'Primary model restart failed';pending=null;}
   else feedback.textContent='Restarting primary model…';
  }
  button.disabled=busy||!!pending||!data.can_manage||!data.can_restart;
  if(!data.can_manage)button.title='Sign in to manage the primary model';else button.title='Restart only the primary model. Current requests may retry; saved agent work is kept.';
 }catch(e){button.disabled=true;status.textContent=e.message;}}
 button.onclick=async()=>{if(busy||pending)return;busy=true;button.disabled=true;feedback.textContent='Requesting Primary model restart…';try{
  const response=await fetch('/api/muse/restart',{method:'POST',headers:{'Content-Type':'application/json','X-Swarm-Action':'restart-muse'},body:'{}',signal:AbortSignal.timeout(10000)}),data=await response.json();if(!response.ok)throw Error(data.error||'Restart request failed');pending=data.request_id;feedback.textContent='Primary model restart queued…';
 }catch(e){feedback.textContent=e.message;}finally{busy=false;await refresh();}};
 const panel=button.closest('details');panel?.addEventListener('toggle',()=>{if(panel.open)refresh();});
 refresh();setInterval(()=>{if(!document.hidden&&(panel?.open||pending))refresh();},5000);
})();
