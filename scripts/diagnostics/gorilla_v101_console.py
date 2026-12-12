"""Generate a self-contained, no-network service display from signed C trajectories and air sizing."""
import hashlib
import json
from pathlib import Path
import numpy as np
import argparse

ROOT=Path(__file__).resolve().parents[2]
X=ROOT/'artifacts/gorilla_v0_2/v10_1'
R=ROOT/'robots/gorilla_v0_2'
DEF=ROOT.parent/'Sai_Lab/Bevy_Sim2Sim/artifacts/gorilla_v10_1_intake/revision_c/results'
def sha(f): return hashlib.sha256(f.read_bytes()).hexdigest()
def load(p): return json.loads(p.read_bytes())

def build(results,dest):
    seal=load(results/'receipt.json')
    assert not seal['ppo_started']and not seal['hardware_release']
    assert sha(results/'receipt.json')==sha(R/'evidence/v10_1/contact/receipt.json')
    trials={};fingerprints={}
    for k,j,n in [('nominal',0,'motion'),('heavy',1,'motion'),('heavy',2,'motion'),('heavy',1,'touchdown')]:
        f=results/'cpu'/k/(n+'.npz')
        key=str(f.relative_to(results))
        assert sha(f)==seal['result_files'][key]
        fingerprints[key]=sha(f)
        samples=np.load(f,allow_pickle=False)
        strikes=samples['saturated'][:,j]
        assert strikes.shape[1]==30
        ix=load(R/'models/full/gorilla_v10_1'/k/'contract.json')['actuator_order']
        p=samples['power' if n=='touchdown' else 'power_peak'][:,j,0]
        counts=strikes.sum(axis=0)
        trials[f'{k}_{j}_{n}']=dict(kg=seal['masses_kg'][k],period_ms=1 if n=='touchdown' else 20,
            data=np.column_stack([p,samples['contacts'][:,j,:2],strikes.sum(axis=1)]).round(2).tolist(),
            counts={ix[a]:int(counts[a]) for a in counts.argsort()[::-1] if counts[a]},
            peaks=int(strikes.any(axis=1).sum()),measurement='peak within control interval' if n=='motion' else 'physics sample')
    # The 26-drive fixed-pose service model deliberately uses a different ABI.
    import mujoco as mj
    service=results.parents[1]/'service'
    sv=load(service/'receipt.json')
    assert sv['standard_pass'] and sv['n_accepted']==24
    root=service/'input'
    table=load(root/'controller_constants.json')
    for scenario,j in [('nominal',1),('heavy',5)]:
        f=service/'results/cpu'/(scenario+'.npz')
        raw=np.load(f,allow_pickle=False)
        summary=load(f.with_suffix('.json'))
        assert summary['trace_sha256']==sha(f)
        xml=root/scenario/'fixed_pose.xml'
        assert sha(xml)==summary['xml_sha256']
        m=mj.MjModel.from_xml_path(str(xml))
        ids=m.jnt_dofadr[m.actuator_trnid[:,0]]
        eff=np.array([table['motors'][m.actuator(i).name]['eta'] for i in range(m.nu)])
        aux=table['bus' if j<3 else 'bus_hot_low']['aux_w']
        ti=raw['ticks']
        rows=[]
        for t,row in zip(ti,raw['states'][:,j]):
            if t%20: continue
            assert len(row)==1+m.nq+m.nv+m.nu and m.nu==26
            v=row[1+m.nq:1+m.nq+m.nv][ids]
            estimate=aux+np.sum((v*row[-m.nu:]).clip(min=0)/eff)
            vals=raw['loads'][t,j,:4]
            assert not raw['clips'][t:t+20,j].any()
            rows.append([round(estimate,2),round(vals[:2].sum(),2),round(vals[2:].sum(),2),0])
        assert len(rows)==250 and max(r[0] for r in rows)<=raw['power'][j,0]+.02
        trials['service_'+scenario]=dict(kg=summary['mass_kg'],data=rows,period_ms=20,counts={},peaks=0,axes=26,
           model=sv['model_pin'],measurement='20ms samples. Positive mechanical power over efficiency plus auxiliary budget. No hold or unmeasured loss credit.')
        fingerprints['service/'+scenario]=sha(f)
    air=X/'air_work/posed/debug.json'; screen=X/'touch_work/screen.json'
    obj=dict(records=trials,air=load(air)['circuits'],panel=load(screen)['component'],
             model=seal['pin'],source=dict(samples=fingerprints,air=sha(air),panel=sha(screen),receipt=sha(results/'receipt.json')))
    page=Path(__file__).with_suffix('.html').read_text()
    dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_text(page.replace('/*DATA*/null',json.dumps(obj,ensure_ascii=False,allow_nan=False).replace('</','<\\/')))
    dump=X/'field/bench';dump.mkdir(exist_ok=True,parents=True)
    (dump/'trace.json').write_text(json.dumps(obj,indent=2,ensure_ascii=False,allow_nan=False))
    print(dest,len(trials),sha(dest))
if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('--results',type=Path,default=DEF)
    a.add_argument('--out',type=Path,default=R/'design/v10_1/console.html')
    p=a.parse_args();build(p.results,p.out)
