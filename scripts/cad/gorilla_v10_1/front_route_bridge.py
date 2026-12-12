"""Install the optional conductive path in an isolated Field diagram without changing Field."""
from pathlib import Path
import math,sys,os,json
import numpy as np
sys.path.insert(0,str(Path(__file__).parent))
import arm_compare as review
H=review.STORE/'v10_1'
SRC=H/'field/verified'
KIT=H/'parts/front_bridge'
OUT=H/'front_route/bridge'
M=json.loads((SRC/'manifest.json').read_text())
K=json.loads((KIT/'index.json').read_text())
assert K['extra']['parent']==review.sha(SRC/'manifest.json')
T=np.asarray(M['metadata']['stance']['world_transforms_mm']['root'])
def prepare():
    from front_route import fc,trimesh,md,dump,hashfile
    OUT.mkdir(exist_ok=True,parents=True)
    for n,r in K['modules'].items():
        f=KIT/(n+'.stl');assert hashfile(f)==r['h1']['stl_sha256']
        trimesh.load_mesh(f).apply_transform(T).export(OUT/f.name)
    pp=fc.passages()['upper']
    lo,hi=np.array(pp.bounding_box()).reshape((2,3))
    inverse=np.linalg.inv(T);parts=[]
    changed=set()
    for r in M['parts']:
        corners=trimesh.transform_points(trimesh.bounds.corners(np.array(r['bbox_mm'])),inverse)
        if np.any(corners.min(0)>hi+.1)or np.any(corners.max(0)<lo-.1):continue
        obj=fc.solid(trimesh.load_mesh(SRC/r['mesh_stl'],process=False).apply_transform(inverse));parts.append(obj)
        if r['name']=='torso_inlet_riser_R':
            segment=obj^fc.box(209,94,1826,50,45,79)
            msh=segment.to_mesh64()
            trimesh.Trimesh(msh.vert_properties[:,:3],msh.tri_verts,process=False).apply_transform(T).export(OUT/'wall.stl')
    old=md.Manifold.batch_boolean([pp,*parts],md.OpType.Subtract)
    new=md.Manifold.batch_boolean([old,*[fc.solid(trimesh.load_mesh(KIT/(n+'.stl'),process=False))
        for n in K['modules'] if n.endswith('_R')]],md.OpType.Subtract)
    assert new.status()==md.Error.NoError
    main=max(new.decompose(),key=lambda g:g.volume())
    through=fc.measure(main,'upper',1)
    assert min(through.values())>1
    cuts=[]
    for y in range(99,135):
        a,b=[g.rotate((-90,0,0)).slice(-y-.1).area() for g in (old,new)]
        cuts.append([y+.1,a,b,(a-b)/a])
    print('loss',max(cuts,key=lambda row:row[-1]))
    dump(OUT/'flow_check.json',dict(kit=hashfile(KIT/'index.json'),parent=hashfile(SRC/'manifest.json'),
        right_side=through,planes_y_mm_before_after_loss=cuts,scope='Right branch geometric sections at same fixed fan phase, no flow or temperature test.'))
def render():
    def collect(folder):
        table={}
        for r in M['parts']:
            n=r['name']
            if n in ('board_wrist_pitch_R','torso_driver_pad_8_R','torso_driver_spreader_R'):
                rr=dict(r)
                if n.startswith('board_'):rr['rgba']=[.64,.82,.16,1.]
                table[n]=(rr,SRC/r['mesh_stl'])
        for n,r in K['modules'].items():
            if not n.endswith('_R'):continue
            rr=dict(r);rr['rgba']=([.24,.70,.70,1.] if '_comb_'in n else [.94,.62,.19,1.] if '_link_'in n else [.08,.12,.15,1.])
            table[n]=(rr,OUT/(n+'.stl'))
        table['wall']=(dict(rgba=[.34,.40,.42,1.],material='wall'),OUT/'wall.stl')
        return dict(pose=T.tolist(),kit=review.sha(KIT/'index.json'),source=review.sha(SRC/'manifest.json'),
                    meshes={n:review.sha(f)for n,(p,f)in table.items()}),table
    review.DEST=OUT
    review.SOURCE={'frame':SRC}
    review.EYES={'rear':[2,-6.5,2.4],'front':[2.9,7.,2.8]}
    review.HEIGHT=.330
    review.PIXELS=(993,1040)
    review.AIM=((T@np.array([180.,56.,1776.,1.]))[:3]*.001).tolist()
    review.collect=collect
    review.render()
if __name__=='__main__':
    if 'bpy'in sys.modules:render()
    else:prepare()
