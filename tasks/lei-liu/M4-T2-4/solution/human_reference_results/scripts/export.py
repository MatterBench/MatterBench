from meeko import PDBQTMolecule,RDKitMolCreate
from rdkit import Chem
from pathlib import Path as P
import os
os.chdir(P(__file__).resolve().parent)
with Chem.SDWriter('poses.sdf') as out:
 for f in sorted(P('run').glob('*_B*_*.pdbqt')):
    k=f.stem.split('_')[2]
    native=Chem.SDMolSupplier('../data/ligands/'+k+'.sdf')[0]
    pose,=RDKitMolCreate.from_pdbqt_mol(PDBQTMolecule.from_file(str(f),poses_to_read=1,skip_typing=True))
    assert pose.GetNumConformers()==1
    pose=Chem.RemoveHs(pose)
    Chem.AssignStereochemistryFrom3D(pose,replaceExistingTags=True)
    assert Chem.MolToSmiles(native)==Chem.MolToSmiles(pose),f
    pose.SetProp('_Name',f.stem)
    out.write(pose)
print('passed')
