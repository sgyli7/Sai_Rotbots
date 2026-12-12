# Gorilla V0.2　/　V10 Frame

[![正弓双足整机。左为前侧，右为后侧。](images/v10_frame/gorilla_frame_studio.jpg)](images/v10_frame/gorilla_frame_studio.jpg)

[**打开轻量模型**](models/full/v10_frame/preview.glb)　/　[完整 GLB](cad/exports/v10_frame/gorilla_frame.glb)　/　[Blender](cad/source/v10_frame/gorilla_frame.blend)　/　[STEP](cad/exports/v10_frame/gorilla_frame.step)　/　[验证记录](evidence/v10_frame/verification.json)　/　[返回首页](../../README.md)

Gorilla 是一台面向双手搬运的双足机器人。V10 Frame 记录了正弓腿、连续臂骨和内部设备布局在同一站姿下的装配状态。白色结构包住上臂和前臂的传动空间，双目相机位于机箱上方的琥珀色窗口，下方窄窗留给红外与测距组件。

**这是外观和机械布局基线。** 关节传动、电气保护、负载行走和实机测试仍在后续工程范围内。

| 站姿包络 | 数值 |
|---|---|
| 宽 × 纵深 × 高 | 1,636.5 × 755.8 × 2,145.1 mm |
| CAD 装配 | 1,030 个具名实体，单位 mm，+Y 向前、Z 向上 |
| 完整 GLB | 1,030 个零件网格及 4 个印刷标记，单位 m，Y 向上 |
| 当前模型质量估算 | 415.97 kg。部分采购件采用等效密度，未计齐减速传动、电气保护及线束 |

## 01　整机

| [正面](images/v10_frame/05_front.png) | [侧面](images/v10_frame/06_side.png) | [背面](images/v10_frame/03_rear_straight.png) |
|:---:|:---:|:---:|
| <img src="images/v10_frame/05_front.png" alt="正面" height="300"> | <img src="images/v10_frame/06_side.png" alt="侧面" height="300"> | <img src="images/v10_frame/03_rear_straight.png" alt="背面" height="300"> |

[前侧原图](images/v10_frame/02_full_front.png) · [后侧原图](images/v10_frame/01_rear_full.png) · [背部近景](images/v10_frame/04_back.png)

<a id="inside"></a>

## 02　内部布局

[![隐藏部分外层结构后查看机箱托架和骨盆内的双电池舱](images/v10_frame/07_cabinet.png)](images/v10_frame/07_cabinet.png)

背部两侧风口围绕中央检修区布置。机箱内保留计算、监测、转换和双路总线的安装空间。图中为检查而隐藏了部分零件，实际拆卸顺序仍需验证。

| [大腿驱动托架](images/v10_frame/08_leg_bay.png) | [双电池舱](images/v10_frame/09_pack_pair.png) |
|:---:|:---:|
| <img src="images/v10_frame/08_leg_bay.png" alt="右大腿，膝驱动托架与散热件" height="300"> | <img src="images/v10_frame/09_pack_pair.png" alt="骨盆左右电池抽屉，打开其中一盖" height="240"> |
| 左右腿各一组可抽取托架，膝部每侧两个电机位。 | 每舱 78 个电芯尺寸包络，保留壳体与定位结构。 |

[逐件清单](evidence/v10_frame/parts.csv) 区分已有结构、设计实体、供应商几何、尺寸占位和布线预留。电芯数量只说明空间布局，不能据此推断接线方案或续航。

## 03　文件与复核

| 文件 | 用途 |
|---|---|
| [轻量 GLB](models/full/v10_frame/preview.glb) · 37 MiB | 快速浏览，保留全部零件名。简化误差见[预览记录](models/full/v10_frame/preview.json)。 |
| [完整 GLB](cad/exports/v10_frame/gorilla_frame.glb) · 153 MiB | 检查颜色、标记与装配层级。 |
| [Blender 4.0.2](cad/source/v10_frame/gorilla_frame.blend) · 95 MiB | 场景 01–06 为整机，07–09 为内部检查，10–11 为早期外观对照。 |
| [STEP](cad/exports/v10_frame/gorilla_frame.step) · 208 MiB | 检查实体与装配尺寸。附[核对清单](cad/exports/v10_frame/manifest.json)。 |

从仓库根目录执行以下命令。完整 GLB、Blender 和 STEP 通过 Git LFS 保存。Blender 场景保留网格、材质和相机，尺寸复核请使用 STEP。

~~~sh
git lfs pull --include="robots/gorilla_v0_2/cad/**"
blender -b --disable-autoexec robots/gorilla_v0_2/cad/source/v10_frame/gorilla_frame.blend \
  --python-exit-code 1 --python scripts/models/render_gorilla_frame.py -- --scenes 1 2 7 8 9
uv run --locked --extra cad python scripts/diagnostics/gorilla_v10_occt.py \
  --cad-dir robots/gorilla_v0_2/cad/exports/v10_frame --workers 8 \
  --out artifacts/gorilla_v0_2/frame_recheck/occt.json
~~~

原生干涉检查使用 Linux 的多进程机制，Windows 上可用 WSL。查看[静态检查与拆装边界](design/v10_frame/baseline.md)、[逐件 OCCT 结果](evidence/v10_frame/occt.json)和[供应商几何说明](../../THIRD_PARTY_NOTICES.md)。

<details>
<summary>早期外观对照</summary>

[原始背部](images/v10_frame/10_back.png) · [原始整机](images/v10_frame/11_rear_full.png)。这两个旧场景用于比较分色，不参与本版零件计数。

</details>
