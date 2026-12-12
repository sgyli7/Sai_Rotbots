"""Reopen the saved inverter carrier installation and test static geometric contacts.

Runs independently of the builder after the sibling kits and owner/drives.json exist.
A geometric contact path is not a structural or electrical qualification.
"""
import csv
import json
import multiprocessing as mp
from collections import defaultdict, Counter
import numpy as np
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepCheck import BRepCheck_Analyzer
from parent_cache import BASE, H, OLDPART, parent, props, dump, hashfile, bd
from boards import WORK, MOUNTS, mirror_x, cx, cz
import gorilla_v10_occt as ck

LEG = ('k_medial', 'k_lateral', 'hip_pitch', 'ankle_pitch')
OD = 'https://docs.odriverobotics.com/v/latest/hardware/pro-datasheet.html'
DRIVEFILE = H/'owner/drives.json'
CONTACT_MM = 1e-4


def channels(kit, rows):
    motors = json.loads(DRIVEFILE.read_text())['motors']
    cs = dict(kit['extra']['channel_map'])
    specs = dict(kit['extra']['modules'])
    specs['ODrive'] = dict(sku='ODrive Pro', kg=.032, ref=OD, bus_V=[15,58])
    for side in ('R','L'):
        for i,axis in enumerate(LEG):
            p = f'legbus_card_{i}_{side}'
            cs[f'{axis}_{side}'] = dict(part=p, family='ODrive', host=rows[p]['link'])
    assert len(cs)==30 and set(motors)==set(cs)
    assert len({c['part']for c in cs.values()})==30
    out=[]
    for name in sorted(cs):
        m,c = motors[name],cs[name]
        ref,part = specs[c['family']],rows[c['part']]
        assert abs(part['mass_kg'] - ref['kg']) < 1e-8 and part['link']==c['host']
        out.append(dict(axis=name, part=c['part'], host=c['host'], driver=ref['sku'],
            module_kg=ref['kg'], drive_V_min=ref['bus_V'][0], drive_V_max=ref['bus_V'][1],
            drive_Arms=ref.get('catalog_Arms',''), drive_amplitude_A=ref.get('amp_A',''),
            drive_other_limit='20 A free air or 80 A active at 25 C, 100 A for <=3 s' if c['family']=='ODrive'
                else 'bare rating only, heat sink required, installed rating unknown',
            motor=m['sku'], motor_catalog_A=m['rated_catalog_amp'],
            motor_catalog_peak_A=m['peak_catalog_amp'], motor_ref=m['source'], drive_ref=ref['ref']))
    with (WORK/'channel_map.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f, fieldnames=list(out[0]))
        writer.writeheader()
        writer.writerows(out)
    return dict(count=len(out), modules=Counter(c['family']for c in cs.values()),
        all_driver_modules_kg=sum(row['module_kg']for row in out),
        bus_top_static_margin_V=min(row['drive_V_max'] for row in out)-54.6,
        limits='Static 13S 54.6 V screen only. No allowance verified for regeneration, L di/dt, installed cooling, pinout, current definitions, encoder feedback or fieldbus timing.')


def narrow(task):
    pair, contact = task
    report = ck.common(pair)
    if contact:
        ds = BRepExtrema_DistShapeShape(*(ck.SHAPES[i]for i in pair))
        if not ds.IsDone():
            report['error']='BRepExtrema distance failure'
        elif ds.Value()<=CONTACT_MM:
            report['contact_mm']=ds.Value()
    return report


def local_probes():
    for side in ('R','L'):
        for i,(y,z) in enumerate(MOUNTS):
            gauge = cx(103.41,139,y,z,4.7)
            yield f'M4_bank_{i}_{side}', gauge if side=='R' else mirror_x(gauge)
        for i,x in enumerate((529,574)):
            yield f'M3_hanger_{i}_{side}',cz(1766,1792.94,x if side=='R' else -x,-176,3.8)


def run():
    base_sha = hashfile(BASE/'manifest.json')
    paths = sorted((H/'parts').glob('*/index.json'))
    hashes = {p:hashfile(p)for p in paths+[DRIVEFILE,WORK/'mass_inputs.json']}
    kits = {p.parent.name:json.loads(p.read_text())for p in paths}
    assert {'boards','upper','arms'}<=kits.keys()
    rows = dict(OLDPART)
    edits = {}
    for key,kit in kits.items():
        assert kit['source']==base_sha and kit['key']==key
        for n in kit['removed']:
            del rows[n]
        for n,r in kit['modules'].items():
            assert n not in edits,n
            edits[n]=H/'parts'/key/(n+'.brep')
            rows[n]=r
    own = kits['boards']['modules']
    result = dict(parent_sha256=base_sha, inputs_sha256={str(p.relative_to(H)):sha for p,sha in hashes.items()},
        assembly_count=len(rows), board_parts=len(own), board_kit=kits['boards']['summary'],
        channels=channels(kits['boards'],rows))
    anchors = {side:'humerus_outer_cortical_bone_'+side for side in ('R','L')}
    bounds = {n:np.array(r['bbox_mm'])for n,r in rows.items()}
    keys = list(bounds)
    gauges = dict(local_probes())
    for n,obj in gauges.items():
        b=obj.bounding_box()
        bounds[n]=np.array([list(b.min),list(b.max)])
    ck.SHAPES.clear()
    idx={}
    def load(n):
        if n not in idx:
            if n in gauges:
                obj=gauges[n]
            elif n in edits:
                assert hashfile(edits[n])==rows[n]['h1']['brep_sha256'],n
                obj=bd.import_brep(edits[n])
            else:
                obj=parent(n)
            if n in own:
                assert hashfile(edits[n].with_suffix('.stl'))==own[n]['h1']['stl_sha256'],n
                assert BRepCheck_Analyzer(obj.wrapped).IsValid() and len(obj.solids())==1,n
                volume,com=props(obj)
                assert abs(volume-own[n]['volume_mm3'])<.01 and np.linalg.norm(np.subtract(com,own[n]['com_mm']))<.001,n
            idx[n]=len(ck.SHAPES)
            ck.SHAPES.append(obj.wrapped)
        return idx[n]
    jobs={}
    fixed = set(anchors.values())|set(own)
    for n in [*own,*gauges]:
        load(n)
        a=bounds[n]
        for other in keys:
            if n==other or (other,n)in jobs:continue
            b=bounds[other]
            if np.any(np.minimum(a[1],b[1]) < np.maximum(a[0],b[0]) - .05):continue
            jobs[n,other]=((idx[n],load(other)),n in own and other in fixed)
    print('BREP candidates',len(jobs),'shapes',len(idx),flush=True)
    links=defaultdict(set)
    collisions=[]; access=[]; contacts=[]
    with mp.get_context('fork').Pool(3) as pool:
        for (n,m),report in zip(jobs,pool.imap(narrow,jobs.values(),chunksize=3)):
            if not report:continue
            if 'contact_mm'in report:
                contacts.append([n,m,report['contact_mm']])
                links[n].add(m)
                links[m].add(n)
            if report.get('error') or report.get('negative_fragments_mm3') or report.get('common_mm3',0)>0:
                (access if n in gauges else collisions).append(dict(pair=[n,m],**report))
    hosts={}
    for n,r in own.items():
        side=n[-1]
        host=anchors[side] if r['link']=='upper_arm_'+side else 'torso_compute_saddle_'+side
        hosts.setdefault(host,set()).add(n)
    loose=[]; missing_interfaces=[]
    for host,nodes in hosts.items():
        seen={host}
        while True:
            new=set().union(*(links[n] for n in seen)) & nodes
            if new<=seen:break
            seen|=new
        loose+=sorted(nodes-seen)
    for c in kits['boards']['extra']['channel_map'].values():
        n=c['part']; side=n[-1]
        arm=c['host']!='torso'
        card='humerus_ecat_card_' if arm else 'torso_driver_backplane_'
        sink='humerus_ecat_cooler_' if arm else 'torso_driver_spreader_'
        pad='humerus_ecat_pad_' if arm else 'torso_driver_pad_'
        if card+side not in links[n] or not any(p.startswith(pad)and sink+side in links[p]for p in links[n]):
            missing_interfaces.append(n)
    result.update(contact_tol_mm=CONTACT_MM, contacts=contacts, support_host_counts={n:len(v)for n,v in hosts.items()},
        unsupported_parts=loose, missing_card_or_spreader_contact=missing_interfaces,
        neutral_board_pairs=sum(n in own for n,m in jobs), board_common_reports=collisions,
        local_gauges=len(gauges), local_gauge_pairs=sum(n in gauges for n,m in jobs),
        gauge_blocks=access, service='M4 axis local Ø9.4 x 35.59, M3 axis Ø7.6 x 26.94, millimetres. Does not prove external access, removal path, connector bend or tool angle.',
        scope='Board-kit pairs only in neutral. Geometric contacts do not establish retention or thermal coupling in production.')
    assert sorted((H/'parts').glob('*/index.json'))==paths,'Kit set changed during verification'
    assert all(hashfile(p)==sha for p,sha in hashes.items()),'Source changed during verification'
    dump(WORK/'fit_report.json',result)
    print({k:result[k]for k in ['assembly_count','board_parts','channels','support_host_counts','neutral_board_pairs',
         'unsupported_parts','missing_card_or_spreader_contact','board_common_reports','gauge_blocks']})
    return 1 if loose or collisions or missing_interfaces or access else 0


if __name__=='__main__':
    raise SystemExit(run())
