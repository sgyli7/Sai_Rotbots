"""Finite removal strokes in neutral coordinates, normal to each outer pad face."""
from pad_fit_check import *
def audit(side,tag='d'):
    folder=P/tag;file=folder/(N+side+'.step')
    pad=one(bd.import_step(file))
    old,bone,cover=inputs(side)
    trace=[]
    axis=np.asarray(json.loads((H/f'field/pad/{side}.json').read_text())['normal'])
    ck.SHAPES[:]=[bone.wrapped,cover.wrapped]
    for distance in [.05,.25,.5,1,2,4,8,12,16,24,30]:
        moved=pad.translate(tuple(axis*distance))
        ck.SHAPES.append(moved.wrapped)
        row=[ck.common((i,2))for i in [0,1]]
        ck.SHAPES.pop()
        trace.append(dict(offset_mm=distance,bone=row[0],hatch=row[1]))
        if any(row):print(side,distance,row,flush=True)
    dump(folder/(side+'_withdrawal.json'),dict(scope=__doc__,poses=trace,direction=axis,step=hashfile(file)))
if __name__=='__main__':audit(*sys.argv[1:])
