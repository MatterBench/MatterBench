"""Read submitted native data and write derived arrays to the verifier log volume."""
import gzip
import hashlib
import numpy as np
from verify import RUN,LOG,checked

FLOAT = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eEdD][-+]?\d+)?"

def number(x):
    v = float(str(x).replace("D","E").replace("d","e"))
    checked(np.isfinite(v),"Nonfinite native measurement")
    return v

def coordinate_tolerance(precision_A):
    """Use one absolute Cartesian tolerance across exports and production records."""
    checked(type(precision_A) in (float,int) and 0 <= precision_A <= 1e-6,
            "Coordinate resolution must be between 0 and 1e-6 angstrom")
    return max(1e-9, precision_A)


def raw(name):
    from pathlib import Path
    checked(type(name) is str and bool(name) and "\\" not in name and
            not Path(name).is_absolute() and ".." not in Path(name).parts,"Use relative submission paths")
    p=(RUN/name).resolve()
    checked(p.is_relative_to(RUN.resolve()) and p.is_file(),"Invalid result file: "+name)
    return p

def stream(name):
    path = raw(name)
    op = gzip.open if path.suffix==".gz" else open
    return op(path,"rt",encoding="utf-8-sig",errors="replace")

def file_hash(name):
    with raw(name).open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def bind(d,key,value):
    if key in d:
        a,b=d[key],value
        if isinstance(b,(int,float,list)) and not isinstance(b,bool):
            try:
                x,y=np.asarray(a),np.asarray(b)
                if x.dtype.kind in "fiu" and y.dtype.kind in "fiu":
                    atol,rtol=(coordinate_tolerance(d["precision_A"]),0.) if key=="ab_A" else (1e-10,1e-9)
                    checked(x.shape==y.shape and np.allclose(x,y,atol=atol,rtol=rtol),
                            "Conflicting native values for "+key)
                else:
                    checked(a==b,"Conflicting native records for "+key)
            except TypeError as e:
                raise ValueError("Conflicting field "+key) from e
        else:
            checked(a==b,"Conflicting native records for "+key)
    d[key]=value

def derived(**arrays):
    folder = LOG/"derived"
    folder.mkdir(exist_ok=True)
    name = f"array{len(list(folder.glob('*.npz'))):05d}.npz"
    with (folder/name).open("xb") as out:
        np.savez(out,**arrays)
    return "@derived/"+name
