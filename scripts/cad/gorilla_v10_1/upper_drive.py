"""Sectioned drive packaging for shoulder, humerus, radius and hand.
The annular masses are fit volumes. No moving gear detail or operating rating.
"""
from parent_cache import *
from drive_config import choice,spec
import argparse
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps

def fit_kit():
    k=Kit('upper')
    k.details['bays']={}
    def insert(n,body,group,link,mat,finish,role,**kw):
        for suffix,shape in (('_R',body),('_L',mirror_x(body))):
            k.add(n+suffix,shape,group+suffix if group=='arm'else group,link+suffix if link!='torso'else link,mat,finish,role,**kw)
    def refit(name,shape,desc):
        old=OLDPART[name+'_R']
        insert(name,shape,'arm' if old['subassembly']=='arm_R'else old['subassembly'],old['link'].removesuffix('_R'),old['material'],old['finish'] if 'finish'in old else 'carbon',desc)
    def drive(name,axis,joint,uv,lower,outer,inner,span,host,link,gear_fill=.56,mechanical_bases=False):
        motor=spec(*choice[joint]);od,bore,L=motor['od_bore_length_mm']
        def ring(a,b,r,ri):return cyl(axis,a,b,*uv,r,ri)
        g='arm' if link!='torso' else 'torso_h1';a=lower;b=lower+L
        upper=lower+span
        r=od/2;ri=bore/2
        if host is not None:
            wall=parent(host+'_R')
            if name in ('turn','wrist','ulna'):
                wall=one(wall.fuse(ring(a,upper,outer+1.6,outer-.6)))
            tool=ring(a-.01,upper+.01,outer,inner)
            wall=one(wall.cut(tool))
            refit(host,wall,'Recessed drive land and load-bearing return, '+joint)
        def piece(s,x,mat,finish,role,**kw):
            insert('arm_'+name+'_'+s,x,g,link,mat,finish,role,**kw)
        # Motor cartridge dimensions from CubeMars catalogue; separate rotor inertia
        # on the joint in the dynamics package. No second mass for the rotor.
        piece('motor',ring(a,b,r,ri),'electromechanical unit','nickel',motor['sku']+' rigid fit with rotor mass included',kg=motor['motor_kg'],basis='size_proxy',ref=motor['source'],comment='Envelope only, no terminals. Includes rotor weight, reflected inertia counted separately.')
        if outer>r+.05:
            piece('seat',ring(a,b,outer,r),'alu','iron','Radial stator support sleeve')
        if ri>inner+.5:
            piece('tube',ring(a,b,ri,inner+.18),'alu','ash','Concentric rotor adapter envelope')
        gs=upper-b
        assert gs>=7
        # Axial stack plus annular feedback and bearing lands in the same envelope.
        e=min(3.,.18*gs);w=min(7.,.3*gs)
        seat=inner+(outer-inner)*.32
        case=inner+(outer-inner)*.60
        piece('bearing',ring(b,upper,seat,inner+.15),'ring bearing','iron','Output bearing stack allowance',kg=ring(b,upper,seat,inner+.15).volume*4.85e-6,basis='budget',comment='Bearing and flange, 62% effective steel fraction. Static and dynamic rating pending.')
        reducer=ring(b,upper-e,outer,seat+.1)
        piece('reduction',reducer,'sun/planet and carrier','ash',f'{joint} compact {motor["ratio"]}:1 study, no tooth or life claim',kg=reducer.volume*gear_fill*7.85e-6,basis='budget',comment='Effective steel packing fraction. Ratio, feedback, retained output and loss model require prototype. No purchased reducer fit asserted.')
        piece('sensor',ring(upper-e,upper,outer,case),'fr4','pcb','Annular position sensing device mount and electronics allowance',basis='budget')
        piece('retainer',ring(upper-e,upper,case,seat+.1),'steel','basalt','Axial bearing retainer nominal seat')
        k.details['bays'][name]=dict(host=host,link=link,axis=axis,uv=uv,span=[a,upper],radii_mm=[inner,outer],motor=motor,gear_axial_mm=gs-e,nominal_gear_steel_fraction=gear_fill,qualifier='Rigid packaging proxy, terminals, bearing selection, gear and feedback not released')
    # Shoulder pitch: the large trunk socket is hollow between X=290 and X=360.
    # An insert reaches the 62 mm bore and seats on the inner shoulder.
    drive('pitch',0,'shoulder_pitch',(-105,1945),295.,62.,35.,65.,None,'torso')
    # Reduction and encoder packaging within the previous annular motor drums.
    drive('roll',1,'shoulder_roll',(475,1945),-146.,43.,26.,82.,'shoulder_roll_drum','shoulder_roll')
    drive('yaw',2,'shoulder_yaw',(545,-125),1820.,58.1,36.2,50.,'shoulder_yaw_drum','upper_arm')
    drive('elbow',0,'elbow_pitch',(-107.0766692758,1716.477276792),564.,52.3,17.2,57.,'humerus_elbow_motor_housing','upper_arm')
    drive('turn',0,'forearm_roll',(-226.3302733363,1662.605917243),574.,38.3,14.,56.,'humerus_roll_motor_housing','upper_arm')
    drive('wrist',0,'wrist_pitch',(-118.7172,1450.8959),631.,38.4,14.4,56.5,'forearm_wrist_pitch_motor_housing','forearm')
    drive('ulna',0,'wrist_yaw',(-110.9368,1322.4301),645.5,35.6,13.4,51.5,'forearm_wrist_grasp_motor_housing','forearm')
    # Independent grip package mounted transversely below the wrist.
    drive('grip',0,'grip',(37.,1070.),652.,28.5,8.,46.,None,'hand')
    k.done()
if __name__=='__main__':fit_kit()
