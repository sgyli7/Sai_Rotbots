# Gorilla V10.1 Amber · 整机交付与复验
[五指整机评审](hands.html) · [后舱检修台](console.html) · [C 版联调记录](index.html)

**建议先在受限双支撑中使用五指版。走跑、负载抓取、机加工和实机通电均未放行。** 这是同一机器人的两套独立物理快照。接收端用各自的关节顺序和质量文件，不能交叉加载。

| 项目 | 五指版 · 最新 | 修订 C · 早期联调 |
|---|---:|---:|
| 装配件，另有 4 个印刷标识 | 1,676 | 1,555 |
| 原生 STEP 实体 | 1,622 | 1,555 |
| 名义质量 | 湿态 453.666 kg，干态 453.088 kg | 干态 452.521 kg |
| 湿态轻、重估计 | 422.282 / 489.354 kg | 仅有独立湿态算例 |
| 运动刚体 | 49 | 51 |
| 主动轴 / 驱动 | 24 / 26，五指与手座偏航固结 | 28 / 30，26 路策略指令加 2 路握持 |
| 用途 | 固定手型的站姿和小扰动，另做几何扫角 | 动力选型、控制限幅、双端接收及速度反例 |

## 01　读取正确资产

- [五指版完整 GLB](../../cad/exports/v10_1_service/gorilla_service.glb) 保留掌指表面，使用 [Blender](../../cad/source/v10_1_service/gorilla_service.blend) 可按名称查看。侧栏显示的 [轻量版](../../cad/exports/v10_1_service/gorilla_service_light.glb) 对 17 个精细区域、腕座、进风框、接触垫及其配合骨面保留完整网格。测量使用原生几何。
- [机械 STEP](../../cad/exports/v10_1_service/gorilla_native.step) 按装配位置和毫米单位提供。54 个指掌件仅有表面网格，在 STEP 中主动排除。见[逐件映射](../../evidence/v10_1_service/geometry/placement.json)和[导出复核](../../evidence/v10_1_service/geometry/verification.json)。
- [物性输入](../../hardware/v10_1_service/rigid.json) 绑定 [原装配清单](../../cad/exports/v10_1_service/manifest.json)。[精细显示清单](../../cad/exports/v10_1_service/display.json) 来自相同原生曲面的细分。[最终配色清单](../../cad/exports/v10_1_service/amber.json) 只把两个前格栅边框改成与后格栅相同的 #FFAD14，保留其余所有位置及颜色。三份清单中路径以备份的来源目录为准。
- 由 [Tesollo 双手模型](https://github.com/tesollodelto/tesollo_model/tree/2ce9aca00945af09bb1ad038f3f509824167119e/dg5f) 的短腕分支导出五指表面。按 1.37 倍研究指掌外形，取消商业参考安装座，重新建模腕叉、偏航横轴、掌背小板及检修座。保留 [BSD 许可](../../cad/exports/v10_1_service/LICENSE.Tesollo)。不能套用原厂扭矩、质量、指尖力及负载。参考[标准和短腕尺寸表](https://www.tesollo.com/resources/robotic-hand-product-comparison)。[DLR 尺寸样机](../../images/v10_1_hands/dlr.png) 是依据[几何资料](https://www.dlr.de/de/rm/forschung/robotersysteme/hande/hand-ii/data-sheet-of-dlr-hand-ii) 重建的比较样本。[Shadow 对照](../../images/v10_1_hands/dexee.png) 使用[公开模型](https://github.com/google-deepmind/mujoco_menagerie/tree/526cc497b73413ecd990200b926be9357c6e6b26/shadow_dexee)，附[许可](../../images/v10_1_hands/LICENSE.Shadow)。
- [四个质量情景](../../models/full/gorilla_v10_1_service/README.md) 在坐标 X 向右、Y 向前、Z 向上的系下计算。力学模型用 m、kg、s、rad。台账的坐标为 mm，惯量为 kg·m²。初始姿态和控制器前馈必须成组使用。直接打开裸 XML 不会自动站稳。

## 02　机械与配重

[总质量核算](../../hardware/v10_1_service/report_zh.md) · [2,129 行装机账](../../hardware/v10_1_service/components.csv) · [安装与角度审查](../../evidence/v10_1_service/contacts/README.md)

双膝以两台 [RI115-PH KV40](https://www.cubemars.com/product/ri115-ph-kv40-potting-frameless-torque-motor.html) 的目录参数和 32 倍传动为候选，每膝两路转动惯量合计 1.29149 kg·m²。回折弹簧解析刚度约 310 N·m/rad，轴对称扭转模型约 308。第一道回环局部应力随细化未收敛，端部过渡、载荷寿命和失电保持尚需复核。[实际剖视](../../images/v10_1/knee_section.png) · [弹簧计算](../../evidence/v10_1/spring_fe.json)

轻重情景来自分组质量预算。新手电源、外接总线、真实跨关节线束和动态储线仍未定案。布线表提供长度和质量估算，在原件间直连质心会穿过结构。部分导线和电机壳尚有悬空风险。1 mm 邻近指标只能用于筛查。以检查记录中的实际接触、插入余量和受力要求为准。

原腰杆退役，腰架形成四处抱座。偏航、俯仰按各自运动组验证。三组拆卸件随各自本体运动。骨盆后桥释放后，两只电池抽屉分别可退出 480 mm，不能在锁止状态强抽。[腰部安装](../../images/v10_1_service/saddle.png) · [后拱检修](../../evidence/v10_1_service/geometry/service.json)

前臂橡胶垫与主骨双向原生求交未检出体积重叠。轻量预览取消局部简化后，浮点三角化仍留单侧小于 0.015 mm³ 的数值交体。原件底面并未全贴合。附[纵剖图](../../images/v10_1_service/section.png)、[采样对照](../../images/v10_1_service/pad_support.png)和独立的[左](../../cad/exports/v10_1_service/forearm_crate_hug_pad_L.step)、[右](../../cad/exports/v10_1_service/forearm_crate_hug_pad_R.step)仿形试件。F 版每侧 2,117 个采样点贴合，11 个离散抽离位置未见实体交叠。试件使用中性装配毫米坐标，未列入总重和已测模型。不可用采样贴合率证明胶接与实际负载。

## 03　通风、冷板与检修屏

[气路计算](../../evidence/v10_1_service/thermal/debug.json) · [液路连通性](../../evidence/v10_1_service/thermal/field_wet_audit.json) · [触摸模组](../../evidence/v10_1_service/thermal/screen.json)

前脸两口从斜叶片进风，经过前芯和上升风道，再从背部上方排出。中央和下部补风经左右液冷换热芯后由黄圈排出。上风道使用四个 [50 mm 风机参考](https://www.delta-fan.com/Download/Spec/AUB0512HHB-F00.pdf)，后风道使用两个 [92 mm 风机参考](https://www.delta-fan.com/Download/Spec/AFB0912HHB-F00.pdf)。在假定阻力下，估计两路风量分别为 49.05、48.49 m³/h。仅后路对应液冷换热芯，按 10 K 空气温升，上限约 160 W。风量与空气显热均不能替代芯体、热阻、压力、密封和热循环试验。

机箱上缘的风路有连续空气域，驱动板与前芯间另有[选装导热桥试件](../../cad/exports/v10_1_service/front_bridge_trial.step)，采用[直热管与疏排翅片](../../evidence/v10_1_service/thermal/front_bridge_comparison.json)。当两侧腕驱动的壳温比入风温度高 30 K 时，估算两侧合计可辅助带走 6.50 W。不能把整个上风道的显热上限算给这两块板。与 F 垫组成[独立 1,686 件试装](../../cad/exports/v10_1_service/gorilla_trial.glb)，所列两套试件净增约 0.315 kg，未计入 1,676 件主机或其试验。液路从下汇流管到泵、算力冷板、左右扁管换热芯，经背部 U 形管回流。泵和实际流量尚未锁定。新屏以 [Nextion 2.8 英寸模组尺寸](https://cdn.nextion.tech/wp-content/uploads/2021/07/NX3224F028_011R.pdf) 布置。网页提供本地回放和估计值。触屏指令导出为[协议样例](https://nextion.ca/nis/)，需另配字库、通信与真机检验。不会控制硬件。

## 04　动作与训练

五指版在 4 种质量情景和冷热两类起姿下通过 24 项无载双支撑片段，包括 30 秒站立、5 秒轻摆臂、5 秒腰髋微摆。MuJoCo CPU 与 GB10 上的 MJWarp GPU 独立计算 16,000 个时刻，控制及诊断由主机回读。最大命令差 0.204 N·m，单足承力峰差约 11.92 N。两端传动、线束和手指没有实际校准。重档热态深屈时，两端均在 1.805 秒失稳。浅屈小幅试验最紧驱动使用连续上限的 98.04%。[五指接收记录](../../evidence/v10_1_service/service/sailab.json)

半握时，原 30 个几何工况中有 6 个前摆深蹲工况会撞膝。双肩均按原角与 −8° 至 −10° 外展上限取小值，配合腕角扫查，35,100 个样本最小 39.01 mm。冻结身体其余关节、扣除局部插值误差后的余量下界约 12.77 mm。此为几何条件，未在运动控制器中实现完整联锁。不得把结果外推到任意姿态过渡。

C 版的 5 m/s 三条路线在已具有目标初速的有利开局下，均未完成稳定段，A/B/C 分别于 0.433、0.355、0.436 秒提前失稳。启动、连续 50 m、减速与站稳均未验收。0.1 m/s 参考动作也未通过。换手后仅复验双支撑，不能据此签收走跑能力。未运行 PPO。[速度对照](../../evidence/v10_1/run/review_zh.md)

## 05　复算入口

- 克隆仓库后按 [Gorilla 导航](../../README.md) 拉取 CAD 大文件。在项目根执行 `uv run --extra test pytest -q tests/test_gorilla_frame.py tests/test_gorilla_v101.py tests/test_gorilla_service.py`，可复核几何与物性绑定、模型加载和记录边界。
- 发布的 XML、初态、台账和证据支持独立读取与核对。重建 CAD 或原始动力学验证链还需要先前归档中的原生零件、装配父级和中间数据。程序中的 `artifacts/` 相对路径用于记录这些依赖。
- Sai_Lab 的 C 版和五指版包分别有独立说明与散列。先校验来源。禁止把旧版 action、motor 或 observation 的顺序移到五指版。
