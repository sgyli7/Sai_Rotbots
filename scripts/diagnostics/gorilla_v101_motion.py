"""Finite CAD pose audit on the MuJoCo rigid-body map, independent of collision proxies.

Run .venv/bin/python -B scripts/diagnostics/gorilla_v101_motion.py --runtime PATH
with PATH pointing to the matching nominal robot.xml and contract.json folder.
Coordinates in the saved relative transforms are millimetres. Contact candidates
are verified by gorilla_v101_motion_native.py against the same placed STEP.
"""
import argparse
from collections import defaultdict
from pathlib import Path
import hashlib
import json
import sys
import time

import mujoco as mj
import numpy as np
from scipy.optimize import least_squares

ROOT=Path(__file__).resolve().parents[2]
H=ROOT/'artifacts/gorilla_v0_2/v10_1'
sys.path[:0]=[str(ROOT/'scripts/models/gorilla_v10_1'),str(ROOT/'.scratch/gorilla_v10_physics')]
from frames import body_for, GROUPS, SIDES
import fcl

TRI=np.dtype([('n','<f4',(3,)),('v','<f4',(3,3)),('attr','<u2')])
PAIRS={
    'hand_knee':(('hand','grip','wrist_pitch'),('thigh','shin')),
    'forearm_hip':(('forearm','elbow','wrist_crank','wrist_rod','elbow_rod'),('hip_yaw','hip_roll','pelvis','thigh')),
    'hand_hip':(('hand','grip','wrist_pitch'),('hip_yaw','hip_roll','pelvis')),
    'arm_torso':(('elbow','forearm','upper_arm','elbow_crank','elbow_rod'),('torso',)),
}


def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def read(p):
    return json.loads(p.read_bytes())


def save(p,doc):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(doc,indent=2,allow_nan=False,default=lambda v:v.tolist())+'\n')


def posture(m,c,mode):
    """Fixed feet in the stance set. Rocker probes are isolated deflections."""
    d=mj.MjData(m)
    command={key:np.degrees(v).round(8)for key,v in zip(c['joint_order'],c['command_ranges_rad'])}
    hard={key:np.degrees(v).round(8)for key,v in zip(c['joint_order'],c['hard_ranges_rad'])}
    yaw_lo,yaw_hi=command['shoulder_yaw_R']
    roll_lo,roll_hi=command['shoulder_roll_R']
    mj.mj_forward(m,d)
    yield 'datum',d.qpos.copy()
    if mode in ('rocker','combined'):
        values=(-1.,-.25,-.1,.1,.25,.5,1.,2.,5.) if mode=='rocker' else (-1.,1.)
        for deg in values:
            d.qpos[:]=c['start']
            for eq in c['joint_equalities']:
                d.joint(eq['joint2']).qpos[0]=np.deg2rad(deg)
                d.joint(eq['joint1']).qpos[0]=np.deg2rad(deg)*eq['polycoef'][1]
            yield 'rocker_'+str(deg),d.qpos.copy()
        if mode=='rocker':return
    if mode in ('shoulder','combined'):
        for roll in dict.fromkeys((roll_lo,-1.,roll_hi)):
            for yaw in dict.fromkeys((yaw_lo,-15.,0.,yaw_hi)):
                d.qpos[:]=c['start']
                for s in SIDES:
                    d.joint('shoulder_roll_'+s).qpos[0]=np.deg2rad(roll)
                    d.joint('shoulder_yaw_'+s).qpos[0]=np.deg2rad(yaw if s=='R' else -yaw)
                yield f'roll_{roll}_yaw_{yaw}',d.qpos.copy()
        for roll in hard['shoulder_roll_R']:
            for yaw in (yaw_lo,yaw_hi):
                d.qpos[:]=c['start']
                for s in SIDES:
                    d.joint('shoulder_roll_'+s).qpos[0]=np.deg2rad(roll)
                    d.joint('shoulder_yaw_'+s).qpos[0]=np.deg2rad(yaw if s=='R' else -yaw)
                yield f'hard_roll_{roll}_yaw_{yaw}',d.qpos.copy()
        if mode=='shoulder':return
    yield 'stand',np.array(c['start'])
    yield 'hot',np.array(c['hot_start']['start'])
    d.qpos[:]=c['start']
    mj.mj_forward(m,d)
    feet0=np.stack([d.body('foot_'+s).xpos.copy() for s in SIDES])
    passive=[m.joint(t+'_'+s).qposadr[0]for t in ('elbow_crank','elbow_rod','wrist_crank','wrist_rod')for s in SIDES]
    def closure(x):
        d.qpos[passive]=x
        mj.mj_forward(m,d)
        return d.efc_pos[d.efc_type==mj.mjtConstraint.mjCNSTR_EQUALITY]*1000.
    # Arm wave endpoints from the runtime swing screen. The final two poses
    # challenge knee/hand and hip/forearm on both sides at the same time.
    for name,knee,ankle,wave,roll,waist in [
        ('squat',-60,30,0,0,0),
        ('swing_l',-44,21.8,1,0,0),
        ('swing_r',-44,21.8,-1,0,0),
        ('reach_l',-74,36,1,1,-4),
        ('reach_r',-74,36,-1,1,4),
    ]:
        d.qpos[:]=c['start']
        d.joint('waist_yaw').qpos[0]=np.deg2rad(waist)
        for s,w in zip(SIDES,(wave,-wave)):
            for axis,deg in dict(hip_pitch=8.-knee-ankle,knee_pitch=knee,ankle_pitch=ankle,
                    ankle_output=ankle,rod=-ankle,shoulder_roll=roll,shoulder_pitch=-2+7*w,
                    elbow_pitch=3*w,wrist_pitch=1.3*w).items():
                d.joint(axis+'_'+s).qpos[0]=np.deg2rad(deg)
        mj.mj_forward(m,d)
        d.qpos[:3]+=feet0[0]-d.body('foot_L').xpos
        x=least_squares(closure,d.qpos[passive],ftol=1.e-12,xtol=1.e-12,gtol=1.e-12).x
        assert np.max(np.abs(closure(x)))<1.e-5
        for s,foot in zip(SIDES,feet0):
            np.testing.assert_allclose(d.body('foot_'+s).xpos,foot,atol=1.e-7)
            np.testing.assert_allclose(d.body('foot_'+s).xmat,np.eye(3).ravel(),atol=1.e-7)
        yield name,d.qpos.copy()
        if name.startswith('reach_') and mode=='combined':
            for s in SIDES:
                # The leading arm moves inward first. Then stress both arms.
                if s.lower()==name[-1]:
                    d.joint('shoulder_yaw_'+s).qpos[0]=np.deg2rad(yaw_hi if s=='R' else -yaw_hi)
            yield name+'_lead_in',d.qpos.copy()
            for s in SIDES:
                d.joint('shoulder_yaw_'+s).qpos[0]=np.deg2rad(yaw_hi if s=='R' else -yaw_hi)
            yield name+'_both_in',d.qpos.copy()


def stem(key):
    return key[:-2] if key.endswith(('_L','_R')) else key


def relative(t1,t2):
    R=t1[:3,:3].T
    return np.column_stack((R@t2[:3,:3],R@(t2[:3,3]-t1[:3,3])))


def same_transform_key(i,j,rel):
    return (i,j,*np.round(rel[:,:3].ravel(),10),*np.round(rel[:,3],7))


class Screen:
    def __init__(self,cad,runtime):
        files=dict(manifest=cad/'manifest.json',contract=runtime/'contract.json',
                   xml=runtime/'robot.xml',mapper=ROOT/'scripts/models/gorilla_v10_1/frames.py')
        self.pins={k:sha(p)for k,p in files.items()}
        self.pins['screen']=sha(Path(__file__))
        self.c=read(files['contract'])
        for key,label in (('manifest','cad_manifest'),('xml','model'),('mapper','mapper')):
            if self.pins[key]!=self.c[label+'_sha256']:raise ValueError('Stale '+key)
        self.m=m=mj.MjModel.from_xml_path(str(files['xml']))
        self.d=d=mj.MjData(m)
        mj.mj_forward(m,d)
        self.ref=d.xpos.copy()*1000.
        np.testing.assert_allclose(d.xmat.reshape(-1,3,3),np.tile(np.eye(3),(m.nbody,1,1)),atol=1.e-10)
        self.doc=read(files['manifest'])
        self.parts=self.doc['parts']
        self.names=[r['name']for r in self.parts]
        self.bodies=[body_for(r)for r in self.parts]
        assert len(set(self.names))==len(self.parts)==self.c['cad_occurrences']
        assert set(self.bodies)==set(GROUPS)==set(self.c['body_order'])
        self.ids=np.array([m.body(b).id for b in self.bodies])
        self.paths=[cad/r['mesh_stl']for r in self.parts]
        digest=hashlib.sha256()
        self.mesh_sha=[]
        self.pts=[]
        bounds=[];self.tris=0
        for p in self.paths:
            raw=p.read_bytes()
            key=hashlib.sha256(raw).digest()
            self.mesh_sha.append(key.hex());digest.update(key)
            count=int.from_bytes(raw[80:84],'little')
            assert len(raw)==84+50*count and count,p
            self.tris+=count
            v=np.frombuffer(raw,TRI,offset=84)['v'].reshape(-1,3)
            bounds.append([v.min(0),v.max(0)])
            self.pts.append(v.copy())
        self.pins['binary_stl_concat_sha256']=digest.hexdigest()
        self.b=np.array(bounds,dtype=float)
        self.models={}
        self.cache={}
        self.rotated={}
        self.focus={}
        for tag,(a,b)in PAIRS.items():
            left=np.array([i for i,n in enumerate(self.bodies) if stem(n) in a])
            right=np.array([i for i,n in enumerate(self.bodies) if stem(n) in b])
            self.focus[tag]=(np.repeat(left,len(right)),np.tile(right,len(left)))

    def obj(self,i):
        if i not in self.models:
            raw=self.paths[i].read_bytes()
            assert hashlib.sha256(raw).hexdigest()==self.mesh_sha[i]
            v=np.frombuffer(raw,TRI,offset=84)['v'].reshape(-1,3).astype(float)
            faces=np.arange(len(v),dtype=np.int32).reshape(-1,3)
            b=fcl.BVHModel()
            b.beginModel(len(faces),len(v))
            b.addSubModel(v,faces)
            b.endModel()
            self.models[i]=b,fcl.CollisionObject(b)
        return self.models[i][1]

    def closest(self,pair,tf,mid,h):
        i,j=pair
        gap=np.maximum(0.,np.abs(mid[i]-mid[j])-h[i]-h[j])
        lbs=np.linalg.norm(gap,axis=1)
        best=np.inf
        for k in np.argsort(lbs):
            if lbs[k]>=best:break
            a,b=int(i[k]),int(j[k])
            u,v=self.obj(a),self.obj(b)
            ta,tb=tf[self.ids[a]],tf[self.ids[b]]
            u.setTransform(fcl.Transform(ta[:,:3],ta[:,3]))
            v.setTransform(fcl.Transform(tb[:,:3],tb[:,3]))
            r=fcl.DistanceResult()
            value=max(fcl.distance(u,v,fcl.DistanceRequest(enable_nearest_points=True),r),0.)
            if value<best:
                best=value
                answer=dict(gap_mm=value,pair=[self.names[a],self.names[b]],bodies=[self.bodies[a],self.bodies[b]],
                            witnesses_mm=r.nearest_points if value>0 else None)
        return answer

    def screen(self,label,q):
        m,d=self.m,self.d
        d.qpos[:]=q
        mj.mj_forward(m,d)
        error=float(abs(d.efc_pos[d.efc_type==mj.mjtConstraint.mjCNSTR_EQUALITY]).max()*1000)
        if error>1.e-5:raise ValueError(('open loop',label,error))
        rot=d.xmat.reshape(-1,3,3)
        shift=d.xpos*1000-np.einsum('ijk,ik->ij',rot,self.ref)
        tf=np.dstack((rot,shift))
        # Tight transformed bounds matter for containment tests. A rotated
        # loose box can overrun its host box even for a fully embedded part.
        b=self.b.copy()
        for i,k in enumerate(self.ids):
            key=(i,*rot[k].round(12).ravel())
            if key not in self.rotated:
                v=self.pts[i]@rot[k].T
                self.rotated[key]=np.stack((v.min(0),v.max(0)))
            b[i]=self.rotated[key]+shift[k]
        mid=b.mean(1)
        h=(b[:,1]-b[:,0])*.5
        lo=mid-h-.0001
        hi=mid+h+.0001
        order=np.argsort(lo[:,2])
        z=lo[order,2]
        hits=[];broad=0;fresh=0;contained=0
        for k,i0 in enumerate(order):
            i=int(i0)
            js=order[k+1:np.searchsorted(z,hi[i,2],side='right')]
            js=js[(self.ids[js]!=self.ids[i]) & np.all(hi[js,:2]>=lo[i,:2],1)&np.all(lo[js,:2]<=hi[i,:2],1)]
            for j0 in js:
                a,b=sorted((i,int(j0)))
                broad+=1
                rel=relative(tf[self.ids[a]],tf[self.ids[b]])
                key=same_transform_key(a,b,rel)
                if key not in self.cache:
                    fresh+=1
                    u,v=self.obj(a),self.obj(b)
                    u.setTransform(fcl.Transform())
                    v.setTransform(fcl.Transform(rel[:,:3],rel[:,3]))
                    self.cache[key]=bool(fcl.collide(u,v,fcl.CollisionRequest(num_max_contacts=1),fcl.CollisionResult()))
                # FCL's BVH mesh test only sees surface intersections. Send
                # every possible all-inside case to exact native verification.
                inside=bool(np.all(lo[a]<=lo[b]+.0001)and np.all(hi[a]>=hi[b]-.0001)or
                            np.all(lo[b]<=lo[a]+.0001)and np.all(hi[b]>=hi[a]-.0001))
                if self.cache[key] or inside:
                    contained+=int(not self.cache[key])
                    hits.append(dict(pair=[self.names[a],self.names[b]],
                         bodies=[self.bodies[a],self.bodies[b]],candidate='mesh_hit' if self.cache[key] else 'nested_bounds',
                         transform_B_in_A=rel))
        gaps={tag:self.closest(pair,tf,mid,h)for tag,pair in self.focus.items()}
        command_order=self.c['joint_order']
        angles=np.degrees([d.joint(n).qpos[0]for n in command_order])
        cmd=np.degrees(self.c['command_ranges_rad'])
        hard=np.degrees(self.c['hard_ranges_rad'])
        def outside(bounds):
            return [n for n,val,(a,b) in zip(command_order,angles,bounds) if not a-1e-6<=val<=b+1e-6]
        print(label,'broad',broad,'new',fresh,'mesh',len(hits)-contained,'nested',contained,
              'gaps',{k:round(v['gap_mm'],2)for k,v in gaps.items()},'cmd+',outside(cmd),flush=True)
        passive=[]
        for n in self.c['passive_joints']:
            j=m.joint(n).id
            x=d.joint(n).qpos[0]
            low,high=m.jnt_range[j]
            if m.jnt_limited[j] and not low-1e-8<=x<=high+1e-8:
                passive.append(n)
        return dict(label=label,qpos=q,joint_deg=dict(zip(command_order,angles)),outside_command=outside(cmd),
            outside_hard=outside(hard),outside_passive=passive,max_abs_closure_mm=error,broad_pairs=broad,fresh_fcl_calls=fresh,
            mesh_hits=len(hits)-contained,nested_bounds=contained,candidates=hits,near=gaps,
            body_transforms_mm={name:tf[m.body(name).id]for name in GROUPS})

    def run(self,out,mode):
        records=[]
        for name,q in posture(self.m,self.c,mode):
            records.append(self.screen(name,q))
        save(out/'screen.json',dict(mode=mode,pins=self.pins,body_count=len(GROUPS),occurrences=len(self.names),
            triangle_count=self.tris,model_stage=self.c.get('source_stage'),records=records,
            scope='Discrete kinematic states. No dynamics, sweep, cable simulation, or deformation. Surface hit or nested box is never proof of positive common volume. Distances are triangle estimates.',
            focus_groups=PAIRS,mesh_sha256=dict(zip(self.names,self.mesh_sha))))


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--cad',type=Path,default=H/'posed')
    cli.add_argument('--runtime',type=Path,required=True)
    cli.add_argument('--out',type=Path,default=H/'motion_work/final')
    cli.add_argument('--mode',choices=('postures','rocker','shoulder','combined'),default='combined')
    options=cli.parse_args()
    t=time.monotonic()
    Screen(options.cad,options.runtime).run(options.out,options.mode)
    print('Elapsed',round(time.monotonic()-t,2),'s')
