"""Exploded views from actual power kit occurrences. No hand-edited meshes."""
import bpy,sys,math,hashlib,json
import numpy as np
from mathutils import Matrix, Vector
from pathlib import Path
root=Path(__file__).resolve().parents[3]
base=root/'artifacts/gorilla_v0_2/v10_1'
out=base/'power_work'
kit=base/'parts/power'
def digest(path):
    with open(path,'rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
idx=json.loads((kit/'index.json').read_text())
scene=next(s for s in bpy.data.scenes if s.name.startswith('01 '))
bpy.context.window.scene=scene
report=dict(module_sha256=digest(kit/'index.json'),stage_sha256=digest(bpy.data.filepath),
            script_sha256=digest(Path(__file__)),
            scope='Unpowered neutral packaging review of kit geometries only, simplified supplier envelopes. CAD colours with local roughness. External harness and connector support absent. Offsets for visibility only.',
            views={})
for o in scene.objects:
    if 'part_id'in o:o.hide_render=True
mats={}
def rgb(v):return (v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4)
def mat(r):
    key=r['finish']
    if key in mats:return mats[key]
    m=bpy.data.materials.new(name='kit_'+key);m.use_nodes=True
    p=next(n for n in m.node_tree.nodes if n.type=='BSDF_PRINCIPLED')
    p.inputs['Base Color'].default_value=tuple(rgb(v) for v in r['rgba'][:3])+(1.,)
    p.inputs['Roughness'].default_value=.34
    p.inputs['Metallic'].default_value=.55 if key in ('nickel','iron','aluminium','carbon') else .09
    mats[key]=m
    return m
def add(n,r):
    path=kit/(n+'.stl')
    assert digest(path)==r['h1']['stl_sha256']
    bpy.ops.wm.stl_import(filepath=str(path),global_scale=.001)
    o=bpy.context.active_object
    o.data.materials.append(mat(r))
    o.data.polygons.foreach_set('use_smooth',np.ones(len(o.data.polygons),dtype=bool))
    if hasattr(o.data,'set_sharp_from_angle'):o.data.set_sharp_from_angle(angle=math.radians(24))
    else:o.data.use_auto_smooth=True;o.data.auto_smooth_angle=math.radians(24)
    o['part_id']=n
    return o
objects={n:add(n,r)for n,r in idx['modules'].items()}
bpy.context.view_layer.update()
home={n:o.matrix_world.copy()for n,o in objects.items()}
def layer(n):
    if n.startswith('power_lid'):return 3
    if n.startswith(('power_power_mount_','power_protection_pcb','power_chopper_bank','power_disconnect_bank','power_isolator_land')):return 2
    if n.startswith(('power_upper_screw_','power_aux_sled','power_precharge_','power_energy_buffer','power_current_module')):return 1
    return 0
scene.render.use_stamp_filename=False
scene.render.use_stamp=False
scene.render.threads_mode='FIXED'
scene.render.threads=5
scene.render.resolution_percentage=100
scene.render.engine='CYCLES';scene.cycles.samples=16
scene.cycles.max_bounces=4;scene.cycles.adaptive_threshold=.026
cam=scene.camera
shots=[
 ('exploded','pelvis',(.0,-.004,1.278),(.85,1.,1.16),.425,900,1200,[0,120,125,240]),
 ('inside','pelvis',(.0,-.004,1.160),(.6,1.,2.85),.382,1024,940,[0,0,None,None]),
 ('service','pelvis',(.0,-.004,1.16),(.4,1.,2.85),.382,1024,940,[0,None,None,None]),
 ('logic','torso',(.0,-.006,1.696),(1.,.34,1.47),.285,1024,610,[0])]
for key,link,target,offset,width,w,h,move in shots:
    if '--'in sys.argv and key not in sys.argv[sys.argv.index('--')+1:]:continue
    shifts={}
    for n,o in objects.items():
        o.hide_render=True
        if idx['modules'][n]['link']!=link:continue
        dz=move[layer(n)]
        if dz is None:continue
        o.hide_render=False;shifts[n]=dz
        o.matrix_world=Matrix.Translation(Vector((0,0,dz*.001)))@home[n]
    v=Vector(target)
    cam.location=v+Vector(offset)
    cam.rotation_euler=(v-cam.location).to_track_quat('-Z','Y').to_euler()
    scene.render.resolution_x=w;scene.render.resolution_y=h
    cam.data.type='ORTHO'
    cam.data.ortho_scale=width*max(1,h/w)
    p=out/(key+'.png')
    scene.render.filepath=str(p)
    bpy.ops.render.render(write_still=True,scene=scene.name)
    report['views'][key]=dict(visible_dz_mm=shifts,eye_offset=list(offset),target_local_m=list(target),
                              width_m=width,sha256=digest(p))
    (out/'power_views.json').write_text(json.dumps(report,indent=2))
