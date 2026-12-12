"""Read back the immutable mechanical correction, all installed masses and saved poses."""
from pathlib import Path
import numpy as np
from gorilla_v101_mass import ROOT,sha,read,dump,rel,require
from gorilla_v101_hand5_verified import SAVE,SOURCE,OLD_CAD,PRIOR,VERIFIED,REPORT
import gorilla_v101_hand5_field_check as independent


def compact(p):
    return ' / '.join(f'{x:.3f}'for x in p)


def run():
    master=read(SAVE/'rigid.json')
    dry=read(SAVE/'rigid_dry.json')
    base=read(PRIOR/'rigid.json')
    audit=read(SAVE/'audit.json')
    difference=read(SAVE/'delta.json')
    forks=read(REPORT)
    change=difference['by_group']
    names={'waist_fit':'腰架与压环','waist_caps':'腰部端盖','retirements':'四根旧支杆',
           'rib_fit':'两侧肋板安装座','duct_fit':'后风道安装座','shoulder_fit':'双肩传力件',
           'fork_integration':'大腿叉积分修正'}
    require(set(change)==set(names),'Unexpected change family')
    require(audit['actions']['reintegrated']==2 and audit['actions']['retired']==4,'Machine revision changed')
    require(len(master['bodies'])==49 and len(master['reserve_ids'])==453,'Unexpected body or service inventory')
    waist=sum(change[k]['delta_kg']for k in ('waist_fit','waist_caps','retirements'))
    solid=master['delta_parent_kg']-change['fork_integration']['delta_kg']
    epsilon=max(abs(row['mesh_rel_tensor_error'])for row in forks.values())
    per_fork=1000*forks['thigh_femoral_fork_R']['delta_kg']
    lines=['# Gorilla 五指总装 · 质量与惯量复核','',
       f"**名义湿重 {master['mass_kg']:.3f} kg，干重 {dry['mass_kg']:.3f} kg**。"
       f"计入 {audit['fluid_count']} 个闭合腔体内的 {audit['fluid_kg']:.6f} kg 工质后，"
       f"质心 X / Y / Z 为 {compact(master['com_mm'])} mm，"
       f"比前一版移动 {compact(master['delta_parent_com_mm'])} mm。",'',
       f"相对上一版 {base['mass_kg']:.3f} kg，结构变更净增 {solid:.5f} kg，"
       f"大腿叉计量校正另增 {change['fork_integration']['delta_kg']:.5f} kg。"
       f"肩部调整单独使质心升高 {change['shoulder_fit']['contribution_mm'][2]:.3f} mm，"
       f"腰架、端盖和去除旧支杆合计使重量变化 {waist:+.5f} kg。",'',
       '## 差额来源','',
       '| 分项 | 扣除 kg | 计入 kg | 净额 kg | 对质心 X / Y / Z 的贡献 mm |',
       '|---|---:|---:|---:|---|']
    for k,title in names.items():
        stats=change[k]
        lines.append(f"| {title} | {stats['before_kg']:.5f} | {stats['after_kg']:.5f} | {stats['delta_kg']:+.5f} | {compact(stats['contribution_mm'])} |")
    counts=audit['actions']
    lines.extend(['',
       f"上一版共有 {audit['previous_cad']} 个 CAD 发生件。保留 {counts['retained']} 件，"
       f"同名替换 {counts['replaced']} 件，退役 {counts['retired']} 件，仅校正积分 {counts['reintegrated']} 件，"
       f"新增 {counts['new']} 件。现有 {audit['installed_cad']} 个 CAD 发生件和 {audit['unmeshed_items']} 项安装与工质预留。"
       '四个新腰架限位件单独计重，原电机安装法兰紧固预留保留。驱动反射项不计入刚体张量。','',
       '## 大腿叉校正','',
       f"两件均保留原始几何，改为按样条节点分段进行自适应 Gauss–Kronrod 体积分。每侧从 "
       f"{forks['thigh_femoral_fork_R']['historical_kg']:.6f} kg 修正为 "
       f"{forks['thigh_femoral_fork_R']['mass_kg']:.6f} kg，相差 {per_fork:.3f} g。"
       f"独立高精度网格的单位质量惯量张量相对差最大为 {100*epsilon:.5f}%。"
       '已更新各档质量、质心和全张量。不得按旧几何清单的质量字段覆盖这些值。','',
       '## 估算范围','',
       '| 条件 | 质量 kg | 质心 X / Y / Z mm | 右腕俯仰 kg·m² |',
       '|---|---:|---|---:|'])
    for file,title in [('rigid_dry','名义干态'),('rigid','名义湿态'),('rigid_000','仅手腕轻档'),
                      ('rigid_222','仅手腕重档'),('rigid_light','全项轻档'),('rigid_heavy','全项重档')]:
        v=read(SAVE/(file+'.json'))
        lines.append(f"| {title} | {v['mass_kg']:.3f} | {compact(v['com_mm'])} | {v['joints']['wrist_pitch_R']['rigid_axial_kgm2']:.6f} |")
    lines.extend(['',
       '手腕单项对照保持其他器件名义值。全项轻重档同时改变登记的材料和安装预算，不是实测公差。'
       '五指手按自研结构估算，1.37 倍仅用于造型。手部专用供电和外接总线尚未核定。'
       '新增连接座的胶层、部分附件和最终走线也未包含。不能从静态质量推出抓取能力、热性能或训练准入。','',
       '## 文件与复算','',
       f"原生物性对应装配清单 `{sha(SOURCE)}`，名义湿态文件 `{sha(SAVE/'rigid.json')}`。"
       '关节投影按待机位姿固定手型和偏航，轴向惯量不含高速相对旋转项。质心在 CAD 世界坐标中，X 向右、Y 向前、Z 向上。各刚体全张量取自身质心，单位 kg·m²。','',
       '- rigid.json 为默认湿态。rigid_dry.json、rigid_light.json、rigid_heavy.json 分别用于干态和全项轻重档。旧抓握轴已撤销。',
       '- changes.csv、components.csv、by_body.csv 分别列明逐件变更、装配账和分体差异。fork_integral.json 记录大腿叉校正。palm_sensitivity.csv 记录手腕的 27 组工况。',
       '- verification.json 记录输出回读与动能校验。该核对只验证来源与物性计算。',
       '', '在仓库根目录依次运行以下三个命令。','',
       '```bash',
       '.venv/bin/python -B scripts/diagnostics/gorilla_v101_hand5_verified_gk.py',
       '.venv/bin/python -B scripts/diagnostics/gorilla_v101_hand5_verified.py',
       '.venv/bin/python -B scripts/diagnostics/gorilla_v101_hand5_verified_check.py',
       '```'])
    (SAVE/'report_zh.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    independent.DEST=SAVE
    require(read(independent.PREVIOUS/'ledger.json')['replacement_yaw']==master['new_yaw']==base['new_yaw'],
            'Source yaw datum drifted')
    independent.SRC=VERIFIED
    independent.OLD_CAD=OLD_CAD
    independent.NEW_CAD=SOURCE
    independent.inspect()
    proof=read(SAVE/'verification.json')
    proof['verified_checker']=sha(__file__)
    proof['fork_receipt']=sha(REPORT)
    # Verify a common world-origin inertia with signed before/after terms.
    require(difference['max_tensor_residual_kgm2']<1.e-9,'Origin check failure')
    proof['max_tensor_residual_kgm2']=difference['max_tensor_residual_kgm2']
    proof['mechanical_delta_kg']=solid
    proof['correction_delta_kg']=change['fork_integration']['delta_kg']
    dump(SAVE/'verification.json',proof)


if __name__=='__main__':run()
