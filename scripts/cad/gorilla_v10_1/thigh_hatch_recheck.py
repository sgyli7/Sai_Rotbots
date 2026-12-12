"""Rebind the exact same unvented motion envelope to the corrected pair."""
from pathlib import Path
import sys
import shutil
import argparse
from multiprocessing import get_context
if '--curve' not in sys.argv:sys.argv.append('--curve')
import thigh_hatch_motion as motion
import thigh_hatch_check as service
import thigh_hatch_projection as projection
from thigh_hatch_motion import *
from thigh_hatch_repair import precise
from OCP.BRep import BRep_Tool

OUT=WORK/'final'
CORRECT=H/'parts/hatch_thigh_final'
COMPOSITE=OUT/'assembled'
def read(p):return json.loads(p.read_bytes())
def write(p,x):dump(OUT/p,x)
def identity():
    return dict(correct=hashfile(CORRECT/'index.json'),retained=hashfile(TARGET/'index.json'),
                composite=hashfile(COMPOSITE/'index.json'),mother=hashfile(PLAIN/'index.json'),
                neutral=hashfile(SOURCE/'manifest.json'),posed=hashfile(POSED))
def setup():
    OUT.mkdir(exist_ok=True,parents=True);COMPOSITE.mkdir(exist_ok=True)
    kit=read(TARGET/'index.json')
    corrected=read(CORRECT/'index.json')
    assert corrected['extra']['replaces_kit']==hashfile(TARGET/'index.json')
    kit['modules'].update(corrected['modules'])
    for n,r in kit['modules'].items():
        folder=CORRECT if n in corrected['modules'] else TARGET
        for ext in ['brep','stl']:
            path=folder/(n+'.'+ext)
            assert hashfile(path)==r['h1'][ext+'_sha256']
            shutil.copyfile(path,COMPOSITE/path.name)
    kit['key']='audit_overlay'
    kit['extra']=corrected['extra']
    kit['summary']['kg']=sum(x['mass_kg']for x in kit['modules'].values())
    kit['summary']['delta']=kit['summary']['kg']-kit['summary']['removed_kg']
    dump(COMPOSITE/'index.json',kit)
    shutil.copytree(PLAIN,OUT/'plain',dirs_exist_ok=True)
    print(identity(),flush=True)

def static_test():
    service.DIR=COMPOSITE;service.WORK=OUT
    projection.KEY=str(COMPOSITE);projection.WORK=OUT
    # Round-off in the cross-grid union can leave microscopic loops;
    # accumulate at a finer precision than the original viewport trial.
    def accurate_projection(path):
        pts=trimesh.load(path).triangles[:,:,[0,2]]
        polys=projection.shapely.polygons(pts)
        return projection.shapely.union_all(polys[projection.shapely.area(polys)>1.e-13],grid_size=1.e-7)
    projection.projection=accurate_projection
    projection.run();service.run()

def exchange():
    def transform(side):
        sh=bd.import_brep(CORRECT/('thigh_hatch_'+side+'.brep'))
        obj=apply(sh,matrices['thigh'])
        obj.label='thigh_hatch_'+side
        return obj
    parts=[transform(s) for s in 'RL']
    path=OUT/'curve_lids.step'
    assert bd.export_step(bd.Compound(label='Replacement rear thigh lids only',children=parts),path)
    disk=bd.import_step(path)
    loaded={x.label:x for x in disk.children}
    assert sorted(loaded)==sorted(x.label for x in parts)and len(disk.children)==2
    checks={}
    for part in parts:
        n=part.label
        other=loaded[n]
        assert other.is_valid and len(other.solids())==1
        measures={}
        from v101_kit import props
        for method in (props,precise):
            v,c=method(part);ve,ce=method(other)
            rel=abs(v-ve)/v
            dc=np.linalg.norm(np.subtract(c,ce))
            measures[method.__name__]=dict(native=v,disk=ve,volume_rel=rel,center_mm=dc)
            assert rel<1.e-5 and dc<.03,(n,measures)
        checks[n]=measures
        print(n,measures,flush=True)
    write('step.json',dict(kit=identity(),step_sha256=hashfile(path),checks=checks))

def witness(pair):
    key,case=pair
    _,u,v,q=case['nearest_mesh']
    T=relative(key[-1],key[:-2],q)
    a=apply(bd.import_brep(COMPOSITE/(u+'.brep')),T)
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    b=solid(v)
    initial=BRepExtrema_DistShapeShape(a.wrapped,b.wrapped)
    assert initial.IsDone()
    d=initial.Value()
    overlap=common(a,b)
    review={}
    if initial.InnerSolution():
        # A reported overlap vertex outside either enclosing box cannot be
        # inside both BReps. Require an independent shell distance, empty
        # common solid, strict bounding-box contradiction and the uncut
        # body's full-interval clearance proof, all for the same pose.
        w=np.array(initial.PointOnShape1(1).Coord())
        lo,hi=bound(a)
        contradiction=max((lo-w).max(),(w-hi).max())
        assert contradiction>1. and overlap==0.,(u,v,w,contradiction,overlap)
        shell_a=bd.Compound(children=list(a.shells()))
        shell_b=bd.Compound(children=list(b.shells()))
        distance=gap(shell_a,shell_b)
        assert distance>1.
        review=dict(initial_mm=d,reported_inside=w,box=[lo,hi],outside_box_mm=contradiction,
             method='Inconsistent solid inside report, verified by boundary shells and empty common volume.')
        d=distance
    print(key,u,v,q,d,overlap,flush=True)
    assert overlap<1.e-6
    return (key,dict(distance_mm=d,volume_mm3=overlap,names=[u,v],angles=q,review=review))

def angular():
    boundlog=read(WORK/'motion_bound.json')
    cells=read(WORK/'motion_cells.json')
    assert boundlog['pins']==pins==cells['pins'] and boundlog['clear']
    assert hashfile(WORK/'motion_cells.json')==boundlog['cells_sha256']
    assert hashfile(WORK/'motion_fixed.json')==boundlog['fixed_sha256']
    for n,r in cells['parts'].items():assert hashfile(file(n,'brep'))==r['brep']
    subset={}
    for n,r in read(COMPOSITE/'index.json')['modules'].items():
        if n.startswith('thigh_hatch_')and 'cap' not in n:
            m=bd.import_brep(PLAIN/(n+'.brep'))
            revised=bd.import_brep(COMPOSITE/(n+'.brep'))
            difference=revised.cut(m)
            outside=[]if difference is None else list(difference.solids())
            assert not outside,n
            subset[n]=dict(additional_solids=0,mother_sha256=hashfile(PLAIN/(n+'.brep')),
                    corrected_sha256=hashfile(COMPOSITE/(n+'.brep')),max_edge_tol_mm=max(BRep_Tool.Tolerance_s(e.wrapped)for e in revised.edges()))
        else:assert hashfile(PLAIN/(n+'.brep'))==hashfile(COMPOSITE/(n+'.brep'))
    assert len(subset)==2
    mesh=read(WORK/'motion_mesh.json')
    assert mesh['pins']==pins
    out=dict(kit=identity(),unchanged_envelope=hashfile(WORK/'motion_bound.json'),
        unchanged_samples=hashfile(WORK/'motion_mesh.json'),pending_native_witnesses=True,
        subset=subset,bound_mm=boundlog['minimum_certified_mm'],
        scope='Unperforated parent is unchanged. All moving entries aside from the two through-cut lids are identical. Inherits only the same-side shin, hip and pelvis angular enclosures.')
    write('bound.json',out)
    with get_context('fork').Pool(4)as pool:
        out['witness']=dict(pool.map(witness,mesh['cases'].items()))
    for k,r in out['witness'].items():
        assert r['distance_mm']>=boundlog['cases'][k]['worst_cleared'][0]
    out['pending_native_witnesses']=False
    write('bound.json',out)
if __name__=='__main__':
    tests={'setup':setup,'static':static_test,'exchange':exchange,'angular':angular}
    for cmd in sys.argv[1:]:
        if cmd!='--curve':tests[cmd]()
