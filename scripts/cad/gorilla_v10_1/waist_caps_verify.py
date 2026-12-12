"""Verify torso cover seats and sweep around the real torso pitch axis."""
from waist_caps import *
from waist_check import NEW,N,sh,mesh,broad,fcl,Rotation
def inspect():
    caps=read(CAPKIT/'index.json')['modules']
    N.update(caps)
    frame=sh(WALL)
    # Display-only section through the two real cheeks. No geometry added to
    # the assembly. It references the same field/coolant BREP as the checks.
    section=frame.intersect(box(-84.05,84.05,-67.,7.,1509.,1569.))
    section=bd.Compound(children=section.solids())
    p=OUT/'cheek_section.stl'
    bd.export_stl(section,p,tolerance=.03,angular_tolerance=.08)
    assert trimesh.load_mesh(p).is_volume
    active={n:mesh(n)for n,r in N.items() if r['link']=='waist_intermediate'and n!=YAW}
    inspections={}
    for n,r in caps.items():
        g=one(bd.import_brep(CAPKIT/(n+'.brep')))
        sign=1 if n.endswith('_R')else -1
        static=[]
        for m in N:
            if m==n or not broad(n,m,.05):continue
            val=common(g,sh(m));gap=distance(g,sh(m))
            static.append(dict(other=m,common_mm3=val,gap_mm=gap))
            assert abs(val)<.0001
        baseline=distance(solid(n),frame)
        arm=trimesh.collision.mesh_to_BVH(trimesh.load(CAPKIT/(n+'.stl')))
        fixed=fcl.CollisionObject(arm)
        support=distance(g,frame)
        lands=[]
        for vec in [(-sign*.01,0,0),(0,0,.01)]:
            v=common(g.translate(vec),frame)
            lands.append(v/.01)
            assert v>0
        origin=np.array([0.,-30.,1520.])
        best=(1000.,)
        for q in np.arange(-13,22.01,.5):
            R=Rotation.from_euler('x',q,degrees=True).as_matrix()
            t=origin-R@origin
            for m,shape in active.items():
                ob=fcl.CollisionObject(shape,fcl.Transform(R,t))
                d=fcl.distance(ob,fixed,fcl.DistanceRequest(),fcl.DistanceResult())
                best=min(best,(d,m,float(q)))
        d,m,q=best
        exact=distance(g,sh(m).rotate(bd.Axis((0,-30,1520),(1,0,0)),q))
        assert support<1e-5 and baseline>1. and d>0.01 and exact>0.01
        inspections[n]=dict(old_gap=baseline,actual_gap=support,static=static,projection_mm2=lands,
                            nearest_sweep=best,nearest_native_mm=exact)
        print(n,inspections[n],flush=True)
    dump(OUT/'caps_validated.json',dict(kit=hashfile(CAPKIT/'index.json'),yoke=hashfile(KIT/'index.json'),
        field=hashfile(F/'manifest.json'),script=hashfile(Path(__file__)),section_sha256=hashfile(p),checks=inspections,
        sweep_deg=[-13,22,.5],body='torso',scope='Projection by 0.01 mm virtual offset. Same-yaw parent, pitch only relative motion. Load held by through-shaft and cheek, not cosmetic caps.',
        retained_lock_or_bond_qualified=False))
if __name__=='__main__':inspect()
