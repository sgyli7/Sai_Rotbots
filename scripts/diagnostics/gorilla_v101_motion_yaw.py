"""Finite humeral yaw rotation at the drum. Exact solid overlap only."""
from gorilla_v101_motion_native import H, exact, save, sha, ck, bd, np
from scipy.spatial.transform import Rotation
import multiprocessing as mp
from pathlib import Path
import argparse

def main(folder):
    root=folder/'neutral/native'
    files=[]
    jobs=[]
    for side,sign in [('R',1),('L',-1)]:
        names=['shoulder_yaw_drum_'+side,'humerus_outer_cortical_bone_'+side]
        i=len(ck.SHAPES)
        for n in names:
            p=root/(n+'.brep')
            files.append(p)
            ck.SHAPES.append(bd.import_brep(p).wrapped)
        o=np.array([545.*sign,-125.,1845.])
        for angle in (-43,-36,-32,-30,-24,-20,-15,-10,-6,-3,-1,0,1,2,4,8,12,18):
            R=Rotation.from_euler('z',angle*sign,degrees=True).as_matrix()
            jobs.append((side,angle,(i,i+1,np.column_stack((R,o-R@o)),False)))
    with mp.get_context('fork').Pool(3) as pool:
        out=[dict(side=s,yaw_deg=a,**r)for (s,a,_),r in zip(jobs,pool.imap(exact,[j for s,a,j in jobs]))]
    save(folder/'motion_work/shoulder_yaw.json',dict(inputs={p.name:sha(p)for p in files},rows=out))
    for row in out:print(row['side'],row['yaw_deg'],row.get('common_mm3'),row.get('error'))
if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--root',type=Path,default=H)
    main(cli.parse_args().root)
