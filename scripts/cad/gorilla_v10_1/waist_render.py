"""Comparison of registered Field and Field + integral waist, identical posed cameras."""
import bpy,sys,math,hashlib,json
import numpy as np
from mathutils import Matrix, Vector
from pathlib import Path
base=Path(__file__).resolve().parents[3]/'artifacts/gorilla_v0_2/v10_1'
out=base/'waist_work';kit=base/'parts/waist_fit';src=base/'field/posed'
def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
idx=json.loads((kit/'index.json').read_text())
man=json.loads((src/'manifest.json').read_text())
caps=base/'parts/waist_caps'
capix=json.loads((caps/'index.json').read_text())
idx['modules'].update(capix['modules'])
section='torso_flank_bulkhead_frame_section'
assert digest(src/'manifest.json')==idx['extra']['field']
scene=next(s for s in bpy.data.scenes if s.name.startswith('01 '))
bpy.context.window.scene=scene
report=dict(module_sha256=digest(kit/'index.json'),stage_sha256=digest(bpy.data.filepath),
            script_sha256=digest(Path(__file__)),scope='Neutral exported occurrence meshes on field root transform. Torso and waist only, upper and lower bodies out of shot.',views={})
report.update(caps=digest(caps/'index.json'),section=digest(out/'cheek_section.stl'),section_note='Saddle and old_rods show actual bulkhead cheeks cropped with an OCCT window [-84.05,84.05] x [-67,7] x [1509,1569].')
for o in scene.objects:
    if 'part_id'in o:o.hide_render=True
mats={}
def rgb(v):return (v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4)
def mat(r):
    key=r['finish']
    if key in mats:return mats[key]
    m=bpy.data.materials.new(name='kit_'+key);m.use_nodes=True
    p=next(n for n in m.node_tree.nodes if n.type=='BSDF_PRINCIPLED')
    color=tuple(rgb(v) for v in r['rgba'][:3])+(1.,)
    p.inputs['Base Color'].default_value=color
    p.inputs['Roughness'].default_value=.31
    p.inputs['Metallic'].default_value=.49 if key in ('nickel','iron','aluminium','carbon','flint') else .09
    mats[key]=m
    return m
rt=np.array(man['metadata']['stance']['world_transforms_mm']['root'])
rt[:3,3]*=.001
tf=Matrix(rt)
def add(n,r,new):
    path=kit/(n+'.stl') if new else src/r['mesh_stl']
    if n in capix['modules'] and new:path=caps/(n+'.stl')
    if n==section:path=out/'cheek_section.stl'
    elif new:assert digest(path)==r['h1']['stl_sha256']
    bpy.ops.wm.stl_import(filepath=str(path),global_scale=.001)
    o=bpy.context.active_object
    o.data.materials.append(mat(r))
    o.data.polygons.foreach_set('use_smooth',np.ones(len(o.data.polygons),dtype=bool))
    if hasattr(o.data,'set_sharp_from_angle'):o.data.set_sharp_from_angle(angle=math.radians(24))
    else:o.data.use_auto_smooth=True;o.data.auto_smooth_angle=math.radians(24)
    if new:o.matrix_world=tf@o.matrix_world
    o['part_id']=n
    return o
def near(r):
    a,b=np.array(r['bbox_mm'])
    return (np.maximum(a,[-230,-450,1170])<=np.minimum(b,[230,450,1570])).all()
ret={r['name']:r for r in man['parts']if near(r) and r['link']in ('pelvis','waist_intermediate','torso')}
old={n:add(n,r,False)for n,r in ret.items()}
fresh={n:add(n,r,True)for n,r in idx['modules'].items()}
active={n:o for n,o in old.items()if n not in idx['removed']};active.update(fresh)
cheeks=add(section,ret['torso_flank_bulkhead_frame'],True)
bpy.context.view_layer.update()
scene.render.use_stamp_filename=False
scene.render.use_stamp=False
scene.render.threads_mode='FIXED'
scene.render.threads=5
scene.render.resolution_percentage=100
scene.render.engine='CYCLES';scene.cycles.samples=10
scene.cycles.max_bounces=4;scene.cycles.adaptive_threshold=.03
cam=scene.camera
center=tf@Vector((0,-.030,1.485))
just={n:o for n,o in active.items()if n.startswith(('waist_','rotary_waist_'))}
just_old={n:o for n,o in old.items()if n.startswith(('waist_','rotary_waist_'))}
just[section]=cheeks
just_old[section]=cheeks
shots=[
 ('saddle',center,(.63,1.,.51),.315,900,676,just),
 ('after',center,(.37,1.,-.1),.603,980,575,active),
 ('before',center,(.37,1.,-.1),.603,980,575,old),
 ('posterior',center,(.44,-1.,-.08),.599,980,575,active),
 ('old_rods',center,(.63,1.,.51),.370,900,676,just_old)]
for key,v,offset,width,w,h,objs in shots:
    for o in [*old.values(),*fresh.values(),cheeks]:o.hide_render=True
    for o in objs.values():o.hide_render=False
    cam.location=v+Vector(offset)
    cam.rotation_euler=(v-cam.location).to_track_quat('-Z','Y').to_euler()
    scene.render.resolution_x=w;scene.render.resolution_y=h
    cam.data.type='ORTHO'
    cam.data.ortho_scale=width
    p=out/(key+'.png')
    scene.render.filepath=str(p)
    bpy.ops.render.render(write_still=True,scene=scene.name)
    report['views'][key]=dict(names=list(objs),eye_offset=list(offset),target_local_m=list(v),
                              width_m=width,sha256=digest(p))
    (out/'views.json').write_text(json.dumps(report,indent=2))
