"""Finite offset contact witnesses and nearest pump envelope at pitched endpoints."""
from waist_check import *
def verify():
    roll=bd.Axis((0,-30,1520),(1,0,0))
    upper='torso_flank_bulkhead_frame'
    rec={}
    for q in (-13.,0.,22.):
        rec[str(q)]={n:distance(sh(n).rotate(roll,q),sh(upper))for n in (YOKE,COLLAR)}
    contacts={}
    for name in (PITCH,COLLAR,'rotary_waist_yaw_boss','rotary_waist_yaw_spindle'):
        move=-1 if name==PITCH else 1
        contacts[name]=[common(sh(YOKE),sh(name).translate((0,0,move*d)))/d for d in (.02,.01)]
    selected=[n for n in N if n.startswith(('coolant_pump','coolant_suction','coolant_rising','coolant_hot_downcomer','torso_dorsal_coolant_return'))]
    fixed={n:fcl.CollisionObject(mesh(n)) for n in selected}
    origin=np.array([0.,-30.,1520.])
    best={n:(1.e6,)for n in selected}
    for n in NEW:
        b=mesh(n)
        for q in np.arange(-13.,22.01,.5):
            R=Rotation.from_euler('x',q,degrees=True).as_matrix()
            x=fcl.CollisionObject(b,fcl.Transform(R,origin-R@origin))
            for m,shape in fixed.items():
                d=fcl.distance(x,shape,fcl.DistanceRequest(),fcl.DistanceResult())
                best[m]=min(best[m],(d,n,float(q)))
    key=min(best,key=lambda n:best[n][0])
    d,n,q=best[key]
    native=distance(sh(n).rotate(roll,q),sh(key))
    print(rec,contacts,best,key,native,flush=True)
    dump(OUT/'witness.json',dict(kit=hashfile(KIT/'index.json'),static_endpoint_occt_mm=rec,
         finite_penetration_projected_mm2=contacts,source_offsets_mm=[.02,.01],frame=hashfile(F/'manifest.json'),
         pump_mesh_mm=best,nearest_pump_body=key,nearest_pump_native_mm=native,script=hashfile(Path(__file__)),
         interpretation='Hypothetical compression divided by a small displacement indicates nonzero projected contact, not stiffness, fastening or rated capacity. Nominal geometry unchanged.'))
if __name__=='__main__':verify()
