'use strict'
const fs = require('node:fs/promises')
const path = require('node:path')
const { execFile } = require('node:child_process')
const { promisify } = require('node:util')
const run = promisify(execFile)
function wattsFromCsv(text) {
  const values = String(text).trim().split('\n').map(v => /^\d+(?:\.\d+)?$/.test(v.trim()) ? Number(v.trim()) : NaN)
  return values.length && values.every(v => Number.isFinite(v) && v >= 0) ? values.reduce((a,b) => a+b, 0) : null
}
async function readStationPower(station) {
  const query = async field => {
    const args = ['--query-gpu='+field, '--format=csv,noheader,nounits']
    const remote = station.sshHost
    if (remote && !/^[a-zA-Z0-9_.@-]+$/.test(remote)) throw new Error('Invalid station SSH host')
    const result = await run(remote ? 'ssh' : 'nvidia-smi', remote ? ['-o','BatchMode=yes','-o','ConnectTimeout=3','--',remote,'nvidia-smi',...args] : args, {timeout:4000,maxBuffer:16384})
    return wattsFromCsv(result.stdout)
  }
  // Current DGX Station has one superchip module. Do not add GPU power on top
  // of module power: the module already includes it.
  try { const watts=await query('module.power.draw.average');if(watts!==null)return {watts,scope:'module'} } catch {}
  const watts=await query('power.draw')
  if(watts===null)throw new Error('Power telemetry unavailable')
  return {watts,scope:'gpu'}
}
class PowerCost {
  constructor({file,epochProvider=async()=>null,stations=[{id:'local'}],expectedStations=2,estimatedStationMultiplier=1,rate=0.18,reader=readStationPower,now=Date.now,maxGapMs=20000}={}) {
    this.file=file;this.epochProvider=epochProvider;this.stations=stations;this.expectedStations=expectedStations;this.rate=rate;this.multiplier=estimatedStationMultiplier;this.reader=reader;this.now=now;this.maxGapMs=maxGapMs;this.previous=new Map();this.data=null;this.result=null
  }
  async sample() {
    if(this.pending)return this.pending
    this.pending=this.collect().finally(()=>{this.pending=null})
    return this.pending
  }
  async collect() {
    const epoch=await this.epochProvider()
    if(!this.data){try{this.data=JSON.parse(await fs.readFile(this.file,'utf8'))}catch{}}
    if(!this.data||this.data.epoch!==epoch||!this.data.stations){this.data={epoch,startedAt:new Date(this.now()).toISOString(),stations:{}};this.previous.clear()}
    const readings=await Promise.all(this.stations.map(async station=>{
      try {const value=await this.reader(station);return {...value,id:station.id}}catch{return {id:station.id,watts:null,scope:null}}
    }))
    const at=this.now()
    for(const r of readings){
      const entry=this.data.stations[r.id]||{kwh:0,observedMs:0,gapMs:0}
      const previous=this.previous.get(r.id)
      const dt=previous?at-previous.at:0
      if(previous&&dt>0){
        if(dt<=this.maxGapMs&&r.watts!==null&&previous.watts!==null&&r.scope===previous.scope){entry.kwh+=(previous.watts+r.watts)/2*dt/3600000000;entry.observedMs+=dt}
        else entry.gapMs+=dt
      }
      this.previous.set(r.id,{at,...r});this.data.stations[r.id]=entry
    }
    this.data.sampledAt=new Date(at).toISOString()
    if(this.file){await fs.mkdir(path.dirname(this.file),{recursive:true});await fs.writeFile(this.file+'.tmp',JSON.stringify(this.data),{mode:0o600});await fs.rename(this.file+'.tmp',this.file)}
    const kwh=this.stations.reduce((sum,s)=>sum+this.data.stations[s.id].kwh,0),connected=readings.filter(r=>r.watts!==null).length
    return this.result={state:connected?'measured':'unavailable',measuredKwh:kwh,kwh:kwh*this.multiplier,usd:kwh*this.multiplier*this.rate,rate:this.rate,multiplier:this.multiplier,measuredWatts:connected?readings.reduce((sum,r)=>sum+(r.watts||0),0):null,watts:connected?readings.reduce((sum,r)=>sum+(r.watts||0),0)*this.multiplier:null,connected,expectedStations:this.expectedStations,partial:connected<this.expectedStations||this.stations.some(s=>this.data.stations[s.id].gapMs>0),startedAt:this.data.startedAt,sampledAt:this.data.sampledAt,stations:readings.map(r=>({...r,...this.data.stations[r.id]}))}
  }
  start(){this.sample().catch(()=>{});this.timer=setInterval(()=>this.sample().catch(()=>{}),5000);this.timer.unref()}
  stop(){clearInterval(this.timer)}
}
module.exports={PowerCost,wattsFromCsv,readStationPower}
