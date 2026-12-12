"""Publish the neutral delta after separate OCC witness; split purchased sets and inertia."""
from v101_kit import *
from knee_design import *
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
import argparse
import collections

def read(p):return json.loads(Path(p).read_bytes())
dst=H/'parts'/'knee'
def inertia(kit):
    modules=kit['modules']; c=kit['extra']
    def geom_inertia(n):
        prop=GProp_GProps()
        BRepGProp.VolumeProperties_s(bd.import_brep(dst/(n+'.brep')).wrapped,prop,1.e-8)
        return 1e-6*modules[n]['mass_kg']*prop.MatrixOfInertia().Value(1,1)/prop.Mass()
    totals={}
    for side in ['R','L']:
        for end in ['medial','lateral']:
            p='thigh_knee_'+end+'_'
            t='_'+side
            data={}
            for n,J in c['rotating_moments_kg_m2'].items():
                if n.startswith(p)and n.endswith(t):
                    data[n[len(p):-len(t)]]=J
            assert len(data)==4
            # Rigid orbit always tracked by the thigh. Add only energy due
            # to relative spin in an ideal stationary thigh with no whirl of
            # the parent. Carrier itself is already on the moving output.
            data['output_plate_referred']=geom_inertia(p+'cup_face'+t)/RATIO**2
            for i in [0,1]:
                prefix='cam_'+str(i)+'_'
                disk=p+prefix+'cycloid'+t
                data[prefix+'disc_spin_referred']=geom_inertia(disk)/RATIO**2
                data[prefix+'orbit']=sum(modules[n]['mass_kg']for n in [disk,p+prefix+'needle'+t])*(E*1.e-3)**2
                for item,vin,vout in [('needle',37.5,-40.5/RATIO),('pilot',-31.4/RATIO,34.4)]:
                    # Roll without slip. Kinetic energy includes centre and
                    # spin of each solid needle. Cage mass follows centres.
                    m=modules[p+prefix+item+t]['mass_kg']
                    vc,vs=(vin+vout)/2,(vin-vout)/2
                    data[prefix+item+'_referred']=(m*vc**2+.5*(m-.004)*vs**2)*1e-6
            totals[end+'_'+side]=dict(components=data,extra_input_kgm2=sum(data.values()))
    s=[v['extra_input_kgm2'] for v in totals.values()]
    assert max(s)-min(s)<1e-9
    extra=sum(s)/len(s)
    jm=.0003461
    return dict(ratio=RATIO,rotor_kgm2_per_motor=jm,extra_input_kgm2_per_motor=extra,
        extra_output_kgm2_per_motor=extra*RATIO**2,
        total_input_kgm2_per_motor=extra+jm,total_output_kgm2_per_motor=(extra+jm)*RATIO**2,
        total_output_kgm2_per_knee=2*(extra+jm)*RATIO**2,per_motor=totals,
        reference='Each RI115-PH rotor axial inertia from manufacturer. 3461 g cm^2 = 0.0003461 kg m^2.',
        model='Stationary-thigh energy equivalent with ideal rolling and centred carriers. Relative rotations only. Cup face and disks are frozen with the thigh in CAD and included here. Through-spindle and keyed output body follow shin, never reflected twice. Rotation follows signed -32 ratio, torque and squared-speed scales use magnitude. Gyroscopic coupling, preload, lubricant, flexural stiffness and damping require identification.',
        units='kg m²')
def batches(kit):
    s=read(P/'part_info.json')
    modules=kit['modules']
    rows={**OLDPART,**modules}
    groups=[]
    def group(group_id,sku,source,members,frac,grade,basis):
        m=sum(rows[n]['mass_kg']for n in members)
        groups.append({'id':'knee_'+group_id,'sku':sku,'source':source,'members':members,
            'kg':[m*(1-frac),m,m*(1+frac)],'grade':grade,'basis':basis+' Variation is a design sensitivity, not a quoted supply tolerance.'})
    for side in ('R','L'):
        def for_side(pref):return [n for n in modules if n.startswith(pref) and n.endswith('_'+side)]
        group('return_'+side,'S6-310 folded torsion cell',TITANIUM,for_side('thigh_knee_spring_'),
                .08,'geometry','6 concentric aged Ti Beta-C spring tubes, end flanges and splined seats. Assumed density 4820 kg/m³.')
        group('shaft_'+side,'Chrome-steel spindle K-60/S6','scripts/cad/gorilla_v10_1/knee.py',
              ['knee_pitch_axle_'+side],.03,'geometry','A machined hub with existing external keys and new inner spline.')
        for name in ('medial','lateral'):
            gid=name+'_'+side
            pre='thigh_knee_'+name+'_'
            motor=[pre+'ri115_'+o+'_'+side for o in ('stator','rotor')]
            group('motor_'+gid,'CubeMars RI115-PH KV40 connector',MOTOR,motor,.03,'catalog',
                  'One purchased motor, 1.108 kg shared by two imported solids in proportion to volume. Motor origin locked to housing, computational axial inertia separated.')
            bearing=pre+'bearing_'+side
            group('bearing_'+gid,'SKF HK 6012',SKF,[bearing],.035,'catalog','Drawn cup radial needle bearing, shaft as raceway. 49 g.')
            cog=for_side(pre)
            needles=[n for n in cog if '_pilot_'in n or '_needle_'in n]
            group('roller_'+gid,'RN-3x9.8 BF/G2 roller groups and custom cages',ROLL,needles,.12,'budget',
                  '60 rollers per pilot and 72 per eccentric row. Two of each. 7850 kg/m³, 4 g cage reserve per row.')
            enc=[n for n in cog if '_encoder_head_'in n or '_encoder_magnet_'in n]
            if enc:
                group('feedback_'+gid,'RLS AksIM-2 MB039-E + MRA039BC020DSE00',RLS,enc,.08,'catalog',
                    'Readhead and ring, 4.8 + 9.2 g, full annulus envelope. Interface and cable separate.')
            park=[n for n in cog if '_park_'in n]
            group('lock_'+gid,'P24 six-dog parking allocation','scripts/cad/gorilla_v10_1/knee.py',park,.30,'budget',
                'Disengaged inspection state. Indexed holding face and actuator reserve only. No safety brake capability credited.')
            seal=[n for n in cog if '_seal_'in n]
            group('seal_'+gid,'Labyrinth seal envelope','scripts/cad/gorilla_v10_1/knee.py',seal,.30,'budget','Machined recess. Lip not represented in running contact.')
            static=[n for n in rows if n.startswith(pre) and n.endswith('_'+side) and n not in set(motor+[bearing]+needles+enc+park+seal)]
            group('stage_'+gid,'CX32-122 dual-disk assembly','scripts/cad/gorilla_v10_1/knee.py',static,.09,'geometry',
                  'Coaxial reduction, bearing carriers, low-speed cup, shell and service cap. Colour is finish only. Input and output split at an inspection seam for the fixed-phase display.')
    listed=[n for g in groups for n in g['members']]
    wanted=set(n for n in rows if n.startswith(('thigh_knee_','knee_pitch_axle_')))
    assert set(listed)==wanted and len(listed)==len(wanted),set(listed)^wanted
    return groups
def main(argv=None):
    parser=argparse.ArgumentParser()
    parser.add_argument('--publish',action='store_true')
    args=parser.parse_args(argv)
    kit=read(P/'draft_index.json')
    assert kit['source']==hashfile(BASE/'manifest.json')
    for n,r in kit['modules'].items():
        assert hashfile(dst/(n+'.brep'))==r['h1']['brep_sha256']
        assert hashfile(dst/(n+'.stl'))==r['h1']['stl_sha256']
        if n in OLDPART:
            assert r['link']==OLDPART[n]['link']and r['subassembly']==OLDPART[n]['subassembly']
    jj=inertia(kit); groups=batches(kit)
    dump(P/'inertia.json',jj)
    dump(P/'mass_groups.json',groups)
    print('J',jj['extra_input_kgm2_per_motor'],jj['total_output_kgm2_per_knee'])
    print('Mass group count/coverage/kg',len(groups),sum(len(g['members'])for g in groups),sum(g['kg'][1]for g in groups))
    if args.publish:
        doc=read(P/'probe.json')
        assert doc['keys']==['knee'] and doc['side']=='all' and not doc['failures'] and doc['pair_count']>0
        assert doc['inspected_draft']==hashfile(P/'draft_index.json')
        items=kit['modules'];old=[n for n in items if n in OLDPART]
        s=dict(count=len(items),removed_count=len(old),removed_kg=sum(OLDPART[n]['mass_kg']for n in old),kg=sum(r['mass_kg']for r in items.values()))
        s['delta']=s['kg']-s['removed_kg']
        kit['summary']=s
        print('summary',s)
        dump(dst/'index.tmp',kit)
        (dst/'index.tmp').replace(dst/'index.json')
if __name__=='__main__':main()
