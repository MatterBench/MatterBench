"""Recover full coordinates only from a documented static LAMMPS force calculation."""
from pathlib import PurePosixPath
import re
import math
import shlex
from decimal import Decimal, localcontext, ROUND_HALF_EVEN
import numpy as np

from evidence import checked, file_id, object_file
from records import number, stream
from lammps_records import read_atoms
from pairs import typed


def commands(path, echo=False):
    # Parse literal records only. No command, filename or code from a submission is executed.
    accepted = {"clear","units","atom_style","atom_modify","boundary","read_data","special_bonds",
                "pair_style","pair_coeff","pair_modify","kspace_style","kspace_modify",
                "bond_style","bond_coeff","angle_style","angle_coeff","dihedral_style",
                "dihedral_coeff","improper_style","improper_coeff","neighbor","neigh_modify",
                "compute","thermo","thermo_style","thermo_modify","print","run","write_dump"}
    result = []
    have_data = False
    with stream(path) as lines:
        for line in lines:
            t = line.partition("#")[0].split()
            if not t or (echo and t[:2]==["read_data","CPU"]):
                continue
            if t[0] not in accepted:
                checked(echo and t[0] not in {"minimize","read_dump","read_restart","displace_atoms",
                       "set","change_box","fix","delete_atoms","create_atoms","reset_atoms"},
                       "Unverified change to static input")
                continue
            if t[0]=="atom_modify":
                checked(not have_data and len(t)==3 and t[1]=="map" and t[2] in {"array","hash","yes"},
                        "Only an atom ID lookup map before read_data is supported")
            if t[0] in {"write_dump","read_data"}:
                t=shlex.split(line,comments=True,posix=True)
            if t[0]=="read_data":
                have_data=True
            result.append(t)
            if t[0]=="write_dump":
                return result
    raise ValueError("Static force dump not linked to the input")


def dump_format(tokens,fmt):
    """Accept equivalent fixed-point LAMMPS layouts, never execute a format string."""
    if tokens[:2]==["sort","id"]:
        tokens=tokens[2:]
    elif tokens[-2:]==["sort","id"]:
        tokens=tokens[:-2]
    else:
        raise ValueError("Expected a force dump sorted by atom ID")
    if tokens==["format","float",fmt]:
        return "float"
    checked(len(tokens)==3 and tokens[:2]==["format","line"],"Unsupported dump format or modifiers")
    fields=tokens[2].split()
    checked(len(fields)==7 and fields[0] in ("%d","%ld","%lld") and fields[1:]==[fmt]*6,
            "Expected one integer ID and six matching fixed-point fields")
    return "line"


def coordinate_format(text):
    """A precision record may name the float format or the complete line layout."""
    checked(isinstance(text,str),"Invalid force format")
    fields=text.split()
    if len(fields)>1:
        dump_format(["sort","id","format","line",text],fields[-1])
        text=fields[-1]
    match=re.fullmatch(r"%\.([0-9]{1,2})f",text)
    checked(match is not None and int(match[1])<=17,"Unknown coordinate print format")
    return text


def same_charge(token,expected):
    """Only permit a neighbouring double when the printed decimal explains the difference."""
    loaded=number(token)
    if loaded==expected:
        return True
    if math.nextafter(expected,loaded)!=loaded:
        return False
    text=token.lower().replace("d","e")
    if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:e[+-]?[0-9]+)?",text):
        return False
    value=Decimal(text)
    if not -350<=value.as_tuple().exponent<=310:
        return False
    with localcontext() as ctx:
        ctx.prec=750
        return Decimal.from_float(expected).quantize(value,rounding=ROUND_HALF_EVEN)==value


def original_positions(row, cfg, species, printed, cell):
    record = object_file(row["precision_record"])
    fmt = coordinate_format(record["format"])
    inp = row["native_input"]
    script = commands(inp)
    checked(commands(row["native_log"],True)==script,"Static input and log differ")
    def select(key):
        return [t[1:] for t in script if t[0]==key]
    reads = select("read_data")
    checked(select("units")==[["metal"]] and select("atom_style")==[["full"]] and
            select("boundary")==[["p","p","p"]] and select("run")==[["0"]] and
            len(reads)==1 and len(reads[0])==1 and script.index(["read_data",*reads[0]])<script.index(["run","0"]),
            "Expected one periodic metal-unit static frame")
    root = PurePosixPath(inp).parent
    dump = script[-1]
    checked(len(dump)>12 and dump[:3]==["write_dump","all","custom"] and
            root/dump[3]==PurePosixPath(record["force_dump"]) and
            dump[4:12]==["id","x","y","z","fx","fy","fz","modify"],
            "Force dump path or columns changed")
    layout=dump_format(dump[12:],fmt)
    path = (root/reads[0][0]).as_posix()
    for key,actual in (("native_input",inp),("native_log",row["native_log"]),("unrounded_input_data",path)):
        if key in record:
            checked(PurePosixPath(record[key])==PurePosixPath(actual),"Conflicting force record: "+key)
    # This additional route is for a directly recorded orthogonal cell with a zero origin.
    bounds = {}
    with stream(path) as f:
        for line in f:
            t=line.partition("#")[0].split()
            if t and t[0]=="Atoms":
                break
            if len(t)==4 and t[-2] in ("xlo","ylo","zlo"):
                axis=t[-2][0]
                checked(axis not in bounds and t[-1]==axis+"hi" and number(t[0])==0,"Invalid cell bounds")
                bounds[axis]=number(t[1])
            checked(t[-3:]!=["xy","xz","yz"],"Tilted cells require direct force agreement")
    box=np.diag([bounds[k] for k in "xyz"])
    checked(np.array_equal(box,cell) and np.all(box.diagonal()>0),"Original force cell differs")
    # A directly emitted run 0 dump cannot refer to a later timestep.
    if "force_dump_sha256" in record:
        with stream(record["force_dump"]) as f:
            checked(next(f).strip()=="ITEM: TIMESTEP" and int(next(f))==0,
                    "Static proof must identify the original step-zero frame")
    atoms=read_atoms(path)
    order=range(1,len(species)+1)
    checked(set(atoms)==set(order),"Missing force atom IDs")
    x=np.asarray([atoms[k][-1] for k in order],dtype=float)
    wrapped=x-np.floor(x/box.diagonal())*box.diagonal()
    projected=np.asarray([[float(fmt % value) for value in xyz] for xyz in wrapped])
    checked(np.array_equal(projected,printed),"Native coordinates do not reproduce the printed positions")
    labels,_,q,*_=typed(cfg,species,x,cell)
    type_label, label_type = {}, {}
    charge_roundoff=[]
    for i,label,charge in zip(order,labels,q,strict=True):
        _,kind,loaded,_=atoms[i]
        checked(type_label.setdefault(kind,label)==label and label_type.setdefault(label,kind)==kind
                and same_charge(loaded,charge), "Bulk atom types or charges changed")
        if number(loaded)!=charge:
            charge_roundoff.append(abs(number(loaded)-charge))
    return x,dict(input_sha256=file_id(inp),log_sha256=file_id(row["native_log"]),
                  data_sha256=file_id(path),atoms=len(x),dump_format=layout,
                  charge_print_differences=len(charge_roundoff),
                  max_charge_roundoff_e=max(charge_roundoff,default=0.),
                  max_coordinate_roundoff_A=float(np.max(np.abs(wrapped-printed))))
