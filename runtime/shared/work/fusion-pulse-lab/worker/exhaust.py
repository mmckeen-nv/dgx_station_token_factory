"""Axisymmetric attached-exhaust footprint and transient tungsten slab heat balance (SI)."""
from math import pi, sin, radians, isfinite

CLASSIC=dict(major_m=6.2,minor_m=2.0,field_T=5.3,current_MA=15.0,
             outer_radius_ratio=1.08,flux_expansion=2.0,incidence_deg=4.,armor_mm=6.)
BOUNDS=dict(major_m=(3,8),minor_m=(.8,2.5),field_T=(2,8),current_MA=(2,18),
            outer_radius_ratio=(1,1.22),flux_expansion=(1,6),incidence_deg=(2,8),armor_mm=(3,15))

def validate(design):
    if not isinstance(design,dict) or set(design)!=set(CLASSIC):raise ValueError('Required candidate keys: '+', '.join(CLASSIC))
    for k,(lo,hi) in BOUNDS.items():
        v=design[k]
        if type(v) not in (float,int) or not isfinite(v) or not lo<=v<=hi:raise ValueError(f'{k} outside [{lo}, {hi}]')
    if design['major_m']/design['minor_m']<2.4:raise ValueError('Circular approximation requires aspect ratio >= 2.4')
    if design==CLASSIC:raise ValueError('Specify a candidate different from classic')

def solve(arm,design,depth=16,bins=48):
    import numpy as np
    t=np.array(arm['t_s']);w=np.array(arm['thermal_energy_MJ']);heat=np.array(arm['injected_MJ'])
    R,a=design['major_m'],design['minor_m']
    # Outboard midplane exponential width is an input assumption (3 mm).
    width=.003*design['flux_expansion']/sin(radians(design['incidence_deg']))
    edges=np.linspace(0,1.2,bins+1); ds=edges[1]
    weights=np.exp(-edges[:-1]/width)*(-np.expm1(-ds/width));weights/=weights.sum()
    areas=[];fracs=[]
    for strike,f in ((R-.65*a,.2),(R*design['outer_radius_ratio'],.7)):
        areas.extend([2*pi*strike*ds]*bins);fracs.extend(f*weights)
    # Area of the axisymmetric first wall from the elliptical meridional perimeter.
    gap=design.get('gap_m',0.); aw=a+gap; bw=a*design.get('elongation',1.)+gap
    perimeter=pi*(3*(aw+bw)-((3*aw+bw)*(aw+3*bw))**.5)
    areas.append(2*pi*R*perimeter);fracs.append(.1)
    area=np.array(areas);frac=np.array(fracs)
    # Relative to a 100 C coolant. Cell-centred backward Euler, imposed front flux
    # and convective rear boundary including half-cell thermal resistance.
    dz=design['armor_mm']*.001/depth;capacity=19300.*145.*dz; k=145.
    rear=1/(1/25000.+dz/(2*k));g=k/dz
    K=np.diag([g]+[2*g]*(depth-2)+[g+rear])+np.diag([-g]*(depth-1),1)+np.diag([-g]*(depth-1),-1)
    temp=np.zeros((depth,len(area)));cool=0.;peak=100.; peakflux=0.;frames=[]; deposited=0.
    def frame(flux):
        surf=100+temp[0]+flux*dz/(2*k)
        return dict(surface_C=np.round(surf,3).tolist(),flux_MW_m2=np.round(flux/1e6,6).tolist(),
                    wall_delta_MJ=float(capacity*np.dot(temp.sum(axis=0),area)/1e6),
                    coolant_MJ=float(cool),incident_MJ=float(deposited))
    frames.append(frame(np.zeros(len(area))))
    for i,dt in enumerate(np.diff(t),1):
        if arm.get('coupling'):
            # Moving geometry introduces work/advection terms: use the actual
            # transport boundary heat flux, not heating minus stored energy.
            exhaust=arm['sol_energy_MJ'][i]-arm['sol_energy_MJ'][i-1]
        else:
            exhaust=heat[i]-heat[i-1]-(w[i]-w[i-1])
        if exhaust < -1e-7:raise ValueError('Negative inferred exhaust; power channels require a different closure')
        flux=max(0,exhaust)*1e6/dt*frac/area
        rhs=capacity/dt*temp;rhs[0]+=flux
        temp=np.linalg.solve(K+np.eye(depth)*capacity/dt,rhs)
        cool+=dt*rear*np.dot(temp[-1],area)/1e6;deposited+=exhaust
        peak=max(peak,float((100+temp[0]+flux*dz/(2*k)).max()))
        peakflux=max(peakflux,float(flux.max()/1e6));frames.append(frame(flux))
    stored=float(capacity*np.dot(temp.sum(axis=0),area)/1e6)
    residual=deposited-stored-cool
    if abs(residual)>1e-7*max(1,deposited):raise ValueError('Wall energy balance failed')
    return dict(exhaust_source='TORAX P_SOL integral' if arm.get('coupling') else 'Heating minus stored-energy change',frames=frames,bins=bins,length_m=1.2,depth_cells=depth,design=design,
                summary=dict(core_delta_MJ=float(w[-1]-w[0]), input_MJ=float(heat[-1]-heat[0]),
                deposited_MJ=deposited,inner_MJ=.2*deposited,outer_MJ=.7*deposited,first_wall_MJ=.1*deposited,
                wall_delta_MJ=stored,coolant_MJ=cool,residual_J=residual*1e6,peak_surface_C=peak,
                peak_flux_MW_m2=peakflux,final_core_keV=arm['ti_keV'][-1][0]))
