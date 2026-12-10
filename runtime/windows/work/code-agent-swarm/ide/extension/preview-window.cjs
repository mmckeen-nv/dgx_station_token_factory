'use strict'
const {randomBytes}=require('node:crypto')
function previewWindowHtml(nonce,pollPath) {
 return String.raw`<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Live website preview</title><style nonce="${nonce}">html,body{margin:0;width:100%;height:100%;overflow:hidden;background:#111410;color:#ebeee7;font:16px system-ui}iframe{display:block;border:0;width:100%;height:100%;background:white}iframe[hidden]{display:none}#status{position:absolute;inset:0;display:grid;place-items:center;padding:24px}#status[hidden]{display:none}</style></head><body><iframe id="website" title="Live project website" sandbox="allow-scripts allow-forms" hidden></iframe><div id="status" role="status">Connecting to the live preview…</div><script nonce="${nonce}">
const frame=document.getElementById('website'),status=document.getElementById('status');let busy=false,key='',projectId=null,scrollY=0,ready=false;
window.addEventListener('message',event=>{
 if(event.source!==frame.contentWindow)return;
 if(event.data?.type==='swarm-preview-ready'){ready=true;frame.contentWindow.postMessage({type:'swarm-preview-restore',y:scrollY},'*')}
 if(event.data?.type==='swarm-preview-scroll'&&ready){const y=Number(event.data.y);if(Number.isFinite(y)&&y>=0&&y<=1000000)scrollY=y}
});
async function refresh(){
 if(busy||document.hidden)return;busy=true;
 try{
  const response=await fetch(${JSON.stringify(pollPath)},{signal:AbortSignal.timeout(10000)});if(!response.ok)throw Error('Preview connection '+response.status);
  const p=await response.json();let url;
  try{url=new URL(p.url)}catch{}
  if(p.kind!=='web'||!url||(url.origin!==location.origin&&!(${JSON.stringify(pollPath==='/preview-state')}&&url.hostname==='__DGX_LOOPBACK__'&&url.protocol==='http:'))||url.username||url.password||!/^\/[a-f0-9]{48}\/index\.html$/.test(url.pathname)){
   frame.hidden=true;frame.removeAttribute('src');key='';status.hidden=false;status.textContent='Waiting for website output…';return;
  }
  if(projectId!==p.projectId){projectId=p.projectId;scrollY=0}
  const next=location.origin+url.pathname+'?revision='+encodeURIComponent(p.revision||'');
  if(next!==key){ready=false;frame.src=next;key=next}
  frame.hidden=false;status.hidden=true;
 }catch(error){if(!key){status.hidden=false;status.textContent='Preview unavailable. Reconnecting…'}}finally{busy=false}
}
refresh();setInterval(refresh,500);document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh()});
</script></body></html>`
}
function sendPreviewWindow(req,res,{pollPath}) {
 if(!['GET','HEAD'].includes(req.method)){res.writeHead(405);res.end();return}
 const nonce=randomBytes(18).toString('base64')
 res.writeHead(200,{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff','Content-Security-Policy':`default-src 'none'; script-src 'nonce-${nonce}'; style-src 'nonce-${nonce}'; frame-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'`})
 res.end(req.method==='HEAD'?undefined:previewWindowHtml(nonce,pollPath))
}
module.exports={previewWindowHtml,sendPreviewWindow}
