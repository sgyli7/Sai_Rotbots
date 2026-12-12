"""Public motor data translated into a torque-speed screening envelope.
Reducer geometry in rotary.py is an allocation for a custom mechanism.
Never use catalog peak as an independent or sustained rating.
"""
from pathlib import Path
import math
import json

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / 'artifacts/gorilla_v0_2/v10_1/rotary_work'
RI115 = dict(
    sku='CubeMars RI115-PH KV40 connector',
    source='https://www.cubemars.com/product/ri115-ph-kv40-potting-frameless-torque-motor.html',
    od_mm=115, length_mm=42, bore_mm=74, mass_kg=1.108, rotor_kgm2=3461e-7,
    rated_nm=5.5, max_nm=16, rated_rpm=1430, free_rpm=1920, rms_catalog_a=20, peak_catalog_a=52,
    kt_nm_a=.29, phase_resistance_ohm=.119, comparison_resistance_ohm=.134,
)
RI85 = dict(
    sku='CubeMars RI85-PH KV85 welded',
    source='https://www.cubemars.com/product/ri85-ph-kv85-potting-frameless-torque-motor-welded-model.html',
    od_mm=85, length_mm=31.5, bore_mm=52, mass_kg=.411, rotor_kgm2=652e-7,
    rated_nm=2, max_nm=5, rated_rpm=3042, free_rpm=4080, rms_catalog_a=16, peak_catalog_a=44,
    kt_nm_a=.13, phase_resistance_ohm=.185, comparison_resistance_ohm=.1385,
)
JOINTS = dict(
    hip_yaw=(RI85, 80), hip_roll=(RI115, 64), hip_pitch=(RI115, 30),
    ankle_pitch=(RI115, 30), waist_pitch=(RI85, 110), waist_yaw=(RI85, 80),
)


def drive(item, n, eta=.8):
    return dict(
        sku=item['sku'], source=item['source'], continuous_nm=item['rated_nm']*n*eta,
        peak_nm=item['max_nm']*n*eta, rated_rad_s=item['rated_rpm']*math.pi/30/n,
        no_load_rad_s=item['free_rpm']*math.pi/30/n,
        armature_kgm2=item['rotor_kgm2']*n*n, ratio=n, eta=eta,
        kt_nm_a=item['kt_nm_a'], rated_current_a=item['rms_catalog_a'],
        peak_current_a=item['peak_catalog_a'], rotor_kgm2=item['rotor_kgm2'],
        catalog_motor_kg=item['mass_kg'], nominal_voltage_v=48,
        grade='catalog motor + provisional integral reducer, thermal and gearbox qualification pending',
    )


def main():
    OUT.mkdir(exist_ok=True,parents=True)
    data = dict(
        candidate='gorilla_v10_1', sources_by_motor=dict(ri115=RI115,ri85=RI85),
        motors={k:drive(*v)for k,v in JOINTS.items()},
        accessed='2026-12-12',
        evidence='CubeMars product pages. Dimensions, inertia and weight are motor-only. Rated and free rpm from comparison table for 48 V. Each joint has a single motor. No assumption of continuous peak or assured reversal performance.',
        limits=['Rotor inertia reflected once with ratio squared. Output inertia and bearing masses are accounted in CAD. Gear kinematics and bearing load capability unverified.',
                'Efficiency 0.8 is a design estimate; use measured bidirectional torque-speed and thermal curves before hardware decisions.',
                'No proof that 48 V is maintained under load. Phase resistance differs across catalog tables and no-load reference uses the 48 V row. Confirm winding version, current convention and transient duration.',
                'No rating for integrated brake, gear or feedback in these motor-only sources.'],
    )
    (OUT/'selection.json').write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n')

if __name__=='__main__':main()
