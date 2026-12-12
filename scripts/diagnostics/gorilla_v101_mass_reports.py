"""Frame 10.1 portable audit receipts and budget notes."""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
from pathlib import Path
import numpy as np


def write_csv(path,fields,rows):
    with path.open('w',encoding='utf-8-sig',newline='')as f:
        writer=csv.writer(f,lineterminator='\n')
        writer.writerow(fields)
        for row in rows:
            if len(row)!=len(fields):
                raise ValueError(f"{path.name}: field count differs")
            writer.writerow(row)


def matrix6(m):
    return [m[i][j] for i,j in [(0,0),(1,1),(2,2),(0,1),(0,2),(1,2)]]


def by_region(data):
    """Partition by physically moving groups, not CAD-kit file ownership."""
    groups=defaultdict(list)
    for body,record in data['bodies'].items():
        if body.endswith(('_R','_L')):
            legs=('hip_','thigh_','shin_','forward_','ankle_','foot_','forefoot_','heel_')
            region=('leg' if body.startswith(legs)else 'arm')+body[-2:]
        else:
            region=body
        groups[region].append(record)
    result={}
    for region,members in groups.items():
        m=np.array([v['mass_kg']for v in members])
        center=np.average([v['com_mm']for v in members],weights=m,axis=0)
        result[region]=dict(mass_kg=m.sum(),com_mm=center)
    np.testing.assert_allclose(sum(r['mass_kg']for r in result.values()),data['mass_kg'],atol=1e-8,rtol=0.)
    return result


def worst_centers(rows):
    """Exact separate-axis extrema under independent group intervals at fixed COMs.

    At the optimal centroid c, increasing a weight is beneficial exactly
    on the side of c being optimized. Solve sum(m_i*(x_i-c))=0 by bisection.
    """
    grouped=defaultdict(list)
    for row in rows:
        grouped[row['allocation_id']].append(row)
    positions=[]; limits=[]
    for members in grouped.values():
        positions.append(sum(r['allocation_factor']*r['com_mm']for r in members))
        limits.append(sum(r['kg']for r in members))
    low,_,high=np.asarray(limits).T
    bounds=[]
    for x in np.asarray(positions).T:
        extremes=[]
        for sense in (-1.,1.):
            a,b=min(x),max(x)
            for _ in range(60):
                c=(a+b)*.5
                weights=np.where((x-c)*sense>0,high,low)
                if weights@(x-c)>0:
                    a=c
                else:
                    b=c
            extremes.append(np.average(x,weights=weights))
        bounds.append(extremes)
    return np.asarray(bounds)


def cases_by_node(output,baseline):
    for case,data in output.items():
        for key,row in [*data['bodies'].items(),('ALL',data)]:
            prev=baseline if key=='ALL' else baseline['bodies'][key]
            yield [case,key,row['mass_kg'],*row['com_mm'],*matrix6(row['inertia_com_kg_m2']),
                   row['mass_kg']-prev['mass_kg'],*(np.asarray(row['com_mm'])-prev['com_mm']),
                   np.linalg.norm(row['inertia_com_kg_m2']-prev['inertia_com_kg_m2'])]


def format_reports(out,previous,rows,actions,baseline,totals,source,services):
    now={r['name']:r for r in rows}
    initial={p['name']:p for p in previous['parts']}
    write_csv(out/'parent_1030.csv',
        ['frame_name','original_link','old_mass_kg','disposition','target_names','reason'],
        ([n,r['link'],r['mass_kg'],actions[n]['action'],' | '.join(actions[n]['target']),actions[n]['reason']]
          for n,r in initial.items()))
    write_csv(out/'components.csv',
        ['name','mass_owner','status','category','cad_link','cad_subassembly','material','cad_basis','mass_grade',
         'allocation_id','allocation_method','allocation_factor','sku_or_proxy','mass_source','basis',
         'cad_kg','light_kg','nominal_kg','heavy_kg','com_x_mm','com_y_mm','com_z_mm',
         'Ixx_kgm2','Iyy_kgm2','Izz_kgm2','Ixy_kgm2','Ixz_kgm2','Iyz_kgm2','stl_sha256'],
        ([r['name'],r['body'],r['status'],r['category'],r.get('link',''),r.get('subassembly',''),
          r.get('material',''),r.get('cad_basis',''),r['grade'],r['allocation_id'],r['allocation_method'],
          r['allocation_factor'],r['sku'],r['source'],r['basis'],r['cad_mass_kg'],*r['kg'],*r['com_mm'],
          *matrix6(r['unit_inertia_m2']*r['kg'][1]),r.get('mesh_sha256','')]for r in rows))
    output=source['scenarios']
    regions={name:by_region(data)for name,data in [('frame',baseline),*output.items()]}
    bounds=worst_centers(rows)
    for case in output.values():
        require_inside=(case['com_mm']>=bounds[:,0]-1e-7)&(case['com_mm']<=bounds[:,1]+1e-7)
        if not require_inside.all():
            raise ValueError('Scenario COM outside allocation bounds')
    write_csv(out/'regions.csv',['case','region','mass_kg','com_x_mm','com_y_mm','com_z_mm','delta_vs_frame_kg'],
        ([case,name,rec['mass_kg'],*rec['com_mm'],rec['mass_kg']-regions['frame'][name]['mass_kg']]
          for case,groups in regions.items()for name,rec in groups.items()))
    write_csv(out/'body_delta.csv',
        ['case','body','mass_kg','com_x_mm','com_y_mm','com_z_mm','Ixx_kgm2','Iyy_kgm2','Izz_kgm2',
         'Ixy_kgm2','Ixz_kgm2','Iyz_kgm2','delta_vs_frame_kg','delta_com_x_mm','delta_com_y_mm',
         'delta_com_z_mm','tensor_delta_frobenius_kgm2'],cases_by_node(output,baseline))
    if services:
        write_csv(out/'routes.csv',['route','body_chain','chord_mm','low_mm','nominal_mm','high_mm',
                  'power_bundle_equiv','signal_bundle_equiv','clips','source_end','distal_end',
                  'nominal_wire_only_kg_before_suppressions','accounting_boundary'],
          ([r['id'],' > '.join(r['bodies']),r['chord_mm'],*r['length_scenarios_mm'],r['p'],r['s'],r['clips'],
            *r['ends'],r['wire_nominal_kg_before_suppressions'],r['boundary']]for r in services['branches']))
    names=defaultdict(list)
    for r in rows:names[(r['category'],r['grade'])].append(r)
    grades=[]
    for key,rs in sorted(names.items()):
        grades.append([*key,len(rs),sum(p['cad_mass_kg']for p in rs),*sum(p['kg']for p in rs)])
    write_csv(out/'mass_basis.csv',['category','grade','items','cad_kg','light_kg','nominal_kg','heavy_kg'],grades)
    # List carriers and split treatment, so a component-level mass is not later
    # purchased again as part of a complete actuator or electrical enclosure.
    risk_patterns={
        'plate harness retained':('legbus_','rack_can_','foot_sensor_conduit','humerus_copper_conduit','forearm_copper_conduit'),
        'upper arm reserve':('humerus_aux_battery',),
        'hydraulic-form legacy':('torso_lumbar_cyl','torso_flank_hyd','torso_front_waist','torso_ribcage_'),
        'power service':('pelvis_hv_bus','pelvis_avionics_core','rack_monitor','pack_sense_envelope','rack_io_zone_'),
        'knee high speed':('thigh_knee_medial_ri115','thigh_knee_lateral_ri115'),
        'knee output':('thigh_knee_medial_rotor','thigh_knee_lateral_rotor','knee_pitch_axle'),
        'arm primary':('humerus_outer_cortical_bone','forearm_outer_cortical_bone','shoulder_roll_arch'),
    }
    risks=[]
    for n,r in initial.items():
        audit=actions[n]
        reasons=[label for label,pat in risk_patterns.items() if n.startswith(pat)]
        if r['material']=='actuator_core':reasons.append('legacy effective density')
        if not reasons: continue
        members=audit['target']
        dest=now[n]if n in now else {}
        risks.append([n,' | '.join(reasons),r['mass_kg'],audit['action'],' | '.join(members),
                      dest.get('allocation_id',''),dest.get('grade',''),dest.get('body',''),
                      dest['kg'][1]if dest else '',dest.get('basis',audit['reason'])])
    write_csv(out/'overlap_review.csv',['old_name','accounting_risk','old_kg','disposition','successor_names',
              'same_name_allocation','same_name_grade','same_name_body','same_name_nominal_kg','treatment'],risks)
    return dict(rows_by_grade=grades,checks_by_appearance_or_prior_role=len(risks),regions=regions,
                independent_allocation_com_bounds_mm=bounds,
                legacy_envelope_rows=[r['name']for r in rows if r['grade']=='legacy_envelope'])


def report_text(source,check,summary,service,baseline):
    vals=source['scenarios']
    table=['| 场景 | 总质量 kg | X / Y / Z 质心 mm | 对 Frame 的质量变化 kg |',
           '|---|---:|---|---:|']
    for case in ('light','nominal','heavy'):
        row=vals[case]
        table.append(f"| {case} | {row['mass_kg']:.4f} | "+' / '.join(f'{v:.3f}'for v in row['com_mm'])+
                     f" | {row['mass_kg']-baseline['mass_kg']:+.4f} |")
    mass=check['installed_kg'][1]
    ref=vals['nominal']
    groups=summary['regions']
    region_names={'pelvis':'骨盆','waist_yaw':'腰部转架','torso':'躯干','arm_L':'左臂','arm_R':'右臂','leg_L':'左腿','leg_R':'右腿'}
    region_table=['| 分区 | 初始 kg | 名义 kg | 变化 kg | 名义质心 X / Y / Z mm |',
                  '|---|---:|---:|---:|---|']
    for name,label in region_names.items():
        b=groups['frame'][name]['mass_kg']
        r=groups['nominal'][name]
        region_table.append(f"| {label} | {b:.3f} | {r['mass_kg']:.3f} | {r['mass_kg']-b:+.3f} | "+
                            ' / '.join(f'{v:.2f}' for v in r['com_mm'])+' |')
    bounds=summary['independent_allocation_com_bounds_mm']
    range_text='，'.join(f'{a} {x:.2f} 至 {y:.2f}'for a,(x,y) in zip('XYZ',bounds))
    def xyz(a):return ' / '.join(f'{v:.4f}'for v in a)
    rows=['# Gorilla 10.1 装机质量与刚体复核', '',
          f"用途为离线仿真输入。装配状态 `{source['status']}`，源清单 SHA-256 `{source['source_manifest_sha256']}`。",
          '质量、位置和惯量仍是估算。未授予训练准入、制造、用电、载荷或实机试验许可。','',
          '## 位置和账目','',*table,'',
          f"上版按同一运动体分组重新计算，质量 {baseline['mass_kg']:.5f} kg，质心 {xyz(baseline['com_mm'])} mm。",
          f"本版 {check['cad_occurrences']} 个 CAD 发生件，加 {check['all_rows']-check['cad_occurrences']} 行装机预留。"
          f" 原件处理 {check['old_dispositions']}。逐项账最大代数误差 {check['max_residual_kg']:.3g} kg。",
          f"几何账 {check['source_cad_kg']:.5f} kg，按总成重分后的质量修正 {xyz(check['group_corrections_kg'])} kg，"
          f"额外安装预算 {xyz(check['unmeshed_kg'])} kg。各行依次为轻、名义、重。",
          f"相比原版，名义估计质心变化 {xyz(ref['com_mm']-baseline['com_mm'])} mm。"
          f" 距历史 468 / 495 kg 比较点的差额分别为 {468-mass:+.3f} / {495-mass:+.3f} kg。两点只用于比较。",'',
          '## 按实际运动归属分区','',*region_table,'',
          '同一运动体持有对应电机、安装材料和线段。肩俯仰定子归躯干，腿部控制板归大腿。分区口径与按建模目录统计不同。',
          f"在固定姿态下，若允许各独立计重组在其预算区间内组合，各轴质心的单独包络为 {range_text} mm。"
          '三个方向的极值一般来自不同的质量组合，不能同时施加。这里不含安装偏移和运动误差。','',
          '## 取值方法','',
          '以装配待机姿态的 CAD 世界坐标记录，X 向右、Y 向前、Z 向上。位置用 mm。全部张量以所属质心为原点，坐标轴平行 CAD 世界，单位 kg·m²。全矩阵包含惯量积，按完整平行轴定理合并并独立回算。进入局部机体系时另做刚体旋转和平移。','',
          'STEP 可用时用单件原生体积分计算单位质量惯量，名义质量按供应组或材料账分配。仅有 STL 时按三角体积分作临时估算，体积与质心偏差在检查表中报告。带供应商重量但缺实测质心的器件沿模型体积分布。组件中若含多个刚体，按登记份额分摊，不能把整套质量再加至单个关节。',
          '固定在电机座上的高速转子外形保留随座移动的惯量，轴向相对自转的折算惯量由仿真驱动另计一次。机体张量不含折算项。该近似忽略高速轴耦合陀螺效应。关节速度、齿轮、弹性与稳态能力须另验。','',
          '## 不确定度与装机预算','',
          '各档是相关变化的敏感性工况。没有用统一百分比放大整机，也不假设质心和各个惯量分量的极值恰在这三档。保持 CAD 位置，改变局部质量及其惯量。'
          '具体总成优先采用其提供的三档区间。没有部件区间时，结构件暂按名义质量的 95–105%，金属轴销和紧固件 98–102%，软材、复材和导管 90–115%，旧执行器类占位 80–140%，未固化电气预算及路径 75–135%，尺寸代理 92–112%，电机供方主体 97–103%。'
          '电芯 71 g 为单颗上限，轻档以其 96% 试算，名义和重档均用上限。上述比例是设计假设，并非制造公差、概率置信区间或权威额定数据。','']
    if service:
        rows.extend([f"线束共 {service['route_count']} 条支路，CAD 锚点折线总长 {service['total_chord_m']:.3f} m。"
                     f"预留后的路径总长 {xyz(service['total_run_scenarios_m'])} m，含 8%、22%、50% 绕行。"
                     '这只是各组线束的路径总长，束内并行数量另计。',
                     '线重以 H1 既有 6.5 / 4.9 mm 导线外包截面和 2,750 kg/m³ 等效密度作机械占位。每段按所属运动体放置等效细长体。'
                     '连接器、线夹与外部安装件按局部参考实体累计。原有板内短束、跨接母座、适配器尾缆、上下臂导管与足内传感导管不重复记入。'
                     '电池组内部连接和采集尾端以板面覆盖、厚度及电芯数量估算。实装走线、动态弯曲与维护空间仍待验证。',''])
    rows.extend(['## 复核入口','',
        '- mci.json 供机体系生成器使用。parts.json 与 components.csv 逐件记录体、重心、分配及来源。',
        '- parent_1030.csv 与 overlap_review.csv 用于追溯原件、同名替换及包含关系。body_delta.csv 逐场景给出每体与原版差额。',
        '- mass_basis.csv 按证据与类别汇总。audit.json 记录输入身份和检测结果。services.json 与 routes.csv 保存线束和安装核算（启用时）。',
        f"- 尚由旧等效占位规则处理的行数为 {len(summary['legacy_envelope_rows'])}。均须在硬件收敛时重新核定。",
        '- 保持、装拆、散热、防护、线末端和额定能力均须独立签发。新增预留只参加惯性核算，不作为实体碰撞或采购证明。'])
    return '\n'.join(rows)+'\n'
