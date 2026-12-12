"""Independent torsion FE check, regenerated from reopened S6-B tube and return geometry.

Each meridional Q1 element interpolates angular displacement at four nodes.
Nonzero shear strains are r*d(phi)/dx, r*d(phi)/dr. Integrating their strain
energy around a full revolution gives stiffness weighted by 2*pi*G*r^3.
Assume a perfectly joined cartridge with rigid, distributed axisymmetric seats.
This linear pure-twist model cannot detect bond failure, shell buckling,
imperfection sensitivity, off-axis loading, fatigue or tooth load sharing.
"""
from pathlib import Path
import math
import json
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve
from v101_kit import H,bd,hashfile,dump

P=H/'knee_work'
KIT=H/'parts/knee'

def layout():
    rows=json.loads((KIT/'index.json').read_text())['modules']
    records={}
    for stem in ['socket','spline']+['tube_'+str(i) for i in range(1,7)]+['return_'+str(i) for i in range(1,6)]:
        key='thigh_knee_spring_'+stem+'_R'
        path=KIT/(key+'.brep')
        assert hashfile(path)==rows[key]['h1']['brep_sha256']
        obj=bd.import_brep(path)
        rw=sorted(set(round(f.radius,6) for f in obj.faces() if f.geom_type==bd.GeomType.CYLINDER))
        a,b=obj.bounding_box().min.X,obj.bounding_box().max.X
        records[stem]=dict(cylinders_mm=rw,x_mm=[a,b],mass_kg=rows[key]['mass_kg'])
        if stem.startswith(('tube','return')):
            assert len(rw)==2
            assert math.isclose(math.pi*(rw[1]**2-rw[0]**2)*(b-a),obj.volume,rel_tol=1e-8)
    return records

def regions(records,err=0.,dl=0.):
    origin=records['tube_1']['x_mm'][0]
    L=records['tube_1']['x_mm'][1]-origin+dl
    rows=[]
    for i in range(1,7):
        tube=records[f'tube_{i}']
        a,b=tube['cylinders_mm']
        rows.append((0.,L,a-err,b+err))
    for j in range(1,6):
        ret=records[f'return_{j}']
        u,v=[round(x-origin,5) for x in ret['x_mm']]
        d=dl if u>0 else 0
        assert np.allclose(ret['cylinders_mm'],[rows[j-1][2]+err,rows[j][3]-err])
        rows.append((u+d,v+d,rows[j-1][2],rows[j][3]))
    cap=records['socket']['cylinders_mm']
    out=records['spline']['cylinders_mm']
    assert np.allclose(cap,[4.,8.529,14.4]) and np.allclose(out,[15.101,17.96])
    # Endbell dogs contact at x=239.1..245, followed by a solid shoulder to
    # x=249.85. The distal spline envelops the output teeth at radius 17.96.
    rows.extend([(-12.15,0.,rows[0][2],rows[0][3]),
                 (-17.,-12.15,rows[0][2],cap[-1]),
                 (-10.,0.,rows[5][2],out[-1])])
    return rows

def grid(knots,h,axial=False):
    result=[]
    knots=sorted(set(knots))
    for a,b in zip(knots,knots[1:]):
        if axial and b-a>35:
            # Away from both ends phi is almost linear. Keep the two stress
            # transition zones resolved, with an explicit mid-span element.
            d=(b-a)*.5
            edge=np.linspace(0,12,int(math.ceil(12/h))+1)
            center=np.linspace(12,d,int(math.ceil((d-12)/max(5*h,2)))+1)
            half=np.r_[edge[:-1],center]
            result.extend(np.r_[a+half,b-half[-2:0:-1]])
        else:
            result.extend(np.linspace(a,b,int(math.ceil((b-a)/h))+1)[:-1])
    return np.array(result+[knots[-1]])

def solve(rects,G,h,angle=85.,closed_form_test=False):
    xx=grid([u for box in rects for u in box[:2]],h,True)
    rr=grid([u for box in rects for u in box[2:]],h)
    f=np.zeros((len(xx)-1,len(rr)-1),dtype=int)
    for k,(a,b,c,d) in enumerate(rects,1):
        m,n=np.searchsorted(xx,[a,b])
        l,r=np.searchsorted(rr,[c,d])
        assert (f[m:n,l:r]==0).all()
        f[m:n,l:r]=k
    i,j=np.where(f)
    dx=np.diff(xx)[i]
    dr=np.diff(rr)[j]
    xc=xx[i]+dx/2
    rc=rr[j]+dr/2
    ii=i[:,None]+np.array([0,1,1,0])
    jj=j[:,None]+np.array([0,0,1,1])
    points,ref=np.unique(ii*len(rr)+jj,return_inverse=True)
    elem=ref.reshape(-1,4)
    x=xx[points//len(rr)]
    r=rr[points%len(rr)]
    A=np.zeros((len(elem),4,4))
    # Three Gauss points integrate the r^3 metric times the bilinear gradients.
    gx=np.array([-1.,1.,1.,-1.])
    gr=np.array([-1.,-1.,1.,1.])
    nodes,weights=np.polynomial.legendre.leggauss(3)
    for s,w in zip(nodes,weights):
        for t,z in zip(nodes,weights):
            u=gx*(1+gr*t)*.5
            v=gr*(1+gx*s)*.5
            g=w*z*2*math.pi*G*(rc+t*dr*.5)**3*.25
            A+=(g*dr/dx)[:,None,None]*np.outer(u,u)+(g*dx/dr)[:,None,None]*np.outer(v,v)
    K=coo_matrix((A.reshape(-1),(np.repeat(elem,4,axis=1).reshape(-1),np.tile(elem,(1,4)).reshape(-1))),
                 shape=(len(x),len(x))).tocsc()
    zero=(x==xx[0])
    one=(x==xx[-1]) if closed_form_test else (r==rr[-1]) & (x>=-9) & (x<=-.05)
    assert np.count_nonzero(zero)>3 and np.count_nonzero(one)>3
    free=~(zero|one)
    phi=np.zeros(len(x))
    phi[one]=1.
    phi[free]=spsolve(K[free][:,free],-(K@phi)[free])
    reaction=K@phi
    err=abs(reaction[zero].sum()+reaction[one].sum())/reaction[one].sum()
    assert err<1e-5
    k=float(reaction[one].sum()/1000.)
    assert abs(k-float(phi@reaction/1000))<1e-3
    if closed_form_test:
        j=math.pi*(rr[-1]**4-rr[0]**4)/2
        exact=G*j/(xx[-1]-xx[0])/1000
        assert math.isclose(k,exact,rel_tol=1.e-7)
        return dict(fe_Nm_rad=k,exact_Nm_rad=float(exact),G_MPa=G,annulus_mm=rects[0])
    shear=G*rc*math.radians(angle)*np.hypot((phi[elem]@gx)*.5/dx,(phi[elem]@gr)*.5/dr)
    per=[]
    for b in range(1,7):
        mid=(f[i,j]==b) & (abs(xc-rects[0][1]/2)<10)
        per.append(float(shear[mid].max()))
    idx=int(shear.argmax())
    return dict(elements=len(i),nodes=len(x),h_mm=h,G_MPa=G,k_Nm_rad=k,
                end_torque_relative_imbalance=float(err),flexion_deg=angle,
                torque_Nm=k*math.radians(angle),energy_J=k*math.radians(angle)**2/2,
                central_peak_tube_shear_MPa=per,
                peak_centroid_MPa_at_sharp_features=float(shear.max()),
                peak_position_mm=[float(xc[idx]+262),float(rc[idx])])

def main():
    orig=layout()
    nominal=regions(orig)
    test=solve([nominal[0]],41000.,.3,closed_form_test=True)
    nominal_fe=[solve(nominal,41000.,h)for h in (.6,.3,.15,.075)]
    cmin=solve(regions(orig,-.025,.5),39000.,.15)
    cmax=solve(regions(orig,.025,-.5),43000.,.15)
    ref=json.loads((P/'cad_parameters.json').read_bytes())['spring']['k_Nm_rad']
    result=dict(kit_sha256=hashfile(KIT/'index.json'),right_spring=orig,annulus_test=test,
                assumed_seats='Uniform zero rotation applied at socket X245 over the full disk. Uniform one radian at sleeve outer R17.96 over X253 through X261.95. Nominal G=41000 MPa. Tube radius tolerance ±0.025 mm, straight length ±0.5 mm.',
                model=__doc__,nominal_refinement=nominal_fe,soft_case=cmin,stiff_case=cmax,
                analytic_series_Nm_rad=ref,bias_against_series=nominal_fe[-1]['k_Nm_rad']/ref-1.,
                warning='Peak at sharp features is not converged. Do not compare it directly with material strength. Actual radius, joint treatment, 3D load transfer and endurance test remain open. No spring torque may be credited on hardware yet.')
    dump(P/'spring_fe.json',result)
    for x in nominal_fe+[cmin,cmax]:
        print(x['elements'],x['k_Nm_rad'],x['peak_centroid_MPa_at_sharp_features'],x['central_peak_tube_shear_MPa'])
if __name__=='__main__':main()
