"""Public Frame files, visual-only contract and dimensional inspection evidence."""
import csv
import hashlib
import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ROBOT = ROOT / 'robots/gorilla_v0_2'
RECORD = ROBOT / 'evidence/v10_frame'
CAD = ROBOT / 'cad/exports/v10_frame'
PREVIEW = ROBOT / 'models/full/v10_frame'
SPEC = importlib.util.spec_from_file_location('frame_dist', ROOT / 'scripts/diagnostics/check_distribution.py')
CHECKER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECKER)


def read(path):
    return json.loads(path.read_bytes())


def test_frame_visual_bundle():
    scene = CHECKER.check_gorilla_frame_preview(ROOT)
    with (RECORD / 'parts.csv').open(encoding='utf-8', newline='') as f:
        parts = list(csv.DictReader(f))
    names = {p['name'] for p in parts}
    assert len(names) == len(parts) == 1030
    assert {m['name'] for m in scene['meshes']} == names | {
        'ink_key', 'ink_unit_10', 'ink_gorilla', 'ink_gorilla_rear'
    }
    assert sum(p['representation'] == 'supplier_step' for p in parts) == 8
    for side in ['L', 'R']:
        assert sum(name.startswith('pack_p50b_') and name.endswith('_' + side)
                   for name in names) == 78


def test_frame_assets_match_inspection():
    info = read(RECORD / 'verification.json')
    files = info['assets']
    for relative, expected in files.items():
        path = ROBOT / relative
        assert path.resolve().is_relative_to(ROBOT.resolve())
        if path.stat().st_size < 200 and path.suffix in {'.blend', '.glb', '.step'}:
            # A checkout without smudge still binds the exact remote object and size.
            assert relative.startswith('cad/')
            assert path.read_text().splitlines() == [
                'version https://git-lfs.github.com/spec/v1',
                'oid sha256:' + expected['sha256'], f"size {expected['bytes']}"
            ]
        else:
            assert path.stat().st_size == expected['bytes'], relative
            with path.open('rb') as f:
                assert hashlib.file_digest(f, 'sha256').hexdigest() == expected['sha256'], relative
    assert files['cad/exports/v10_frame/gorilla_frame.glb']['sha256'] == read(
        PREVIEW / 'preview.json')['source_sha256']
    occt = read(RECORD / 'occt.json')
    assert set(occt['source_sha256']) == {'gorilla_frame.step', 'manifest.json'}
    for name, sha in occt['source_sha256'].items():
        assert files['cad/exports/v10_frame/' + name]['sha256'] == sha
    assert occt['all_pair_pass'] and occt['common_completed'] == occt['aabb_candidate_pairs']
    assert occt['total_named_pairs'] == 1030 * 1029 // 2 and occt['threshold_mm3'] == 0.02
    assert not occt['kernel_errors'] and not occt['unexpected_overlaps']
    assert {row['name'] for row in occt['parts']} == {
        part['name'] for part in read(CAD / 'manifest.json')['parts']
    }
    assert len(info['blender_readback']['scenes']) == 11
    # Keep the unresolved service conflict visible alongside the positive static check.
    assert info['service_study']['cases']['pack']['first_hit_mm'] == 4
