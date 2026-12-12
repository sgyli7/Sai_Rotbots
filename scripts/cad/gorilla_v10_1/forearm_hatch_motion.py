"""Finite samples of joint and extraction clearance against the C neutral mesh."""
from forearm_hatch_check import *
from gorilla_v10_mechanics import Rod,rot
import fcl
from functools import lru_cache

T=np.asarray(json.loads((H/'revision_c/posed/manifest.json').read_text())['metadata']['stance']['world_transforms_mm']['arm'])
J=json.loads((H/'revision_c/runtime_work/integrated/nominal/contract.json').read_text())['joints']
rows={n:p for n,p in allparts.items()if p['bbox_mm'][1][0]>420 and p['bbox_mm'][0][2]<1750 and p['bbox_mm'][1][2]>1040}
B={k:np.asarray(p['bbox_mm']) for k,p in rows.items()}
@lru_cache(None)
def mesh(n):
    p=DIR/(n+'.stl')if n in NEW else SRC/rows[n]['mesh_stl']
    return trimesh.collision.mesh_to_BVH(trimesh.load(p,process=False))

def rotjoint(name,angle):
    row=J[name+'_R'];p=np.asarray(row['anchor_cad_mm'])
    Q=np.eye(4);Q[:3,:3]=Rotation.from_rotvec(np.radians(angle)*np.array(row['axis_cad'])).as_matrix()
    Q[:3,3]=p-Q[:3,:3]@p
    return np.linalg.inv(T)@Q@T

def bbox(name,mat):
    m=B[name].mean(0);w=.5*np.diff(B[name],axis=0)[0]
    c=mat[:3,:3]@m+mat[:3,3];d=abs(mat[:3,:3])@w
    return c-d,c+d

def screen(active,other,cases):
    closest=(25.,);bad=[];count=0;tested=0
    stat={};lo=np.array([B[n][0]for n in other]);hi=np.array([B[n][1]for n in other])
    for q,tf in cases:
        count+=1
        for n in active:
            a,b=bbox(n,tf)
            delta=np.maximum(0,np.maximum(a-hi,lo-b))
            eligible=np.flatnonzero(np.linalg.norm(delta,axis=1)<=max(0.,closest[0]))
            if not len(eligible):continue
            mob=fcl.CollisionObject(mesh(n),fcl.Transform(tf[:3,:3],tf[:3,3]))
            for i in eligible:
                u=other[i]
                if u not in stat:stat[u]=fcl.CollisionObject(mesh(u))
                gap=fcl.distance(mob,stat[u],fcl.DistanceRequest(),fcl.DistanceResult())
                tested+=1
                if gap<closest[0]:closest=gap,n,u,q
                if gap<.001 and fcl.collide(mob,stat[u],fcl.CollisionRequest(),fcl.CollisionResult()):bad.append((n,u,q))
    print(count,closest,len(bad),bad[:1],flush=True)
    return dict(count=count,compared=len(other),narrow=tested,closest=closest,hits=bad)

def move(y):
    A=np.eye(4);A[1,3]=-y;return A


def wrist_checks():
    # Crank closure from arm_motion.py, expressed in the neutral forearm.
    F=trimesh.collision.CollisionManager()
    for n in NEW:
        if n.endswith('_R'):F.add_object(n,trimesh.load(DIR/(n+'.stl')))
    def frame(pt,t):
        m=np.eye(4);m[1:3,1:3]=rot(t);m[1:3,3]=pt-rot(t)@pt
        return m
    wrist=np.array([-15.,1175.]);motor=np.array([-118.7171764418,1450.895880703])
    p0=motor+[44,-18];q0=np.array([9.,1213.25])
    r,l=np.linalg.norm(p0-motor),np.linalg.norm(q0-p0)
    fixed=F

    members=['forearm_wrist_pitch_pushrod','forearm_wrist_pitch_amber_crank',
             'forearm_tendon_pin_wp_top','forearm_tendon_pin_wp_bot',
             'wrist_pitch_output_rocker','hand_dorsal_structural_guard',
             'forearm_wrist_grasp_pushrod','forearm_wrist_grasp_crank']
    models={n:trimesh.load(SRC/'meshes'/(n+'_R.stl'))for n in members}
    checks=[]
    for angle in np.linspace(-15,20,71):
        a=math.radians(angle)
        Q=frame(wrist,a)
        q=(Q@[0,*q0,1])[1:3]
        u=q-motor;d=np.linalg.norm(u);u/=d
        x=(r*r+d*d-l*l)/(2*d)
        p=motor+u*x+np.array([-u[1],u[0]])*math.sqrt(r*r-x*x)
        phi=lambda v:math.atan2(v[1],v[0])
        M=frame(motor,phi(p-motor)-phi(p0-motor))
        link=frame(q0,phi(p-q)-phi(p0-q0))
        link[1:3,3]+=q-q0
        err=np.linalg.norm((link@[0,*p0,1])[1:3]-p)
        pose=[link,M,M,Q,Q,Q,np.eye(4),np.eye(4)]
        checks.append(dict(angle_deg=angle,closure_mm=err,
                     gaps={k:fixed.min_distance_single(models[k],T)for k,T in zip(members,pose)}))

    return dict(count=len(checks),peak_closure_mm=max(row['closure_mm']for row in checks),
      gap_mm={k:min(c['gaps'][k] for c in checks)for k in members})

def verify_threads(hits):
    from OCP.gp import gp_Trsf
    from OCP.TopLoc import TopLoc_Location
    evidence=[]
    for a,b,(dy,) in hits:
        assert b==a.replace('_cap_','_foot_'),(a,b)
        tr=gp_Trsf();tr.SetValues(*move(dy)[:3,:].ravel().tolist())
        ck.SHAPES=[solid(a).wrapped.Moved(TopLoc_Location(tr)),solid(b).wrapped]
        r=ck.common((0,1))
        assert not r.get('error') and 'negative_fragments_mm3'not in r and r.get('common_mm3',0)<1.e-4
        evidence.append((a,b,dy,r.get('common_mm3',0)))
    return evidence

def main():
    active=[n for n in NEW if n.endswith('_R')]
    others=[n for n in rows if n not in NEW]
    pivot=[n for n in others if body_for(rows[n])=='elbow_R']
    upper=[n for n in others if body_for(rows[n]) in ('upper_arm_R','shoulder_roll_R','elbow_rod_R','elbow_crank_R')]
    side=[n for n in others if rows[n]['subassembly']!='arm_R']
    data={'kit':hashfile(DIR/'index.json'),'source':hashfile(SRC/'manifest.json')}
    sampled=product(range(-15,16,2),range(-22,23,2))
    data['upper']=screen(active,upper,(([a,b],rotjoint('elbow_pitch',a)@rotjoint('forearm_roll',b)) for a,b in sampled))
    data['elbow']=screen(active,pivot,(([a],rotjoint('forearm_roll',a)) for a in range(-22,23)))
    data['leg']=screen(active,side,(([a,b],rotjoint('elbow_pitch',a)@rotjoint('forearm_roll',b)) for a,b in product(range(-15,16,2),range(-22,23,2))))
    bridge=['forearm_service_bridge_R']
    anchors=[n for n in active if '_foot_'in n]
    caps=[n for n in active if '_cap_'in n]
    data['extraction']=screen(bridge,others+anchors,(([a],move(a))for a in [.25,.5,1.]+list(range(2,201,2))))
    data['tool_exit']=screen(caps,others+anchors+bridge,(([a],move(a))for a in [.25,.5,1.]+list(range(2,181,2))))
    data['nominal_thread_contact_checks']=verify_threads(data['tool_exit']['hits'])
    data['wrist']=wrist_checks()
    data['scope']='Neutral C right side. FCL surface samples only. Other arm joints at rest. 25 mm means all pairs clear to this cutoff. Released clips follow -Y. No tolerance, moving wire, adhesion, impact or full range verdict.'
    dump(OUT/'motion.json',data)

if __name__=='__main__':main()
