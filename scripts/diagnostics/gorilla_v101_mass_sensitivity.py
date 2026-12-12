"""Off-line dry/wet sensitivity and historical comparison. No changes to the signed dry accounting input."""
from __future__ import annotations

import argparse
from collections import defaultdict
from itertools import product
from pathlib import Path
import math
import numpy as np

from gorilla_v101_mass import (
    WORK,ROOT,SCENARIOS,read,dump,sha,rel,require,rollup,frames,ledger,reports,is_work
)
from gorilla_v101_mass_check import custody,kinetic

PUMP='https://shop.alphacool.com/en/shop/pumpen/ddc/pum-alphacool-es-laing-ddc310-pump-single-black-plastic-bottom'
VESSEL='https://shop.alphacool.com/en/shop/reservoirs-distro-plates/other-reservoirs/terms-and-conditions-alphacool-eisstation-ddc-solo-expansion-tank'
STOCK=ROOT/'scripts/cad/gorilla_v10/flush_back.py'
OTHER_SOURCES=[ROOT/'scripts/cad/gorilla_v10/inlets.py',ROOT/'src/sai_agent/gorilla_v02_cad/torso_pelvis.py',
               ROOT/'robots/gorilla_v0_2/design/v10_frame/hardware_plan.md']
FAMILIES=('structure','actuation','electronics','installation')


def cooling(cad,rows):
    """Fixed-pose sensitivity only. Excludes unresolved heat exchanger and hose volumes."""
    current={x['name']:x for x in cad['parts']}
    by_name={r['name']:r for r in rows}
    items=[]
    def xyz(name):
        return np.array(current[name]['com_mm'])
    def fluid(name,vol,reason,origin=None):
        src=by_name[name]
        require(src['body']=='torso' and vol>0,f'{name}: fluid anchor')
        rho=np.array([.96,1.,1.10])
        items.append(dict(name='wet_bore_'+name,body='torso',kg=rho*vol/1e6,
                          com_mm=np.asarray(origin if origin is not None else src['com_mm']),
                          unit_inertia_m2=src['unit_inertia_m2'],basis=reason,source=name,
                          volume_ml=vol/1000.,density_kg_per_L=rho))
    inner=11.5
    # Volume of an annular sweep divided by its area gives its developed
    # length. The main header is a straight, transverse through bore.
    for side in ('L','R'):
        for stem,radius in [('coolant_return',15.),('cooler_ferrule',23.),('collector_ferrule',21.)]:
            n=f'torso_dorsal_{stem}_{side}'
            wall=current[n]['volume_mm3']
            volume=wall*inner**2/(radius**2-inner**2)
            fluid(n,volume,'Inner volume from wall volume and sweep radius ratio. Curved volume centre and unit tensor use wall as a proxy.')
    header='torso_dorsal_collector'
    origin=(xyz(header+'_ferrule_L')+xyz(header+'_ferrule_R'))/2
    length=np.diff(np.asarray(current[header]['bbox_mm']),axis=0)[0,0]
    require(abs(length-164)<.05,'Changed header span')
    fluid(header,math.pi*length*inner**2,'Single through bore in the collector, measured between sleeve faces.',origin)
    # This is a mass location proxy. No cavity, motion or mounting fit is implied.
    axis=np.asarray(cad['metadata']['stance']['world_transforms_mm']['root'])[:3,:3]
    higher=(xyz('torso_dorsal_cooler_ferrule_R')+xyz('torso_dorsal_cooler_ferrule_L'))/2
    center=(origin+higher)/2
    def box(name,dimensions,kg,why,source):
        spec=dict(id=name,link='torso',com_mm=center,size_mm=dimensions,rotation=axis,kg=kg,
                  grade='sensitivity',sku='mass only',source=source,basis=why)
        items.append(ledger.make_reserve(spec,current,{},frames.GROUPS))
    box('wet_ddc_drive',[62,62,30],[.17]*3,'One DDC310 pump mass proxy. Packaging excluded.',PUMP)
    vessel=np.array([102.,82.,89.])
    # Thin-wall equivalents, not the listed gross/store weight of the accessory.
    plastic=np.array([2.5,3.5,4.5])
    base=np.array([.8,1.2,1.6])
    rho1=cad['materials']['nylon']['density_kg_m3']
    rho2=cad['materials']['steel']['density_kg_m3']
    wall=(vessel.prod()-np.prod(vessel[None,:]-2*plastic[:,None],axis=1))*rho1*1e-9
    plate=vessel[0]*vessel[1]*base*rho2*1e-9
    box('wet_vessel_equivalent',vessel,wall+plate,
        'DDC tank size reference. Equivalent nylon wall 2.5/3.5/4.5 mm and steel backing 0.8/1.2/1.6 mm. Tank shell only.',VESSEL)
    box('wet_vessel_fill',[85,65,41],.250*np.array([.50,.70,.90])*np.array([.96,1.,1.10]),
        '250 mL tank reference at 50/70/90% for mass sensitivity. No prescribed operating fill.',VESSEL)
    fastener=by_name['pelvis_tray_bolt_fore_R']['kg'][1]
    # Local bracket outside reservoir foot only. No credit for the existing M4 screws.
    shoe=102*42*np.array([1.5,2.,3.])*cad['materials']['alu']['density_kg_m3']*1e-9
    box('wet_external_support',[102,42,5],shoe+4*fastener,
        'Support surface outside the reservoir base. Four external fastener equivalents unrelated to the existing mounting kit.',
        'CAD reference alloy and pelvis_tray_bolt_fore_R')
    require(not (set(r['name']for r in items)&by_name.keys()),'Cooling name collision')
    return items


def classify(rows,cad):
    kit={x['name']:x.get('h1',{}).get('kit') for x in cad['parts']}
    by_group=defaultdict(list)
    for i,r in enumerate(rows):
        by_group[r['allocation_id']].append(i)
    category={}
    for key,idx in by_group.items():
        subsystems={kit.get(rows[i]['name'])for i in idx}
        types={rows[i]['category']for i in idx}
        require(len(types)==1,f'{key}: nonunique reserve classification')
        if types!={'cad'}:
            family='installation'
        elif subsystems&{'upper','rotary','knee','motor'}:
            family='actuation'
        elif subsystems&{'main','sense','legbus','power','boards','pack'}:
            family='electronics'
        else:
            family='structure'
        category[key]=family
    return category


def combine(rows,kg):
    by_body=defaultdict(list)
    require(len(rows)==len(kg),'Missing component')
    for v,m in zip(rows,kg):
        require(v['kg'][0]-1.e-10<=m<=v['kg'][2]+1.e-10,v['name']+' outside registered limits')
        by_body[v['body']].append((m,v['com_mm'],m*np.array(v['unit_inertia_m2'])))
    require(set(by_body)==set(frames.GROUPS),'Dropped body')
    states={body:rollup(by_body[body])for body in frames.GROUPS}
    full=rollup((r['mass_kg'],r['com_mm'],r['inertia_com_kg_m2'])for r in states.values())
    test=[dict(v,kg=[float(m)])for v,m in zip(rows,kg)]
    residual=kinetic(test,full,0)
    return dict(**full,bodies=states,max_energy_error_J=residual)


def assess(rows,categories,wet,mode):
    """Explore a finite hyperrectangle of provided local allowances.

    At each historical target, retain all crossings of its edges. On one edge
    only a single subsystem sweeps between nominal and its high budget. This
    keeps purchase fractions tied and the other subsystem masses unchanged.
    """
    category=np.array([categories[v['allocation_id']] for v in rows])
    mass=np.array([v['kg']for v in rows])
    weights={j:(mass[category==j,2]-mass[category==j,1]).sum()for j in FAMILIES}
    nominal=float(mass[:,1].sum())
    maximum=float(mass[:,2].sum())
    offset=sum(q['kg'][1]for q in wet)
    wet_maximum=sum(q['kg'][2]for q in wet)
    result={}; crossings={}; corners=[]
    for levels in product((0.,1.),repeat=len(FAMILIES)):
        factors=dict(zip(FAMILIES,levels))
        value=nominal+offset+sum(weights[j]*f for j,f in factors.items())
        corners.append(dict(factors=factors,kg=value))
    np.testing.assert_allclose(corners[-1]['kg'],maximum+offset,atol=1.e-8,rtol=0.)
    for goal in [468.,495.]:
        cases=[]
        for j in FAMILIES:
            for c in corners:
                fraction=(goal-c['kg'])/weights[j]
                if c['factors'][j]!=0 or not 0<=fraction<=1:
                    continue
                levels={**c['factors'],j:fraction}
                # Interpolate each *component's own mass interval*. Totals are
                # never scaled and no extra central load is inserted.
                f=np.array([levels[k]for k in category])
                kg=mass[:,1]+(mass[:,2]-mass[:,1])*f
                state=combine(rows+wet,[*kg,*(a['kg'][1]for a in wet)])
                np.testing.assert_allclose(state['mass_kg'],goal,atol=1e-9,rtol=0.)
                key=f'{mode}_{goal:.0f}_{len(cases):02}'
                cases.append(key)
                crossings[key]=dict(**state,factors=levels,interpolated=j)
        result[str(int(goal))]=dict(cases=cases,target_kg=goal,
            reached=bool(cases),distance_above_corner_kg=max(0.,goal-maximum-wet_maximum),
            nominal_ancillaries_max_kg=maximum+offset,upper_ancillaries_max_kg=maximum+wet_maximum)
    return dict(weights_above_nominal_kg=weights,corners=corners,comparison=result,cases=crossings)


def publish(source,out):
    require(is_work(out) and out.resolve()!=source.resolve(),'Separate study directory required')
    model=read(source/'mci.json')
    proof=custody(source,model)
    require(not model['provisional'],'Use verified dry ledger')
    cad=read(ROOT/model['source_manifest'])
    rows=read(source/'parts.json')
    categories=classify(rows,cad)
    wet=cooling(cad,rows)
    dry=assess(rows,categories,[],'dry')
    moist=assess(rows,categories,wet,'wet')
    states={}
    for i,scenario in enumerate(SCENARIOS):
        kg=[r['kg'][i] for r in rows+wet]
        states['wet_'+scenario]=combine(rows+wet,kg)
        for key in frames.GROUPS:
            if key=='torso':continue
            for field,value in states['wet_'+scenario]['bodies'][key].items():
                np.testing.assert_allclose(value,model['scenarios'][scenario]['bodies'][key][field],rtol=1e-11,atol=1e-10)
    outputs=dict(**states,**dry['cases'],**moist['cases'])
    baseline=model['scenarios']['nominal']
    def write_cases():
        for key,v in outputs.items():
            for n,b in [('ALL',v),*v['bodies'].items()]:
                yield [key,n,b['mass_kg'],*b['com_mm'],*reports.matrix6(b['inertia_com_kg_m2']),
                       *[v.get('factors',{}).get(k,'')for k in FAMILIES]]
    out.mkdir(exist_ok=True,parents=True)
    reports.write_csv(out/'states.csv',['case','body','kg','x_mm','y_mm','z_mm','Ixx','Iyy','Izz','Ixy','Ixz','Iyz',*FAMILIES],write_cases())
    reports.write_csv(out/'source_families.csv',['allocation','family'],categories.items())
    study=dict(scope='Independent fixed-pose sensitivity. No reserve in dry model, installation, thermal, operating or training approval.',
               dry_mci_sha256=proof['mci_sha256'],sources={rel(p):sha(p)for p in [Path(__file__),STOCK,*OTHER_SOURCES]},
               inputs={name:sha(out/name)for name in ['states.csv','source_families.csv']},
               pump_source=PUMP,vessel_source=VESSEL,wet_additions=wet,wet=states,dry_test=dry,wet_test=moist)
    dump(out/'study.json',study)
    wet_nom=states['wet_nominal']
    def xyz(x):return ' / '.join(f'{v:.3f}'for v in x)
    table=['| 情景 | 新增加 kg | 湿态总质量 kg | 湿态质心 X / Y / Z mm |',
           '|---|---:|---:|---|']
    for i,k in enumerate(SCENARIOS):
        ref=states['wet_'+k]
        table.append(f"| {k} | {sum(a['kg'][i]for a in wet):.3f} | {ref['mass_kg']:.3f} | {xyz(ref['com_mm'])} |")
    text=['# 干态主账之外的质量敏感性','',
          f"对应干态 mci.json 的 SHA-256 为 `{proof['mci_sha256']}`。不写回主账。",'',
          '## 液冷质量情景','',*table,'',
          f"名义湿态相对名义干态质心变化为 {xyz(wet_nom['com_mm']-baseline['com_mm'])} mm。"
          '新增量只随躯干运动。装配位姿下，泵和储液部件的估计位置取后部总管与左右上接头中心的中点，快照中的液体按刚性附着处理。'
          '该位置只作力矩估计，未核定空间、晃动或实际回路。','',
          f"以 [DDC310 技术表]({PUMP}) 的 170 g 泵体为参照。"
          f"[独立 DDC 储液部件]({VESSEL}) 仅提供 102 × 82 × 89 mm 外形和 250 mL 规模。"
          '储液壳体按 2.5 / 3.5 / 4.5 mm 尼龙壁和 0.8 / 1.2 / 1.6 mm 钢底板估算，绝不重复加入店铺标重。'
          '外支座按 102 × 42 mm 的三档铝板与四个已有规格的紧固件计。工质等效密度取 0.96 / 1.00 / 1.10 kg/L，桶内取 50% / 70% / 90% 作为算例。以上仅为机械质量预算。','',
          f"两根已成型回管、四只对应套管和一根汇流管的孔腔约 {sum(r.get('volume_ml',0.)for r in wet):.1f} mL。"
          '以 flush_back.py 中 11.5 mm 孔半径和各管壁体积换算，管内工质的质心与单位惯量沿用相应零件近似。'
          'torso_pelvis.py 的旧铜歧管为实心扫掠，inlets.py 的前换热芯未定义液道，不能把整块实体或通风空腔计成液体。'
          '本项不含未知的芯内通道、另配管线与接头、密封或末端加长线。也不确认候选泵与现有热态、介质和安装条件兼容。','',
          '## 历史 468 / 495 kg 比较点','',
          '按原始采购组分别归类，原结构与金属件、驱动机械、新旧电子与电池、安装预留四组独立变化。'
          '每件使用已登记的名义和重档差额。同一采购组始终保持原分摊比例。'
          '检查四组的 16 个端点组合及其相邻连线。命中目标时只在穿过目标的一组内插，其他三组固定。'
          '同一个总质量可以对应多套惯量。表中列出各路径，不为达到目标额外添加配重或统一放大全机。','',
          '各组单独取重档的增量依次为 '+xyz(list(dry['weights_above_nominal_kg'].values()))+' kg。','']
    for label,check in [('干态',dry),('湿态',moist)]:
        for goal,r in check['comparison'].items():
            if r['cases']:
                cs=np.array([check['cases'][v]['com_mm']for v in r['cases']])
                text.append(f"- {label} {goal} kg 在现有区间内，有 {len(cs)} 组合穿过该点。"
                            f"逐轴质心低值为 {xyz(cs.min(axis=0))} mm，高值为 {xyz(cs.max(axis=0))} mm。")
            else:
                text.append(f"- {label} {goal} kg 超出现有预算。所有已计项目取重档为 {r['upper_ancillaries_max_kg']:.3f} kg，"
                            f"仍差 {r['distance_above_corner_kg']:.3f} kg。未虚构缺失重量。")
    text.extend(['','湿态内插比较保持液冷附加量在名义档。未命中目标时另用湿态全重档检验是否存在余量。'
        '各档属于设计假设，不能保证实际机器永远在该区间以内。','',
        'study.json 保存计算依据、独立情景及逐体全惯量。states.csv 给出质心和六个惯量分量，坐标系与主账相同，张量单位 kg·m²。'
        'source_families.csv 记录每个采购组的分区。'])
    (out/'sensitivity_zh.md').write_text('\n'.join(text)+'\n',encoding='utf-8')
    require(sha(source/'mci.json')==proof['mci_sha256'],'Dry ledger changed while analysing')
    print('\n'.join(table+text[-7:-3]))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dir',type=Path,default=WORK/'final')
    parser.add_argument('--out',type=Path,default=WORK/'sensitivity')
    args=parser.parse_args()
    publish(args.dir,args.out)
