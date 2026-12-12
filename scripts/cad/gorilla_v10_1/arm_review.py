"""Use original Frame studio, material and pose. Only swap the named CAD members."""
from pathlib import Path
import bpy,sys,numpy as np,math,json
from mathutils import Vector, Matrix
folder=Path(sys.argv[sys.argv.index('--')+1]).resolve()
root=Path(__file__).resolve().parents[3]
base=root/'artifacts/gorilla_v0_2/v10/frame_review/complete'
m=json.loads((base/'manifest.json').read_text())
mat=np.array(m['metadata']['stance']['world_transforms_mm']['arm'])
mat[:3,3]*=.001
scene=next(s for s in bpy.data.scenes if s.name.startswith('02 '))
bpy.context.window.scene=scene
for tag in ['humerus_outer_cortical_bone','forearm_outer_cortical_bone','shoulder_roll_arch']:
    path=folder/(tag+'_R.stl')
    if not path.exists():continue
    for side in ['R','L']:
        prev=next(o for o in scene.objects if o.get('part_id')==tag+'_'+side)
        bpy.ops.wm.stl_import(filepath=str(path),global_scale=.001)
        obj=bpy.context.active_object
        obj.data.materials.append(prev.data.materials[0])
        prev.hide_render=True
        obj.data.polygons.foreach_set('use_smooth',np.ones(len(obj.data.polygons),dtype=bool))
        if hasattr(obj.data,'set_sharp_from_angle'):obj.data.set_sharp_from_angle(angle=math.radians(24))
        else:
            obj.data.use_auto_smooth=True
            obj.data.auto_smooth_angle=math.radians(24)
        T=Matrix(mat)
        if side=='L':T=T@Matrix.Diagonal(Vector((-1,1,1,1)))
        obj.matrix_world=T@obj.matrix_world
        obj['assembly']='arm_'+side
        obj['part_id']=tag+'_'+side
scene.render.use_stamp_filename=False
scene.render.use_stamp=False
scene.cycles.samples=10
scene.cycles.adaptive_threshold=.03
scene.cycles.max_bounces=2
scene.render.resolution_y=900
scene.render.engine='BLENDER_EEVEE'
scene.eevee.taa_render_samples=36
scene.eevee.use_gtao=True
scene.eevee.gtao_distance=.15
scene.eevee.gtao_factor=1.3
scene.view_settings.exposure=-.08
scene.use_nodes=False
cam=scene.camera
initial={o:o.hide_render for o in scene.objects}
for name,eye in [('front',[0,7,.1]),('side',[7,0,.1]),('f34',[4,6,.45]),('r34',[4,-6,.45]),('rear',[0,-7,.1]),('full',[4.15,7.1,1.13])]:
    objonly=name!='full'
    for o in scene.objects:
        if o.name.lower().startswith("sweep"):o.hide_render=objonly
        if o.get('part_id') and not (o.get('assembly')=='arm_R' or o.get('part_id','').startswith('ink_unit')or o.get('part_id','').startswith('ink_key')):
            o.hide_render=initial[o] or objonly
    target=Vector((.612,.02,1.451)if objonly else (0,.085,1.062))
    cam.location=target+Vector(eye)
    cam.rotation_euler=(target-cam.location).to_track_quat('-Z','Y').to_euler()
    cam.data.ortho_scale=1.43 if objonly else 2.45
    scene.render.resolution_x=410 if objonly else 800
    scene.render.filepath=str(folder/(name+'.png'))
    bpy.ops.render.render(write_still=True,scene=scene.name)
