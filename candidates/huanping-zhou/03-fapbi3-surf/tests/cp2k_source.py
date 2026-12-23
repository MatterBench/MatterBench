"""Read expanded native CP2K records without executing inputs or following includes."""
from pathlib import Path
from collections import defaultdict
import re
import numpy as np
from records import stream, checked, number, FLOAT
from evidence import file_id, positions
from measure import equal_array
from cubes import BOHR
from intake import cp2k, HA

DFT="FORCE_EVAL/DFT"
SUB="FORCE_EVAL/SUBSYS"
Z={"H":1,"C":6,"N":7,"O":8,"F":9,"I":53,"Pb":82}
ON={"", "T","TRUE",".TRUE.","YES","ON","1"}
OFF={"F","FALSE",".FALSE.","NO","OFF","0"}
OPT={"GEO_OPT","GEO_OPTIMIZATION","GEOMETRY_OPTIMIZATION"}


def main_path(name):
    checked(type(name) is str and Path(name).parts[:1]==("main",),"Main files must be in main/")
    return name


def base(path):
    return Path(path).name.removesuffix(".gz")


def congruent(g,h,cell,tol=1e-6):
    if g[0]!=h[0] or g[1].shape!=h[1].shape:
        return False
    delta=g[1]-h[1]
    if cell is not None:
        delta-=np.rint(delta@np.linalg.inv(cell))@cell
    return bool(np.max(np.abs(delta))<=tol)


def lengths(s):
    a=s.split()
    factor=1.
    if a and a[0].startswith("["):
        factor={"[ANGSTROM]":1.,"[ANGSTROMS]":1.,"[BOHR]":BOHR,"[A.U.]":BOHR}[a.pop(0).upper()]
    return np.array(list(map(number,a)))*factor


class Input:
    def __init__(self,path):
        self.path=path
        self.fields=defaultdict(list)
        self.sections=defaultdict(list)
        self.kinds={}
        self.fixed_groups=[]
        stack=[]
        with stream(path) as lines:
            for line in lines:
                s=re.split(r"[!#]",line,1)[0].strip()
                if not s:
                    continue
                checked(not s.startswith("@") and "$" not in s and not s.endswith("\\"),
                        "Use an expanded CP2K input with one keyword per line")
                parts=s.split(None,1)
                key=parts[0].upper()
                arg=parts[1].strip() if len(parts)==2 else ""
                if key=="&END":
                    checked(stack and (not arg or arg.upper()==stack[-1]),"Unmatched CP2K END")
                    stack.pop()
                elif key.startswith("&"):
                    stack.append(key[1:])
                    section="/".join(stack)
                    self.sections[section].append(arg)
                    if section=="MOTION/CONSTRAINT/FIXED_ATOMS":
                        self.fixed_groups.append([])
                    if section==SUB+"/KIND":
                        kind=arg.upper()
                        checked(kind and kind not in self.kinds,"Repeated KIND")
                        self.kinds[kind]={}
                else:
                    section="/".join(stack)
                    self.fields[section].append((key,arg))
                    if section=="MOTION/CONSTRAINT/FIXED_ATOMS":
                        self.fixed_groups[-1].append((key,arg))
                    if section==SUB+"/KIND":
                        self.kinds[kind].setdefault(key,[]).append(arg)
        checked(not stack and len(self.sections["FORCE_EVAL"])==len(self.sections[DFT])==1,
                "Identify one CP2K DFT force evaluation")
        self.project=self.one("GLOBAL","PROJECT PROJECT_NAME","CP2K").strip("'\"")
        self.run=self.one("GLOBAL","RUN_TYPE","ENERGY").upper()
        self.charge=int(self.one(DFT,"CHARGE","0"))
        self.pbc=self.one(SUB+"/CELL","PERIODIC","XYZ").upper()
        self.bc=self.one(DFT+"/POISSON","PERIODIC",self.pbc).upper()
        self.solver=self.one(DFT+"/POISSON","POISSON_SOLVER PSOLVER POISSON","PERIODIC").upper()
        dip=self.one(DFT,"SURFACE_DIPOLE_CORRECTION SURFACE_DIPOLE SURF_DIP","F").upper()
        checked(dip in ON|OFF,"Invalid surface correction switch")
        self.dipole=dip in ON
        self.axis=self.one(DFT,"SURF_DIP_DIR","Z").upper()
        self.cell=self.cell_vectors()
        self.xc=self.signature((DFT+"/XC",))
        checked(self.xc,"Missing exchange-correlation settings")
        self.method=(self.one("FORCE_EVAL","METHOD","QS").upper().replace("QUICKSTEP","QS"),self.xc)
        self.boundary=(self.pbc,self.bc,self.solver)

    def one(self,section,names,default=None):
        items=[val for k,val in self.fields.get(section,[]) if k in names.split()]
        checked(len(items)<=1,"Ambiguous CP2K keyword "+names)
        return items[0] if items else default

    def identity(self,key,value):
        if key=="PARAMETER_FILE_NAME":
            import posixpath
            name=posixpath.normpath(posixpath.join(posixpath.dirname(self.path),value.strip("'\"")))
            if name.startswith("main/"):
                try:
                    return "sha256="+file_id(name)
                except ValueError:
                    pass
            return value
        return value.upper()

    def signature(self,roots):
        rows=[]
        for sec,args in self.sections.items():
            if any(sec==root or sec.startswith(root+"/") for root in roots):
                rows.append((sec,tuple(s.upper() for s in args),
                             tuple(sorted((k,self.identity(k,v)) for k,v in self.fields[sec]))))
        return tuple(sorted(rows))

    def cell_vectors(self):
        sec=SUB+"/CELL"
        abc=self.one(sec,"ABC")
        if abc:
            a,b,c=lengths(abc)
            angles=self.one(sec,"ALPHA_BETA_GAMMA","90 90 90")
            alpha,beta,gamma=np.radians(lengths(angles))
            x=np.cos(beta)
            y=(np.cos(alpha)-x*np.cos(gamma))/np.sin(gamma)
            cell=np.array([[a,0,0],[b*np.cos(gamma),b*np.sin(gamma),0],
                           [c*x,c*y,c*np.sqrt(max(0,1-x*x-y*y))]])
        else:
            cell=np.array([lengths(self.one(sec,k,"")) for k in "ABC"])
        checked(cell.shape==(3,3) and abs(np.linalg.det(cell))>0,"Supply the complete cell in the input")
        return cell

    def element(self,label):
        el=self.kinds.get(label.upper(),{}).get("ELEMENT",[label])[0].capitalize()
        checked(el in Z,"Missing chemical identity for KIND "+label)
        return el

    def geometry(self):
        sec=SUB+"/COORD"
        rows=[(k,v) for k,v in self.fields[sec] if k not in {"UNIT","SCALED"}]
        external=self.one(SUB+"/TOPOLOGY","COORD_FILE_NAME COORD_FILE")
        checked(bool(rows)!=bool(external),"Expected inline coordinates or a linked XYZ")
        if external:
            ref=Path(external.strip("'\""))
            checked(not ref.is_absolute() and ".." not in ref.parts,"Use local coordinate file names")
            return positions((Path(self.path).parent/ref).as_posix())
        syms=[self.element(k) for k,_ in rows]
        xyz=np.array([[number(v) for v in s.split()[:3]] for k,s in rows])
        if self.one(sec,"SCALED","F").upper() in ON:
            xyz=xyz@self.cell
        else:
            unit=self.one(sec,"UNIT","ANGSTROM").upper()
            xyz*=dict(ANGSTROM=1.,ANGSTROMS=1.,BOHR=BOHR,AU=BOHR)[unit]
        return syms,xyz

    def printed(self,kind,path):
        sec=DFT+"/PRINT/"+kind
        modes=self.sections.get(sec,[])
        checked(len(modes)==1 and modes[0].upper() not in OFF,"Missing active CP2K output section "+kind)
        stem=self.one(sec,"FILENAME","").strip("'\"")
        name=base(main_path(path))
        if stem.startswith("="):
            return name==Path(stem[1:]).name
        if stem.startswith("./"):
            return name.startswith(Path(stem).name)
        if stem:
            return name.startswith(self.project+"-") and Path(stem).name in name
        patterns={"V_HARTREE_CUBE":("V_HARTREE","V-HARTREE"),"E_DENSITY_CUBE":("ELECTRON_DENSITY","E_DENSITY"),
                  "PDOS":(".PDOS",),"MO_KP":(".MOKP",)}
        return name.startswith(self.project+"-") and any(t in name.upper() for t in patterns[kind])


def basis(cfg):
    out=defaultdict(set)
    for k,v in cfg.kinds.items():
        if not v.get("BASIS_SET") and not v.get("POTENTIAL"):
            continue
        el=cfg.element(k)
        out[el].add((tuple(a.upper() for a in v["BASIS_SET"]),v["POTENTIAL"][0].upper()))
    return out


def compatible(left,right):
    a,b=left["cfg"],right["cfg"]
    m,n=basis(a),basis(b)
    return (a.method==b.method and all(m[e]==n[e] for e in set(left["geometry"][0])&set(right["geometry"][0])))


def output_meta(path,cfg):
    electrons=[]
    meta={}
    with stream(path) as lines:
        for line in lines:
            m=re.search(r"GLOBAL\|\s*Project name\s*:?\s+(\S+)",line,re.I)
            if m:
                checked(m[1]==cfg.project,"CP2K project differs from input")
                meta["project"]=m[1]
            m=re.search(r"CP2K\|\s*Input file name\s*:?\s+(\S+)",line,re.I)
            if m:
                checked(base(m[1])==base(cfg.path),"CP2K input name differs from log")
                meta["input"]=m[1]
            m=re.search(r"(?:Number of (?:irreducible )?k[- ]?points|KPOINTS\|\s*Number)\s*:?\s+(\d+)\s*$",line,re.I)
            if m:
                meta["nkp"]=int(m[1])
            m=re.search(r"Number of electrons\s*:\s*(\d+)",line,re.I)
            if m:
                electrons.append(int(m[1]))
            m=re.search(r"Fermi\s+energy\s*(?:\[(.*?)\])?\s*[:=]\s*("+FLOAT+")",line,re.I)
            if not m or not m[1]:
                t=re.search(r"(?:Fermi\s+energy|E\s*\(Fermi\))\s*[:=]\s*("+FLOAT+r")\s*\[?(a\.u\.|a\.u|eV|Hartree|Ha|au)\]?(?=\s|$)",line,re.I)
                if t:
                    meta["fermi"]=number(t[1])*(1 if t[2].lower()=="ev" else HA)
            if m and m[1]:
                unit=m[1].lower()
                if unit in {"ev","a.u.","hartree","au","ha"}:
                    meta["fermi"]=number(m[2])*(1 if unit=="ev" else HA)
            m=re.search(r"^\s*(?:DFT\|\s*)?(?:SURF_DIP_DIR|surface dipole (?:correction )?(?:along|direction))\s*[:=]?\s*([XYZ])\b",line,re.I)
            if m:
                checked(m[1].upper()==cfg.axis,"Inconsistent dipole axis")
            if re.search(r"^\s*DFT\|\s*surface dipole correction\s*[:=]?\s*(?:OFF|F|FALSE|NO)\s*$",line,re.I):
                checked(not cfg.dipole,"Correction disabled in output")
    checked("project" in meta and "input" in meta,"Retain CP2K input name and GLOBAL project identification")
    UKS=cfg.one(DFT,"UKS UNRESTRICTED_KOHN_SHAM SPIN_POLARIZED","F").upper() in ON
    if len(electrons)>=(2 if UKS else 1):
        meta["electrons"]=sum(electrons[-2:]) if UKS else electrons[-1]
    return meta


def endpoint(path,cfg,energy):
    last=None
    with stream(main_path(path)) as lines:
        for line in lines:
            if not line.strip():
                continue
            n=int(line)
            header=next(lines)
            rows=[next(lines).split() for _ in range(n)]
            last=([cfg.element(r[0]) for r in rows],np.array([[number(v) for v in r[1:4]] for r in rows]))
    checked(last is not None,"Missing native trajectory endpoint")
    m=re.search(r"\bE\s*=\s*("+FLOAT+")",header)
    checked(m and abs(number(m[1])-energy)<=1e-7,"Unlinked final trajectory frame")
    return last


def native_job(row):
    inp,log,xyz=(main_path(row[k]) for k in ("input","cp2k_log","xyz"))
    cfg=Input(inp)
    parsed=cp2k(log)
    checked(parsed["exit_code"]==0 and parsed.get("scf")=="converged" and "energy_Ha" in parsed,
            "Missing final converged CP2K energy")
    meta=output_meta(log,cfg)
    g=positions(xyz)
    if cfg.run in OPT:
        checked(parsed["opt"]=="converged","Incomplete geometry optimization")
        h=endpoint(row["position_log"],cfg,parsed["energy_Ha"])
    else:
        checked(cfg.run in ("ENERGY","ENERGY_FORCE","ENERGY_FORCES"),"Unsupported property run type")
        h=cfg.geometry()
    checked(congruent(h,g,cfg.cell),"Mapped XYZ differs from the calculation")
    checked(set(g[0])<=set(basis(cfg)),"Missing element basis or pseudopotential")
    if "charge" in row:
        checked(row["charge"]==cfg.charge,"Inconsistent net charge")
    return dict(cfg=cfg,meta=meta,geometry=g,geo_hash=file_id(xyz),parsed=parsed,log=log,inp=inp)


def electron_count(job):
    cfg=job["cfg"]
    q={}
    for e,items in basis(cfg).items():
        vals={int(m[1]) for _,p in items if (m:=re.search(r"[-_]Q(\d+)\b",p))}
        if len(vals)==1:
            q[e]=vals.pop()
    count=job["meta"].get("electrons")
    if set(job["geometry"][0])<=set(q):
        calc=sum(q[e] for e in job["geometry"][0])-cfg.charge
        checked(count is None or count==calc,"Inconsistent valence population")
        count=calc
    checked(count and count>0,"Missing electron count")
    return count


def same_cell(job,cell):
    return equal_array(job["cfg"].cell,cell)
