"""Reopen the as-exported knee BREPs and solve the internal true-orbit motion.

In a local inboard cartridge, the input turns tor=-ratio*q for knee angle q.
The centred output cup angles follow q. The two disks translate in opposite
orbits of radius e while rotating q; the inner eccentric races turn tor. The
half-turn used to place the opposite cartridge reverses local +X, hence q.
"""
from knee import *
from collections import Counter
import itertools
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.GProp import GProp_GProps
from OCP.BRepGProp import BRepGProp
import multiprocessing as mp

parts=H/'parts/knee'
def load(s):
    k='thigh_knee_medial_'+s+'_R'
    pick=parts/(k+'.brep')
    return bd.import_brep(pick) if pick.is_file() else src(k)
def yz(a):
    return a.Y-40+1j*(a.Z-745)
def circles(shape,r=None):
    rows=[e for e in shape.edges() if e.geom_type==bd.GeomType.CIRCLE]
    if r is not None:rows=[e for e in rows if abs(e.radius-r)<1e-5]
    x=min(e.arc_center.X for e in rows)
    return [e for e in rows if abs(e.arc_center.X-x)<1.e-6]
def centers(edges):
    return np.array([yz(e.arc_center)for e in edges])
def gap_eval(arc,point):
    center,aa,bb,mid,r,cosine=arc
    d=point[...,None]-center
    # Short minor-arc distance, including endpoints, without angular wrapping.
    r0=np.abs(d)
    use=np.real(d*np.conj(mid))>=r0*cosine
    end=np.minimum(abs(point[...,None]-aa),abs(point[...,None]-bb))
    return np.minimum(end,np.where(use,abs(r0-r),np.inf)).min(axis=-1)
def shape_geometry(index):
    d=load('cam_'+str(index)+'_cycloid')
    edges=circles(d)
    big=centers([e for e in edges if abs(e.radius-40.525)<1e-5])
    holes=centers([e for e in edges if abs(e.radius-5.07)<1e-5])
    profile=[e for e in edges if abs(e.radius-40.525)>1e-5 and abs(e.radius-5.07)>1e-5]
    assert len(big)==1 and len(holes)==NP and len(profile)==RATIO*10
    c=centers(profile)
    a,b,p=[np.array([yz(e.position_at(f))for e in profile])for f in [0.,1.,.5]]
    mid=(p-c)/abs(p-c)
    half=np.array([.5*e.length/e.radius for e in profile])
    assert half.max()<math.pi/2
    arc=(c,a,b,mid,np.array([e.radius for e in profile]),np.cos(half))
    return big[0],holes,arc
def orbital_gap(index):
    center,holes,arc=shape_geometry(index)
    pin,axle=centers(circles(load('fixed_pins'),PIN)),centers(circles(load('cup_face'),PEG))
    assert len(pin)==33 and len(axle)==10
    # All tooth positions relative to fixed pins repeat after one whole
    # motor turn. An additional dtheta step can change centre distance by
    # at most [PC/ratio + e*(1+1/ratio)]*dtheta (triangle inequality).
    speed=PC/RATIO+E*(1+1/RATIO)
    theta=np.linspace(0,math.tau,721)
    tip=[];output=[]
    for u in np.array_split(theta,80):
        q=-u/RATIO
        shift=center*np.exp(1j*u)
        point=(pin[None,:]-shift[:,None])*np.exp(-1j*q[:,None])+center
        tip.append((gap_eval(arc,point)-PIN).min(axis=1))
        delta=(axle[None,:]-shift[:,None]*np.exp(-1j*q[:,None])+center)
        err=np.min(np.abs(delta[...,None]-holes),axis=2)
        output.append(5.07-PEG-np.max(err,axis=1))
    v=np.concatenate(tip); w=np.concatenate(output)
    bound=float(v.min()-speed*(theta[1]-theta[0])/2)
    assert bound>0 and w.min()>.069
    # A naive split that keeps an eccentric disc rigid on the shin hits the
    # fixed pins as the knee bends. Record the counterexample for model users.
    wrong=pin*np.exp(1j*math.radians(44))
    return dict(disk=index,edge_count=len(arc[0]),phases=len(theta),arc_pairs=int(len(theta)*len(arc[0])*len(pin)),
                ring_pin_nearest_mm=float(v.min()),ring_pin_min_between_samples_lower_bound_mm=bound,
                output_hole_pitch_mm=SLOT,output_pin_nearest_mm=float(w.min()),
                output_pin_analytic_gap_mm=5.07-PEG-E,
                alternative_shin_locked_disc_nearest_at_44deg_mm=float(gap_eval(arc,wrong).min()-PIN),
                worst_motor_deg=float(np.rad2deg(theta[v.argmin()])))
def posed(k,q):
    sh=static[k]
    inp=-RATIO*q
    if k in ['cup_face','rotor']:return rotate(sh,q)
    if k.startswith('cam_')and ('cycloid'in k or 'needle'in k):
        cen=E*(-1)**int(k[4])
        phase=np.exp(1j*math.radians(inp))
        return rotate(sh.translate((0,-cen,0)),q).translate((0,cen*phase.real,cen*phase.imag))
    if k in ['input_sleeve','ri115_rotor','park_rotor']or '_race'in k:
        return rotate(sh,inp)
    return sh
def verify(task):
    q,a,b=task
    body1,body2=[posed(n,q).wrapped for n in (a,b)]
    op=BRepAlgoAPI_Common(body1,body2)
    assert op.IsDone() and BRepCheck_Analyzer(op.Shape()).IsValid(),task
    x=GProp_GProps()
    BRepGProp.VolumeProperties_s(op.Shape(),x)
    hit=x.Mass()
    return dict(q_deg=q,a=a,b=b,common_mm3=hit)
def main():
    global static
    gaps=[orbital_gap(i) for i in [0,1]]
    print(gaps,flush=True)
    pairs=[]
    for i in [0,1]:
        p='cam_'+str(i)
        pairs.extend([(p+'_cycloid','fixed_pins'),(p+'_cycloid','cup_face'),(p+'_cycloid',p+'_needle'),
                      (p+'_race',p+'_needle'),('input_sleeve',p+'_race')])
    pairs.extend([('ri115_rotor','ri115_stator'),('input_sleeve','ri115_rotor'),('park_rotor','park_dogs'),('cup_face','front_gland'),('input_sleeve','rotor')])
    static={n:load(n)for n in sorted(set(itertools.chain(*pairs)))}
    qset=[-44.,-75.55,-83.625,44.]
    checks=[]
    with mp.get_context('fork').Pool(3) as pool:
        for i,v in enumerate(pool.imap(verify,[(q,a,b)for q in qset for a,b in pairs],chunksize=1)):
            if abs(v['common_mm3'])>1e-6:print('overlap',v,flush=True)
            checks.append(v)
            if (i+1)%10==0:print('OCCT',i+1,flush=True)
    result=dict(scope='Representative inboard stage, local +X. Rigid copies share dimensions, orientation reversed on the opposite sides. Exact circular tooth arcs from reopened BREP. Closest-distance interpolation bound covers pin/profile pair only; other selected booleans are discrete. Nominal no-load path, unloaded flank play, zero assembly error, no dynamic stress, no friction or tolerance approval.',
                input_sign=-RATIO,ratio=RATIO,shape_hashes={n:hashfile((parts if (parts/('thigh_knee_medial_'+n+'_R.brep')).exists()else BASE/'native')/('thigh_knee_medial_'+n+'_R.brep'))for n in static},
                unloaded_profile_gaps=gaps,selected_common=checks,max_abs_common_mm3=max(abs(r['common_mm3'])for r in checks))
    dump(P/'motion.json',result)
    assert result['max_abs_common_mm3']<1e-6
    print('motion complete',len(checks),flush=True)

if __name__=='__main__':main()
