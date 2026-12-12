"""Conformal trunnion end pieces. Retain the uninterrupted cheek of the coolant body.
All three contact lands are part of the end piece, no extra simulated joint.
"""
from waist_fit import *
WALL='torso_flank_bulkhead_frame'
CAP='waist_pitch_trunnion_cap_'
CAPKIT=H/'parts/waist_caps'
def build():
    k=Kit('waist_caps')
    # The bulkhead cheek terminates at x84 and is machined flat at z1510.
    # Return the underside of the cap inboard over that edge to locate it
    # on two orthogonal planes. Preserve the existing hex access and rim.
    old=solid(CAP+'R')
    land=one(cx(84,86,-30,1520,25.8,11.).intersect(box(83,87,-57,-3,1511.,1548.)))
    keel=box(75,86,-44,-16,1504,1510,1.8,2)
    foot=box(84,86,-43,-17,1507.,1517.,.85,2)
    final=one(old.fuse(land,keel,foot))
    for n,o in [(CAP+'R',final),(CAP+'L',mirror_x(final))]:
        r=ROWS[n]
        k.add(n,o,r['subassembly'],r['link'],r['material'],r['finish'],
            'Conformal end piece on torso cheek. Radial return locates the underside and an annular land registers on the axial shoulder.',
            comment='Static mating faces for a bonded cover. Bond specification, retention and process qualification open. Primary pivot load remains through the spindle and cheek.')
    k.details.update(source_c=hashfile(S/'manifest.json'),field=hashfile(F/'manifest.json'),
        housing=WALL,interface='Two-plane registration on torso cheek. End trim has no bearing or torque credit.')
    k.done();ix=read(CAPKIT/'index.json')
    total=ix['summary']['kg']
    dump(CAPKIT/'selection.json',dict(groups=[dict(id='waist_caps',sku='Trunnion flange with underside key',grade='geometry',
        basis='Neutral CAD volumes times parent material density.',members=list(k.rows),
        kg=[total*.95,total,total*1.05],source='scripts/cad/gorilla_v10_1/waist_caps.py')],
        replacements={n:[n]for n in k.rows},retired={}))
    for n in k.rows:
        g=one(bd.import_brep(CAPKIT/(n+'.brep')))
        print(n,distance(g,solid(WALL)),common(g,solid(WALL)),flush=True)
if __name__=='__main__':build()
