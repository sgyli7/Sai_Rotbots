"""Preserve blocked end-range counterexamples, separate from nominal posture checks.

Only new surface hits compared to the same CAD datum are rechecked here.
The official CAD static sweep and nominal poses are evaluated independently.
"""
from pathlib import Path
import numpy as np
import multiprocessing as mp
import argparse
from gorilla_v101_motion import H, read, save, sha, Screen, posture
from gorilla_v101_motion_native import exact, ck, bd, move


def run(runtime,out,cad):
    scr=Screen(cad,runtime)
    initial=scr.screen('datum',scr.m.qpos0)
    old={tuple(h['pair'])for h in initial['candidates']if h['candidate']=='mesh_hit'}
    source=cad.parent/'neutral'
    assert sha(source/'manifest.json')==scr.doc['metadata']['source_manifest_sha256']
    frames=scr.doc['metadata']['stance']['world_transforms_mm']
    assignments=read(cad/'sweep.json')['motion_frame_by_part']
    paths={};keys={}
    ck.SHAPES.clear()
    def load(n):
        if n not in keys:
            p=source/'native'/(n+'.brep')
            paths[n]=sha(p)
            keys[n]=len(ck.SHAPES)
            ck.SHAPES.append(move(bd.import_brep(p).wrapped,frames[assignments[n]]))
        return keys[n]
    jobs=[]; ordered=[]; allrows=[]
    def add(name,q):
        r=scr.screen(name,q)
        allrows.append(r)
        r['new_hits']=[]
        for h in r.pop('candidates'):
            if h['candidate']!='mesh_hit'or tuple(h['pair'])in old:continue
            i,j=map(load,h['pair'])
            jobs.append((i,j,h['transform_B_in_A'],False))
            r['new_hits'].append(h)
            ordered.append(h)
    for name,q in posture(scr.m,scr.c,'rocker'):
        if name in ('rocker_1.0','rocker_2.0','rocker_5.0'):add(name,q)
    base=dict(posture(scr.m,scr.c,'postures'))
    for side in ('l','r'):
        for yaw in (2,4,6,8):
            q=base['reach_'+side].copy()
            for s in ('L','R'):
                q[scr.m.joint('shoulder_yaw_'+s).qposadr[0]]=np.deg2rad(yaw if s=='R'else -yaw)
            add(f'deep_swing_{side}_yaw_{yaw}',q)
    with mp.get_context('fork').Pool(3) as pool:
        for h,r in zip(ordered,pool.imap(exact,jobs)):
            h['native_brep']=r
    for row in allrows:
        row['native_incomplete']=sum(bool(h['native_brep'].get('error') or h['native_brep'].get('negative_fragments_mm3'))for h in row['new_hits'])
        row['positive_over_002']=sum(h['native_brep'].get('common_mm3',0)>.02 for h in row['new_hits'])
        print(row['label'],row['positive_over_002'],row['native_incomplete'])
    save(out/'challenge.json',dict(inputs=scr.pins,probe_sha=sha(Path(__file__)),brep_sha256=paths,
          scope=__doc__,tests=allrows))


if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('--runtime',type=Path,required=True)
    cli.add_argument('--out',type=Path,default=H/'motion_work/final')
    cli.add_argument('--cad',type=Path,default=H/'posed')
    args=cli.parse_args()
    run(args.runtime,args.out,args.cad)
