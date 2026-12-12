"""Audit V10 STEP surface proximity and palette independently of solid intersections.

All distances in mm. A graph edge is evidence of geometric proximity only.
The V9 threshold is 3.5. Every pair in that radius is tested, even inside a
connected component, so nearest-neighbor gaps are independent of edge order.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from itertools import combinations
import hashlib
import json
import math
import multiprocessing as mp
from pathlib import Path
import sys
import time

import build123d as bd
import numpy as np
from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Builder
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.TopAbs import TopAbs_FACE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS_Compound

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from sai_agent.gorilla_v02_cad.common import audit_zero_blue_materials

LIMIT = 3.5
FACES = []
BOUNDS = []


def faces(shape):
    ex = TopExp_Explorer(shape, TopAbs_FACE)
    while ex.More():
        yield ex.Current()
        ex.Next()


def bounds(i):
    boxes = []
    for face in FACES[i]:
        box = Bnd_Box()
        BRepBndLib.AddOptimal_s(face, box, False, True)
        boxes.append(box.Get())
    return np.array(boxes)


def surface(i, indices):
    group = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(group)
    for k in indices:
        builder.Add(group, FACES[i][k])
    return group


def measure(job):
    i, j, cutoff = job
    try:
        # Only faces whose conservative boxes can approach the opposite
        # surface within the cutoff are needed. Never report a box gap as
        # an actual distance, even if the pair is outside the graph.
        a, b = BOUNDS[i], BOUNDS[j]
        if math.isfinite(cutoff):
            aa = np.zeros(len(a), dtype=bool)
            bb = np.zeros(len(b), dtype=bool)
            for k in range(0, len(a), 128):
                block = a[k:k+128, None, :]
                near = np.ones((len(block), len(b)), dtype=bool)
                for axis in range(3):
                    near &= block[:, :, axis] <= b[:, axis+3] + cutoff
                    near &= block[:, :, axis+3] + cutoff >= b[:, axis]
                aa[k:k+128] = near.any(axis=1)
                bb |= near.any(axis=0)
            if not aa.any():
                return None
            left, right = np.flatnonzero(aa), np.flatnonzero(bb)
        else:
            left, right = range(len(a)), range(len(b))
        dist = BRepExtrema_DistShapeShape(surface(i, left), surface(j, right))
        if not dist.IsDone() or not dist.NbSolution() or not math.isfinite(dist.Value()):
            raise RuntimeError('No valid OCCT surface extrema')
        if dist.Value() > cutoff:
            return None
        return dict(gap_mm=dist.Value(), point_a_mm=dist.PointOnShape1(1).Coord(),
                    point_b_mm=dist.PointOnShape2(1).Coord())
    except Exception as exc:
        return {'error': repr(exc)}


def nearest_isolated(i):
    # No neighbor within LIMIT. Search beyond it using the best actual upper
    # bound, with exact surface evaluation of the first unrestricted pair.
    best, winner, errors = math.inf, None, []
    for j in np.argsort(GAPS[i]):
        if i == j:
            continue
        if GAPS[i, j] >= best:
            break
        result = measure((i, j, best))
        if result is None:
            continue
        if 'error' in result:
            errors.append(dict(part_a=NAMES[i], part_b=NAMES[j], **result))
        else:
            best = result['gap_mm']
            winner = dict(part_a=NAMES[i], part_b=NAMES[j], **result)
    return winner, errors


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def audit(folder, workers):
    global GAPS, NAMES
    start = time.monotonic()
    step, manifest = folder / 'gorilla_v10.step', folder / 'manifest.json'
    stamps = {p: p.stat().st_mtime_ns for p in (step, manifest)}
    hashes = {p.name: digest(p) for p in stamps}
    source = json.loads(manifest.read_text())
    assembly = bd.import_step(step)
    NAMES = [p.label for p in assembly.children]
    n = len(NAMES)
    rows = {r['name']: r for r in source['parts']}
    if (source['units'] != 'mm' or n != source['summary']['part_count']
            or not n or len(rows) != n or len(source['parts']) != n
            or set(NAMES) != set(rows) or not all(NAMES)):
        raise ValueError('STEP and manifest must contain identical unique named parts in mm')
    print(f'{n} named STEP parts read in {time.monotonic()-start:.1f}s', flush=True)
    colors = audit_zero_blue_materials(folder)
    mismatches, blue = [], []
    for part in assembly.children:
        expected = rows[part.label].get('rgba')
        actual = tuple(part.color) if part.color is not None else None
        if not actual or not expected or not np.allclose(actual[:3], expected[:3], atol=1e-5):
            mismatches.append(dict(name=part.label, step=actual, manifest=expected))
        if actual and actual[2] > actual[0]+.12 and actual[2] > actual[1]+.10:
            blue.append(dict(name=part.label, step=actual))
    colors.update(step_blue=blue, step_rgb_mismatches=mismatches,
                  step_zero_blue_pass=not blue and not mismatches)
    FACES[:] = [list(faces(p.wrapped)) for p in assembly.children]
    context = mp.get_context('fork')
    # Fork twice so the expensive native objects and all computed bounds are
    # shared by copy-on-write. No BRep serialization or repeated STEP imports.
    with ProcessPoolExecutor(workers, mp_context=context) as pool:
        BOUNDS[:] = list(pool.map(bounds, range(n)))
    lo = np.array([b[:, :3].min(axis=0) for b in BOUNDS])
    hi = np.array([b[:, 3:].max(axis=0) for b in BOUNDS])
    GAPS = np.linalg.norm(np.maximum(0., np.maximum(lo[:, None]-hi, lo-hi[:, None])), axis=2)
    jobs = [(i, j, LIMIT) for i, j in combinations(range(n), 2) if GAPS[i, j] <= LIMIT]
    jobs.sort(key=lambda t: len(FACES[t[0]])*len(FACES[t[1]]), reverse=True)
    print(f'{len(jobs)} box candidates after {time.monotonic()-start:.1f}s', flush=True)
    edges, errors, isolated = [], [], []
    parent = list(range(n))
    nearest = {}

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    with ProcessPoolExecutor(workers, mp_context=context) as pool:
        tasks = {pool.submit(measure, job): job for job in jobs}
        last = time.monotonic()
        for count, future in enumerate(as_completed(tasks), 1):
            if time.monotonic()-last > 15:
                print(f'{count}/{len(tasks)} candidate pairs checked', flush=True)
                last = time.monotonic()
            result = future.result()
            if result is None:
                continue
            i, j, _ = tasks[future]
            record = dict(part_a=NAMES[i], part_b=NAMES[j], **result)
            if 'error' in record:
                errors.append(record)
                continue
            edges.append(record)
            parent[root(i)] = root(j)
            for v, w in ((i, j), (j, i)):
                nearest[v] = min(nearest.get(v, (math.inf, '')), (record['gap_mm'], NAMES[w]))
        missing = [i for i in range(n) if i not in nearest]
        for i, (best, failures) in zip(missing, pool.map(nearest_isolated, missing)):
            errors.extend(failures)
            if best:
                isolated.append(best)
                nearest[i] = best['gap_mm'], best['part_b']
                if best['gap_mm'] <= LIMIT:
                    errors.append(dict(**best, error='Contradictory isolated-part result'))

    groups = defaultdict(list)
    for i, name in enumerate(NAMES):
        groups[root(i)].append(name)
    components = sorted(groups.values(), key=lambda c: (-len(c), c[0]))
    main = set(components[0])
    neighbors = []
    for i, name in enumerate(NAMES):
        gap, other = nearest.get(i, (None, None))
        neighbors.append(dict(name=name, nearest_neighbor_gap_mm=gap, neighbor=other,
                              link=rows[name]['link'], subassembly=rows[name]['subassembly']))
    neighbors.sort(key=lambda r: -(r['nearest_neighbor_gap_mm'] or 0.))
    if any(p.stat().st_mtime_ns != mtime for p, mtime in stamps.items()):
        raise RuntimeError('Inputs changed during audit')
    return dict(
        schema='gorilla_v10_step_connectivity_v1', source_sha256=hashes,
        method='OCCT face surface distances, no inference of mechanical fastening or interference',
        max_gap_mm=LIMIT, part_count=n, total_pairs=n*(n-1)//2, aabb_candidates=len(jobs),
        connected_component_count=len(components), component_sizes=list(map(len, components)),
        largest_component_size=len(main), components=components,
        disconnected_parts=[p for p in neighbors if p['name'] not in main],
        max_nearest_neighbor_gap_mm=neighbors[0]['nearest_neighbor_gap_mm'],
        nearest_neighbors=neighbors, edge_count=len(edges),
        edges=sorted(edges, key=lambda e: (e['part_a'], e['part_b'])),
        isolated_nearest_pairs=isolated, extrema_error_count=len(errors), extrema_errors=errors,
        connectivity_pass=len(components)==1 and not errors, zero_blue_audit=colors,
        zero_blue_pass=colors['zero_blue_pass'] and colors['step_zero_blue_pass'],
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
        result = audit(args.cad_dir, args.workers)
    except Exception as exc:
        args.out.write_text(json.dumps(dict(connectivity_pass=False, fatal_error=repr(exc))))
        raise
    args.out.write_text(json.dumps(result, indent=2, allow_nan=False))
    print({k: v for k, v in result.items() if not isinstance(v, (dict, list))})
    raise SystemExit(0 if result['connectivity_pass'] and result['zero_blue_pass'] else 1)
