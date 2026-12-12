"""Review additions against C using the same cameras, stage, mesh locations and material profile."""
import bpy,sys,json,argparse,math
from pathlib import Path
import numpy as np
from mathutils import Vector
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import gorilla_v10_frame_studio as st
from gorilla_v10_frame_render import audit
p=argparse.ArgumentParser()
p.add_argument('source',type=Path)
p.add_argument('--views',default='3,1,2,6,17,18,19')
p.add_argument('--scale',type=float,default=.65)
p.add_argument('--samples',type=int,default=10)
p.add_argument('--blend',action='store_true')
args=p.parse_args(sys.argv[sys.argv.index('--')+1:])
folder=args.source.resolve()
scenes={int(s.name[:2]):s for s in bpy.data.scenes}
sc=scenes[2]
bpy.context.window.scene=sc
# Retain a single full assembly with named subassemblies. The other views only supply camera poses.
doc=json.loads((folder/'manifest.json').read_text())
assert sc['source_sha256']==doc['metadata']['source_sha256']
want={r['name']:r for r in doc['parts']}
cameras={i:(s.camera.location.copy(),s.camera.rotation_euler.copy(),s.camera.data.ortho_scale,s.render.resolution_x,s.render.resolution_y,
   next(o.rotation_euler.z for o in s.objects if o.name.startswith('studio')),s['view_id']) for i,s in scenes.items()}
for scene in list(bpy.data.scenes):
    if scene!=sc:bpy.data.scenes.remove(scene)
rig=next(o for o in sc.objects if o.name.startswith('studio'))
holders={}
for obj in list(sc.objects):
    if 'part_id' not in obj:continue
    n=obj['part_id']
    if n.startswith('ink_'):continue
    if n not in want or n in doc['metadata'].get('livery',{}).get('only',{}) or want[n].get('h1',{}).get('kit','').startswith(('hatch_','wrist_forearm','femoral_','pelvis_','touch','air','coolant','waist_fit','waist_caps','shoulder_fit','rib_fit','duct_fit','front_bridge')):
        bpy.data.objects.remove(obj,do_unlink=True)
    else:holders[n]=obj
groups={}
for n,row in want.items():
    if n in holders:continue
    bpy.ops.wm.stl_import(filepath=str(folder/row['mesh_stl']),global_scale=.001)
    o=bpy.context.active_object
    o.name=n
    o['part_id']=n
    o['purpose']=row['role']
    o['link_frame']=row['link']
    o['assembly']=row['subassembly']
    o['material_key']=row['material']
    o['presentation']='Unrated removable fit trial'
    mesh=o.data
    mesh.polygons.foreach_set('use_smooth',np.ones(len(mesh.polygons),dtype=bool))
    if hasattr(mesh,"set_sharp_from_angle"):mesh.set_sharp_from_angle(angle=math.radians(26))
    else:mesh.use_auto_smooth=True;mesh.auto_smooth_angle=math.radians(26)
    rgb=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in row['rgba'][:3]]
    m=st.st.base.material(row['material'],rgb,(.17,.35,.17),.00037)
    st.material_color(m)
    mesh.materials.append(m)
    group=row.get('h1',{}).get('kit','Tesollo DG-4F')+' '+n[-1]
    if group not in groups:
        groups[group]=bpy.data.collections.new(group)
        sc.collection.children.link(groups[group])
    for c in list(o.users_collection):c.objects.unlink(o)
    groups[group].objects.link(o)
    o.select_set(False)
sc.view_layers[0].update()
result=audit(sc,folder)
print('Verified',result,flush=True)
sc.name='GORILLA  |  '+doc['summary']['assembly_name'][:41]
sc['source_sha256']=st.digest(folder/'manifest.json')
sc['revision']='Fit comparison only. Mesh attribution in Text Editor.'
bpy.data.texts['START HERE'].clear()
bpy.data.texts['START HERE'].write('GORILLA V10.1   /   INSPECTION TRIAL\nVisual fit only. C simulation does not include these modifications.\n\n'+''.join(f.read_text()for f in folder.glob('LICENSE*')))
sc.view_layers[0].objects.active=None
if args.blend:
    bpy.context.preferences.filepaths.save_version=0
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'inspection.blend'),compress=True)
for idx in (int(i) for i in args.views.split(',')):
    if idx<17:
        loc,rot,span,w,h,ang,view=cameras[idx]
        sc.camera.location=loc
        sc.camera.rotation_euler=rot
        sc.camera.data.ortho_scale=span
        rig.rotation_euler.z=ang
    else:
        stage={
         50:((0,.149,1.756),(.15,6.6,.67),.837,1.364,'face'),
         51:((0,.095,1.656),(3.8,6.7,1.62),1.205,1.374,'chest'),
         52:((0,.076,1.075),(0,7,.20),2.425,.865,'fore'),
         45:((.01,.058,1.364),(4.8,5.4,-.54),.492,1.57,'waist'),
         46:((.02,-.038,1.32),(-3.9,-6.8,.82),.54,1.49,'hip_bridge'),
         47:((0,.03,1.19),(0,-5.5,.29),1.25,1.2,'service_port'),
         48:((.67,.019,1.15),(-4.4,-4.95,1.2),.722,.87,'inner_wrist'),
         49:((.004,.055,1.383),(-3.,-6.,-.29),.493,1.4,'yoke'),
         41:((0,-.076,1.73),(3.1,-6.8,2.52),1.02,1.24,'loop_cutaway'),
         42:((0,-.238,1.754),(-2.44,-6.85,.78),.817,1.47,'hmi_rear'),
         43:((0,.086,1.071),(0.0,7.35,.20),2.405,.865,'orthographic'),
         44:((0,.071,1.065),(-7,0,.24),2.45,.64,'opposite'),
         36:((0,-.238,1.739),(0,-5.7,.28),.711,1.44,'service'),
         37:((0,-.28,1.808),(0,-6.8,.74),.364,1.365,'console'),
         38:((0,-.058,1.76),(-3.2,-6.6,1.55),1.01,1.655,'rear_threequarter'),
         39:((.38,.162,.973),(-.58,5.7,1.),.615,.94,'intake_front'),
         40:((.395,.001,1.02),(-1.3,-4.9,.26),.64,.86,'upper_fork'),
         32:((.386,.205,1.001),(1.6,6.6,1.95),.587,.865,'intake'),
         33:((.397,.081,1.056),(5.84,1.21,.6),.61,.91,'aperture'),
         34:((.394,.014,1.123),(2.3,-5.43,.57),.47,.895,'cheek'),
         35:((0,.02,1.145),(-1.6,-6.18,1.1),.581,1.47,'pelvis'),
         27:((.4,.109,.98),(.72,-3.6,.68),.602,.97,'leg_detail'),
         28:((.665,-.07,1.303),(-3.2,-4.8,1.02),.548,.97,'elbow_detail'),
         29:((.665,-.079,1.31),(3.8,-6.5,.9),.541,.97,'radius_detail'),
         30:((.408,.089,1.0),(-2.2,-5.7,-1.0),.525,.96,'knee_detail'),
         31:((.65,-.083,1.603),(3.9,-6.5,1.33),.579,.93,'upper_detail'),
         21:((.68,.04,.925),(-6.3,1.51,-.39),.515,.865,'palm'),
         22:((.675,.03,.925),(6.3,.51,.22),.525,.92,'dorsal'),
         23:((.675,.04,.936),(4.5,4.2,1.2),.560,.90,'close'),
         24:((.676,.04,.946),(-6.2,.1,-.28),.525,1.,'upright'),
         25:((.675,.04,.946),(3.8,5.2,.28),.542,.91,'standard'),
         26:((.635,-.07,1.333),(4.2,-6.8,.52),1.42,.64,'outer_arm'),
         17:((.67,.03,.934),(4.85,4.2,1.2),.563,.91,'gripper'),
         18:((.577,-.03,1.421),(-2.56,-6.8,1.2),1.46,.635,'inner_rear'),
         19:((.51,.045,1.252),(2.7,-6.3,1.17),1.643,.85,'outer_rear'),
         20:((0,.046,1.331),(0,-7,.42),1.81,1.10,'three_bays')}
        aim,offset,span,aspect,view=stage[idx]
        sc.camera.location=Vector(aim)+Vector(offset)
        sc.camera.rotation_euler=(Vector(aim)-sc.camera.location).to_track_quat('-Z','Y').to_euler()
        rig.rotation_euler.z=-math.atan2(offset[0],offset[1])
        sc.camera.data.ortho_scale=span
        h=1560;w=round(h*aspect)
    if idx==41:
        for ob in sc.objects:
            if 'part_id' not in ob:continue
            n=ob['part_id']
            ob.hide_render=not n.startswith(('coolant_', 'torso_coolant','torso_dorsal_coolant','torso_dorsal_collector','torso_dorsal_cooler','rack_agx','torso_compute_spreader','torso_compute_heatsink','torso_booster_impeller','torso_booster_stator','torso_dorsal_exhaust_impeller','torso_dorsal_fan_stator','torso_dorsal_intake_plenum'))
    elif idx in (27,28,29,30,31,32,33,34,35,39,40,45,46,47,48,49):
        for ob in sc.objects:
            if 'part_id' not in ob:continue
            sub=ob.get('assembly','')
            n=ob['part_id']
            if idx in (28,29,31,48):ob.hide_render=not sub.startswith('arm_R')
            else:ob.hide_render=sub.startswith('arm_') or n.startswith(('dg_','forearm','humerus','arm_','shoulder_','hand_','ink_unit','ink_key','ink_gorilla_rear'))
    elif idx in (21,24):
        from mathutils import Quaternion
        # Hide other assemblies in the interior palm view only.
        for ob in sc.objects:
            if 'part_id' in ob:
                ob.hide_render=not (ob.get('assembly')=='arm_R' or ob.get('link_frame','').endswith('_R') and ob.get('link_frame','').startswith(('hand','forearm','upper_arm','wrist')))
        if idx==24:sc.camera.rotation_euler=(sc.camera.rotation_euler.to_quaternion() @ Quaternion((0,0,1),3.14159265359)).to_euler()
    else:
        for ob in sc.objects:
            if 'part_id' in ob:ob.hide_render=False
    if idx in (30,45,49):
        for ob in rig.children:
            if ob.type=='MESH':ob.visible_camera=False
    else:
        for ob in rig.children:
            if ob.type=='MESH':ob.visible_camera=True
    sc.render.resolution_x=round(w*args.scale);sc.render.resolution_y=round(h*args.scale)
    sc.cycles.samples=args.samples
    sc.render.filepath=str(folder/f'{idx:02d}_{view}.png')
    bpy.ops.render.render(write_still=True,scene=sc.name)
result['manifest']=sc['source_sha256']
(folder/'visual_audit.json').write_text(json.dumps(result,indent=2))
