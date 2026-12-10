const test=require('node:test'),assert=require('node:assert/strict');
const {targetFor,rewriteHtml}=require('./server.cjs');
test('native UI routes stay bound to a validated sandbox and preserve queries',()=>{
 assert.deepEqual(targetFor('/sandbox/hermes-01/api/events?channel=one'),{id:'hermes-01',port:18801,prefix:'/sandbox/hermes-01',path:'/api/events?channel=one'});
 for(const url of ['/sandbox/hermes-00/','/sandbox/hermes-97/','/sandbox/hermes-01evil/','/sandbox/http://evil/','/sandbox/../../'])assert.equal(targetFor(url),null);
});
test('native assets and runtime API/WebSocket base share the same sandbox prefix',()=>{
 const html='<script src="/assets/ui.js"></script><link href="/style.css"><script>window.__HERMES_BASE_PATH__="";</script>';
 const output=rewriteHtml(html,'/sandbox/hermes-03');assert.match(output,/src="\/sandbox\/hermes-03\/assets\/ui.js"/);assert.match(output,/BASE_PATH__="\/sandbox\/hermes-03"/);
});
