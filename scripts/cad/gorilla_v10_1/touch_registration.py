"""Read-only registration of the installed field pose against the neutral screen plane."""
from pathlib import Path
import numpy as np
import hashlib,json,trimesh
from scipy.spatial import cKDTree
ROOT=Path(__file__).resolve().parents[3]
H=ROOT/'artifacts/gorilla_v0_2/v10_1'
OUT=H/'touch_work'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def run(dest=H/'field/posed'):
    src=dest/'manifest.json'
    posed=read(src);m=posed['metadata']
    tf=np.array(m['stance']['world_transforms_mm']['root'])
    parts={r['name']:r for r in posed['parts']}
    x=read(OUT/'screen.json')
    center=(tf@np.r_[x['center_mm'],1.])[:3]
    normal,right,up=[tf[:3,:3]@x[n] for n in ('normal','right','up')]
    np.testing.assert_allclose(np.cross(right,up),normal,atol=1.e-9)
    def px(a,b):
        return center+(a-160)*.18*right+(120-b)*.18*up
    quad=np.array([px(*p) for p in ((0,0),(320,0),(320,240),(0,240))])
    files={};sums=0;kit={}
    for key in ('touch','touch_fix'):
        base=H/'parts'/key
        ix=read(base/'index.json')
        kit[key]=sha(base/'index.json')
        assert kit[key]==m['details'][key]['sha256']
        sums+=ix['summary']['delta']
        for n in ix['removed']:assert n not in parts
        for n,r in ix['modules'].items():
            files[n]=(base/(n+'.stl'),r)
    witnesses=[]
    for n,(p,r)in files.items():
        assert sha(p)==r['h1']['stl_sha256']
        assert parts[n]['h1']['stl_sha256']==sha(p)
        actual=trimesh.load_mesh(dest/parts[n]['mesh_stl'])
        assert actual.is_volume
        expected=trimesh.load_mesh(p).apply_transform(tf)
        gap=max(cKDTree(actual.vertices).query(expected.vertices)[0].max(),cKDTree(expected.vertices).query(actual.vertices)[0].max())
        assert gap<.0005,(n,gap)
        witnesses.append(dict(name=n,posed_mesh_sha256=sha(dest/parts[n]['mesh_stl']),gap_mm=float(gap)))
        if n=='touch_active':
            assert np.max(cKDTree(actual.vertices).query(quad)[0])<.0005
    output=dict(sha=sha(src),script=sha(Path(__file__)),index=kit,count=len(files),mass_delta_kg=sums,
                target='touch_active',center_mm=center,front_plane_corners_mm=quad,normal=normal,right=right,
                up=up,hide_when_textured=[n for n in files if n.startswith('touch_ui_')],
                button_mm=[px(20,160),px(300,222)],witnesses=witnesses,
                limitation='Diagnostic face registration at field pose only. No live HMI firmware or power claim.')
    (OUT/'field_registration.json').write_text(json.dumps(output,indent=2,default=lambda v:v.tolist())+'\n')
    print(len(files),sums,max(w['gap_mm']for w in witnesses),center,normal,right,up)
if __name__=='__main__':run()
