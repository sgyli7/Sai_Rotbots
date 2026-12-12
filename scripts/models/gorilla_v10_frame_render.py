"""Reopen the saved Blender file, verify aligned poses and render selected review views."""
import argparse,sys,bpy,json,hashlib
import numpy as np
from pathlib import Path
from mathutils import Vector

def audit(s,folder):
    rows={}
    for d in [folder,folder/'ink']:
        rows.update({p['name']:p for p in json.loads((d/'manifest.json').read_text())['parts']})
    named={o['part_id']:o for o in s.objects if 'part_id'in o}
    assert set(named)==set(rows)
    delta=0.;colour_err=0.
    for n,p in rows.items():
        ob=named[n]
        corner=np.array([list(ob.matrix_world @ Vector(x)) for x in ob.bound_box])*1000
        err=abs(np.array([corner.min(0),corner.max(0)])-p['bbox_mm']).max()
        delta=max(delta,float(err))
        assert err<.08,(n,err)
        rgba=ob.data.materials[0].diffuse_color
        target=np.array(p['rgba'][:3])
        target=np.where(target<=.04045,target/12.92,((target+.055)/1.055)**2.4)
        colour_err=max(colour_err,float(np.max(abs(np.array(rgba[:3])-target))))
    assert colour_err<.00005,colour_err
    return dict(placed=len(named),maximum_bounds_error_mm=delta,max_linear_rgb_error=colour_err)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--views',required=True)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--scale',type=float,default=1.)
    parser.add_argument('--samples',type=int,default=32)
    parser.add_argument('--check',action='store_true')
    a=parser.parse_args(sys.argv[sys.argv.index('--')+1:]);a.out.mkdir(exist_ok=True,parents=True)
    sc={int(s.name[:2]):s for s in bpy.data.scenes}
    for s in sc.values():s.view_layers[0].update()
    if a.check:
        root=Path(__file__).resolve().parents[2]/'artifacts/gorilla_v0_2/v10'
        report=dict(version=bpy.app.version_string,active=bpy.context.scene.name,scenes=[s.name for s in sc.values()],full=audit(sc[1],root/'frame_review/complete'),reference=audit(sc[10],root/'backplane/study/frame'))
        print('Audit',report,flush=True)
        (a.out/'scene_audit.json').write_text(json.dumps(report,indent=2))
    for ix in a.views.split(','):
        s=sc[int(ix)]
        name=s.name[:2]+'_'+s['view_id']
        s.render.resolution_percentage=100
        s.render.resolution_x=round(s.render.resolution_x*a.scale)
        s.render.resolution_y=round(s.render.resolution_y*a.scale)
        s.cycles.samples=a.samples
        s.render.filepath=str((a.out/(name+'.png')).resolve())
        bpy.ops.render.render(write_still=True,scene=s.name)
if __name__=='__main__':main()
