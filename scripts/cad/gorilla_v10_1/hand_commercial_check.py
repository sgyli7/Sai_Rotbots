"""Reopen the standard or short-wrist DG-5F visual assembly, checking nominal fit and gaps only.

Requires python-fcl. This is a triangle surface check. It cannot certify solid
containment, fit, dynamic collisions or a live joint envelope on the robot.
"""
import sys
from functools import lru_cache
import hashlib,json,itertools
from pathlib import Path
import numpy as np
import trimesh
import fcl
ROOT=Path(__file__).resolve().parents[3]/'artifacts/gorilla_v0_2/v10_1/dg5f'
OUT=ROOT/('short' if '--short'in sys.argv else 'stock')

def sha(p):
    with open(p,'rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def load(p):return json.loads(Path(p).read_bytes())
data=load(OUT/'manifest.json')
hands=load(OUT/'hands.json')
donor=load(ROOT.parent/'dg4f/gripper/manifest.json')
rows={r['name']:r for r in data['parts']}
bbox={n:np.asarray(r['bbox_mm'])for n,r in rows.items()}
@lru_cache(None)
def mesh(n):
    return trimesh.load_mesh(OUT/rows[n]['mesh_stl'],process=False)
@lru_cache(None)
def obj(n):
    t=mesh(n)
    b=fcl.BVHModel()
    b.beginModel(len(t.vertices),len(t.faces))
    b.addSubModel(np.asarray(t.vertices,dtype=float),np.asarray(t.faces,dtype=np.int32))
    b.endModel()
    return fcl.CollisionObject(b)
def bbox_gap(a,b):
    v=np.maximum(np.maximum(bbox[a][0]-bbox[b][1],bbox[b][0]-bbox[a][1]),0.)
    return np.linalg.norm(v)
def dist(a,b):
    out=fcl.DistanceResult()
    d=fcl.distance(obj(a),obj(b),fcl.DistanceRequest(enable_nearest_points=True),out)
    hit=fcl.collide(obj(a),obj(b),fcl.CollisionRequest(),fcl.CollisionResult())>0 if d<.01 else False
    return dict(a=a,b=b,gap_mm=float(max(d,0.)),intersecting_surfaces=hit)
def closest(links,others):
    order=sorted((bbox_gap(a,b),a,b) for a,b in itertools.product(links,others))
    best=None
    for g,a,b in order:
        if best and g>best['gap_mm']:break
        row=dist(a,b)
        if not best or row['gap_mm']<best['gap_mm']:best=row
    return best
def tag(n):
    t=n.removeprefix('dg_link_').split('_')[0]
    return int(t) if t.isdigit() else 0
def inspect(s):
    t='_'+s
    links=[n for n in rows if n.startswith('dg_link_')and n.endswith(t)]
    base=[n for n in rows if not n.startswith('dg_') and n.endswith(t)]
    texts={}
    for group,prefixes in [('forearm',('forearm','wrist')),('knee',('thigh_knee','knee_')),('thigh',('thigh',)),('hip',('hip','pelvis'))]:
        selected=[n for n in base if n.startswith(prefixes)]
        texts[group]=closest(links,selected)
    near=[dist(a,b) for a in links for b in rows if not b.startswith('dg_link_')and bbox_gap(a,b)<4.]
    internal=[dist(a,b)for a,b in itertools.combinations(links,2)if bbox_gap(a,b)<8.]
    finger={}
    for i,j in itertools.combinations(range(1,6),2):
        finger[f'{i}_{j}']=closest([a for a in links if tag(a)==i],[b for b in links if tag(b)==j])
    for h in internal:
        a,b=[h[key].removeprefix('dg_')[:-2]for key in ('a','b')]
        h['adjacent']=hands[s]['links'][a]['parent']==b or hands[s]['links'][b]['parent']==a
    return dict(external=near,nearest_robot=texts,closest_between_digits=finger,
        vendor_near=internal,vendor_intersections=[h for h in internal if h['intersecting_surfaces']])
def main():
    old=[r for r in donor['parts']if not r['name'].startswith('dg_link_') and (not r['name'].startswith('dg_') or r['name'].startswith('dg_adapter_'))]
    for r in old:
        assert r==rows[r['name']]
        assert sha(OUT/r['mesh_stl'])==sha(ROOT.parent/'dg4f/gripper'/r['mesh_stl'])
    results={s:inspect(s) for s in ('R','L')}
    for s,k in results.items():
        print(s,'external',k['external'],'robot',k['nearest_robot'])
        print('finger min',min(k['closest_between_digits'].values(),key=lambda z:z['gap_mm']))
        print('internal hits',len(k['vendor_intersections']),[h for h in k['vendor_intersections']if not h['adjacent']])
    out=dict(scope=__doc__,manifest=sha(OUT/'manifest.json'),hands=sha(OUT/'hands.json'),
             unmodified_donor_rows=len(old),by_side=results)
    (ROOT/(OUT.name+'_clearance.json')).write_text(json.dumps(out,indent=2)+'\n')
if __name__=='__main__':main()
