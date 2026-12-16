// Observe the existing traffic stream and the current published workspace only.
window.liveWork = (() => {
  'use strict';
  const labels = {
    request:'Request sent', reasoning:'Reasoning', reply_start:'Reply started',
    reply_progress:'Writing reply', output:'Model reply', complete:'Reply finished',
    tool_call:'Calling tool', tool:'Tool activity', result:'Tool result'
  };
  const events = new Map();
  let view;
  function record(e, age) {
    if (!(age >= -250 && age <= 5000) || !Object.hasOwn(labels, e.kind)) return;
    events.set(e.worker, {label:labels[e.kind], at:performance.now()-age});
  }
  function close() {
    view?.request?.abort();
    view?.box.remove();
    view = null;
  }
  function init(dialog, key) {
    close();
    const head = dialog.querySelector('.project-pane h2');
    const box = document.createElement('details');
    box.className = 'work-source';
    box.innerHTML = '<summary></summary><pre></pre>';
    head.after(box);
    const v = view = {key,box,head,cache:new Map()};
    box.ontoggle = () => { if (box.open && v.file) read(v,v.file); };
    return v;
  }
  // Only use explicitly identified, normalized Bell measurements. Other
  // experiments keep their own source or report instead of inheriting a plot.
  function bellPlot(pre,text) {
    const [header,...rows]=text.trim().split(/\r?\n/);
    const fields=header.split(',');
    const columns=['theta_rad','prob_00','prob_11'].map(k=>fields.indexOf(k));
    if(columns.includes(-1))return false;
    const points=rows.map(row=>row.split(','))
      .filter(r=>r[fields.indexOf('experiment')]==='bell_ry')
      .map(r=>columns.map(i=>r[i]?.trim()?Number(r[i]):NaN))
      .filter(p=>p.every(Number.isFinite)&&p.slice(1).every(v=>v>=-1e-10&&v<=1+1e-10)&&Math.abs(p[1]+p[2]-1)<1e-8)
      .sort((a,b)=>a[0]-b[0]);
    if(points.length<3||points.length>250)return false;
    const min=points[0][0],max=points.at(-1)[0];
    if(!(max>min))return false;
    const canvas=document.createElement('canvas');
    canvas.width=1240;canvas.height=320;
    canvas.style.cssText='display:block;width:100%;max-height:18vh;object-fit:contain';
    canvas.setAttribute('aria-label','Bell state measurement probabilities for 00 and 11 over '+points.length+' rotation angles in radians');
    const c=canvas.getContext('2d');
    if(!c)return false;
    c.scale(2,2);c.font='13px system-ui';c.fillStyle='#deedf4';
    c.fillText('Bell pair  ·  measurement probability',16,16);
    c.font='12px system-ui';c.strokeStyle='#355060';c.fillStyle='#b7d7ee';
    for(let i=0;i<=2;i++){
      const y=36+48*i;
      c.fillText((100-i*50)+'%',12,y+4);
      c.beginPath();c.moveTo(60,y);c.lineTo(590,y);c.stroke();
    }
    c.fillText(min.toFixed(2),50,152);c.fillText('Rotation angle (rad)',269,152);c.fillText(max.toFixed(2),565,152);
    for(let i=1;i<=2;i++){
      c.fillStyle=c.strokeStyle=i===1?'#6af0cc':'#ffbd74';
      c.fillText(i===1?'●  00':'●  11',392+76*i,16);
      const xy=points.map(p=>[60+530*(p[0]-min)/(max-min),132-96*p[i]]);
      c.lineWidth=2;c.beginPath();xy.forEach(([x,y])=>c.lineTo(x,y));c.stroke();
      for(const [x,y] of xy){c.beginPath();c.arc(x,y,3,0,2*Math.PI);c.fill()}
    }
    pre.replaceChildren(canvas);
    return true;
  }
  // A short excerpt around the first differing line of a new saved version.
  async function read(v,file) {
    if (v.reading === file.id) return;
    v.request?.abort();
    const ctrl = v.request = new AbortController();
    const timer = setTimeout(()=>ctrl.abort(),5000);
    v.reading = file.id;
    const pre = v.box.querySelector('pre');
    pre.textContent = 'Opening saved file…';
    try {
      const r = await fetch('/api/artifacts/'+file.id,{signal:ctrl.signal});
      if (!r.ok || Number(r.headers.get('content-length'))>180000) throw Error();
      let text = await r.text();
      if (view!==v || ctrl.signal.aborted || v.file?.id!==file.id) return;
      if (text.length>180000 || text.includes('\0')) throw Error();
      if(v.quantum && /(?:^|\/)summary\.csv$/i.test(file.path) && bellPlot(pre,text)){
        v.box.querySelector('summary').textContent='Measurement sweep · '+file.path;
        return;
      }
      if (/\.json$/i.test(file.path)) text = JSON.stringify(JSON.parse(text),null,2);
      const lines = text.split(/\r?\n/).map(s =>
        /token|password|secret|credential|https?:|api.?key|authorization|private.key|bearer |sk-[a-z0-9]{12}/i.test(s) ? '…' : s.slice(0,200));
      const before = v.cache.get(file.path);
      if (v.cache.size>=6) v.cache.delete(v.cache.keys().next().value);
      v.cache.set(file.path,lines);
      let start=0, end=lines.length;
      if (before) {
        while (start<end && before[start]===lines[start]) start++;
        while (end>start && before[before.length-lines.length+end-1]===lines[end-1]) end--;
      } else {
        start=Math.max(0,lines.findIndex(l=>/^\s*(?:def |class |function |int |void |module |const )/.test(l)));
      }
      const from=Math.max(0,Math.min(start-2,lines.length-9));
      pre.replaceChildren();
      for(let i=from;i<Math.min(lines.length,from+10);i++){
        const line=document.createElement('span');
        if(before && i>=start && i<end) line.className='changed';
        line.textContent=String(i+1).padStart(4)+'   '+lines[i]+'\n';
        pre.append(line);
      }
      pre.scrollTop=pre.scrollLeft=0;
    } catch {
      if(view===v && v.request===ctrl){
        pre.textContent='Saved file unavailable';
        v.reading=null;v.retryAt=performance.now()+8000;
      }
    } finally {clearTimeout(timer);}
  }
  function update(dialog,a,row) {
    const id=dialog.dataset.worker;
    const key=[id,row?.current_task,row?.run_started_at,row?.current_experiment].join('/');
    const v=view?.key===key?view:init(dialog,key);
    v.quantum=id==='windows-02';
    const files=row?.current_files||[];
    const evt=events.get(id);
    const label=evt && performance.now()-evt.at<7000 && a.status!=='cooldown'
      ?evt.label:a.active_requests>0?'Generating':a.status;
    const saved=files[0];
    const title=[label,saved ? 'Saved '+saved.path.split('/').pop()+' · '+new Date(saved.at).toLocaleTimeString() : a.currentWork].filter(Boolean).join('  ·  ');
    v.head.textContent=title||'Current project';
    v.head.title=v.head.textContent;
    const eligible=f=>f.size>0 && f.size<=180000 && /^[0-9a-f]{64}$/.test(f.id)
      && !/secret|credentials?|token|password|^\.|\/\.|manifest\.json|run-complete/i.test(f.path);
    // Some workbenches keep their index stable while the agent edits results.
    // Follow the changed input, code or evidence in that case. Ignore file
    // reordering and timestamp-only saves so the excerpt stays readable.
    const source=/\.(py|cpp|rs|scad|ts|js|sql|cs|cu|c|sh)$/i;
    const candidates=files.filter(f=>eligible(f)&&(source.test(f.path)||/\.(md|csv|json|txt)$/i.test(f.path)));
    const edits=v.seen ? candidates.filter(f=>v.seen.get(f.path)!==f.id) : candidates;
    v.seen=new Map(candidates.map(f=>[f.path,f.id]));
    const measurements=v.quantum&&candidates.find(f=>f.path==='summary.csv' && f.id===candidates[0]?.id);
    const file=measurements || edits.find(f=>source.test(f.path))
      || edits.find(f=>!/(^|\/)(progress|result|execution|evidence|workflow|experiment)\.json$/i.test(f.path))
      || edits[0] || candidates.find(f=>f.path===v.file?.path) || candidates[0];
    v.box.hidden=!file;
    if(!file){v.file=null;v.request?.abort();v.reading=null;return;}
    if(v.file?.id===file.id && v.file.path===file.path){
      if(v.box.open&&!v.reading&&performance.now()>=v.retryAt)read(v,file);
      return;
    }
    v.file=file;
    v.box.querySelector('summary').textContent='View save · '+file.path;
    if (!v.initialized) {
      v.initialized=true;
      // Show the worker's latest change alongside a stable report. Dedicated
      // full-height simulations and VM desktops retain their viewport.
      v.box.open=!/^(ubuntu-0[1245]|windows-0[16]|cfd-01|opencode-0[25])$/.test(id)
        && (measurements || [row.preview,row.direct_output].some(p=>p&&p.task===row.current_task&&!p.previous));
    }
    if(v.box.open)read(v,file);
  }
  return {record,update,close};
})();
