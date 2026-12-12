"""Generate screening limits for the independent V10.1 hardware branch.

A gear ratio design point is not a supplier rating of a gearhead. Input
rotor inertia is reflected once; exterior mass is handled separately.
"""
import json, csv, math, sys, hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
X=ROOT/'artifacts/gorilla_v0_2/v10_1'
owner=X/'owner'
root='https://www.cubemars.com/product/'
# Reference, motor mass in kg, mechanical envelope OD x bore x length, N m,
# shaft rpm at 48 V, rotor g cm², manufacturer phase-current conventions.
catalog={
 '100':('RI100 KV105','ri100-kv105-frameless-inrunner-torque-motor',.500,104,45,26,1.76,4.95,2825,4368,215.5,13.6,38.6),
 '75':('RI75-PH KV70 connector','ri75-ph-kv70-potting-frameless-torque-motor',.348,70,42,36.2,1.2,3.8,2365,3360,416,7.28,24.2),
 '115':('RI115-PH KV40 connector','ri115-ph-kv40-potting-frameless-torque-motor',1.108,115,74,42,5.5,16,1430,1920,3461,20,52),
 '85':('RI85-PH KV85 connector','ri85-ph-kv85-potting-frameless-torque-motor',.411,85,52,32,2,5,3042,4080,652,16,44),
 '70':('RI70 KV95','ri70-kv95-frameless-inrunner-torque-motor',.2704,76,38,24,.94,2.68,2710,3912,92.15,7.1,21),
 '50':('RI50 KV100','ri50-kv100-frameless-inrunner-torque-motor',.1808,54,22,27,.58,1.67,2600,4008,22.8,4.8,14.8)}
# Articulated arm mapping includes a nominal unity lever, pending actual
# crank transmission measurement at the limits of travel.
choice={'waist_yaw':('85',80),'waist_pitch':('85',80),'hip_yaw':('85',80),'hip_roll':('115',64),'hip_pitch':('115',30),'k_medial':('115',32),'k_lateral':('115',32),'ankle_pitch':('115',30),'shoulder_pitch':('115',32),'shoulder_roll':('85',76),'shoulder_yaw':('115',24),'elbow_pitch':('100',68),'forearm_roll':('70',48),'wrist_pitch':('70',56),'wrist_yaw':('75',44),'grip':('50',45)}
def spec(family,ratio):
    sku,url,mass,outer,bore,length,rated,peak,wr,wn,j,ir,ip=catalog[family]
    return dict(sku='CubeMars '+sku,source=root+url+'.html',motor_kg=mass,od_bore_length_mm=[outer,bore,length],continuous_nm=rated*.80*ratio,peak_nm=peak*.80*ratio,rated_rad_s=wr*math.pi/30/ratio,no_load_rad_s=wn*math.pi/30/ratio,armature_kgm2=j*1.e-7*ratio**2,eta=.8,ratio=ratio,rated_catalog_amp=ir,peak_catalog_amp=ip,rotor_kgm2=j*1.e-7,grade='motor catalogue + assumed transmission, screening only')
def build():
    owner.mkdir(parents=True,exist_ok=True)
    motors={}
    for s in ('L','R'):
        for stem,(f,r) in choice.items():
            n=stem if stem.startswith('waist') else stem+'_'+s
            motors[n]=spec(f,r)
    rotary=X/'rotary_work/selection.json'
    if rotary.is_file():
        for axis,m in json.loads(rotary.read_bytes())['motors'].items():
            for n in ([axis] if axis.startswith('waist') else [axis+'_L',axis+'_R']):
                motors[n].update(m)
                if 'welded' in m['sku']: motors[n]['od_bore_length_mm']=[85,52,31.5]
    knee=json.loads((X/'knee_work/inertia.json').read_bytes())
    for name,m in motors.items():
        if name.startswith('k_'):
            assert m['ratio']==knee['ratio']
            m['gear_reflected_kgm2']=knee['extra_input_kgm2_per_motor']*m['ratio']**2
            m['armature_kgm2']+=m['gear_reflected_kgm2']
            assert math.isclose(m['armature_kgm2'],knee['total_output_kgm2_per_motor'])
    assert len(motors)==30
    d=dict(schema='gorilla_v101_drive_v1',revision='v10_1',scope='Simulation only. Reference motor data normalized to 48 V, no verified heat cycle, peak time, gearbox loss map or hardware commissioning.',knee_spring_nm_per_rad=310,knee_spring_neutral_rad=0,hot_factor=.8,bus=dict(discharge_w=8000,regen_w=1500,aux_w=150),bus_hot_low=dict(discharge_w=6000,regen_w=600,aux_w=165),bus_full=dict(discharge_w=6000,regen_w=0,aux_w=165),motors=motors)
    p=owner/'drives.json'
    p.with_suffix('.tmp').write_text(json.dumps(d,indent=2)+'\n')
    p.with_suffix('.tmp').replace(p)
    print('drives',len(motors),hashlib.sha256(p.read_bytes()).hexdigest())
if __name__=='__main__':build()
