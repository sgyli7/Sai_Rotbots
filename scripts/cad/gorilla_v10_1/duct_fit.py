"""Frame 10.1 hidden bonded rear support lands. All dimensions in neutral mm."""
from air import *
import gorilla_v10_occt as ck
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from functools import lru_cache
import sys
import json

OUT=H/'duct_fit_work'
OUT.mkdir(exist_ok=True,parents=True)
DIR=H/'parts/duct_fit'
MASTER=H/'field/posed/manifest.json'
FIELD=json.loads(MASTER.read_text())
INDEX={r['name']:r for r in FIELD['parts']}
K={n:INDEX[n].get('h1',{}).get('kit')for n in INDEX}
P='torso_dorsal_'
MIDDLE=bd.Axis((0,-410,1980),(1,0,0))
@lru_cache(None)
def solid(n):
    f=SRC/'native'/(n+'.brep')
    kit=K.get(n)
    if kit and (H/'parts'/kit/f.name).is_file():
        f=H/'parts'/kit/f.name
    return one(bd.import_brep(f))

def build():
    k=Kit('duct_fit')
    records=[]
    def pair(stem,sh,a,b,mat='alu',trim=False,mirrored=True):
        a,b=P+a,(b if b.startswith('torso_') else P+b)
        if trim:
            sh=one(sh.cut(solid(a),solid(b)))
        print(stem,round(sh.volume,2),flush=True)
        for side in ('R','L')if mirrored else ('R',):
            name='duct_fit_'+stem+('_'+side if mirrored else '')
            piece=sh if side=='R'else mirror_x(sh)
            targets=[x if side=='R'else x.replace('_R','_L')for x in (a,b)]
            if stem=='elbow_land' and side=='L':
                piece=one(box(-278,-269,-266,-257,1971,1985,1,0).cut(solid(targets[0]),solid(targets[1])))
            k.add(name,piece,'torso_mechanics','torso',mat,'carbon',
                     'Conformal bonded land between '+' and '.join(targets),tol=.025)
            records.append(dict(member=name,targets=targets))
    for j,z in enumerate([1836,1956]):
        pair('pull_saddle_'+str(j),box(136,154,-355,-345,z-8,z+8,2,1),
             'service_rail_R','intake_plenum_R',trim=True)
    for j,z in enumerate([1783,1971]):
        pair('plenum_key_'+str(j),box(96,103,-341,-326,z,z+22,2,0),
             'spine','intake_plenum_R',trim=True)
    pair('yoke_key',box(128,162,-312,-306,1721,1732,1,1),
         'intake_plenum_R','lower_yoke_R',trim=True)
    pair('frame_pad',box(127,163,-301,-294,1743,1745,.7,2),
         'lower_yoke_R','torso_flank_bulkhead_frame')
    pair('elbow_land',box(272,278,-266,-257,1971,1985,1,0),
         'side_elbow_R','torso_flank_bulkhead_frame',trim=True)
    for j,z in enumerate([1834,1914]):
        pair('inlet_bed_'+str(j),box(224,226,-379,-373,z,z+26,.75,0).rotate(LOWER,17),
            'side_duct_R','inlet_ring_R','elastomer')
    for j,z in enumerate([1650,1740]):
        pair('slot_bed_'+str(j),box(-26,26,-408,-405,z,z+2,.55,2).rotate(MIDDLE,15),
             'spine','exhaust_trim','elastomer',mirrored=False)
    for j,z in enumerate([1810,1898]):
        pair('seal_bed_'+str(j),box(76.7,78,-408,-405,z,z+25,.4,0).rotate(MIDDLE,15),
             'spine','door_seal','elastomer')
    k.details=dict(input=hashfile(MASTER),records=records,frame_tag='root',scope='No edits to parent hardware, cooling or moving surfaces. Nominal bond interfaces; adhesive process, tolerances and service pull loads unqualified.')
    k.done()

def check():
    data=json.loads((DIR/'index.json').read_text())
    rows={**C,**data['modules']}
    for selected in ('coolant','air','touch','touch_fix'):
        path=H/'parts'/selected/'index.json'
        if path.exists():rows.update(json.loads(path.read_text())['modules'])
    for n,r in data['modules'].items():
        K[n]='duct_fit'
    contacts=[];clashes=[];amount=0
    for member in data['extra']['records']:
        a=member['member']
        lo,hi=np.asarray(rows[a]['bbox_mm'])
        for b,r in rows.items():
            if b==a:continue
            u,v=np.asarray(r['bbox_mm'])
            if np.min(np.minimum(v,hi)-np.maximum(u,lo))<-.01 and b not in member['targets']:continue
            amount+=1
            ck.SHAPES=[solid(a).wrapped,solid(b).wrapped]
            r=ck.common((0,1))
            if r.get('common_mm3',0)>1.e-4 or 'negative_fragments_mm3'in r or 'error'in r:
                rec=dict(a=a,b=b,**r);clashes.append(rec);print('collision',rec,flush=True)
            if b in member['targets']:
                distance=BRepExtrema_DistShapeShape(*ck.SHAPES).Value()
                contacts.append(dict(member=a,target=b,gap_mm=distance))
                if distance>.0001:print('gap',a,b,distance,flush=True)
    dump(OUT/'checks.json',dict(kit=hashfile(DIR/'index.json'),count=amount,contacts=contacts,issues=clashes))
    print('done',len(clashes),len(contacts),flush=True)
if __name__=='__main__':
    build();check()
