from pathlib import Path
import json,sys,tempfile
from engine import load_plan

def legacy_buffer_note(plan):
 nodes={n.get('id'):n for n in plan.get('network',{}).get('nodes',[]) if isinstance(n,dict)}
 mismatches=[]
 for tile in plan.get('floor',{}).get('tiles',[]):
  node=nodes.get(tile.get('id')) if isinstance(tile,dict) else None
  if node and 'buffer' in tile and tile['buffer']!=node.get('buffer'):
   mismatches.append(f"{tile['id']}: tile={tile['buffer']}, node={node.get('buffer')}")
 if not mismatches:return None
 detail='; '.join(mismatches[:24])
 if len(mismatches)>24:detail+=f'; {len(mismatches)-24} more mismatches in the candidate'
 return ('NOTE: floor.tiles[].buffer is ignored legacy metadata. Operating capacity uses '
         'network.nodes[].buffer, limited by paid physical floor capacity. '+detail)

def main(args=None):
 args=sys.argv[1:] if args is None else args
 candidate=Path(args[0]) if args else Path('C:/Swarm/work/windows-01/deliverables/job-000000/automotive-factory/automotive-plan.json')
 try:
  source=candidate.read_bytes()
  note=legacy_buffer_note(json.loads(source.decode('utf-8-sig')))
  if note:print(note)
  with tempfile.TemporaryDirectory() as tmp:
   folder=Path(tmp);(folder/'automotive-plan.json').write_bytes(source);plan=load_plan(folder)
  print('PASS',candidate,len(plan['network']['recipes']),'recipes',len(plan['floor']['routes']),'material routes')
  return 0
 except Exception as exc:
  print('REJECT',candidate,type(exc).__name__,str(exc))
  if any(term in str(exc) for term in ('Each material edge','Missing item-specific physical routes','purchased','material path','fixed aisle','material router')):
   print('To compile the connections implied by your saved BOM, run this in the candidate directory using a fresh filename: factory-route "'+candidate.name+'" next-validated-layout.json --from-recipes')
   print('Resolve any reported ambiguous suppliers or disconnected aisles, run factory-check next-validated-layout.json, then review and publish your passing candidate yourself.')
  return 1

if __name__=='__main__':sys.exit(main())
