"""Check the replacement rear lids with the revised femoral windows and arch."""
from thigh_hatch_recheck import *
from thigh_hatch_bound import prove,cells
OVERLAY=OUT/'adjacent'
def run():
    OVERLAY.mkdir(exist_ok=True,parents=True)
    kit=read(COMPOSITE/'index.json')
    label=identity()
    refreshed={}
    for n,r in kit['modules'].items():
        shutil.copyfile(COMPOSITE/(n+'.brep'),OVERLAY/(n+'.brep'))
    for key in ['pelvis_curve','femoral_curve']:
        d=H/'parts'/key
        label[key]=hashfile(d/'index.json')
        for n,r in read(d/'index.json')['modules'].items():
            f=d/(n+'.brep')
            assert hashfile(f)==r['h1']['brep_sha256']
            shutil.copyfile(f,OVERLAY/f.name)
            kit['modules'][n]=r
            if key=='pelvis_curve':
                b=bound(bd.import_brep(f))
                refreshed[n]=dict(former=cells['parts'][n]['bounds'],actual=b)
                cells['parts'][n]['bounds']=b
    audit=dict(key='adjacent_only',modules=kit['modules'],source=label)
    dump(OVERLAY/'index.json',audit)
    boundCases={side:prove('pelvis',side,15.,.8)for side in 'RL'}
    assert all(x['fully_bound']for x in boundCases.values())
    dump(OVERLAY/'bound.json',dict(inputs=label,changed=refreshed,cases=boundCases,active='Final hatch assembly inside the unchanged mother envelope. Updated arch bounds from the new native BRep.'))
    service.DIR=OVERLAY;service.WORK=OVERLAY
    service.run()
if __name__=='__main__':run()
