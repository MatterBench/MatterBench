from functools import lru_cache
from itertools import product
from pathlib import Path

import numpy as np
from scipy.linalg import solve

ROOT = Path(__file__).resolve().parents[1]
N = 27
STEPS = ("U4", "U5", "U6")
CENTERS = (0, 13, 25, 8)

def _nearest(d, cell):
    offsets = np.asarray(list(product((-1, 0, 1), repeat=3)))
    options = (d[..., None, :] - np.round(d)[..., None, :] + offsets) @ cell
    idx = np.argmin((options**2).sum(axis=-1), axis=-1)
    return np.take_along_axis(options, idx[..., None, None], axis=-2)[..., 0, :]

@lru_cache(None)
def geometry(case):
    p = ROOT / "VASP_results" / f"F_3x3x3_{case}" / "CONTCAR"
    lines = p.read_text(encoding="utf-8").splitlines()
    cell = np.array([list(map(float, x.split())) for x in lines[2:5]]) * float(lines[1])
    xyz = np.array([list(map(float, x.split()[:3])) for x in lines[8:143]])
    axis = cell[2] / np.linalg.norm(cell[2])
    cross = cell[0] - axis * (axis @ cell[0])
    cross /= np.linalg.norm(cross)
    basis = np.stack((axis, cross), axis=1)
    modes = xyz[27:54]
    pair = _nearest(modes[None] - modes[:, None], cell)
    radius = np.linalg.norm(pair, axis=-1)
    dist_f = np.linalg.norm(_nearest(modes - xyz[-1], cell), axis=-1)
    ia, ib = np.where(np.triu((radius < 4.70) & (radius > 0.0), 1))
    points = pair[ia, ib] @ basis / radius[ia, ib, None]
    return radius, dist_f, ia, ib, points

@lru_cache(None)
def fields(case, center):
    radius, dist_f, ia, ib, edge_dir = geometry(case)
    f = np.exp(-(dist_f / 4.5)**2)
    diag = np.column_stack((2.10 - .37 * f, 1.84 + .31 * f))
    bare = np.zeros((N, 2, 2))
    bare[:, 0, 0], bare[:, 1, 1] = diag.T
    bare[:, 0, 1] = bare[:, 1, 0] = .09 * f
    J = .26 * np.eye(2) + .31 * edge_dir[:, :, None] * edge_dir[:, None, :]
    # Stress transfer is local, while the clamped-ion force varies over a larger region.
    short = np.exp(-(radius[center] / 2.9)**2)
    long = np.exp(-(radius[center] / 4.65)**2)
    S = short[:, None, None] * np.array([[.34, .92], [.92, -.24]])
    B = long[:, None, None] * np.array([[.035, -.115], [.275, .022]])
    Z = np.zeros((N, 2, 2))
    Z[:, 0, 0], Z[:, 1, 1] = .45 + .04*f, .36 - .03*f
    return bare, J, S, B, Z, ia, ib

@lru_cache(None)
def stiffness(case, center):
    bare,J,S,B,Z,ia,ib = fields(case, center)
    H = np.zeros((2*N, 2*N))
    Sfull = np.zeros_like(H)
    for a in range(N):
        j = slice(2*a, 2*a+2)
        H[j,j], Sfull[j,j] = bare[a], S[a]
    for a,b,j in zip(ia,ib,J):
        i1,i2 = slice(2*a,2*a+2),slice(2*b,2*b+2)
        H[i1,i1] += j
        H[i2,i2] += j
        H[i1,i2] -= j
        H[i2,i1] -= j
    return H,Sfull,B,Z

def response(case, center, strain, field, m, q, load=None):
    H,S,B,Z = stiffness(case, center)
    matrix = H + strain * m * S
    rhs = ((Z + strain*q*B) @ field).ravel()
    if load is not None:
        rhs += load.ravel()
    u = solve(matrix, rhs, assume_a="pos")
    return u.reshape(N,2)

def contrast(engine, case, center, strain, field, m, q):
    # In this even-in-displacement energy the field-induced response is odd in field.
    plus = engine(case, center, strain, field, m, q)
    minus = engine(case, center, -strain, field, m, q)
    return (plus-minus)/2

def outputs(engine, case, center, probe, angle, strain, m, q):
    field = .83 * np.array([np.cos(angle), np.sin(angle)])
    total = contrast(engine,case,center,strain,field,m,q)[probe]
    mechanical = contrast(engine,case,center,strain,field,m,0.)[probe,1]
    charge = contrast(engine,case,center,strain,field,0.,q)[probe,1]
    return np.array([*total,mechanical,charge])

def meters(engine, case, center, m, q):
    # A localized mechanical tag is used for the raster at zero strain and zero field.
    load = np.zeros((N,2))
    load[center,0] = .55
    u = engine(case, center, 0., np.zeros(2), m, q, load)
    scan = int(np.argmax(np.linalg.norm(u[list(CENTERS)],axis=1)))
    mech = []
    electrical = []
    _,_,_,B,_,_,_ = fields(case,center)
    for i in CENTERS:
        f = np.zeros((N,2))
        f[i,0] = .59
        plus = engine(case,center,.65,np.zeros(2),m,q,f)
        minus = engine(case,center,-.65,np.zeros(2),m,q,f)
        mech.append((plus[i,1]-minus[i,1])/2)
        # A force compensator reads the transverse field-induced force
        # while the local modes are held at zero displacement.
        electrical.append(.65*q*float((B[i] @ np.array([.78, .12]))[1]))
    return [scan,*mech,*electrical]
