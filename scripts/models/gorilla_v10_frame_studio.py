"""Create named, linked, non-destructive Blender review scenes from the posed CAD.
No application handlers, startup scripts, network files, or linked textures required.
"""
import argparse,sys,json,math,hashlib
from pathlib import Path
import bpy,_cycles
import numpy as np
from mathutils import Vector
sys.path.insert(0,str(Path(__file__).resolve().parent))
import render_gorilla_v10_backplane as bp
st=bp.studio

def digest(f):
    with open(f,'rb')as a:return hashlib.file_digest(a,'sha256').hexdigest()
def settings(s):
    s.render.engine='CYCLES';s.cycles.device='CPU';s.cycles.samples=36
    s.cycles.use_adaptive_sampling=True
    s.cycles.adaptive_threshold=.012
    s.cycles.max_bounces=3;s.cycles.diffuse_bounces=2;s.cycles.glossy_bounces=2
    s.cycles.sample_clamp_indirect=1.6;s.cycles.sample_clamp_direct=12
    s.cycles.use_denoising=_cycles.with_openimagedenoise
    s.view_settings.view_transform='AgX';s.view_settings.look='AgX - Medium High Contrast'
    s.view_settings.exposure=-.87
    s.render.image_settings.file_format='PNG';s.render.image_settings.color_mode='RGB'
    s.render.image_settings.color_depth='8';s.render.resolution_percentage=100
    s.unit_settings.system='METRIC';s.unit_settings.length_unit='MILLIMETERS'
    s.render.filepath='//renders/'+s.name.split(' ')[0]+'_'
    s.world=bpy.data.worlds.new(s.name+' neutral')
    s.world.color=(.125,.13,.14)
    if not s.cycles.use_denoising:
        st.base.edge_denoise(s)
        for node in s.node_tree.nodes:
            if node.type=='R_LAYERS':node.scene=s
    s.frame_start=1;s.frame_end=1

def material_color(mat):
    bsdf=mat.node_tree.nodes.get('Principled BSDF')if mat.use_nodes else None
    if bsdf:
        mat.diffuse_color=tuple(bsdf.inputs['Base Color'].default_value)
        mat.metallic=bsdf.inputs['Metallic'].default_value;mat.roughness=bsdf.inputs['Roughness'].default_value

def group(n,r):
    if n.startswith('ink_'):return '01  Paint & marks'
    if n.startswith(('torso_dorsal_','torso_spine_')):return '02  Rear service bay'
    if n.startswith(('torso_crown','torso_hatch','torso_sternum','torso_avionics_sidewall','torso_prow_return','torso_thermal_bulkhead','torso_intake_longeron')):return '03  Torso outer structure'
    if n.startswith(('torso_compute','torso_rear_compute','rack_','imu_','torso_avionics_deck')):return '04  Main electronics'
    if n.startswith('optics_'):return '05  Sensor cassettes'
    if n.startswith('torso_'):return '06  Chassis & cooling'
    if n.startswith('shoulder_'):return '07  Shoulders'
    if r['subassembly'].startswith('arm_'):return '08  Arm & hand '+r['subassembly'][-1]
    if n.startswith('pack_'):return '09  Battery drawer '+n[-1]
    if n.startswith(('waist_','pelvi','hip_')):return '10  Pelvis & hip'
    if n.startswith('legbus_'):return '11  Drive tray '+n[-1]
    if n.startswith(('thigh_femoral','thigh_cooling')):return '12  Femoral fork '+n[-1]
    if n.startswith(('thigh_knee','knee_')):return '13  Knee '+n[-1]
    if n.startswith(('forward_','ankle_')):return '14  Shin & ankle'
    return '15  Foot & suspension'

def organize(objs,label):
    groups={}
    for n,(obj,r) in objs.items():
        key=group(n,r)
        if key not in groups:groups[key]=bpy.data.collections.new(label+key)
        for c in list(obj.users_collection):c.objects.unlink(obj)
        groups[key].objects.link(obj)
        obj['part_id']=n
        obj['assembly']=r['subassembly'];obj['link_frame']=r['link']
        obj['material_key']=r['material']
        obj['purpose']=r.get('role','')
        obj['finish_sRGB']='#'+''.join(f'{round(x*255):02X}' for x in r['rgba'][:3])
        if 'mass_kg' in r:obj['nominal_kg']=r['mass_kg']
        if 'h1'in r:obj['study_kind']=r['h1']['kind']
        centre=Vector(r['com_mm'] if 'com_mm' in r else np.mean(r['bbox_mm'],axis=0))*.001
        # A local pivot for each actual component. STL importer leaves scale unapplied.
        from mathutils import Matrix
        local=obj.matrix_world.inverted() @ centre
        obj.data.transform(Matrix.Translation(-local))
        obj.location=centre
    return groups

def add_studio(s,source=None):
    if source is None:
        rig=st.light_stage(s,0)
        rig_objects=[rig,*[ob for ob in s.collection.objects if ob.parent==rig]]
        for ob in rig_objects:
            for c in list(ob.users_collection):c.objects.unlink(ob)
    else:
        rig=source[0].copy()
        rig_objects=[rig]
        for o in source[1:]:
            ob=o.copy();ob.parent=rig;rig_objects.append(ob)
    c=bpy.data.collections.new(s.name[:2]+'  Light stage · render')
    s.collection.children.link(c)
    for ob in rig_objects:
        c.objects.link(ob)
        ob.hide_select=True
    s.view_layers[0].layer_collection.children[c.name].hide_viewport=True
    return rig_objects

def setup_view(main,aim):
    cam=main.camera
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type!='VIEW_3D':continue
            space=area.spaces.active
            space.overlay.show_overlays=False
            space.show_gizmo=False
            space.clip_start=.005;space.clip_end=250
            space.shading.type='SOLID';space.shading.color_type='MATERIAL'
            space.shading.light='STUDIO'
            space.shading.background_type='VIEWPORT'
            space.shading.background_color=(.105,.115,.126)
            space.shading.show_specular_highlight=True
            space.shading.show_cavity=True;space.shading.cavity_type='WORLD'
            space.shading.curvature_ridge_factor=1.15
            space.shading.cavity_valley_factor=1.20
            space.shading.show_shadows=False
            space.camera=cam
            space.region_3d.view_perspective='ORTHO'
            space.region_3d.view_rotation=cam.rotation_euler.to_quaternion()
            space.region_3d.view_location=Vector(aim)
            space.region_3d.view_distance=3.10
            space.lens=50
    for win in bpy.context.window_manager.windows:win.scene=main

def create(args):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    main=bpy.context.scene
    objs,pts,hosts=st.load(args.assembly,args.assembly/'ink')
    bpy.context.view_layer.update()
    groups=organize(objs,'')
    src=json.loads((args.reference/'manifest.json').read_text())
    # Shared 622 unchanged parts are linked between scenes. Only the original
    # bodies that were replaced by the recent tray work have their own meshes.
    src_extra={}
    keep=[]
    for p in src['parts']:
        n=p['name']
        if n in objs and 'h1' not in hosts[n]:
            assert hosts[n]['rgba']==p['rgba']
            keep.append(n)
            continue
        path=args.reference/p['mesh_stl']
        bpy.ops.wm.stl_import(filepath=str(path),global_scale=.001)
        ob=bpy.context.active_object
        ob.name='ref_'+n
        geom=ob.data
        geom.polygons.foreach_set('use_smooth',np.ones(len(geom.polygons),dtype=bool))
        if hasattr(geom,'set_sharp_from_angle'):geom.set_sharp_from_angle(angle=math.radians(24))
        else:
            geom.use_auto_smooth=True;geom.auto_smooth_angle=math.radians(24)
        col=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in p['rgba'][:3]]
        finish=st.FINISH.get(p['material'],(.13,.32,.20))
        geom.materials.append(st.base.material(p['material'],col,finish,.00028 if finish[0]>.7 else .00065))
        src_extra[n]=(ob,p)
    bpy.context.view_layer.update()
    oldgroups=organize(src_extra,'Reference  ')
    shared=bpy.data.collections.new('Reference  Common geometry')
    for n in keep+[n for n in objs if n.startswith('ink_')]:shared.objects.link(objs[n][0])
    refs=[shared,*oldgroups.values()]
    allgroups=[groups[k]for k in sorted(groups)]
    def cut(label,predicate):
        col=bpy.data.collections.new(label)
        for n,(obj,r)in objs.items():
            if predicate(n,r):col.objects.link(obj)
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
    })
    configs=[
        ('01  GORILLA  |  Rear three-quarter','rear_full',allgroups),
        ('02  GORILLA  |  Front three-quarter','full_front',allgroups),
        ('03  GORILLA  |  Rear orthographic','rear_straight',allgroups),
        ('04  GORILLA  |  Back detail','back',allgroups),
        ('05  GORILLA  |  Front orthographic','front',allgroups),
        ('06  GORILLA  |  Side','side',allgroups),
        ('07  INSPECT  |  Behind the back','cabinet',cut('Inspection  Main bay',openback)),
        ('08  INSPECT  |  Thigh tray','leg_bay',cut('Inspection  Right drive',lambda n,r:n.startswith(('thigh_','legbus_','hip_','knee_','forward_')) and r['com_mm'][0]>0)),
        ('09  INSPECT  |  Cell positions','pack_pair',cut('Inspection  Battery',lambda n,r:n.startswith('pack_')and (n.endswith('_L') or openback(n,r)))),
        ('10  REFERENCE  |  Original back','back',refs),
        ('11  REFERENCE  |  Original full','rear_full',refs)
    ]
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
        sc['view_id']=view
        sc['revision']='FRAME / visual review. Not a manufacturing release.'
        sc['source_sha256']=digest((args.reference if idx>8 else args.assembly)/'manifest.json')
        summary[nm]={'view':view,'meshes':sum(len(col.objects)for col in cols),'width':sc.render.resolution_x,'height':sc.render.resolution_y}
    for mat in bpy.data.materials:material_color(mat)
    main.view_layers[0].objects.active=None
    for sc in bpy.data.scenes:
        sc.view_layers[0].update()
        for o in sc.objects:
            if o.type=='MESH' and o.get('part_id'):o.select_set(False,view_layer=sc.view_layers[0])
    setup_view(main,(0,.086,1.07))
    note=bpy.data.texts.new('START HERE')
    note.write('GORILLA V10  /  FRAME\n01-06: complete assembly with internal packaging candidates.\n07-09: inspection subsets at original placement.\n10-11: exact source variant before interior work.\nChoose a scene and use Numpad 0 for its camera. F12 renders using the linked Cycles lighting.\nThe robot is posed in the world frame. One mesh per part. Actuators and electronics include study envelopes. No powered or manufacturing release.\n')
    args.out.parent.mkdir(parents=True,exist_ok=True)
    bpy.context.preferences.filepaths.save_version=0
    bpy.ops.wm.save_as_mainfile(filepath=str(args.out.resolve()),compress=True)
    summary['sha256']=digest(args.out)
    args.out.with_suffix('.json').write_text(json.dumps(summary,indent=2))
    print('Scene inventory',summary,flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--assembly',type=Path,required=True)
    p.add_argument('--reference',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--percent',type=int,default=142)
    create(p.parse_args(sys.argv[sys.argv.index('--')+1:]))
