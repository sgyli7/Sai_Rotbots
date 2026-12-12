"""Diagnostic contact atlas from the two reopened pads; no change to the robot."""
from pad_fit_check import *
from PIL import Image,ImageDraw,ImageFont
def plate():
    folder=P/'f';N2=2
    report=json.loads((folder/'R.json').read_text())
    left=json.loads((folder/'L.json').read_text())
    samples=np.asarray(report['samples'])
    old,bone,cover=inputs('R')
    trial=one(bd.import_step(folder/(N+'R.step')))
    assert hashfile(folder/(N+'R.step'))==report['STEP']
    r=json.loads((H/'field/pad/R.json').read_text());c=np.array(r['centre_mm']);long=np.asarray(r['long']);normal=np.asarray(r['normal']);span=np.cross(long,normal)
    sheet=Image.new('RGB',(N2*1960,N2*1120),'#161B1D');d=ImageDraw.Draw(sheet)
    lime='#C9F13D';fog='#BCC7CA';ink='#161B1D';amber='#FFAE46';white='#F4F4EF'
    def label(x,y,t,k,c=white,anc='lm'):
        f='Bold' if k>=31 else 'Medium'
        font=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-'+f+'.ttc',k*N2,index=2)
        d.text((x*N2,y*N2),t,c,font=font,anchor=anc)
    def rect(x,y,w,h,fill): d.rectangle((x*N2,y*N2,(x+w)*N2,(y+h)*N2),fill)
    label(35,47,'GORILLA',39,lime);label(258,47,'前臂抱箱垫    /    背面贴合复核',35)
    label(1924,46,'右侧示例    ·    两侧独立 STEP 复读',25,fog,'rm')
    for j in (0,1):
        col=amber if j==0 else lime;x=32+961*j
        rect(x,100,932,827,'#22282B')
        label(x+28,151,['原垫    /    现装配','仿形垫    /    独立小样'][j],31)
        count=report[('before','after')[j]]['contact'];label(x+903,150,f'{count/2117:.1%}',39,col,'rm')
        label(x+29,209,f'支承点   {count:,} / 2,117',23,fog)
        label(x+900,209,f"{1000*report[('kg_prior','kg_trial')[j]]:.2f} g",23,white,'rm')
        for u,v,aa,bb,seat,_ in samples:
            gap=seat-[aa,bb][j]
            fill=lime if gap<=.001 else '#B37B36' if gap<2 else '#EC8A32' if gap<8 else amber
            rect(x+29+6*(u+72),258+6*(v+28),11.4,11.4,fill)
        label(x+31,636,'腕端',21,fog)
        label(x+900,636,'肘端',21,fog,'rm')
        label(x+30,687,'最外测量列纵剖    /    v = −28 mm',22)
        pts=[hit(ob) for ob in ([old,trial][j],bone)];profile=[]
        for u in np.linspace(-72,72,433):
            p=c+u*long-28*span
            pad,seat=[cast(p,-normal)for cast in pts]
            profile.append([u,pad[-1],seat[0]])
        p=np.asarray(profile)
        def xy(xx,yy):return (int(N2*(x+35+6*(xx+72))),int(N2*(734+6*yy)))
        base=[xy(u,z) for u,_,z in p];layer=[xy(u,z)for u,z,_ in p]
        d.polygon([xy(-72,0),xy(72,0),*base[::-1]],fill=amber)
        d.polygon([xy(-72,0),xy(72,0),*layer[::-1]],fill='#849196')
        d.line(base,fill=white,width=3*N2)
        label(x+30,885,'最大背隙',23,fog)
        value=max(aa-z for _,z,aa in p)
        label(x+177,885,f'{value:.2f} mm',27,col)
    rect(37,954,20,20,lime);label(74,963,'贴合',22)
    rect(213,954,20,20,amber);label(250,963,'悬空',22)
    rect(392,954,20,20,'#849196');label(429,963,'橡胶垫',22)
    rect(593,961,27,5,white);label(637,963,'主骨槽底',22)
    label(1923,965,f"两侧共增加  {(report['delta_kg']+left['delta_kg'])*1000:.2f} g",27,white,'rm')
    label(36,1025,'保留原外侧接触面和前 2.45 mm 倒角层。沿原法向每 2 mm 取样，背隙绝对值 ≤ 0.001 mm 记为名义贴合。',24,fog)
    label(36,1071,'所示比例为模型采样结果。胶层厚度、材料压缩与承载能力仍需实测。',24,fog)
    sheet.resize((1960,1120),Image.Resampling.LANCZOS).save(folder/'pad_support.png')
if __name__=='__main__':plate()
