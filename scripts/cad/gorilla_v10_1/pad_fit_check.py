"""Reopen the two independent STEP solids. Rays are based on C's original face."""
from pad_fit import *
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.gp import gp_Pnt,gp_Lin,gp_Dir
import gorilla_v10_occt as ck
from multiprocessing import get_context

def hit(s):
    t=IntCurvesFace_ShapeIntersector()
    t.Load(s.wrapped,1.e-7)
    def ray(p,d):
        t.Perform(gp_Lin(gp_Pnt(*p),gp_Dir(*d)),-24.,78.)
        return sorted(set(round(t.WParameter(i+1),6)for i in range(t.NbPnt())))
    return ray

def check(tag,side):
    folder=P/tag; file=folder/(N+side+'.step')
    old,bone,cover=inputs(side)
    pad=one(bd.import_step(file))
    assert pad.is_valid
    shape=json.loads((H/f'field/pad/{side}.json').read_text())
    c=np.array(shape['centre_mm']);long=np.array(shape['long'])
    normal=np.array(shape['normal']);span=np.cross(long,normal)
    rays=[hit(q) for q in (old,pad,bone)]
    grid=[];counts=[dict(contact=0,overlap=0,no_backing=0,gap=0)for _ in range(2)]
    for u in range(-72,73,2):
        for v in range(-28,29,2):
            origin=c+u*long+v*span
            p,q,t=[r(origin,-normal)for r in rays]
            assert p and q and max(abs(p[0]),abs(q[0]))<1e-4
            for k,depth in enumerate((p,q)):
                key='no_backing'if not t else 'gap'if t[0]>depth[-1]+.001 else 'overlap'if t[0]<depth[-1]-.001 else 'contact'
                counts[k][key]+=1
            grid.append([u,v,p[-1],q[-1],t[0] if t else None,len(q)])
    print(side,counts,max(x[5]for x in grid),flush=True)
    records=[]
    ck.SHAPES[:]=[s.wrapped for s in (pad,bone,cover)]
    for i,j in [(0,1),(1,0),(0,2)]:
        res=ck.common((i,j))
        print(i,j,res,flush=True)
        records.append(dict(pair=[i,j],**res))
    old_m,old_c=props(old);new_m,new_c=props(pad)
    report=dict(STEP=hashfile(file),sources=shape['objects'],grid_mm=2,nominal_face_mm2=shape['face_mm2'],before=counts[0],after=counts[1],
        samples=grid,order='u, v, prior back depth, trial back depth, first casting, trial intersections',
        kg_prior=old_m*1.2e-6,kg_trial=new_m*1.2e-6,delta_kg=(new_m-old_m)*1.2e-6,com_mm=new_c,delta_com=np.subtract(new_c,old_c),
        density_kg_m3=1200,intersections=records,clearance_to_hatch_mm=pad.distance(cover),signed_face_center_mm=c,
        gap_max_mm=max(h[4]-h[3]for h in grid if h[4]is not None),prior_gap_max_mm=max(h[4]-h[2]for h in grid if h[4]is not None))
    dump(folder/(side+'.json'),report)
    print(report['delta_kg'],report['delta_com'],report['prior_gap_max_mm'],flush=True)
if __name__=='__main__':check(sys.argv[1],sys.argv[2])
