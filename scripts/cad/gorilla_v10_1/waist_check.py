"""Native neutral contacts and rigid waist travel in joint coordinates."""
from waist_fit import *
sys.path.insert(0,str(ROOT/'scripts/models'))
from gorilla_v10_1.frames import body_for
import fcl
from scipy.spatial.transform import Rotation
IX=read(KIT/'index.json')
NEW=IX['modules']
N={k:r for k,r in ROWS.items()if k not in OLD_RODS}
N.update(NEW)
@functools.lru_cache(None)
def sh(n):
    if n not in NEW:return solid(n)
    f=KIT/(n+'.brep');assert hashfile(f)==N[n]['h1']['brep_sha256']
    return one(bd.import_brep(f))
def broad(n,m,slop):
    a,b=np.array(N[n]['bbox_mm']);l,h=np.array(N[m]['bbox_mm'])
    return np.max(np.maximum(l-b,a-h))<slop
def static():
    items=[]
    for n in NEW:
        for m in N:
            if m in NEW and n>=m or not broad(n,m,.05):continue
            u,v=sh(n),sh(m);a=common(u,v);gap=distance(u,v)
            rec=dict(a=n,b=m,common_mm3=a,distance_mm=gap)
            print(n,m,round(a,5),round(gap,5),flush=True)
            items.append(rec)
    chain=[(YOKE,PITCH),(YOKE,COLLAR),(YOKE,'rotary_waist_yaw_boss'),(YOKE,'rotary_waist_yaw_spindle')]
    chain.extend((n,m)for n in NEW if 'keeper' in n for m in (YOKE,COLLAR))
    seats=[dict(a=n,b=m,gap_mm=distance(sh(n),sh(m)))for n,m in chain]
    bad=[i for i in items if abs(i['common_mm3'])>.0001]
    dump(OUT/'static.json',dict(kit=hashfile(KIT/'index.json'),pairs=items,chain=seats,bad=bad,
        prior_barrel_gap_mm=distance(solid(YOKE),solid(PITCH)),valid=not bad and all(g['gap_mm']<1.e-5 for g in seats)))
    print('bad',bad,'max gap',max(g['gap_mm']for g in seats))
def mesh(n):
    p=KIT/(n+'.stl') if n in NEW else NATIVE[n].with_suffix('.stl') if n in NATIVE else S/N[n]['mesh_stl']
    return trimesh.collision.mesh_to_BVH(trimesh.load(p,process=False))
def sweep(step=.5):
    frames={'pelvis':('z',[0,-30,1455],-24,24),'torso':('x',[0,-30,1520],-13,22)}
    out={}
    for frame,(ax,origin,mn,mx)in frames.items():
        tgt=[m for m in N if (N[m]['link'] in ('pelvis','torso')or m==YAW)and body_for(N[m])==frame and broad(YOKE,m,152)]
        fixed={m:fcl.CollisionObject(mesh(m)) for m in tgt}
        bounds=np.array([N[m]['bbox_mm']for m in tgt])
        estimates={};gg=[];conf=[]
        grid=np.arange(mn,mx+step*.5,step)
        for n in NEW:
            mover=mesh(n)
            a,b=np.array(N[n]['bbox_mm']);p=(a+b)*.5;u=(b-a)*.5
            best=(500.,0.,'')
            for q in grid:
                # The yaw body moves +yaw relative to pelvis. The torso
                # moves -pitch around X, so invert to test the yaw body.
                R=Rotation.from_euler(ax,q,degrees=True).as_matrix()
                t=np.array(origin)-R@origin
                tf=fcl.Transform(R,t)
                x=fcl.CollisionObject(mover,tf)
                centre=R@p+t;half=abs(R)@u
                dist=np.linalg.norm(np.maximum(0,np.maximum(centre-half-bounds[:,1],bounds[:,0]-centre-half)),axis=1)
                for j in np.flatnonzero(dist<min(60.,best[0]+.01)):
                    m=tgt[j]
                    d=fcl.distance(x,fixed[m],fcl.DistanceRequest(),fcl.DistanceResult())
                    if d<.0001:conf.append([n,m,float(q),float(d)])
                    best=min(best,(float(d),float(q),m))
                gg.append((n,float(q)))
            estimates[n]=best;print(frame,n,best,flush=True)
        out[frame]=dict(range_deg=[mn,mx,step],sets=len(gg),targets=len(tgt),closest=estimates,suspect=conf)
        print('suspect',conf[:8],flush=True)
    dump(OUT/'sweep.json',dict(kit=hashfile(KIT/'index.json'),field=hashfile(F/'manifest.json'),scope='Mesh distances on a sampled grid for the six new waist-yaw pieces, pelvis fixed and torso counter-rotated in separate frames. Not all-body contact clearance or structural load qualification.',checks=out))
if __name__=='__main__':
    if 'sweep' in sys.argv:sweep()
    else:static()
