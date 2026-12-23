"""Bind interfragment fields to the archived calculation and integrate electron densities."""
import math
import gzip
import zlib
import re
from pathlib import Path
from contextlib import contextmanager
from zipfile import BadZipFile
import numpy as np

from verify import SPEC,checked
from qc_source import Z,lines,coincident
from records import stream
from measure import native,equal_array,near
from evidence import file_id,positions
from cubes import BOHR,read_group

ATOMIC_NUMBER={v:k for k,v in Z.items()}
LIMIT=SPEC["density_limits"]
ERRORS=(KeyError,TypeError,IndexError,ValueError,StopIteration,ArithmeticError,EOFError,
        BadZipFile,AttributeError,gzip.BadGzipFile,zlib.error,RecursionError,np.linalg.LinAlgError)


def atom_list(line,base,n):
    # A fragment selection can be a labelled line or a bare list in the original input.
    tail=re.split(r"[:=]",line)[-1].strip().strip("[]{}() ")
    tail=re.sub(r"\s*(?:-|\.\.)\s*","-",tail)
    checked(re.fullmatch(r"[0-9, \t-]+",tail),"Expected a native atom list")
    ids=[]
    for token in re.split(r"[,\s]+",tail):
        span=token.split("-")
        start,end=int(span[0])-base,int(span[-1])-base
        checked(1<=len(span)<=2 and 0<=start<=end<n,"Invalid IGMH atom range")
        ids.extend(range(start,end+1))
        checked(len(ids)<=n,"Repeated IGMH indices")
    checked(len(ids)==len(set(ids)),"Duplicate IGMH atom")
    return sorted(ids)


def named(text,path):
    name=Path(path).name.removesuffix(".gz")
    return bool(re.search(r"(?<![\w.-])"+re.escape(name)+r"(?:\.gz)?(?![\w-]|\.[\w])",text))


def scalar_name(path,key,log):
    """Identify the scalar field from the file name or original export labels."""
    with stream(path) as fd:
        title=next(fd)+" "+next(fd)
    rows=[line for line in log.splitlines() if named(line,path)]
    def matches(s):
        s=re.sub("[^a-z0-9]","",s.lower().replace("δ","delta").replace("λ","lambda"))
        if key=="dg":
            return bool(re.search(r"(?:delta|d)ginter|inter(?:fragment)?(?:delta|d)g",s))
        return bool(re.search(r"sl2r|(?:signed|(?:sign|sgn)lambda2(?:times)?)(?:rho|dens|electron)",s))
    return any(matches(v) for v in [Path(path).name,title,*rows])


def igmh_record(item,d):
    """Resolve file identities and the two selections from original analysis records."""
    source=d["igmh_record"]
    inp,log=source["input"],source["log"]
    checked({inp,log}<=set(d["raw_analysis"]),"Retain both native IGMH records")
    raw={p:lines(p) for p in (inp,log)}
    text="".join(raw[log])
    checked(re.search(r"\bIGMH\b|independent gradient model.*Hirshfeld",text,re.I)
            and named(text,d["wave"]),"Missing IGMH run or wavefunction name")
    wave=file_id(d["wave"])
    checked(item.get("AB",{}).get("wave_sha256"),
            "IGMH blocked by unverified AB wavefunction: "+str(item.get("incomplete",{}).get("AB",
            item.get("AB",{}).get("wave_issue","missing wavefunction association"))))
    checked(wave==item["analysis_sha256"]==item["AB"]["wave_sha256"] and
            item["analysis_geometry_sha256"]==item["AB"]["geometry_sha256"] and
            item["analysis_order_sha256"]==item["AB"]["electron_order_sha256"],
            "IGMH uses a different geometry, wavefunction or atom order")
    base=source["index_base"]
    selects=source["fragment_lines"]
    checked(type(base) is int and base in (0,1) and len(selects)==2 and selects[0]!=selects[1],
            "Provide both fragment selections and the native atom index base")
    fragments=[]
    for path,line in selects:
        checked(path in raw and type(line) is int and 1<=line<=len(raw[path]),
                "Invalid IGMH fragment address")
        fragments.append(atom_list(raw[path][line-1],base,item["AB"]["atom_count"]))
    checked(sorted(fragments)==sorted(sorted(v) for v in item["groups"]) and
            item["igmh_groups"]==item["groups"],"IGMH fragments differ from the complex")
    if "igmh_cubes" in d:
        files=d["igmh_cubes"]
        checked(set(files)=={"dg","signed_rho"} and
                len({Path(v).name.removesuffix(".gz") for v in files.values()})==2,
                "Retain both original IGMH CUBE files under distinct names")
    else:
        files={"native_npz":d["igmh"]}
    hashes={}
    for key,path in files.items():
        checked(named(text,path),"No native IGMH export named "+Path(path).name)
        if key!="native_npz":
            checked(scalar_name(path,key,text),"Unknown native IGMH field identity: "+key)
        hashes[key]=file_id(path)
    checked(len(set(hashes.values()))==len(files),"Duplicated IGMH exports")
    return dict(wave_sha256=wave,input_sha256=file_id(inp),log_sha256=file_id(log),
                groups=fragments,sha256=hashes)


def nuclei(z,xyz,item):
    names,x=positions(item["final_xyz"])
    xyz=np.asarray(xyz)
    checked(equal_array(z,[ATOMIC_NUMBER[e] for e in names],0) and xyz.shape==x.shape and
            xyz.dtype.kind in "ifu" and np.isfinite(xyz).all() and coincident((names,xyz),(names,x)),
            "Native IGMH grid does not contain the final nuclei in mapped order")


def cube_mapping(atoms,item):
    for block in atoms.values():
        nuclei([r[0] for r in block],np.asarray([r[1:] for r in block])*BOHR,item)
    checked(equal_array(atoms["dg"],atoms["signed_rho"]),"IGMH nuclei in different frames")


@contextmanager
def original_fields(item,key,keys):
    """Use the native source directly and reject conflicting normalized copies."""
    if key+"_cubes" not in item:
        with np.load(native(item[key]),allow_pickle=False) as z:
            yield z
        return
    files=item[key+"_cubes"]
    checked(set(files)==set(keys),"Incomplete CUBE group")
    result=read_group(files)
    checked(result is not None,"Inconsistent CUBE axes or dimensions")
    (origin,step,_),arrays,atoms=result
    if key=="igmh":
        cube_mapping(atoms,item)
    arrays.update(origin_bohr=origin,step_bohr=step)
    if item.get(key):
        with np.load(native(item[key]),allow_pickle=False) as z:
            checked(all(np.array_equal(z[name],a) for name,a in arrays.items()),
                    "Normalized data differ from original CUBE fields")
    yield arrays


def target(job,convention):
    checked(job.get("method_verified") is True and job.get("charge")==0,"Unverified density calculation")
    n=sum(ATOMIC_NUMBER[e] for e in job["symbols"])-job["charge"]
    removed=sum(job["cores"].get(e,0) for e in job["symbols"])
    checked(convention in ("explicit","reconstructed"),"Missing core-density convention")
    return n-removed if convention=="explicit" else n


def fields(store,keys):
    origin=store["origin_bohr"]
    step=store["step_bohr"]
    checked(origin.shape==(3,) and step.shape==(3,3) and all(
            x.dtype.kind in "ifu" and np.isfinite(x).all() for x in (origin,step)),
            "Invalid grid axes")
    dv=abs(float(np.linalg.det(step)))
    checked(math.isfinite(dv) and dv>0,"Singular grid")
    data=[store[k] for k in keys]
    checked(all(a.ndim==3 and a.shape==data[0].shape and a.size and
                a.dtype.kind in "ifu" and np.isfinite(a).all() for a in data),
            "Nonfinite, empty or incompatible scalar fields")
    return [np.asarray(a,dtype=np.float64) for a in data],dv


def density(item,claim,ok,common,diag):
    keys=("AB","Af","Bf")
    mode=item["density_convention"]
    expected=[target(item[key],mode) for key in keys]
    checked(expected[0]==sum(expected[1:]),"Inconsistent nuclear charges or core counts")
    with original_fields(item,"density",keys) as z:
        data,dv=fields(z,keys)
    diff=np.subtract(data[0],data[1],dtype=np.float64)
    diff-=data[2]
    values=[float(x.sum(dtype=np.float64)*dv) for x in data+[diff]]
    checked(all(map(math.isfinite,values)),"Invalid integrated density")
    errors=[v-t for v,t in zip(values,expected)]
    tol=LIMIT["individual_e"]
    net=LIMIT["net_e"]
    normalized=all(t-tol<=v<=t+tol for v,t in zip(values,expected))
    neutral=abs(values[3])<=net
    matches=equal_array(claim.get("integrals"),values,LIMIT["reported_e"])
    diag["density"]=dict(convention=mode,expected_e=expected,integrals_e=values,errors_e=errors,
                         normalized=normalized,neutral=neutral,reported=matches)
    ok["E2"]=bool(ok["E1"] and normalized and neutral and matches and diff.min()<0<diff.max())
    iso=common.get("density_iso")
    ok["E3"]=bool(ok["E2"] and near(iso,item.get("density_iso")) and iso>0 and
                  diff.min()<=-iso and diff.max()>=iso and
                  equal_array(claim.get("density_counts"),[np.count_nonzero(diff>=iso),
                                                           np.count_nonzero(diff<=-iso)],0))


def igmh(item,claim,ok,common,diag):
    proof=item["igmh_proof"]
    with original_fields(item,"igmh",("dg","signed_rho")) as z:
        if "native_npz" in proof["sha256"]:
            nuclei(z["atomic_numbers"],z["xyz_A"],item)
            path=item.get("igmh","IGMH archive")
            checked("wave_sha256" in z,str(path)+": missing wave_sha256 in native NPZ")
            stored=z["wave_sha256"].item()
            if isinstance(stored,bytes):
                stored=stored.decode("ascii")
            checked(stored==proof["wave_sha256"],str(path)+": wave_sha256 differs from the linked wavefunction")
            checked(sorted([sorted(z[k].tolist()) for k in ("fragment_A","fragment_B")])
                    ==sorted(proof["groups"]),str(path)+": different fragment definitions")
        data,_=fields(z,("dg","signed_rho"))
    limits=[[float(a.min()),float(a.max())] for a in data]
    ok["H2"]=bool(ok["H1"] and limits[0][0]>=0 and
                  equal_array(claim.get("igmh_limits"),limits))
    iso=common.get("igmh_iso")
    scale=common.get("color_limits")
    checked(near(iso,item.get("igmh_iso")) and iso>0 and
            equal_array(scale,item.get("color_limits")) and len(scale)==2 and scale[0]<scale[1],
            "Use one positive isovalue and one ordered color range")
    count=int(np.count_nonzero(data[0]>=float(iso)))
    stated=claim.get("igmh_count")
    empty=limits[0][1]<iso
    ok["H3"]=bool(ok["H2"] and near(stated,count,0) and (count==0)==empty)
    diag["igmh"]=dict(source=proof,limits=limits,isovalue=iso,above_or_equal=count,empty=empty)


def grid(item,claim,ok,common,diag):
    for key,check in (("density",density),("igmh",igmh)):
        try:
            check(item,claim,ok,common,diag)
        except ERRORS as exc:
            diag[key+"_issue"]=item.get("incomplete",{}).get(key,str(exc)[:180])
