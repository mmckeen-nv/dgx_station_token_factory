'use strict';
const http = require('node:http');
const prefix = '/analysis/retrieval';
function handle(req,res,url) {
  if (url.pathname !== prefix && !url.pathname.startsWith(prefix + '/')) return false;
  if (url.pathname === prefix) {
    res.writeHead(302,{Location:prefix + '/' + url.search});res.end();return true;
  }
  const suffix = decodeURIComponent(url.pathname.slice(prefix.length));
  if (!['GET','HEAD','POST'].includes(req.method) || /(?:^|\/)(?:upload|file[=/]|proxy[=/]|component_server|dev\/|custom_component|monitoring)/i.test(suffix) ||
      suffix.includes('..') || suffix.includes('\\') || (req.method==='POST' && (Number(req.headers['content-length'] || 0)>131072 ||
      req.headers['transfer-encoding'] || !String(req.headers['content-type']).startsWith('application/json')))) {
    res.writeHead(403);res.end();return true;
  }
  const headers = {host:req.headers.host,'x-forwarded-host':req.headers.host,'x-forwarded-proto':'http'};
  for (const key of ['content-type','content-length','accept','origin','accept-encoding','if-none-match']) if (req.headers[key]) headers[key]=req.headers[key];
  const upstream=http.request({hostname:'__DGX_LOOPBACK__',port:17886,path:url.pathname.slice(prefix.length)+url.search,method:req.method,headers},response=>{
    res.writeHead(response.statusCode,{...response.headers,'x-content-type-options':'nosniff'});
    response.pipe(res);
  });
  upstream.on('error',()=>{
    if(!res.headersSent)res.writeHead(503,{'content-type':'text/html; charset=utf-8'});
    res.end('<p>Retrieval comparison is restarting. <a href="/work?agent=hermes-10">Open saved worker reports</a></p>');
  });
  req.pipe(upstream); res.on('close',()=>upstream.destroy());return true;
}
module.exports={handle};
