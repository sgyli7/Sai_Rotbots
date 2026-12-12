"""Small-angle cover sweep using pairwise Euclidean FCL triangle distances.
Only revolute rigid groups covered by half-step bounds. Elbow and wrist
screens are independent in the proximal frame of each subchain.
"""
from forearm_hatch_motion import *
import hashlib
DG=H/'dg4f/gripper'
CT=H/'revision_c/runtime_work/integrated/nominal/contract.json'
dgrows={r['name']:r for r in json.loads((DG/'manifest.json').read_text())['parts']if r['name'].startswith('dg_')}
retired=set(json.loads((H/'dg4f/mass/retired_cad.json').read_text()))
inputs={}

@lru_cache(None)
def geom(n):
    p=DG/dgrows[n]['mesh_stl'] if n in dgrows else (DIR/(n+'.stl')if n in NEW else SRC/old[n]['mesh_stl'])
    inputs[n]=hashfile(p)
    mesh=trimesh.load(p,process=False)
    if n not in dgrows:mesh.apply_transform(T)
    return mesh

@lru_cache(None)
def bvh(n):
    return trimesh.collision.mesh_to_BVH(geom(n))

def obj(n,tf=None):
    if tf is None:return fcl.CollisionObject(bvh(n))
    return fcl.CollisionObject(bvh(n),fcl.Transform(tf[:3,:3],tf[:3,3]))

def joint_matrix(joint,angles):
    a=J[joint]
    R=Rotation.from_rotvec(np.array(a['axis_cad'])[None,:]*(np.radians(angles)-a['ref'])[:,None]).as_matrix()
    T=np.tile(np.eye(4),(len(angles),1,1))
    T[:,:3,:3]=R
    T[:,:3,3]=np.array(a['anchor_cad_mm'])-R@np.asarray(a['anchor_cad_mm'])
    return T

def nearest(names,fixed,transforms,at):
    # Enumerate all AABB lower bounds before narrow phase. No near-pair
    # assumptions: short-circuit only when no remaining pair can beat best.
    lo,hi=np.transpose(np.array([geom(n).bounds for n in fixed]),(1,0,2))
    t=transforms
    best=float('inf');narrow=0;witness=None
    for name in names:
        a,b=geom(name).bounds
        c=t[:,:3,:3]@((a+b)*.5)+t[:,:3,3]
        w=np.abs(t[:,:3,:3])@((b-a)*.5)
        bound=np.linalg.norm(np.maximum(0,np.maximum((c-w)[:,None]-hi,lo-(c+w)[:,None])),axis=2)
        ix,jx=np.where(bound<best)
        for k in np.argsort(bound[ix,jx]):
            i,j=ix[k],jx[k]
            if bound[i,j]>best:break
            gap=fcl.distance(obj(name,t[i]),obj(fixed[j]),fcl.DistanceRequest(),fcl.DistanceResult())
            narrow+=1
            if gap<best:
                best=gap;witness=[name,fixed[j],at[i].tolist()]
    return dict(observed_mm=best,witness=witness,evaluated=narrow)

def sweep(members,fixed,joints,limits,step=1.):
    axes=[np.linspace(x,y,round((y-x)/step)+1)for x,y in limits]
    q=np.asarray(list(product(*axes)))
    mats=np.tile(np.eye(4),(len(q),1,1))
    for j,k in enumerate(joints):mats=mats@joint_matrix(k,q[:,j])
    r=nearest(members,fixed,mats,q)
    last=np.array(J[joints[-1]]['anchor_cad_mm'])
    radius=max(float(np.max(np.linalg.norm(geom(n).vertices-last,axis=1)))for n in members)
    erosion=0.;radii={}
    # A distal point stays within its own reference radius, plus any
    # intervening anchor distances, under all rotations about those axes.
    for joint in reversed(joints):
        point=np.array(J[joint]['anchor_cad_mm'])
        radius+=float(np.linalg.norm(point-last))
        radii[joint]=radius
        last=point
        erosion+=2*radius*math.sin(math.radians(step)/4)
    r.update(joints=joints,ranges_deg=limits,samples=len(q),moving=len(members),fixed=len(fixed),step_deg=step,
             radii_mm=radii,discretization_mm=erosion,continuous_surface_gap_lower_bound_mm=r['observed_mm']-erosion)
    print(r,flush=True)
    return r

def run():
    report={}
    for s in ['R','L']:
        names=[n for n in NEW if n.endswith('_'+s)]
        def pieces(group):
            return [n for n,p in old.items()if n.endswith('_'+s) and n not in retired and body_for(p)==group+'_'+s]
        dg=[n for n in dgrows if n.endswith('_'+s)]
        assert dg
        j=lambda name:name+'_'+s
        report[j('upper')]=sweep(names,pieces('upper_arm'),[j('elbow_pitch'),j('forearm_roll')],[[-15,15],[-22,22]])
        report[j('elbow')]=sweep(names,pieces('elbow'),[j('forearm_roll')],[[-22,22]],.25)
        report[j('wrist')]=sweep(pieces('wrist_pitch'),names,[j('wrist_pitch')],[[-15,20]],.25)
        report[j('dg')]=sweep(dg,names,[j('wrist_pitch'),j('wrist_yaw')],[[-15,20],[-13,13]])
        report[j('flange')]=sweep(pieces('hand'),names,[j('wrist_pitch'),j('wrist_yaw')],[[-15,20],[-13,13]])
    dump(OUT/'fine.json',dict(kit=hashfile(DIR/'index.json'),contract=hashfile(CT),dg=hashfile(DG/'manifest.json'),
        source_c=hashfile(SRC/'manifest.json'),evidence=report,mesh_sha256=inputs,
        scope='Rigid-group mesh surface separation. A step is one degree or less. Bound sums 2R sin(step/4) over serial axes. DG fingers held in supplied pose. Common upstream motions cancel exactly. No loaded tolerances, flex, dynamic cable, crank mesh or hand articulation qualification. Opposite upper cover excluded here.'))
if __name__=='__main__':run()
