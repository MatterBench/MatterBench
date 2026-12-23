"""Stream scalar CUBE fields in the positive-count bohr convention."""
import numpy as np
from records import stream,number,checked

BOHR=0.529177210903

def cube(name):
    with stream(name) as f:
        next(f)
        next(f)
        row=next(f).split()
        n=int(row[0])
        checked(n>=0 and (len(row)==4 or int(row[4])==1),"Only scalar CUBE files are supported")
        origin=np.array(list(map(number,row[1:4])))
        axes=[next(f).split() for _ in range(3)]
        shape=tuple(int(r[0]) for r in axes)
        step=np.array([list(map(number,r[1:4])) for r in axes])
        checked(min(shape)>0 and step.shape==(3,3) and abs(np.linalg.det(step))>0,
                "Expected a nonsingular grid with axes in bohr")
        atoms=[]
        for i in range(n):
            row=next(f).split()
            atoms.append([int(row[0]),*map(number,row[2:5])])
        def chunks():
            for line in f:
                if line.strip():
                    yield from map(float,line.replace("D","E").replace("d","e").split())
        a=np.fromiter(chunks(),dtype=np.float64)
        checked(np.isfinite(a).all(),"Nonfinite grid")
        return (origin,step,shape),atoms,a.reshape(shape)


def read_group(files):
    header=None
    result={}
    nuclei={}
    for key,path in files.items():
        h,atoms,a=cube(path)
        if header is None:
            header=h
        ok=(header[2]==h[2] and all(np.allclose(x,y,atol=1e-9,rtol=0) for x,y in zip(header[:2],h[:2])))
        if not ok:
            return None
        nuclei[key]=atoms
        result[key]=a
    return header,result,nuclei
