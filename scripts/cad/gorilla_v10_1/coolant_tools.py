"""Liquid module study. Neutral geometry in mm. Positive Y points forward."""
from pathlib import Path
import math,sys,json
import numpy as np
import trimesh
from v101_kit import H,Kit,one,mirror_x,bd,props,hashfile,BASE_MAT,dump
from functools import lru_cache
SRC=H/'revision_c/neutral'
W=H/'coolant_work'
RAW=json.loads((SRC/'manifest.json').read_text())
P={r['name']:r for r in RAW['parts']}
D='torso_dorsal_'
AXIS=bd.Axis((0,-310,1887),(1,0,0))
def swing(s):return s.rotate(AXIS,17.)
def unswing(s):return s.rotate(AXIS,-17.)
def gp(p):return np.array(tuple((bd.Vector(*p)-AXIS.position).rotate(bd.Axis.X,17.)+AXIS.position))
def box(l,h):
    return bd.Solid.make_box(*map(float,np.subtract(h,l)),bd.Plane(origin=tuple(l)))
def cyl(a,b,r):
    v=np.subtract(b,a)
    return bd.Solid.make_cylinder(r,float(np.linalg.norm(v)),bd.Plane(origin=tuple(a),z_dir=tuple(v)))
@lru_cache(None)
def source(n):return one(bd.import_brep(SRC/'native'/(n+'.brep')))
@lru_cache(None)
def mesh(n):return trimesh.load(SRC/P[n]['mesh_stl'])
def relevant(a,b):
    for n,r in P.items():
        u,v=np.asarray(r['bbox_mm'])
        if np.all(np.maximum(a,u)<=np.minimum(b,v)+.025):yield n
def ray(a,b,swing=False):
    a,b=map(gp,(a,b)) if swing else (np.array(a,dtype=float),np.array(b,dtype=float))
    r=b-a;d=np.linalg.norm(r)
    result=[]
    for n in relevant(np.minimum(a,b),np.maximum(a,b)):
        p,_,_=mesh(n).ray.intersects_location(a[None,:],r[None,:],multiple_hits=True)
        ts=sorted((p.reshape(-1,3)-a)@(r/d))
        if ts and ts[0]<d:
            result.append((ts[0],n,[round(float(x),2)for x in ts if x<=d]))
    print(tuple(a.round(1).tolist()),tuple(b.round(1).tolist()),[(n,y)for t,n,y in sorted(result)],flush=True)
def near(points,r=7.6,omit=()):
    pieces=[trimesh.creation.cylinder(r,segment=np.stack((a,b)),sections=20) for a,b in zip(points,points[1:])]
    tool=trimesh.util.concatenate(pieces);mgr=trimesh.collision.CollisionManager();mgr.add_object('probe',tool)
    hits=[n for n in relevant(*tool.bounds) if n not in omit and mgr.in_collision_single(mesh(n))]
    print('near',points,r,hits,flush=True)
    return hits
