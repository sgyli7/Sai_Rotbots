"""Generate a self contained Blender inspection file directly from the placed V10.1 assembly."""
import argparse, sys, json
from pathlib import Path
import bpy
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import gorilla_v10_frame_studio as frame
from gorilla_v10_frame_render import audit
from gorilla_v10_frame_studio import (settings,organize,material_color,bp,st,digest,setup_view,add_studio)
from mathutils import Vector

def group(n,r):
    family=r.get('h1',{}).get('kit')
    if family in ('upper','boards','rotary','power','sense','knee'):
        return {'boards':'16  Servo electronics','upper':'17  Arm drives','rotary':'18  Lower drives',
                'power':'19  Power and logic','sense':'20  Contact instruments','knee':'21  Knee transmission'}[family]+'   '+r['link']
    return frame_group(n,r)
frame_group=frame.group
frame.group=group

def create(args):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    main=bpy.context.scene
    objs,pts,hosts=st.load(args.assembly,args.assembly/'ink')
    bpy.context.view_layer.update()
    groups=organize(objs,'')
    allgroups=[groups[k] for k in sorted(groups)]
    def cut(label,predicate):
        col=bpy.data.collections.new(label)
        for n,(obj,r) in objs.items():
            if predicate(n,r): col.objects.link(obj)
        assert len(col.objects)>0
        return [col]
    def openback(n,r):
        return not n.startswith(('torso_dorsal_','torso_spine_anchor','torso_crown','torso_flank_bulkhead_frame',
                'torso_avionics_sidewall_R','torso_hatch_land','torso_intake_longeron_R','ink_gorilla','pelvis_rear_arch',
                'pelvis_arch_landing','pelvis_cell_latch','pack_lid','pack_sense','pack_cover_bearer','pack_terminal_barrier',
                'pack_locator_crown','pack_top_runner','pack_barrier_rail'))
    bp.VIEWS.update({
        'rear_full':((0,.086,1.07),(-3.65,-7,.92),2.43,.873),
        'rear_straight':((0,.076,1.075),(0,-7,.20),2.405,.865),
        'cabinet':((0,-.02,1.656),(2.8,-6.5,2.1),1.37,1.38),
        'leg_bay':((.39,.113,.973),(.325,-1.74,-.33),.835,.855),
        'pack_pair':((0,-.02,1.18),(1.6,-2.8,4.35),.52,1.45),
        'full_front':((0,.086,1.061),(4.15,7.1,1.13),2.485,.88),
        'arm':((.57,-.045,1.465),(4.6,5.3,.74),1.525,.63),
        'arm_inside':((.57,-.045,1.465),(4.6,5.3,.74),1.525,.63),
        'knee':((.4,.258,.708),(-2.,-3.,2.),.455,1.5),
        'top':((0,.071,1.),(0,.0001,6.),1.045,1.83),
        'left':((0,.071,1.068),(7,0,.21),2.41,.63),
        'bottom':((0,.071,1.),(0,-.0001,-6.),1.045,1.83),
        'profile':((.54,.0,1.48),(6.1,-3.3,1.),1.555,.69)})
    def arm(n,r):
        return n in ('ink_key','ink_unit_10') or (r.get('com_mm',[-1])[0]>0 and (r['subassembly'].startswith('arm_') or n.startswith(('shoulder_','arm_pitch_'))))
    def inside(n,r):
        return arm(n,r) and 'outer_cortical_bone' not in n and not n.endswith('motor_housing_R') and n not in ('shoulder_roll_drum_R','shoulder_yaw_drum_R')
    configs=[
        ('01  GORILLA  |  Rear three-quarter','rear_full',allgroups),
        ('02  GORILLA  |  Front three-quarter','full_front',allgroups),
        ('03  GORILLA  |  Rear','rear_straight',allgroups),
        ('04  GORILLA  |  Back detail','back',allgroups),
        ('05  GORILLA  |  Front','front',allgroups),
        ('06  GORILLA  |  Side','side',allgroups),
        ('07  INSPECT  |  Behind the back','cabinet',cut('Inspection  Main bay',openback)),
        ('08  INSPECT  |  Thigh tray','leg_bay',cut('Inspection  Right drive',lambda n,r:n.startswith(('thigh_','legbus_','hip_','knee_','forward_')) and r['com_mm'][0]>0)),
        ('09  INSPECT  |  Cell positions','pack_pair',cut('Inspection  Battery',lambda n,r:n.startswith('pack_')and (n.endswith('_L') or openback(n,r)))),
        ('10  INSPECT  |  Arm','arm',cut('Inspection  Arm',arm)),
        ('11  INSPECT  |  Arm drives','arm_inside',cut('Inspection  Arm mechanism',inside)),
        ('12  INSPECT  |  Twin reduction','knee',cut('Inspection  Knee',lambda n,r:r.get('h1',{}).get('kit')=='knee' and n.endswith('_R') and not any(x in n for x in ('stator','endbell','cup_face','bearing','park_','gland','seal_','rotor_','web_')))),
        ('13  GORILLA  |  Plan','top',allgroups),
        ('14  GORILLA  |  Left','left',allgroups),
        ('15  GORILLA  |  Underside','bottom',allgroups),
        ('16  INSPECT  |  Posterior','profile',cut('Inspection  Posterior arm',arm))]
    summary={};stage=None
    for idx,(nm,view,cols) in enumerate(configs):
        sc=main if idx==0 else bpy.data.scenes.new(nm);sc.name=nm
        settings(sc)
        for col in cols:sc.collection.children.link(col)
        rig=add_studio(sc,stage)
        if stage is None:stage=rig
        data=bpy.data.cameras.new(nm);data.sensor_fit='VERTICAL';data.sensor_height=36
        ob=bpy.data.objects.new(nm,data)
        sc.collection.objects.link(ob);sc.camera=ob
        ob.hide_select=True;ob.hide_set(True,view_layer=sc.view_layers[0])
        rig[0].rotation_euler.z=st.camera_for(sc,pts,view,args.percent,hosts)
        if view=='bottom':
            for obj in rig:
                if obj.type=='MESH': obj.hide_render=True
            rig[0].rotation_euler.x=3.14159265359
            rig[0].location.z=2.14
            sc.world.color=(.32,.35,.37)
        sc['view_id']=view
        sc['revision']='10.1 / Packaging candidate for mass studies. Manufacturing unqualified.'
        sc['source_sha256']=digest(args.assembly/'manifest.json')
        summary[nm]={'view':view,'meshes':sum(len(col.objects)for col in cols),'width':sc.render.resolution_x,'height':sc.render.resolution_y}
    for mat in bpy.data.materials:material_color(mat)
    for sc in bpy.data.scenes:
        sc.view_layers[0].update()
        for o in sc.objects:
            if o.type=='MESH' and o.get('part_id'):o.select_set(False,view_layer=sc.view_layers[0])
    for win in bpy.context.window_manager.windows:win.scene=bpy.data.scenes[configs[1][0]]
    setup_view(bpy.data.scenes[configs[1][0]],(0,.086,1.07))
    for title,view,cols in configs: assert bpy.data.scenes[title].camera.name==title
    note=bpy.data.texts.new('START HERE')
    note.write('GORILLA V10.1  /  PACKAGING STUDY\n01–06 & 13–15 full assembly. Inspection scenes hide parts without moving them. Use Numpad 0 for camera. Select a mesh for CAD ID and envelope mass. See the separate mass ledger for actual simulation allowances. Motors and controls include estimates.\n')
    args.out.parent.mkdir(parents=True,exist_ok=True)
    bpy.context.preferences.filepaths.save_version=0
    bpy.ops.wm.save_as_mainfile(filepath=str(args.out.resolve()),compress=True)
    summary['sha256']=digest(args.out)
    bpy.ops.wm.open_mainfile(filepath=str(args.out.resolve()), load_ui=False)
    for sc in bpy.data.scenes:sc.view_layers[0].update()
    summary['reopened']=audit(bpy.data.scenes[configs[1][0]],args.assembly)
    summary['source_manifest_sha256']=digest(args.assembly/'manifest.json')
    args.out.with_suffix('.json').write_text(json.dumps(summary,indent=2))
    print('Scene inventory',summary,flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--assembly',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--percent',type=int,default=125)
    create(p.parse_args(sys.argv[sys.argv.index('--')+1:]))
