"""Bounded CPU research scenarios. No network, agent launch, or acceptance authority."""
import argparse,math,random,json,heapq,hashlib,struct,base64
from pathlib import Path
R=Path(__file__).resolve().parents[1]
def write(p,d):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(d,allow_nan=False,separators=(',',':')))
def fspl(d_m,f_ghz):return 32.45+20*math.log10(max(d_m,1))+20*math.log10(f_ghz)
def blocked(a,b,box):
 lo,hi=0.,1.
 for i in range(3):
  d=b[i]-a[i];mn=box['min'][i];mx=box['max'][i]
  if abs(d)<1e-9:
   if a[i]<mn or a[i]>mx:return False
  else:
   u,v=(mn-a[i])/d,(mx-a[i])/d;lo=max(lo,min(u,v));hi=min(hi,max(u,v))
   if lo>hi:return False
 return hi>0 and lo<1

def radio(seed=613):
 rng=random.Random(seed);buildings=[]
 for x in range(5):
  for z in range(5):
   h=rng.randint(18,65);buildings.append({'id':f'B{x}{z}','min':[x*100+18,0,z*100+18],'max':[x*100+78,h,z*100+78]})
 sites=[{'id':'North','p':[50,72,50]},{'id':'South','p':[450,72,450]},{'id':'Central','p':[250,76,250]},{'id':'West infill','p':[50,74,450]},{'id':'East infill','p':[450,74,50]}]
 def link(p,s,f):
  d=math.dist(p,s['p']);walls=sum(blocked(s['p'],p,b) for b in buildings);loss=fspl(d,f)+min(70,walls*18);return {'rx_dbm':46-loss,'distance_m':d,'obstructions':walls}
 def sample(p,f,ns):
  links=[link(p,s,f) for s in sites[:ns]];i=max(range(ns),key=lambda i:links[i]['rx_dbm']);l=links[i];signal=10**(l['rx_dbm']/10);noise=10**((-174+10*math.log10(100e6)+7)/10);interference=sum(10**(x['rx_dbm']/10)*.1 for j,x in enumerate(links) if j!=i);sinr=10*math.log10(signal/(noise+interference));return dict(p=p,site=i,**l,sinr_db=sinr,upper_bound_mbps=100*math.log2(1+10**(sinr/10)))
 scenarios=[]
 for f,ns in [(7,3),(28,3),(100,3),(28,5)]:
  points=[]
  for x in range(0,501,10):
   for z in range(0,501,10):
    p=[x,1.5,z]
    if not any(all(b['min'][i]<=p[i]<=b['max'][i] for i in [0,2]) for b in buildings):points.append(sample(p,f,ns))
  route=[sample([i*5,1.5,98],f,ns) for i in range(101)]+[sample([500,1.5,98+i*4],f,ns) for i in range(101)]
  distance=0
  for i,p in enumerate(route):
   if i:distance+=math.dist(route[i-1]['p'],p['p'])
   p['distance_along_m']=distance
  scenarios.append({'name':f'{f} GHz · {ns} sites','frequency_ghz':f,'sites':ns,'samples':points,'route':route,'coverage_percent':100*sum(p['sinr_db']>=0 for p in points)/len(points),'mean_upper_bound_mbps':sum(p['upper_bound_mbps'] for p in points)/len(points)})
 return {'seed':seed,'buildings':buildings,'sites':sites,'scenarios':scenarios,'eirp_dbm':46,'bandwidth_mhz':100,'noise_figure_db':7,'obstruction_loss_db':18,'interference_activity':.1,'method':'ITU-R P.525 free-space link budget + explicit synthetic cuboid obstruction loss; Shannon bound with 10% cochannel interference activity. Experimental candidate-band study, not a standardized 6G channel model.','limitations':['Synthetic 500 × 500 m city. Obstacles are geometric line intersections, not calibrated ray-traced materials.','No diffraction, multipath, beam scheduling, atmospheric/rain absorption, mobility fading or protocol overhead. Shannon bounds are not measured throughput.','The 100 GHz scenario is exploratory; no validated 6G system-performance claim.']}
PORTS=[('LA',-118.25,33.74),('Shanghai',121.5,31.2),('Singapore',103.8,1.3),('Mumbai',72.8,18.9),('Suez',32.55,29.9),('Rotterdam',4.1,51.95),('New York',-74,40.7),('Panama',-79.6,9.0),('Santos',-46.3,-24),('Cape Town',18.4,-33.9),('Sydney',151.2,-33.9),('Dubai',55,25)]
def km(a,b):
 lon,lat=map(math.radians,a);lo,la=map(math.radians,b);v=math.sin((la-lat)/2)**2+math.cos(lat)*math.cos(la)*math.sin((lo-lon)/2)**2;return 6371*2*math.asin(min(1,math.sqrt(v)))
def logistics(seed=741,days=120):
 rng=random.Random(seed);ports=[{'id':i,'name':n,'lon':x,'lat':y} for i,(n,x,y) in enumerate(PORTS)]
 # Coarse shipping waypoints are explicit, not unconstrained straight port-to-port chords.
 definitions=[(0,1,[[-150,35],[180,35],[140,31]]),(1,2,[[124,22],[115,12],[108,3]]),(2,3,[[95,5],[80,6]]),(3,4,[[65,12],[50,12],[43,12],[37,22]]),(4,5,[[32.4,31.3],[20,35],[-5,36],[-10,45]]),(5,6,[[-10,50],[-40,45]]),(6,7,[[-70,30],[-75,18],[-80,12]]),(7,0,[[-82,7],[-100,15],[-115,27]]),(7,8,[[-70,13],[-45,5],[-35,-10]]),(8,9,[[-20,-30]]),(9,3,[[25,-36],[45,-15],[60,0]]),(9,2,[[35,-38],[70,-20],[95,-5]]),(2,10,[[105,-7],[115,-15],[130,-25],[153,-28]]),(3,11,[[65,15],[58,22],[56,25]]),(0,10,[[-150,5],[-175,-20],[170,-30]])]
 lanes=[]
 for i,(a,b,way) in enumerate(definitions):
  pts=[[ports[a]['lon'],ports[a]['lat']]]+way+[[ports[b]['lon'],ports[b]['lat']]];dist=sum(km(x,y) for x,y in zip(pts,pts[1:]));lanes.append({'id':i,'a':a,'b':b,'waypoints':pts,'km':dist,'days':dist/(18*1.852*24),'capacity_teu_day':160})
 events=[]
 for i,kind in enumerate(['Weather','Policy closure','Conflict disruption','Supply interruption']*5):
  start=rng.randint(7,95);events.append({'id':i,'type':kind,'lane':rng.randrange(len(lanes)),'start':start,'end':start+rng.randint(3,12),'delay_factor':1.8 if kind=='Weather' else 1,'closed':kind in ['Policy closure','Conflict disruption'],'synthetic':True})
 orders=[{'id':f'C{i+1:03}','origin':(a:=rng.randrange(len(ports))),'destination':rng.choice([k for k in range(len(ports)) if k!=a]),'release':rng.randrange(40),'teu':rng.choice([10,20,40]),'commodity':rng.choice(['Electronics','Medical supplies','Machine tools','Components','Food'])} for i in range(100)]
 def run(adaptive):
  state=[dict(o,node=o['origin'],leg=None,remaining=0,delivered=None,history=[]) for o in orders];frames=[]
  def active(day,l):return [e for e in events if e['lane']==l and e['start']<=day<e['end']]
  def path(start,end,day):
   q=[(0,start,[])];seen=set()
   while q:
    cost,n,p=heapq.heappop(q)
    if n==end:return p
    if n in seen:continue
    seen.add(n)
    for l in lanes:
     if n not in [l['a'],l['b']]:continue
     es=active(day,l['id']) if adaptive else []
     if any(e['closed'] for e in es):continue
     nxt=l['b'] if l['a']==n else l['a'];heapq.heappush(q,(cost+l['days']*max([e['delay_factor'] for e in es]+[1]),nxt,p+[(l['id'],nxt)]))
   return []
  for day in range(days):
   capacity={l['id']:l['capacity_teu_day'] for l in lanes};positions=[]
   for s in state:
    if day<s['release'] or s['delivered'] is not None:continue
    if s['leg']:
     s['remaining']-=1
     if s['remaining']<=0:
      s['node']=s['leg']['to'];s['leg']=None
      if s['node']==s['destination']:s['delivered']=day;continue
    if not s['leg']:
     p=path(s['node'],s['destination'],day)
     if p:
      lid,nxt=p[0];es=active(day,lid)
      supply=any(e['type']=='Supply interruption' for e in es) and s['node']==s['origin']
      if not supply and not any(e['closed'] for e in es) and capacity[lid]>=s['teu']:
       duration=math.ceil(lanes[lid]['days']*max([e['delay_factor'] for e in es]+[1]));s['leg']={'lane':lid,'from':s['node'],'to':nxt,'duration':duration};s['remaining']=duration;capacity[lid]-=s['teu'];s['history'].append({'day':day,**s['leg']})
    positions.append({'id':s['id'],'node':s['node'],'leg':s['leg'],'progress':1-s['remaining']/s['leg']['duration'] if s['leg'] else 0,'teu':s['teu']})
   delivered=[s for s in state if s['delivered'] is not None];frames.append({'day':day,'positions':positions,'released':sum(s['release']<=day for s in state),'delivered':len(delivered),'in_transit':sum(s['leg'] is not None for s in state),'waiting':sum(s['release']<=day and s['delivered'] is None and s['leg'] is None for s in state),'events':[e['id'] for e in events if e['start']<=day<e['end']]})
  complete=[s for s in state if s['delivered'] is not None];return {'name':'Adaptive rerouting' if adaptive else 'Static shortest path','frames':frames,'orders':state,'delivered':len(complete),'mean_transit_days':sum(s['delivered']-s['release'] for s in complete)/len(complete) if complete else None}
 return {'seed':seed,'ports':ports,'lanes':lanes,'events':events,'policies':[run(False),run(True)],'limitations':['Synthetic cargo, capacities, weather, policy, conflict and supply events. These are scenario injections, not current affairs or forecasts.','Distances use spherical waypoint legs. Coarse illustrative shipping lanes are not navigation charts; no bathymetry or legal passage analysis.','Daily discrete-event model; affected departures wait or reroute. Already-departed legs retain their departure-time travel duration.']}

def main():
 p=argparse.ArgumentParser();p.add_argument('--kind',choices=['radio','logistics'],required=True);p.add_argument('--seed',type=int,default=613);p.add_argument('--output',type=Path,required=True);a=p.parse_args();d=radio(a.seed) if a.kind=='radio' else logistics(a.seed);write(a.output,d);print(json.dumps({'kind':a.kind,'output':str(a.output),'seed':a.seed}))
if __name__=='__main__':main()
