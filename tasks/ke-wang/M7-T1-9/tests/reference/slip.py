from pathlib import Path
import numpy as np
D=Path(__file__).resolve().parents[1]/'data'
def panel():
 rows=[]
 for m in ('PIC151','PZT_PMN'):
  x=np.genfromtxt(D/(m+'_SSPFM.csv'),delimiter=',',skip_header=1)
  for i in range(0,len(x)-16):
   a=x[i:i+17,2]*1e12
   z=a*np.exp(1j*np.radians(x[i:i+17,3]))
   b=np.convolve(z,np.ones(3)/3,'valid')
   y=[abs(z.mean()),a.mean()-abs(z.mean())]
   for g in (.96,1,1.04):
    rows.append((np.r_[np.floor(g*abs(b)/18),np.floor(np.angle(b[2:]*b[:-2].conj(),deg=True)/20)],y))
 c,t=map(np.array,zip(*rows))
 return c.astype(int),t,np.array([1]*15+[2]*13),np.array([10.,2.])
