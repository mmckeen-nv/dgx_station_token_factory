"""CPU FreeGS inverse equilibrium; standalone pinned environment, no worker designs."""
import json, os, sys, time, hashlib
from pathlib import Path

def solve(x, directory):
    os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
    os.environ.setdefault('OMP_NUM_THREADS','1')
    os.environ.setdefault('MPLBACKEND','Agg')
    if hasattr(os,'sched_getaffinity'):
        os.sched_setaffinity(0,set(sorted(os.sched_getaffinity(0))[:2]))
    import numpy as np
    import freegs
    from freegs import machine, critical, geqdsk
    from freeqdsk import geqdsk as fmt
    import contourpy
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    r,a,k=x['major_m'],x['minor_m'],x['elongation']
    delta=x.get('triangularity',.3); pressure=x.get('pressure_kPa',150.)*1000
    if not (-.3<=delta<=.6 and 50e3<=pressure<=2000e3):raise ValueError('Equilibrium controls out of range')
    coils=[(label,machine.Coil(rr,zz)) for label,rr,zz in [
        ('P1L',r,-2.4*a),('P1U',r,2.4*a),('P2L',r+1.5*a,-1.2*a),
        ('P2U',r+1.5*a,1.2*a),('P3L',r-1.5*a,-1.2*a),('P3U',r-1.5*a,1.2*a)]]
    eq=freegs.Equilibrium(tokamak=machine.Machine(coils),Rmin=r-1.8*a,Rmax=r+2*a,
        Zmin=-2.6*a,Zmax=2.6*a,nx=65,ny=65,boundary=freegs.boundary.freeBoundaryHagenow)
    def profile(eq):
        if 'transport_pressure' in x:
            from pressure_profile import TransportPressure
            data=x['transport_pressure']
            return TransportPressure(eq,data['psi_norm'],data['pressure_Pa'],x['current_MA']*1e6,x['field_T']*r)
        return freegs.jtor.ConstrainPaxisIp(eq,pressure-6408.706536,x['current_MA']*1e6,x['field_T']*r)
    offset=0. if 'transport_pressure' in x else 6408.706536
    p=profile(eq)
    ctrl=freegs.control.constrain(xpoints=[(r-delta*a,-k*a),(r-delta*a,k*a)],
        isoflux=[(r-delta*a,-k*a,r+a,0),(r+a,0,r-a,0)])
    start=time.monotonic(); levels=[]
    if 'transport_pressure' in x:
        # Continue from a solved reference, never a cold guessed magnetic field.
        # This changes the GS solver's initial guess, not the transported plasma.
        reference=freegs.jtor.ConstrainPaxisIp(eq,pressure-6408.706536,x['current_MA']*1e6,x['field_T']*r)
        freegs.solve(eq,reference,ctrl,rtol=1e-6,maxits=200,blend=.5)
        from pressure_profile import TransportPressure
        data=x['transport_pressure'];u=np.array(data['psi_norm'])
        initial=eq.pressure(u)+6408.706536;target=np.array(data['pressure_Pa'])
        for fraction in (.25,.5,.75):
            intermediate=TransportPressure(eq,u,(1-fraction)*initial+fraction*target,x['current_MA']*1e6,x['field_T']*r)
            freegs.solve(eq,intermediate,ctrl,rtol=1e-6,maxits=200,blend=.7)
        p=profile(eq)
    for mesh in (65,129):
        if mesh==129:
            eq=freegs.equilibrium.refine(eq)
            p=profile(eq)
        result=freegs.solve(eq,p,ctrl,rtol=1e-6,maxits=200,blend=.5,convergenceInfo=True)
        psi=eq.psi(); norm=eq.psiN();dr=eq.R[1,0]-eq.R[0,0]; dz=eq.Z[0,1]-eq.Z[0,0]
        lap=(psi[2:,1:-1]-2*psi[1:-1,1:-1]+psi[:-2,1:-1])/dr**2
        lap-=(psi[2:,1:-1]-psi[:-2,1:-1])/(2*dr*eq.R[1:-1,1:-1])
        lap+=(psi[1:-1,2:]-2*psi[1:-1,1:-1]+psi[1:-1,:-2])/dz**2
        rhs=-4e-7*np.pi*eq.R[1:-1,1:-1]*eq.Jtor[1:-1,1:-1]
        mask=(norm[1:-1,1:-1]>.05)&(norm[1:-1,1:-1]<.9)
        residual=float(np.linalg.norm((lap-rhs)[mask])/np.linalg.norm(rhs[mask]))
        op,xp=critical.find_critical(eq.R,eq.Z,psi)
        levels.append(dict(mesh=mesh,relative_flux_change=float(result[-1][-1]),
            gs_relative_residual=residual,axis_m=list(op[0][:2]),plasma_current_A=float(eq.plasmaCurrent()),
            flux_span_Wb_per_rad=float(eq.psi_bndry-op[0][2])))
    drift=abs(levels[-1]['flux_span_Wb_per_rad']/levels[0]['flux_span_Wb_per_rad']-1)
    if drift>.05 or levels[-1]['gs_relative_residual']>.03:raise ValueError('Equilibrium mesh/residual acceptance failed: '+str(levels))
    exported={}
    def export(data,fh,label=None):
        # FreeGS 0.8.2 samples profiles endpoint=False, whereas GEQDSK uses [0,1].
        u=np.linspace(0,1,data['nx'])
        for key,fn in [('fpol',eq.fpol),('pres',eq.pressure),('pprime',eq.pprime),('ffprime',eq.ffprime)]:data[key]=fn(u)
        data['pres']=data['pres']+offset
        data['qpsi']=eq.q(np.clip(u,1e-3,.995))
        data['rlim']=np.array([eq.Rmin,eq.Rmax,eq.Rmax,eq.Rmin,eq.Rmin])
        data['zlim']=np.array([eq.Zmin,eq.Zmin,eq.Zmax,eq.Zmax,eq.Zmin])
        exported.update(data);fmt.write(data,fh,label='FreeGS CPU')
    path=directory/'equilibrium.geqdsk'
    with path.open('w') as f:geqdsk.write(eq,f,fileformat=export)
    # Closed interior contours; exclude separatrix singularity explicitly.
    cg=contourpy.contour_generator(x=eq.R[:,0],y=eq.Z[0,:],z=eq.psiN().T)
    surfaces=[]
    from matplotlib.path import Path as Polygon
    flux_u=np.linspace(.001,.95,256);q=eq.q(flux_u)
    toroidal=np.r_[0.,np.cumsum((q[1:]+q[:-1])*.5*np.diff(flux_u))]
    toroidal+=q[0]*.001
    for u in np.linspace(.02,.95,25):
        loops=[v for v in cg.lines(float(u)) if np.linalg.norm(v[0]-v[-1])<1e-5 and Polygon(v).contains_point(op[0][:2])]
        if not loops:raise ValueError('Missing closed equilibrium flux surface')
        v=max(loops,key=len); surfaces.append(dict(psi_norm=float(u),rho_norm=float(np.sqrt(np.interp(u,flux_u,toroidal)/toroidal[-1])),rz_m=v[::max(1,len(v)//180)].tolist()))
    # Standard output is data; diagnostic output is separate from worker results.
    result=dict(schema='freegs-equilibrium/v1',solver='FreeGS',version='0.8.2',device='cpu',
        wall_seconds=time.monotonic()-start,controls=x,mesh_checks=levels,flux_mesh_change=drift,
        cocos=7,transport_last_surface_factor=.95,geqdsk=path.read_text(),
        geqdsk_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),surfaces=surfaces,
        R_m=eq.R[:,0].tolist(),Z_m=eq.Z[0,:].tolist(),
        Br_T=eq.Br(eq.R,eq.Z).tolist(),Bz_T=eq.Bz(eq.R,eq.Z).tolist(),Bphi_T=eq.Btor(eq.R,eq.Z).tolist(),
        psi_norm=eq.psiN().tolist(),pressure_Pa=(eq.pressure(np.linspace(0,1,129))+offset).tolist(),pedestal_pressure_Pa=float(eq.pressure(1)+offset),
        coils=[dict(name=n,R_m=float(c.R),Z_m=float(c.Z),current_A=float(c.current)) for n,c in eq.tokamak.coils],
        pressure_source='transport' if 'transport_pressure' in x else 'initial_reference',
        limitations=['Axisymmetric quasi-static double-null inverse equilibrium with idealized PF coils.',
          'Absolute transport pressure including its prescribed edge value.' if 'transport_pressure' in x else 'Uniform 6408.706536 Pa reference pressure offset; prescribed core-edge bath, not SOL solution.',
          'Transported pressure with fixed total current and analytic toroidal-current closure. No current diffusion, MHD stability or coil engineering.',
          'Transport excludes the outer 5% of normalized poloidal flux; no SOL or neutral physics.'])
    (directory/'equilibrium.json').write_text(json.dumps(result,allow_nan=False))
    print(json.dumps({k:result[k] for k in ('solver','wall_seconds','mesh_checks','flux_mesh_change')}))
    return result

if __name__=='__main__':solve(json.loads(Path(sys.argv[1]).read_text()),sys.argv[2])
