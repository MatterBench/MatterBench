"""Optional writer for the documented, solver-independent fixed-cell records."""
import hashlib
import json
from pathlib import Path
import time


class Recorder:
    """Record successive accepted structures, energies in eV and forces in eV/angstrom."""

    def __init__(self, folder, *, engine, method, parameters, launch_id, symbols,
                 xyz_A, cell_A, fixed_atoms, charge, limits):
        self.t0=time.perf_counter()
        self.folder=Path(folder)
        self.folder.mkdir(parents=True,exist_ok=True)
        self.run=launch_id
        self.labels=list(symbols)
        self.fixed=set(map(int,fixed_atoms))
        self.n=0
        self.done=False
        data=dict(engine=engine,method=method,parameters=parameters,launch_id=launch_id,
                  symbols=self.labels,xyz_A=[list(map(float,v)) for v in xyz_A],
                  cell_A=[list(map(float,v)) for v in cell_A],fixed_atoms=sorted(self.fixed),
                  charge=int(charge),limits=list(map(float,limits)))
        path=self.folder/"input.json"
        with path.open("x",encoding="utf-8") as out:
            json.dump(data,out,allow_nan=False,indent=2)
        self.fingerprint=hashlib.sha256(path.read_bytes()).hexdigest()
        for name in ("positions.xyz","steps.jsonl"):
            (self.folder/name).touch(exist_ok=False)

    def record(self,xyz_A,forces_eV_A,energy_eV,cell_A,state="running"):
        """Call at step zero and each accepted step. Set the actual stop state on the last call."""
        if self.done or state not in ("running","converged","failed"):
            raise ValueError("Unexpected solver state")
        rows=[(s,*map(float,x),*map(float,f)) for s,x,f in zip(self.labels,xyz_A,forces_eV_A,strict=True)]
        peak=max(abs(v) for i,row in enumerate(rows) if i not in self.fixed for v in row[4:])
        energy=float(energy_eV)
        row=dict(step=self.n,launch_id=self.run,input_sha256=self.fingerprint,
                 elapsed_s=time.perf_counter()-self.t0,energy_eV=energy,max_force_eV_A=peak,
                 cell_A=[list(map(float,v)) for v in cell_A],state=state)
        with (self.folder/"positions.xyz").open("a",encoding="utf-8") as out:
            print(len(rows),file=out)
            print(self.run,self.n,energy,file=out)
            for line in rows:
                print(*line,file=out)
        with (self.folder/"steps.jsonl").open("a",encoding="utf-8") as out:
            print(json.dumps(row,allow_nan=False),file=out)
        self.n+=1
        self.done=state!="running"
