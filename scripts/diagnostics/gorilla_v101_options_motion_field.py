"""Rebind revised service assembly using all curve geometry as the comparison reference.

All listed field packages are checked, including any parts with unchanged STL bytes.
Rigid transforms use the same signed revision-C posture contract and fixed grip.
"""
from pathlib import Path
import argparse
from collections import Counter
import numpy as np
from gorilla_v101_options_motion import C, H, Overlay, sha, save, read, body_for, stem
import gorilla_v101_options_motion_curve as curve
from gorilla_v101_options_motion_curve import Angular, groups, prepare, state_for, summarize_hits
from gorilla_v101_options_motion_limits import summarize
from gorilla_v101_options_motion_abduct import run as roll_check
import gorilla_v101_options_motion_reach as reach
from types import SimpleNamespace
import contextlib
from scipy.optimize import least_squares
import mujoco as mj

HOME=H/'field'
PARENT=H/'hand5/curve'
EARLIER=H/'hand5/clearance/curve'
LOCKED=H/'hand5/clearance/fit'
REQUIRED={'touch','air','coolant','femoral_final','pelvis_fair','hatch_thigh_final'}


def bind(path):
    doc=read(path/'manifest.json')
    old=read(PARENT/'manifest.json')
    meta=doc['metadata']
    assert meta['field_parent']==sha(PARENT/'manifest.json')
    assert set(meta['field_kits'])>=REQUIRED
    assert meta['stance']==old['metadata']['stance']
    assert meta['details']['wrist_trial']==old['metadata']['details']['wrist_trial']
    oldrows={p['name']:p for p in old['parts']}
    newrows={p['name']:p for p in doc['parts']}
    added=set(newrows)-set(oldrows); dropped=set(oldrows)-set(newrows)
    m=Overlay(path)
    mapped={};removed={};pins={};changed=[];last={}
    for tag in meta['field_kits']:
        f=H/'parts'/tag/'index.json'
        pins[tag]=sha(f)
        assert meta['details'][tag]['sha256']==pins[tag]
        bundle=read(f)
        assert bundle['key']==tag
        for n in bundle['removed']:
            assert n in dropped and n not in removed,n
            removed[n]=tag
        for n,r in bundle['modules'].items():
            assert n in newrows,n
            if n in mapped:
                assert (mapped[n],tag,n)==('touch','touch_fix','torso_dorsal_service_hatch'),n
            assert sha(f.parent/(n+'.stl'))==r['h1']['stl_sha256'],n
            assert sha(f.parent/(n+'.brep'))==r['h1']['brep_sha256'],n
            assert r['h1']['kit']==tag
            assert body_for(r)==m.bodies[m.names.index(n)]
            mapped[n]=tag
            last[n]=r['h1']
    assert all(r==newrows[n]['h1'] for n,r in last.items())
    assert dropped==set(removed) and added<=set(mapped)
    for i,n in enumerate(m.names):
        if n in oldrows:
            assert newrows[n]['link']==oldrows[n]['link'],n
            if sha(PARENT/oldrows[n]['mesh_stl'])!=m.mesh_sha[i]:
                changed.append(n)
                assert n in mapped,n
        if n in mapped:
            m.kinds[i]=mapped[n]
    m.edited=np.array([i for i,n in enumerate(m.names)if n in mapped])
    m.edits=set(m.edited)
    m.focus={}
    m.pins.update(script=sha(Path(__file__)),field=sha(path/'manifest.json'),curve=meta['field_parent'],
        earlier_summary=sha(EARLIER/'summary.json'),pose_solver=sha(Path(curve.__file__)),kit_index=pins)
    delta=dict(count_before=len(oldrows),count_after=len(newrows),new=sorted(added),removed=removed,
        replacements=sorted(set(mapped)-added),changed_same_name=sorted(changed),
        identical_binary_retained=len(newrows)-len(changed)-len(added),groups=Counter(mapped.values()))
    return m,delta


def endpoint(plant,m,keys):
    q=read(LOCKED/'abduct.json')['rows']
    for case in q:
        yield state_for(plant,m,case['qpos'],case['original'])
    for p in keys:
        for record in m.records:
            yield groups(p,record,plant,m)


def single_axis(plant,m):
    """Isolate each active command bound of the published revision-C screen."""
    model,d,_=plant
    c=read(C/'runtime_work/integrated/nominal/contract.json')
    limits=C/'runtime_work/limits.json'
    dct=read(limits)
    m.pins['restricted']=sha(limits)
    m.pins['contract']=sha(C/'runtime_work/integrated/nominal/contract.json')
    assert dct['plant_pins']['nominal']['contract']==m.pins['contract']
    for profile,settings in dct['profiles'].items():
        q0=c['start']if profile=='ambient'else c['hot_start']['start']
        for item in settings['commands']:
            if not item['active']:continue
            name=item['name']
            side=name[-1]
            assert stem(name)not in ('wrist_yaw','grip')
            for label,angle in zip(('low','high'),item['command_rad']):
                d.qpos[:]=q0
                d.joint(name).qpos[0]=angle
                if stem(name)=='ankle_pitch':
                    d.joint('ankle_output_'+side).qpos[0]=angle
                    d.joint('rod_'+side).qpos[0]=-angle
                if stem(name)in ('wrist_pitch','elbow_pitch'):
                    prefix=name.split('_')[0]
                    ids=[model.joint(prefix+'_'+p+'_'+side).qposadr[0]for p in ('rod','crank')]
                    def eq(x):
                        d.qpos[ids]=x
                        mj.mj_forward(model,d)
                        return d.efc_pos[d.efc_type==mj.mjtConstraint.mjCNSTR_EQUALITY]*1000.
                    eq(least_squares(eq,d.qpos[ids],gtol=1.e-12).x)
                state=state_for(plant,m,d.qpos.copy(),profile+'_'+name+'_'+label)
                yield dict(profile=profile,joint=name,limit=label,command_rad=angle),state


def run_geometry(path,out):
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
    print('base + lead',len(states),'queries',len(m.checked),flush=True)
    angular=Angular(m)
    cases={};sets={}
    for f in sorted(EARLIER.glob('corners*.json'))+sorted(EARLIER.glob('dense_all*.json')):
        prev=read(f)
        assert prev['pins']['fit']==m.pins['curve']
        assert prev['local_z_mm']==2.
        prior=summarize_hits(prev)
        assert len(prior)==prev['hit_configurations']
        rows=[]
        for original in m.records:
            state=groups(prev,original,plant,m)
            sid=sample(state)
            for side in ('R','L'):
                entry=angular.test(state,side,prev['pitch_deg'],prev['yaw_mount_y_deg'])
                rows.append(dict(state=sid,label=state['label'],side=side,**entry))
        sets[f.stem]=rows
        cases[f.stem]=dict(source=sha(f),samples=prev['side_configurations'],earlier_hits=prior,
                           earlier_failures=len(prior),queries=sum(len(r['angular_candidates'])for r in rows))
        print(f.stem,'unique',len(states),'queries',len(m.checked),flush=True)
    fine=read(LOCKED/'fine.json')
    assert sha(LOCKED/'fine.json')==read(EARLIER/'screen.json')['linked_checks']['fine']['source']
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


def run_ranges(path,out,workers):
    m,delta=bind(path)
    out.mkdir(parents=True,exist_ok=True)
    with (out/'abduct.log').open('w')as stream,contextlib.redirect_stdout(stream):
        roll_check(path,out)
    results={}
    for f in sorted(EARLIER.glob('corners*.json'))+sorted(EARLIER.glob('dense_all*.json')):
        ref=read(f)
        assert ref['pins']['fit']==m.pins['curve']
        a=SimpleNamespace(fit=path,out=out,name=f.stem,lead_roll=ref.get('leading_arm_roll_deg'),
                max_roll=ref.get('maximum_other_roll_deg'),corners=f.name.startswith('corners'),
                step=max(np.diff(ref['pitch_deg'])),workers=workers,local_z=ref['local_z_mm'])
        with (out/(f.stem+'.log')).open('w')as stream,contextlib.redirect_stdout(stream):
            reach.run(a)
        new=read(out/f.name)
        assert new['pitch_deg']==ref['pitch_deg'] and new['yaw_mount_y_deg']==ref['yaw_mount_y_deg']
        assert new['side_configurations']==ref['side_configurations']
        def hit_keys(d):
            return {(r['case'],r['side'],a['pitch_deg'],a['yaw_deg']):[p['pair']for p in a['hits']]
                    for r in d['rows']for a in r['impacts']}
        before=hit_keys(ref);after=hit_keys(new)
        summary=summarize(out/f.name,m.pins['field'])
        results[f.stem]=dict(stats=summary,reference=sha(f),old_hits=len(before),new_hits=len(after),
              counterexamples=[dict(test=k,previous=before.get(k),now=after.get(k))for k in sorted(set(before)|set(after))],
              changed_states=len(set(before)^set(after)))
        print(f.stem,summary['cases'],len(after),'delta',len(set(before)^set(after)),
              'floor',summary['observed_floor_mm'],flush=True)
    assert sha(path/'manifest.json')==m.pins['field']
    save(out/'angle_comparison.json',dict(pins=m.pins,profiles=results,
                   total=sum(r['stats']['cases']for r in results.values())))


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--fit',type=Path,default=HOME/'posed')
    cli.add_argument('--out',type=Path,default=HOME/'clearance')
    cli.add_argument('--workers',type=int,default=3)
    cli.add_argument('--ranges',action='store_true')
    a=cli.parse_args()
    if a.ranges:run_ranges(a.fit,a.out,a.workers)
    else:run_geometry(a.fit,a.out)
