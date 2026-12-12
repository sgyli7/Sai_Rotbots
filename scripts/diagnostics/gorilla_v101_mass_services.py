"""Non-geometric service, interconnect and installation sensitivity for Frame 10.1.

Use segment centres in the same posed coordinates as the CAD. The numbers here
are volume-based mass estimates only. No conductor, fastener or circuit ratings,
routing clearance, fatigue, procurement or electrical approval are implied.
"""
from __future__ import annotations

import math
from collections import Counter
import numpy as np


def axes(d):
    x=d/np.linalg.norm(d)
    y=np.cross(np.eye(3)[np.argmin(abs(x))],x)
    y/=np.linalg.norm(y)
    return np.column_stack((x,y,np.cross(x,y)))


def allowances(data,base,configured,power=None):
    """Output mass-only boxes. The caller validates every owner and every unique ID."""
    now={v['name']:v for v in data['parts']}
    old={v['name']:v for v in base['parts']}
    overrides=configured['anchors']
    exclude=configured['suppress']
    rotation=np.asarray(data['metadata']['stance']['world_transforms_mm']['root'])[:3,:3]
    if np.linalg.norm(rotation.T@rotation-np.eye(3))>=1e-8:
        raise ValueError('Malformed assembly orientation')
    used=set()
    budget=[];routes=[];coverage=[];slots=[]
    anchor_log={}
    source='H1 legbus CAD + measured station distances + allowance model'
    def ref(name):
        key=overrides.get(name,name)
        if key in now:
            p=now[key]
            loc=np.array(p['com_mm'])
            tag='present'
        else:
            if key!=name or key not in old:
                raise ValueError(f'No CAD station {name}. Set a named replacement in anchors.')
            # Allowed only at the reference posture with identical station transforms.
            p=old[key]
            transform=data['metadata']['stance']['world_transforms_mm']
            original=base['metadata']['stance']['world_transforms_mm']
            if transform!=original:
                raise ValueError(f'{name}: removed station and changed posture')
            loc=np.array(p['com_mm'])
            tag='former_site_reference'
        anchor_log[name]=dict(part=key,reference=tag,xyz_mm=loc)
        return loc
    def box(key,body,c,size,values,category,why,rot=None,**details):
        if key in used:
            raise ValueError(f'Duplicate allowance {key}')
        used.add(key)
        if key in exclude:
            if not isinstance(exclude[key],str)or not exclude[key].strip():
                raise ValueError('Missing suppression reason')
            return
        budget.append(dict(id=key,link=body,com_mm=c,size_mm=size,kg=values,category=category,
                           sku='mass-only / '+category,grade='budget',basis=why,source=source,
                           rotation=np.eye(3) if rot is None else rot,details=details))
    # Reference sizes are the existing installed route envelopes from H1.
    # Their short controller/collector bridges are ALREADY in the CAD ledger.
    power_d=6.5
    sig_d=4.9
    rho=float(base['materials']['loom']['density_kg_m3'])
    density={k:math.pi/4*d*d*rho*1e-6 for k,d in [('p',power_d),('s',sig_d)]}
    attachment_kg=old['legbus_card_0_stud_0_R']['mass_kg']
    terminal_kg=old['legbus_0_p_land_R']['mass_kg']
    # Segment masses are integrated along the local chord, with extra length
    # for dressing. Independent flexible-loop shape is not claimed. A shared
    # route endpoint is split at the neutral strain relief centre.
    def route(key,points,owners,p=0,s=1,ends=(True,True),note=''):
        if len(points)!=len(owners)+1:raise ValueError(f'{key}: segment owner missing')
        gpm=density['p']*p+density['s']*s
        run=0.; nominal=0.; clips=0
        for i,(a,b,link) in enumerate(zip(points,points[1:],owners)):
            diff=b-a
            distance=float(np.linalg.norm(diff))
            if distance<1e-4:continue
            category='harness'
            # Allow for local routing detours. Maximum here is a scenario,
            # not a bound for production bending radii.
            lengths=distance*np.array([1.08,1.22,1.50])
            m=lengths*1e-3*gpm
            run+=distance; nominal+=m[1]
            dia=math.sqrt(p*power_d**2+s*sig_d**2)
            centre=(a+b)/2
            box(f'wire_{key}_{i}',link,centre,[distance,dia,dia],m,category,
                'Equivalent routed sections beyond CAD-owned bridges and internal tails',
                axes(diff),from_mm=a,to_mm=b,length_mm=lengths,p_equivalent=p,s_equivalent=s,
                basis_kg_per_m=gpm)
            # One service clip per ~200 mm of chord. Includes the clip's own
            # fastener and spacer only, not the flange or an entire axial stack.
            count=math.ceil(distance/200)
            clips+=count
            clip_kg=attachment_kg+25*14*4*1150*1e-9
            box(f'clip_{key}_{i}',link,centre,[max(25.,distance*.65),14,7],
                clip_kg*count*np.array([.75,1,1.35]),'retention',
                'One H1 stud plus nylon saddle allowance per 200 mm section; aggregate at section centre',
                axes(diff),count=count,unit_kg=clip_kg)
        for tag,index,allowed in [('src',0,ends[0]),('dst',-1,ends[1])]:
            if allowed:
                # The installed end is excluded for caller-owned plug or pigtail.
                # Two nominal housing volumes for a dressed external end plus
                # termination allowance, scaled by the number of bundle types.
                units=2*p+s
                terminal=terminal_kg*units
                box(f'plug_{key}_{tag}',owners[index],points[index],[12+5*units,18,14],
                    terminal*np.array([.65,1,1.6]),'termination',
                    'External mating termination allowance; onboard terminal land excluded',
                    housing_units=units,unit_reference_kg=terminal_kg)
        routes.append(dict(id=key,bodies=owners,stations_mm=points,chord_mm=run,
                           length_scenarios_mm=run*np.array([1.08,1.22,1.50]),
                           wire_nominal_kg_before_suppressions=nominal,clips=clips,
                           p=p,s=s,ends=list(ends),boundary=note))
    def fix(label,body,loc,reference,count,size,reason,eligible=()):
        # Deduct explicitly modelled fasteners at this interface. The direct subtraction
        # only includes installed occurrences, not nominal studs inside a separate board.
        present=[n for n in eligible if n in now]
        number=max(count-len(present),0)
        slots.append(dict(key=label,owner=body,target_count=count,represented=present,
                          missing_allowance=number,reference=reference))
        if not number:return
        m=number*old[reference]['mass_kg']
        box('fix_'+label,body,loc,size,m*np.array([.8,1,1.35]),'mounting',reason,
            reference_part=reference,reference_qty=number)
    def split(a,b):return (a+b)/2
    P,T,W='pelvis','torso','waist_yaw'
    core=ref('power_housing') if 'power_housing' in now else ref('pelvis_avionics_core')
    tw=ref('waist_yaw_stator_drum')
    tp=ref('waist_pitch_actuator_drum')
    hub=ref('rack_interface_board')
    node=ref('rack_agx_devkit')
    route('spine',[core,tw,tp,hub],[P,W,T],2,1,note='Trunk only. Existing transverse bus and internal converter omitted.')
    if 'power_housing' in now:
        # Keep field-side coupling allowances distinct from the existing
        # crossbar and the mechanical contents of the lower electronics box.
        center=ref('pelvis_hv_bus')
        for index in (0,1):
            port=ref(f'power_bulkhead_{index}')
            route(f'drawer_field_{index}',[center,port],[P],2,0,
                  note='External link between the existing transverse bus and gland. Neither end housing duplicated.')
        # Intra-cassette lumped copper and auxiliaries. Internal wiring length
        # envelope follows the drawer dimensions. No phase wiring instructions.
        if not power or (power['modules']['power_housing']['h1']['brep_sha256'] !=
                         now['power_housing']['h1']['brep_sha256']):
            raise ValueError('Unposed electrical cassette source not matched to posed configuration')
        width,depth,height=np.diff(np.asarray(power['modules']['power_housing']['bbox_mm']),axis=0)[0]
        paths=np.array([.7,1.,1.4])*(width+2*depth+height)
        copper=paths*np.array([17,26,38])*8.96e-6
        box('power_dressing',P,core,[width*.8,depth*.8,height*.55],
            copper+np.array([.028,.051,.080]),'power_dressing',
            'Internal interconnect material equivalent plus auxiliary tails, terminals and insulation. Excludes contactor case, protection electronics and field leads.',
            rotation,internal_length_mm=paths,material_area_proxy_mm2=[17,26,38],
            assumed_density_kg_m3=8960,non_copper_mass_kg=[.028,.051,.080])
        route('rt_field',[ref('power_rt_lan'),node],[T],0,1,
              note='Host data tail outside the real-time board. On-board electronics excluded.')
        route('monitor_field',[ref('power_interlock_interface'),tp,tw,core],[T,W,P],0,1,
              note='Independent monitor field branch. Separate from trunk and intra-cassette auxiliary tails.')
    for i in (0,1):
        route('converter_port_'+str(i),[hub,ref('rack_dc_access_'+str(i))],[T],1,0,
              note='Field-side dressing only. Access boot already in CAD.')
        route('monitor_data_'+str(i),[ref('rack_monitor_'+str(i)),hub],[T],0,1,
              note='Host-side telemetry. Drawer sensing harness counted at the other side of the monitor.')
    route('compute',[hub,node],[T],1,1,note='Excludes the mass of rack_can_0/1 adapter pigtails')
    route('imu',[node,ref('imu_wt901c_ttl_dimensional_model')],[T],s=1,note='IMU field lead')
    route('optics_lower',[node,ref('optics_lower_thermal_pcb'),ref('optics_lower_tof_pcb')],[T,T],1,1,
          note='Lower IR and ToF paired field lead')
    for s,sign in [('_L',-1),('_R',1)]:
        def pos(n):return ref(n+s)
        def drive(stem,from_body,loc,group,pivots=(),owners=(),is_leg=False):
            target=pos(stem)
            if pivots:
                points=[loc,*pivots,target]
                links=[from_body,*owners]
            elif from_body==group:
                points=[loc,target];links=[group]
            else:
                points=[loc,split(loc,target),target];links=[from_body,group]
            route(stem+s,points,links,1,1,ends=(True,True),
                  note=('External drive and feedback from existing leg collector. H1 local loops already in CAD.'
                      if is_leg else 'External drive and feedback. Onboard lands and plugs excluded.'))
        # Individual devices budgeted by external route; no mass from the
        # integrated cassette crossbar, internal drive card loops or flexible
        # foot conduit is reapplied here.
        hip=pos('hip_yaw_drum')
        hr=pos('hip_roll_drum')
        hp=pos('hip_pitch_drum')
        col=pos('legbus_collector')
        ky=pos('knee_pitch_axle')
        ak=pos('forward_shin_motor_housing')
        out_ankle=pos('forward_ankle_shaft')
        yaw,roll,thigh,shin='hip_yaw'+s,'hip_roll'+s,'thigh'+s,'shin'+s
        route('leg_spine'+s,[core,hip,hr,hp,col],[P,yaw,roll,thigh],2,1,
              note='Leg trunk to collector. Existing legbus PCB loops excluded.')
        drive('hip_pitch_drum',thigh,col,thigh,is_leg=True)
        for orient in ('medial','lateral'):
            drive('thigh_knee_'+orient+'_ri115_stator',thigh,col,thigh,is_leg=True)
        drive('forward_shin_motor_housing',thigh,col,shin,[ky],[shin],True)
        route('foot_sense'+s,[col,ky,ak,out_ankle,pos('ankle_roll_carrier')],
              [thigh,shin,shin,'ankle_carrier'+s],0,1,ends=(True,False),
              note='Ends at carrier, leaves existing intra-foot conduits untouched.')
        route('leg_fan'+s,[col,pos('legbus_fan_frame')],[thigh],0,1,ends=(True,False))
        route('tray_monitor'+s,[pos('pack_sense_envelope'),tw,tp,ref('rack_monitor_'+str(int(sign==1)))],[P,W,T],0,1,
              note='Sensing only. Main pack interconnect and BMS electronics excluded.')
        # Use the registered side controller group centroid if one exists.
        local=(ref('control_side'+s) if 'control_side'+s in overrides else
               pos('torso_driver_backplane') if 'torso_driver_backplane'+s in now else hub+np.array([sign*120.,0,0]))
        def pcb(axis):
            return pos('board_'+axis) if 'board_'+axis+s in now else local
        def actuator(name,fallback):
            return pos('arm_'+name+'_motor') if 'arm_'+name+'_motor'+s in now else fallback
        route('side_distribution'+s,[hub,local],[T],2,1,note='Torso distribution to side controller stack')
        route('hip_yaw'+s,[pcb('hip_yaw'),tp,tw,hip],[T,W,P],1,1)
        route('hip_roll'+s,[pcb('hip_roll'),tp,tw,hip,hr],[T,W,P,yaw],1,1)
        if sign==1:
            route('waist_pitch',[pcb('waist'),tp],[T],1,1)
        else:
            route('waist_yaw',[pcb('waist'),tp,tw],[T,W],1,1)
        route('optic_upper'+s,[node,pos('optics_upper_rgb_pcb')],[T],s=1,
              note='Ends at camera PCB; existing connector remains independently accounted')
        route('torso_fan'+s,[hub,pos('torso_dorsal_fan_stator')],[T],s=1)
        route('booster_pair'+s,[hub,pos('torso_booster_stator_0'),pos('torso_booster_stator_1')],
              [T,T],0,1,note='Booster cassette shared tail, with local spur to second hub.')
        sp=pos('shoulder_pitch_stator');sr=pos('shoulder_roll_drum');sy=pos('shoulder_yaw_drum')
        ec=pos('elbow_knuckle_hub');wp=pos('wrist_pitch_spindle')
        palm=pos('hand_palm_chassis')
        a1,a2,a3='shoulder_pitch'+s,'shoulder_roll'+s,'upper_arm'+s
        fore='forearm'+s
        # Actuator systems connected to torso groups. The moving bodies in the
        # route match neutral joints, rather than a single lump on the torso.
        route('shoulder_pitch'+s,[pcb('shoulder_pitch'),actuator('pitch',sp)],[T],1,1)
        route('shoulder_roll'+s,[pcb('shoulder_roll'),sp,actuator('roll',sr)],[T,a1],1,1)
        route('shoulder_yaw'+s,[pcb('shoulder_yaw'),sp,sr,actuator('yaw',sy)],[T,a1,a2],1,1)
        for name,axis,motor in [('humerus_elbow_motor_housing','elbow_pitch','elbow'),
                               ('humerus_roll_motor_housing','forearm_roll','turn')]:
            route(name+s,[pcb(axis),sp,sr,sy,actuator(motor,pos(name))],[T,a1,a2,a3],1,1)
        upper=pos('humerus_ecat_card') if 'humerus_ecat_card'+s in now else pos('humerus_aux_battery_body')
        # Existing humerus copper conduit allows a common power reserve on
        # the upper arm. Account only for the outboard data branch there.
        route('upper_control_feed'+s,[local,sp,sr,sy],[T,a1,a2],1,1,
              note='Trunk terminates at the start of the existing humerus conduit')
        route('upper_control_data'+s,[sy,upper],[a3],0,1,ends=(False,True),
              note='Data only; humerus power conduit already in CAD')
        route('wrist_pitch'+s,[pcb('wrist_pitch'),sp,sr,sy,ec,actuator('wrist',pos('forearm_wrist_pitch_motor_housing'))],
              [T,a1,a2,a3,fore],1,1)
        route('wrist_yaw'+s,[pcb('wrist_yaw') if 'board_wrist_yaw'+s in now else upper,ec,actuator('ulna',pos('forearm_wrist_grasp_motor_housing'))],[a3,fore],1,1)
        route('grip_feed'+s,[pcb('grip') if 'board_grip'+s in now else upper,ec],[a3],1,1,ends=(True,False),
              note='Transition to existing forearm conduit only')
        route('grip_data'+s,[ec,wp,actuator('grip',palm)],[fore,'hand'+s],0,1,ends=(False,True),
              note='Grasp feedback to palm. Existing forearm power conduit not duplicated.')
        route('palm_sense'+s,[palm,pos('hand_palmar_rubber_pad')],['hand'+s],0,1,ends=(False,False))
        # Provision for external flange attachment only; the count is a
        # budget, not an instruction to drill the listed patterns.
        m6='pelvis_front_iliac_screw_R';m4='pelvis_tray_bolt_fore_R'
        for key,body,point,quantity,size in [
            ('hip_yaw',P,hip,8,[130,105,14]), ('hip_roll',yaw,hr,6,[105,16,105]),
            ('hip_pitch',thigh,hp,8,[20,143,143]),('knee',thigh,ky,12,[182,130,130]),
            ('ankle',shin,ak,8,[42,105,105]),('shoulder_pitch',T,sp,8,[18,118,118]),
            ('shoulder_roll',a1,sr,6,[95,18,95]),('shoulder_yaw',a2,sy,6,[95,95,16]),
            ('elbow',a3,ec,4,[20,82,82]),('wrist',fore,wp,4,[16,60,60])]:
            present=[n for n in now if key in n and n.endswith(s)and ('screw' in n or 'bolt' in n)]
            fix(key+s,body,point,m4 if key in ('elbow','wrist') else m6,quantity,size,
                'External mount stack estimate after named screw/bolt credit, no verified hardware pattern.',present)
        # One equivalent set of cell interconnects per drawer. Only the absent
        # internal collector sheet and local sensing tabs are budgeted. The old
        # transverse bus, terminal barrier, measurement board and lid remain
        # individual CAD items. No assembled electrical topology implied.
        sheet=pos('pack_terminal_barrier')-rotation[:,2]*1.8
        area=130*308
        conductive=area*np.array([.20,.32,.50])*np.array([.40,.55,.72])*8.96e-6
        sensing=78*np.array([.00035,.00065,.001])
        box('cell_collectors'+s,P,sheet,[130.,308.,2.2],conductive+sensing,'cell_interconnect',
            'Equivalent partial sheet over the tray and 78 sensing tails, excludes existing PCB, barrier, bus and enclosure.',
            rotation,reference_area_mm2=area,fill_fraction=[.40,.55,.72],sheet_mm=[.20,.32,.50],
            assumed_density_kg_m3=8960,local_tail_kg=[.00035,.00065,.001])
        # Service strap and strain relief on the field side of the connector.
        loc=pos('pack_lid')
        box('tray_service'+s,P,loc,[125.,72.,6.],np.array([.016,.031,.050]),'service',
            'One removable pull strap with two local strain-relief anchors. Excludes fasteners on the CAD release module.',
            rotation)
    for n,b in [('waist_yaw',P),('waist_pitch',W)]:
        point=tw if n=='waist_yaw' else tp
        fix(n,b,point,'pelvis_front_iliac_screw_R',8,[100,100,24],
            'Waist external mounting ring only, separate from bearings and internal studs.',
            [x for x in now if n in x and ('bolt' in x or 'screw' in x)])
    if set(exclude)-used:raise ValueError(f"Unknown excluded reserves: {set(exclude)-used}")
    if set(overrides)-set(anchor_log):raise ValueError(f"Unknown anchor mappings: {set(overrides)-set(anchor_log)}")
    for label,pat in [('legbus_local','legbus_'),('arm_conduit','humerus_copper_conduit'),
                      ('grip_conduit','forearm_copper_conduit'),('foot_local','foot_sensor_conduit'),
                      ('can_adapter_including_tail','rack_can_'),('power_bus','pelvis_hv_bus'),
                      ('battery_sense_board','pack_sense_envelope'),('bms_main','rack_monitor')]:
        names=[n for n in now if n.startswith(pat)and (not n.startswith('legbus_') or '_loom_'in n or
               '_land_'in n or '_boot_'in n or 'collector' in n)]
        coverage.append(dict(label=label,existing_cad_only=names,kg_in_cad=sum(now[n]['mass_kg']for n in names)))
    return budget,dict(assumed_kg_per_m=density,nominal_envelope_diameters_mm={'p':power_d,'s':sig_d},
        effective_density_kg_m3=rho,external_connector_unit_kg=terminal_kg,
        total_chord_m=sum(x['chord_mm']for x in routes)/1e3,
        total_run_scenarios_m=sum((x['length_scenarios_mm']for x in routes),start=np.zeros(3))/1e3,
        route_count=len(routes),anchors=anchor_log,branches=routes,credited=coverage,
        mount_stacks=slots,suppressions=exclude,
        limits='Equivalent topology and volume budget. No physical harness routing, pin availability, current, bend, thermal or service release.')
