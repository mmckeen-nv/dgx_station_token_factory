"""Collisionless CPU tracers and field lines in the same exported FreeGS B field."""
from math import hypot,sqrt,sin,cos,pi
from orbits import integrate,interpolate,CHARGE,MASS,DURATION,STEPS,SAMPLES

def simulate(pair):
    output=dict(pair_id=pair['pair_id'],duration_us=DURATION*1e6,steps=STEPS,sample_us=DURATION*1e6/SAMPLES,arms={})
    for name,arm in pair['arms'].items():
        eq=arm['equilibrium'];x=pair['change'][name];rg,zg=eq['R_m'],eq['Z_m'];n=len(rg);m=len(zg)
        dr=rg[1]-rg[0];dz=zg[1]-zg[0]
        br,bz,bt=[eq[k] for k in ('Br_T','Bz_T','Bphi_T')]
        def sample(arr,R,Z):
            u=(R-rg[0])/dr;v=(Z-zg[0])/dz;i=max(0,min(n-2,int(u)));j=max(0,min(m-2,int(v)));u=max(0,min(1,u-i));v=max(0,min(1,v-j))
            return (1-u)*((1-v)*arr[i][j]+v*arr[i][j+1])+u*((1-v)*arr[i+1][j]+v*arr[i+1][j+1])
        def field(X,Y,Z):
            R=hypot(X,Y);p=sample(br,R,Z);t=sample(bt,R,Z)
            return ((p*X-t*Y)/R,(p*Y+t*X)/R,sample(bz,R,Z))
        # This probe ends at the modeled closed-flux boundary. It is NOT a wall impact.
        def inside(X,Y,Z):
            R=hypot(X,Y)
            return rg[0]<R<rg[-1] and zg[0]<Z<zg[-1] and 0<=sample(eq['psi_norm'],R,Z)<.95
        tracks=[];lines=[]
        axis=eq['mesh_checks'][-1]['axis_m'];surfaces=eq['surfaces']
        for idx,(fraction,pitch) in enumerate(((.2,.9),(.5,.76),(.8,.84))):
            surface=min(surfaces,key=lambda s:abs(s['psi_norm']-fraction))
            R,Z=max(surface['rz_m'],key=lambda p:p[0]);phi=idx*2.;position=(R*cos(phi),R*sin(phi),Z)
            row=[interpolate(arm['t_s'],vals,float(arm.get('orbit_launch_s',10.))) for vals in zip(*arm['ti_keV'])]
            energy=interpolate(arm['rho_norm'],row,surface['rho_norm']);speed=sqrt(2*energy*1000*CHARGE/MASS)
            b=field(*position);bh=[v/hypot(*b) for v in b]
            # Unit perpendicular vector, not an assumed radial direction.
            perp=(-bh[1],bh[0],0.);pn=hypot(*perp)
            velocity=tuple(speed*(pitch*u+sqrt(1-pitch*pitch)*v/pn) for u,v in zip(bh,perp))
            event={};pts,error,escaped=integrate(position,velocity,field,DURATION,STEPS,STEPS//SAMPLES,inside,event)
            if error>1e-8:raise ValueError('Equilibrium Boris energy conservation failed')
            tracks.append(dict(xyz_m=pts,launch_keV=energy,pitch_cos=pitch,rho=surface['rho_norm'],launch_xyz_m=position,
                launch_velocity_m_s=velocity,exit=event,escaped=escaped,energy_error_ppb=error*1e9))
            # RK4 field-line integration with toroidal angle as independent variable.
            def deriv(R,Z):
                t=sample(bt,R,Z)
                return R*sample(br,R,Z)/t,R*sample(bz,R,Z)/t
            path=[];h=2*pi/180
            for j in range(721):
                angle=phi+j*h;path.append([R*cos(angle),R*sin(angle),Z])
                k1=deriv(R,Z);k2=deriv(R+h*k1[0]/2,Z+h*k1[1]/2);k3=deriv(R+h*k2[0]/2,Z+h*k2[1]/2);k4=deriv(R+h*k3[0],Z+h*k3[1])
                R+=h*(k1[0]+2*k2[0]+2*k3[0]+k4[0])/6;Z+=h*(k1[1]+2*k2[1]+2*k3[1]+k4[1])/6
            lines.append(path)
        output['arms'][name]=dict(R_m=x['major_m'],a_m=x['minor_m'],elongation=x['elongation'],gap_m=x['gap_m'],
            wall=None,B_T=x['field_T'],I_A=x['current_MA']*1e6,launch_s=float(arm.get('orbit_launch_s',10.)),tracks=tracks,field_lines=lines,
            equilibrium_surfaces=surfaces,axis_m=axis,model='FreeGS static equilibrium',exit_meaning='Left modeled closed-flux domain, not a wall strike')
    return output


def simulate_evolving(pair, equilibria):
    """Five timestamped solved-field probes; never pretend these are full-cycle orbits."""
    from copy import deepcopy
    output=simulate(pair)
    for name, table in equilibria.items():
        times=sorted(table)
        selected=sorted({min(times,key=lambda t:abs(t-f*times[-1])) for f in (0.,.25,.5,.75,1.)})
        frames=[]
        for t in selected:
            probe=dict(pair,arms={name:dict(pair['arms'][name],equilibrium=table[t],orbit_launch_s=t)})
            frame=simulate(probe)['arms'][name]
            frames.append(dict(time_s=t,snapshot=frame))
        output['arms'][name]['frames']=frames
        output['arms'][name]['field_time_policy']='Most recent solved snapshot at or before heat clock; collisionless microsecond probes, not a cycle-length trajectory'
    return output
