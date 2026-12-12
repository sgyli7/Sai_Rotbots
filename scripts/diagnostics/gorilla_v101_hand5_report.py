"""Independent readback and status sheet for the locked five-digit mass study."""
from collections import Counter
import numpy as np
from gorilla_v101_hand5_mass import OUT,FIT,legacy,sha,read,dump,ROOT,require,reports


def run():
    data=read(OUT/'ledger.json')
    screen=read(OUT/'corners.json')
    primary=read(OUT/'rigid.json')
    old=read(legacy.B/'mci.json')['scenarios']['nominal']
    for path,pin in data['source_hashes'].items():
        require(sha(ROOT/path)==pin,'Source changed '+path)
    cad=read(FIT/'manifest.json')
    names={q['name']for q in cad['parts']}
    assignments=primary['part_body']
    require(set(assignments)-set(primary['reserve_ids'])==names,'Missing visual occurrence')
    require(primary['bodies']==screen['111']['bodies'],'Wrong operating point')
    require(len(screen)==27 and set(primary['bodies'])==set(old['bodies'])-{'grip_R','grip_L'},'Unexpected model')
    for s in ('R','L'):
        def checked(key):return key.endswith('_'+s) and key.startswith('dg_')
        for n in filter(checked,names):
            owner=('wrist_pitch_' if n.startswith('dg_pitch_')else 'hand_')+s
            require(assignments[n]==owner,'Wrist assignment '+n)
        require(not any(k in names for k in ('dg_adapter_'+s,'dg_link_mount_'+s,
                                             'wrist_ivory_spline_collar_'+s,'board_grip_'+s)),'Stale placeholder')
    energy=[]
    w=np.array([[1.,0,0],[0,1.,0],[0,0,1.],[1,1,0],[1,0,1],[0,1,1],[-.61,.77,.24]])
    for q in screen.values():
        vals=list(q['bodies'].values())
        m=np.array([v['mass_kg']for v in vals])
        p=np.array([v['com_mm']for v in vals])
        I=np.array([v['inertia_com_kg_m2']for v in vals])
        np.testing.assert_allclose(m.sum(),q['mass_kg'],atol=1.e-10,rtol=0.)
        np.testing.assert_allclose(np.average(p,weights=m,axis=0),q['com_mm'],atol=1.e-9,rtol=0.)
        velocity=np.cross(w[:,None,:],(p-q['com_mm'])*1.e-3)
        E=np.einsum('ki,bij,kj->k',w,I,w)+np.einsum('kij,kij,i->k',velocity,velocity,m)
        Ef=np.einsum('ki,ij,kj->k',w,np.asarray(q['inertia_com_kg_m2']),w)
        np.testing.assert_allclose(E,Ef,atol=1e-10,rtol=1e-11)
        energy.extend(np.abs(E-Ef)/2)
    result=dict(source_manifest=sha(FIT/'manifest.json'),rigid=sha(OUT/'rigid.json'),
        geometry_count=len(names),allowances=len(primary['reserve_ids']),cases=len(screen),
        tested_energies=len(energy),max_energy_error_J=max(energy),checker_sha256=sha(__file__),
        assumption='Rigid hands, locked deviation. new_yaw records include original C joint metadata for traceability. Only the axis and pivot are geometry, not an available actuator.')
    dump(OUT/'verification.json',result)
    reports.write_csv(OUT/'moving_components.csv',['part','body','classification','geometry',
                 'light_kg','middle_kg','heavy_kg','x_mm','y_mm','z_mm'],
        ([r['name'],r['body'],r['basis'],r.get('geometry','solid integral'),
          *([r['scenarios_kg'][i][i]for i in range(3)]if 'scenarios_kg'in r else r.get('range_kg',[r['mass_kg']]*3)),*r['com_mm']]
         for r in data['structural_updates']+data['wrist_parts']+data['distal']))
    cp=screen['111']; costs=data['fixed_delta_kg']
    def xyz(a):return ' / '.join(f'{v:.3f}'for v in a)
    rows=['# Gorilla 黑色五指手及三组检修盖 · 质量敏感性','',
        f"中档机械估计 **{cp['mass_kg']:.3f} kg**，较 C 版 {cp['delta_kg']:+.3f} kg，质心变化 {xyz(cp['delta_com_mm'])} mm。"
        '双手减下的质量已被加强腕座、前臂和检修盖大部分抵消。新供电和外接线束没有定案，不能据此认定装机减重。','',
        '1.37 倍仅描述造型。五指掌部、手指与指尖按当前重构形体和内部用料假设单独估算。未采用商用成品重量或商用承载能力。','',
        '## 同姿态比较','',
        '| 工况 | 右侧掌与指 kg | 右侧新腕件 kg | 总质量 kg | 质心 X / Y / Z mm | 右腕俯仰 kg·m² | 右肘俯仰 kg·m² |',
        '|---|---:|---:|---:|---|---:|---:|',
        f"| C | — | — | {old['mass_kg']:.3f} | {xyz(old['com_mm'])} | {data['old_axes']['wrist_pitch_R']['rigid_axial_kgm2']:.5f} | {data['old_axes']['elbow_pitch_R']['rigid_axial_kgm2']:.5f} |"]
    for k in ('000','111','222'):
        v=screen[k];right=v['per_side']['R'];j=v['joints']
        rows.append(f"| {k} | {sum(right[n]for n in ('palm','digit','tip')):.3f} | {right['native_wrist']:.3f} | "
            f"{v['mass_kg']:.3f} | {xyz(v['com_mm'])} | {j['wrist_pitch_R']['rigid_axial_kgm2']:.5f} | {j['elbow_pitch_R']['rigid_axial_kgm2']:.5f} |")
    rows.extend(['','表内轴向量取固定手型、下游部件锁定时对原俯仰轴的惯量投影。三档仅改变新腕件与五指手。其余部位均保持 C 版名义条件，不能代替整机总公差。','',
        '## 新旧件核销','',
        f"原 92 件 CAD {costs['retired_cad']:+.5f} kg，旧抓握和掌感布线 20 项 {costs['retired_installation']:+.5f} kg。"
        '两个旧花键环已经移除，历史记录里的转接盘和原始手部安装盘均未重复加入。'
        f"双前臂替换 {costs['U2']:+.5f} kg，上臂盖 {costs['hatch_upper']:+.5f} kg，前臂盖 {costs['hatch_forearm']:+.5f} kg，大腿盖 {costs['hatch_thigh']:+.5f} kg，含扣除八件原安装件。"
        f"中档新腕及背部电路共 {cp['wrist_kg']:.5f} kg，两只指掌共 {cp['fingers_kg']:.5f} kg。",'',
        '所有数字均为 kg。新增专用电源、外接线束、驱动接口、紧固与热管理若合计超过中档所减的质量，最终机器会比 C 版更重。原腕俯仰和原偏航传动的已装质量继续保留。','',
        '## 估算依据','',
        '三位工况号依次表示外形材料、内部占用与新腕材料。每位取 0、1、2，共 27 组。每组分别汇总质量、质心与整张惯量矩阵。','',
        '- 结构档。以有向包围盒边长估计等效空心壁占比，乘当前链体参考体积。掌部壁厚按 1.8 / 2.4 / 3.0 mm，指节按 1.2 / 1.8 / 2.4 mm。低档采用项目复材密度，中高档用铝材。指尖按弹性体占 50 / 70 / 90% 计算。',
        '- 内部档。每根手指按四处局部驱动体积预留，直径为可用短边的 55 / 70 / 85%，等效长度为 55 / 80 / 100%，质量采用项目既有执行器等效密度。掌部剩余空间按 8 / 14 / 22% 预留内部支撑和电气。不能据此确定电机选型、实际可用净空或输出能力。',
        '- 腕座档。每侧 12 个原生实体按几何积分，材料从项目材料表选取。三个 dg_pitch_ 件随腕俯仰，其余随手。左侧按镜像变换质心与张量。原生件的逐档材料详见 ledger.json。',
        '- 视觉网格中有 28 个非封闭链件以凸包估计。左右掌几何的闭合状态不一致，两侧统一用各自凸包处理，另有 24 个封闭链件直接积分。各局部质量按参考几何分布，安装细节和线束形状仍有误差。','',
        '## 复核及使用限制','',
        f"绑定装配清单 `{result['source_manifest']}`。核对了 {len(names)} 个 CAD 发生件及 {len(primary['reserve_ids'])} 行原有安装预留。"
        f"由 49 个刚体重组并复算 {len(energy)} 项动能，最大误差 {max(energy):.3g} J。数值一致仅证明账目与计算自洽。",'',
        'rigid.json 为中档固定手型。new_yaw 只采用更新后的轴线与中心，其余字段保留 C 的来源信息，不表示已获得驱动能力。试算时偏航固结、旧抓握轴撤除，不推断实际抓取或搬运能力。'
        'corners.csv 提供角点比较，corners.json 保存全张量，moving_components.csv 便于核对变动件。','',
        '仓库根目录依次运行 `.venv/bin/python -B scripts/diagnostics/gorilla_v101_hand5_mass.py` 和 `.venv/bin/python -B scripts/diagnostics/gorilla_v101_hand5_report.py` 可复算。'])
    (OUT/'report_zh.md').write_text('\n'.join(rows)+'\n',encoding='utf-8')
    print(result)


if __name__=='__main__':run()
