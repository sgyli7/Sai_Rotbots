"""Measure remote land contacts separately. No rated joint or connection claims."""
from shoulder_fit_check import *
def run(tag):
    rows,edited,bounds,paths,tf=setup(tag)
    checks=[]
    for side,sign in [('_R',1.),('_L',-1.)]:
        def land(stem,target,a,b):
            n=stem+side
            name=target+side if target!='torso_flank_bulkhead_frame'else target
            obj=bd.import_brep(paths[n]);mate=bd.import_brep(paths[name])
            region=box(a,b)
            if sign<0:region=mirror_x(region)
            cut=obj.intersect(region)
            distances=[p.distance_to_with_closest_points(mate)for p in cut if p.volume>1.]
            d,pt,other=min(distances,key=lambda row:row[0])
            rec=dict(pair=[n,name],gap_mm=d,point_mm=list(pt))
            print(rec,flush=True)
            checks.append(rec)
        land('torso_shoulder_truss_brace','torso_flank_bulkhead_frame',(175,-126,1730),(220,-98,1758))
        land('torso_shoulder_truss_brace','torso_flank_bulkhead_frame',(306,-200,1920),(332,-180,1944))
        for y in (-198,-31):
            land('shoulder_yaw_lock_ring','shoulder_roll_arch',(479,y-16,1881),(514,y+12,1915))
    delta=sum(r['mass_kg']-rows[n]['mass_kg']for n,r in edited.items())
    print('field delta',delta,flush=True)
    dump(OUT/tag/'terminals.json',dict(records=checks,field_delta_kg=delta,kit=hashfile(OUT/tag/'index.json')))
if __name__=='__main__':run(sys.argv[1])
