"""Read native full-system trajectories and reconstruct periodic SAM ring coordinates."""
import gzip
import numpy as np


# One-based SDF order. Reconstruct wrapped coordinates along a spanning tree of ring bonds.
RINGS = {
    "MeO-2PACz": ([*range(1,13),15], [(1,2),(2,3),(3,4),(1,5),(5,6),(6,7),
                    (7,8),(3,9),(9,10),(10,11),(11,12),(4,15)]),
    "Me-4PACz": (list(range(25,38)), [(25,26),(26,27),(27,28),(28,34),(34,33),(33,37),
                    (34,35),(35,29),(29,30),(30,31),(31,32),(32,36)])
}


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def header(f, prefix):
    line = f.readline().split()
    require(line[:len(prefix)] == prefix, "Unexpected dump record")
    return line[len(prefix):]


def dump(path, ring_ids, sam, index):
    order, bonds = RINGS[sam]
    opener=gzip.open if path.suffix==".gz" else open
    with opener(path,"rt",encoding="utf-8",errors="strict") as f:
        while True:
            line = f.readline()
            if line == "":
                break
            require(line.strip()=="ITEM: TIMESTEP", "Expected LAMMPS timestep")
            step = int(f.readline())
            header(f, ["ITEM:", "NUMBER","OF","ATOMS"])
            size = int(f.readline())
            require(size==len(index), "Incomplete native frame")
            box = header(f, ["ITEM:","BOX","BOUNDS"])
            bounds = [list(map(float,f.readline().split())) for _ in range(3)]
            require(len(box) in (3,6) and box[-3:-1]==["pp","pp"], "Use x,y periodic surface export")
            if box[:3]==["xy","xz","yz"]:
                (xl,xh,xy),(yl,yh,xz),(zl,zh,yz) = bounds
                lx = xh-xl-max(0,xy,xz,xy+xz)+min(0,xy,xz,xy+xz)
                ly = yh-yl-abs(yz)
                origin=np.array([xl-min(0,xy,xz,xy+xz),yl-min(0,yz),zl])
                cell = np.array([[lx,0,0],[xy,ly,0],[xz,yz,zh-zl]])
            else:
                require(len(box)==3 and all(len(b)==2 for b in bounds), "Use orthogonal or restricted triclinic dump")
                origin=np.array([a for a,b in bounds])
                cell = np.diag([b-a for a,b in bounds])
            require(np.isfinite(cell).all() and np.all(cell.diagonal()>0),"Invalid cell")
            keys = header(f,["ITEM:","ATOMS"])
            coords = next((cols for cols in [("xu","yu","zu"),("x","y","z"),
                           ("xs","ys","zs"),("xsu","ysu","zsu")] if set(cols)<=set(keys)),None)
            require(coords and "id" in keys,"Position columns or IDs unavailable")
            indices = [keys.index(k) for k in coords]
            id_col = keys.index("id")
            xyz = np.empty((size,3))
            seen = set()
            for _ in range(size):
                fields = f.readline().split()
                require(len(fields)==len(keys),"Truncated atom table")
                atom = int(fields[id_col])
                require(atom in index and atom not in seen,"Unmapped or duplicate atom")
                seen.add(atom)
                xyz[index[atom]]=[float(fields[i]) for i in indices]
            require(np.isfinite(xyz).all(),"Nonfinite positions")
            if "s" in coords[0]:
                xyz=xyz@cell+origin
            points=np.empty((100,13,3))
            for atom,pair in ring_ids.items():
                points[pair]=xyz[index[atom]]
            if "u" not in coords[0]:
                inv = np.linalg.inv(cell)
                periodic = np.array([b=="pp" for b in box[-3:]])
                whole = points.copy()
                for a,b in bonds:
                    i,j = order.index(a),order.index(b)
                    diff = points[:,j]-points[:,i]
                    offsets = np.rint(diff@inv)*periodic
                    diff = diff-offsets@cell
                    # A bond inside the half-cell slab in each periodic direction
                    # has a unique image at these lattice spacings.
                    if np.any(2*np.linalg.norm(diff,axis=1)[:,None]*np.linalg.norm(inv,axis=0)[periodic]>=1):
                        raise ValueError("Image ambiguity, use an independently unwrapped export")
                    whole[:,j] = whole[:,i]+diff
                points = whole
            yield step,points,cell,xyz,tuple(box[-3:])
