"""Prescribed p(psi_N), fixed total Ip; analytic toroidal-current closure.

J_phi = R dp/dpsi + C(1-psi_N)^2/R. C enforces total plasma current.
This is quasi-static force balance, not current diffusion or MHD stability.
"""
import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.integrate import romb
from freegs import critical
from freegs.jtor import Profile
MU0=4e-7*np.pi

class TransportPressure(Profile):
    def __init__(self,eq,psi_norm,pressure_Pa,Ip,fvac):
        u=np.asarray(psi_norm,dtype=float);p=np.asarray(pressure_Pa,dtype=float)
        if u.shape!=p.shape or u.ndim!=1 or len(u)<4 or u[0]!=0 or u[-1]!=1 or not np.all(np.diff(u)>0):raise ValueError('Invalid pressure coordinate')
        if not np.isfinite(p).all() or min(p)<0:raise ValueError('Invalid pressure profile')
        self.eq=eq;self.Ip=Ip;self._fvac=fvac;self.spline=PchipInterpolator(u,p,extrapolate=False)
        self.dp=self.spline.derivative();self.C=None
    def Jtor(self,R,Z,psi,psi_bndry=None):
        self.eq._updateBoundaryPsi(psi)
        op,xp=critical.find_critical(R,Z,psi)
        if not op:raise ValueError('No magnetic axis for transport pressure')
        self.psi_axis=op[0][2];self.psi_bndry=self.eq.psi_bndry
        # Match FreeGS's initialization convention before a separatrix exists.
        # The converged export must still pass closed-surface and residual checks.
        if self.psi_bndry is not None:
            mask=critical.core_mask(R,Z,psi,op,xp,self.psi_bndry)
        elif xp:
            self.psi_bndry=xp[0][2]
            mask=critical.core_mask(R,Z,psi,op,xp)
        else:
            self.psi_bndry=psi[0,0]
            mask=np.ones_like(psi)
        self.span=self.psi_bndry-self.psi_axis
        if not np.isfinite(self.span) or abs(self.span)<1e-12:
            raise ValueError('Degenerate poloidal flux span')
        u=np.clip((psi-self.psi_axis)/self.span,0,1)
        jp=R*self.dp(u)/self.span*mask
        shape=(1-u)**2/R*mask
        dr=R[1,0]-R[0,0];dz=Z[0,1]-Z[0,0]
        integral=lambda v:float(romb(romb(v))*dr*dz)
        denominator=integral(shape)
        if not np.isfinite(denominator) or denominator<=0:
            raise ValueError('No plasma core available for current normalization')
        self.C=(self.Ip-integral(jp))/denominator
        return jp+self.C*shape
    def pressure(self,pn,out=None):return self.spline(np.clip(pn,0,1))
    def pprime(self,pn):return self.dp(np.clip(pn,0,1))/self.span
    def ffprime(self,pn):return MU0*self.C*(1-np.clip(pn,0,1))**2
    def fpol(self,pn,out=None):
        f2=self._fvac**2-2*MU0*self.C*self.span*(1-np.clip(pn,0,1))**3/3
        if np.any(f2<=0):raise ValueError('Nonphysical toroidal-field function')
        return np.sqrt(f2)
    def fvac(self):return self._fvac
