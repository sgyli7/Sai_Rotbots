"""Nominal dry/wet package receipt. No measured pressure or thermal data."""
from coolant_tools import *
from coolant_build import DDC

def hydraulic(q,scale):
    # Reference scenario only. Pressure path includes ONE of two parallel
    # branches and ONE of twelve parallel transverse channels. SI internally.
    rho,mu=1000.,.001
    def leg(dmm,lmm,n,k,area=None):
        d=dmm/1000.;a=math.pi*d*d/4 if area is None else area/1.e6
        v=q/60000./(a*n);re=rho*v*d/mu
        lam=64./re;turb=.3164*re**(-.25)
        f=lam if re<2000 else max(lam,turb)
        return dict(Re=re,velocity_m_s=v,dp_Pa=(lmm/dmm*f+k*scale)*rho*v*v/2)
    result={'collector_suction':leg(9.6,92,1,2.4),'hot_and_plate':leg(9.2,1500,1,14.),
            'single_branch':leg(7.4,630,2,14.),'parallel_tube':leg(2*6*1.42/(6+1.42),106,24,2.5,6*1.42),
            'return':leg(23,460,2,3.)}
    return dict(flow_L_min=q,K_scale=scale,assumed_W_per_K=rho*4180*q/60000,dp_Pa=sum(t['dp_Pa']for t in result.values()),by_section=result)

def main():
    wet=json.loads((W/'wet_audit.json').read_text())
    dry=json.loads((W/'check_final.json').read_text())
    fluid=json.loads((W/'fluid.json').read_text())
    a=H/'parts/coolant'
    assert wet['kit_sha256']==dry['kits']
    for key,h in dry['kits'].items():assert hashfile(H/'parts'/key/'index.json')==h
    assert all(len(r)==1 for r in wet['records']+dry['pairs'])
    assert all(r['area_mm2']>1. and r['solid_count']==1 and r['valid'] for r in wet['ports'])
    def test(name):
        p=source(name)
        return [dict(centre=list(f.center()),interior_loops=len(f.inner_wires()),area=f.area)
            for f in p.faces()if f.geom_type.name=='PLANE']
    original={n:test(n) for n in [D+'coolant_return_R',D+'collector_ferrule_R',D+'cooler_ferrule_R',
             D+'collector','torso_coolant_manifold_R']}
    pad=bd.import_brep(a/'coolant_compute_TIM.brep')
    gaps=[pad.distance(source('rack_agx_devkit')),pad.distance(bd.import_brep(a/'coolant_compute_plate.brep'))]
    assert max(gaps)<1.e-6
    inputs=dict(kit=hashfile(a/'index.json'),fluid=hashfile(W/'fluid.json'),wet=hashfile(W/'wet_audit.json'),dry=hashfile(W/'check_final.json'))
    out=dict(sha=inputs,original=original,wet_nodes=wet['cavities'],direct_faces=len(wet['ports']),
        coolant_kg=fluid['total_kg'],dry_pairs=len(dry['pairs']),wet_pairs=len(wet['records']),pad_gap_mm=gaps,
        pad_nominal_contact_mm2=84*106,pump_ref=DDC,assumptions='Illustrative flow imposed, equal branch split and channel split, water proxy rho=1000 kg/m3 mu=1 mPa s. Darcy screening with rounded path lengths, smooth walls and assumed fitting losses scaled by 0.5/1/2. No pump curve intersection, air resistance, electrical loading or junction temperature inferred.',
        flows=[hydraulic(q,k)for q in [.5,1.,1.5,2.,2.5]for k in [.5,1.,2.]])
    dump(W/'receipt.json',out)
    print(gaps,out['coolant_kg'],[(x['flow_L_min'],round(x['dp_Pa'],1))for x in out['flows']])
if __name__=='__main__':main()
