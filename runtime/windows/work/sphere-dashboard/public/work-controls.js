(()=>{'use strict';
const button=document.getElementById('pause-work'),recovery=document.getElementById('resume-work'),status=document.getElementById('work-control-status');let pending=false,phase='running';
async function refresh(){try{
 const response=await fetch('/api/work/control',{signal:AbortSignal.timeout(5000)}),data=await response.json();if(!response.ok)throw Error('Work control unavailable');phase=data.phase;
 pending=data.busy||(['pausing','resuming'].includes(phase)&&Date.now()/1000-data.updated_at<360);
 button.disabled=pending||!data.can_manage;button.textContent=pending?(phase==='resuming'?'Resuming…':'Pausing…'):phase==='paused'?'Resume Work':phase==='partial'?'Retry Pause':'Pause Work';
 recovery.hidden=phase!=='partial';recovery.disabled=pending||!data.can_manage;
 status.textContent=data.message|| (pending?(phase==='resuming'?'Loading Muse and Beam · workers held':'Stopping workers and inference…'):phase==='paused'?'All 30 workers and local inference paused':phase==='partial'?'Incomplete · retry pause or resume':'');
 status.title=(data.errors||[]).join('\n');document.body.classList.toggle('work-paused',phase==='paused');
}catch(error){status.textContent=error.message;button.disabled=true;recovery.disabled=true;}}
async function act(action){if(pending)return;pending=true;button.disabled=true;recovery.disabled=true;status.textContent=action==='pause'?'Pausing immediately…':'Resuming work…';try{
 const response=await fetch('/api/work/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Swarm-Action':action+'-work'},body:'{}'}),data=await response.json();if(!response.ok)throw Error(data.error);
}catch(error){status.textContent=error.message;}await refresh();}
button.onclick=()=>act(phase==='paused'?'resume':'pause');recovery.onclick=()=>act('resume');refresh();setInterval(()=>{if(!document.hidden)refresh();},2000);
})();
