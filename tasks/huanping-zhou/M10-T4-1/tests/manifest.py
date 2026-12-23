"""Check the original production manifest, preserving file digests and atom identities."""
from collections import Counter
from pathlib import Path
import hashlib
import json
import math
from evidence import checked,file_id,object_file
from records import number,stream


def manifest_digest(path):
    # JSON escaping, indentation and key order do not change the loaded parameters.
    # Reject duplicate JSON keys (object_file) and non-finite values (allow_nan).
    buf=json.dumps(object_file(path),ensure_ascii=True,allow_nan=False,sort_keys=True,separators=(",",":"))
    return hashlib.sha256(buf.encode("ascii")).hexdigest()


def check_input(table,path):
    digest=file_id(path)
    if type(table) is list:
        checked(digest in table,"Production input digest absent")
    else:
        checked(type(table) is dict and table.get(path)==digest,"Production input path or digest mismatch")


def compare_topology(data,manifest,atoms):
    ids=manifest["atom_ids"]
    checked(len(ids)==len(atoms) and set(ids)==set(atoms),"Loaded atom inventory mismatch")
    labels={idx:name for name,idx in manifest["type_map"].items()}
    checked(len(labels)==len(manifest["type_map"]),"Ambiguous atom type map")
    names={}
    for i,m,t,q in zip(ids,manifest["molecule_ids"],manifest["atom_types"],manifest["charges_e"],strict=True):
        actual=atoms[i]
        checked((m,t)==actual[:2] and number(actual[2])==q,"Loaded charge, type or molecule changed")
        names[i]=labels[t]
    kinds=("bond","angle","dihedral","improper")
    headers={k.title()+"s":k for k in kinds}
    observed={k:Counter() for k in kinds}
    section=None
    with stream(data) as handle:
        for line in handle:
            tokens=line.split("#",1)[0].split()
            if not tokens:
                continue
            if not tokens[0].isdigit():
                section=headers.get(tokens[0])
            elif section:
                observed[section][tuple(map(int,tokens[1:]))]+=1
    for k in kinds:
        declared=Counter((typ,*sites) for typ,sites in manifest["topology"].get(k,[]))
        checked(declared==observed[k],"Unmatched native "+k+" topology")
    return names


def loaded_pairs(manifest,text):
    by_id={v:k for k,v in manifest["type_map"].items()}
    fields=manifest["pair_commands"][0].split()
    offsets={"lj/cut":"lj","buck":"buck","morse":"morse"}
    hybrid=fields[1]=="hybrid"
    styles=fields[2:] if hybrid else fields[1:]
    rc=manifest["nonbonded"]["cutoff_A"]
    checked(len(styles)%2==0 and all(number(x)==rc for x in styles[1::2]),
            "Inline pair cutoff mismatch")
    table={}
    for line in manifest["pair_commands"][1:]:
        verb,a,b,*args=line.split()
        checked(verb=="pair_coeff","Expected inline pair coefficient")
        style=args.pop(0) if hybrid else fields[1]
        checked(style in styles[::2],"Unknown inline style")
        kind=offsets[style.split("/coul/")[0]]
        key=tuple(sorted((by_id[int(a)],by_id[int(b)])))
        checked(key not in table,"Repeated inline interaction")
        table[key]=[kind,*map(number,args)]
    checked(len(table)==len(by_id)*(len(by_id)+1)//2,"Missing inline pair")
    other=("pair_modify","kspace_style","kspace_modify","special_bonds","bond_style","angle_style",
           "dihedral_style","improper_style","bond_coeff","angle_coeff","dihedral_coeff","improper_coeff")
    actual=[line for line in text if line.split()[0] in other]
    if "other_parameter_commands" in manifest:
        checked(actual==manifest["other_parameter_commands"],"Parameter commands differ from the exposed inventory")
    bonded={}
    for line in actual:
        key,*tokens=line.split()
        if key.endswith("_coeff"):
            idx=tokens.pop(0)
            vals=list(tokens[:1]) if tokens[0] in ("charmm","fourier","cvff","harmonic") else []
            vals+=list(map(number,tokens[len(vals):]))
            bonded[key[:-6],idx]=vals
    expected={(kind,k):v for kind,items in manifest["coefficients"].items() for k,v in items.items()}
    checked(bonded==expected,"Native bonded parameters do not match the inventory")
    return table


def check_bulk(cfg,manifest,pairs,names,text):
    checked(cfg["format"]=="lammps-metal" and cfg["cutoff_A"]==manifest["nonbonded"]["cutoff_A"],
            "Inline bulk type or cutoff mismatch")
    for key,values in cfg["pairs"].items():
        checked(pairs[tuple(sorted(key.split("-")))]==values,"Bulk pair differs from production")
    charges=cfg.get("charges",{})
    checked(set(charges)<=set(names.values()),"Missing bulk types")
    for idx,q in zip(manifest["atom_ids"],manifest["charges_e"],strict=True):
        if names[idx] in charges:
            checked(math.isclose(charges[names[idx]],q,rel_tol=0,abs_tol=1e-12),"Bulk charge changed")
    if cfg.get("coulomb")=="ewald":
        checked(any(l.startswith(("kspace_style ewald ","kspace_style pppm ")) for l in text)
                and "/coul/long" in manifest["pair_commands"][0],"No long-range production interaction")
    if cfg.get("shift"):
        checked(any(l.startswith("pair_modify ") and "shift yes" in l for l in text),
                "Production energy shift mismatch")
    for k in ("special_lj","special_coul"):
        if k in cfg:
            checked(cfg[k]==manifest["nonbonded"][k],"Special-neighbor scaling differs")
    for kind,terms in manifest["topology"].items():
        for typ,sites in terms:
            labels=[names[i] for i in sites]
            if not all(x in charges for x in labels):
                continue
            coeff=manifest["coefficients"][kind][str(typ)]
            if kind=="dihedral" and coeff[0]=="charmm":
                coeff=coeff[1:]
            table=cfg.get(kind,{})
            checked(any(table.get("-".join(seq))==coeff for seq in (labels,labels[::-1])),
                    "Bonded term differs from inline bulk model")


def validate_sources(row,manifest,text,atoms):
    assets=manifest.get("parameter_files",{})
    inline=[]
    for key,h in assets.items():
        checked(file_id(key)==h,"Parameter source digest mismatch")
        if not any(Path(key).name in line.split() or key in line.split()
                   for line in text if line.split()[0].endswith(("_style","_coeff"))):
            inline.append(key)
    if not inline:
        return
    checked("units metal" in text,"Inline coefficients require metal units")
    names=compare_topology(row["native_files"]["production_data"],manifest,atoms)
    table=loaded_pairs(manifest,text)
    ff=row["forcefield"]
    bulk={entry["parameter_file"] for entry in row["bulk"].values()}
    for path in inline:
        source=object_file(path)
        if path in bulk:
            check_bulk(source,manifest,table,names,text)
        elif path==ff["cross_source_file"]:
            coverage={}
            for rec in source["pair_coverage"].values():
                key=tuple(sorted(rec["types"]))
                checked(key not in coverage,"Repeated cross interaction")
                coverage[key]=rec["coefficients"]
            checked(coverage==table,"Cross interactions differ from production")
        elif path==ff["sam_source_file"]:
            for m in row["molecules"]:
                checked(m["symbols"]==source["symbols"],"Inconsistent SAM elements")
                for idx,label,q in zip(m["ids"],source["sdf_to_type_name"],source["charge_e"],strict=True):
                    checked(names[idx]==label and math.isclose(number(atoms[idx][2]),q,abs_tol=1e-12,rel_tol=0),
                            "Inconsistent SAM type or charge")
        else:
            raise ValueError("Unlinked parameter asset: "+path)
