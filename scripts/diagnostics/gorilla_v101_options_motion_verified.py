"""Rebind the verified installation delta against the actual earlier Field study.

The posture source remains the same. The four new installation packages are
checked independently of previously archived parts in the same locations.
"""
from pathlib import Path
import argparse
from collections import Counter
import contextlib
import numpy as np
from gorilla_v101_options_motion import H,C,sha,read,save,body_for,Overlay
import gorilla_v101_options_motion_field as base
from gorilla_v101_options_motion_curve import Angular, groups, prepare
from gorilla_v101_options_motion_field import endpoint,single_axis,HOME,LOCKED
import gorilla_v101_options_motion_field_verify as native

PREVIOUS=HOME/'clearance'
PARENT=HOME/'posed'
DEST=HOME/'verified_clearance'
SOURCE=HOME/'verified'
TAGS=('waist_fit','shoulder_fit','duct_fit','rib_fit')


def bind(path):
    previous=read(PARENT/'manifest.json')
    doc=read(path/'manifest.json')
    assert doc['metadata']['verified_parent']==sha(PARENT/'manifest.json')
    assert doc['metadata']['stance']==previous['metadata']['stance']
    assert doc['metadata']['details']['wrist_trial']==previous['metadata']['details']['wrist_trial']
    old={p['name']:p for p in previous['parts']}
    new={p['name']:p for p in doc['parts']}
    m=Overlay(path)
    changes={};removed={};pins={}
    details=doc['metadata']['details']
    tags=doc['metadata']['verified_kits']
    assert set(TAGS)<=set(tags)
    for tag in tags:
        f=H/'parts'/tag/'index.json'
        d=read(f)
        pins[tag]=sha(f)
        assert d['key']==tag and details[tag]['sha256']==pins[tag]
        for n in d['removed']:
            assert n in old and n not in new and n not in removed,n
            removed[n]=tag
        for n,r in d['modules'].items():
            assert n not in changes and new[n]['h1']==r['h1'],n
            assert sha(f.parent/(n+'.stl'))==r['h1']['stl_sha256'],n
            assert sha(f.parent/(n+'.brep'))==r['h1']['brep_sha256'],n
            assert body_for(r)==m.bodies[m.names.index(n)],n
            changes[n]=tag
    assert set(removed)==set(old)-set(new)
    added=set(new)-set(old)
    assert added<=set(changes)
    different=[]
    for i,n in enumerate(m.names):
        if n in old:
            assert new[n]['link']==old[n]['link'],n
            if sha(PARENT/old[n]['mesh_stl'])!=m.mesh_sha[i]:
                different.append(n)
                assert n in changes,n
        if n in changes:m.kinds[i]=changes[n]
    m.edited=np.array([i for i,n in enumerate(m.names)if n in changes])
    m.edits=set(m.edited)
    m.focus={}
    m.pins.update(script=sha(Path(__file__)),field=sha(path/'manifest.json'),verified_parent=sha(PARENT/'manifest.json'),
        verified_helpers=sha(Path(base.__file__)),prior_screen=sha(PREVIOUS/'screen.json'),kit_index=pins)
    delta=dict(count_before=len(old),count_after=len(new),new=sorted(added),removed=removed,
        replacements=sorted(set(changes)-added),changed_same_name=different,
        identical_binary_retained=len(new)-len(different)-len(added),groups=Counter(changes.values()))
    return m,delta


def geometry(path,out):
    m,delta=bind(path)
    save(out/'identity.json',dict(pins=m.pins,delta=delta))
    print('candidate',m.pins['field'],'mapped',len(m.edited),'after',len(m.names),flush=True)
    plant=prepare()
    states={}
    def sample(s):
        k=tuple(np.array(s['qpos']).round(11))
        if k not in states:
            states[k]=dict(index=len(states),**m.pose(s))
        return states[k]['index']
    refs=dict(poses=[sample(s) for s in m.records])
    refs['abduct']=[sample(s)for s in endpoint(plant,m,[])]
    refs['restricted']=[dict(**item,index=sample(s))for item,s in single_axis(plant,m)]
    print('nominal + lead + restricted',len(states),'queries',len(m.checked),flush=True)
    angular=Angular(m)
    cases={};sets={}
    for f in sorted(PREVIOUS.glob('corners*.json'))+sorted(PREVIOUS.glob('dense_all*.json')):
        prev=read(f)
        assert prev['pins']['fit']==m.pins['verified_parent']
        assert prev['local_z_mm']==2.
        rows=[]
        for original in m.records:
            state=groups(prev,original,plant,m)
            sid=sample(state)
            for side in ('R','L'):
                entry=angular.test(state,side,prev['pitch_deg'],prev['yaw_mount_y_deg'])
                rows.append(dict(state=sid,label=state['label'],side=side,**entry))
        sets[f.stem]=rows
        cases[f.stem]=dict(source=sha(f),samples=prev['side_configurations'],
                           earlier_failures=prev['hit_configurations'],queries=sum(len(r['angular_candidates'])for r in rows))
        print(f.stem,'unique',len(states),'queries',len(m.checked),flush=True)
    fine=read(LOCKED/'fine.json')
    assert sha(LOCKED/'fine.json')==read(PREVIOUS/'screen.json')['linked_checks']['fine']['source']
    sets['fine']=[dict(state=0,label='datum',side=s,**angular.test(m.records[0],s,fine['pitch_deg'],fine['yaw_deg']))for s in ('R','L')]
    cases['fine']=dict(source=sha(LOCKED/'fine.json'),samples=2*len(fine['pitch_deg'])*len(fine['yaw_deg']),
                       queries=sum(len(r['angular_candidates'])for r in sets['fine']))
    assert sha(path/'manifest.json')==m.pins['field']
    assert len(cases)==11
    save(out/'screen.json',dict(pins=m.pins,scope=__doc__,occurrences=len(m.names),delta=delta,
        kit_index_sha256=m.pins['kit_index'],changes={m.names[i]:dict(kind=m.kinds[i],body=m.bodies[i],
        mesh_sha256=m.mesh_sha[i])for i in range(len(m.names))if m.kinds[i]!='retained'},
        linked_checks=cases,nesting_rechecks=getattr(m,'ray_counts',{}),query_groups=sets,refs=refs,
        records=list(states.values()),queries=m.checked))
    print('all',len(states),sum(r['samples']for r in cases.values()),len(m.checked),flush=True)


def ranges(path,out,workers):
    # Reuse the same angular runner with only the assembly-binding function
    # and prior evidence location switched in this isolated CLI process.
    old=base.bind,base.EARLIER
    try:
        base.bind=bind
        base.EARLIER=PREVIOUS
        m,_=bind(path)
        # Verification compares every profile against the direct parent.
        def for_parent(new):
            obj,delta=bind(new)
            obj.pins['curve']=m.pins['verified_parent']
            return obj,delta
        base.bind=for_parent
        base.run_ranges(path,out,workers)
    finally:
        base.bind,base.EARLIER=old


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--fit',type=Path,default=SOURCE)
    cli.add_argument('--out',type=Path,default=DEST)
    cli.add_argument('--ranges',action='store_true')
    cli.add_argument('--workers',type=int,default=4)
    a=cli.parse_args()
    if a.ranges:ranges(a.fit,a.out,a.workers)
    else:
        geometry(a.fit,a.out)
        raise SystemExit(native.run(a.fit,a.out,a.workers))
