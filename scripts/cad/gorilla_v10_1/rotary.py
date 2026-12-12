"""Frame 10.1 neutral lower-body component study. Run after parent_cache.py.

Each original drive cylinder is removed or pocketed, with stationary and moving
portions assigned to the physical joint. No homogeneous solid "actuator_core"
mass remains in the ten selected sites. Mechanical integration is preliminary:
motor solids freeze carrier mass only, armature is accounted in the drive.
"""
from functools import lru_cache,partial
from parent_cache import parent
from v101_kit import *
from rotary_selection import JOINTS,RI115,RI85,OUT,main as selection

SKF='https://cdn.skfmediahub.skf.com/api/public/0901d19680237e2b/pdf_preview_medium/950-710_Nilos_08_pdf_preview_medium.pdf#page=14'
RLS='https://cdn.rls.si/documents/datasheets/MBD07_05_redundant.pdf#page=4'
PALETTE={p['name']:p['finish']for p in json.loads((W/'frame_review/complete/manifest.json').read_text())['parts']}
# Density estimates of sealed cassettes: 55% steel + 7% aluminium peripheral
# structure, remainder lubricant/void for gears. Bearing race packing 65%.
DENS=dict(gear=4500.,bearing=5100.,encoder=1800.,brake=4050.)
@lru_cache(None)
def original(n):
    return one(parent(n))

def radial_disk(axis,start,end,u,v,r,ri,bevel=.0):
    x=cyl(axis,start,end,u,v,r,ri)
    if bevel:
        x=one(x.chamfer(bevel,None,x.edges().filter_by(bd.GeomType.CIRCLE)))
    return x

def on_left(sh):
    return one(mirror_x(sh))

class Joint:
    def __init__(self,k,jn,group,fixed,output):
        self.k,self.jn,self.group,self.fixed,self.output=k,jn,group,fixed,output
        self.sides=('R','L')if not jn.startswith('waist') else ('',)
        self.sku,self.ratio=JOINTS[jn]
        self.data={'motor':self.sku['sku'],'ratio':self.ratio,'fixed_link':fixed,'output_link':output,
                   'inputs':[],'additions':[]}
        k.details['sites'][jn]=self.data
    def emit(self,stem,shape,mat,tone,purpose,*,kg=None,basis='CAD',ref='',comment='',link=None,replace=False):
        for side in self.sides:
            suffix='_'+side if side else ''
            n=stem+suffix if replace else 'rotary_'+self.jn+'_'+stem+suffix
            link0=link or self.fixed
            body=link0 if link0 in ('pelvis','waist_intermediate','torso')else link0+suffix
            if replace:
                assert n in OLDPART,n
                body=OLDPART[n]['link']
                group=OLDPART[n]['subassembly']
                self.data['inputs'].append(n)
                tone=PALETTE[n]
            else:
                group=self.group+suffix
                self.data['additions'].append(n)
            if isinstance(shape,dict):
                sh=shape[side]
            else:sh=shape if side!='L' else on_left(shape)
            self.k.add(n,sh,group,body,mat,tone,purpose,kg=kg,basis=basis,ref=ref,comment=comment,tol=.045)
    def replace(self,stem,sh,purpose,mat='alu'):
        self.emit(stem,sh,mat,None,purpose,replace=True)
    def budget(self,role,shape,purpose,link=None,tag='',source=''):
        density=DENS[role]
        notes=f'{density:.0f} kg/m3 effective pack, unmeasured. Bearing interfaces and tolerances pending. No independent wire or board mass.'
        desc={'gear':f'Custom {self.ratio}:1 annular drive volume','bearing':'Bearing envelope',
              'encoder':'Sensing ring and carrier allowance','brake':'Spring holding element allowance'}[role]
        finish={'gear':'iron','bearing':'nickel','brake':'flint','encoder':'pcb'}[role]
        self.emit(role+tag,shape,desc,finish,purpose,kg=props(shape)[0]*density*1e-9,
                  basis='budget',ref=source,comment=notes,link=link)
    def small_motor(self,shape):
        # The RI85 cavity is the maximum annular envelope, not OEM solids.
        assert self.sku==RI85
        assert abs(shape.volume/(math.pi*(42.5**2-26**2)*31.5)-1)<1e-6
        self.emit('motor',shape,RI85['sku'],'nickel','Welded motor installation envelope. Bore reserved for hub.',
                  kg=RI85['mass_kg'],basis='size_proxy',ref=RI85['source'],
                  comment='Stator and rotor lumped for body mass. Full velocity reflected separately. Cable exit pending.')
    def large_motor(self,origin,rot):
        # Catalog envelope, including its clear bore. The explicit two ring
        # masses are inherited from the earlier manufacturer STEP calibration.
        for tag,r,ri,length,offset in [('stator',57.5,42.1,42,-3.5),('rotor',41.86,37,32,-2.5)]:
            ref='thigh_knee_medial_ri115_'+tag+'_R'
            prototype=cx(offset-.5*length,offset+.5*length,0,0,r,ri)
            placed=one(bd.Pos(*origin)*rot*prototype)
            self.emit(tag,placed,RI115['sku'],'nickel' if tag=='stator'else'bronze',
                      'RI115-PH '+tag+' nominal pack. Input inertia in drive.',
                      kg=OLDPART[ref]['mass_kg'],basis='size_proxy',ref=RI115['source'],
                      comment='Catalog OD, bore and motor mass. Effective rings split by RI115 STEP volumes. No stock connector details. Rotor mass included once.')
    def reaction_ring(self,stem,shape,note,mat='steel'):
        self.emit(stem,shape,mat,'ash',note,link=self.output)

def pitch(k):
    j=Joint(k,'hip_pitch','leg_upper','thigh','hip_roll')
    disk=partial(radial_disk,0,u=0,v=1295)
    def d(x,y,r,ri=0,c=0):return disk(x,y,r=r,ri=ri,bevel=c)
    old=original('hip_pitch_drum_R')
    jacket=one(old.cut(d(320,402,72.5)))
    j.replace('hip_pitch_drum',jacket,'Thigh finned housing bored for concentric inboard reaction drive')
    # Reaction spindle rides on hip roll, attached at the flat X=312 carrier face.
    mount=one(d(312,314.85,50,34.2).fuse(d(314,355.85,35.8,34.2),d(324.45,355.85,37.5,34.2)))
    j.reaction_ring('reaction',mount,'Static torque return to hip roll carrier, independent of the moving OD68 shaft')
    j.budget('bearing',d(325,335,47.5,37.5),'Thrust bearing allocation 75/95/10',link=j.output,tag='_in')
    j.budget('bearing',d(345.75,355.75,47.5,37.5),'Radial bearing allocation 75/95/10',link=j.output,tag='_out')
    j.budget('gear',d(325,356.3,72.5,47.5),'Short annular gear envelope outside the reaction support pair, no gear mesh claim')
    j.emit('transition',d(356.3,357.5,72.5,40),'alu','iron','Input-side seat and separation land')
    j.large_motor((375,0,1295),bd.Rot(0,180,0))
    j.emit('cooling',d(357.7,399.65,60.0,57.5),'alu','iron','Thermal liner at stator diameter')
    j.budget('brake',d(358,383,72.5,60.2),'Annular holding brake outer bay, installation allowance')
    j.budget('encoder',d(383,389,72.5,60.2),'Outer encoder track volume, actual ring ID to be confirmed')
    j.emit('ring',d(389,399.65,72.5,60.2,1.0),'alu','iron','Inboard closure between cooling liner and bearing outer shell')
    j.emit('rotor_sleeve',d(355.85,392,37,35.95),'steel','ash','Input tube on rotor, reference surface at r37')
    j.data['axis']={'origin_mm':[318,0,1295],'rotation':'X','motor_bore_mm':74,'jacket_bore_mm':145}

def ankle(k):
    j=Joint(k,'ankle_pitch','leg','shin','forward_drive')
    def d(x,y,r,ri=0,c=0):return radial_disk(0,x,y,55,449,r,ri,c)
    old=original('forward_shin_motor_housing_R')
    jacket=one(old.cut(d(360,440,60.5)))
    j.replace('forward_shin_motor_housing',jacket,'Shin-mounted ankle motor jacket bored for separate input and output')
    j.large_motor((388.85,55,449),bd.Rot(0,0,0))
    j.emit('cooling',d(364.35,406.5,60.5,57.5),'alu','iron','Stator cooling liner on finned housing')
    j.emit('rotor_sleeve',d(370,408,37,34.6),'steel','ash','RI115 rotor pilot around output support bore')
    j.emit('seat',d(406.5,408,60.5,37.15),'alu','iron','Input and reduction stages separated by a local seat')
    j.budget('gear',d(408,435.55,60.5,24),'Reduced carrier volume concentric with OD33.8 drive shaft')
    j.budget('brake',d(370,390,34.6,18.1),'Holding allowance inside rotor bore')
    j.budget('encoder',d(390,397,34.6,18.1),'Encoder and shield allocation around returning crank shaft')
    j.budget('bearing',d(399,406,23.5,17.5),'61807 dimensional model 35 x 47 x 7',tag='_in', source=SKF)
    j.budget('bearing',d(428,435,23.5,17.5),'61807 dimensional model 35 x 47 x 7',tag='_out', source=SKF)
    j.emit('outer_seat',d(397,408,34.6,23.5),'alu','iron','Motor-side pilot for inboard 61807')
    j.emit('outer_race',d(408,435.55,24,23.5),'steel','ash','Reduction-side bearing land')
    j.reaction_ring('shaft_land',d(390,435.65,17.5,16.9),'Stepped bearing sleeve on existing ankle shaft')
    j.data['axis']={'origin_mm':[400,55,449],'rotation':'X','motor_bore_mm':74,'jacket_bore_mm':121}

def roll(k):
    j=Joint(k,'hip_roll','leg_upper','hip_yaw','hip_roll')
    def d(y0,y1,r,ri=0,c=0):return radial_disk(1,y0,y1,258,1320,r,ri,c)
    # Rear coaxial drive shares the yaw fork. Keep the old 64 mm finned
    # ring on its output side and give it an independent torque spindle.
    j.replace('hip_roll_drum', original('hip_roll_drum_R'),'Original external Ø64 hub reused as output lug, no packed motor mass')
    j.replace('hip_yaw_cross_pin', d(-74,-55.65,17.92,16.1),'Rear hollow journal bushing for driven spindle','bronze_bushing')
    j.emit('front_bush',d(-14.35,4,17.92,16.1),'bronze_bushing','alloy','Forward journal bushing on the opposite fork cheek')
    j.reaction_ring('spindle',d(-143,4,16,6.8,.4),'Independent hollow through shaft from posterior reducer into roll lugs')
    j.reaction_ring('spline',d(-55,-15,18,16),'Structural spline sleeve in original OD64 drum')
    # Replace rear cap by a tie collar between the yaw fork and the control unit.
    tie=one(d(-107,-74,26,16.25).fuse(d(-109,-104,32,16.25)))
    j.replace('hip_roll_cap_rear',tie,'Fork nose and rear drive stator mounting flange')
    jacket=one(d(-191,-109,62.6,57.5,1.6).fuse(d(-113,-109,61,24)))
    for yy in (-173.,-164.,-155.,-146.):
        jacket=one(jacket.cut(d(yy-1.6,yy+1.6,65,61)))
    j.emit('housing',jacket,'alu','flint','Concentric rear-mounted roll cartridge housing with cooling grooves')
    j.large_motor((258,-166,1320),bd.Rot(0,0,90))
    j.budget('gear',d(-148,-113,57.5,23.5),'Compact drive envelope on opposite side of the yaw fork')
    j.budget('brake',d(-179,-157,36,17.8),'Rotor-bore holding element envelope')
    j.budget('encoder',d(-157,-149,36,17.8),'Rotor encoder electronics, layout envelope')
    j.emit('rotor_sleeve',d(-184,-148,37,36),'steel','ash','Rotor-bore carrier and primary input')
    j.budget('bearing',d(-136,-129,23.5,17.5),'61807 dimensional model 35 x 47 x 7',tag='_in',source=SKF)
    j.budget('bearing',d(-120,-113,23.5,17.5),'61807 dimensional model 35 x 47 x 7',tag='_out',source=SKF)
    j.reaction_ring('support',d(-143,-112,17.5,16),'Drive support sleeve inside opposed 61807 pair')
    j.emit('closure',d(-195,-191,60.9,19,1.5),'alu','flint','Recessed dark cover over actuator end; central service access')
    j.emit('end',d(-194,-190,19,0,1.2),'alu','iron','Service insert above the unpowered motor end')
    j.data['axis']={'origin_mm':[258,-35,1320],'rotation':'Y','rear_xz_radius_mm':62.6,'projection_y_mm':[-195,-74]}

def yaw(k):
    j=Joint(k,'hip_yaw','leg_upper','pelvis','hip_yaw')
    def d(z0,z1,r,ri=0,c=0):return radial_disk(2,z0,z1,215,-35,r,ri,c)
    old=original('hip_yaw_drum_R')
    pocket=one(old.cut(d(1369,1470,38.5),d(1406,1470,43.5)))
    j.replace('hip_yaw_drum',pocket,'Retained hip bearing yoke, upper drive seat and bolted root flange','graphic_chalk_white')
    j.budget('gear',d(1369,1406,38.5,32.5),'Yaw reduction bay sharing concentric shaft-bearing support')
    j.budget('bearing',d(1369,1376,32.5,25),'61810 dimensional model 50 x 65 x 7',source=SKF,tag='_lower')
    j.budget('bearing',d(1392,1399,32.5,25),'61810 dimensional model 50 x 65 x 7',source=SKF,tag='_upper')
    j.reaction_ring('race',d(1369,1400,25,24),'Bearing adapter sleeve on existing pivot')
    j.small_motor(d(1406,1437.5,42.5,26))
    j.emit('motor_seat',one(d(1406,1441,43.5,42.5).fuse(d(1426,1441,46,43.2))),'alu','flint','Upper cartridge centred on yaw root at original access port')
    j.budget('encoder',d(1427.5,1437,26,11),'Yaw encoder carrier and pickup reserve')
    j.budget('brake',d(1406,1427.5,26,11.5),'Input brake envelope within rotor bore')
    j.replace('hip_yaw_top_cap',original('hip_yaw_top_cap_R').translate((0,0,31.1)),'Retained original cap on the drive pilot','titanium_satin')
    j.data['axis']={'origin_mm':[215,-35,1385],'rotation':'Z','access_z_mm':1446.5}

def waist_yaw(k):
    j=Joint(k,'waist_yaw','waist_gimbal','pelvis','waist_intermediate')
    def d(z0,z1,r,ri=0,c=0):return radial_disk(2,z0,z1,0,-30,r,ri,c)
    old=original('waist_yaw_stator_drum')
    j.replace('waist_yaw_stator_drum',one(old.cut(d(1436,1474,42.5))),
              'Retained external stator shell bored for 85 mm motor')
    j.small_motor(d(1439.5,1471,42.5,26))
    j.emit('neck',d(1388,1437,42,37.5),'alu','flint','Reduction sleeve within central pelvis pilot')
    j.budget('gear',d(1388,1428,37.5,15),'Yaw reducer nested inside original central pelvis bore')
    j.budget('encoder',d(1428,1437,37.5,15),'Reduction output position ring allocation')
    j.budget('brake',d(1443,1468,26,15),'Concentric input brake reserve')
    j.reaction_ring('spindle',d(1423,1474.2,15,7),'Output spindle retaining the axial routing space')
    j.reaction_ring('boss',d(1471.5,1474.2,33,15),'Seat connecting to the waist gimbal yoke','alu')
    j.data['axis']={'origin_mm':[0,-30,1455],'rotation':'Z'}

def waist_pitch(k):
    j=Joint(k,'waist_pitch','waist_gimbal','waist_intermediate','torso')
    def d(x0,x1,r,ri=0,c=0):return radial_disk(0,x0,x1,-30,1520,r,ri,c)
    old=original('waist_pitch_actuator_drum')
    j.replace('waist_pitch_actuator_drum',one(old.cut(d(-46,46,42.5))), 'Annular waist shell with separate keyed motor bore and terminal shoulders')
    j.small_motor(d(-45.5,-14,42.5,26))
    j.budget('brake',d(-44,-16,26,16.15),'Waist holding feature input-side allocation')
    j.budget('gear',d(-14,28,42.5,16.2),'Hollow reduction bay on torso pitch hinge')
    j.budget('encoder',d(28,36,42.5,16.3),'Output position strip envelope')
    j.budget('bearing',d(37,44,23.5,17.5),'61807 dimensional model 35 x 47 x 7',source=SKF)
    j.emit('carrier',d(36,46,42.5,23.5),'alu','iron','Full radial seat retained over 61807 bearing')
    j.reaction_ring('pilot',d(36,46,17.5,15.85),'Turned spacer at position readout')
    j.reaction_ring('spindle',d(-49.5,49.5,15.85,7),'Torque tube linked to the paired torso inner cheeks')
    j.data['axis']={'origin_mm':[0,-30,1520],'rotation':'X'}

def build():
    k=Kit('rotary')
    k.details=dict(sites={},estimated_bulk_densities=DENS,selection_sha256=hashfile(OUT/'selection.json'),
                   catalog='selection.json',scope='Mechanical packaging and tentative dynamics only. No certified transmission, heat, loaded or electrical fit. Brake, encoder, bearing and gear budgets are separate occurrences. No driver cards or wire bundles here.')
    for f in (pitch,ankle,roll,yaw,waist_yaw,waist_pitch):
        print('Building',f.__name__,flush=True)
        f(k)
    k.done()
if __name__=='__main__':
    selection()
    build()
