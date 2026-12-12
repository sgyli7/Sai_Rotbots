"""Appearance, service body and CPU/GPU study must agree on one physical source."""
from pathlib import Path
import csv
import hashlib
import json
import re
import struct
import mujoco as mj
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
G = ROOT / 'robots/gorilla_v0_2'
D = G / 'design/v10_1'
C = G / 'cad/exports/v10_1_service'
E = G / 'evidence/v10_1_service'
M = G / 'models/full/gorilla_v10_1_service'
H = G / 'hardware/v10_1_service'


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    with path.open('rb') as f:
        start = f.read(130)
        if start.startswith(b'version https://git-lfs.github.com/spec/v1'):
            return start.splitlines()[1].decode().split('sha256:')[1]
        f.seek(0)
        return hashlib.file_digest(f, 'sha256').hexdigest()


def test_amber_scope():
    display = read(C / 'display.json')
    amber = read(C / 'amber.json')
    assert amber['metadata']['livery']['visual_parent'] == sha(C / 'display.json')
    assert display['metadata']['display_receipt']['attachment_sha256'] == sha(C / 'manifest.json')
    old = {r['name']: r for r in display['parts']}
    new = {r['name']: r for r in amber['parts']}
    changed = {n for n in old if old[n]!=new[n]}
    assert changed == {'torso_front_rad_bezel_R', 'torso_front_rad_bezel_L'}
    for n in changed:
        assert {k for k in old[n] if new[n][k]!=old[n][k]} == {'rgba', 'finish'}
        assert new[n]['rgba'] == new['torso_dorsal_inlet_ring_'+n[-1]]['rgba']
        assert bytes(round(c*255) for c in new[n]['rgba'][:3]).hex() == 'ffad14'
    assert len(amber['metadata']['display_receipt']['refinements']) == 17
    assert not any(n.startswith(('waist_front_stabilizer_strut','waist_rear_spine_strut',
                                 'wrist_ivory_spline_collar','dg_adapter')) for n in old)
    assert 'touch_active' in old and 'coolant_compute_plate' in old
    assert read(E / 'geometry/amber_views.json')['manifest'] == sha(C / 'amber.json')
    full = read(C / 'gorilla_service.json')
    lite = read(C / 'gorilla_service_light.json')
    assert full['source_sha256'] == sha(C / 'amber.json')
    assert full['sha256'] == sha(C / 'gorilla_service.glb') == lite['source_sha256']
    assert lite['preview_sha256'] == sha(C / 'gorilla_service_light.glb')
    assert lite['meshes'] == full['part_count'] == len(new)+4
    for side in 'LR':
        assert 'forearm_outer_cortical_bone_'+side in lite['unsimplified_surfaces']
        assert 'forearm_crate_hug_pad_'+side in lite['unsimplified_surfaces']
    for name in ('gorilla_service.glb','gorilla_service_light.glb'):
        with (C / name).open('rb') as stream:
            if (C/name).stat().st_size < 200:
                continue
            magic, version, length, size, kind = struct.unpack('<4sIII4s',stream.read(20))
            assert (magic,version,length,kind)==(b'glTF',2,(C/name).stat().st_size,b'JSON')
            scene=json.loads(stream.read(size))
            colors={node['name']:scene['materials'][node['primitives'][0]['material']]['pbrMetallicRoughness']['baseColorFactor'] for node in scene['meshes']}
            assert set(colors)==set(new)|{p['name']for p in read(C/'ink.json')['parts']}
            for side in 'RL':
                assert colors['torso_front_rad_bezel_'+side]==colors['torso_dorsal_inlet_ring_'+side]
                assert colors['torso_front_rad_bezel_'+side]!=colors['torso_inlet_vane_00_'+side]


def test_exchange_and_mounts():
    s=read(E/'geometry/verification.json')
    assert s['geometry_pass'] and s['labels_match'] and not s['issues']
    assert s['step_sha256']==sha(C/'gorilla_native.step')
    assert s['manifest_sha256']==sha(C/'amber.json')
    assert s['part_count']==1622 and s['excluded_count']==54
    assert s['max_volume_rel']<1e-5 and s['max_center_mm']<.03
    assert s['source_count']==len(read(C/'manifest.json')['parts'])==1676
    m=read(E/'contacts/summary.json')
    assert m['after']==sha(C/'manifest.json')
    assert m['expected_seats']==122 and not m['seat_gaps']
    assert m['angular_samples']==75210 and not m['unrestricted_clearance']
    assert m['angle_profiles']['corners']['new_hits']==52
    assert m['angle_profiles']['corners_all_8']['new_hits']==0
    assert not m['hardware_release']
    assert read(E/'thermal/debug.json')['connected']
    assert not read(E/'thermal/debug.json')['release']
    for side in 'RL':
        native=read(E/'service/pad'/f'{side}.json')
        assert native['counts']['overlap']==0 and native['counts']['gap']>0
        assert read(E/'service/pad/final.json')['gorilla_service_light.glb']['sides'][side]['pad_bone_mm3']<.02


def test_locked_service_plant():
    ledger=read(H/'rigid.json')
    assert ledger['source_manifest_sha256']==sha(C/'manifest.json')
    assert read(H/'verification.json')['runtime_receipts']['rigid.json']==sha(H/'rigid.json')
    assert not ledger['training_release'] and not ledger['hardware_release']
    with (H/'components.csv').open(encoding='utf-8-sig')as f:
        items=list(csv.DictReader(f))
    assert len(items)==2129 and len(set(p['name'] for p in items))==2129
    assert abs(sum(float(p['nominal_kg']) for p in items)-ledger['mass_kg'])<1e-6
    for case,folder in [('rigid',''),('rigid_dry','dry'),('rigid_light','light'),('rigid_heavy','heavy')]:
        info=read(H/(case+'.json'))
        model=mj.MjModel.from_xml_path(str(M/folder/'fixed_pose.xml'))
        data=mj.MjData(model)
        mj.mj_forward(model,data)
        assert np.isfinite(data.qacc).all()
        assert (model.nbody,model.nu,model.neq)==(50,26,10)
        assert model.nmocap==0 and not model.body_gravcomp.any()
        assert abs(sum(model.body_mass)-info['mass_kg'])<1e-6
        np.testing.assert_allclose(data.subtree_com[1]*1000,info['com_mm'],atol=1e-5)
        assert 'wrist_yaw_R' not in {model.joint(i).name for i in range(model.njnt)}
    assert read(M/'summary.json')['all_screen_pass'] and read(M/'cross_version.json')['passed']
    acceptance=read(E/'service/sailab.json')
    assert acceptance['standard_pass'] and acceptance['pressure_rejected_both']
    assert acceptance['n_unique_samples']==16000 and acceptance['n_accepted']==24
    assert not acceptance['training_release']


def test_review_local_links():
    for path in [D/'hands.html',D/'index.html',D/'console.html',D/'review_zh.md',
                 E/'contacts/README.md',E/'service/standing.md',M/'README.md',G/'README.md']:
        raw=path.read_text()
        refs=re.findall(r'(?:href|src)="(.*?)"',raw) if path.suffix=='.html' else re.findall(r'\]\(([^)]+)\)',raw)
        for ref in refs:
            if ref.startswith(('http:', 'https:', '#','data:')):continue
            assert (path.parent/ref.split('#')[0]).exists(),(path,ref)


def test_unqualified_option_is_separate():
    d=read(E/'thermal/option_delta.json')
    assert d['parent']==sha(C/'amber.json')
    assert d['trial']==sha(E/'thermal/option_manifest.json')
    assert len(d['changes'])==14
    assert 0.314 < d['estimated_kg_delta'] < 0.316
    glb=read(C/'gorilla_trial.json')
    assert glb['source_sha256']==d['trial']
    assert glb['sha256']==sha(C/'gorilla_trial.glb') and glb['part_count']==1690
    assert read(E/'thermal/front_step.json')['step']==sha(C/'front_bridge_trial.step')
    for s in 'RL':
        checks=read(E/'service/pad_trial'/f'{s}.json')
        assert checks['STEP']==sha(C/f'forearm_crate_hug_pad_{s}.step')
        assert checks['after']['contact']==2117
        positions=read(E/'service/pad_trial'/f'{s}_withdrawal.json')['poses']
        assert len(positions)==11
        assert all(not x['bone'] and not x['hatch'] for x in positions)
