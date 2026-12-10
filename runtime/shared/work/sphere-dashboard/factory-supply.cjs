// Quantities are BOM lots (one coil allotment, tube set, fin set, compressor or controller).
const items=['steel_coil','copper_tube','aluminium_fins','compressor','electronics'];
const defaults={
  steel_coil:[24,48,3600],copper_tube:[24,48,5400],aluminium_fins:[24,48,3600],
  compressor:[20,40,7200],electronics:[20,40,7200]
};
function policy(item,overrides){
  const [trigger,target,lead]=defaults[item],p=overrides?.[item]||{};
  const range=(n,low,high)=>Number.isInteger(n)&&n>=low&&n<=high;
  const reorder=range(p.reorder_point,0,500)?p.reorder_point:trigger;
  return {reorder,target:range(p.target,reorder+1,1000)?p.target:Math.max(target,reorder+1),lead};
}
function balances(s,shift,rules){
  return items.map(item=>{
    const onHand=Object.values(s.stock).reduce((v,bin)=>v+(bin[item]||0),0);
    const moving=s.transit.reduce((v,e)=>v+(e.item===item?e.qty:0),0);
    const open=s.purchasing.open.filter(o=>o.item===item);
    return {item,onHand,moving,ordered:open.reduce((v,o)=>v+o.remaining,0),nextDue:open[0]?.due,
      received:s.purchasing.received[item]||0,used:s.purchasing.used[item]||0,opening:s.purchasing.opening[item]||0,
      ...policy(item,rules),supplyPerShift:shift.raw_arrivals.filter(a=>a.item===item)
      .reduce((n,a)=>n+Math.floor(a.qty*(s.controls.material===item?s.controls.supply/100:1)),0)};
  });
}
function init(s,shift,rules){
  if(s.purchasing)return;
  s.purchasing={seq:0,open:[],closed:[],received:{},used:{},opening:{},nextReview:s.time+1};
  for(const b of balances(s,shift,rules))s.purchasing.opening[b.item]=b.onHand+b.moving;
}
function order(s,item,qty,lead,by){
  const po={id:++s.purchasing.seq,item,qty,remaining:qty,created:s.time,due:s.time+lead,by};
  s.purchasing.open.push(po);return po;
}
function review(s,shift,rules){
  if(s.time<s.purchasing.nextReview)return;
  s.purchasing.nextReview=s.time+300;
  for(const b of balances(s,shift,rules)){
    const position=b.onHand+b.moving+b.ordered;
    if(position<=b.reorder)order(s,b.item,Math.ceil(b.target-position),b.lead,'Reorder policy');
  }
}
function receive(s,item,capacity,space){
  let delivered=0;
  for(const po of s.purchasing.open){
    if(po.item!==item||po.due>s.time)continue;
    const q=Math.min(capacity-delivered,space-delivered,po.remaining);
    if(q<=0)break;
    po.remaining-=q;delivered+=q;
    if(!po.remaining)s.purchasing.closed.push({...po,closed:s.time});
  }
  s.purchasing.closed=s.purchasing.closed.slice(-25);
  s.purchasing.open=s.purchasing.open.filter(po=>po.remaining>0);
  s.purchasing.received[item]=(s.purchasing.received[item]||0)+delivered;
  return delivered;
}
module.exports={balances,init,review,receive,items,policy,order};
