"""Prospective automotive payroll and engineering work packages, in simulated USD."""
from math import ceil, floor

WAGE_SOURCE = 'https://www.bls.gov/oes/2025/may/oessrci.htm'
BENEFITS_SOURCE = 'https://www.bls.gov/news.release/archives/ecec_09092026.htm'
BENEFITS_PER_WAGE_DOLLAR = 16.12 / 32.50
HOUR = 3600
DAY = 24 * HOUR
# U.S. motor vehicle manufacturing, median hourly wages, May 2025 (SOC code).
RATES = {
    'general_manager': ('11-1021', 77.40),
    'production_manager': ('11-3051', 63.25),
    'shift_supervisor': ('51-1011', 41.49),
    'buyer': ('13-1020', 40.08),
    'accountant': ('13-2011', 46.95),
    'hr_specialist': ('13-1071', 41.89),
    'maintenance_mechanic': ('49-9041', 39.33),
    'custodian': ('37-2011', 21.99),
    'logistics_operator': ('53-7062', 25.00),
    'press_operator': ('51-4031', 31.87),
    'weld_operator': ('51-4122', 22.33),
    'paint_operator': ('51-9124', 31.75),
    'assembler': ('51-2000', 33.14),
    'electrical_assembler': ('51-2020', 30.25),
    'quality_inspector': ('51-9061', 35.24),
    'vehicle_engineer': ('17-2141', 58.50),
    'software_developer': ('15-1252', 82.87),
    'engineering_manager': ('11-9041', 82.13),
}
SHOP_ROLES = {
    'receiving': 'logistics_operator', 'shipping': 'logistics_operator',
    'blanking': 'press_operator', 'stamping': 'press_operator',
    'body_weld': 'weld_operator', 'paint': 'paint_operator',
    'battery_inspection': 'quality_inspector', 'battery_test': 'quality_inspector',
    'test': 'quality_inspector', 'battery_assembly': 'electrical_assembler',
}
# Planning assumptions for one concurrently active work cell, not measured takt studies.
SHOP_CREWS = {
    'receiving': 3, 'shipping': 3, 'blanking': 2, 'stamping': 3,
    'body_weld': 5, 'paint': 4, 'trim': 5, 'chassis': 4, 'marriage': 3,
    'final_assembly': 6, 'test': 2, 'battery_inspection': 2,
    'battery_assembly': 3, 'battery_test': 2,
}


def _sizes(p):
    shops = {n['id']: n.get('shop') for n in p['network']['nodes']}
    sizes = {}
    for recipe in p['network']['recipes']:
        for pool in recipe.get('resources', {}):
            sizes[pool] = max(sizes.get(pool, 1), SHOP_CREWS.get(shops[recipe['node']], 1))
    return sizes


def crew_size(p, name):
    return _sizes(p).get(name, 1)


def _pool_people(p, sizes):
    pools = {name: spec['count'] for name, spec in p['resources'].items() if spec.get('human')}
    relief = _staff(p).get('pool_relief', {})
    if not isinstance(relief, dict) or any(
            name not in pools or type(q) is not int or not 0 <= q <= 20000
            for name, q in relief.items()):
        raise ValueError('pool_relief requires existing human pools and nonnegative whole people')
    return {name: crews * sizes.get(name, 1) + relief.get(name, 0)
            for name, crews in pools.items()}


def available_crews(p, name, availability_fraction=1.0):
    spec = p['resources'][name]
    if not spec.get('human') or availability_fraction >= 1:
        return spec['count']
    sizes = _sizes(p)
    people = _pool_people(p, sizes)
    # Round absences once for the plant, then distribute by largest remainder.
    # Rounding down attendance independently in every small shop overstates absences.
    missing = {k: n * (1 - max(0., availability_fraction)) for k, n in people.items()}
    absent = {k: floor(n) for k, n in missing.items()}
    extra = floor(sum(missing.values()) + 0.5) - sum(absent.values())
    for k in sorted(people, key=lambda k: (-(missing[k]-absent[k]), k))[:extra]:
        absent[k] += 1
    return min(spec['count'], (people[name] - absent[name]) // sizes.get(name, 1))


MODELS = ('Car', 'Truck', 'Van')
# Estimated work hours for a scoped change to each existing platform (not a new platform).
ENGINEERING_HOURS = {
    'software_developer': {'Car': 1600, 'Truck': 2000, 'Van': 1200},
    'vehicle_engineer': {'Car': 2400, 'Truck': 3200, 'Van': 2000},
}
BENCHES_PER_LAB = 8
BENEFIT_FACTOR = 1 + BENEFITS_PER_WAGE_DOLLAR


def _staff(p):
    plan = p.get('workforce', {})
    if not isinstance(plan, dict) or set(plan) - {'support', 'lab_staff', 'focus', 'pool_roles', 'pool_relief'}:
        raise ValueError('workforce accepts support, lab_staff, focus, pool_roles and pool_relief')
    return plan


def compile_schedule(p):
    """Resolve worker-authored machine resource pools, coverage and optional engineering lab."""
    plan = _staff(p)
    nodes = {n['id']: n.get('shop') for n in p['network']['nodes']}
    labs = [n for n, shop in nodes.items() if shop == 'research_development']
    shop_by_pool = {}
    for recipe in p['network']['recipes']:
        for pool in recipe.get('resources', {}):
            shop_by_pool.setdefault(pool, nodes[recipe['node']])
    # Where one worker handles multiple operations, use their primary station once.
    resources = {k: v for k, v in p['resources'].items() if v.get('human')}
    roles = plan.get('pool_roles', {})
    direct_roles = set(SHOP_ROLES.values()) | {'assembler'}
    if not isinstance(roles, dict) or any(
            pool not in resources or role not in direct_roles for pool, role in roles.items()):
        raise ValueError('pool_roles must assign existing human pools to production occupations')
    rows = []
    def row(name, role, seats, schedule):
        if type(seats) is not int or not 0 <= seats <= 20000:
            raise ValueError(f'Invalid employee count for {name}')
        soc, wage = RATES[role]
        rows.append(dict(pool=name, role=role, soc=soc, staffed=seats, schedule=schedule,
                         wage=wage, hourly_cost=wage*BENEFIT_FACTOR,
                         weekly_fte=round(seats*(4.2 if schedule == 'continuous' else 1), 2),
                         cost_basis='BLS OEWS May 2025 wage + June 2026 manufacturing benefits'))
    sizes = _sizes(p)
    people = _pool_people(p, sizes)
    for name, spec in resources.items():
        inferred = SHOP_ROLES.get(shop_by_pool.get(name), 'assembler')
        row(name, roles.get(name, inferred), people[name], 'continuous')
        rows[-1].update(crew_size=sizes.get(name, 1), crew_count=spec['count'],
                        relief=people[name] - sizes.get(name, 1)*spec['count'])
    seats = sum(people.values())
    defaults = {
        'shift_supervisor': max(1, ceil(seats/20)),
        'maintenance_mechanic': max(1, ceil(seats/30)),
        'custodian': max(1, ceil(seats/50)),
        'general_manager': 1,
        'production_manager': max(1, ceil(seats/100)),
        'accountant': max(1, ceil(seats/150)),
        'buyer': max(1, ceil(seats/75)),
        'hr_specialist': max(1, ceil(seats/150)),
    }
    if labs:
        defaults['engineering_manager'] = max(1, ceil(len(labs)/4))
    support = plan.get('support', {})
    if not isinstance(support, dict) or set(support)-defaults.keys():
        raise ValueError('Unknown support occupation or missing research_development station')
    for role, minimum in defaults.items():
        count = support.get(role, minimum)
        if type(count) is not int or count < 0:
            raise ValueError(f'Invalid support headcount for {role}')
        # The authored schedule can request extra coverage. Automatically fund
        # mandatory coverage as crews grow, including pre-existing layouts.
        count = max(minimum, count)
        schedule = 'continuous' if role in ('shift_supervisor', 'maintenance_mechanic', 'custodian') else 'weekday'
        row('support/'+role, role, count, schedule)
    lab_staff = plan.get('lab_staff', {})
    if not isinstance(lab_staff, dict) or set(lab_staff) - ENGINEERING_HOURS.keys():
        raise ValueError('lab_staff accepts software_developer and vehicle_engineer')
    focus = plan.get('focus', {})
    if (not isinstance(focus, dict) or set(focus) - ENGINEERING_HOURS.keys()
            or any(model not in MODELS for model in focus.values())):
        raise ValueError('focus must assign an engineering occupation to Car, Truck or Van')
    team = {}
    starts = {}
    for role in ENGINEERING_HOURS:
        headcount = lab_staff.get(role, 2*len(labs))
        row('rd/'+role, role, headcount, 'weekday')
        team[role] = headcount
        starts[role] = focus.get(role, 'Car')
    if sum(team.values()) > len(labs)*BENCHES_PER_LAB:
        raise ValueError('R&D engineering headcount exceeds installed lab benches')
    # Precompute the two payroll schedules once per engine advance.
    schedules = {}
    for office_open in (False, True):
        active = [r for r in rows if r['schedule'] == 'continuous' or office_open]
        schedules[office_open] = {
            'pool_rates': [(r['pool'], r['staffed']*r['hourly_cost']/HOUR) for r in active],
            'wages': sum(r['staffed']*r['wage']/HOUR for r in active),
            'paid_hours': sum(r['staffed'] for r in active)/HOUR,
        }
    return dict(rows=rows, schedules=schedules, labs=labs, team=team, starts=starts)


def validate(p):
    compile_schedule(p)


def _office_open(second):
    # Day zero begins Monday at 00:00 on the simulation clock.
    return second//DAY % 7 < 5 and 8 <= second%DAY//HOUR < 16


def tick(s, schedule):
    """Book (time-1, time] exactly once. Call after engine increments time."""
    second = s['time']-1
    w = s.setdefault('workforce', {})
    if not w:
        w.update(started_at=second, through=second, wages=0., benefits=0.,
                 paid_hours=0., projects={})
    if w['through'] >= s['time']:
        return
    on_duty = _office_open(second)
    pay = schedule['schedules'][on_duty]
    wages = pay['wages']
    w['wages'] += wages
    w['benefits'] += wages * BENEFITS_PER_WAGE_DOLLAR
    w['paid_hours'] += pay['paid_hours']
    for key in ('business', 'cost_ledger'):
        if key in s:
            book = s[key]
            book['labor_cash'] += wages * BENEFIT_FACTOR
            spend = book['labor_spend']
            for pool, charge in pay['pool_rates']:
                spend[pool] = spend.get(pool, 0.) + charge
    w['through'] = s['time']
    if not on_duty or not schedule['labs']:
        return
    attendance = 1 - s.get('controls', {}).get('absence', 0)/100
    for role, count in schedule['team'].items():
        remaining_time = count * attendance / HOUR
        # An engineering team starts with Hermes's selected vehicle and then
        # takes the remaining packages in sequence as capacity becomes available.
        first = MODELS.index(schedule['starts'][role])
        for model in MODELS[first:] + MODELS[:first]:
            if remaining_time <= 0:
                break
            project = w['projects'].setdefault(f'{role}/{model}', {'hours': 0., 'labor_cost': 0.})
            target = ENGINEERING_HOURS[role][model]
            worked = min(remaining_time, max(0., target-project['hours']))
            project['hours'] += worked
            project['labor_cost'] += worked * RATES[role][1] * BENEFIT_FACTOR
            remaining_time -= worked
            if project['hours'] >= target:
                project.setdefault('finished_at', s['time'])


def view(p,s):
    roster = compile_schedule(p)
    state = s.get('workforce', {})
    rows = roster['rows']
    projects = []
    for role, models in ENGINEERING_HOURS.items():
        for model, target in models.items():
            done = state.get('projects', {}).get(f'{role}/{model}', {})
            projects.append(dict(role=role, model=model, target_hours=target,
                                 estimated_labor_cost=round(target*RATES[role][1]*BENEFIT_FACTOR, 2),
                                 hours=done.get('hours', 0.), labor_cost=done.get('labor_cost', 0.),
                                 finished_at=done.get('finished_at')))
    return dict(started_at=state.get('started_at'), wages=state.get('wages', 0.),
                benefits=state.get('benefits', 0.), paid_hours=state.get('paid_hours', 0.),
                weekly_fte=round(sum(r['weekly_fte'] for r in rows), 2),
                on_duty=sum(r['staffed'] for r in rows if
                            r['schedule']=='continuous' or _office_open(s['time'])),
                labor_rates=rows, projects=projects,
                lab=dict(stations=roster['labs'], benches=BENCHES_PER_LAB*len(roster['labs']),
                         staff=roster['team'], priority=roster['starts'], open=_office_open(s['time'])),
                wage_source=WAGE_SOURCE, benefits_source=BENEFITS_SOURCE)
