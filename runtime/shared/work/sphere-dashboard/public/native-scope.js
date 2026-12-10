'use strict';
(() => {
 const base=new URL(document.currentScript.src).pathname.replace(/\/__swarm_scope\.js$/,'');
 window.__SWARM_NATIVE_BASE__=base;
 // Long-lived fetch/SSE streams exhaust HTTP/1.1's per-origin connection pool.
 // Keep the native stream bytes unchanged while transporting them over WebSocket.
 const nativeFetch=window.fetch.bind(window);
 window.fetch=(input,init={})=>{
  const u=new URL(input instanceof Request?input.url:input,location.href);
  if(u.origin!==location.origin||!['/global/event','/event','/api/event'].some(path=>u.pathname===base+path))return nativeFetch(input,init);
  const signal=init.signal||(input instanceof Request?input.signal:null);
  return new Promise((resolve,reject)=>{
   if(signal?.aborted){reject(new DOMException('Aborted','AbortError'));return;}
   u.protocol=location.protocol==='https:'?'wss:':'ws:';u.searchParams.set('__swarm_stream','1');
   const ws=new WebSocket(u);ws.binaryType='arraybuffer';let controller,opened=false,ended=false;
   const abort=()=>{if(ended)return;ended=true;ws.close();if(opened)controller.error(new DOMException('Aborted','AbortError'));else reject(new DOMException('Aborted','AbortError'));};
   signal?.addEventListener('abort',abort,{once:true});
   ws.onopen=()=>{if(ended){ws.close();return;}opened=true;const stream=new ReadableStream({start(c){controller=c;},cancel(){ended=true;ws.close();signal?.removeEventListener('abort',abort);}});resolve(new Response(stream,{status:200,headers:{'Content-Type':'text/event-stream'}}));};
   ws.onmessage=e=>{if(!ended)controller.enqueue(typeof e.data==='string'?new TextEncoder().encode(e.data):new Uint8Array(e.data));};
   const finish=()=>{signal?.removeEventListener('abort',abort);if(ended)return;ended=true;if(opened)controller.close();else reject(new TypeError('Native stream disconnected'));};
   ws.onclose=finish;ws.onerror=finish;
  });
 };
 const prefix=base+':v2:',get=Storage.prototype.getItem,set=Storage.prototype.setItem,remove=Storage.prototype.removeItem;
 Storage.prototype.getItem=function(key){return get.call(this,prefix+key);};
 Storage.prototype.setItem=function(key,value){return set.call(this,prefix+key,value);};
 Storage.prototype.removeItem=function(key){return remove.call(this,prefix+key);};
 // Native tab links sometimes use absolute app paths instead of the router base.
 function scopeLink(a){const href=a.getAttribute('href');if(!href||href[0]==='#')return;try{const u=new URL(href,location.href);if(u.origin===location.origin&&!u.pathname.startsWith(base+'/')&&u.pathname!==base)a.setAttribute('href',base+u.pathname+u.search+u.hash);}catch{}}
 function scan(root){if(root.nodeType!==1)return;if(root.matches('a[href]'))scopeLink(root);root.querySelectorAll('a[href]').forEach(scopeLink);}
 document.addEventListener('click',e=>{const a=e.target.closest?.('a[href]');if(a)scopeLink(a);},true);
 document.addEventListener('DOMContentLoaded',()=>{scan(document.body);new MutationObserver(records=>{for(const r of records){if(r.type==='attributes')scopeLink(r.target);else r.addedNodes.forEach(scan);}}).observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['href']});});
})();
