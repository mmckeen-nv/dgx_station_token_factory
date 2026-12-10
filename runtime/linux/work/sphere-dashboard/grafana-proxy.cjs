'use strict';
const http = require('node:http');

function handle(req, res, url) {
  if (url.pathname !== '/grafana' && !url.pathname.startsWith('/grafana/')) return false;
  if (url.pathname === '/grafana' || url.pathname === '/grafana/') {
    res.writeHead(302, {Location: '/grafana/d/linux-swarm/linux-swarm-telemetry'});
    res.end();
    return true;
  }
  // Anonymous Viewer queries go to one fixed upstream. Keep constellation session
  // cookies, authorization and forwarding headers out of the monitoring service.
  const headers = {};
  for (const key of ['accept', 'accept-encoding', 'content-type', 'content-length', 'if-none-match', 'user-agent']) {
    if (req.headers[key]) headers[key] = req.headers[key];
  }
  const upstream = http.request({host:'__DGX_LOOPBACK__', port:3311, method:req.method,
    path:url.pathname + url.search, headers}, response => {
    const out = {...response.headers};
    delete out['set-cookie'];
    if (out.location && /^https?:\/\//i.test(out.location)) {
      const redirect = new URL(out.location);
      if (redirect.pathname.startsWith('/grafana/')) out.location = redirect.pathname + redirect.search + redirect.hash;
    }
    res.writeHead(response.statusCode, out);
    response.on('error', () => res.destroy());
    response.pipe(res);
  });
  upstream.setTimeout(30000, () => upstream.destroy(new Error('Grafana timed out')));
  upstream.on('error', () => {
    if (res.headersSent) return res.destroy();
    res.writeHead(502, {'Content-Type':'text/plain','Cache-Control':'no-store'});
    res.end('Grafana is unavailable.');
  });
  res.on('close', () => upstream.destroy());
  req.pipe(upstream);
  return true;
}
module.exports = {handle};
