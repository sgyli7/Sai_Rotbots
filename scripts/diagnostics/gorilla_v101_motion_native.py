"""Verify every pose-hit and P01 cargo envelope by non-destructive OCCT Common.

Default reads the assembled STEP. --native uses signed neutral BREP transforms
for an earlier, independent screen when export is still in progress.
"""
import argparse
from collections import Counter
import multiprocessing as mp
from pathlib import Path
import time
import numpy as np
from OCP.gp import gp_Trsf
from OCP.TopLoc import TopLoc_Location
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
import gorilla_v10_occt as ck
import gorilla_v10_forward_pose as fw
from gorilla_v101_motion import H, read, save, sha, relative, same_transform_key

bd=ck.bd
I3=np.eye(4)[:3]


def move(obj,t):
    g=gp_Trsf()
    g.SetValues(*np.asarray(t)[:3].ravel().tolist())
    return obj.Moved(TopLoc_Location(g))


def exact(pair):
    i,j,tf,witness=pair
    try:
        # Keep the first part fixed, transform only its counterpart.
        obj=move(ck.SHAPES[j],tf)
        idx=len(ck.SHAPES)
        ck.SHAPES.append(obj)
        try:
            r=ck.common((i,idx))
            if witness and not r:
                ds=BRepExtrema_DistShapeShape(ck.SHAPES[i],obj)
                if not ds.IsDone():return dict(error='Witness distance failed')
                r['distance_mm']=ds.Value()
            return r
        finally:
            ck.SHAPES.pop()
    except Exception as exc:
        return dict(error=repr(exc))


def crate(bounds):
    hip=bounds['hip_pitch_cross_axle_R'].mean(0)
    d=np.array([240.,200.,190.])
    tests=[]
    for reach in (400,525,550):
        y=hip[1]+reach
        top=hip[2]+190.
        for level,z in [('hip',hip[2]),('table',790.),('floor',190.)]:
            tests.append((level,reach,np.array([0,y,z]),d))
        for pad in (0,10,20):
            tests.append(('sweep_plus_'+str(pad),reach,np.array([0,y,top/2]),np.array([240,200,top/2])+pad))
    for label,reach,centre,d in tests:
        candidates=[n for n,(a,b) in bounds.items() if np.all(np.minimum(b,centre+d)>=np.maximum(a,centre-d)-.0001)]
        yield dict(level=label,reach_mm=reach,centre_mm=centre,size_mm=d*2,checked_pairs=len(candidates),
                   candidates=candidates,positive_over_002=[],pair_volumes_mm3={},errors=[])


def run(cad,out,workers,native,entry_only=False):
    t0=time.monotonic()
    if entry_only:
        report=dict(pins=dict(manifest=sha(cad/'manifest.json')), records=[])
    else:
        report=read(out/'screen.json')
    pins=dict(report['pins'])
    pins['native_script']=sha(Path(__file__))
    pins['sweep']=sha(cad/'sweep.json')
    pins['forward_pose']=sha(Path(fw.__file__))
    pins['occt']=sha(Path(ck.__file__))
    assert pins['manifest']==sha(cad/'manifest.json')
    sweep=read(cad/'sweep.json')
    doc=read(cad/'manifest.json')
    assert doc['metadata']['source_manifest_sha256']==sweep['manifest_sha256']
    assert pins['forward_pose']==sweep['scripts_sha256']['gorilla_v10_forward_pose.py']
    frames={k:np.array(v) for k,v in doc['metadata']['stance']['world_transforms_mm'].items()}
    motion=sweep['motion_frame_by_part']
    parts={r['name']:r for r in doc['parts']}
    assert set(parts)==set(motion)
    if not entry_only:assert set(parts)==set(report['mesh_sha256'])
    bounds={n:np.array(p['bbox_mm']) for n,p in parts.items()}
    objects={}; paths={}
    if native:
        base=cad.parent/'neutral'
        assert sha(base/'manifest.json')==sweep['manifest_sha256']
        mode='neutral_brep_rigidly_placed'
    else:
        step=cad/doc['step_file']
        pins['step']=sha(step)
        shapes={ob.label:ob.wrapped for ob in bd.import_step(step).children}
        assert set(shapes)==set(parts)
        mode='placed_step'
        # AABB from step for all possible crate occupants. The full crate width
        # plus allowance is only 520 mm. Skip no inboard part.
        for n,s in shapes.items():
            b=ck.Bnd_Box()
            ck.BRepBndLib.AddOptimal_s(s,b,False,True)
            bounds[n]=np.array(b.Get()).reshape(2,3)
    print(mode,len(parts),round(time.monotonic()-t0,1),'s',flush=True)
    ck.SHAPES.clear()
    def load(n,obj=None):
        if n not in objects:
            if obj is None and native:
                p=base/'native'/(n+'.brep')
                paths[n]=sha(p)
                obj=move(bd.import_brep(p).wrapped,frames[motion[n]])
            elif obj is None:
                obj=shapes[n]
            if n in parts:
                b=ck.Bnd_Box()
                ck.BRepBndLib.AddOptimal_s(obj,b,False,True)
                bb=np.array(b.Get()).reshape(2,3)
                # The manifest may use tessellated bounds. Confirm pose by COM.
                p=ck.properties(obj,adaptive=True)
                delta=np.linalg.norm(np.array(p.CentreOfMass().Coord())-parts[n]['com_mm'])
                assert delta<.03,(n,delta,bb,bounds[n])
                assert abs(p.Mass()-parts[n]['volume_mm3'])<.01+2.e-5*p.Mass(),n
            objects[n]=len(ck.SHAPES)
            ck.SHAPES.append(obj)
        return objects[n]

    jobs={}; queries=[]
    def add(pair,tf,domain,case,kind):
        a,b=pair
        ta,tb=load(a),load(b)
        key=same_transform_key(ta,tb,tf)
        if key not in jobs:
            jobs[key]=[len(jobs),ta,tb,tf,False]
        job=jobs[key]
        if kind in ('witness','transition','mesh_hit'):job[-1]=True
        queries.append(dict(pair=pair,domain=domain,case=case,kind=kind,job=job[0]))

    cargo=list(crate(bounds))
    for i,r in enumerate(cargo):
        box='box_'+str(i)
        load(box,(bd.Pos(*r['centre_mm'])*bd.Box(*r['size_mm'])).wrapped)
        for n in r['candidates']:
            add([box,n],I3,'cargo',i,'broad')
    for index,sample in enumerate(sweep['samples']):
        _,world,_=fw.solve([], *sample['angles_deg'])
        tf={tag:matrix@np.linalg.inv(frames[tag])for tag,matrix in world.items()}
        for entry in sample['intersections']:
            a,b=entry['pair']
            add([a,b],relative(tf[motion[a]],tf[motion[b]]),'entry',index,'transition')
    for r in report['records']:
        for entry in r['candidates']:
            add(entry['pair'],np.array(entry['transform_B_in_A']),'stance',r['label'],entry['candidate'])
        for group,near in r['near'].items():
            x,y=[np.asarray(r['body_transforms_mm'][b]) for b in near['bodies']]
            add(near['pair'],relative(x,y),'clearance',r['label'],'witness')
            queries[-1]['focus']=group
            queries[-1]['fcl_gap_mm']=near['gap_mm']
    print('native shapes',len(objects),'jobs',len(jobs),'queries',len(queries),round(time.monotonic()-t0,2),'s',flush=True)
    # Run known mesh intersections and cargo first; conservative nesting last.
    sequence=sorted(jobs.values(),key=lambda j:not j[-1])
    inputs=[r[1:]for r in sequence]
    assignments={i:[]for i in range(len(inputs))}
    for q in queries:assignments[q['job']].append(q)
    done={}
    with mp.get_context('fork').Pool(workers) as pool:
        for record,response in zip(sequence,pool.imap(exact,inputs,chunksize=2)):
            i=record[0]
            done[i]=response
            if len(done)%100==0:print('verified',len(done),round(time.monotonic()-t0,1),'s',flush=True)
            if response.get('error') or response.get('negative_fragments_mm3') or response.get('common_mm3',0)>.02:
                first=assignments[i][0]
                print('attention',first['domain'],first['case'],first['pair'],response,flush=True)
    for q in queries:
        q.update(done[q['job']])
        if q.get('error') or q.get('negative_fragments_mm3'):
            q['result']='unresolved'
        elif q.get('common_mm3',0)>.02:
            q['result']='positive'
        elif q.get('common_mm3',0)>0:
            q['result']='trace_positive'
        elif q.get('distance_mm',1)<.0001:
            q['result']='touch_no_common_volume'
        elif 'distance_mm'in q:
            q['result']='separated'
        else:
            q['result']='zero_common_volume'
        if q['domain']=='cargo':
            row=cargo[q['case']];name=q['pair'][1]
            row['pair_volumes_mm3'][name]=q.get('common_mm3',0)
            if q['result']=='positive':row['positive_over_002'].append(name)
            if q['result']=='unresolved':row['errors'].append(name)
    assert pins['manifest']==sha(cad/'manifest.json') and pins['sweep']==sha(cad/'sweep.json')
    if not native:assert pins['step']==sha(step)
    if not entry_only:pins['screen_json']=sha(out/'screen.json')
    save(out/'cargo.json',dict(mode=mode,pins=pins,crate_size_mm=[480,400,380],
         scope='Static P01 axis-aligned box and union over floor-to-hip vertical translation at fixed arm position. Expansion on all six faces. Neither grasp nor reach assessment.',
         hip_centre_yz_mm=bounds['hip_pitch_cross_axle_R'].mean(0)[1:],
         pad_inner_x_mm={k:float(min(abs(bounds['hand_palmar_rubber_pad_'+k][:,0])))for k in 'RL'},rows=cargo))
    summary={k:Counter(q['result']for q in queries if q['domain']==k)for k in ('entry','stance','clearance','cargo')}
    failures=[q for q in queries if q['result']in ('positive','unresolved','trace_positive') and q['domain']!='cargo']
    save(out/'native.json',dict(mode=mode,pins=pins,summary=summary,brep_sha256=paths,
         unique_jobs=len(done),part_count=len(parts),entry_samples=len(sweep['samples']),
         scope='Entry is the supplied forward pose sweep mesh hits. Stance is full-body mesh hits plus conservative nesting at listed MuJoCo postures. Clearance is an exact check of each winning mesh pair only. B volumes transformed to A datum. Threshold 0.02 mm³. Small positives and kernel errors retained. No certification of continuous motion.',
         failures=failures,queries=queries))
    print('done',summary,round(time.monotonic()-t0,1),'s',flush=True)
    return int(bool(failures)or any(r['errors'] for r in cargo))


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--cad',type=Path,default=H/'posed')
    cli.add_argument('--out',type=Path,default=H/'motion_work/final')
    cli.add_argument('--workers',type=int,default=4)
    cli.add_argument('--native',action='store_true')
    cli.add_argument('--entry-only',action='store_true',help='Only supplied 25-pose transition and P01 crates')
    a=cli.parse_args()
    raise SystemExit(run(a.cad,a.out,a.workers,a.native,a.entry_only))
