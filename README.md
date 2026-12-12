[![Sai Robots · Gorilla V10.1 Amber 与 Harbor 蓝 Goose V0.3R3](docs/releases/20261212/sai_robots_amber.jpg)](docs/releases/20261212/sai_robots_amber.jpg)

<p align="center">
  <a href="#gorilla-v02"><b>Gorilla</b></a> · <a href="#goose-v03r3"><b>Goose</b></a> · <a href="#quick-start">快速开始</a> · <a href="#archive">历史设计</a>
</p>

**Sai Robots** 开源双足机器人项目。Gorilla 探索双手搬运，Goose 用长颈和四连杆喙探索衔取与拖拽。封面为两台数字样机的独立取景。

<a id="gorilla-v02"></a>

<p><a href="robots/gorilla_v0_2/README.md"><picture>
  <source media="(max-width: 600px)" srcset="docs/releases/20261212/gorilla_amber_mobile.jpg">
  <img src="docs/releases/20261212/gorilla_amber.jpg" alt="Gorilla V10.1 Amber，前侧、侧面和后侧。黑色五指掌，前后格栅配橙色边框。">
</picture></a></p>

**Gorilla V10.1 Amber**　黑色五指掌装在重做的腕座上。腰部更新四处抱座，肩部调整了配合位。前后通风格栅边框同为 **#FFAD14**。整机包含 **1,676 个装配件**，湿态名义质量为 **453.666 kg**。

[**Gorilla →**](robots/gorilla_v0_2/README.md) · [GLB · 83 MiB](robots/gorilla_v0_2/cad/exports/v10_1_service/gorilla_service_light.glb) · [Blender](robots/gorilla_v0_2/cad/source/v10_1_service/gorilla_service.blend) · [机械 STEP](robots/gorilla_v0_2/cad/exports/v10_1_service/gorilla_native.step) · [仿真复验与限制](robots/gorilla_v0_2/design/v10_1/review_zh.md)

固定手指与腕偏航的模型通过了无载双支撑 CPU 与 GPU 复验。走跑、负载抓取和实机通电仍待验证。

<a id="goose-v03r3"></a>

<p><a href="robots/goose_v0_2/README.md"><picture>
  <source media="(max-width: 600px)" srcset="docs/releases/20261212/goose_r3_mobile.jpg">
  <img src="docs/releases/20261212/goose_r3.jpg" alt="Goose V0.3R3 · Harbor、Graphite、Warm Cream 和 Iris，髋距 280 mm，名义质量 16.348 kg，18 个主动轴。">
</picture></a></p>

**Goose V0.3R3**　长颈让喙可以向前探出，侧置双腿在下蹲时折向机身。录制的仿真姿态中，双脚保持贴地，机身下降 **197 mm**。四款配色共用同一套 R3 几何和姿态。

[**Goose →**](robots/goose_v0_2/README.md) · [四款配色](robots/goose_v0_2/README.md#r3-studio-colorways) · [三种姿态](robots/goose_v0_2/images/v03r3_graphic_20261212/goose_v03r3_color_pose_matrix.png) · [验证进度](robots/goose_v0_2/README.md#r3-validation)

<a id="quick-start"></a>

## 快速开始

在 [Gorilla Amber 轻量模型](robots/gorilla_v0_2/cad/exports/v10_1_service/gorilla_service_light.glb) 页面下载原文件，用 Blender 导入 GLB 即可旋转查看。也可通过 Git LFS 只拉取本版 CAD。

~~~sh
GIT_LFS_SKIP_SMUDGE=1 git clone https://github.com/sgyli7/Sai_Rotbots.git
cd Sai_Rotbots
git lfs install --local
git lfs pull --include="robots/gorilla_v0_2/cad/*/v10_1_service/**"
~~~

<details>
<summary><b>开发环境、测试与轮腿平台演示</b></summary>

使用 Python 3.12、uv 与 Godot 4.7.2。拉取其余大型资源后安装依赖。以下 Godot 和训练示例使用轮腿平台，Gorilla 的展示模型没有绑定这些控制器。

~~~sh
git lfs pull
git lfs fsck
uv sync --locked --extra test --extra cad --extra assets --extra hardware
uv run pytest -q
uv run sai-agent godot --robot Sai_Agent_002
uv run sai-agent godot --robot Sai_Agent_002 --task cargo
uv run sai-agent godot --robot Sai_Agent_002 --stairs .04
uv run sai-agent godot --robot Sai_Agent_001
~~~

`W` / `S` 前进后退，`A` / `D` 转向，按住 `Shift` 下蹲，`R` 重启。默认机型仍为 `Sai_Agent_001`。002 以接触摩擦载货，物品可能滑落。

~~~sh
uv run python scripts/evaluation/evaluate_flat.py --robot Sai_Agent_002 --policy shared/policies/flat-v1.onnx --full-robot --out artifacts/002-flat --require-pass
uv run --extra train python scripts/training/train.py --robot Sai_Agent_002 --worlds 256 --seconds 300 --name my-002-trial
~~~

</details>

<a id="project-organization"></a>

<details>
<summary><b>项目结构、来源与许可</b></summary>

| 目录 | 内容 |
| --- | --- |
| [robots](robots/) · [catalog.json](robots/catalog.json) | 按机器人保存设计、CAD、模型和验证记录 |
| [src/sai_agent](src/sai_agent/) · [shared](shared/) | 控制、资源定位、共用配置与策略 |
| [scripts](scripts/) · [tests](tests/) | 建模、渲染、评估与测试 |
| [integrations](integrations/) · [experiments](experiments/) | 引擎接入和实验记录 |

项目沿用仓库名 `Sai_Rotbots`、包名 `sai-agent-001` 和导入名 `sai_agent`。Goose 的互动设计受到 [MicroDuck](https://github.com/pollen-robotics/microduck) 启发。图像来自项目模型渲染，机型尺寸与质量来自各自的数字版本。装配、承载、行走与热性能仍需实机验证。

[工程规范](sai_robots_engineering_rules.md) · [目录迁移](docs/guides/directory_migration.md) · [引擎接入](docs/guides/integrations.md) · [Git LFS](docs/guides/large_asset_checkout.md) · [封面来源](docs/releases/20261212/gorilla_v10_1_review.json) · [Apache 2.0](LICENSE) · [第三方材料](THIRD_PARTY_NOTICES.md)

</details>

<a id="archive"></a>

## 历史设计

<a id="goose-v02"></a><a id="gorilla-v01"></a><a id="goose-v01"></a><a id="sai-agent-001-002"></a>
<p align="center">
  <a href="robots/gorilla_v0_2/README.md#v10-frame"><img width="16%" src="docs/releases/20261212/gorilla_frame_archive.jpg" alt="Gorilla V10 Frame"></a>
  <a href="robots/goose_v0_2/README.md#assembly-finish-005"><img width="16%" src="docs/releases/20261212/goose_005.jpg" alt="Goose V0.2 005 剖视"></a>
  <a href="robots/gorilla_v0_1/README.md"><img width="16%" src="docs/releases/20261212/gorilla_01.jpg" alt="Gorilla V0.1 AA3"></a>
  <a href="robots/Goose_V0.1/README.md"><img width="16%" src="docs/releases/20261212/goose_01.jpg" alt="Goose V0.1 手动翼门"></a>
  <a href="robots/Sai_Agent_002/README.md"><img width="16%" src="docs/releases/20261212/cargo_002.jpg" alt="Sai_Agent_002 平底载货平台"></a>
  <a href="robots/Sai_Agent_001/README.md"><img width="16%" src="docs/releases/20261212/cargo_001.jpg" alt="Sai_Agent_001 夹持载货平台"></a>
</p>

[Gorilla V10 Frame](robots/gorilla_v0_2/README.md#v10-frame) · [Gorilla V10.1 C 版](robots/gorilla_v0_2/README.md#v10-1-c) · [Goose 005](robots/goose_v0_2/README.md#assembly-finish-005) · [Gorilla V0.1](robots/gorilla_v0_1/README.md) · [Goose V0.1](robots/Goose_V0.1/README.md) · [002](robots/Sai_Agent_002/README.md) · [001](robots/Sai_Agent_001/README.md)

<details>
<summary>历史图纸、仿真与原始记录</summary>

- **Goose V0.2** · [交互剖面](robots/goose_v0_2/design/goose_v02_interactive_poster.html) · [工程结论](robots/goose_v0_2/design/hardware_closeout_20261125.md) · [43 碰撞体](robots/goose_v0_2/models/full/goose_v02_005_exterior_roles_v1/) · [STEP](robots/goose_v0_2/cad/exports/closeout_20261125/) · [PCB](robots/goose_v0_2/hardware/closeout_20261125/environment_board_eda_fab_release_003/) · [验证记录](robots/goose_v0_2/evidence/closeout_20261125/)
- **Gorilla V0.1** · [AA3 四视图](robots/gorilla_v0_1/images/appearance_c_four_view.png) · [C15 分段足研究](robots/gorilla_v0_1/design/appearance_c15_stage.md)
- **Goose V0.1** · [手动翼门](robots/Goose_V0.1/design/manual_wing_service_checkpoint.md) · [11 碰撞体示意图](robots/Goose_V0.1/images/task_proxy_11_v1_colliders.png) · [任务代理](robots/Goose_V0.1/design/task_proxy_11_v1.md) · [Bevy 接入](integrations/bevy/goose_task_proxy/README.md)
- **轮腿平台** · [002 平底货舱](robots/Sai_Agent_002/images/cargo-top.png) · [002 设计记录](robots/Sai_Agent_002/design/agent_002_plan.md) · [001 对夹皮带与仿真](robots/Sai_Agent_001/design/simulation_guide.md)

</details>
