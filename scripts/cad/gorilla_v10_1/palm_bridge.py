"""Experimental split wrist, redesigned dorsal electronics bay and fitted hands.
Wrist local +Z is distal. +Y is the rear, origin is 52.5 mm beyond
the pitch spindle. No decorative collar or external adapter rings survive.
"""
import argparse,json,math,shutil
import numpy as np
from pathlib import Path
import trimesh
import build123d as bd
from hand_trial import H, BASE, arms, tr, copy, dump, hashfile
from hand_compare import start,add,finish
from v101_kit import one,box,cx,cy,cz,props
from OCP.gp import gp_Trsf
from OCP.TopLoc import TopLoc_Location
from scipy.spatial.transform import Rotation
from OCP.BRepTools import BRepTools
white='E4E2D9';rubber='282B2C';grey='434849';bronze='DB8F12';ti='BDBEB6'
def color(s):return [v/255. for v in bytes.fromhex(s)]+[1.]
def ell(rows):
    a=bd.Solid.make_loft([bd.Wire.make_ellipse(x,y,bd.Plane(origin=(u,v,z)))for z,x,y,u,v in rows])
    assert a.is_valid
    return a
def cap(a,r):
    return a.fillet(r,a.edges().filter_by(bd.GeomType.CIRCLE))
def components(mode):
    # Pitch yoke takes the existing flat annular land. Transverse bore
    # runs through the lug and the two distal cheeks. Distinct scopes of motion.
    pin=cy(-32,32,0,2,9)
    stat=one(cy(-16,16,0,2,16).fuse(box(-15,15,-16,16,-18,2),cz(-20,-15,0,0,28.5)).cut(cy(-17,17,0,2,11)))
    yield 'pitch_lug',stat,ti,'Pitch-side centre lug and matched annular face'
    yield 'pitch_bush',cy(-16,16,0,2,11,9),grey,'Trunnion bush envelope'
    yield 'trunnion',pin,ti,'Independent wrist pin. Centre 2 mm distal of exchange datum'
    left=cy(-32,-16.3,0,2,15.8).fuse(box(-15,15,-32,-16.3,2,23))
    right=cy(16.3,32,0,2,15.8).fuse(box(-15,15,16.3,32,2,23))
    # Integral landing plate. Hinge and carrier are real solids, no
    # additional support is inferred at the cable-dependent surfaces.
    radius={'large':47.8,'short':35.,'dlr':39.94}[mode]
    head=one(cz(21,26,0,0,radius).fuse(left,right).cut(cy(-34,34,0,2,9),cz(19,27,0,0,11)))
    yield 'clevis',head,grey,'Moving fork, centre conduit passage and hand seat'
    # Rear abutments and the rolling shroud share an axial bearing seat.
    flange=ell([(-33,59.7,57,0,0),(-31,60,57,0,0),(-24,59.5,56.2,0,0),(-14,57.7,54,0,0),(-5,54.1,52.8,0,0),(-2,52.9,52,0,0),(0,51.5,51.5,0,0)])
    bore=ell([(-36,55,52.2,0,0),(-26,54,51.4,0,0),(-12,52,50.4,0,0),(-4,50,49,0,0),(2,49.4,49.4,0,0)])
    shell=one(flange.cut(bore))
    # Two conformal webs into the pitch flange, led through the free quadrants.
    for sign in (-1,1):
        a,b=sorted([sign*26,sign*55])
        web=one(one(box(-9,9,a,b,-19.75,-15.25,2,axis=2).intersect(flange)).cut(cz(-23,-10,0,0,28.5)))
        shell=one(shell.fuse(web))
    yield 'pitch_return',shell,white,'Pitch-side bridge. Its two ribs seat on the central lug'
    # On a full turn the lower lip nests inside the upper return.
    # Nested rolling cheek. Retain the taper past the maximum excursion.
    tip=51.4 if mode=='large' else (40 if mode=='dlr' else 36)
    outer=ell([(-12,45.1,45.1,0,0),(-7,46.6,46.6,0,0),(0,47.5,47.5,0,0),
               (8,47.85,47.85,0,0),(18,(tip+48)/2,(tip+48)/2,0,0),(24,tip+.1,tip+.1,0,0),(26,tip,tip,0,0)])
    inner=ell([(-14,41,41,0,0),(-6,42.5,42.5,0,0),(2,43.6,43.6,0,0),(8,43.7,43.7,0,0),
               (15,40,40,0,0),(20,34,34,0,0),(23,29,29,0,0)])
    gasket=one(outer.cut(inner).cut(cz(21,29,0,0,radius)).cut(box(-16,16,-32.35,32.35,14,22)))
    yield 'cuff',gasket,white,'Moving cup registering the wrist output shoulder'
    if mode=='large':
        # The palm pod and back form a single contoured load bridge over the
        # hand base. Keep the thumb root free as it turns towards the fingers.
        cup=ell([(26,51.4,51.8,0,0),(28,52,52,0,0),(36,53.2,53.4,1,0),(44,54,54.2,2,0),(50,54.6,54.8,3,0)])
        cup=one(cup.cut(cz(24,56,0,0,48.6)))
        # Seat in the upper annulus. Preserve the open back for the I/O cable.
        cup=one(cup.cut(box(-64,8,-70,70,46,57,1.8,axis=1)))
        cup=one(cup.cut(box(-10,14,39,65,33,57,4,axis=1)))
        hood=ell([(27,3,17,50,0),(36,5.1,35,52,0),(55,7.6,51,55,0),(85,11,59,58,1),(111,11.8,59,58,2),(137,11,55,55,1),(151,8,50,51,1),(158,6.4,45,48,1)])
        hood=one(hood.cut(box(-70,51.7,-72,74,25,172)))
        # Dedicated board pocket, graphite inset and small amber latch at wrist.
        hood=one(hood.cut(box(55,80,-21,21,75,126,5,axis=0)))
        main=one(cup.fuse(hood))
        yield 'dorsal_carrier', main,white,'Dorsal signal board carrier, lower bearing register and side access'
        yield 'dorsal_support',box(55,57,-19,19,77,124,3,axis=0),ti,'Terminal spreader under PCB'
        yield 'dorsal_pcb',box(57,58.6,-18,18,78,123,2,axis=0),'485250','Tactile and connector breakout board only. 36 x 45 x 1.6'
        yield 'dorsal_io',box(58.6,63,-13,13,83,117,1.5,axis=0),grey,'Transceiver and connector volume. No copper routes'
        lid=box(63.3,65.6,-20.4,20.4,75.6,125.4,4.5,axis=0)
        lid=one(lid.fuse(box(57,64,-20.4,-18.5,83,115),box(57,64,18.5,20.4,83,115)))
        lid=one(lid.cut(box(64.1,69,-12,12,81,86,1.25,axis=0)))
        yield 'dorsal_hatch',lid,grey,'Recessed local I/O service barrier. Retention trial only'
        yield 'service_key',box(64.1,65.6,-11.8,11.8,81.2,85.8,1,axis=0),bronze,'Service release position'
def assemble(mode,path,distal,forearm):
    path.mkdir(parents=True,exist_ok=True)
    doc=start(path)
    rows={r['name']:r for r in doc['parts']}
    for side in ['R','L']:
        for k in ('wrist_ivory_spline_collar','dg_adapter'):
            old=rows.pop(k+'_'+side)
            (path/old['mesh_stl']).unlink()
    tf=np.asarray(doc['metadata']['stance']['world_transforms_mm']['arm'])
    if forearm:
        kit=H/'parts/wrist_forearm/index.json'
        doc['metadata']['details']['wrist_forearm']=dict(sha256=hashfile(kit))
        for n,r in json.loads(kit.read_bytes())['modules'].items():
            m=trimesh.load_mesh(kit.parent/(n+'.stl')).apply_transform(tf)
            rows[n]=dict(r,com_mm=(tf@np.r_[r['com_mm'],1])[:3],bbox_mm=m.bounds)
            dest=path/r['mesh_stl']
            if dest.exists():dest.unlink()
            m.export(dest)
    doc['parts']=list(rows.values())
    (path/'native').mkdir()
    solids=[];spec={}
    for name,obj,tone,desc in components(mode):
        obj=one(obj)
        assert obj.is_valid and props(obj)[0]>0,name
        st=path/'native'/(name+'.stl')
        bd.export_stl(obj,st,tolerance=.025,angular_tolerance=.065)
        bd.export_brep(obj,path/'native'/(name+'.brep'))
        obj.label=name
        obj.color=bd.Color(*color(tone))
        solids.append(obj)
        mesh=trimesh.load_mesh(st)
        print(name,round(props(obj)[0],2),mesh.is_volume,flush=True)
        assert mesh.is_volume
        spec[name]=dict(volume_mm3=props(obj)[0],com_mm=props(obj)[1],rgb=tone,desc=desc)
        for side in ('R','L'):
            T=tf@arms(side)
            if side=='L':T=T@np.diag([-1.,1.,1.,1.])
            add(doc,path,'dg_'+name+'_'+side,mesh.copy().apply_transform(T),color(tone),desc)
    bd.export_step(bd.Compound(label='Gorilla flexion and deviation trial',children=solids),path/'wrist.step')
    status=dict(components=spec,stance_mm='right local, finger axis +Z, wrist at 0/0/2',new_axis=[0,1,0],pivot=[0,0,2],mode=mode)
    ref=H/('dg5f/short' if mode!='dlr' else 'dlr/refine_b')
    info=json.loads((ref/'manifest.json').read_bytes())
    for r in info['parts']:
        n=r['name']
        if not n.startswith('dg_') or n.startswith('dg_adapter') or 'link_mount' in n:continue
        side=n[-1]
        m=trimesh.load_mesh(ref/r['mesh_stl'])
        t=tf@arms(side)
        s=distal if mode=='large' else 1.
        pose=tr(s*np.eye(3),[0,0,26-(0 if mode=='dlr' else 4.5*s)])
        m.apply_transform(t@pose@np.linalg.inv(t))
        tone='35393A'
        if mode=='dlr':col=r['rgba']
        else:
            if 'palm' in n:tone='606463'
            if 'link_base' in n:tone='4C5150'
            if '_tip_' in n:tone='252929'
            if '_3_' in n[-5:] or '_4_' in n[-5:]:tone='838682'
            col=color(tone)
        add(doc,path,n,m,col,r['role'] if mode!='large' else 'Reproportioned visual study derived from DG-5F-M short, not a catalog part')
    if mode!='dlr':
        shutil.copyfile(ref/'LICENSE.Tesollo',path/'LICENSE.Tesollo')
    status.update(source=hashfile(ref/'manifest.json'),distal_scale=s)
    doc['metadata']['details']['wrist_trial']=status
    finish(doc,path,'Gorilla integral wrist / '+mode)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--mode',choices=('large','short','dlr'),default='large')
    p.add_argument('--scale',type=float,default=1.37)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--original',action='store_true')
    a=p.parse_args()
    assemble(a.mode,a.out,a.scale,not a.original)
