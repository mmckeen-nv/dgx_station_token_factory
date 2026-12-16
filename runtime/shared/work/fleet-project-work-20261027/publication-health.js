(()=>{const report=message=>{const draw=()=>{let box=document.getElementById('publication-runtime-error');if(!box){box=document.createElement('div');box.id='publication-runtime-error';box.style.cssText='position:fixed;bottom:12px;left:12px;right:12px;z-index:2147483647;padding:12px 16px;background:#302219;color:#ffd4ad;border:1px solid #a76d3c;border-radius:8px;font:13px system-ui;white-space:normal';document.body.append(box)}box.textContent='Output needs repair: '+String(message).slice(0,350)};if(document.body)draw();else addEventListener('DOMContentLoaded',draw,{once:true})};addEventListener('error',e=>{report(e.message||('Could not load '+(e.target?.src||e.target?.href||e.target?.tagName||'published asset')));},true);addEventListener('securitypolicyviolation',e=>report('Blocked '+e.violatedDirective+': '+e.blockedURI));addEventListener('unhandledrejection',e=>report(e.reason?.message||e.reason));})();

// Published documents have a narrower viewport when the native session is open.
// Keep wide data inside its own scroll surface. Preserve canvas backing sizes.
;(()=>{
 const style=document.createElement('style')
 style.textContent=`
 @media(max-width:1600px){
 body:is([data-publication-worker="hermes-09"],[data-publication-worker="opencode-03"],[data-publication-worker="openclaw-07"],[data-publication-worker="opencode-06"]) main > *{min-width:0!important;max-width:100%;box-sizing:border-box;overflow:auto}
 body[data-publication-worker="opencode-06"] header{overflow-x:auto;min-width:0;max-width:100%;box-sizing:border-box;scrollbar-width:thin}
 body[data-publication-worker="opencode-06"] header button{flex:none}
 body[data-publication-worker="windows-04"] .card,body[data-publication-worker="windows-03"] #wrap .panel{min-width:0;max-width:100%;box-sizing:border-box;overflow:auto}
 body[data-publication-worker="windows-05"] header select{min-width:0;max-width:100%}
 body[data-publication-worker="windows-05"] .panel>*{min-width:0;overflow:auto}
 }
 @media(max-width:1050px){
 body:is([data-publication-worker="hermes-09"],[data-publication-worker="opencode-03"],[data-publication-worker="openclaw-07"],[data-publication-worker="opencode-06"]) main{grid-template-columns:minmax(0,1fr)!important;grid-auto-flow:row;overflow-y:auto}
 body:is([data-publication-worker="hermes-09"],[data-publication-worker="opencode-03"],[data-publication-worker="openclaw-07"],[data-publication-worker="opencode-06"]) main>*{grid-column:1!important;grid-row:auto!important}
 body[data-publication-worker="windows-05"] .panel:has(#measureLabel){grid-template-columns:minmax(0,1fr)!important;overflow:auto}
 body[data-publication-worker="windows-05"] header:has(#variant){flex-wrap:wrap;height:auto}
 }`
 document.head.append(style)
})()
;(()=>{
 const fit=document.createElement('style')
 fit.textContent=`
 body[data-publication-worker="windows-05"] #paretoChart{display:block;max-width:100%!important;height:auto!important}
 body[data-publication-worker="openclaw-07"] section .panel{min-width:0;overflow:auto;max-width:100%;box-sizing:border-box}
 body[data-publication-worker="openclaw-07"] #bars{max-width:100%;height:auto}
 @media(max-width:1050px){
 body[data-publication-worker="openclaw-07"] section .panel>div:has(#mxChecks){grid-template-columns:minmax(0,1fr)!important}
 }`
 document.head.append(fit)
})()
