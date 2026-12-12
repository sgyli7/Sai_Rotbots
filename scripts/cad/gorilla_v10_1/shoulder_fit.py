"""Neutral internal shoulder joint lands. No outer arch edits. All dimensions mm."""
from coolant_tools import *
from v101_kit import Kit,mirror_x
FIELD=H/'field/posed'
OUT=H/'shoulder_fit_work'
def src(n):
    if n=='torso_flank_bulkhead_frame':return bd.import_brep(H/'parts/coolant'/(n+'.brep'))
    return source(n+'_R')

def ann(a,b,r,ri):return one(cyl(a,b,r).cut(cyl(a,b,ri)))
def xp(a,b,r,ri):return ann((a,-105,1945),(b,-105,1945),r,ri)
def yr(a,b,r,ri):return ann((475,a,1945),(475,b,1945),r,ri)
def zy(a,b,r,ri):return ann((545,-125,a),(545,-125,b),r,ri)

def brace():
    original=src('torso_shoulder_truss_brace')
    frame=src('torso_flank_bulkhead_frame')
    # Both tongues land directly on stationary frame metal, not the nearby
    # damper. Put the far end of each tool inside the frame before trimming.
    def pad(a,b,r):
        blank=cyl(a,b,r)
        cut=sorted(blank.cut(frame).solids(),key=lambda g:g.volume,reverse=True)
        return one(cut[0])
    lower=pad((245,-112,1744),(187,-112,1744),8.)
    upper=pad((320,-207,1932),(320,-186,1932),8.)
    return one(original.fuse(lower,upper))

def yoke():
    rim=one(src('shoulder_yaw_lock_ring').fuse(zy(1872,1878,71.8,61.8)))
    # Attach the moving yaw drum to the two moving roll-arch journals.
    # The pitch carrier and stator are independent. Both external tabs are
    # outboard of their y interval before they climb to the journal seats.
    for a,b in [((506,-186,1878),(497,-198,1905)),((506,-64,1878),(497,-31,1905))]:
        pad=cyl(a,b,8)
        saddle=yr(-260,48,55,.1)
        pad=one(pad.cut(saddle))
        rim=one(rim.fuse(pad))
    return rim

def shapes():
    yield 'torso_shoulder_truss_brace',brace(),'Integral pads bearing on the lower frame web and rear socket web.'
    yield 'torso_shoulder_lock_ring',one(src('torso_shoulder_lock_ring').fuse(xp(348.,356.,81.,77.6))),'Two-sided flange land on the fixed 348 and 356 mm seats.'
    yield 'shoulder_pitch_lock_ring',one(src('shoulder_pitch_lock_ring').fuse(xp(378.,380.,84.,81.6))),'Static shoulder pitch crown against fixed stator.'
    yield 'shoulder_pitch_stator',one(src('shoulder_pitch_stator').fuse(xp(368,371,60,45),xp(380,403,38.8,34.95))),'Fixed socket return and cylindrical journal seat, nominal 0.15 mm radial running gap.'
    yield 'shoulder_pitch_bronze_washer',one(src('shoulder_pitch_bronze_washer').fuse(xp(409.8,412.2,43.,39.))),'Rotating washer seats against the rotating cradle. Static end remains free.'
    shaft=one(src('shoulder_pitch_spline_axle').fuse(xp(342,377,33.75,19),xp(342,357.,35.,31.),xp(413,422.,36.4,33.)))
    yield 'shoulder_pitch_spline_axle',shaft,'Moving hollow extension into the pitch bearing and carrier hub. No spline tooth or press-fit strength claim.'
    yield 'shoulder_roll_drum',one(src('shoulder_roll_drum').fuse(yr(-135,-124,50.6,48.),yr(-87,-76,50.6,48.))),'Two stationary motor-body lands on the fixed pitch-carrier bore. Clear of revolving spindle.'
    yield 'shoulder_roll_drive_hub',one(src('shoulder_roll_drive_hub').cut(cyl((475,-158,1945),(475,-52,1945),16.1))),'Clearance bore around rotating roll spindle, 0.10 mm nominal radial gap.'
    yield 'shoulder_yaw_lock_ring',yoke(),'Twin journal saddles for the moving arch and return to yaw drum.'
    yield 'shoulder_yaw_drive_axle',one(src('shoulder_yaw_drive_axle').fuse(zy(1862.1,1869.9,36.16,33.),zy(1818.3,1819.8,36.02,33.))),'Hollow axle with rolling-bearing shoulder and cylindrical pilot. No rigid tie to the stator.'

def build(tag):
    k=Kit('shoulder_fit')
    if tag!='publish':k.dir=OUT/tag;k.dir.mkdir(exist_ok=True,parents=True)
    for name,s,role in shapes():
        print('built',name,s.is_valid,props(s)[0],flush=True)
        for side in ['R','L']:
            n=name+'_'+side
            r=P[n]
            part=s if side=='R'else mirror_x(s)
            if name=='torso_shoulder_truss_brace'and side=='L':part=max(part.cut(src('torso_flank_bulkhead_frame')).solids(),key=lambda x:x.volume)
            k.add(n,part,r['subassembly'],r['link'],r['material'],r['finish'],role,tol=.03)
    k.details=dict(source_c=hashfile(SRC/'manifest.json'),field=hashfile(FIELD/'manifest.json'),
        unchanged_axes=['pitch','roll','yaw'],qualifier='Assembly clearances and common contact lands only. Bearings and joint drive interfaces need load, fit and retention design.')
    k.done()
if __name__=='__main__':build(sys.argv[1])
