"""Verify the first SHAKE projection using the recorded bonds, masses and mobile group."""
from collections import Counter
from pathlib import PurePosixPath
import re
import numpy as np

from evidence import checked, object_file
from records import number, stream


def topology(path):
    masses, bonds = {}, {}
    section = None
    with stream(path) as lines:
        for line in lines:
            fields = line.partition("#")[0].split()
            if not fields:
                continue
            if not fields[0].isdigit():
                section = fields[0] if len(fields) == 1 else None
            elif section == "Masses":
                i = int(fields[0])
                checked(len(fields) == 2 and i not in masses, "Ambiguous mass table")
                masses[i] = number(fields[1])
                checked(masses[i] > 0, "Nonpositive mass")
            elif section == "Bonds":
                i, kind, a, b = map(int, fields)
                checked(a != b and i not in bonds, "Invalid native bond")
                bonds[i] = (kind, min(a,b), max(a,b))
    return masses, Counter(bonds.values())


def project(before, after, mass, edges, cell, periodic, tolerance):
    """For each star, test bond lengths, radial displacements and mass conservation."""
    inv = np.linalg.inv(cell)

    def mic(values):
        return values - (np.rint(values @ inv) * periodic) @ cell

    delta = mic(after - before)
    checked(edges and np.isfinite(delta).all(), "No finite constrained displacement")
    a, b, lengths = zip(*edges)
    a, b, lengths = np.asarray(a), np.asarray(b), np.asarray(lengths)
    degree = np.bincount(np.r_[a,b], minlength=len(before))
    center, leaf = np.where(degree[b]>1,b,a), np.where(degree[b]>1,a,b)
    checked(degree.max() <= 3 and np.all(degree[leaf] == 1) and
            np.all(center != leaf) and np.all(lengths > 0), "Unsupported SHAKE cluster")
    checked(np.max(np.abs(delta[degree==0]),initial=0.) <= tolerance,
            "Unconstrained or fixed atom moved at initialization")
    bonds = mic(before[leaf] - before[center])
    result = mic(after[leaf] - after[center])
    norm = np.linalg.norm(bonds, axis=1)
    checked(np.all(norm > 0) and np.all(np.sum(bonds*result,axis=1) > 0),
            "Collapsed or reversed constrained bond")
    residual = np.abs(np.linalg.norm(result,axis=1) - lengths)
    checked(np.max(residual) <= tolerance, "SHAKE bond length differs from its target")
    unit = bonds / norm[:,None]
    transverse = delta[leaf] - np.sum(delta[leaf]*unit,axis=1)[:,None]*unit
    checked(np.max(np.abs(transverse)) <= tolerance, "Nonradial SHAKE displacement")
    weighted = mass[:,None]*delta
    total = mass.copy()
    np.add.at(weighted,center,weighted[leaf])
    np.add.at(total,center,mass[leaf])
    drift = np.max(np.abs(weighted[center]/total[center,None]))
    checked(drift <= tolerance, "SHAKE cluster translated")
    sizes = Counter(degree[np.unique(center)].tolist())
    return dict(bonds=len(edges),clusters=[sizes[i] for i in (1,2,3)],
                largest_shift_A=float(np.max(np.abs(delta))),max_length_error_A=float(residual.max()),
                max_center_shift_A=float(drift),max_transverse_A=float(np.max(np.abs(transverse))))


def prefix(rows):
    # Normalized literal commands must precede the first actual integration.
    commands = []
    for t in rows:
        if not t:
            continue
        if t[0] == "run" and len(t)>1 and t[1].isdigit():
            return commands
        if t[:2] == ["read_data","CPU"]:
            continue
        if t[0] in {"displace_atoms","change_box","read_dump","read_restart","set",
                    "unfix","minimize","create_atoms","delete_atoms","reset_atoms"}:
            raise ValueError("Initial coordinate transformation requires separate evidence")
        if t[0] in {"read_data","bond_style","bond_coeff"} or (t[0]=="fix" and len(t)>3 and t[3]=="shake"):
            commands.append(t)
    raise ValueError("No first production run")


def verify_start(row,atoms,ids,frame,before,tolerance):
    from native_md import input_rows, words
    files = row["native_files"]
    stage = row["stages"][0]
    cfg = object_file(row["forcefield"]["loaded_file"])
    source, _ = input_rows(stage["input_file"],cfg["production_inputs"])
    text = prefix(source)
    checked(text == prefix(words(stage["log_file"])), "Constraint input differs from log")
    path = files["production_data"]
    starts = [t for t in text if t[0]=="read_data"]
    checked(len(starts)==1 and len(starts[0])==2 and
            PurePosixPath(stage["input_file"]).parent/starts[0][1] == PurePosixPath(path),
            "Unresolved initial read_data")
    fixes = [t for t in text if t[0]=="fix"]
    checked(len(fixes)==1 and len(fixes[0])>8 and fixes[0][7]=="b" and
            fixes[0][2]==row["resolved_mobile"], "No verified mobile bond SHAKE before first run")
    fix = fixes[0]
    types = list(map(int,fix[8:]))
    checked(len(set(types))==len(types) and min(types)>0 and number(fix[4])>0 and int(fix[5])>0,
            "Invalid SHAKE parameters")
    desc = cfg.get("constraints")
    if isinstance(desc,dict) and "bond_types" in desc:
        checked(desc["style"].lower()=="shake" and desc["group"]==fix[2] and
                sorted(desc["bond_types"])==sorted(types) and desc["tolerance"]==number(fix[4]) and
                desc["max_iterations"]==int(fix[5]), "Constraint manifest mismatch")
    checked([t for t in text if t[0]=="bond_style"]==[["bond_style","harmonic"]],
            "Unsupported SHAKE bond model")
    coeff = {}
    for t in text:
        if t[0]=="bond_coeff":
            kind = int(t[1])
            checked(len(t)==4 and kind not in coeff,"Ambiguous harmonic coefficient")
            coeff[kind] = [number(t[2]),number(t[3])]
    masses, bonded = topology(path)
    declared = cfg.get("bonded",{}).get("bond",{})
    if "topology" in declared:
        checked(bonded==Counter((k,min(i,j),max(i,j)) for k,i,j in declared["topology"]),
                "Initial bonds differ from the loaded inventory")
    if "coefficients" in declared:
        checked(all(declared["coefficients"][str(t)]==coeff[t] for t in types),
                "Constraint lengths differ from the loaded inventory")
    mobile = set(row["mobile_ids"])
    index = {atom:j for j,atom in enumerate(ids)}
    mass = np.asarray([masses[atoms[atom][1]] for atom in ids])
    edges = [(index[i],index[j],coeff[t][1]) for t,i,j in bonded
             if t in types and i in mobile and j in mobile]
    checked(all(n==1 for n in bonded.values()),"Duplicate bond identities")
    report = project(before,frame[3],mass,edges,frame[2],np.asarray([v=="pp" for v in frame[4]]),tolerance)
    clusters = {}
    with stream(stage["log_file"]) as f:
        for line in f:
            if re.match(r"^\s*run\s+\d+",line):
                break
            match = re.match(r"^\s*(\d+)\s*=\s*# of size ([234]) clusters",line)
            if match:
                size = int(match[2])
                checked(size not in clusters,"Repeated SHAKE cluster record")
                clusters[size] = int(match[1])
    checked([clusters[k] for k in (2,3,4)]==report["clusters"],"SHAKE cluster counts differ")
    return dict(method="verified_bond_shake",**report)
