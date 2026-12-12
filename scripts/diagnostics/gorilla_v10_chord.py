"""Tessellate tight curved returns on Gorilla V10 without shared mesh chords.

The OCCT surface geometry is unchanged. The triangulation cache on the input
shape is refreshed. Run sequentially for shapes sharing topology.
"""

import numpy as np
import trimesh
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepTools import BRepTools
from OCP.TopLoc import TopLoc_Location
from OCP.TopExp import TopExp
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
from OCP.TopTools import TopTools_IndexedMapOfShape
from OCP.TopoDS import TopoDS
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Plane
from collections import defaultdict


def triang(s, tol=0.10, angle=0.14):
    """Return an oriented mesh from a wrapped OCCT solid, mm and radians.

    Two faces can be connected by a tight loop, sharing boundary vertices
    but no diagonal. When tessellated independently they can accidentally
    reuse an interior chord. Retrace the curved surface at its UV midpoint
    and bisect both triangles of that face instead of removing triangles.
    """
    BRepTools.Clean_s(s, True)
    b = BRepMesh_IncrementalMesh(s, tol, False, angle, False)
    if not b.IsDone():
        raise RuntimeError("OCCT tessellation failed")
    fset = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(s, TopAbs_FACE, fset)
    tris = []
    ids = []
    params = []
    surfs = {}
    for i in range(1, fset.Extent() + 1):
        f = TopoDS.Face_s(fset.FindKey(i))
        loc = TopLoc_Location()
        t = BRep_Tool.Triangulation_s(f, loc)
        if t is None:
            raise ValueError(f"empty face {i}")
        uv = np.array([t.UVNode(j + 1).Coord() for j in range(t.NbNodes())])
        v = np.array(
            [t.Node(j + 1).Transformed(loc.Transformation()).Coord() for j in range(t.NbNodes())]
        )
        faces = np.array([t.Triangle(j + 1).Get() for j in range(t.NbTriangles())]) - 1
        if f.Orientation() == TopAbs_REVERSED:
            faces = faces[:, ::-1]
        tris.append(v[faces])
        ids.extend([i] * len(faces))
        params.append(uv[faces])
        surfs[i] = BRepAdaptor_Surface(f)
    coords = np.vstack(tris)
    params = np.vstack(params)
    v, f = np.unique(coords.reshape(-1, 3), axis=0, return_inverse=True)
    f = f.reshape(-1, 3)
    # The same two endpoints can define different internal diagonals on two
    # adjacent surfaces. Discretise the curved one in its native parameters.
    edges = defaultdict(list)
    for k, face in enumerate(f):
        for j in range(3):
            edges[tuple(sorted([face[j], face[(j + 1) % 3]]))].append((k, j))
    mid = {}
    moves = []

    for e, segments in edges.items():
        if len(segments) <= 2:
            continue
        byface = defaultdict(list)
        for k, j in segments:
            byface[ids[k]].append((k, j))
        candidates = []
        for fid, occ in byface.items():
            sf = surfs[fid]
            if len(occ) != 2 or sf.GetType() == GeomAbs_Plane:
                continue
            k, j = occ[0]
            uv = (params[k, j] + params[k, (j + 1) % 3]) * 0.5
            point = np.array(sf.Value(*uv).Coord())
            dev = np.linalg.norm(point - v[list(e)].mean(0))
            candidates.append((dev, fid, point))
        if candidates:
            dev, fid, pt = max(candidates, key=lambda c: c[0])
            if dev > tol or not np.isfinite(dev):
                raise ValueError(f"Bad chord displacement on face {fid}: {dev} mm")
            mid[fid, e] = len(v) + len(moves)
            moves.append(pt)

        else:
            raise ValueError(f"Shared edge {e} has no interior curved-face chord")
    out = []
    for k, face in enumerate(f):
        a, b, c = face
        m = [mid.get((ids[k], tuple(sorted((face[j], face[(j + 1) % 3]))))) for j in range(3)]
        if all(e is None for e in m):
            out.append(face)
            continue
        # successive edge bisection; keep source face orientation
        pp = [(a, b, c)]
        for i, node in enumerate(m):
            if node is None:
                continue
            updated = []
            for tr in pp:
                if face[i] in tr and face[(i + 1) % 3] in tr:
                    j = tr.index(face[i])
                    aa, bb, cc = [tr[(j + h) % 3] for h in range(3)]
                    if bb != face[(i + 1) % 3]:
                        raise ValueError("Inconsistent source winding")
                    updated.extend([(aa, node, cc), (node, bb, cc)])
                else:
                    updated.append(tr)
            pp = updated
        out.extend(pp)
    mesh = trimesh.Trimesh(
        np.vstack((v, np.array(moves).reshape(-1, 3))), np.asarray(out), process=False
    )
    if not mesh.is_volume or not mesh.nondegenerate_faces().all() or not mesh.unique_faces().all():
        raise ValueError("Tessellation does not form a closed oriented volume")
    return mesh
