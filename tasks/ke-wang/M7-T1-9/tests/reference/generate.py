from pathlib import Path
import numpy as np
rng=np.random.default_rng(31147)
D=Path(__file__).resolve().parents[1]/'data'
P={'PIC151':(.36,1.8,9.,.70,7.,.38,.18),'PZT_PMN':(.55,3.4,14.,1.2,8.5,.24,.36)}
def pred(n,j,t,p):
 a=np.genfromtxt(D/(n+'_SSPFM.csv'),names=True,delimiter=',')
 z=a['amplitude_m']*np.exp(1j*np.deg2rad(a['phase_deg']))
 f=np.mean([((z[i:i+51]-z[i+50])/(z[i]-z[i+50])).real for i in [25,125]],axis=0)
 f=np.minimum.accumulate(np.clip(f,0,1))
 h,c,b,d,k,u,v=p
 occ=np.array([1.,0.,0.])
 from scipy.linalg import expm
 y=[]
 for a,tau in zip(j/50,t):
    rel=c*np.exp(b*(a-1))
    cap=d*(1-a)*np.exp(-k*(a-.45))
    Q=np.array([[-rel,cap,0],[rel,-cap-u,v],[0,u,-v]])
    occ=expm(Q*tau)@occ
    y.append(occ[0])
 return h*f[np.maximum.accumulate(j)]+(1-h)*np.array(y)
def make():
 for n,p in P.items():
    rows=[]
    for i in range(64):
        j=np.r_[0,rng.integers(22,49,8),rng.integers(37,50,3)]
        t=2.**rng.integers(-3,3,len(j))
        j[-1]=50;t[-1]=64
        # acquisition order nuisance terms
        a,b,c=rng.uniform(-.3,.3),rng.uniform(.65,1.25),rng.uniform(-.02,.02)
        y=a+b*pred(n,j,t,p)+c*np.arange(len(j))+rng.normal(0,.004,len(j))
        rows.extend(zip([i]*len(j),j,t,y))
    np.savetxt(D/(n+'_pulse.csv'),rows,delimiter=',',header='run,j,dwell,response',comments='',fmt=['%d','%d','%.4f','%.10f'])
if __name__=='__main__':make()