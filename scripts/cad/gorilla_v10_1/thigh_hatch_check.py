"""Placed and neutral native-solid test, including whole extraction sweeps."""
from pelvis_service import common,gap,bound,inter,apply
from thigh_hatch import *
import gorilla_v10_forward_pose as fw
from itertools import combinations
DIR=H/'parts'/KEY
STROKE=360.
def run():
    doc=json.loads((SOURCE/'manifest.json').read_text())
    rows={r['name']:r for r in doc['parts']}
    idx=json.loads((DIR/'index.json').read_text())
    rows.update(idx['modules'])
    base={k:np.array(r['bbox_mm']) for k,r in rows.items()}
    moving=set(idx['modules'])
    shapes={}
    def raw(n):
        if n not in shapes:
            f=(DIR if n in moving else SOURCE/'native')/(n+'.brep')
            shapes[n]=bd.import_brep(f)
        return shapes[n]
    posed=SOURCE.parent/'posed/manifest.json'
    tm=json.loads(posed.read_text())['metadata']['stance']['world_transforms_mm']
    out=dict(kit_sha256=hashfile(DIR/'index.json'),neutral_sha256=hashfile(SOURCE/'manifest.json'),
        placed_manifest_sha256=hashfile(posed),native_static=[],sweeps=[],seated=[],errors=[],
        scope='Nominal parked, unpowered geometry. No strength, impact, thermal or tolerance qualification. Local -Y extraction in thigh frame.')
    carriers=['thigh_femoral_fork_'+s for s in 'RL']
    for n in moving:
        for m in rows:
            if n==m or (m in moving and m<n) or np.any(inter(base[n],base[m])<-.05):continue
            v=common(raw(n),raw(m))
            out['native_static'].append([n,m,v])
            if v>1.e-6:out['errors'].append([n,m,v])
    print('static',len(out['native_static']),out['errors'],flush=True)
    for side in 'RL':
        panel='thigh_hatch_'+side
        out[side+'_seam_min_mm']=gap(raw(panel),raw('thigh_femoral_fork_'+side))
        print(side,'seam',out[side+'_seam_min_mm'],flush=True)
        for i in range(4):
            cap=f'thigh_hatch_cap_{i}_'+side
            plug=f'legbus_screw_{i}_'+side
            for n,m in [(cap,plug),(cap,panel),(plug,panel),(plug,'legbus_sink_'+side),(plug,'thigh_femoral_fork_'+side)]:
                d=gap(raw(n),raw(m))
                out['seated'].append([n,m,d])
                if d>.001:out['errors'].append([n,m,d])
    dump(WORK/'check.json',out)
    stock=skin(sweep=STROKE)
    for state in ['neutral','idle']:
        local={k:(np.eye(4) if state=='neutral' else np.linalg.inv(np.array(tm['thigh']))@np.array(m))for k,m in tm.items()}
        tf={n:local[fw.frame_tag(r)]for n,r in rows.items()}
        bounds={}
        for n,b in base.items():
            ctr=tf[n][:3,:3]@b.mean(axis=0)+tf[n][:3,3]
            rng=np.abs(tf[n][:3,:3])@(b[1]-b[0])*.5+.05
            bounds[n]=np.array([ctr-rng,ctr+rng])
        def test(title,obj,skip):
            b=bound(obj);hits={}
            for n in rows.keys()-skip:
                if np.any(inter(b,bounds[n])<=.00001):continue
                if state=='idle' and fw.frame_tag(rows[n])=='thigh':continue
                part=raw(n)
                if fw.frame_tag(rows[n])!='thigh' and state!='neutral':part=apply(part,tf[n])
                v=common(part,obj);hits[n]=v
                if v>1.e-6:out['errors'].append([state,title,n,v])
            out['sweeps'].append(dict(state=state,gauge=title,hits=hits))
        for side,sign in [('R',1),('L',-1)]:
            removed={'thigh_hatch_'+side}|{f'thigh_hatch_cap_{i}_'+side for i in range(4)}
            test('complete_skin_'+side,stock if sign>0 else mirror_x(stock),removed)
            for i,(x,z,seat)in enumerate(FIXES):
                x*=sign;name=f'thigh_hatch_cap_{i}_'+side;face=seat-6.
                test('head_and_tool_'+name,cy(-680,face,x,z,3.),{name})
                test('thread_'+name,cy(-680,face+14,x,z,1.5),{name})
                test('boss_'+name,cy(-135-STROKE,seat,x,z,7.25),removed)
                test('pilot_'+name,cy(seat,seat+1.6,x,z,7.25,5.25),removed)
            dump(WORK/'check.json',out)
            print('sweep',state,side,out['errors'],flush=True)
    out.update(stroke_mm=STROKE,approach_diameter_mm=6.,
        method='Sweep skin bounded by identical outer arc translated by travel and fixed inner arc. Each boss enclosed by full solid back to its seat and annular locating lip beyond seat. Native thigh-frame pairs re-used unchanged at idle.',
        clear=not out['errors'])
    dump(WORK/'check.json',out)
    assert out['clear']
if __name__=='__main__':run()
