'use strict';
const fs = require('node:fs/promises');
const path = require('node:path');

// This presentation is operator-owned; all plotted values resolve to worker artifacts.
async function handle(req, res, url, root) {
  const worker = url.pathname === '/result-preview.html' && url.searchParams.get('agent') === 'windows-06';
  if (!worker && url.pathname !== '/plasma-transport.html') return false;
  if (!['GET', 'HEAD'].includes(req.method)) {
    res.writeHead(405, {Allow: 'GET, HEAD', 'Cache-Control': 'no-store'}).end();
    return true;
  }
  try {
    const data = await fs.readFile(path.join(root, 'plasma-transport.html'));
    res.writeHead(200, {
      'Content-Type': 'text/html; charset=utf-8',
      'Content-Length': data.length,
      'Cache-Control': 'no-store',
      'X-Content-Type-Options': 'nosniff'
    }).end(req.method === 'HEAD' ? undefined : data);
  } catch (err) {
    res.writeHead(err.code === 'ENOENT' ? 404 : 503, {'Cache-Control': 'no-store'}).end();
  }
  return true;
}
module.exports = {handle};
