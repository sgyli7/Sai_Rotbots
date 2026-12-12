"""Frame lighting, reviewed neutral dorsal assembly and 1:1 inspection detail."""
import bpy,sys,math,hashlib,json
import numpy as np
from mathutils import Matrix, Vector
from pathlib import Path
root=Path(__file__).resolve().parents[3]
base=root/'artifacts/gorilla_v0_2/v10_1'
out=base/'touch_work'; kit=base/'parts/touch';src=base/'revision_c/neutral'
def digest(path):
    with open(path,'rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
idx=json.loads((kit/'index.json').read_text())
man=json.loads((src/'manifest.json').read_text())
fix_mode='--fix' in sys.argv
fix=base/'parts/touch_fix'
fix_data=json.loads((fix/'index.json').read_text()) if fix_mode else {}
if fix_mode:
    assert fix_data['extra']['required_touch']==digest(kit/'index.json')
    idx['modules'].update(fix_data['modules'])
    out=out/'fixed'
    out.mkdir(exist_ok=True)
assert digest(src/'manifest.json')==idx['extra']['source_revision_c']
scene=next(s for s in bpy.data.scenes if s.name.startswith('01 '))
bpy.context.window.scene=scene
report=dict(module_sha256=digest(kit/'index.json'),stage_sha256=digest(bpy.data.filepath),
            script_sha256=digest(Path(__file__)),scope='Neutral exported occurrence meshes. Luminous UI is a static diagnostic preview, software shown separately.',views={})
if fix_mode:report['fix_sha256']=digest(fix/'index.json')
for o in scene.objects:
    if 'part_id'in o:o.hide_render=True
mats={}
def rgb(v):return (v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4)
def mat(r,n):
    key=r['finish']
    if key in mats:return mats[key]
    m=bpy.data.materials.new(name='kit_'+key);m.use_nodes=True
    p=next(n for n in m.node_tree.nodes if n.type=='BSDF_PRINCIPLED')
    color=tuple(rgb(v) for v in r['rgba'][:3])+(1.,)
    p.inputs['Base Color'].default_value=color
    p.inputs['Roughness'].default_value=.34
    p.inputs['Metallic'].default_value=.46 if key in ('nickel','iron','aluminium','carbon') else .09
    if key=='volt':
        p.inputs['Emission Color'].default_value=color
        p.inputs['Emission Strength'].default_value=.58
    mats[key]=m
    return m
def add(n,r):
    path=kit/(n+'.stl') if n in idx['modules'] else src/r['mesh_stl']
    if fix_mode and n in fix_data['modules']:path=fix/(n+'.stl')
    if n in idx['modules']:assert digest(path)==r['h1']['stl_sha256']
    bpy.ops.wm.stl_import(filepath=str(path),global_scale=.001)
    o=bpy.context.active_object
    o.data.materials.append(mat(r,n))
    o.data.polygons.foreach_set('use_smooth',np.ones(len(o.data.polygons),dtype=bool))
    if hasattr(o.data,'set_sharp_from_angle'):o.data.set_sharp_from_angle(angle=math.radians(24))
    else:o.data.use_auto_smooth=True;o.data.auto_smooth_angle=math.radians(24)
    o['part_id']=n
    return o
ret={r['name']:r for r in man['parts']if r['name'].startswith(('torso_dorsal_','torso_crown','torso_flank_bulkhead')) and r['name']not in idx['removed']}
ret.update(idx['modules'])
objects={n:add(n,r)for n,r in ret.items()}
bpy.context.view_layer.update()
scene.render.use_stamp_filename=False
scene.render.use_stamp=False
scene.render.threads_mode='FIXED'
scene.render.threads=5
scene.render.resolution_percentage=100
scene.render.engine='CYCLES';scene.cycles.samples=10
scene.cycles.max_bounces=4;scene.cycles.adaptive_threshold=.03
cam=scene.camera
def vec(sl):return Vector(sl)
axis=idx['extra'];normal=vec(axis['normal']);up=vec(axis['up']);center=vec(axis['center_mm'])*.001
shots=[
 ('touch_detail',center-up*.006,normal+vec((.16,.0,.13)),.182,960,700,True),
 ('touch_dorsal',center-up*.038,vec((.34,-1.,.04)),.597,1080,795,True),
 ('touch_inside',center-up*.016,-normal+vec((.38,0,.2)),.183,920,710,False)]
if fix_mode:
    shots.append(('touch_open',center-up*.044+normal*.037,normal+vec((1.45,0.,.20)),.390,975,915,False))
home={n:o.matrix_world.copy()for n,o in objects.items()}
for key,target,offset,width,w,h,body in shots:
    names=[]
    for n,o in objects.items():
        o.hide_render=not(body or n in idx['modules'])
        o.matrix_world=home[n]
        if fix_mode and not body:
            o.hide_render=(n not in idx['modules'] or n=='torso_dorsal_spine' or n.startswith(('torso_dorsal_hatch_screw_', 'touch_capture_washer_'))) if key=='touch_inside'else n not in idx['modules'] and n!='torso_dorsal_door_seal'
        if key=='touch_open':
            shift=0. if n in ('torso_dorsal_spine','torso_dorsal_door_seal')else .119 if n.startswith('torso_dorsal_hatch_screw_')else .099 if n.startswith('touch_capture_washer_')else .089
            o.matrix_world=Matrix.Translation(normal*shift)@home[n]
        if not o.hide_render:names.append(n)
    v=target
    cam.location=v+offset
    cam.rotation_euler=(v-cam.location).to_track_quat('-Z','Y').to_euler()
    scene.render.resolution_x=w;scene.render.resolution_y=h
    cam.data.type='ORTHO'
    cam.data.ortho_scale=width*max(1,h/w)
    p=out/(key+'.png')
    scene.render.filepath=str(p)
    bpy.ops.render.render(write_still=True,scene=scene.name)
    report['views'][key]=dict(names=names,eye_offset=list(offset),target_local_m=list(target),
                              width_m=width,sha256=digest(p))
    (out/'views.json').write_text(json.dumps(report,indent=2))
