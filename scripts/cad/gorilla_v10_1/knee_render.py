"""Render the signed V10.1 knee inspection meshes in Blender. See knee_sections.py."""
import bpy, sys, json, hashlib, math
from mathutils import Vector
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'artifacts/gorilla_v0_2/v10_1/knee_work/section'
data=json.loads((OUT/'sections.json').read_text())
def sha(path):
    with open(path,'rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
assert sha(OUT.parent.parent/'parts/knee/index.json')==data['kit_sha256']
bpy.ops.wm.read_factory_settings(use_empty=True)
sc=bpy.context.scene
sc.render.engine='CYCLES'
sc.cycles.samples=22
sc.cycles.use_denoising=False
sc.cycles.max_bounces=4
sc.world=bpy.data.worlds.new('Inspection')
sc.world.use_nodes=True
sc.world.node_tree.nodes['Background'].inputs[0].default_value=(.53,.61,.74,1.)
sc.world.node_tree.nodes['Background'].inputs[1].default_value=.38
sc.render.image_settings.file_format='PNG'
sc.render.image_settings.color_mode='RGBA'
sc.render.film_transparent=True
sc.view_settings.view_transform='AgX'
sc.view_settings.look='AgX - Medium High Contrast'
sc.render.resolution_percentage=100
sc.view_settings.exposure=-.25
def pigment(name, rgb, met, rough):
    m=bpy.data.materials.new(name)
    m.use_nodes=True
    v=m.node_tree.nodes['Principled BSDF']
    v.inputs['Metallic'].default_value=met
    v.inputs['Roughness'].default_value=rough
    v.inputs['Base Color'].default_value=(*rgb,1.)
    return m
bone=pigment('Disc',(.76,.745,.68),.58,.27)
steel=pigment('Housing',(.18,.22,.24),.83,.24)
nickel=pigment('Race',(.33,.355,.39),.72,.23)
coal=pigment('Ring',(.075,.087,.1),.68,.25)
gold=pigment('Output',(1.,.345,.025),.72,.24)
titanium=pigment('Tube',(.94,.69,.22),.73,.26)
brass=pigment('Return',(.44,.16,.025),.57,.31)
ceramic=pigment('Stator',(.66,.665,.61),.3,.28)
def finish(k):
    if 'cycloid' in k:return bone
    if 'ri115_rotor' in k:return brass
    if 'ri115_stator' in k:return ceramic
    if 'spring_' in k:
        return titanium if 'tube_' not in k or int(k[-3])%2 else brass
    if 'cup_face' in k or '_rotor_' in k:return gold
    if any(v in k for v in ['fixed_pins','seal','park_dogs','axle','needle','pilot']):return coal
    if any(v in k for v in ['bearing_web','stator','endbell']):return steel
    return nickel
def view(label,aim,x,y):
    # Unit normalisation of imported millimetre geometry keeps camera and
    # lighting scale consistent without any non-rigid changes.
    for obj in list(bpy.data.objects):bpy.data.objects.remove(obj,do_unlink=True)
    objs=[]
    point=[]
    for rec in data['views'][label]:
        path=ROOT/rec['mesh']
        assert sha(path)==rec['sha256']
        bpy.ops.wm.stl_import(filepath=str(path),global_scale=.01)
        obj=bpy.context.active_object
        obj.data.materials.append(finish(rec['id']))
        for face in obj.data.polygons:face.use_smooth=True
        if hasattr(obj.data,'set_sharp_from_angle'):obj.data.set_sharp_from_angle(angle=math.radians(26))
        else:
            obj.data.use_auto_smooth=True
            obj.data.auto_smooth_angle=math.radians(26)
        obj.location=Vector((rec.get('translation_x_mm',0)-400,-40,-745))*.01
        objs.append(obj)
    bpy.context.view_layer.update()
    direction=Vector(aim).normalized()
    orient=(-direction).to_track_quat('-Z','Y')
    r=orient.inverted()
    coords=[r@(obj.matrix_world@v.co) for obj in objs for v in obj.data.vertices]
    low=Vector([min(p[k] for p in coords)for k in range(3)])
    high=Vector([max(p[k] for p in coords)for k in range(3)])
    center=orient@((low+high)*.5)
    width=max(high[0]-low[0],(high[1]-low[1])*x/y)
    bpy.ops.object.camera_add(location=center+direction*15)
    sc.camera=bpy.context.active_object
    sc.camera.rotation_euler=orient.to_euler()
    sc.camera.data.type='ORTHO'
    sc.camera.data.ortho_scale=width*1.065
    def box(offset,energy,size,height):
        pos=orient@Vector(offset)
        bpy.ops.object.light_add(type='AREA',location=center+pos)
        o=bpy.context.object
        o.rotation_euler=(-pos).to_track_quat('-Z','Y').to_euler()
        o.data.shape='RECTANGLE'
        o.data.size=size
        o.data.size_y=height
        o.data.energy=energy
    box((-3.9,5.2,4.0),570,6,2.4)
    box((5.2,1.9,3.),360,1.4,5.2)
    box((-.4,-3.9,3.8),175,5,1.6)
    box((1.,4.5,-4.),650,5.,1.)
    sc.render.resolution_x=x
    sc.render.resolution_y=y
    sc.render.filepath=str(OUT/(label+'.png'))
    bpy.ops.render.render(write_still=True)
    return dict(image_sha256=sha(OUT/(label+'.png')),camera_direction=aim,render_ortho_scale_mm=sc.camera.data.ortho_scale*100,resolution=[x,y])
record={}
record['profile']=view('profile',(1.,-.12,.13),608,600)
record['section']=view('section',(.035,-1,.21),1192,600)
record['disassembly']=view('disassembly',(-.81,-1,.295),1800,578)
(OUT/'render.json').write_text(json.dumps(dict(receipt=sha(OUT/'sections.json'),blender=bpy.app.version_string,views=record),indent=2)+'\n')
