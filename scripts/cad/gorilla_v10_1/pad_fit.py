"""Pad-only as-fitted insert study on the released wrist seat. All dimensions in mm."""
from pathlib import Path
import numpy as np
import sys,json
import build123d as bd
from v101_kit import H,hashfile,props,bd,one,dump
from OCP.BRepTools import BRepTools
import trimesh
P=H/'pad_fit_work'
N='forearm_crate_hug_pad_'
B='forearm_outer_cortical_bone_'
F='forearm_service_bridge_'

def inputs(side):
    file=[d/(n+side+'.brep')for n,d in zip([N,B,F],[H/'revision_c/neutral/native',H/'parts/wrist_forearm',H/'parts/hatch_forearm_curve'])]
    assert {f.name:hashfile(f)for f in file}==json.loads((H/f'field/pad/{side}.json').read_text())['objects']
    return [one(bd.import_brep(f))for f in file]

def make(side,kind):
    pad,bone,cover=inputs(side)
    face=max(pad.faces(),key=lambda f:f.area)
    c=np.array(list(face.center()));normal=np.array(list(face.normal_at()))
    axis=np.array(list(max(face.edges(),key=lambda e:e.length).tangent_at()))
    if axis[2]<0:axis*=-1
    span=np.cross(axis,normal)
    def rect(du,dv,z):
        return bd.Wire.make_polygon([c+u*axis+v*span-normal*z for u,v in
            [(-du,-dv),(-du,dv),(du,dv),(du,-dv)]])
    if kind=='a':
        stock=one(pad.fuse(bd.Solid.extrude(face,tuple(-normal*38))))
    elif kind=='b':
        stock=one(bd.Solid.make_loft([rect(72.8,28.6,0),rect(74.2,30,1.4),rect(74.2,30,38)],ruled=True))
    elif kind=='c':
        stock=one(bd.Solid.make_loft([rect(72.8,28.6,0),rect(73.9,29.7,1.1),rect(73.9,29.7,4.0),rect(73.1,29,30)],ruled=True))
    elif kind in ('d','e','f'):
        # Preserve the complete external finish and edge rounding down to
        # 2.45 mm. The reverse side grows in the seating direction, without
        # carrying the old serrated back ridges over the open end lands.
        layer=bd.Solid.make_loft([rect(95,40,-2),rect(95,40,2.45)],ruled=True)
        cap=one(pad.intersect(layer))
        back=max(cap.faces(),key=lambda f: f.area if np.dot(tuple(f.normal_at()),-normal)>.99999 else -1.)
        assert back.area>8300
        stock=one(cap.fuse(bd.Solid.extrude(back,tuple(-normal*34))))
    assert stock.is_valid
    cut=stock.cut(bone)
    pieces=cut.solids()
    print(kind,side,[(s.is_valid,round(s.volume,2))for s in pieces],flush=True)
    obj=one(next(s for s in pieces if s.is_inside(tuple(c-normal))))
    if kind in ('e','f'):
        # The upper wrist-actuator seat leaves a small re-entrant crescent at
        # the elbow edge. Project its end section along the insertion vector
        # so the conformal backing clears the overhang during withdrawal.
        center=(590 if side=='R'else -590,-118.7171764418,1450.895880703)
        end=bd.Face(bd.Wire.make_circle(25.0,bd.Plane(origin=center,z_dir=(1,0,0))))
        release=bd.Solid.extrude(end,tuple(-normal*32))
        if kind=='f':release=release.translate(tuple(-normal*.001))
        obj=one(obj.cut(release))
    assert obj.is_valid
    dest=P/kind;dest.mkdir(exist_ok=True,parents=True)
    obj.label=N+side
    bd.export_brep(obj,dest/(obj.label+'.brep'))
    bd.export_step(obj,dest/(obj.label+'.step'))
    bd.export_stl(obj,dest/(obj.label+'.stl'),tolerance=.008,angular_tolerance=.055)
    mesh=trimesh.load(dest/(obj.label+'.stl'))
    if not mesh.is_volume:
        mesh.update_faces(mesh.unique_faces() & mesh.nondegenerate_faces())
        mesh.remove_unreferenced_vertices()
        assert mesh.is_volume
        mesh.export(dest/(obj.label+'.stl'))
        assert trimesh.load(dest/(obj.label+'.stl')).is_volume
    print('volume',mesh.is_volume,props(obj),'old',props(pad),flush=True)
if __name__=='__main__':make(sys.argv[1],sys.argv[2])
