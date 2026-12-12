"""Audit motor mass ownership independently of swept volume and reflected spin."""
from __future__ import annotations

from collections import defaultdict
import math


def require(ok, message):
    if not ok:
        raise ValueError(message)


def close(x, y, label):
    require(math.isclose(float(x),float(y),rel_tol=1e-8,abs_tol=1e-10),
            f'{label} mismatch: {x} vs {y}')


def inventory():
    """Map a purchase to its real moving host, including physically split motors."""
    modules={}
    for axis,body in [('waist_pitch','waist_yaw'),('waist_yaw','pelvis')]:
        modules[axis]=([f'rotary_{axis}_motor'],body,'rotary')
    for s in ('_L','_R'):
        for split in ('medial','lateral'):
            names=[f'thigh_knee_{split}_ri115_{kind}{s}'for kind in ('stator','rotor')]
            modules['k_'+split+s]=(names,'thigh'+s,'knee')
        for axis,body in [('hip_roll','hip_yaw'),('hip_pitch','thigh'),('ankle_pitch','shin')]:
            names=[f'rotary_{axis}_{kind}{s}'for kind in ('stator','rotor')]
            modules[axis+s]=(names,body+s,'rotary')
        modules['hip_yaw'+s]=(['rotary_hip_yaw_motor'+s],'pelvis','rotary')
        for axis,part,body in [('shoulder_pitch','pitch','torso'),('shoulder_roll','roll','shoulder_pitch'),
                ('shoulder_yaw','yaw','shoulder_roll'),('elbow_pitch','elbow','upper_arm'),
                ('forearm_roll','turn','upper_arm'),('wrist_pitch','wrist','forearm'),
                ('wrist_yaw','ulna','forearm'),('grip','grip','hand')]:
            modules[axis+s]=(['arm_'+part+'_motor'+s],body if body=='torso'else body+s,'upper')
    return modules


def rotary_groups(selection):
    """Use one mass per motor, apportioned to the existing stator and rotor solids."""
    groups=[]
    for axis,(names,_,kind) in inventory().items():
        if kind!='rotary':
            continue
        key=axis[:-2]if axis[-2:]in ('_L','_R')else axis
        spec=selection['motors'][key]
        kg=spec['catalog_motor_kg']
        groups.append(dict(id='motor_pack_'+axis,members=names,sku=spec['sku'],
                      source=spec['source'],grade='catalog',kg=[kg*.97,kg,kg*1.03],
                      basis='One motor assembly including rotor. ±3% planning sensitivity only. Separate reducer and mounting hardware.'))
    require(len(groups)==10,'Expected ten non-knee lower-body drives')
    return groups


def electronics(mapping):
    """The four existing legbus cards per leg are not new driver purchases."""
    index={k:dict(name=v['part'],body=v['host'],family=v['family'])for k,v in mapping.items()}
    require(len(index)==22,'Expected twenty-two new boards')
    for s in ('_L','_R'):
        for i,k in enumerate(('k_medial','k_lateral','hip_pitch','ankle_pitch')):
            require(k+s not in index,'Existing H1 leg controller mapped twice')
            index[k+s]=dict(name=f'legbus_card_{i}'+s,body='thigh'+s,family='H1 legbus')
    require(len({v['name']for v in index.values()})==30,'Repeated electronic module')
    return index


def owner_spin(motors,frames,knee):
    require(set(motors)==set(frames.MOTORS)==set(inventory()),'Missing or extra actuator channels')
    spin=defaultdict(float)
    for n,r in motors.items():
        extra=r.get('gear_reflected_kgm2',0.)
        require(r['rotor_kgm2']>0 and r['ratio']>0 and extra>=0,f'{n}: invalid reduction inputs')
        term=r['rotor_kgm2']*r['ratio']**2+extra
        close(term,r['armature_kgm2'],f'{n}: motor J*N² plus output-side gear term')
        if n.startswith('k_'):
            close(r['ratio'],knee['ratio'],n+' knee reduction')
            close(r['rotor_kgm2'],knee['rotor_kgm2_per_motor'],n+' rotor')
            detail=knee['per_motor'][n[2:]]
            extra_local=sum(detail['components'].values())
            close(extra_local,detail['extra_input_kgm2'],n+' gear contributions')
            close(extra_local,knee['extra_input_kgm2_per_motor'],n+' knee gear input')
            close(extra_local*r['ratio']**2,extra,n+' knee gear output')
            close(term,knee['total_output_kgm2_per_motor'],n+' total')
        spin[frames.motor_joint(n)]+=term
    require(set(spin)==set(frames.JOINTS),'Missing commanded body joint')
    for s in ('L','R'):
        close(spin['knee_pitch_'+s],knee['total_output_kgm2_per_knee'],'knee pair '+s)
    return dict(spin)


def bindings(rows,motors,frames,board_map):
    """A channel has exactly one driver and one motor purchase. Never add either twice."""
    components={r['name']:r for r in rows if r['category']=='cad'}
    outputs={}
    used=set()
    boards=electronics(board_map)
    require(set(boards)==set(motors)==set(inventory()),'Unpaired driver and motor')
    for n,(members,body,department) in inventory().items():
        board=boards[n]
        r=motors[n]
        for name in [*members,board['name']]:
            require(name not in used and name in components,f'{n}: missing or duplicate device {name}')
            used.add(name)
        card=components[board['name']]
        require(card['body']==board['body'],f'{n}: board assigned to {card["body"]}, expected {board["body"]}')
        require(all(components[p]['body']==body for p in members),f'{n}: wrong rotor or stator assignment')
        allocation={components[p]['allocation_id']for p in members}
        require(len(allocation)==1,f'{n}: expected one supplier motor allocation')
        require({key for key,v in components.items() if v['allocation_id']in allocation}==set(members),
                f'{n}: unrecognized member of motor allocation')
        weight=sum(components[p]['kg'][1]for p in members)
        close(weight,r['motor_kg'],n+' supplier motor kg')
        outputs[n]=dict(command=frames.motor_joint(n),department=department,sku=r['sku'],
                        members=members,body=body,motor_kg=weight,purchase=next(iter(allocation)),
                        board_name=board['name'],board_body=card['body'],board_kg=card['kg'][1],
                        board_family=board['family'],ratio=r['ratio'],rotor_kgm2=r['rotor_kgm2'],
                        gear_reflected_kgm2=r.get('gear_reflected_kgm2',0.),
                        armature_kgm2=r['armature_kgm2'])
    require(len(outputs)==30 and len({v['purchase']for v in outputs.values()})==30,
            'Motor assembly reused across channels')
    return outputs
