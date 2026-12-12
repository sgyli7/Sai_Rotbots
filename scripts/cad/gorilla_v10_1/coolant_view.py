"""Orthographic thermal-path isolation. Geometry copied from field, liquid from closed neutral cavities."""
import json,sys,hashlib
import numpy as np
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import arm_compare as review
from arm_compare import sha
H=review.STORE/'v10_1'
W=H/'coolant_work'
F=H/'field/posed'
OUT=W/'views'
RAW=json.loads((F/'manifest.json').read_text())
POSE=RAW['metadata']['stance']['world_transforms_mm']['root']
def prepare():
    from coolant_tools import bd
    import trimesh
    OUT.mkdir(exist_ok=True)
    for f in (W/'wet').glob('*.brep'):
        dest=OUT/(f.stem+'.stl')
        shape=bd.import_brep(f)
        bd.export_stl(shape,dest,tolerance=.025,angular_tolerance=.13)
        m=trimesh.load(dest);m.apply_transform(POSE);m.export(dest)

def collect(folder):
    wet=folder==OUT
    result={}
    if wet:
        for f in sorted(OUT.glob('*.stl')):
            if f.stem.startswith(('torso_dorsal_','coolant_suction','coolant_rising_main','coolant_pump','coolant_outlet','coolant_expander')):c='7DD6D0'
            elif f.stem.startswith(('coolant_radiator','coolant_compute_plate')):c='E5E5CE'
            else:c='F9AE40'
            result[f.stem]=(dict(material='flow_'+c,rgba=[k/255 for k in bytes.fromhex(c)]+[1]),f)
    else:
        for r in RAW['parts']:
            n=r['name']
            if n.startswith(('coolant_','torso_dorsal_cooler_ferrule_','torso_dorsal_coolant_return_',
                             'torso_dorsal_collector','torso_coolant_manifold_','rack_agx_devkit')):
                result[n]=(r,F/r['mesh_stl'])
    return dict(pose=POSE,source=sha(F/'manifest.json'),fluid=sha(W/'fluid.json'),
                objects={n:sha(f)for n,(p,f)in result.items()}),result

def render():
    review.SOURCE={'frame':F,'wet':OUT}
    review.DEST=OUT
    review.collect=collect
    review.EYES={'rear':[1.95,-7,3.8],'oblique':[4,-6,2.]}
    review.HEIGHT=.81
    review.PIXELS=(972,882)
    review.AIM=[0.,-.092,1.765]
    review.render()

def compose():
    from PIL import Image,ImageDraw,ImageFont
    inventory=json.loads((OUT/'sources.json').read_text())
    w,h=972,882
    board=Image.new('RGB',(2000,1100),'#181C1E')
    pen=ImageDraw.Draw(board)
    lime,ash='#C1E93E','#B5C0C2'
    def label(x,y,t,k,c='#F0F0EE',a='lm'):
        f=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Medium.ttc',k,index=2)
        pen.text((x,y),t,c,font=f,anchor=a)
    label(26,39,'GORILLA',37,lime);label(220,39,'背部液冷    /    机箱内部流路',30)
    label(1973,39,'实际装配坐标    ·    隐藏外框、风扇及周边零件',22,ash,'rm')
    for j,key in enumerate(('frame','wet')):
        name=OUT/('rear_'+key+'.png')
        assert inventory['sources'][key]['rear']==sha(name)
        x=22+j*984
        label(x+3,99,'冷板、双换热芯与回液管' if not j else '24 个液体域    /    25 处通流接口',24)
        if j:
            label(x+560,99,'热端',21,'#F9AE40')
            label(x+673,99,'回液',21,'#7DD6D0')
            label(x+785,99,'换热通道',21,'#E5E5CE')
        pen.rectangle((x,126,x+w-1,129),fill=lime if j else ash)
        board.paste(Image.open(name),(x,130))
    label(26,1040,'下汇流管   →   泵   →   主算力模块冷板   →   左右后风机换热芯   →   原 U 形回液管',23)
    label(26,1078,'颜色用于区分流路。图中泵头及冷板为试装设计，尚未实测流量、温度和密封性能。',21,ash)
    board.save(OUT/'thermal_path.png')
if __name__=='__main__':
    if 'bpy'in sys.modules:render()
    elif 'compose'in sys.argv:compose()
    else:prepare()
