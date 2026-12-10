'use strict';
const fs = require('node:fs/promises');
const path = require('node:path');
async function handle(req, res, url, root) {
  const worker = url.pathname === '/result-preview.html' && url.searchParams.get('agent') === 'ubuntu-05';
  const match = /^\/fusion-live\/((?:latest|wall|field|heat|reactor|divertor|burn)\.json|[a-f0-9]{64}\.html)$/.exec(url.pathname);
  if (!worker && !match) return false;
  if (!['GET','HEAD'].includes(req.method)) {
    res.writeHead(405, {Allow:'GET, HEAD'}).end();
    return true;
  }
  const file = worker ? 'fusion-worker.html' : path.join('fusion-live', match[1]);
  try {
    const data = await fs.readFile(path.join(root, file));
    const page = !worker && file.endsWith('.html');
    const headers = {
      'Content-Type': file.endsWith('.json') ? 'application/json' : 'text/html; charset=utf-8',
      'Cache-Control': page ? 'private, max-age=86400, immutable' : 'no-store',
      'X-Content-Type-Options':'nosniff'
    };
    if (page) headers['Content-Security-Policy'] = "sandbox allow-scripts allow-downloads; default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'self'";
    res.writeHead(200, headers).end(req.method === 'HEAD' ? undefined : data);
  } catch (err) {
    res.writeHead(err.code === 'ENOENT' ? 404 : 503, {'Cache-Control':'no-store'}).end();
  }
  return true;
}
module.exports = {handle};
