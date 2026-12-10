// Loaded ahead of the installed web application, only on its native operator origin.
(() => {
  const tag = document.currentScript;
  const worker = tag.dataset.worker, session = tag.dataset.session;
  const entry = '/native-entry?id=' + encodeURIComponent(worker);
  const base = '/native/' + worker;
  const requested = location.pathname.match(/\/session\/(ses_[a-zA-Z0-9]+)\/?$/)?.[1];
  if (worker.startsWith('opencode-') && requested && requested!==session) {
    location.replace(entry); return;
  }
  if (worker.startsWith('openclaw-')) {
    // Use the installed gateway's session-key search before it computes facets,
    // titles or pagination. Native session history and chat actions stay intact.
    const send = WebSocket.prototype.send;
    WebSocket.prototype.send = function(data) {
      if (typeof data === 'string' && data.includes('"sessions.list"')) {
        let rpc;
        try { rpc = JSON.parse(data); } catch {}
        if (rpc?.type === 'req' && rpc.method === 'sessions.list') {
          rpc.params = {...rpc.params,search:session,limit:1,offset:0};
          data = JSON.stringify(rpc);
        }
      }
      return send.call(this,data);
    };
  } else {
    // Close persisted native tabs for earlier turns before OpenCode restores them.
    const prefix = base + ':v2:opencode.window.browser.dat:tabs';
    const read = Storage.prototype.getItem, write = Storage.prototype.setItem;
    function prune(key,value) {
      if (value == null) return value;
      try {
        const items = JSON.parse(value);
        if (key === prefix && Array.isArray(items))
          return JSON.stringify(items.filter(t => t?.type === 'session' && t.sessionId === session).slice(-1));
        if (key === prefix + '.info')
          return JSON.stringify(Object.fromEntries(Object.entries(items).filter(([k])=>k.endsWith('/session/' + session))));
      } catch {}
      return value;
    }
    for (const key of [prefix,prefix+'.info']) {
      const value = read.call(localStorage,key);
      if (value !== null) write.call(localStorage,key,prune(key,value));
    }
    Storage.prototype.setItem = function(key,value) {
      return write.call(this,key,(key===prefix || key===prefix+'.info') ? prune(key,value) : value);
    };
  }
  // Standalone tabs follow the worker just like the constellation iframe.
  let checking = false;
  async function follow() {
    if (checking || document.hidden) return;
    checking = true;
    try {
      const r = await fetch(base + '/__current-session',{cache:'no-store'});
      if (r.ok && (await r.json()).session !== session) location.replace(entry);
    } catch {} finally { checking = false; }
  }
  setInterval(follow,5000);
  document.addEventListener('visibilitychange',follow);
})();
