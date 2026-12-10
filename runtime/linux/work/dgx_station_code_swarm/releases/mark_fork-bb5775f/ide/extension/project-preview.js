'use strict'
const fs = require('node:fs/promises')
const path = require('node:path')
const http = require('node:http')
const { randomBytes, createHash } = require('node:crypto')
const ignored = new Set(['node_modules', '.git', '.build', '.next', '.venv', 'venv', 'vendor'])
const {sendPreviewWindow}=require('./preview-window.cjs')
const mime = { '.mp4': 'video/mp4', '.webm': 'video/webm', '.jsx': 'text/javascript', '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp', '.avif': 'image/avif', '.gif': 'image/gif', '.ico': 'image/x-icon', '.woff': 'font/woff', '.woff2': 'font/woff2', '.txt': 'text/plain', '.wasm': 'application/wasm' }
async function filesAt(root, limit = 2500) {
  const files = []
  async function walk(dir, depth) {
    if (depth > 8 || files.length >= limit) return
    for (const item of await fs.readdir(dir, { withFileTypes: true }).catch(() => [])) {
      if (item.name.startsWith('.') || ignored.has(item.name)) continue
      const name = path.join(dir, item.name)
      if (item.isDirectory()) await walk(name, depth + 1)
      else if (item.isFile()) {
        const stat = await fs.stat(name).catch(() => null)
        if (stat) files.push({ path: path.relative(root, name), modifiedAt: new Date(stat.mtimeMs).toISOString(), size: stat.size })
      }
      if (files.length >= limit) break
    }
  }
  await walk(root, 0)
  return files
}
function injectPreviewDiagnostics(html) {
  const script = `<script data-swarm-preview-diagnostics>
(() => {
 // Keep the viewer's position when a new saved revision reloads the iframe.
 try { if (typeof sessionStorage !== 'undefined' && typeof location !== 'undefined') {
  const scrollKey = 'swarm-preview-scroll:' + location.pathname;
  let saved = 0; try { saved = Number(sessionStorage.getItem(scrollKey)) || 0; } catch {}
  window.addEventListener('load', () => { if (saved) window.scrollTo(0,saved); });
  window.addEventListener('scroll', () => { try { sessionStorage.setItem(scrollKey,String(window.scrollY)); } catch {} }, {passive:true});
 } } catch {}
 // Sandboxed iframe storage is unavailable. Coordinate scroll with the owning dashboard.
 let restoring = false;
 const parentWindow = window.parent;
 if (parentWindow && parentWindow !== window) {
  window.addEventListener('load', () => parentWindow.postMessage({type:'swarm-preview-ready'},'*'));
  window.addEventListener('scroll', () => { if(!restoring) parentWindow.postMessage({type:'swarm-preview-scroll',y:window.scrollY},'*'); }, {passive:true});
  window.addEventListener('message', event => {
   if(event.source !== parentWindow || event.data?.type !== 'swarm-preview-restore') return;
   const y = Number(event.data.y); if(!Number.isFinite(y) || y < 0 || y > 1000000) return;
   restoring = true; let frames = 0;
   const restore = () => {
    window.scrollTo(0,y);
    if(window.scrollY >= y-1 || ++frames >= 120 || typeof window.requestAnimationFrame !== 'function') {
     restoring=false; parentWindow.postMessage({type:'swarm-preview-scroll',y:window.scrollY},'*');
    } else window.requestAnimationFrame(restore);
   };
   restore();
  });
 }
 const show = message => {
  let notice = document.getElementById('swarm-preview-error');
  if (!notice) {
   notice = document.createElement('div'); notice.id = 'swarm-preview-error'; notice.setAttribute('role','alert');
   notice.style.cssText = 'position:fixed;bottom:0;left:0;right:0;z-index:2147483647;background:#3b1616;color:#fff;padding:12px 16px;font:13px/1.4 monospace;white-space:pre-wrap';
   (document.body || document.documentElement).appendChild(notice);
  }
  notice.textContent = 'Preview needs attention: ' + String(message).slice(0,500);
 };
 window.addEventListener('error', event => {
  if (event.target !== window) { if (event.target?.tagName === 'SCRIPT') show('Unable to load ' + event.target.src); return; }
  show(event.message || 'Website execution failed');
 }, true);
 window.addEventListener('unhandledrejection', event => show(event.reason?.message || event.reason || 'Website execution failed'));
})();
</script>`;
  return /<head(?:\s[^>]*)?>/i.test(html) ? html.replace(/<head(?:\s[^>]*)?>/i, match => match + script) : script + html;
}
class ProjectPreview {
  constructor({ port = 3102, serveOnly = false } = {}) { this.serveOnly = serveOnly; this.port = port; this.token = randomBytes(24).toString('hex'); this.root = null; this.server = null; this.starting = null; this.routes = new Map(); this.projectIdentity = null; this.pendingSnapshot = Promise.resolve() }
  async start() {
    if (this.server) return
    this.starting ||= new Promise((resolve, reject) => {
      const server = http.createServer((req, res) => this.serve(req, res).catch(() => { res.writeHead(404); res.end('Not found') }))
      server.once('error', reject)
      server.listen(this.port, '__DGX_LOOPBACK__', () => { this.server = server; this.port = server.address().port; resolve() })
    })
    try { await this.starting } catch (error) { this.starting = null; throw error }
  }
  snapshot(project) {
    // Coalesce concurrent reads for the same project. Serializing every poll
    // creates an unbounded backlog when scanning is slower than polling.
    // Distinct project transitions remain ordered so old routes cannot win.
    const key=JSON.stringify(project||null)
    if(this.pendingSnapshotKey===key && this.snapshotInFlight)return this.snapshotInFlight
    const input=project?structuredClone(project):project
    this.activeProject=input
    const pending=this.pendingSnapshot.then(()=>this.snapshotProject(input))
    this.pendingSnapshot=pending.catch(()=>{})
    this.pendingSnapshotKey=key;this.snapshotInFlight=pending
    const clear=()=>{if(this.snapshotInFlight===pending){this.snapshotInFlight=null;this.pendingSnapshotKey=null}}
    pending.then(clear,clear)
    return pending
  }

  acceptsPath(pathname) { return this.routes.has(pathname.split('/')[1]) }
  async snapshotProject(project) {
    const observed = { projectId: project?.id || null, sampledAt: Date.now() }
    const projectRoot = project?.path
    if (!projectRoot) { this.root = null; this.routes.clear(); this.projectIdentity=null; return { ...observed, kind: 'activity', name: project?.name || 'Project', files: [], message: 'No active project folder.' } }
    const identity=await fs.stat(projectRoot).catch(()=>null)
    const projectIdentity=JSON.stringify([project.id||null,path.resolve(projectRoot),identity?.dev,identity?.ino])
    if(this.projectIdentity!==projectIdentity){this.routes.clear();this.projectIdentity=projectIdentity;this.token=randomBytes(24).toString('hex')}
    const files = await filesAt(projectRoot)
    const pkg = await fs.readFile(path.join(projectRoot, 'package.json'), 'utf8').then(JSON.parse).catch(() => ({}))
    const compiled = project.frontend?.framework === 'react' || Boolean(pkg.dependencies?.react || pkg.devDependencies?.vite)
    let root = null
    for (const relative of (compiled ? ['dist', 'build', 'out'] : ['dist', 'build', 'out', 'public', '.'])) {
      const candidate = path.join(projectRoot, relative)
      if ((await fs.stat(path.join(candidate, 'index.html')).catch(() => null))?.isFile()) { root = await fs.realpath(candidate); break }
    }
    this.root = root
    const result = { ...observed, kind: 'activity', name: project.name || 'Project', files: files.sort((a, b) => b.modifiedAt.localeCompare(a.modifiedAt)).slice(0, 12), message: 'Live project files · a static or built index.html will appear here automatically.' }
    if (compiled) result.build = await fs.readFile(path.join(projectRoot, '.swarm-preview-status.json'), 'utf8').then(JSON.parse).catch(() => null)
    if (!root) {this.routes.clear();return result}
    const servedFiles = (root === projectRoot ? files : await filesAt(root)).filter(file => !/(^|\/)(docs|tests?)(\/|$)|\.(test|spec)\.[cm]?js$|(^|\/)(test|spec)[-_]|[-_](test|spec)\.[cm]?js$/.test(file.path) && mime[path.extname(file.path).toLowerCase()] && !/(^|\/)(package(-lock)?\.json|.*\.config\.[cm]?js)$/.test(file.path))
    result.revision = createHash('sha256').update(JSON.stringify(servedFiles.sort((a,b) => a.path.localeCompare(b.path)))).digest('hex').slice(0, 16)
    const manifest=compiled?await fs.readFile(path.join(root,'.swarm-build.json'),'utf8').then(JSON.parse).catch(()=>null):null
    const immutable=compiled && path.basename(path.dirname(root))==='.swarm-preview-builds'
    if(immutable){
      const existing=[...this.routes].find(([,entry])=>entry.root===root)
      this.token=existing?.[0]||randomBytes(24).toString('hex')
      if(manifest?.revision){result.revision=manifest.revision;result.buildRevision=manifest.revision}
    }else this.routes.clear()
    this.routes.set(this.token,{root,buildRevision:result.buildRevision||null})
    while(this.routes.size>16)this.routes.delete(this.routes.keys().next().value)
    try { if (!this.serveOnly) await this.start(); result.kind = 'web'; result.url = `http://__DGX_LOOPBACK__:${this.port}/${this.token}/index.html` } catch { result.message = 'Preview port is unavailable. Live project files are shown below.' }
    return result
  }
  async serve(req, res) {
    const previewPath=new URL(req.url,'http://__DGX_LOOPBACK__').pathname
    if(previewPath==='/preview-window'){sendPreviewWindow(req,res,{pollPath:'/preview-state'});return}
    if(previewPath==='/preview-state'){
      const state=await this.snapshot(this.activeProject)
      res.writeHead(200,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(req.method==='HEAD'?undefined:JSON.stringify(state));return
    }
    // Opaque sandbox origins must also be able to read missing-file responses.
    res.setHeader('Access-Control-Allow-Origin', '*')
    res.setHeader('Cache-Control', 'no-store')
    if (!['GET', 'HEAD'].includes(req.method)) { res.writeHead(405); res.end(); return }
    const pathname = decodeURIComponent(new URL(req.url, 'http://localhost').pathname)
    const token=pathname.split('/')[1],route=this.routes.get(token),root=route?.root
    const prefix = `/${token}/`
    const relative = pathname.startsWith(prefix) ? pathname.slice(prefix.length) : null
    if (!root || !relative || relative.split('/').some(s => s.startsWith('.') || ignored.has(s)) || /(?:^|\/)(?:credentials|secrets)(?:[./]|$)/i.test(relative)) { res.writeHead(404); res.end(); return }
    const target = await fs.realpath(path.resolve(root, relative)).catch(error => {
      if (error.code === 'ENOENT' || error.code === 'ENOTDIR') return null
      throw error
    })
    if (!target) { res.writeHead(404); res.end('Preview asset not found'); return }
    if (!target.startsWith(root + path.sep)) { res.writeHead(404); res.end(); return }
    const stat = await fs.stat(target), type = mime[path.extname(target).toLowerCase()]
    if (!stat.isFile() || !type || stat.size > (type.startsWith('video/')?30:20) * 1024 * 1024) { res.writeHead(404); res.end(); return }
    let body = await fs.readFile(target)
    if (type === 'text/html') body = Buffer.from(injectPreviewDiagnostics(body.toString()).replace(/((?:src|href|action)\s*=\s*["'])\/(?!\/)/gi, `$1${prefix}`))
    if (type === 'text/css') body = Buffer.from(body.toString().replace(/(url\(\s*["']?)\/(?!\/)/gi, `$1${prefix}`))
    if(route.buildRevision)res.setHeader('X-Swarm-Build-Revision',route.buildRevision)
    res.writeHead(200, { 'Content-Type': type, 'Cache-Control': 'no-store', 'Access-Control-Allow-Origin': '*', 'X-Content-Type-Options': 'nosniff', 'Content-Security-Policy': "default-src 'self' data: blob:; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-src 'none'; object-src 'none'; base-uri 'none'" })
    res.end(req.method === 'HEAD' ? undefined : body)
  }
  dispose() { this.server?.close(); this.server = null; this.root = null; this.routes.clear(); this.starting = null }
}
module.exports = { ProjectPreview, filesAt, injectPreviewDiagnostics }
