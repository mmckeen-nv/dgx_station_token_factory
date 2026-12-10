"""Minimum product decomposition, not a supplied layout or process solution."""
REQUIRED = {
    'door_outer','door_inner','door_shell','door_card','trimmed_door',
    'floor_pan','body_side','roof_panel','hood_panel','tailgate_panel',
    'body_in_white','painted_body','dashboard','seat_set','chassis_assembly',
    'married_vehicle','assembled_vehicle','car_passed'
}

def validate_product(plan):
    graph=plan['network'];recipes=graph['recipes'];raw=set(plan['raw_materials'])
    battery_enabled=plan.get('battery_assembly_enabled') or any(BATTERY_PARTS & set(r['output']) for r in recipes)
    required=REQUIRED | (BATTERY_PARTS if battery_enabled else set())
    producers={i:[r for r in recipes if r['output'].get(i,0)>r['input'].get(i,0)] for i in required}
    missing=sorted(i for i in required if not producers[i])
    if missing:raise ValueError('Automotive detail missing manufactured items: '+', '.join(missing))
    if raw & required:raise ValueError('Required in-house subassemblies cannot be purchased as finished kits: '+', '.join(sorted(raw & required)))
    # Backward BOM dependency: decorative outputs do not satisfy the commission.
    needed={'car_passed'}
    while True:
        previous=set(needed)
        for r in recipes:
            if any(i in needed and q>r['input'].get(i,0) for i,q in r['output'].items()):needed.update(r['input'])
        if previous==needed:break
    disconnected=sorted(required-needed)
    if disconnected:raise ValueError('Required parts do not feed a tested vehicle: '+', '.join(disconnected))
    # Every required intermediate must have a real item-specific transport chain
    # from a producer to a consuming process (storage hops are allowed).
    for item in required-{'car_passed'}:
        sources={r['node'] for r in producers[item]}
        targets={r['node'] for r in recipes if r['input'].get(item,0)>r['output'].get(item,0)}
        reached=set(sources)
        while True:
            following=reached|{e['to'] for e in graph['edges'] if e['from'] in reached and e['item']==item}
            if following==reached:break
            reached=following
        if not targets & (reached-sources):raise ValueError('Missing physical material flow for '+item)
    if battery_enabled:validate_battery(plan)
    return {'required_parts':len(required),'connected_to_tested_vehicle':True}


BATTERY_PARTS={'battery_cell_checked','battery_module_untested','battery_module_passed','battery_pack_untested','battery_pack_passed'}
def validate_battery(plan):
    graph=plan['network'];recipes=graph['recipes'];nodes={n['id']:n for n in graph['nodes']}
    if 'battery_cell' not in plan['raw_materials']:raise ValueError('Battery assembly requires purchased battery_cell supply')
    if plan['raw_materials'].get('battery_module',{}).get('per_shift',0)>0:raise ValueError('Stop new finished battery_module purchasing when assembling batteries')
    for before,after in [('battery_module_untested','battery_module_passed'),('battery_pack_untested','battery_pack_passed')]:
        tests=[r for r in recipes if r['output'].get(after,0)>r['input'].get(after,0)]
        if not tests or any(nodes[r['node']].get('shop')!='battery_test' or not r['input'].get(before) or r['output'][after]>r['input'][before] for r in tests):
            raise ValueError('Only a battery_test station consuming '+before+' may produce '+after)
    chassis=[r for r in recipes if r['output'].get('chassis_assembly',0)>r['input'].get('chassis_assembly',0)]
    if any(not r['input'].get('battery_pack_passed') or r['input'].get('battery_module') for r in chassis):raise ValueError('Every chassis must consume a tested battery_pack_passed, not purchased modules')
    inspections=[r for r in recipes if r['output'].get('battery_cell_checked',0)>r['input'].get('battery_cell_checked',0)]
    if not inspections or any(nodes[r['node']].get('shop')!='battery_inspection' or not r['input'].get('battery_cell') or r['output']['battery_cell_checked']>r['input']['battery_cell'] for r in inspections):raise ValueError('Cell inspection must consume battery_cell and produce battery_cell_checked without multiplying cells')
    modules=[r for r in recipes if r['output'].get('battery_module_untested',0)>r['input'].get('battery_module_untested',0)]
    if any(not r['input'].get('battery_cell_checked') or r['input'].get('battery_cell') for r in modules):raise ValueError('Module assembly must consume inspected cells')
    needed={'battery_pack_passed'}
    while True:
        previous=set(needed)
        for r in recipes:
            if any(i in needed and q>r['input'].get(i,0) for i,q in r['output'].items()):needed.update(r['input'])
        if needed==previous:break
    components={'battery_cell','battery_module_passed','battery_bms','battery_enclosure','battery_cooling_plate','battery_busbar'}
    if not components<=needed:raise ValueError('Pack BOM missing tested modules or engineering components: '+', '.join(sorted(components-needed)))
