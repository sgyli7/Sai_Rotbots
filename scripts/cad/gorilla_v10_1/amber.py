"""Transfer the two installed rear bezel swatches. Retain all other finishes."""
from pathlib import Path
import json,shutil
from hand_trial import H, hashfile,dump,copy
BASE=H/'field/verified_display'
DEST=H/'field/amber'
def recolor(src,dest):
    a=json.loads((src/'manifest.json').read_bytes())
    original={r['name']:r for r in a['parts']}
    dest.mkdir(parents=True)
    for name in ('meshes','native','ink'):shutil.copytree(src/name,dest/name,copy_function=copy)
    for name in ('wrist.step','LICENSE.Tesollo'):copy(src/name,dest/name)
    pairs={}
    for s in 'RL':
        dst='torso_front_rad_bezel_'+s
        ref='torso_dorsal_inlet_ring_'+s
        assert original[dst]['material']==original[ref]['material']
        for k in ('rgba','finish'):original[dst][k]=original[ref][k]
        pairs[dst]=ref
    a['metadata']['livery']={'only':pairs,'visual_parent':hashfile(src/'manifest.json'),'sRGB':'#FFAD14'}
    a['summary']['assembly_name']='GORILLA 10.1  /  Amber'
    dump(dest/'manifest.json',a)
    print(hashfile(dest/'manifest.json'))
if __name__=='__main__':recolor(BASE,DEST)
