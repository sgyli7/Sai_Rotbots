"""Finite two-axis wrist-envelope probe on fitted static hand shapes.

Solve the two pitch four-bars against the current 4 ms XML. The fixed forearm,
rotating crank, coupler and keyed hub stay distinct. Roll-up or rolled-back
motions of proximal joints cancel in this local test. New pitch-side pieces
are selected explicitly. The evidence reports each contact candidate. A mesh
intersection alone does not establish a positive volume.
"""
import argparse
from collections import Counter
import multiprocessing as mp
from pathlib import Path
import re
import time

import mujoco as mj
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from gorilla_v101_options_motion import C,H,Overlay,fcl,read,save,sha,stem,relative,same_transform_key

CACHE={}
ASSEMBLY=None
KINEMATICS=None


def rotation(origin,axis,angle):
    r=Rotation.from_rotvec(np.radians(angle)*axis).as_matrix()
    T=np.eye(4)
    T[:3,:3]=r; T[:3,3]=origin-r@origin
    return T


def series(delta):
    vals=lambda a,b:np.unique(np.r_[np.linspace(a,b,int(round((b-a)/delta))+1),0.])
    return vals(-15.,20.),vals(-13.,13.)


def transforms(model,steps,yaw_shift_mm,axis_name):
    plant=C/'runtime_work/integrated/nominal'
    c=read(plant/'contract.json')
    m=mj.MjModel.from_xml_path(str(plant/'robot.xml'))
    d=mj.MjData(m)
    mj.mj_forward(m,d)
    poses=d.xpos.copy()*1000
    tf={}; rotations={}; sensors={}; closures=[]
    pitch_vals,yaw_vals=series(steps)
    passive=[m.joint(tag+'_'+s).qposadr[0]for tag in ('wrist_crank','wrist_rod')for s in ('R','L')]
    def residual(x):
        d.qpos[passive]=x
        mj.mj_forward(m,d)
        return d.efc_pos[d.efc_type==mj.mjtConstraint.mjCNSTR_EQUALITY]*1000.
    for p in pitch_vals:
        for side in ('R','L'):
            d.joint('wrist_pitch_'+side).qpos[0]=np.deg2rad(p)
        sol=least_squares(residual,d.qpos[passive],ftol=1.e-12,gtol=1.e-12,xtol=1.e-12)
        closures.append(float(np.max(np.abs(residual(sol.x)))))
        T={}
        for b in model.body_names:
            k=m.body(b).id
            r=d.xmat[k].reshape(3,3)
            frame=np.eye(4)
            frame[:3,:3]=r
            frame[:3,3]=1000*d.xpos[k]-r@poses[k]
            T[b]=frame
        tf[float(p)]=T
    assert max(closures)<1.e-5
    for side in ('R','L'):
        u=c['joints']['wrist_pitch_'+side]
        v=c['joints']['wrist_yaw_'+side]
        origin=np.asarray(u['anchor_cad_mm'])
        old=np.asarray(v['anchor_cad_mm'])
        forward=np.asarray(v['axis_cad']);transverse=np.asarray(u['axis_cad'])
        distal=-np.cross(transverse,forward)
        anchor=old if yaw_shift_mm is None else origin+distal*yaw_shift_mm
        axis={'yaw':forward,'axial':distal,'mount_y':-forward}[axis_name]
        if axis_name=='mount_y' and yaw_shift_mm==54.5:
            doc=read(model.source/'manifest.json')
            local=doc['metadata']['details'].get('mount_in_arm_frame')
            if not local:local=read(H/'dg4f/fit/manifest.json')['metadata']['details']['mount_in_arm_frame']
            mtx=np.asarray(doc['metadata']['stance']['world_transforms_mm']['arm'])@local[side]
            np.testing.assert_allclose(anchor,(mtx@[0,0,2,1])[:3],atol=1.e-6)
            np.testing.assert_allclose(axis,mtx[:3,1],atol=1.e-6)
        sensors[side]=dict(pitch_mm=origin,yaw_runtime_mm=old,yaw_used_mm=anchor,
                           yaw_runtime_axis=forward,yaw_used_axis=axis)
        rotations[side]={float(a):rotation(anchor,axis,float(a)) for a in yaw_vals}
    return tf,rotations,sensors,max(closures)


def group_pair(members,targets,T,U,cache,collect=True):
    """Exact triangle distance after conservative rotated-bounds pruning."""
    m=ASSEMBLY
    if not len(members) or not len(targets):return None
    ids=members
    c=m.center[ids]@T[:3,:3].T+T[:3,3]
    rh=m.radius[ids]@np.abs(T[:3,:3]).T
    rot=U[:,:3,:3]
    d=np.einsum('ijk,ik->ij',rot,m.center[targets])+U[:,:3,3]
    dh=np.einsum('ijk,ik->ij',np.abs(rot),m.radius[targets])
    box=np.maximum(np.abs(c[:,None]-d)-rh[:,None]-dh,0.)
    bounds=np.einsum('ijk,ijk->ij',box,box)
    best=np.inf
    nearest=None
    hits=[]
    for k in np.argsort(bounds.ravel()):
        i,j=divmod(int(k),len(targets))
        if bounds[i,j]>best**2+1.e-8:break
        a,b=int(ids[i]),int(targets[j])
        trans=relative(T,U[j])
        key=same_transform_key(a,b,trans)
        if key not in cache:
            obj,other=m.obj(a),m.obj(b)
            obj.setTransform(fcl.Transform())
            other.setTransform(fcl.Transform(trans[:,:3],trans[:,3]))
            rr=fcl.DistanceResult()
            value=max(0.,fcl.distance(obj,other,fcl.DistanceRequest(enable_nearest_points=True),rr))
            hit=None
            if value<.0001:
                res=fcl.CollisionResult()
                if fcl.collide(obj,other,fcl.CollisionRequest(num_max_contacts=1,enable_contact=True),res):
                    hit=res.contacts[0].pos if res.contacts else np.zeros(3)
            cache[key]=value,hit,rr.nearest_points if value>0 else None
        value,point,near=cache[key]
        if value<best:
            best=value
            nearest=dict(gap_mm=value,pair=[m.names[a],m.names[b]],points_mm=None if near is None else
                         [T[:3,:3]@pt+T[:3,3]for pt in near])
        if point is not None:
            hits.append(dict(pair=[m.names[a],m.names[b]],point_mm=T[:3,:3]@point+T[:3,3],
                             relative_second_in_first=trans))
    return dict(nearest=nearest,hits=hits)


def one_pitch(args):
    side,p=args
    m=ASSEMBLY
    tf,rot,groups=KINEMATICS
    fixed,carrier,seat,palm=groups[side]
    T=tf[p]
    P=T['wrist_pitch_'+side]
    U=np.array([T[m.bodies[i]]for i in fixed])
    seat_gap=group_pair(seat,fixed,P,U,CACHE)
    checks=[]
    for a,R in rot[side].items():
        result=group_pair(palm,fixed,P@R,U,CACHE)
        checks.append(dict(yaw_deg=a,**result))
    return dict(side=side,pitch_deg=p,seat_to_forearm=seat_gap,hand_to_forearm=checks)


def run(opt):
    global ASSEMBLY,KINEMATICS
    t=time.monotonic()
    ASSEMBLY=m=Overlay(opt.fit)
    tf,rot,sensors,residual=transforms(m,opt.step,opt.yaw_distal_mm,opt.axis)
    grouped={}
    wrist={}
    matcher=re.compile(opt.fixed_pattern)
    for s in ('R','L'):
        def select(groups):
            return [i for i,b in enumerate(m.bodies) if b.endswith('_'+s) and stem(b)in groups]
        fixed=select({'forearm','wrist_crank','wrist_rod','elbow','elbow_rod','upper_arm'})
        native=[i for i in select({'wrist_pitch'})if i not in m.hands]
        own=[i for i in m.hands if m.names[i].endswith('_'+s)]
        seat=[i for i in own if matcher.search(m.names[i])]
        palm=[i for i in own if i not in seat]
        assert len(palm)>0 and len(fixed)>0 and len(native)>0
        carrier=native+seat
        grouped[s]=(fixed,carrier,seat,palm)
        print(s,'forearm',len(fixed),'native',len(native),'seat',len(seat),'palm',len(palm),flush=True)
        station=group_pair(seat,native,np.eye(4),np.repeat(np.eye(4)[None],len(native),0),CACHE)
        checks=[]
        for a,R in rot[s].items():
            result=group_pair(palm,carrier,R,np.repeat(np.eye(4)[None],len(carrier),0),CACHE)
            checks.append(dict(yaw_deg=a,**result))
        wrist[s]=dict(seat=[m.names[i]for i in seat],seat_to_carrier=station,palm_to_carrier=checks)
        hit=[r['yaw_deg']for r in checks if r['hits']]
        print(s,'palm-to-carrier yaw hits',hit,'elapsed',round(time.monotonic()-t,2),flush=True)
    opt.out.mkdir(exist_ok=True,parents=True)
    save(opt.out/(opt.name+'_carrier.json'),dict(pins=m.pins,axis=sensors,local=wrist))
    KINEMATICS=tf,rot,grouped
    tasks=[(s,p)for p in tf for s in ('R','L')]
    with mp.get_context('fork').Pool(opt.workers) as pool:
        rows=list(pool.imap(one_pitch,tasks,chunksize=3))
    summary={}
    for s in ('R','L'):
        checks=[(r['pitch_deg'],a['yaw_deg'],a)for r in rows if r['side']==s for a in r['hand_to_forearm']]
        seats=[r['seat_to_forearm']for r in rows if r['side']==s and r['seat_to_forearm']]
        p,a,r=min(checks,key=lambda x:x[2]['nearest']['gap_mm'])
        count=sum(bool(c['hits'])for _,_,c in checks)
        summary[s]=dict(grid_count=len(checks),palm_forearm_hits=count,worst_palm_forearm=dict(pitch_deg=p,yaw_deg=a,**r['nearest']),
             palm_carrier_hit_angles=[r['yaw_deg']for r in wrist[s]['palm_to_carrier']if r['hits']],
             seat_forearm_hit_count=sum(bool(x['hits'])for x in seats),
             min_seat_forearm_mm=min((x['nearest']['gap_mm']for x in seats),default=None))
        print(s,summary[s],flush=True)
    save(opt.out/(opt.name+'.json'),dict(scope=__doc__,script=sha(Path(__file__)),pins=m.pins,
           contract_sha256=sha(C/'runtime_work/integrated/nominal/contract.json'),axis=sensors,
           closure_max_mm=residual,pitch_deg=list(tf),yaw_deg=list(rot['R']),fixed_pattern=opt.fixed_pattern,
           summary=summary,local=wrist,records=rows))
    print('Elapsed',round(time.monotonic()-t,2),flush=True)


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--fit',type=Path,default=H/'hand5/fit')
    cli.add_argument('--out',type=Path,default=H/'hand5/clearance')
    cli.add_argument('--step',type=float,default=1.)
    cli.add_argument('--yaw-distal-mm',type=float,help='Offset from the pitch centre along wrist extension. If absent use existing runtime anchor.')
    cli.add_argument('--axis',choices=('yaw','axial','mount_y'),default='yaw')
    cli.add_argument('--fixed-pattern',default='^dg_pitch_',help='Regex of new parts fixed to the pitch body')
    cli.add_argument('--workers',type=int,default=4)
    cli.add_argument('--name',default='wrist')
    a=cli.parse_args()
    if a.step<=0 or a.step>2:raise ValueError(a.step)
    run(a)
