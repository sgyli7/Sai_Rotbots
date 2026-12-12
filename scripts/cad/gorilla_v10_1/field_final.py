"""Last support substitutions. Keep the 17 metrology skins separate from the rigid source."""
import json,shutil,argparse
from pathlib import Path
import numpy as np
from hand_trial import H, hashfile, copy, dump
import field
HERE=H/'field'
KITS=['waist_fit','waist_caps','shoulder_fit','rib_fit','duct_fit']
def verify():
    field.PARENT=HERE/'posed'
    field.apply(HERE/'verified',KITS)
def display():
    src=HERE/'verified';prior=HERE/'precision';dest=HERE/'verified_display'
    raw=json.loads((src/'manifest.json').read_bytes())
    fine={p['name']:p for p in json.loads((prior/'manifest.json').read_bytes())['parts']if p.get('display')}
    assert len(fine)==17
    (dest/'meshes').mkdir(parents=True)
    for rel in ('ink','native'):shutil.copytree(src/rel,dest/rel,copy_function=copy)
    for name in ('wrist.step','LICENSE.Tesollo'):copy(src/name,dest/name)
    altered={}
    for p in raw['parts']:
        n=p['name'];f=p['mesh_stl']
        if n in fine:
            row=fine[n]
            assert p['h1']['brep_sha256']==row['display']['source_brep_sha256']
            assert hashfile(src/f)==row['display']['original_posed_sha256']
            assert hashfile(prior/f)==row['display']['posed_sha256']
            assert row['link']==p['link'] and row['rgba']==p['rgba']
            copy(prior/f,dest/f)
            p.update(display=row['display'],bbox_mm=row['bbox_mm'])
            altered[n]=row['display']['posed_sha256']
        else:copy(src/f,dest/f)
    proof=dict(attachment_sha256=hashfile(src/'manifest.json'),refinements=altered,same_native=True)
    assert len(altered)==17
    raw['metadata']['display_receipt']=proof
    dump(dest/'manifest.json',raw)
    dump(dest/'receipt.json',dict(**proof,display_sha256=hashfile(dest/'manifest.json')))
if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('--display-only',action='store_true')
    if not a.parse_args().display_only:verify()
    display()
