"""Require a connected, model/color-specific manufacturing process, not supplied layouts."""
from business import MODELS,COLORS,sku
STAGES={'incoming_inspection','blanking','stamping_body','stamping_closures','body_subassembly','body_joining','body_geometry_check','surface_pretreatment','e_coat','seam_sealing','primer','basecoat','clearcoat','paint_cure','paint_inspection','interior_trim','chassis_assembly','powertrain_install','marriage','final_assembly','fluids_calibration','end_of_line_test','final_inspection'}
COLOR_STAGES={'basecoat','clearcoat','paint_cure','paint_inspection','interior_trim','marriage','final_assembly','fluids_calibration','end_of_line_test','final_inspection'}
def validate_vehicles(p):
 recipes=p['network']['recipes'];edges=p['network']['edges'];raw=set(p['raw_materials'])
 if not p.get('battery_assembly_enabled'):raise ValueError('Mixed-model factory requires in-house tested battery assembly')
 route_gaps={}
 for m in MODELS:
  for color in COLORS:
   target=sku(m,color)
   if target in raw:raise ValueError('Finished vehicles cannot be purchased')
   final=[r for r in recipes if r['output'].get(target)]
   if not final or any(r.get('process_stage')!='final_inspection' or r.get('vehicle_model')!=m or r.get('paint_color')!=color for r in final):raise ValueError('Final inspected SKU required: '+target)
   needed={target};relevant=[]
   while True:
    prior=set(needed)
    relevant=[r for r in recipes if any(i in needed and q>r['input'].get(i,0) for i,q in r['output'].items())]
    for r in relevant:needed.update(r['input'])
    if prior==needed:break
   for r in relevant:
    if r.get('vehicle_model') and r['vehicle_model']!=m:raise ValueError(target+' contains another vehicle model')
    if r.get('process_stage') in COLOR_STAGES and r.get('paint_color')!=color:raise ValueError(target+' contains another paint color')
   producers={i:[r for r in relevant if r['output'].get(i,0)>r['input'].get(i,0)] for i in needed}
   ancestry_cache={}
   def ancestors(item,stack=()):
    if item in stack:raise ValueError('Cyclic manufacturing BOM: '+item)
    if item in ancestry_cache:return ancestry_cache[item]
    result=set()
    for r in producers.get(item,[]):
     result.add(r.get('process_stage'))
     for inp in r['input']:
      if inp!=item:result.update(ancestors(inp,stack+(item,)))
    ancestry_cache[item]=result
    return result
   prerequisites={'stamping_body':'blanking','stamping_closures':'blanking','body_joining':'body_subassembly','body_geometry_check':'body_joining','surface_pretreatment':'body_geometry_check','e_coat':'surface_pretreatment','seam_sealing':'e_coat','primer':'seam_sealing','basecoat':'primer','clearcoat':'basecoat','paint_cure':'clearcoat','paint_inspection':'paint_cure','interior_trim':'paint_inspection','marriage':'interior_trim','final_assembly':'marriage','fluids_calibration':'final_assembly','end_of_line_test':'fluids_calibration','final_inspection':'end_of_line_test'}
   for r in relevant:
    req=prerequisites.get(r.get('process_stage'))
    if req and not any(req in ancestors(i) for i in r['input']):raise ValueError(target+' stage '+r['process_stage']+' must follow '+req)
   missing=STAGES-{r.get('process_stage') for r in relevant if r.get('vehicle_model')==m}
   if missing:raise ValueError(target+' missing upstream manufacturing stages: '+', '.join(sorted(missing)))
   for stage in COLOR_STAGES:
    if not any(r.get('process_stage')==stage and r.get('vehicle_model')==m and r.get('paint_color')==color for r in relevant):raise ValueError(target+' lacks color-preserving '+stage)
   if 'battery_pack_passed' not in needed:raise ValueError(target+' must depend on a tested battery pack')
   for item in sorted(needed):
    sources={r['node'] for r in relevant if r['output'].get(item,0)>r['input'].get(item,0)}
    consumers={r['node'] for r in relevant if r['input'].get(item,0)>r['output'].get(item,0)}
    if item in raw:sources={'recv_raw'}
    if item==target:consumers={'outbound'}
    if not sources:raise ValueError('Unproduced material in vehicle BOM: '+item)
    reached=set(sources)
    while True:
     nxt=reached|{e['to'] for e in edges if e['item']==item and e['from'] in reached}
     if nxt==reached:break
     reached=nxt
    if consumers-reached:
     group=(tuple(sorted(sources)),tuple(sorted(consumers-reached)))
     route_gaps.setdefault(group,set()).add(item)
 if route_gaps:
  details=[]
  for (sources,targets),items in sorted(route_gaps.items()):
   names=sorted(items)
   details.append(','.join(sources)+' -> '+','.join(targets)+': '+', '.join(names[:3])+(f' (+{len(names)-3} more)' if len(names)>3 else ''))
  raise ValueError('Missing item-specific physical routes: '+'; '.join(details))
 return {'models':list(MODELS),'colors':list(COLORS),'stages_per_model':len(STAGES)}
