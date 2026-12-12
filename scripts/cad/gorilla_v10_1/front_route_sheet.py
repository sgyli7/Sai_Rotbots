"""Air passage engineering sheet from registered Blender panels, photographed in C's fixed pose."""
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw,ImageFont
import json,math,hashlib
BASE=Path(__file__).resolve().parents[3]
OUT=BASE/'artifacts/gorilla_v0_2/v10_1/front_route'
green='#C8F22E';warm='#FFAD43';white='#F4F4EF';light='#CED6D7';ink='#141A1C';teal='#6ADBD3';black='#0A2125'
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def load(key,name):
    f=OUT/key/(name+'_frame.png')
    meta=json.loads((f.parent/'sources.json').read_text())
    assert meta['sources']['frame'][name]==sha(f)
    assert meta['sources']['frame']['source']==info['source']
    return Image.open(f)
def note(x,y,string,size,color=white,align='lm'):
    file='Bold' if size>=28 else 'Medium'
    font=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-'+file+'.ttc',int(size),index=2)
    d.text((x,y),string,color,font=font,anchor=align)
def arrow(a,b,color,width=6,size=26):
    a,b=np.array(a),np.array(b)
    v=(b-a)/np.linalg.norm(b-a);u=np.array([-v[1],v[0]])
    t=b-v*size
    d.line([tuple(a),tuple(t+v*1.5)],fill=color,width=width)
    d.polygon([tuple(b),tuple(t+u*.44*size),tuple(t-u*.44*size)],fill=color)
def tag(x,y,no,label):
    d.ellipse((x-19,y-19,x+19,y+19),fill=green)
    note(x,y-1,no,22,ink,'mm');note(x+35,y,label,32)
def dot(x,y,c=green):
    d.ellipse((x-7,y-7,x+7,y+7),fill=c,outline=ink,width=2)
def lead(pts,col=light):
    d.line(pts,fill=col,width=3)
    dot(*pts[-1],col)

info=json.loads((OUT/'evidence.json').read_text())
s=info['sides']['R']['sections_mm2']
p=Image.new('RGB',(2270,1338),ink);d=ImageDraw.Draw(p)
note(30,48,'GORILLA',42,green)
note(280,48,'前格栅进风    →    肩背上方排风',39)
note(2238,48,'机箱风道     /     装配几何核查',27,light,'rm')
p.paste(load('port','section'),(22,102))
p.paste(load('hero','front').resize((609,478),Image.Resampling.LANCZOS),(1640,102))
p.paste(load('hero','back').resize((609,478),Image.Resampling.LANCZOS),(1640,592))
p.paste(load('twin','fan').resize((434,281),Image.Resampling.LANCZOS),(997,671))
# Projection labels co-registered to the orthographic views. No CFD vector inference.
note(53,147,'左侧通道    /    隐藏风道外壁',26)
d.rectangle((55,182,74,201),fill=teal);note(87,190,'青色为扣除装配件后的空气空间',23)
tag(96,721,'1','前部进风框')
note(78,776,'外部空气穿过百叶与芯体',25)
for y in [823,864,905]:arrow((212,y),(474,y-14),green,6,25)
tag(223,389,'2','上升弯道')
note(205,441,'左右各一路，向上转入肩背',24)
lead([(208,479),(505,479),(657,421)])
for a,b in [((648,611),(678,536)),((698,479),(704,397)),((749,340),(822,289)),((873,277),(944,258)),((1005,257),(1070,257)),((1100,271),(1171,311))]:arrow(a,b,black,7,24)
tag(1022,587,'3','并联增压风机')
note(1004,637,'每侧两台，整机四台',24)
lead([(1000,544),(969,515),(957,279)])
tag(1309,476,'4','上部小格栅')
note(1291,532,'从背面两处排出',24)
for h in [0,32,64]:arrow((1250+h*.45,261+h),(1470+h*.45,334+h),green,6,25)
note(1664,135,'前视    /    两处进风',25,green)
note(1664,625,'后视    /    上小下大',25)
for x in [1860,2029]:lead([(x,655),(x,723)],green)
for dx in [-1,1]:
    lead([(1944+dx*284,832),(1944+dx*160,832)],warm)
d.rectangle((1640,1032,2248,1072),fill='#2E2A23')
note(1944,1051,'橙色大格栅属于独立的后置液冷换热风路',22,warm,'mm')
d.rectangle((22,1070,1621,1198),fill='#232C2E')
note(49,1108,'单侧自由截面',25,teal)
note(49,1158,'静止叶片位置',21,light)
for x,label,key in [(377,'前芯体','core'),(673,'双风机','rotor'),(967,'后弯段','neck'),(1270,'上格栅','grille')]:
    note(x,1105,label,22,light)
    note(x,1155,f'{s[key]:,.0f} mm²',32)
d.rectangle((1640,1082,2248,1198),fill='#24302C')
note(1664,1114,'两路均连通',28,green)
note(1664,1160,'在后弯道插入 1 mm 封板，前后即断开。',22)
note(30,1248,'箭头表示设计气流方向。截面积来自实件网格切片，不能据此推算实际风量、温差或散热功率。',25,light)
note(30,1296,'背部大格栅和 U 形回液管服务于后置换热器。前部空气在独立风道中流动。',23,light)
p.save(OUT/'front_route.png')
