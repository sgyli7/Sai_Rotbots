"""Reconcile torsion, gear load paths and lost-motion sensitivity for V10.1.
Nominal calculations must not be used as manufactured ratings or life data.
"""
import json
from itertools import product
from pathlib import Path
import math
import numpy as np
from scipy.optimize import brentq
from knee_design import *
from knee_phase import shape_geometry, gap_eval, circles,centers,load
from v101_kit import H,hashfile,dump

LONG_TUBE='https://ntrs.nasa.gov/api/citations/19930084510/downloads/19930084510.pdf#page=49'
BETA='https://www.carpentertechnology.com/hubfs/7407324/Material%20Saftey%20Data%20Sheets/Ti%203Al-8V-6Cr-4Mo-4Zr.pdf#page=6'

def critical(a,b,E,nu=.34):
    # NACA TN 3783 eq.49. Ideal long thin cylinder. Do not extrapolate to
    # short/stubby cores; only late tubes are relevant to this rejection.
    t=b-a;R=(a+b)*.5
    return .272*E/(1-nu**2)**.75*(t/R)**1.5

def torsion(geom):
    rows=[(row['ri_mm'],row['ro_mm'])for row in geom['layout']]
    k=series_full(rows)
    assert len(rows)==6
    vals=[]
    for j,(a,b)in enumerate(rows):
        radii=[[c-d,e+d]for (c,e),d in zip(rows,[.025 if i!=j else -.025 for i in range(6)])]
        km=compliance(radii,43000,LENGTH-.5)
        stress=1000*b*k/polar(a,b)
        tm=km*1000*(b-.025)/polar(a+.025,b-.025)
        t=b-a;r=(a+b)*.5
        use=j>=3
        vals.append(dict(number=j+1,thickness_mm=t,radius_mean_mm=r,
                         long_cylinder=LENGTH/r>3*math.sqrt(r/(t-.05)),
                         L_over_r=LENGTH/r,long_min_L_r=3*math.sqrt(r/(t-.05)),
                         stress_mpa_per_rad=stress,upper_bound_mpa_per_rad=tm,
                         nominal_ideal_buckling_mpa=critical(a,b,110000)if use else None,
                         worst_ideal_buckling_mpa=critical(a+.025,b-.025,99000)if use else None))
    angle=[]
    for q in (44.,60.,75.55,83.625,85.,90.,100.,105.,115.):
        x=math.radians(q)
        limiting=[v for v in vals if v['long_cylinder'] and v['worst_ideal_buckling_mpa']]
        angle.append(dict(flexion_deg=q,torque_nm=k*x,energy_J=.5*k*x*x,
                          max_straight_shear_mpa=max(v['stress_mpa_per_rad']*x for v in vals),
                          max_corner_shear_mpa=max(v['upper_bound_mpa_per_rad']*x for v in vals),
                          least_ideal_buckling_ratio=min(v['nominal_ideal_buckling_mpa']/v['stress_mpa_per_rad']/x for v in limiting),
                          least_corner_buckling_ratio=min(v['worst_ideal_buckling_mpa']/v['upper_bound_mpa_per_rad']/x for v in limiting)))
    angles=[a for a in angle if a['flexion_deg']==85.][0]
    T=math.radians(85.)*series_full(rows,43000,LENGTH-.5,.025)*1000
    interface=[]
    for name,n,r,depth,length in [
        ('spring socket in endbell',12,15.65,2.50,4.90),
        ('outer return spline to through spindle',16,18.68,1.36,8.95),
        ('spring endbell keys in stator',12,67.65,3.30,5.80)]:
        load=T/r
        interface.append(dict(joint=name,keys=n,mean_radius_mm=r,active_height_mm=depth,contact_length_mm=length,load_N=load,
            equal_share_projected_pressure_mpa=load/(n*depth*length),half_share_projected_pressure_mpa=2*load/(n*depth*length)))
    return dict(k_Nm_rad=k,straight_stiffness=compliance(rows),series_min=series_full(rows,39000,LENGTH+.5,-.025),
                series_max=series_full(rows,43000,LENGTH-.5,.025),tubes=vals,checks=angle,interfaces_at_85deg_upper_stiffness=interface)
def gears():
    # Sensitivity to tooth contact distribution, not actual reaction shares.
    J=2*(16*32*.8)
    steel_E_star=210000/(2*(1-.30**2))
    disc=shape_geometry(0)
    minr=float(np.min(disc[2][-2]))
    red=1./(1./PIN+1./minr)
    slots=1./(1/PEG-1./(PEG+E+.07))
    rows=[]
    for pairout in [2*5.5*RATIO*.8,J]:
        T=pairout*1000/2
        for n in [2,3,5]:
            # Total reaction of one stage split equally across n output pins.
            # Nominal line loading assumes both discs share load equally.
            f=T/(SLOT*n)
            # Fixed pin load uses the same n for sensitivity with an assumed
            # effective tangential load radius of 60.5 mm. Oblique loads and
            # bearing life are deliberately not inferred from that force.
            P=T/(PC*n)
            rows.append(dict(pair_drive_torque_nm=pairout,effective_pin_count=n,
                output_force_per_pin_N=f,ring_tangential_force_per_pin_N=P,
                output_pin_bending_simple_cantilever_MPa=32*f*12/(math.pi*(2*PEG)**3),
                pinion_bending_ideal_two_ended_MPa=32*P*23.8/4/(math.pi*(2*PIN)**3),
                hertz_ideal_outer_pin_MPa=math.sqrt(.5*P*steel_E_star/(math.pi*11*red)),
                hertz_ideal_output_pin_MPa=math.sqrt(.5*f*steel_E_star/(math.pi*11*slots)),
                bearing_eccentric_per_disk_screen_N=T/.8/RATIO/E/2,
                projected_two_key_pressure_MPa=T/(24*2*3.99*51)))
    return dict(ideal_steel_E_star_MPa=steel_E_star,profiles_min_arc_radius_mm=minr,
        ring_conservative_reduced_radius_mm=red,output_hole_reduced_radius_mm=slots,rows=rows,
        notes='Steel E=210 GPa, nu=0.30 are screening assumptions. Hertz line-contact uses ideal parallel cylinders, 11 mm shared width per disc, two equal discs and same illustrative number of active pins. Pin bending ignores root fillets, bearing compliance, preload and phase-dependent redistribution. Tooth load direction, contact stiffness and flank load sharing are not solved. Unknown material, hardness, life and manufacturing errors preclude allowable-load verdict.')
def play():
    # With unloaded disc orbit given, find angle from nominal geometry to
    # first contact on either flank. Output pins and fixed ring checked in
    # independent virtual rigid rotations. No joint-bearing play credited.
    pins=centers(circles(load('fixed_pins'),PIN))
    axle=centers(circles(load('cup_face'),PEG))
    data=[]
    for i in [0,1]:
        cen,holes,arc=shape_geometry(i)
        for t in np.linspace(0,math.tau,37):
            shift=cen*np.exp(1j*t)
            q=-t/RATIO
            for sign in (-1,1):
                def clearance(phi):
                    ang=q+sign*phi
                    point=(pins-shift)*np.exp(-1j*ang)+cen
                    return float(gap_eval(arc,point).min()-PIN)
                def pin(phi):
                    point=(axle*np.exp(1j*(q+sign*phi))-shift)*np.exp(-1j*q)+cen
                    return float((PEG+E+.07)-PEG-np.min(abs(point[:,None]-holes),axis=1).max())
                a=brentq(clearance,0,.015);b=brentq(pin,0,.015)
                data.append(dict(disk=i,input_deg=round(math.degrees(t)),direction=sign,
                                 first_tooth_rad=a,output_pin_play_rad=b))
    pair=[]
    for deg in range(0,361,10):
        half=[]
        for sign in (-1,1):
            half.append(min(x['first_tooth_rad']+x['output_pin_play_rad'] for x in data if x['direction']==sign and x['input_deg']==deg))
        pair.append(dict(input_deg=deg,pair_approx_total_play_rad=sum(half)))
    return dict(samples=data,total_per_phase=pair,est_min_to_max_deg=[math.degrees(fn(x['pair_approx_total_play_rad']for x in pair))for fn in [min,max]],
                method='Unloaded gear geometry, 10 degree motor-phase spacing. At fixed eccentric phase find the first flank contact by rotating one disc. Then estimate output dead band from independent output pin motion at that phase. Opposed disks use the smaller sum. These do not replace measured elastic and preloaded backlash.')
def main(archive=P/'revision_a'):
    equi=[dict(ri_mm=a,ro_mm=b) for a,b in equal_stress_tubes(RATE)]
    if (archive/'cad_parameters.json').is_file():
        old=json.loads((archive/'cad_parameters.json').read_text())['spring']['layout']
        assert all(r[k]==s[k] for r,s in zip(equi,old,strict=True) for k in r)
    a=torsion(dict(layout=equi))
    b=torsion(json.loads((P/'cad_parameters.json').read_text())['spring'])
    assert min(v['least_ideal_buckling_ratio']for v in a['checks']if v['flexion_deg']==75.55)<1.
    assert min(v['least_corner_buckling_ratio']for v in b['checks']if v['flexion_deg']==90)>1.30
    q=dict(reference=dict(naca=LONG_TUBE,beta=TITANIUM,beta_dens=BETA),
           kit=hashfile(H/'parts/knee/index.json'),retired=hashfile(archive/'parts/knee/index.json')
           if (archive/'parts/knee/index.json').is_file() else None,
           older_s6=a,active_s6=b,
           method='Six equal-torque tubes, 275 mm each, plus 12.15 mm inner socket extension and five 9 mm thick radial returns. NACA TN 3783 eq.49 ideal elastic long cylinder buckling. E=110 GPa nominal and 99 GPa conservative, nu=0.34 assumed. G=41 GPa nominal plus 39..43 GPa. Radius errors ±.025 mm, length error ±.5 mm. Mixed stiffness conservatively neglects socket and radial compliance for maximum shear.',
           limitations='Only tubes 4 to 6 have long-shell screening for comparison. No imperfection knockdown, torsional yield allowable, temperature correlation, end-joint compliance, welded section, key-root concentration, fatigue allowables, pressure proof or test. Do not use ratios to certify a physical mechanism.',
           gear_load=gears(),lost_motion=play(),experimental_bounds_deg=[-85,0],hardware_authorized=False)
    dump(P/'load_screen.json',q)
    print('stiffness',b['k_Nm_rad'],b['series_min'],b['series_max'])
    print('85 degree',b['checks'][4]);print('pin loading',q['gear_load']['rows'][4]);print('approx play',q['lost_motion']['est_min_to_max_deg'])

if __name__=='__main__':main()
