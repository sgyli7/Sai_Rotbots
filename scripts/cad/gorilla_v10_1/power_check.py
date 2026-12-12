"""Read back neutral power kit, compare donor via current CAD, check full AABBs and OCCT pairs."""
from parent_cache import *
from power_specs import electrical_screen
import argparse
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepBndLib import BRepBndLib
from OCP.Bnd import Bnd_Box
from collections import defaultdict

KIT=H/'parts'/'power'
OUT=H/'power_work'
def read(p):return json.loads(p.read_bytes())
def static_check(keys=('arms','boards','knee','pelvis','power','rotary','sense','upper')):
    data=read(KIT/'index.json')
    assert data['source']==hashfile(BASE/'manifest.json')
    rows=OLDPART.copy()
    shapes={}
    changes={}
    bound_sources={}
    for key in keys:
        location=H/'parts'/key
        assert (location/'index.json').is_file(),key
        ledger=read(location/'index.json')
        assert ledger['source']==hashfile(BASE/'manifest.json')
        bound_sources[key]=hashfile(location/'index.json')
        for n in ledger['removed']:rows.pop(n)
        for n,p in ledger['modules'].items():
            assert n not in changes
            rows[n]=p
            changes[n]=location/(n+'.brep')
    def shape(n):
        if n not in shapes:
            sh=one(bd.import_brep(changes[n]) if n in changes else parent(n))
            assert sh.is_valid,n
            volume,com=props(sh)
            assert abs(volume-rows[n]['volume_mm3'])<.01+2.e-5*volume,n
            assert np.linalg.norm(np.subtract(com,rows[n]['com_mm']))<.03,n
            shapes[n]=sh.wrapped
        return shapes[n]
    ids=list(rows.keys())
    edited=list(data['modules'])
    candidates=set()
    bounds=np.array([rows[n]['bbox_mm']for n in ids])
    for n in edited:
        shape(n)
        assert hashfile(KIT/(n+'.stl'))==rows[n]['h1']['stl_sha256']
        assert hashfile(KIT/(n+'.brep'))==rows[n]['h1']['brep_sha256']
        a,b=rows[n]['bbox_mm']
        subset=np.where((np.minimum(b,bounds[:,1])>=np.maximum(a,bounds[:,0])-1.e-4).all(1))[0]
        for j in subset:
            if ids[j]!=n:candidates.add(tuple(sorted((n,ids[j]))))
    print(len(candidates),'potential pairs',flush=True)
    records=[];bad=[]
    graph=defaultdict(set)
    for n,m in sorted(candidates):
        a,b=shape(n),shape(m)
        op=BRepAlgoAPI_Common(a,b)
        assert op.IsDone(),(n,m)
        assert BRepCheck_Analyzer(op.Shape()).IsValid(),(n,m)
        pr=GProp_GProps()
        BRepGProp.VolumeProperties_s(op.Shape(),pr)
        val=pr.Mass()
        prox=BRepExtrema_DistShapeShape(a,b)
        assert prox.IsDone(),(n,m)
        d=prox.Value()
        rec=dict(first=n,second=m,common_mm3=val,gap_mm=d)
        if abs(val)>.0001:bad.append(rec);print('collision',rec,flush=True)
        if d<1.e-5:graph[n].add(m);graph[m].add(n)
        records.append(rec)
    def connected(root):
        seen={root}; wave=[root]
        while wave:
            u=wave.pop()
            for v in graph[u]-seen:wave.append(v);seen.add(v)
        return sorted(seen)
    check={}
    for old,names in data['extra']['replacements'].items():
        target='pelvis_instrument_channel'if old=='pelvis_avionics_core'else 'rack_interface_board'
        joined=connected(target)
        missing=set(names)-set(joined)
        origin=np.asarray(OLDPART[old]['bbox_mm'])
        actual=np.asarray([rows[n]['bbox_mm']for n in names])
        bbox=np.array([actual[:,0].min(axis=0),actual[:,1].max(axis=0)])
        exceed=np.maximum(origin[0]-bbox[0],bbox[1]-origin[1])
        newkg=sum(rows[n]['mass_kg']for n in names)
        check[old]=dict(host=target,unconnected=sorted(missing),parts=len(names),extent_mm=bbox,overreach_mm=exceed,
                        old_kg=OLDPART[old]['mass_kg'],new_kg=newkg,difference_kg=newkg-OLDPART[old]['mass_kg'])
        print(old,len(names),'floating',missing,'delta',newkg-OLDPART[old]['mass_kg'],'exceed',exceed,flush=True)
        assert np.max(exceed)<1.e-4,old
    sel=read(KIT/'selection.json')
    chosen=[n for group in sel['groups']for n in group['members']]
    assert len(chosen)==len(edited) and set(chosen)==set(edited)
    assert abs(sum(g['kg'][1]for g in sel['groups'])-data['summary']['kg'])<1.e-9
    for g in sel['groups']:
        assert 0<g['kg'][0]<=g['kg'][1]<=g['kg'][2]
    assert data['extra']['bus']==electrical_screen()
    report=dict(scope='Neutral CAD only. Exact pair intersections and contact graph for power kit, bounding boxes prefiltered. Zero-distance paths to original support bodies do not prove fastener or motion validation.',
                script_sha256=hashfile(Path(__file__)),sources=bound_sources,manifest=data['source'],selection_sha256=hashfile(KIT/'selection.json'),
                power_bodies=len(edited),all_items=len(rows),pairs=len(candidates),blocks=check,exceptions=bad,records=records,
                nonoverlap_and_nominal_contact=not bad and all(not row['unconnected']for row in check.values()),
                energize=False,production_release=False)
    dump(OUT/'power_check.json',report)
    assert report['nonoverlap_and_nominal_contact']
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--kits',nargs='+')
    requested=ap.parse_args().kits
    if requested:static_check(requested)
    else:static_check()
