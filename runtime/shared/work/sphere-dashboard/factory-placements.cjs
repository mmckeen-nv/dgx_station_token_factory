// Merge independently published worker drawings without discarding stations still being laid out.
const fs=require('node:fs');
const path=require('node:path');
function merge(graph,folder,state){
  const file=path.join(folder,'tile-plan.json');
  if(!fs.existsSync(file))return;
  const plan=JSON.parse(fs.readFileSync(file,'utf8').replace(/^\uFEFF/,''));
  if(!Array.isArray(plan.tiles)||!plan.tiles.length)return;
  if(![plan.width,plan.height].every(v=>Number.isInteger(v)&&v>0&&v<=512))throw Error('Invalid tile grid');
  const nodes=new Map(graph.nodes.map(n=>[n.id,n])),ids=new Set(),occupied=new Set();
  const placements={};
  for(const t of plan.tiles){
    if(typeof t.id!=='string'||!/^[\w-]{1,80}$/.test(t.id)||ids.has(t.id))throw Error('Invalid tile identity');
    ids.add(t.id);
    const rotated=[90,270].includes(t.rotation||0),w=rotated?t.h:t.w,h=rotated?t.w:t.h;
    if(![0,90,180,270].includes(t.rotation||0)||![t.x,t.y,w,h].every(Number.isInteger)||t.x<0||t.y<0||w<1||h<1||t.x+w>plan.width||t.y+h>plan.height)throw Error('Invalid tile bounds');
    for(let y=t.y;y<t.y+h;y++)for(let x=t.x;x<t.x+w;x++){
      const cell=y*plan.width+x;if(occupied.has(cell))throw Error('Overlapping worker tiles');
      occupied.add(cell);
    }
    if(nodes.has(t.id))placements[t.id]=[t.x+w/2,t.y+h/2];
  }
  const previous=state.positionSources||{};
  const next={};
  for(const [id,coords] of Object.entries(placements)){
    const n=nodes.get(id),network=[n.x,n.y],prior=previous[id];
    const tileChanged=!prior||String(prior.tile)!==String(coords);
    const networkChanged=prior&&String(prior.network)!==String(network);
    const source=tileChanged?'tile':networkChanged?'network':prior.source;
    next[id]={network,tile:coords,source};
    if(source==='tile')[n.x,n.y]=coords;
  }
  return next;
}
module.exports={merge};
