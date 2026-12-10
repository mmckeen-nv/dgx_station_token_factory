'use strict';
const fs = require('node:fs/promises');
const path = require('node:path');
const root = process.env.SWARM_ACTIVE_ROOT || '__DGX_LINUX_HOME__/work/autonomous-fleet-20261027';

async function current(id) {
    const status = await require('./autonomous.cjs').snapshot();
    const w = status?.workers.find(row => row.id === id);
    if (!w || status.paused || !['working','checking','thinking'].includes(w.status)) return null;
    if (w.runtime === 'openclaw') {
        return /^[0-9a-f-]{36}$/.test(w.session || '') ? 'agent:main:explicit:' + w.session : null;
    }
    if (w.runtime !== 'opencode' || !/^job-\d+$/.test(w.task) || !Number.isSafeInteger(w.turns)) return null;
    // On a new job the controller learns the native id only after the first
    // turn finishes. The first native stream event already carries that id.
    const log = w.task + '-turn-' + String(w.turns).padStart(6,'0') + '.log';
    let handle;
    try {
        handle = await fs.open(path.join(root,'workers',id,'logs',log));
        const bytes = Buffer.alloc(32768);
        const {bytesRead} = await handle.read(bytes,0,bytes.length,0);
        for (const line of bytes.toString('utf8',0,bytesRead).split('\n')) {
            try {
                const ev = JSON.parse(line);
                if (/^ses_[a-zA-Z0-9]+$/.test(ev.sessionID)) return ev.sessionID;
            } catch {}
        }
    } catch (err) { if (err.code !== 'ENOENT') throw err; }
    finally { await handle?.close(); }
    return /^ses_[a-zA-Z0-9]+$/.test(w.session || '') ? w.session : null;
}

async function list(t, pathname, auth) {
    const session = await current(t.id);
    const v2 = pathname === '/api/session';
    let rows = [];
    if (session) {
        const endpoint = (v2 ? '/api/session/' : '/session/') + session;
        const response = await fetch('http://__DGX_LOOPBACK__:' + t.upstream + endpoint, {
            headers:await auth(t),signal:AbortSignal.timeout(3500)
        });
        if (response.ok) {
            const body = await response.json(), row = v2 ? body.data : body;
            if (row?.id === session) rows = [pathname === '/experimental/session' ? {...row,project:null} : row];
        } else if (response.status !== 404) throw Error('OpenCode is unavailable');
    }
    return v2 ? {data:rows,cursor:{}} : rows;
}
// The UI follows the new id immediately. Retire completed native root sessions
// independently, without blocking the request path or modifying their transcripts.
function startArchiving() {
    const run = require('node:util').promisify(require('node:child_process').execFile);
    let running=false;
    async function sweep() {
        if(running)return;
        running=true;
        try {
            const s=await require('./autonomous.cjs').snapshot();
            if(!s || s.paused)return;
            const ids={};
            for(const row of s.workers.filter(w=>w.runtime==='opencode')) {
                const id=await current(row.id);
                if(id)ids[row.id]=id;
            }
            if(Object.keys(ids).length)await run('python3',[path.join(__dirname,'archive-opencode.py'),JSON.stringify(ids)],{timeout:18000});
        } catch(e){console.error('OpenCode archive sweep:',e.message.split('\n')[0]);}
        finally{running=false;}
    }
    setTimeout(sweep,2000).unref();setInterval(sweep,15000).unref();
}
module.exports = {current,list,startArchiving};
