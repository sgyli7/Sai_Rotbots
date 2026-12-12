"""Reopen all hatch BREPs and broad-phase overlaps against C. No writes in C."""
from arm_rear_hatch import *
from arm_rear_shadow import sha
import gorilla_v10_occt as ck
from multiprocessing import get_context
from itertools import combinations
def load(tag):
    src=STUDY/tag if tag!='publish'else H/'parts/hatch_upper'
    out=STUDY/tag;out.mkdir(exist_ok=True,parents=True)
    pkg=json.loads((src/'index.json').read_text())
    return src,out,pkg

def static(tag):
    src,out,pkg=load(tag)
    doc=json.loads((C/'neutral/manifest.json').read_text())
    assert pkg['extra']['parent']==sha(C/'neutral/manifest.json')
    edits=pkg['modules']
    rows={**edits,**{p['name']:p for p in doc['parts']}}
    paths={n:(src if n in edits else C/'neutral/native')/(n+'.brep')for n in rows}
    pairs=[];bboxes={n:np.array(p['bbox_mm'])for n,p in rows.items()}
    for n,r in edits.items():
        b=bboxes[n]
        for m,c in bboxes.items():
            if m==n or (m in edits and m<n):continue
            if np.all(np.minimum(b[1],c[1])>=np.maximum(b[0],c[0])-.05):pairs.append((n,m))
    names=sorted({n for pair in pairs for n in pair});idx={n:i for i,n in enumerate(names)}
    ck.SHAPES[:]=[bd.import_brep(paths[n]).wrapped for n in names]
    jobs=[(idx[a],idx[b])for a,b in pairs]
    records=[]
    print('checking',len(jobs),len(names),flush=True)
    with get_context('fork').Pool(5)as pool:
        for (a,b),res in zip(pairs,pool.imap(ck.common,jobs)):
            if res:print(a,b,res,flush=True)
            records.append(dict(pair=[a,b],**res))
    (out/'native.json').write_text(json.dumps(dict(binding=sha(src/'index.json'),parent=sha(C/'neutral/manifest.json'),
        shapes={n:sha(paths[n])for n in names},records=records),indent=2))
if __name__=='__main__':static(sys.argv[1])
