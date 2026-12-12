"""Probe the moving interfaces, by relative joint transform, in neutral millimetres."""
from shoulder_fit_check import *
from arm_shoulder_probe import motion
from gorilla_v101_motion import save
def run(tag):
    rows,edited,bounds,paths,tf=setup(tag)
    work=[];detail=[];shapes={}
    def index(n):
        if n not in shapes:shapes[n]=len(shapes)
        return shapes[n]
    for side,sign in [('_R',1.),('_L',-1.)]:
        def edge(a,b,axis=None,angles=(0.,),origin=None):
            n=a+side;m=b+side if b!='torso_flank_bulkhead_frame'else b
            for angle in angles:
                t=np.eye(4)[:3]if axis is None else motion(axis,angle*(sign if axis!='x' else 1.),np.array(origin))
                work.append((index(n),index(m),t,True))
                detail.append(dict(pair=[n,m],angle=float(angle),axis=axis))
        for a,b in [('torso_shoulder_truss_brace','torso_flank_bulkhead_frame'),
                    ('torso_shoulder_lock_ring','torso_flank_bulkhead_frame'),
                    ('torso_shoulder_lock_ring','torso_shoulder_socket_housing'),
                    ('shoulder_pitch_stator','torso_shoulder_socket_housing'),
                    ('shoulder_pitch_lock_ring','shoulder_pitch_stator'),
                    ('shoulder_pitch_bronze_washer','shoulder_roll_carrier'),
                    ('shoulder_pitch_spline_axle','shoulder_roll_carrier'),
                    ('shoulder_roll_drum','shoulder_roll_carrier'),
                    ('shoulder_yaw_lock_ring','shoulder_roll_arch'),
                    ('shoulder_yaw_lock_ring','shoulder_yaw_drum')]:edge(a,b)
        for p,q in [('shoulder_roll_carrier','shoulder_yaw_lock_ring'),('shoulder_roll_drum','shoulder_yaw_lock_ring'),
                    ('shoulder_roll_carrier','shoulder_yaw_drive_axle')]:
            edge(p,q,'y',[-12.,-10.,-7.,-4.,-1.,0.,1.2],(475*sign,-105,1945))
        edge('shoulder_roll_drive_hub','shoulder_roll_spindle','y',[-12.,0.,1.2],(475*sign,-105,1945))
        edge('shoulder_pitch_stator','shoulder_pitch_spline_axle','x',[-61.,0.,93.],(395*sign,-105,1945))
        edge('arm_pitch_bearing','shoulder_pitch_spline_axle','x',[-61.,0.,93.],(395*sign,-105,1945))
        edge('arm_yaw_bearing','shoulder_yaw_drive_axle','z',[-36.,0.,2.],(545*sign,-125,1845))
        edge('shoulder_yaw_lock_ring','humerus_outer_cortical_bone','z',[-36.,0.,2.],(545*sign,-125,1845))
    ck.SHAPES[:]=[bd.import_brep(paths[n]).wrapped for n in shapes]
    with get_context('fork').Pool(5)as pool:
        for record,d in zip(detail,pool.imap(exact,work)):
            record.update(d)
            print(record,flush=True)
    save(OUT/tag/'motion.json',dict(scope=__doc__,poses=detail,sources={n:hashfile(paths[n])for n in shapes}))
if __name__=='__main__':run(sys.argv[1])
