"""Write the native service assembly, preserving every field occurrence.

Run in the repository with .venv/bin/python -B scripts/cad/gorilla_v10_1/field_mechanical.py.
This geometry exchange deliberately omits the vendor display meshes. It
does not compute a mass rollup, validate motion or release manufacture.
"""
from pathlib import Path
from collections import Counter
import json
import sys
import argparse
import time
import multiprocessing as mp
import gc
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
import numpy as np
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepBndLib import BRepBndLib
from OCP.Bnd import Bnd_Box
from OCP.BRepTools import BRepTools

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'scripts/diagnostics'))
from hand_trial import H,arms,hashfile,dump,frame_tag
from v101_kit import bd,one,props,mirror_x
from palm_export import moved
POSE=H/'field/posed'
NEUTRAL=H/'revision_c/neutral'
OUTPUT=H/'field/mechanical'
STEP=OUTPUT/'gorilla_native.step'
REL=1.e-5
CENTER=.03
_READ=[]
def read(path):return json.loads(path.read_bytes())
def rel(path):return str(path.relative_to(ROOT))


def sources():
    path=POSE/'manifest.json'
    manifest=read(path)
    meta=manifest['metadata']
    details=meta['details']
    transforms={k:np.array(v) for k,v in meta['stance']['world_transforms_mm'].items()}
    assert hashfile(H/'revision_c/posed/manifest.json')==meta['source_sha256']
    crows={p['name']:p for p in read(NEUTRAL/'manifest.json')['parts']}
    keys={k:v['sha256']for k,v in details.items()if isinstance(v,dict)and 'sha256'in v}
    kits={}
    for k,sha in keys.items():
        p=H/'parts'/k/'index.json'
        assert hashfile(p)==sha,k
        kits[k]=read(p)['modules']
    rows={r['name']:r for r in manifest['parts']}
    declared_count=manifest['summary']['part_count']
    mesh_names={n for n in rows if n.startswith('dg_link_')}
    assert len(rows)==len(manifest['parts'])==declared_count
    assert len(mesh_names)==54
    target_names=set(rows)-mesh_names
    assert len(target_names)==declared_count-54
    for side in 'RL':
        np.testing.assert_allclose(details['mount_in_arm_frame'][side],arms(side),atol=1.e-9,rtol=0.)
    native={};omitted={}
    for n,r in rows.items():
        mesh=POSE/r['mesh_stl']
        ref=dict(mesh=rel(mesh),mesh_sha256=hashfile(mesh),link=r['link'],subassembly=r['subassembly'])
        if n.startswith('dg_link_'):
            omitted[n]=dict(**ref,kind='vendor-derived display mesh only')
            continue
        mirror=False
        if n.startswith('dg_'):
            name=n[3:-2]; side=n[-1]
            assert name in details['wrist_trial']['components'] and side in 'LR'
            src=POSE/'native'/(name+'.brep')
            matrix=transforms['arm']@arms(side)
            mirror=side=='L'
            owner='wrist_trial';tag='arm'
            v=details['wrist_trial']['components'][name]
            center=np.array(v['com_mm'])
            if mirror:center[0]*=-1.
            center=(matrix@np.r_[center,1])[:3]
            volume=v['volume_mm3']
        else:
            tag=frame_tag(r)
            if 'frame_tag'in r:assert tag==r['frame_tag'],n
            matrix=transforms[tag]
            owner=r.get('h1',{}).get('kit')
            if owner in kits:
                original=kits[owner][n]
                assert original['h1']['brep_sha256']==r['h1']['brep_sha256']
                src=H/'parts'/owner/(n+'.brep')
            else:
                owner='revision_c'
                assert n in crows,n
                src=NEUTRAL/'native'/(n+'.brep')
            center=r['com_mm'];volume=r['volume_mm3']
        sha=hashfile(src)
        if 'brep_sha256'in r.get('h1',{}):assert sha==r['h1']['brep_sha256'],n
        assert np.isfinite(matrix).all() and np.allclose(matrix[:3,:3].T@matrix[:3,:3],np.eye(3),atol=1.e-9)
        assert abs(np.linalg.det(matrix[:3,:3])-1)<1.e-8
        native[n]=dict(**ref,owner=owner,frame=tag,transform_mm=matrix,mirrored_before_placement=mirror,
            source=rel(src),brep_sha256=sha,rgba=r['rgba'],declared_volume_mm3=volume,declared_center_mm=center,
            display_bounds_mm=r['bbox_mm'])
    assert set(native)==target_names and set(omitted)==mesh_names
    assert native['torso_dorsal_service_hatch']['owner']=='touch_fix'
    return dict(manifest=hashfile(path),neutral=hashfile(NEUTRAL/'manifest.json'),kits=keys,
        owner_counts=Counter(r['owner']for r in native.values()),native=native,omitted=omitted,
        scope='Native BReps in mm. Hand adapter placements apply mirror before the arm and hand rigid transform. No density or C mass rollup. Display-only vendor shapes are excluded.')


def build(mapping):
    shapes=[]
    for n,row in mapping['native'].items():
        obj=bd.import_brep(ROOT/row['source'])
        if row['mirrored_before_placement']:obj=mirror_x(obj)
        item=moved(obj,np.asarray(row['transform_mm']))
        item.label=n
        item.color=bd.Color(*row['rgba'])
        shapes.append(item)
    return shapes


def measure(i):
    s=_READ[i]
    v,c=props(s)
    b=Bnd_Box()
    BRepBndLib.AddOptimal_s(s.wrapped,b,False,False)
    return s.label,dict(volume_mm3=v,centroid_mm=c,valid=BRepCheck_Analyzer(s.wrapped).IsValid(),
        solid_count=len(s.solids()),bounds=np.array(b.Get()).reshape((2,3)),rgba=list(s.color)if s.color else None)


def inspect(parts,workers):
    _READ[:]=parts
    try:
        if workers==1:return dict(map(measure,range(len(parts))))
        with mp.get_context('fork').Pool(workers)as pool:
            return dict(pool.imap(measure,range(len(parts)),chunksize=2))
    finally:_READ.clear()


def delta(a,b):
    return abs(a['volume_mm3']/b['volume_mm3']-1.),float(np.linalg.norm(np.subtract(a['centroid_mm'],b['centroid_mm'])))


FORKS={'thigh_femoral_fork_L','thigh_femoral_fork_R'}


def knot_integrals(index):
    """Use actual spline spans, without editing, sewing or healing any face."""
    part=_READ[index]
    levels=[]
    for eps in (1.e-7,1.e-8):
        g=GProp_GProps()
        err=BRepGProp.VolumePropertiesGK_s(part.wrapped,g,eps,True,True,True)
        levels.append(dict(requested_eps=eps,estimated_relative_error=err,volume_mm3=g.Mass(),
            centroid_mm=list(g.CentreOfMass().Coord())))
    relvol,dc=delta(levels[0],levels[1])
    return dict(levels=levels,volume_rel=relvol,center_mm=dc,
        converged=bool(relvol<REL and dc<CENTER and
                    all(0<=m['estimated_relative_error']<REL and m['volume_mm3']>0 and
                        np.isfinite(m['centroid_mm']).all() for m in levels)))


def fork_properties(mapping,assembly,workers):
    # This pair has curved returns and trim loops spanning multiple knot intervals.
    # Integrate both the original and the exchanged shape identically, then require
    # convergence at both precisions and the same error limits at each precision.
    candidates=sorted(FORKS)
    src=build(dict(native={n:mapping['native'][n]for n in candidates}))
    dst={p.label:p for p in assembly.children if p.label in FORKS}
    _READ[:]=src+[dst[n]for n in candidates]
    try:
        if workers==1:rec=list(map(knot_integrals,range(4)))
        else:
            with mp.get_context('fork').Pool(min(workers,4)) as pool:
                rec=pool.map(knot_integrals,range(4))
    finally:_READ.clear()
    result={}
    for i,n in enumerate(candidates):
        a,b=rec[i],rec[i+2]
        offsets=[delta(v,w)for v,w in zip(a['levels'],b['levels'],strict=True)]
        result[n]=dict(source=a,readback=b,comparisons=offsets,
            passed=bool(a['converged'] and b['converged'] and all(v<REL and c<CENTER for v,c in offsets)))
    return result


def refine(report,mapping,assembly):
    initial={n:info for n,info in report['issues'].items()}
    report['raw_issues']=initial
    report['raw_max_volume_rel']=report['max_volume_rel']
    report['raw_max_center_mm']=report['max_center_mm']
    report['integration']='OCCT adaptive 1e-8 on native BReps and STEP. Two identified femoral splines use Gauss-Kronrod on all knot intervals, with centre of mass, at 1e-7 and 1e-8. Both settings must pass unchanged 1e-5 volume and 0.03 mm centre limits, including convergence. Earlier whole-span results retained.'
    report['reporting']='Declared volumes are used only for diagnostics, since some legacy optical entries are rounded to 0.01 mm3. This exchange compares actual native solid integrals. No simulation or density values inferred.'
    for n,details in report['knot_integrals'].items():
        val=report['parts'][n]
        val['whole_span']={k:val[k]for k in ('volume_mm3','centroid_mm','volume_rel','center_error_mm')}
        val.update({k:details['readback']['levels'][-1][k]for k in ['volume_mm3','centroid_mm']})
        val['volume_rel'],val['center_error_mm']=details['comparisons'][-1]
        ok=details['passed']
        old=initial.get(n)
        if old is not None:
            ok=ok and old['valid']and old['color'] and old['bbox_mm']<=.4
        if ok:report['issues'].pop(n,None)
        else:report['issues'][n]=dict(reason='Knot-integrated comparison or shape validation failed',initial=old)
    report['geometry_pass']=not report['issues']
    report['max_volume_rel']=max(v['volume_rel']for v in report['parts'].values())
    report['max_center_mm']=max(v['center_error_mm']for v in report['parts'].values())


def run(workers,reuse=False):
    start=time.monotonic()
    def say(*fields):print('%.1fs'%(time.monotonic()-start),*fields,flush=True)
    OUTPUT.mkdir(exist_ok=True,parents=True)
    if STEP.exists():raise FileExistsError('Refusing to overwrite verified exchange, choose fresh --out')
    mapping=sources()
    map_path=OUTPUT/'placement.json'
    stage=OUTPUT/'readback_candidate.step'
    raw_path=OUTPUT/'verification_failed.json' if reuse else OUTPUT/'raw_readback.json'
    if reuse:
        raw=read(raw_path)
        assert raw['manifest_sha256']==mapping['manifest']
        assert raw['placement_sha256']==hashfile(map_path)
        assert raw['step_sha256']==hashfile(stage)
        assert raw['native_properties_sha256']==hashfile(OUTPUT/'source_properties.json')
        assert json.loads(json.dumps(mapping,default=lambda v:v.tolist()))==read(map_path)
        reference=read(OUTPUT/'source_properties.json')
        say('rechecking exact STEP',raw['step_sha256'])
    else:
        if stage.exists() or raw_path.exists():raise FileExistsError('Choose a fresh --out')
        dump(map_path,mapping)
        say('mapped',mapping['owner_counts'])
        parts=build(mapping)
        say('loaded',len(parts))
        reference=inspect(parts,workers)
        dump(OUTPUT/'source_properties.json',reference)
        say('source properties',len(reference))
        ok=bd.export_step(bd.Compound(label='Gorilla native mechanical assembly',children=parts),stage)
        assert ok
        del parts;gc.collect()
        say('exported',stage.stat().st_size)
    assembly=bd.import_step(stage)
    labels=Counter(s.label for s in assembly.children)
    assert labels==Counter(reference.keys())
    say('reimported',len(labels))
    integrated=fork_properties(mapping,assembly,workers)
    say("knot checks",[(k,v["comparisons"])for k,v in integrated.items()])
    disk=inspect(assembly.children,workers)
    say('readback properties',len(disk))
    issues={};declared_differences={};resampled={}
    records={}
    for i,(n,r)in enumerate(mapping['native'].items()):
        actual=disk[n];expected=reference[n]
        relvol,dc=delta(actual,expected)
        stated=dict(volume_mm3=r['declared_volume_mm3'],centroid_mm=r['declared_center_mm'])
        dvol,dcom=delta(expected,stated)
        if dvol>=REL or dcom>=CENTER:declared_differences[n]=[dvol,dcom]
        db=float(np.max(np.abs(actual['bounds']-np.asarray(r['display_bounds_mm']))))
        if db>.4:
            s=next(a for a in assembly.children if a.label==n)
            BRepTools.Clean_s(s.wrapped)
            pts,_=s.tessellate(.008,.04)
            xyz=np.array([list(u)for u in pts])
            sampled=float(np.max(np.abs(np.array([xyz.min(0),xyz.max(0)])-r['display_bounds_mm'])))
            resampled[n]=dict(conservative_bounds_error_mm=db,resampled_error_mm=sampled)
            db=sampled
        accurate=all(x['valid']and x['solid_count']==1 and x['volume_mm3']>0 for x in [expected,actual])
        consistent=actual['rgba'] is not None and np.allclose(actual['rgba'],r['rgba'],atol=1.e-5,rtol=0)
        if not (accurate and consistent and relvol<REL and dc<CENTER and db<=.4):
            issues[n]=dict(valid=accurate,color=bool(consistent),volume_rel=relvol,center_mm=dc,bbox_mm=db)
        records[n]=dict(**actual,volume_rel=relvol,center_error_mm=dc,mesh_bounds_error_mm=db,
            source_declared_volume_rel=dvol,source_declared_center_error_mm=dcom)
    assert hashfile(POSE/'manifest.json')==mapping['manifest']
    report=dict(step_sha256=hashfile(stage),manifest_sha256=mapping['manifest'],
        placement_sha256=hashfile(map_path),native_properties_sha256=hashfile(OUTPUT/'source_properties.json'),
        script_sha256=hashfile(Path(__file__)),step='gorilla_native.step'if not issues else stage.name,
        part_count=len(disk),excluded_count=len(mapping['omitted']),labels_match=True,
        target_count=len(mapping['native']),source_count=len(mapping['native'])+len(mapping['omitted']),
        thresholds=dict(relative_volume=REL,center_mm=CENTER,mesh_bounds_mm=.4,color_channel=1.e-5),
        issues=issues,declared_differences=declared_differences,resampled=resampled,
        max_volume_rel=max(x['volume_rel']for x in records.values()),
        max_center_mm=max(x['center_error_mm']for x in records.values()),
        max_mesh_bounds_mm=max(x['mesh_bounds_error_mm']for x in records.values()),
        parts=records,geometry_pass=not issues,scope=mapping['scope'])
    if not reuse:dump(raw_path,report)
    report['initial_audit']=dict(path=raw_path.name,sha256=hashfile(raw_path))
    report['knot_integrals']=integrated
    refine(report,mapping,assembly)
    report['step']=stage.name if issues else STEP.name
    say('problems',len(issues),list(issues.items())[:12],'manifest differences',len(declared_differences),list(declared_differences.items())[:12])
    if issues:
        dump(OUTPUT/'review_required.json',report)
        return 2
    assert hashfile(stage)==report['step_sha256']
    stage.replace(STEP)
    dump(OUTPUT/'verification.json',report)
    say('finished',report['max_volume_rel'],report['max_center_mm'],report['max_mesh_bounds_mm'])
    return 0
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--workers',type=int,default=5)
    p.add_argument('--source',type=Path,default=POSE,help='Field inspection folder containing manifest.json')
    p.add_argument('--out',type=Path,default=OUTPUT,help='New exchange directory within field/mechanical')
    p.add_argument('--recheck-original',action='store_true',help='First rejected field export only; all native source hashes and labels must match')
    args=p.parse_args()
    POSE=args.source.resolve()
    out=args.out.resolve()
    OUTPUT=out
    STEP=OUTPUT/'gorilla_native.step'
    raise SystemExit(run(args.workers,args.recheck_original))
