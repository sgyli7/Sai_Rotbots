"""Audit a posed Gorilla V10 STEP against its manifest on Linux.

Read once, fork the immutable placed BReps, then schedule expensive pairs first.
No symmetry assumptions, link exclusions, nominal allowances or mesh shortcuts.
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
from itertools import combinations
import json
import math
import multiprocessing as mp
from pathlib import Path
import time

import build123d as bd
from OCP.Bnd import Bnd_Box
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_SOLID, TopAbs_FACE
from OCP.TopExp import TopExp_Explorer
from OCP.TopTools import TopTools_ListOfShape


SHAPES = []
THRESHOLD = 0.02


def leaves(shape, kind):
    explorer = TopExp_Explorer(shape, kind)
    while explorer.More():
        yield explorer.Current()
        explorer.Next()


def properties(shape, *, adaptive=False):
    props = GProp_GProps()
    if adaptive:
        BRepGProp.VolumeProperties_s(shape, props, 1.e-8)
    else:
        BRepGProp.VolumeProperties_s(shape, props)
    if not math.isfinite(props.Mass()):
        raise ArithmeticError('Non-finite volume')
    return props


def inspect_part(index):
    shape = SHAPES[index]
    # Even on a kernel failure, fall back to testing every pair for this part.
    result = dict(valid=False, solid_count=0, bbox=None, faces=0)
    try:
        box = Bnd_Box()
        BRepBndLib.AddOptimal_s(shape, box, False, True)
        result['bbox'] = box.Get()
        solids = list(leaves(shape, TopAbs_SOLID))
        result['solid_count'] = len(solids)
        result['faces'] = sum(1 for _ in leaves(shape, TopAbs_FACE))
        result['volume_mm3'] = properties(shape, adaptive=True).Mass()
        result['valid'] = (len(solids) == 1 and result['volume_mm3'] > 0
                           and BRepCheck_Analyzer(shape).IsValid())
    except Exception as exc:
        result['error'] = repr(exc)
    return result


def candidate(a, b):
    # Closed intervals include face contacts. Never round the imported bounds.
    return a is None or b is None or all(
        a[k] <= b[k+3] and b[k] <= a[k+3] for k in range(3)
    )


def common(pair):
    i, j = pair
    try:
        args, tools = TopTools_ListOfShape(), TopTools_ListOfShape()
        args.Append(SHAPES[i])
        tools.Append(SHAPES[j])
        op = BRepAlgoAPI_Common()
        op.SetArguments(args)
        op.SetTools(tools)
        op.SetNonDestructive(True)
        op.SetRunParallel(False)
        op.SetToFillHistory(False)
        op.Build()
        if not op.IsDone() or op.Shape().IsNull():
            raise RuntimeError('Common failed or returned a null shape')
        # Preserve every sign. Oppositely oriented fragments cannot cancel.
        pieces = [properties(s) for s in leaves(op.Shape(), TopAbs_SOLID)]
        if not pieces:
            return {}
        positive = sum(max(0., p.Mass()) for p in pieces)
        negative = [p.Mass() for p in pieces if p.Mass() < 0]
        record = {'common_mm3': positive}
        if positive:
            record['overlap_com_mm'] = [
                sum(p.Mass()*p.CentreOfMass().Coord()[k] for p in pieces
                    if p.Mass() > 0)/positive for k in range(3)
            ]
        if negative:
            record['negative_fragments_mm3'] = negative
        if not BRepCheck_Analyzer(op.Shape()).IsValid():
            record['error'] = 'Invalid intersection geometry'
        return record
    except Exception as exc:
        return {'error': repr(exc)}


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def run(cad, workers):
    start = time.monotonic()
    manifest = cad / 'manifest.json'
    step_name = json.loads(manifest.read_text()).get('step_file', 'gorilla_v10.step')
    if not step_name.endswith('.step') or Path(step_name).name != step_name:
        raise ValueError('Expected STEP filename in the CAD directory')
    step = cad / step_name
    if step.stat().st_size < 200:
        raise ValueError('Download the source with git lfs pull before running the audit')
    stamps = {p: p.stat() for p in (step, manifest)}
    hashes = {p.name: digest(p) for p in stamps}
    source = json.loads(manifest.read_text())
    rows = {r['name']: r for r in source['parts']}
    assembly = bd.import_step(step)
    names = [p.label for p in assembly.children]
    SHAPES[:] = [p.wrapped for p in assembly.children]
    n = len(names)
    issues = []
    if not n or Counter(names) != Counter(r['name'] for r in source['parts']):
        issues.append('Manifest/STEP label mismatch')
    if len(rows) != len(source['parts']) or not all(names):
        issues.append('Missing or duplicated part names')
    if n != source['summary']['part_count'] or source['units'] != 'mm':
        issues.append('Manifest count or units mismatch')
    print(f'{n} STEP children loaded in {time.monotonic()-start:.1f}s', flush=True)
    records, errors = [], []
    with ProcessPoolExecutor(workers, mp_context=mp.get_context('fork')) as pool:
        parts = list(pool.map(inspect_part, range(n)))
        pairs = [(i, j) for i, j in combinations(range(n), 2)
                 if candidate(parts[i]['bbox'], parts[j]['bbox'])]
        pairs.sort(key=lambda ij: parts[ij[0]]['faces'] * parts[ij[1]]['faces'], reverse=True)
        print(f'{len(pairs)} AABB candidates, {workers} workers', flush=True)
        pending = {pool.submit(common, pair): pair for pair in pairs}
        last = time.monotonic()
        for done, task in enumerate(as_completed(pending), 1):
            i, j = pending[task]
            result = task.result()
            if result:
                result.update(part_a=names[i], part_b=names[j])
                records.append(result)
                if 'error' in result:
                    errors.append(result)
                if (result.get('common_mm3', 0) > THRESHOLD or 'error' in result
                        or 'negative_fragments_mm3' in result):
                    print(result, flush=True)
            now = time.monotonic()
            if now - last >= 15:
                print(f'Common {done}/{len(pairs)}, {now-start:.1f}s elapsed', flush=True)
                last = now

    for name, p in zip(names, parts):
        p['name'] = name
        if 'error' in p:
            errors.append({'name': name, 'error': p['error']})
        if name not in rows or 'volume_mm3' not in p:
            continue
        row = rows[name]
        rho = source['materials'][row['material']]['density_kg_m3']
        mass = p['volume_mm3'] * rho * 1e-9
        dv, dm = p['volume_mm3']-row['volume_mm3'], mass-row['mass_kg']
        p.update(mass_kg=mass, volume_delta_mm3=dv, mass_delta_kg=dm)
        # Compare with explicit decimal rounding plus 10 ppm STEP integration budget.
        if (rho <= 0 or abs(dv) > .005001 + abs(p['volume_mm3'])*1e-5
                or abs(dm) > .000005001 + abs(mass)*1e-5):
            issues.append(f'Volume or mass discrepancy: {name}')
    mass = sum(p.get('mass_kg', 0.) for p in parts)
    if abs(mass-source['summary']['total_mass_kg']) > .00005001 + abs(mass)*1e-5:
        issues.append('Total mass discrepancy')
    if any((p.stat().st_mtime_ns, p.stat().st_size) != (s.st_mtime_ns, s.st_size)
           for p, s in stamps.items()):
        issues.append('Source changed during audit')
    records.sort(key=lambda r: (-r.get('common_mm3', 0), r['part_a'], r['part_b']))
    overlaps = [r for r in records if r.get('common_mm3', 0) > THRESHOLD]
    negatives = [r for r in records if 'negative_fragments_mm3' in r]
    invalid = [p['name'] for p in parts if not p['valid']]
    return dict(
        schema='gorilla_v10_step_occt_v1', source_sha256=hashes, workers=workers,
        named_part_count=n, native_solid_leaf_count=sum(p['solid_count'] for p in parts),
        invalid_parts=invalid, manifest_issues=issues, parts=parts,
        step_mass_kg=mass, manifest_mass_kg=source['summary']['total_mass_kg'],
        total_named_pairs=n*(n-1)//2, aabb_candidate_pairs=len(pairs),
        common_completed=len(pending), threshold_mm3=THRESHOLD,
        unexpected_overlap_count=len(overlaps), unexpected_overlaps=overlaps,
        other_common_results=[r for r in records if r.get('common_mm3', 0) <= THRESHOLD],
        negative_common_count=len(negatives), negative_commons=negatives,
        negative_parts=[p['name'] for p in parts if p.get('volume_mm3', 0) < 0],
        kernel_error_count=len(errors), kernel_errors=errors,
        all_pair_pass=not (invalid or issues or errors or negatives or overlaps),
        elapsed_s=time.monotonic()-start,
    )


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cad-dir', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--workers', type=int, default=8)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    try:
        audit = run(args.cad_dir, args.workers)
    except Exception as exc:
        args.out.write_text(json.dumps({'all_pair_pass': False, 'fatal_error': repr(exc)}))
        raise
    args.out.write_text(json.dumps(audit, indent=2, allow_nan=False))
    print({k: v for k, v in audit.items() if not isinstance(v, (list, dict))})
    raise SystemExit(0 if audit['all_pair_pass'] else 1)
