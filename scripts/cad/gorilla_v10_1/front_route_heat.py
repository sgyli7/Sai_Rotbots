"""Static thermal design cutaway. No actual thermal performance asserted."""
from front_route_bridge import *
from PIL import Image,ImageDraw,ImageFont
def build():
    meta=json.loads((OUT/'sources.json').read_text())
    w,h=993,1040
    board=Image.new('RGB',(2028,1285),'#161B1D');d=ImageDraw.Draw(board)
    lime='#C9F13D';fog='#CED8D9';amber='#FFAF48';air='#78E4DC';white='#F4F4EF'
    def note(x,y,string,size,color=white,anc='lm'):
        f='Bold' if size>=30 else 'Medium'
        font=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-'+f+'.ttc',int(size),index=2)
        d.text((x,y),string,color,font=font,anchor=anc)
    def mark(x,y,a,b,title,color=white):
        d.line([(x,y),(a,b)],fill=color,width=3)
        d.ellipse((x-6,y-6,x+6,y+6),fill=color,outline='#253137',width=2)
        note(a,b+26,title,25,color)
    note(24,45,'GORILLA',39,lime);note(255,45,'前风道取热试件    /    右侧驱动板与风道内翅片',32)
    for i,name in enumerate(('rear','front')):
        f=OUT/(name+'_frame.png');assert review.sha(f)==meta['sources']['frame'][name]
        board.paste(Image.open(f),(16+i*(w+10),97))
    mark(303,646,455,767,'腕俯仰驱动模块',lime)
    mark(220,870,422,1002,'原驱动散热板')
    mark(522,380,530,561,'新增铝导热桥',amber)
    mark(1417,456,1125,659,'风道内 8 片翅片',air)
    mark(1457,606,1162,831,'原风道壁局部')
    note(28,1179,'热传递设计路径    /    驱动模块 → 散热板 → 导热桥 → 风道壁 → 内翅片 → 前格栅进气',27)
    note(28,1237,'几何贴合已复核。实际传热取决于风道壁材质、导热层和风量，尚未实测。图示隐藏邻件，并按功能分色。',23,fog)
    board.save(OUT/'thermal_bridge.png')
if __name__=='__main__':build()
