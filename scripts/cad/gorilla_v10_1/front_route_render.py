"""Blender 4.0, same orthographic projection and actual posed CAD, isolation colours only."""
from pathlib import Path
import math,sys,os,json
sys.path.insert(0,str(Path(__file__).parent))
import arm_compare as review
H=review.STORE/'v10_1'
SRC=H/'field/verified'
OUT=H/'front_route'
M=json.loads((SRC/'manifest.json').read_text())
assert review.sha(SRC/'manifest.json')==json.loads((OUT/'evidence.json').read_text())['source']
STEMS=('torso_dorsal_upper_louvers_','torso_front_rad_bezel_','torso_intake_chevron_rib_',
       'torso_front_intake_chevron_','torso_front_rad_core_','torso_inlet_vane_','torso_inlet_land_','torso_booster_')
MODES={
    'hero':([0.,.01,1.793],(924,726),1.055,{'front':[0.,7.,.5],'back':[0.,-7.,.5]}),
    'side':([.213,.043,1.865],(1600,956),.598,{'section':[-7.,4.7,1.7]}),
    'port':([-.213,.04,1.87],(1600,956),.615,{'section':[-7.,4.7,1.70]}),
    'twin':([.165,-.062,2.053],(562,364),.076,{'fan':[1.25,7.,.42]}),
    'route':([0.,.027,1.893],(1096,796),.883,{'overview':[2.45,7.,4.7]}),
}
def paint(r,color):
    return dict(r,rgba=[v/255. for v in bytes.fromhex(color)]+[1.],material='probe_'+color)
def place(kind):
    center,pixels,span,views=MODES[kind]
    def collect(folder):
        table={}
        for r in M['parts']:
            n=r['name']
            if kind=='hero':
                if r['bbox_mm'][1][2]<1190.:continue
                if n.startswith(('torso_front_rad_bezel_','torso_dorsal_upper_louvers_')):r=paint(r,'BADD3F')
                if n.startswith('torso_dorsal_inlet_ring_'):r=paint(r,'DE8D2E')
            if kind in ('side','port','route'):
                if not n.startswith(STEMS)or (kind=='port'and not n.endswith('_L'))or (kind=='side' and not n.endswith('_R')):continue
                if n.startswith('torso_front_rad_bezel_'):r=paint(r,'C5E541')
                if n.startswith(('torso_dorsal_upper_louvers_','torso_front_intake_chevron_')):r=paint(r,'858B86')
                if n.startswith('torso_booster_'):r=paint(r,'272C2C')
            if kind=='twin' and (not n.startswith('torso_booster_')or not n.endswith('_R')):continue
            table[n]=(r,SRC/r['mesh_stl'])
        if kind in ('side','port','route'):
            for s in (['R'] if kind=='side' else ['L']if kind=='port'else ['R','L']):
                table['flow_'+s]=(paint({},'218E8B'),OUT/f'flow_{s}.stl')
        return dict(pose=M['metadata']['stance']['world_transforms_mm']['root'],source=review.sha(SRC/'manifest.json'),
                    meshes={n:review.sha(f)for n,(p,f)in table.items()}),table
    review.DEST=OUT/kind
    review.SOURCE={'frame':SRC}
    review.EYES=views;review.AIM=center;review.HEIGHT=span;review.PIXELS=pixels
    review.collect=collect
    review.render()
if __name__=='__main__':
    for name in sys.argv[sys.argv.index('--')+1:]:place(name)
