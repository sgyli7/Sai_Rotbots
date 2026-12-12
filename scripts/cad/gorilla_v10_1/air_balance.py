"""Steady, lumped air-side screening. All K values and derates are estimates.
Never credit the flow-only bound as measured cooling or a heat-exchanger UA.
"""
from air import *
from scipy.optimize import brentq
import math
import argparse

RHO=1.18
CP=1005.
G=9.80665
FACTORS={
    'restricted':dict(speed=.82,K=1.8,p=.74,q=.8,free_fraction=.8),
    'nominal':dict(speed=1.,K=1.30,p=.8,q=.89,free_fraction=1.),
    'catalog_clean':dict(speed=1.,K=1.,p=1.,q=1.,free_fraction=1.),
}

def term(group,tag,k,area,factor=1):
    return dict(group=group,station=tag,k=k,free_mm2=area,velocity_factor=factor)

def perf(kind,flow,f):
    fan=FANS[kind]; parallel=2 if kind=='upper' else 1
    curve=np.array(fan['points'])
    return G*f['p']*f['speed']**2*np.interp(60*flow/parallel/f['q']/f['speed'],curve[:,0],curve[:,1],right=0.)

def simulate(kind,areas,f,open_route):
    a=areas
    if kind=='upper':
        rows=[term('series','front_vanes',1.8,a['front']),
              term('series','core_slot',2.4,a['core']),
              term('series','rising_turn_and_split',2.2,a['neck']),
              term('series','mixing_and_contraction',1.15,a['upper_annulus']),
              term('series','upper_discharge_louvre',2.4,a['upper_grille'])]
    else:
        rows=[term('centre','shared_lower_slots',2.6,a['centre'],2),
              term('centre','riser_two_turns',2.8,a['feed']),
              term('sole','underside_and_elbow',2.6,a['bottom']),
              term('series','heat_exchanger_aperture',3.3,a['exchanger']),
              term('series','plenum_mixing',1.3,a['rear_annulus']),
              term('series','yellow_grille_exit',2.6,a['rear_out'])]
    coeff={k:0. for k in ('centre','sole','series')}
    for r in rows:
        area=r['free_mm2']*1.e-6*f['free_fraction']
        r['R_pa_s2_m6']=.5*RHO*r['k']*f['K']*(r['velocity_factor']/area)**2
        coeff[r['group']]+=r['R_pa_s2_m6']
    ratio={'series':1.}
    r=coeff['series']
    if kind=='rear':
        gr={key:1/math.sqrt(coeff[key])for key in ('centre','sole')}
        rp=1/sum(gr.values())**2
        ratio.update({k:v/sum(gr.values())for k,v in gr.items()})
        r+=rp
    fan=FANS[kind]; count=4 if kind=='upper' else 2
    Q=brentq(lambda q:perf(kind,q,f)-r*q*q,0,.1) if open_route else 0.
    for t in rows:
        q=Q*ratio[t['group']]
        t['local_m3s']=q*t['velocity_factor']
        t['pressure_loss_pa']=q*q*t['R_pa_s2_m6']
        t['mean_m_s']=t['local_m3s']/t['free_mm2']*1.e6/f['free_fraction']
    if open_route:
        assert abs(r*Q**2-perf(kind,Q,f))<.001
        if kind=='rear':
            difference=sum((1 if t['group']=='centre'else -1)*t['pressure_loss_pa']for t in rows if t['group']!='series')
            assert abs(difference)<.001
    return dict(flow_m3_s=2*Q,flow_m3_h=7200*Q,per_side_m3_s=Q,dp_pa=r*Q**2,
                heat_w_at_10k=2*Q*RHO*CP*10,capacity_rate_w_k=2*Q*RHO*CP,
                fan_w=fan['rated_w']*count,fan_max_w=fan['max_w']*count,
                fan_rpm=f['speed']*fan['rpm'],branch_fractions=ratio,stations=rows,
                system_R_per_side_pa_s2_m6=r,operating_intersection=bool(open_route))

def run(folder,preliminary):
    report=json.loads((OUT/'initial.json' if preliminary else folder/'connectivity.json').read_text())
    verify=report['assemblies']['single']
    def floor(path,loc):
        return min(verify['routes'][path+'_'+s]['sections_mm2'][loc] for s in 'RL')
    # Air free sections are velocity references; free passage at the motor
    # excludes the housing and hub. Do not book fan blades as a second K.
    ann=lambda f:math.pi*(FANS[f]['bore']**2-FANS[f]['motor_r']**2)
    a=dict(front=min(floor('upper','entry'),9000.),core=floor('upper','core'),neck=floor('upper','neck'),
           upper_annulus=2*ann('upper'),upper_grille=floor('upper','grille'),
           centre=floor('centre','throat'),feed=min(14*114,floor('centre','crossfeed')),
           bottom=floor('bottom','throat'),exchanger=.675*ann('rear'),rear_annulus=ann('rear'),
           rear_out=min(floor('bottom','outlet_sample'),floor('centre','outlet_sample')))
    if 'geometry' in report:
        g=report['geometry']
        a['exchanger']=min(a['exchanger'],min(v['matrix_min_mm2'] for v in g.values()))
        a['front']=min(a['front'],min(v['front_min_mm2']for v in g.values()))
    scenarios={};circuits={}
    for kind in ('upper','rear'):
        tests=[f'{p}_{s}'for p in (['upper'] if kind=='upper' else ['centre','bottom']) for s in 'RL']
        clear=all(verify['routes'][k]['contiguous'] and verify['routes'][k]['blocker_detected']for k in tests)
        scenarios[kind]={k:simulate(kind,a,v,clear)for k,v in FACTORS.items()}
        nominal=scenarios[kind]['nominal'].copy()
        nominal.update(route_names=tests,count=4 if kind=='upper' else 2,
            route=('front cores to upper grilles' if kind=='upper'else 'shared centre and lower side feed through liquid matrix to yellow-ring grilles'),
            sku=FANS[kind]['sku'],source=FANS[kind]['source'],rated_v=12.,
            uncertainty={k:[scenarios[kind][p][k]for p in ('restricted','catalog_clean')]for k in ('flow_m3_s','dp_pa','heat_w_at_10k')},
            status=('baseline_route_pending_installed_screen'if preliminary else 'connected_geometric_estimate')if clear else 'blocked_or_inconclusive')
        circuits[kind]=nominal
    data=dict(circuits=circuits,air_density_kg_m3=RHO,cp_j_kg_k=CP,inlet_c=25.,nominal_fan_w=13.68,max_fan_w=20.4,
              geometry='revision C with proposed fan and exchanger areas' if preliminary else 'installed static section audit',
              connected=verify['all_routes_contiguous'] and verify['all_blockers_detected'],
              combined_sensible_upper_bound_w_10k=sum(x['heat_w_at_10k']for x in circuits.values()),
              nominal_flow_m3_s=sum(x['flow_m3_s']for x in circuits.values()),
              release=False,scope='Air sensible limit only at assumed 10 K air rise. Only rear is assigned to the liquid loop. No CFD, thermal test, actual fan speed, recirculation, motor cooling or UA approval.',
              basis='Delta 12 V chart points, piecewise-linear interpolation. Operating point at equal fan head and summed local losses. K and reductions are assumptions for stress testing, not published test data. Fan watts are full-speed electrical allocations.',
              method_ref='https://handbook.ashrae.org/handbooks/F25/SI/F25_Ch21/F25_Ch21_si.aspx#eq29',
              report_sha256=hashfile(OUT/'initial.json'if preliminary else folder/'connectivity.json'))
    dump(folder/'sensitivity.json',dict(velocity_reference_areas_mm2=a,scenarios=scenarios,assumptions=FACTORS,
        pressure_rule='K*rho*v^2/2 per element. Nominal asymmetric fan loss factors. Series losses sum; independent shared middle and underside entries have equal plenum pressure. Centre throat carries both branches. Fan curve speed factors: Q~n and P~n^2. Equal left/right flows use smaller measured sections.',
        no_double_count='Two lower feeds per side share one rear fan. Upper fan pair is parallel. Compare 10 K bound as air heat capacity, not as measured heat rejection.'))
    dump(folder/'debug.json',data)
    for k,v in circuits.items():print(k,v['flow_m3_s'],v['dp_pa'],v['heat_w_at_10k'],v['branch_fractions'],flush=True)
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--preliminary',action='store_true')
    ap.add_argument('--folder',type=Path,default=OUT)
    a=ap.parse_args();run(a.folder,a.preliminary)
