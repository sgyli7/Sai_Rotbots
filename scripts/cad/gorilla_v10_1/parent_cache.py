"""Rebind neutral parts from the signed V10 Frame STEP and its stored pose."""
from v101_kit import *
import gorilla_v10_forward_pose as fw
from OCP.gp import gp_Trsf
from OCP.TopLoc import TopLoc_Location
REF=W/'frame_review/complete'
PARENT=ROOT/'robots/gorilla_v0_2/cad/exports/v10_frame/gorilla_frame.step'
CACHE=H/'owner/neutral_cache'
def parent(n):
    p=BASE/'native'/(n+'.brep')
    return bd.import_brep(p if p.exists() else CACHE/(n+'.brep'))
def build():
    sha=hashfile(PARENT)
    assert sha=='a47d37895896f3d7b98d8644dd3247c3419a093455c1295cfd6dbdb7d28b0353'
    latest=json.loads((REF/'manifest.json').read_text())
    assert latest['metadata']['source_manifest_sha256']==hashfile(BASE/'manifest.json')
    CACHE.mkdir(parents=True,exist_ok=True)
    tf=latest['metadata']['stance']['world_transforms_mm']
    orig=bd.import_step(PARENT)
    rows={s.label:s for s in orig.children}
    assert set(rows)==set(OLDPART)
    names={}
    for n,r in OLDPART.items():
        dest=CACHE/(n+'.brep')
        if (BASE/'native'/dest.name).is_file():continue
        g=gp_Trsf();g.SetValues(*np.linalg.inv(np.array(tf[fw.frame_tag(r)]))[:3].ravel().tolist())
        obj=bd.Compound.cast(rows[n].wrapped.Moved(TopLoc_Location(g)))
        s=one(obj)
        vol,com=props(s)
        assert abs(vol-r['volume_mm3'])<.01+vol*.00002,(n,vol,r['volume_mm3'])
        assert np.linalg.norm(np.subtract(com,r['com_mm']))<.03,(n,com,r['com_mm'])
        if not dest.exists():bd.export_brep(s,dest)
        names[n]=hashfile(dest)
    dump(CACHE/'receipt.json',dict(sha256=sha,parts=names))
    print(len(names),'recovered from Frame')
if __name__=='__main__':build()
