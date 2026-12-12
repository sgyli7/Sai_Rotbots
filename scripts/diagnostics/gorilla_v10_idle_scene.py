"""Combine named neutral CAD edits without changing V10 compact or its released files."""
import argparse,hashlib,json,shutil,os,sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2]
W=ROOT/'artifacts/gorilla_v0_2/v10'
BASE=W/'compact/neutral'

def link(src,dst):
    if dst.exists(): raise FileExistsError(dst)
    try:os.link(src,dst)
    except OSError:shutil.copyfile(src,dst)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def compile_scene(folder,edits,base=BASE):
    data=json.loads((base/'manifest.json').read_text())
    rows={r['name']:r for r in data['parts']}
    sources={}; journal=[]
    for d in edits:
        D=W/'idle_dev'/d
        for action in ('remove','replacements','additions'):
            src=D/(action+'.json')
            if action=='remove' and not src.exists():src=D/'deletions.json'
            if action=='replacements' and not src.exists() and d=='back':
                src=D/'upper.json'
            if not src.is_file():continue
            entries=json.loads(src.read_text())
            if d=="back" and src.name=="upper.json": entries.update(json.loads((D/"lower.json").read_text()))
            journal.append(dict(operation=action,folder=d,sha256=sha(src),names=list(entries)))
            for key in entries:
                if action=='remove':
                    del rows[key]
                    sources.pop(key,None)
                    continue
                assert (key in rows)==(action=='replacements'),(key,d,action)
                row=entries[key]
                assert key==row['name'] and row['mass_kg']>0 and row['valid_brep']
                rows[key]={**row,'mesh_stl':'meshes/'+key+'.stl'}
                sources[key]=D
    folder.mkdir(parents=True,exist_ok=True)
    (folder/'meshes').mkdir(exist_ok=True)
    (folder/'native').mkdir(exist_ok=True)
    for k,p in rows.items():
        dest=folder/p['mesh_stl']
        if k not in sources:
            link(base/p['mesh_stl'],dest)
        else:
            for ext,out in [('.brep',folder/'native'/(k+'.brep')),('.stl',dest)]:
                src=sources[k]/(k+ext)
                if not src.exists():src=sources[k]/('meshes' if ext=='.stl' else 'native')/(k+ext)
                shutil.copyfile(src,out)
    data['parts']=list(rows.values()); summary={}
    summarize(data)
    data['metadata']=dict(origin_sha256=sha(base/'manifest.json'),changes=journal)
    data['step_file']=None
    (folder/'manifest.json').write_text(json.dumps(data,indent=2))
    print(folder,len(rows),data['summary']['total_mass_kg'])

def summarize(data):
    rows=data['parts']
    bounds=np.array([p['bbox_mm']for p in rows])
    a,b=bounds[:,0].min(axis=0),bounds[:,1].max(axis=0)
    weights=np.array([p['mass_kg'] for p in rows])
    cen=np.average([p['com_mm'] for p in rows],axis=0,weights=weights)
    summary=dict(assembly_name='gorilla_v10_idle',part_count=len(rows),total_mass_kg=float(weights.sum()),com_mm=cen.tolist(),bbox_min_mm=a.tolist(),bbox_max_mm=b.tolist(),size_mm=(b-a).tolist(),all_valid_brep=all(p['valid_brep']for p in rows))
    for k in ('link','subassembly'):
        summary['mass_by_'+k+'_kg']={u:sum(p['mass_kg']for p in rows if p[k]==u)for u in sorted(set(p[k]for p in rows))}
    data['summary']=summary

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('out',type=Path);ap.add_argument('edit',nargs='*')
    args=ap.parse_args();compile_scene(args.out,args.edit)
