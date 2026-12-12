"""Generate physical cross sections from the exact free-space witnesses.
Counterfactual plugs are inserted by the original V10 duct auditor.
"""
from air_check import *
import manifold3d as md
from PIL import Image,ImageDraw,ImageFont
from air_balance import run as calculate

def frame(area):
    return [p.tolist()for p in area.to_polygons()]
def plate(sections,out):
    N=2
    image=Image.new('RGB',(1740*N,1050*N),'#171c1e');draw=ImageDraw.Draw(image)
    def label(x,y,t,k,c='#f5f4ed',bold=False):
        font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans'+('-Bold'if bold else '')+'.ttf',k*N)
        draw.text((x*N,y*N),t,font=font,fill=c)
    label(44,23,'GORILLA    /    10.1     AIRFLOW',33,bold=True)
    label(43,72,'Free area in right-side CAD sections     /     nominal static rotor phase     /     mm²',19)
    label(1280,31,'THERMAL   01    +    02',23,'#c7fc32',True)
    label(1280,66,'Flow capacity study   /   geometric cuts',16)
    labels=['Front core','Upper fan pair','Neck transfer','Upper grille','Centre slots · shared','Underbody intake','Liquid heat exchanger','Rear ring · exit']
    for i,((tag,area),title)in enumerate(zip(sections.items(),labels)):
        left=42+(i%4)*420;top=125+i//4*426
        col='#b9ee40' if i<4 else '#ffba34'
        draw.rectangle((left*N,top*N,(left+397)*N,(top+408)*N),fill='#242b2c')
        label(left+17,top+14,'%02d   %s'%(i+1,title),19,bold=True)
        a,b,c,d=area.bounds()
        scale=min(337/max(c-a,1),250/max(d-b,1))
        shapes=[]
        for poly in area.to_polygons():
            signed=np.sum(poly[:,0]*np.roll(poly[:,1],-1)-poly[:,1]*np.roll(poly[:,0],-1))*.5
            xy=[((left+199+scale*(x-(a+c)/2))*N,(top+196-scale*(z-(b+d)/2))*N)for x,z in poly]
            shapes.append((signed,xy))
        for signed,xy in sorted(shapes,key=lambda k:-abs(k[0])):
            draw.polygon(xy,fill=col if signed>0 else '#242b2c')
        label(left+16,top+344,'%.0f mm²'%area.area(),23,col,True)
        label(left+16,top+376,tag,15)
    label(42,996,'1–4   Front core to upper outlet            5 + 6   Parallel feeds to rear exchanger and yellow-ring discharge',19)
    image.resize((1740,1050),Image.Resampling.LANCZOS).save(out/'sections.png')

def check(source,out):
    old=fc.measure
    counted={};sections={};details={}
    def measure(air,route,sign):
        result=old(air,route,sign)
        pair=(route,sign)
        counted[pair]=counted.get(pair,0)+1
        if counted[pair]!=1:return result
        data=details.setdefault('R'if sign==1 else'L',{})
        def put(label,area):
            if sign==1:sections[label]=area
        if route=='upper':
            local=air.translate((-310*sign,-208,-1889)).rotate((0,0,20*sign)).rotate((-90,0,0))
            outflow=fc.rotate_x(air,fc.UPPER,True).rotate((-90,0,0))
            mid=air.rotate((-90,0,0))
            data['front_min_mm2']=min(local.slice(y+.27).area()for y in range(10,48,2))
            put('Front local Y  −61 mm',local.slice(61))
            put('Y  −197.25 mm',mid.slice(197.25))
            put('Y  −314 mm',mid.slice(314.))
            put('Upper local Y  −386 mm',outflow.slice(386.))
        if route=='centre':
            low=fc.rotate_x(air,fc.LOWER,True)
            mid=fc.rotate_x(air,fc.MIDDLE,True)
            inlet=(mid^fc.box(-30,-464,1665,60,78,64)).rotate((-90,0,0))
            put('Spine local Y  −406 mm',inlet.slice(406))
            # Rear exchanger working annulus. Intersect the actual liquid
            # tube clearances with the useful frontal annulus, excluding hub.
            ann=(md.CrossSection.circle(44.6,256)-md.CrossSection.circle(17.7,256)).translate((286*sign,1889))
            transverse=low.rotate((-90,0,0))
            slices={str(y):transverse.slice(y)^ann for y in [312,315,318,321,324]}
            through=ann
            for cut in slices.values():
                through=through^cut
            samples={key:cut.area() for key,cut in slices.items()}
            data['including_isolated_cavities_mm2']=samples
            data['matrix_min_mm2']=through.area()
            data['matrix_present_in_probe']=data['matrix_min_mm2'] < .94*ann.area()
            data['matrix_annulus_mm2']=ann.area()
            data['rear_exit_mm2']=result['outlet_sample']
            data['centre_shared_mm2']=result['throat']
            data['matrix_area_method']='Shared open pixels at five depths from Y -312 to -324 in the local fan annulus. Intersecting both wall slices excludes the enclosed fluid lumens. The separate per-plane totals can include blind and sealed cavities.'
            if sign==1:
                data['_matrix']=through
                data['_mouth']=(transverse.slice(362)^md.CrossSection.square((96,98),center=True).translate((286,1889)))
        if route=='bottom':
            low=fc.rotate_x(air,fc.LOWER,True)
            footprint=md.CrossSection.square((27,51),center=True).offset(5,circular_segments=360).translate((sign*300.5,-274.5))
            put('Tilted port Z  1804 mm',low.slice(1804)^footprint)
            if sign==1:
                put('Through Y  −312 to −324 mm',data.pop('_matrix'))
                put('Rear local Y  −362 mm',data.pop('_mouth'))
        return result
    fc.measure=measure
    try:report=inspect(source,out)
    finally:fc.measure=old
    for side,values in details.items():assert values['matrix_present_in_probe'],side
    report['geometry']=details
    report['inputs'].update(section_program=hashfile(Path(__file__)))
    dump(out/'connectivity.json',report)
    plate(sections,out)
    dump(out/'sections.json',dict(inputs=report['inputs'],units='mm',slices=[dict(plane=k,free_mm2=v.area(),polygons=frame(v))for k,v in sections.items()]))
    calculate(out,False)

if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('--coolant',type=Path,default=H/'parts/coolant')
    a.add_argument('--source',type=Path)
    a.add_argument('--out',type=Path,default=OUT)
    q=a.parse_args();q.out.mkdir(exist_ok=True,parents=True)
    if q.source is None:
        q.source=q.out/'assembly'
        rows,edits=overlay(q.source,q.coolant)
        dump(q.out/'static.json',static(rows,edits))
    check(q.source,q.out)
