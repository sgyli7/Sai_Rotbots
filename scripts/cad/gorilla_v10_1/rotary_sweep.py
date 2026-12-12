"""Find rear hip cartridge conflicts to reject in free training. Rigid transforms, neutral mm.
FCL screens triangulated boundaries then OCCT measures suspect pairs. Not a swept-volume proof.

Requires python-fcl 0.7.0.11 in the checking environment only.
"""
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
from functools import lru_cache
from itertools import product
import fcl
import trimesh
from v101_kit import *
from parent_cache import parent
from gorilla_v10_1.frames import body_for
import gorilla_v10_occt as ck
from OCP.gp import gp_Trsf
from OCP.TopLoc import TopLoc_Location

out=H/'rotary_work'
def setup():
    global db,rows,names,bounds,active,links,refs
    db={};rows=dict(OLDPART);refs={}
    for kit in [('arms_final' if (H/'parts/arms_final/index.json').is_file() else 'arms'),'boards','pelvis','power','sense','knee','upper','rotary']:
        d=H/'parts'/kit
        if not (d/'index.json').exists():continue
        regs=json.loads((d/'index.json').read_text())
        refs[kit]=hashfile(d/'index.json')
        for n in regs['removed']: rows.pop(n,None)
        for n,p in regs['modules'].items():
            rows[n]=p;db[n]=(d/(n+'.stl'),d/(n+'.brep'))
    names=list(rows)
    bounds=np.array([p['bbox_mm']for p in rows.values()])
    links=np.array([body_for(p)for p in rows.values()])
    active=[j for j,n in enumerate(names)if n in (
           'rotary_hip_roll_housing_R','rotary_hip_roll_closure_R','rotary_hip_roll_end_R','hip_roll_cap_rear_R')]

@lru_cache(None)
def mesh(j):
    n=names[j]
    path=db[n][0]if n in db else BASE/rows[n]['mesh_stl']
    return trimesh.collision.mesh_to_BVH(trimesh.load(path,process=False))

def mov(j,M):
    return fcl.CollisionObject(mesh(j),fcl.Transform(M[:3,:3],M[:3,3]))

@lru_cache(None)
def solid(j):
    n=names[j]
    return one(bd.import_brep(db[n][1]) if n in db else parent(n))

def native(i,j,M):
    tr=gp_Trsf();tr.SetValues(*M[:3,:].ravel().tolist())
    ck.SHAPES=[solid(i).wrapped.Moved(TopLoc_Location(tr)),solid(j).wrapped]
    r=ck.common((0,1))
    assert 'error'not in r and 'negative_fragments_mm3'not in r
    return r.get('common_mm3',0.)

def rot(axis,angle,centre):
    M=np.eye(4)
    M[:3,:3]=Rotation.from_euler(axis,angle,degrees=True).as_matrix()
    M[:3,3]=np.array(centre)-M[:3,:3]@centre
    return M

def yaw(a):return rot('z',a,[215,-35,1385])
def roll(b):return rot('y',b,[258,-35,1320])
def flex(c):return rot('x',c,[318,0,1295])
def shoulder(arm,adduction):
    return rot('x',arm,[395,-105,1945])@rot('y',adduction,[475,-105,1945])

def probe(label0,mask,poses):
    idx=np.where(mask)[0];static={};hits=[];n_ok=0;bad=0;mins=(1e7,)
    bbox=bounds[idx]
    for qs,tf in poses:
        n_ok+=1
        for i in active:
            c=np.mean(bounds[i],axis=0);h=.5*np.diff(bounds[i],axis=0).ravel()
            half=np.abs(tf[:3,:3])@h;mid=tf[:3,:3]@c+tf[:3,3]
            d=np.linalg.norm(np.maximum(0,np.maximum(mid-half-bbox[:,1],bbox[:,0]-mid-half)),axis=1)
            candidates=idx[np.flatnonzero(d<=max(0.,min(mins[0],12.)))]
            if not len(candidates):continue
            mob=mov(i,tf)
            for j in candidates:
                if j not in static:static[j]=mov(j,np.eye(4))
                gap=fcl.distance(mob,static[j],fcl.DistanceRequest(),fcl.DistanceResult())
                if gap<mins[0]:mins=gap,names[i],names[j],qs
                if gap<.00001 and fcl.collide(mob,static[j],fcl.CollisionRequest(),fcl.CollisionResult()):
                    hits.append((qs,i,int(j),tf))
    examples={}
    for qs,i,j,tf in hits:
        key=names[i]+' / '+names[j]
        if key in examples and examples[key]['witness_mm3']>.02:continue
        val=native(i,j,tf)
        example=examples.setdefault(key,dict(witness_mm3=0,at=qs))
        if val>example['witness_mm3']:example.update(witness_mm3=val,at=qs)
    print(label0,n_ok,len(hits),mins,examples,flush=True)
    return dict(count=n_ok,comparators=len(idx),candidate_hit_count=len(hits),first_volume_witnesses=examples,
                closest_mesh=mins,candidates=[(q,names[i],names[j])for q,i,j,_ in hits])

def run():
    setup()
    # all tests in frame of stationary comparator
    base=(links=='pelvis')|(links=='waist_yaw')|(links=='torso')
    hipyaw=probe('pelvis',base,(([float(a)],yaw(a)) for a in range(-28,29)))
    leg=probe('thigh',links=='thigh_R',(([a,b],np.linalg.inv(roll(a)@flex(b)))for a,b in product(range(-22,23,2),range(-52,87,2))))
    upper=np.array([(r['subassembly']=='arm_R' and r['link']!='shoulder_pitch_R')for r in rows.values()])
    arm=probe('arm',upper,(([a,b,c],np.linalg.inv(shoulder(b,c))@yaw(a))for a,b,c in product([-28,-22,-12,0,12,22,28],range(-60,93,4),[-32,-25,-18,-12,0,3,5,12,19,24])))
    assert refs=={s:hashfile(H/'parts'/s/'index.json') for s in refs}
    dump(out/'sweep.json',dict(inputs=refs,grid_deg=dict(pelvis=['yaw',[-28,28,1]],thigh=['roll',[-22,22,2],'pitch',[-52,86,2]],arm=['hip_yaw',[-28,-22,-12,0,12,22,28],'shoulder_pitch',[-60,92,4],'shoulder_roll_positive_inward',[-32,-25,-18,-12,0,3,5,12,19,24]]),scope='Right rear drive external solids only. Pelvis test rotates yaw degrees including coupled torso held straight; thigh test rotates hip roll and pitch; arm test rotates hip yaw, shoulder pitch and roll, elbow and trunk held. Other sample combinations, dynamics, interior containment and swept tolerances unqualified. FCL surface samples only. Native volumes are rejection witnesses, not geometry maxima. Ignore closest_mesh=1e7 if no AABBs within 12mm.',active=[names[i]for i in active],pelvis=hipyaw,thigh=leg,arm=arm))

if __name__=='__main__':run()
