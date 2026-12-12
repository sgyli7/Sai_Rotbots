"""Orthographic review of the unmodified V10 pose. Run in Blender 4 with --cpu-only.
The drive map hides selected pieces, and uses inspection colours on the actuators.
All other views are direct material assignments on the actual placed CAD mesh files.
"""
from pathlib import Path
import math,sys,hashlib,json
import bpy
import numpy as np
from mathutils import Vector
sys.path.insert(0,str(Path(__file__).resolve().parent))
import render_gorilla_v10_flush as studio

VIEWS = {
    # point, camera offset, projected height, frame aspect
    'battery': ((0,-.015,1.187),(.9,-3.1,4.4),.546,1.29),
    'cells_open': ((.075,-.015,1.182),(2.1,-3.9,5.4),.442,1.24),
    'compute': ((0.,0.,1.680),(4.1,-4.4,2.1),.573,1.12),
    'inside': ((0.,0.,1.735),(3.1,-5.45,3.8),.968,1.25),
    'core': ((0.,0.,1.693),(3.2,-4.8,1.3),1.205,1.18),
    'power': ((.0,-.005,1.02),(.8,-3.4,4.5),.40,1.3),
    'back': ((0,-.08,1.725),(0,-7,.16),1.045,1.57),
    'rise': ((0,-.094,1.732),(-3.9,-6.8,1.36),1.18,1.5),
    'well': ((0,.115,1.013),(-.32,-2.62,-.77),.90,1.62),
    'layout': ((0,.1,.888),(0,-6.6,.01),1.136,1.46),
    'installed': ((0,.1,.888),(0,-6.6,.01),1.136,1.46),
    'drives': ((0,.1,.888),(0,-6.6,.01),1.136,1.46),
    'open': ((.396,.118,.968),(.42,-3.0,-.685),.736,.83),
    'module': ((.395,.137,1.011),(2.65,-5.0,1.25),.471,.93),
    'carrier': ((.395,.137,1.011),(2.65,-5.0,1.25),.471,.93),
    'knee_fit': ((.400,.26,.708),(-3.74,-2.39,1.81),.329,1.43),
    'knee_complete': ((.400,.26,.708),(-3.74,-2.39,1.81),.329,1.43),
    'motor_face': ((.288,.26,.708),(-4.1,-.8,1.12),.171,1.16),
    'bay': ((0,.11,.953),(0,-3.39,-.61),.95,1.53),
    'crown': ((0,-.150,1.813),(-.83,-5.2,.30),.798,1.36),
}
old=studio.camera_for
def camera(scene,points,view,percent,hosts):
    if view not in VIEWS:return old(scene,points,view,percent,hosts)
    center,direction,span,aspect=VIEWS[view]
    cam=scene.camera
    cam.data.type="ORTHO"
    cam.data.ortho_scale=span
    cam.data.shift_x=cam.data.shift_y=0
    cam.location=Vector(center)+Vector(direction)
    cam.rotation_euler=(Vector(center)-cam.location).to_track_quat("-Z","Y").to_euler()
    scene.render.resolution_y=round(1350*percent/100)
    scene.render.resolution_x=round(1350*aspect*percent/100)
    scene.render.resolution_percentage=100
    return -math.atan2(direction[0],direction[1])
studio.camera_for=camera
studio.VIEWS.update(VIEWS)
loader=studio.load
objects={}
def load(*args,**kwargs):
    result=loader(*args,**kwargs)
    objects.update(result[0])
    return result
studio.load=load
render=studio.render
def layer(scene,rig,points,hosts,view,args,suffix=""):
    saved={}
    for name,(obj,part) in objects.items():
        if view in ('knee_fit','knee_complete','motor_face'):
            obj.hide_render=not(name.startswith(('thigh_knee_','knee_')) and part['com_mm'][0]>0)
            if view=='motor_face':
                obj.hide_render=not(name.startswith('thigh_knee_medial_')and '_ri115_' in name and part['com_mm'][0]>0)
            elif view=='knee_fit' and name.startswith(('thigh_knee_medial_stator','thigh_knee_medial_endbell','thigh_knee_medial_plug','thigh_knee_lateral_stator')):
                obj.hide_render=True
        if view in ('battery','cells_open'):
            obj.hide_render=not name.startswith('pack_')
            if name.startswith('pack_')and name.endswith('_R')and name.startswith(('pack_lid','pack_sense','pack_cover_bearer','pack_top_runner','pack_terminal_barrier','pack_barrier_rail','pack_locator_crown')):
                obj.hide_render=True
            if view=='cells_open' and name.endswith('_L'):obj.hide_render=True
        if view in ('compute','power'):
            obj.hide_render=not name.startswith('rack_' if view=='compute'else 'pdu_')
        if view in ('inside','core'):
            obj.hide_render=not name.startswith(('torso_','waist_','rack_','imu_','optic','pdu_','pelvis_','pack_','ctrl_'))
            if name.startswith(('torso_crown','torso_dorsal_','torso_hatch','torso_spine','torso_avionics_sidewall_R','torso_flank_bulkhead_frame')):obj.hide_render=True
            if view=='core' and name.startswith(('torso_','waist_','pelvis_')):obj.hide_render=True
        if view in ('layout','installed','drives','open','carrier','module','well'):
            # Remove the arms occluding the mechanism in the orthographic
            # documentation images. 'well' is the actual full assembly.
            if view=='well':continue
            if view in ('layout','installed','drives'):
                obj.hide_render=not name.startswith(('pelvis_','hip_','thigh_','knee_','forward_','ankle_','legbus_','pack_','pdu_'))
                if view in ('layout','drives') and (name.startswith(('thigh_femoral_fork','forward_shin_guard','forward_shin_tibia','pelvis_rear_arch','pelvis_arch_landing','pelvis_cell_latch','pelvis_tray_bolt','pelvis_bus_shoulder','pelvis_bridge_saddle','pelvis_hv','pelvis_diagonal','pelvis_chin','pelvis_avionics','pelvis_instrument','pelvis_lower_return'))):obj.hide_render=True
                if view=='drives' and name.startswith(('legbus_', 'thigh_cooling_inlet')):obj.hide_render=True
                if name.startswith('pelvis_traction_cell'):color=[.98,.43,.028]
                elif name.startswith(('hip_pitch_drum','thigh_knee_medial_stator','thigh_knee_lateral_stator','forward_shin_motor_housing')):color=[.64,.9,.085]
                elif name.startswith('hip_roll_drum'):color=[.52,.62,.18]
                else:color=None
                if color is not None:
                    saved[name]=obj.data.materials[0]
                    obj.data.materials[0]=studio.base.material('legend_'+name,color,(.02,.35,.17),.00042)
            elif view=='open':
                obj.hide_render=not(name.startswith(('hip_','thigh_','knee_','forward_','legbus_')) and part['com_mm'][0]>0)
            else:
                obj.hide_render=not(name.startswith('legbus_')and part['com_mm'][0]>0)
                if view=='carrier' and name.startswith(('legbus_sink','legbus_shield')):obj.hide_render=True
    result=render(scene,rig,points,hosts,view,args,suffix)
    for name,mat in saved.items():objects[name][0].data.materials[0]=mat
    return result
studio.render=layer
if __name__=='__main__':studio.main()
