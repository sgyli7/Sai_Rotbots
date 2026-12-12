"""Frame 10.1 mounting, split sensing channels, and neutral rocker instrumentation.
Approximate encapsulated outlines, not calibrated tactile surfaces or load cells.
"""
from parent_cache import *
import gorilla_v10_occt as ck
GREF='https://www.kyowa-ei.com/special/measure-the-future/catalog/kfgs_catalog_1592c_01_jpn.pdf'
PREF='https://www.tekscan.com/index.php/products-solutions/force-sensors/a201'
def make():
    kit=Kit('sense')
    def pair(name,obj,mat,finish,description,sub='arm',link='hand',**attrs):
        for s in ('R','L'):
            kit.add(name+'_'+s,obj if s=='R'else mirror_x(obj),sub+'_'+s,link+'_'+s,mat,finish,description,**attrs)
    # The motor and gear occupy 652..698 inside an existing hollow casting.
    cradle=cx(642.,652.,37,1070,28.5,8.5)
    body=parent('hand_palm_chassis_R')
    keyslot=cx(642.,652.,37,1070,28.55)
    socket=one(body.cut(keyslot))
    pair('hand_palm_chassis',socket,OLDPART['hand_palm_chassis_R']['material'],'graphite','MCP carrier with internal transverse grip pilot')
    pair('arm_grip_cradle',cradle,'alu','iron','Internal grip pilot bonded to palm rear face. Process and removable access pending')
    spool=one(cx(652,700,37,1070,7.8,4).fuse(cx(698,700,37,1070,16,6.8),cx(700,706,37,1070,11,5),cx(706,707,37,1070,16,5)))
    pair('arm_grip_spool',spool,'alu','ash','Grip line drum. Cable end and finger differential are not resolved')
    rubber=parent('hand_palmar_rubber_pad_R')
    left_pad=parent('hand_palmar_rubber_pad_L')
    # Retain curved pad, leave a backing between sensors. Use effective package
    # thickness for the adhesive and outline. No inferred grip qualification.
    bedding=box(637.8,638.,-3,69,1048,1097,r=3,axis=0)
    for j,z in enumerate([1061,1084]):
        patch=box(637.7,638.,6.6,57.4,z-7,z+7,r=1.5,axis=0)
        rubber=one(rubber.cut(patch))
        left_pad=one(left_pad.cut(mirror_x(patch)))
        bedding=one(bedding.cut(patch))
        pair('arm_palmar_force_'+str(j),patch,'FlexiForce A201 high','pcb','Tekscan A201 50.8 mm, local 445 N class with backing allowance, contact indicator only',kg=.00045,basis='size_proxy',ref=PREF)
    # Preserve the left native pad (opposite handed ribs, different volume).
    for side,shape in [('R',rubber),('L',left_pad)]:
        n='hand_palmar_rubber_pad_'+side
        kit.add(n,shape,'arm_'+side,'hand_'+side,OLDPART[n]['material'],'rubber','Original contact surface, recessed sensor backing')
    pair('arm_palmar_adhesive',bedding,'elastomer','basalt','Bond-line allowance between back of pad and palm')
    # Bond strain grids to the upper face of the contact casting. Locate them
    # on uninterrupted lands; area checks against the actual BREP, not its bbox.
    for stem,ys in [('forefoot',[138,210]),('heel',[-63,-163])]:
        name='foot_'+stem+'_chassis_R'
        obj=parent(name)
        for j,y in enumerate(ys):
            for m,sign in enumerate((-1,1)):
                candidates=[]
                for x0 in [89,98,105,78,66,50,37,27,19]:
                    x=400+sign*x0
                    pad=box(x-4.7,x+4.7,y-1.4,y+1.4,22.,22.3)
                    ck.SHAPES=[pad.moved(bd.Location((0,0,-.3))).wrapped,obj.wrapped,pad.wrapped]
                    under=ck.common((0,1))
                    if abs(under.get('common_mm3',0)-pad.volume)>1e-4 or ck.common((2,1)):continue
                    bb=np.array([list(pad.bounding_box().min),list(pad.bounding_box().max)])
                    others=[n for n,p in OLDPART.items() if n!=name and (np.minimum(bb[1],p['bbox_mm'][1])>np.maximum(bb[0],p['bbox_mm'][0])+1e-4).all()]
                    if any(ck.common((2,ck.SHAPES.append(parent(n).wrapped) or len(ck.SHAPES)-1)) for n in others):continue
                    candidates.append((x,pad))
                    break
                assert candidates,(name,j,y)
                x,region=candidates[0]
                pair(f'foot_{stem}_gauge_{j}_{m}',region,'encapsulated foil strain grid','iron','KFGS-5-120-C1-23 9.4 x 2.8 carrier, sealed adhesive depth allowance. Local strain requires load calibration.',sub='leg',link='foot',kg=.00002,basis='size_proxy',ref=GREF)
    kit.details=dict(foot='4 foil locations per rocker. Requires calibration against external force plate, no direct six-axis signal inferred.',hand='Two local contact indicators. No calibrated grip or individual finger tracking.')
    kit.done()
if __name__=='__main__':make()
