"""CPU full-orbit deuterium tracers in a prescribed, divergence-free circular field."""
from bisect import bisect_right
from math import acos, degrees, cos, sin, hypot, sqrt, pi

CHARGE = 1.602176634e-19
MASS = 3.3435837768e-27
DURATION = 80e-6
STEPS = 320000
SAMPLES = 800


def integrate(position, velocity, field, duration, steps, stride, inside, event=None):
    """Time-centered drift/rotate/drift Boris advance in SI units, E=0."""
    x, y, z = position
    u, v, w = velocity
    dt = duration / steps
    half = dt / 2
    scale = CHARGE / MASS * half
    original = u*u + v*v + w*w
    points = [[round(s, 5) for s in position]]
    max_error = 0.
    for step in range(1, steps + 1):
        prev=(x,y,z) if event is not None else None
        x += half*u
        y += half*v
        z += half*w
        bx, by, bz = field(x,y,z)
        a, b, c = scale*bx, scale*by, scale*bz
        k = 2 / (1 + a*a + b*b + c*c)
        h, i, j = u + v*c-w*b, v + w*a-u*c, w + u*b-v*a
        u, v, w = u+k*(i*c-j*b), v+k*(j*a-h*c), w+k*(h*b-i*a)
        x += half*u
        y += half*v
        z += half*w
        if not inside(x,y,z):
            if event is not None:
                lo,hi=0.,1.
                for _ in range(24):
                    mid=(lo+hi)*.5
                    pt=tuple(v+mid*(w-v) for v,w in zip(prev,(x,y,z)))
                    if inside(*pt):lo=mid
                    else:hi=mid
                event.update(time_us=round((step-1+hi)*dt*1e6,7),
                             velocity_m_s=[u,v,w], xyz_m=[round(v+hi*(w-v),7) for v,w in zip(prev,(x,y,z))])
            return points, max_error, True
        if step % stride == 0:
            points.append([round(x,5),round(y,5),round(z,5)])
            max_error = max(max_error,abs((u*u+v*v+w*w)/original - 1))
    return points, max_error, False


def interpolate(grid, vals, x):
    i = max(0,min(len(grid)-2,bisect_right(grid,x)-1))
    f = max(0,min(1,(x-grid[i])/(grid[i+1]-grid[i])))
    return vals[i] + f*(vals[i+1]-vals[i])


def simulate(pair, steps=STEPS):
    from math import isfinite
    output = {'duration_us':DURATION*1e6,'steps':steps,'sample_us':DURATION*1e6/SAMPLES,
              'pair_id':pair['pair_id'],'arms':{}}
    for name,arm in pair['arms'].items():
        config=arm.get('config',{})
        if config.get('geometry',{}).get('model_name') != 'circular':
            return None
        geom=config['geometry']
        R=float(geom.get('R_major',6.2))
        radius=float(geom.get('a_minor',2.0))
        B=float(geom.get('B_0',5.3))
        current=float(config['profile_conditions']['I_p'])
        contrast=pair.get('proposal',{}).get('field')
        if contrast:
            B=contrast[name]['B_T']
            current=contrast[name]['I_MA']*1e6
        # Uniform-current, large-aspect-ratio normalization at the outboard edge.
        burn=pair.get('experiment')=='burn'
        kappa=float(geom.get('elongation_LCFS',1.72)) if burn else 1.
        chamber=pair.get('change',{}).get(name,{}) if burn else {}
        gap=chamber.get('gap_m',0.)
        # Elliptic flux surfaces. Ampere integral along the edge fixes the current
        # in the large-aspect-ratio limit; toroidal B falls as 1/R.
        twist=4e-7*current*R/(radius*radius*(kappa+1/kappa))
        def field(x,y,z):
            s=hypot(x,y)
            br=-twist*z/(s*kappa*kappa)
            bt=B*R/s
            return ((br*x-bt*y)/s,(br*y+bt*x)/s,twist*(s-R)/s)
        design=pair.get('proposal',{}).get('wall')
        wall=design[name] if design else None
        if wall:
            inner,outer,top=(wall[k]*.001 for k in ('inboard_mm','outboard_mm','vertical_mm'))
            center=R+(outer-inner)/2
            horizontal=radius+(outer+inner)/2
            vertical=radius+top
        def inside(x,y,z):
            if wall:
                return ((hypot(x,y)-center)/horizontal)**2+(z/vertical)**2 < 1
            return ((hypot(x,y)-R)/(radius+gap))**2+(z/(radius*kappa+gap))**2 < 1
        # Use the end of the shared startup heating ramp for burn-mode probes.
        stamp=10.0 if pair.get('experiment')=='burn' else pair['proposal']['pulse_s']
        launch_arm=pair['arms']['baseline'] if wall or contrast else arm
        row=[interpolate(launch_arm['t_s'],values,stamp) for values in zip(*launch_arm['ti_keV'])]
        tracks=[]
        launches=[(.22,1.,.9),(.47,2.9,.76),(.68,5.1,.84)]
        if contrast or wall: launches.extend([(.96,2.,.75),(.99,4.,.65),(.999,5.8,.7)])
        for rho,phi,pitch in launches:
            s=R+radius*rho
            position=(s*cos(phi),s*sin(phi),0.)
            energy=interpolate(arm['rho_norm'],row,rho)
            if wall and rho>=.96:
                energy=2.0  # Standardized 2 keV edge probes in both engineering designs.
            if not isfinite(energy) or energy<=0:
                return None
            speed=sqrt(2*energy*1000*CHARGE/MASS)
            magnetic=field(*position)
            if contrast or wall:
                # Identical lab-frame velocities in both arms, referenced to the toroidal direction.
                magnetic=(-sin(phi),cos(phi),0.)
            parallel=speed*pitch/hypot(*magnetic)
            perp=speed*sqrt(1-pitch*pitch)
            velocity=tuple(parallel*b+perp*n for b,n in zip(magnetic,(cos(phi),sin(phi),0)))
            event={}
            points,error,escaped=integrate(position,velocity,field,DURATION,steps,steps//SAMPLES,inside,event)
            if error>1e-8:
                raise ValueError('Magnetic orbit energy check failed')
            if escaped and wall:
                x,y,z=event['xyz_m'];s=hypot(x,y)
                nr=(s-center)/horizontal**2
                normal=(nr*x/s,nr*y/s,z/vertical**2)
                incidence=sum(a*b for a,b in zip(normal,event['velocity_m_s']))/hypot(*normal)/speed
                event.update(impact_keV=round(energy,6),from_normal_deg=round(degrees(acos(max(-1,min(1,incidence)))),3))
                # Arredondo et al., Nuclear Materials and Energy 18 (2019) 72–76.
                # Smooth-W experimental points (Table 2 and approximate Fig. 8 values).
                # No extrapolation to grazing incidence or different energies.
                angle=event['from_normal_deg']
                event['W_atoms_per_incident_D']=(round(interpolate([0,45,60,75],
                    [.0052,.011,.020,.042],angle),4) if energy==2.0 and 0<=angle<=75 else None)
            tracks.append(dict(xyz_m=points,launch_keV=round(energy,5),pitch_cos=pitch,
                               launch_xyz_m=position,launch_velocity_m_s=velocity,exit=event,rho=rho,escaped=escaped,energy_error_ppb=round(error*1e9,3)))
        lines=[]
        if burn:
            for fraction,phase in ((.35,0.),(.68,2.),(.9,4.)):
                theta=0.;pts=[]; ds=2*pi/180
                # d(theta)/d(phi) from the same B vector used by the Boris pusher.
                def winding(angle):return twist*(R+radius*fraction*cos(angle))/(B*R*kappa)
                for i in range(721):
                    phi=phase+i*ds; rr=R+radius*fraction*cos(theta)
                    pts.append([round(rr*cos(phi),5),round(rr*sin(phi),5),round(kappa*radius*fraction*sin(theta),5)])
                    theta+=ds*winding(theta+.5*ds*winding(theta))
                lines.append(pts)
        output['arms'][name]=dict(field_lines=lines,elongation=kappa,gap_m=gap,wall=wall,R_m=R,a_m=radius,B_T=B,I_A=current,launch_s=stamp,tracks=tracks)
    return output
