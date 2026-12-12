"""Render service poses from registered STL occurrences with the original Frame light rig."""
import bpy,sys,math,hashlib,json
import numpy as np
from mathutils import Matrix, Vector
from pathlib import Path
root=Path(__file__).resolve().parents[3]
base=root/'artifacts/gorilla_v0_2/v10/frame_review/complete'
out=root/'artifacts/gorilla_v0_2/v10_1/pelvis_work'
kit=out.parent/'parts/pelvis'
placed='--placed' in sys.argv
if placed:
    source_dir=Path(sys.argv[sys.argv.index('--placed')+1])
    out=out/'placed'
    out.mkdir(exist_ok=True)
if '--trial'in sys.argv:
    out=out/('swept_c' if '--centre'in sys.argv else 'swept')
    kit=out
def digest(path):
    with open(path,'rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
idx=json.loads((kit/'index.json').read_text())
man=json.loads((base/'manifest.json').read_text())
scene=next(s for s in bpy.data.scenes if s.name.startswith('01 '))
bpy.context.window.scene=scene
tf=np.array(man['metadata']['stance']['world_transforms_mm']['root'])
tf[:3,3]*=.001
tf=Matrix(tf)
report=dict(module_sha256=digest(kit/'index.json'),stage_sha256=digest(bpy.data.filepath),parent_sha256=digest(base/'manifest.json'),scope='Factory Frame rig and untouched parent meshes, with pelvic kit swap. Only pelvis displayed. Service poses demonstrate geometry, support fixture solids are separate and hidden.',views={})
assert scene['source_sha256']==report['parent_sha256']
old={obj['part_id']:obj for obj in scene.objects if 'part_id'in obj}
def add(n,r):
    path=kit/(n+'.stl')
    assert digest(path)==r['h1']['stl_sha256']
    bpy.ops.wm.stl_import(filepath=str(path),global_scale=.001)
    o=bpy.context.active_object
    source=old.get(n) or old['pelvis_tray_bolt_aft_R']
    o.data.materials.append(source.data.materials[0])
    o.data.polygons.foreach_set('use_smooth',np.ones(len(o.data.polygons),dtype=bool))
    if hasattr(o.data,'set_sharp_from_angle'):o.data.set_sharp_from_angle(angle=math.radians(24))
    else:o.data.use_auto_smooth=True;o.data.auto_smooth_angle=math.radians(24)
    o.matrix_world=tf@o.matrix_world
    o['part_id']=n
    return o
def belongs(n):
    return n.startswith(('pelvis_','pelvic_','pack_','hip_yaw_drum_','hip_yaw_top_cap_','waist_'))
original={n:o for n,o in old.items() if belongs(n)}
new={n:add(n,r)for n,r in idx['modules'].items()}
active={n:o for n,o in original.items()if n not in idx['removed']};active.update(new)
if placed:
    # Keep only the parent light rig and finishes. Geometry is already in
    # placed coordinates and comes from the current assembly mesh files.
    doc=json.loads((source_dir/'manifest.json').read_text())
    assert doc['metadata']['hardware']['pelvis']['source']==report['module_sha256']
    report.update(scope='Posed assembly geometry in mm. Pelvis, both drawers and lower power case. Inspection views omit all other subassemblies and temporary service fixtures. Exploded retention hardware for orientation.',posed_sha256=digest(source_dir/'manifest.json'),posed_meshes={})
    tf=np.array(doc['metadata']['stance']['world_transforms_mm']['root'])
    tf[:3,3]*=.001
    tf=Matrix(tf)
    finishes={p['finish']:old[p['name']].data.materials[0]for p in man['parts']if p['name'] in old}
    active={}
    for row in doc['parts']:
        if row['subassembly'] not in ('pelvis_energy','pelvic_energy','pelvis_monocoque'):continue
        n=row['name']
        path=source_dir/row['mesh_stl']
        report['posed_meshes'][n]=digest(path)
        raw=path.read_bytes()
        count=int.from_bytes(raw[80:84],'little')
        assert len(raw)==84+50*count,n
        flat=np.ndarray((count,3,3),'<f4',buffer=raw,offset=96,strides=(50,12,4)).reshape(-1,3)
        assert np.max(abs(np.array([flat.min(axis=0),flat.max(axis=0)])-np.array(row['bbox_mm'])))<.01,n
        verts,indices=np.unique(flat,axis=0,return_inverse=True)
        mesh=bpy.data.meshes.new(n)
        mesh.from_pydata((verts*.001).tolist(),[],indices.reshape((-1,3)).tolist())
        mesh.update()
        mesh.polygons.foreach_set('use_smooth',np.ones(len(mesh.polygons),dtype=bool))
        if hasattr(mesh,'set_sharp_from_angle'):mesh.set_sharp_from_angle(angle=math.radians(24))
        else:mesh.use_auto_smooth=True;mesh.auto_smooth_angle=math.radians(24)
        finish=row['finish']
        if finish not in finishes:
            mat=finishes['alloy'].copy()
            color=tuple((u/12.92 if u<.04045 else ((u+.055)/1.055)**2.4)for u in row['rgba'][:3])+(1.,)
            for node in mat.node_tree.nodes:
                if node.type=='BSDF_PRINCIPLED':node.inputs['Base Color'].default_value=color
            finishes[finish]=mat
        mesh.materials.append(finishes[finish])
        obj=bpy.data.objects.new(n,mesh)
        obj['part_id']=n
        scene.collection.objects.link(obj)
        active[n]=obj
    assert all(n in active for n in idx['modules'])
    assert len([n for n in active if n.startswith('pack_')])==198
bpy.context.view_layer.update()
for o in [*old.values(),*new.values()]:o.hide_render=True
home={o:o.matrix_world.copy()for o in [*original.values(),*new.values(),*active.values()]}
panel=set(idx['extra']['removable_group'])
bolts={n for n in active if n.startswith(('pelvis_release_low_','pelvis_release_high_'))}
scene.render.use_stamp_filename=False
scene.render.use_stamp=False
scene.render.threads_mode='FIXED'
scene.render.threads=5
scene.render.resolution_percentage=100
scene.render.resolution_y=720;scene.render.resolution_x=1024
scene.render.engine='CYCLES';scene.cycles.samples=12
scene.cycles.max_bounces=3;scene.cycles.adaptive_threshold=.026
cam=scene.camera
shots=[
 ('previous',(.0,-.071,1.255),(.26,-1.,.10),.484,original,0,0),
 ('closed',(.0,-.071,1.255),(.26,-1.,.10),.484,active,0,0),
 ('release',(.0,-.16,1.26),(.80,-1.,.34),.566,active,185,0),
 ('drawer',(.02,-.20,1.25),(.78,-1.,.52),.585,active,None,326),
 ('top',(.0,-.16,1.28),(.42,-1.,.75),.68,active,None,480),
]
if placed:
    hidden_prefixes=('pack_lid','pack_sense','pack_barrier','pack_cover','pack_terminal','pack_top_runner','pack_locator_crown')
    cutaway={n:o for n,o in active.items()if not (n.endswith('_R') and n.startswith(hidden_prefixes))}
    report['cutaway']=dict(omitted=sorted(set(active)-set(cutaway)),
                           meaning='One drawer at 480 mm. Top stack omitted to show cell positions. Not a disassembly sequence or live pack.')
    shots=[
        ('closed',(.0,-.061,1.255),(.25,-1.,.04),.553,active,0,0),
        ('release',(.0,-.168,1.25),(.95,-1.,.30),.705,active,185,0),
        ('drawer',(.02,-.23,1.248),(.94,-1.,.46),.762,active,None,326),
        ('top',(.0,-.21,1.242),(.54,-1.,1.43),1.03,active,None,480),
        ('cutaway',(.074,-.473,1.26),(.93,-.62,1.37),.50,cutaway,None,480),
    ]
for key,target,offset,height,objs,travel,draw in shots:
    if '--trial'in sys.argv and key not in ('closed','release'):continue
    for o,m in home.items():
        o.hide_render=True
        o.matrix_world=m
    names=[]
    for n,o in objs.items():
        t=0
        if travel is None:
            if n in panel|bolts:continue
            if n.startswith('pack_')and n.endswith('_R'):t=draw
        elif travel:
            if n in panel:t=travel
            if n in bolts:t=travel+55
        o.hide_render=False;names.append(n)
        if t:o.matrix_world=Matrix.Translation(tf.to_3x3()@Vector((0,-t*.001,0)))@home[o]
    v=tf@Vector(target)
    cam.location=v+Vector(offset)
    cam.rotation_euler=(v-cam.location).to_track_quat('-Z','Y').to_euler()
    cam.data.ortho_scale=height
    p=out/(key+'.png')
    scene.render.filepath=str(p)
    bpy.ops.render.render(write_still=True,scene=scene.name)
    report['views'][key]=dict(visible=names,eye_offset=list(offset),target_local_m=list(target),vert_m=height,arch_mm=travel,drawer_mm=draw,sha256=digest(p))
    (out/'views.json').write_text(json.dumps(report,indent=2))
