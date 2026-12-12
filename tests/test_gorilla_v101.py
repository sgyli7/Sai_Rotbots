"""Refuse stale CAD, stale actuator identities, or an accidental training release."""
import hashlib
import importlib.util
import json
from pathlib import Path
import struct

import mujoco
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / 'robots/gorilla_v0_2'
FULL = MODEL / 'models/full/gorilla_v10_1'
CAD = MODEL / 'cad/exports/v10_1'
EV = MODEL / 'evidence/v10_1'
HW = MODEL / 'hardware/v10_1'


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def test_experimental_runtime_isolated_from_frame():
    spec = importlib.util.spec_from_file_location('distribution', ROOT / 'scripts/diagnostics/check_distribution.py')
    dist = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dist)
    masses = dist.check_gorilla_v101(ROOT)
    assert read(ROOT / 'robots/catalog.json')['robots']['gorilla_v0_2']['current_candidate'] == 'v10_frame'
    verify = read(HW / 'verification.json')
    master = read(HW / 'mci.json')
    assert not master['training_release'] and not master['hardware_release'] and not master['provisional']
    assert verify['mci_sha256'] == digest(HW / 'mci.json')
    assert verify['inventory']['original'] == 1030
    assert verify['inventory']['allowances'] == 417 and verify['rejected'] >= 20
    assert verify['max_energy_residual_J'] < 1e-8
    for key, total in zip(('light', 'nominal', 'heavy'), masses, strict=True):
        c = read(FULL / key / 'contract.json')
        assert c['cad_manifest_sha256'] == digest(CAD / 'manifest.json')
        assert c['ledger_sha256'] == verify['mci_sha256']
        model = mujoco.MjModel.from_xml_path(str(FULL / key / 'robot.xml'))
        assert abs(master['scenarios'][key]['mass_kg'] - total) < 1e-6
        assert np.all(model.body_mass[1:] > 0) and np.all(model.body_inertia[1:] > 0)
        assert not model.body_gravcomp.any()
        assert model.nmocap == 0
        spin = master['spin_increment_by_command_kg_m2']
        for k in ('knee_pitch_L', 'knee_pitch_R'):
            assert np.isclose(model.joint(k).armature[0], spin[k])
            assert np.isclose(spin[k], read(EV / 'inertia.json')['total_output_kgm2_per_knee'])
    assert read(EV / 'contact/limits_check.json')['rejected'] == 0


def test_source_and_counterexamples():
    manifest = read(CAD / 'manifest.json')
    step = read(EV / 'occt.json')
    assert step['source_sha256']['manifest.json'] == digest(CAD / 'manifest.json')
    assert step['all_pair_pass'] and step['aabb_candidate_pairs'] == step['common_completed']
    assert step['total_named_pairs'] == len(manifest['parts']) * (len(manifest['parts']) - 1) // 2
    assert step['threshold_mm3'] == .02
    master = read(HW / 'mci.json')
    assert {r['name'] for r in manifest['parts']} == set(master['part_body']) - set(master['reserve_ids'])
    assert read(EV / 'assembled_service.json')['static_and_swept_geometry_clear']
    assert any(p['both_inside'] for p in read(EV / 'rejected_shoulder_point.json')['cases'])
    assert not any(p['both_inside'] for p in read(EV / 'point_step.json')['cases'])
    motion = read(EV / 'motion/motion_summary.json')
    assert not motion['continuous_certification'] and not motion['sampled_assembly_error']
    assert motion['postures'] == 30
    assert motion['final_plant_hashes']['xml'] == digest(FULL / 'nominal/robot.xml')
    assert read(EV / 'contact/receipt.json')['batches_pass']
    assert not read(EV / 'contact/receipt.json')['approval_for_training']
    runs = read(EV / 'run/summary.json')
    assert not runs['ppo'] and not runs['physical_release'] and not runs['target_5mps_10s']


def test_visual_identity():
    info = read(FULL / 'preview.json')
    assert info['preview_sha256'] == digest(FULL / 'preview.glb')
    assert info['source_triangles'] > info['triangles'] and info['largest_component_bounds_delta_mm'] < .5
    with (FULL / 'preview.glb').open('rb') as f:
        magic, version, _, size, kind = struct.unpack('<4sIII4s', f.read(20))
        assert (magic, version, kind) == (b'glTF', 2, b'JSON')
        scene = json.loads(f.read(size))
    expected = {p['name'] for name in ('manifest', 'ink') for p in read(CAD / (name+'.json'))['parts']}
    assert {m['name'] for m in scene['meshes']} == expected
    assert len(expected) == read(EV / 'scene.json')['reopened']['placed'] == info['meshes']
    assert read(EV / 'scene.json')['source_manifest_sha256'] == digest(CAD / 'manifest.json')
    assert read(EV / 'contact/visual.json')['model_sha256'] == digest(FULL / 'nominal/robot.xml')
    assert read(EV / 'crosscheck.json')['max_swing_mass_matrix_err'] < 1e-5
