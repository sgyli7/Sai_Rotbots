"""Subtract the actual placed Field meshes from the two front-core passages."""
from pathlib import Path
import numpy as np
import json,sys
import trimesh
import manifold3d as md
import gorilla_v10_flush_cooling as fc
from v101_kit import H,dump,hashfile
DEST=H/'front_route'
SRC=H/'field/verified'
def write(shape,transform,path):
    mesh=shape.to_mesh64()
    tr=trimesh.Trimesh(mesh.vert_properties[:,:3],mesh.tri_verts,process=False)
    tr.apply_transform(transform)
    tr.export(path)
def build():
    dest=DEST;dest.mkdir(exist_ok=True,parents=True)
    data=json.loads((SRC/'manifest.json').read_text())
    root=np.array(data['metadata']['stance']['world_transforms_mm']['root'])
    inv=np.linalg.inv(root)
    source=fc.passages()['upper']
    report={}
    for side,sign in (('R',1),('L',-1)):
        passage=source if sign>0 else source.mirror((1,0,0))
        lo,hi=np.asarray(passage.bounding_box()).reshape((2,3))
        solids=[];pins={};fallback=[]
        for r in data['parts']:
            v=trimesh.transform_points(trimesh.bounds.corners(np.array(r['bbox_mm'])),inv)
            if np.any(v.min(0)>hi+.1) or np.any(v.max(0)<lo-.1):continue
            f=SRC/r['mesh_stl'];pins[r['name']]=hashfile(f)
            tri=trimesh.load_mesh(f,process=False).apply_transform(inv)
            try:solids.append(fc.solid(tri))
            except ValueError:
                fallback.append(r['name'])
                a,b=tri.bounds;solids.append(fc.box(*(a-.01),*(b-a+.02)))
        air=md.Manifold.batch_boolean([passage,*solids],md.OpType.Subtract)
        assert air.status()==md.Error.NoError
        connected=max(air.decompose(),key=lambda g:g.volume())
        free=fc.measure(air,'upper',sign)
        through=fc.measure(connected,'upper',sign)
        plug=fc.box(100,-305,2000,165,1,190)
        blocked=air-(plug if sign==1 else plug.mirror((1,0,0)))
        stopped=fc.measure(max(blocked.decompose(),key=lambda g:g.volume()),'upper',sign)
        assert min(free.values())>1 and min(through.values())>1
        assert min(stopped['exit'],stopped['entry'])<.0001
        print(side,free,through['entry'],through['exit'],fallback,flush=True)
        # Render only the physical segment. The two exterior tracer extensions
        # are retained in the audit but clipped at the grille planes for display.
        before=fc.box(-110,-72,-155,220,180,310).rotate((0,0,-20)).translate((310,208,1889))
        tail=fc.rotate_x(fc.box(75,-515,1955,240,137,215),fc.UPPER)
        if sign<0:before=before.mirror((1,0,0));tail=tail.mirror((1,0,0))
        show=air-before-tail
        write(show,root,dest/f'flow_{side}.stl')
        write(air,root,dest/f'probe_{side}.stl')
        report[side]=dict(candidate_count=len(pins),inputs=pins,conservative_boxes=fallback,
            projected_air_volume_mm3=show.volume(),sections_mm2=free,same_component_sections_mm2=through,
            blocked_endpoints_mm2=[stopped['entry'],stopped['exit']],display_sha256=hashfile(dest/f'flow_{side}.stl'))
    dump(dest/'evidence.json',dict(source=hashfile(SRC/'manifest.json'),scope='World-mm free volume proxies. Through-path connectivity only; not CFD.',sides=report))
if __name__=='__main__':build()
