"""Re-bind the discrete clearance evidence to one CAD + plant revision."""
import argparse
from pathlib import Path
import xml.etree.ElementTree as ET
import numpy as np
import mujoco as mj
from gorilla_v101_motion import H, read, save, sha


def rebind(root):
    """A changed solver constant cannot be assumed harmless. Verify every fixed-pose query."""
    w=root/'motion_work'
    stage=root/'runtime_work'
    A=stage/'contact3ms/integrated/nominal'
    B=stage/'integrated/nominal'
    a,b=[read(p/'contract.json')for p in (A,B)]
    rows=[read(w/'screen.json'),read(w/'contact4ms/screen.json')]
    changed=[]
    for p,q in zip(ET.parse(A/'robot.xml').iter(),ET.parse(B/'robot.xml').iter(),strict=True):
        assert p.tag==q.tag and p.text==q.text
        if p.attrib!=q.attrib:
            assert p.tag=='geom' and p.get('solref')=='.003 1' and q.get('solref')=='.004 1'
            assert {**p.attrib,'solref':'.004 1'}==q.attrib
            changed.append(p.get('name'))
    assert set(changed)=={'ground'}|{f'{pad}_pad_{side}_{s}'for pad in ('forefoot','heel')for side in ('in','out')for s in ('R','L')}
    extra={k:b[k]for k in b.keys()-a.keys()}
    assert not (a.keys()-b.keys())
    assert extra==dict(contact_tread_s=.004,contact_other_s=.003)
    fields=[key for key,v in a.items()if v!=b[key]]
    assert set(fields)=={'model_sha256','generator_sha256'}
    for doc,path in zip(rows,(A,B)):
        assert doc['pins']['xml']==sha(path/'robot.xml')
        assert doc['pins']['contract']==sha(path/'contract.json')
    assert {k for k in rows[0]['pins'] if rows[0]['pins'][k]!=rows[1]['pins'][k]}=={'contract','xml'}
    assert {k:v for k,v in rows[0].items()if k!='pins'}=={k:v for k,v in rows[1].items()if k!='pins'}
    # Counterexamples are outside the final command limits. Reconstruct the
    # exact old qpos on both models and compare all poses before using evidence.
    cases=read(w/'challenge.json')
    assert cases['inputs']==rows[0]['pins']
    models=[mj.MjModel.from_xml_path(str(d/'robot.xml'))for d in (A,B)]
    data=[mj.MjData(m)for m in models]
    for case in cases['tests']:
        for m,d in zip(models,data):
            d.qpos[:]=case['qpos']
            mj.mj_forward(m,d)
        for key in ('xpos','xmat','xanchor','xaxis'):
            np.testing.assert_array_equal(getattr(data[0],key),getattr(data[1],key))
    result=dict(scope='Independent fixed-pose replay, geometric equivalence only. No reuse of dynamics or contact-force results.',
         old_pins=rows[0]['pins'],current_pins=rows[1]['pins'],xml_solref_changes=changed,
         contract_fields_changed=fields,fields_added=extra,full_pose_records_identical=len(rows[1]['records']),
         adverse_pose_transforms_identical=len(cases['tests']),old_screen_sha256=sha(w/'screen.json'),
         current_screen_sha256=sha(w/'contact4ms/screen.json'),challenge_sha256=sha(w/'challenge.json'))
    save(w/'contact_delta.json',result)
    return result


def run(root):
    work=root/'motion_work'
    runtime=root/'runtime_work/integrated/nominal'
    src=root/'posed'
    step=src/read(src/'manifest.json')['step_file']
    records=['screen','native','challenge','cargo','point_step','point_brep','shoulder_roll','shoulder_yaw']
    files={k:work/(k+'.json')for k in records}
    inputs={k:read(p)for k,p in files.items()}
    screen,native,challenge,cargo,ptstep,ptbrep,roll,yaw=inputs.values()
    pins=screen['pins']
    transfer=rebind(root)
    for k,path in [('manifest',src/'manifest.json'),('xml',runtime/'robot.xml'),('contract',runtime/'contract.json')]:
        assert transfer['current_pins'][k]==sha(path),('changed source',path)
    assert pins==challenge['inputs']
    assert native['pins']['step']==sha(step)==ptstep['files'][step.name]
    assert native['pins']['sweep']==sha(src/'sweep.json')
    assert native['pins']['screen_json']==sha(files['screen'])
    assert native['mode']==cargo['mode']=='placed_step' and native['pins']==cargo['pins']
    for sources in [roll['inputs'],yaw['inputs'],ptbrep['files'],challenge['brep_sha256']]:
        for n,h in sources.items():
            path=root/'neutral/native'/(n if n.endswith('.brep') else n+'.brep')
            assert sha(path)==h,n
    stances=screen['records']; n=len(stances)
    assert all(not r['outside_hard'] and not r['outside_passive']for r in stances)
    assert all(not r['outside_command'] or r['label'].startswith('hard_roll_')for r in stances)
    assert n==len(set(r['label']for r in stances))
    counts=native['summary']
    assert sum(counts['stance'].values())==sum(len(r['candidates'])for r in stances)
    assert sum(counts['entry'].values())==sum(len(s['intersections'])for s in read(src/'sweep.json')['samples'])
    checks={}
    for focus in screen['focus_groups']:
        winners=[r for r in native['queries']if r.get('focus')==focus]
        assert len(winners)==n
        winner=min(winners,key=lambda r:r.get('distance_mm',0))
        checks[focus]=dict(closest_pair_checked=winner['pair'],case=winner['case'],
                           exact_pair_gap_mm=winner.get('distance_mm',0.),screen_mm=winner['fcl_gap_mm'])
    both_inside=sum(r['both_inside']for r in ptstep['cases']+ptbrep['cases'])
    statuses=[r for r in roll['rows']+yaw['rows']if r.get('common_mm3',0)>0 or r.get('error') or r.get('negative_fragments_mm3')]
    challenges=[dict(label=r['label'],outside_command=r['outside_command'],outside_passive=r['outside_passive'],
        unresolved=r['native_incomplete'],new_positive_pairs=r['positive_over_002'])for r in challenge['tests']]
    unexpected=[r['label']for r in challenges if r['new_positive_pairs'] and not (r['outside_command'] or r['outside_passive'])]
    failed=bool(native['failures'] or both_inside or statuses or any(r['errors'] for r in cargo['rows'])
              or any(r['unresolved']for r in challenges) or unexpected)
    summary=dict(scope='Representative poses and separate counterexamples. Each reported exact distance is between the pair selected by triangle distance. No continuous sweep or global minimum proof. P01 is a parked box clearance test only.',
        final_plant_hashes=transfer['current_pins'],native_check_hashes=native['pins'],contact_delta_sha256=sha(work/'contact_delta.json'),
        evidence_sha256={k:sha(p)for k,p in files.items()},report_sha256=sha(Path(__file__)),
        parts=screen['occurrences'],rigid_bodies=screen['body_count'],triangles=screen['triangle_count'],
        postures=n,inside_single_axis_commands=sum(not q['outside_command']for q in stances),
        hard_only_postures=[r['label']for r in stances if r['outside_command']],
        max_constraint_component_mm_or_mrad=max(r['max_abs_closure_mm']for r in stances),
        nominal_fcl_hits=sum(r['mesh_hits']for r in stances),
        broad_checks=sum(r['broad_pairs']for r in stances),narrow_unique=sum(r['fresh_fcl_calls']for r in stances),
        native_results=counts,minimum_pair_checks=checks,failures=native['failures'],
        yaw_witness_both_inside=both_inside,roll_taps=len(roll['rows']),yaw_taps=len(yaw['rows']),shoulder_failures=statuses,
        box_positives={str(reach):{r['level']:len(r['positive_over_002'])for r in cargo['rows']if r['reach_mm']==reach}
                       for reach in (400,525,550)},adverse_tests=challenges,unexpected_cases=unexpected,
        sampled_assembly_error=failed,continuous_certification=False,hardware_release=False)
    save(work/'motion_summary.json',summary)
    print(summary['native_results'],summary['minimum_pair_checks'],flush=True)
    return int(failed)


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--root',type=Path,default=H/'revision_c')
    cli.add_argument('--rebind-only',action='store_true')
    args=cli.parse_args()
    if args.rebind_only:
        print(rebind(args.root))
    else:
        raise SystemExit(run(args.root))
