"""Dimensional design and analytical limits for the V10.1 dual input knee.
Mass, coordinates and input torque use the released connector motor; the
custom cycloidal stage, spring and bearing fits remain engineering candidates.
"""
import math
from itertools import product
from scipy.optimize import brentq
import numpy as np
from pathlib import Path
import json

P = Path(__file__).resolve().parents[3] / 'artifacts/gorilla_v0_2/v10_1/knee_work'
RATIO, RATE, E, PC, PIN = 32, 310., .90, 60.5, 3.1
SLOT, PEG, NP, DISK_GAP = 48.8, 4.1, 10, .055
TC, LENGTH, G, CLEAR = 6, 275., 41000., .30
MOTOR='https://www.cubemars.com/product/ri115-ph-kv40-potting-frameless-torque-motor.html'
TITANIUM='https://www.carpentertechnology.com/hubfs/7407324/Material%20Saftey%20Data%20Sheets/Ti%203Al-8V-6Cr-4Mo-4Zr.pdf#page=3'
SKF='https://cdn.skfmediahub.skf.com/api/public/0901d196803e7d9e/pdf_preview_medium/0901d196803e7d9e_pdf_preview_medium.pdf#page=96'
RLS='https://www.rls.si/cn/fileuploader/download/download/?d=0&file=custom%2Fupload%2FMBD01_05.pdf#page=3'
ROLL='https://www.lily-bearing.com/products/rn-3x9-8-bf-g2/'

def polar(a,b):
    return math.pi*(b**4-a**4)/2

def tube_plan(rate=RATE):
    if rate==RATE:
        # B: redistribute stiffness toward outer tubes against long-cylinder
        # torsional shell buckling. Keep 310 with the socket and radial returns.
        radii=[8.529,10.547,12.054,13.438,14.801,16.145]
        return [[a,b]for a,b in zip([4.]+[round(r+CLEAR,3)for r in radii[:-1]],radii)]
    return equal_stress_tubes(rate)

def equal_stress_tubes(rate):
    # Other variants are the historical equi-shear comparison population.
    # c = J/r in mm^3, G in N/mm². Diameters rounded to 2 microns.
    def solve(c,geo=False):
        a=4.; rows=[]
        for _ in range(TC):
            b=brentq(lambda x:polar(a,x)-c*x,a,40)
            rows.append([a,b])
            a=b+CLEAR
        if geo:return rows
        return 1/sum(LENGTH/G/polar(a,b) for a,b in rows)/1000-rate
    c=brentq(solve,30,3000)
    return [[round(x,3)for x in r]for r in solve(c,True)]

def compliance(rows,g=G,length=LENGTH,dev=0):
    # Deviations expressed as adverse *radius* errors on each machined face.
    return 1/sum(length/g/polar(a-dev,b+dev) for a,b in rows)/1000

def series_full(rows,g=G,length=LENGTH,dev=0):
    # Radial torque traverses the five end collars in shear.
    # c_rad = integral dr /(2*pi*r**3*G*b) using RMS wall radius.
    radii=[((a-dev,b+dev))for a,b in rows]
    centers=[math.sqrt((a*a+b*b)*.5)for a,b in radii]
    c=sum((length+(12.15 if i==0 else 0))/g/polar(a,b)
          for i,(a,b)in enumerate(radii))
    c+=(1/centers[0]**2-1/centers[-1]**2)/(4*math.pi*g*9)
    return 1e-3/c

def spring(rate=RATE):
    rows=tube_plan(rate)
    tau=lambda t,a,b:abs(t*1000*b/polar(a,b))
    # Worst mixed production corners: selected thin tube, others thick.
    cases=[]
    for mask in product([-.025,.025],repeat=TC):
        r=[[a-d,b+d]for (a,b),d in zip(rows,mask)]
        k=compliance(r,43000,LENGTH-.5)
        cases.append(max(tau(k,*z)for z in r))
    k=series_full(rows)
    radii=[dict(ri_mm=a,ro_mm=b,section_mm2=math.pi*(b*b-a*a),J_mm4=polar(a,b),
                thickness_mm=b-a,k_Nm_rad=G*polar(a,b)/LENGTH/1000)for a,b in rows]
    stress=[dict(angle_deg=deg,torque_nm=k*math.radians(deg),stored_energy_J=k*math.radians(deg)**2*.5,
                 max_nominal_MPa=max(tau(k*math.radians(deg),a,b)for a,b in rows),
                 max_mixed_envelope_MPa=max(cases)*math.radians(deg))for deg in [44.,60.,75.55,85.,90.,105.,115.]]
    return dict(target_Nm_rad=rate,k_Nm_rad=k,travel_mm=LENGTH,inner_clearance_mm=CLEAR,
                straight_only_Nm_rad=compliance(rows),
                series_min_Nm_rad=series_full(rows,39000,LENGTH+.5,-.025),
                series_max_Nm_rad=series_full(rows,43000,LENGTH-.5,.025),
                straight_min_Nm_rad=compliance(rows,39000,LENGTH+.5,-.025),
                straight_max_Nm_rad=compliance(rows,43000,LENGTH-.5,.025),
                steel_effective=False,layout=radii,tube_loads=stress,
                straight_mass_kg=sum(q['section_mm2'] for q in radii)*LENGTH*4820e-9,
                minimum_radial_after_size_allowance_mm=CLEAR-.05,
                bore_margin_mm=18-rows[-1][-1],material='Ti-3Al-8V-6Cr-4Mo-4Zr aged, G 39..43 GPa',
                source=TITANIUM,scope='Straight tubes plus nominal seat extension and approximate radial returns. Mixed corner stress conservatively ignores added end compliance. Radius uncertainty ±0.025 mm, engaged length ±0.5 mm. Free at 0 degrees. No certified joint fixity, torsional buckling, cyclic shear allowable, processing variation, dynamic damping or end stress concentration.')

def disc_points(t,ratio=RATIO):
    n=ratio+1
    # In disc coordinates, a fixed pin centre traces a curtate epitrochoid.
    # Offset this path along its outward normal by pin radius plus clearance.
    r=PC*np.exp(1j*t)
    e=E*np.exp(1j*n*t)
    p=r-n*e
    return r-e-(PIN+DISK_GAP)*p/abs(p)

def variants():
    out=[]
    for n in (30,32,35,36,40,50,56):
        t=np.linspace(0,2*math.pi/n,4001)
        z=disc_points(t,n)
        pitch=2*PC*math.sin(math.pi/(n+1))
        out.append(dict(ratio=n,output_rated_nm_pair=2*5.5*n*.8,output_peak_nm_pair=2*16*n*.8,
            no_load_rad_s=1920*math.pi/30/n,rated_rad_s=1430*math.pi/30/n,
            input_rpm_4p98=4.98*30*n/math.pi,rotors_only_kgm2=2*.0003461*n*n,
            pin_spacing_mm=pitch-2*PIN, minimum_phase_step_rad=float(np.min(np.diff(np.unwrap(np.angle(z))))),
            input_rpm_4p98_exceeds_48V_no_load=4.98*30*n/math.pi>1920))
    return dict(springs=[spring(rate)for rate in (250.,280.,310.,330.,350.)],
                gears=out, source=MOTOR, note='Candidate sensitivity only. Recheck roller pitch, profile and output rating after any ratio or motor change.')
if __name__=='__main__':
    P.mkdir(exist_ok=True,parents=True)
    data=variants()
    (P/'variants.json').write_text(json.dumps(data,indent=2)+'\n')
    print(json.dumps(spring(),indent=2))
    print(data['gears'])
