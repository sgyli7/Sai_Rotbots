"""Find an inward shoulder-roll stop candidate by OCCT, nominal neutral millimetres."""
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
        names=['shoulder_roll_carrier_'+side,'shoulder_yaw_drive_axle_'+side]
        i=len(ck.SHAPES)
        for n in names:
            p=root/(n+'.brep')
            files.append(p)
            ck.SHAPES.append(bd.import_brep(p).wrapped)
        o=np.array([475.*sign,-105.,1945.])
        for angle in (-14.,-12.,-10.,-8.,-6.,-4.,-3.,-2.,-1.,0.,.25,.5,.75,1.,1.25,1.5,1.75,2.,2.25,2.5,3.):
            R=Rotation.from_euler('y',angle*sign,degrees=True).as_matrix()
            jobs.append((side,angle,(i,i+1,np.column_stack((R,o-R@o)),True)))
    with mp.get_context('fork').Pool(3) as pool:
        out=[dict(side=s,roll_deg=a,**r)for (s,a,_),r in zip(jobs,pool.imap(exact,[j for s,a,j in jobs]))]
    save(folder/'motion_work/shoulder_roll.json',dict(inputs={p.name:sha(p)for p in files},rows=out))
    for row in out:print(row['side'],row['roll_deg'],row.get('distance_mm'),row.get('common_mm3'),row.get('error'))
if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--root',type=Path,default=H)
    main(cli.parse_args().root)
