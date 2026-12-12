# 大型模型资产的拉取

Git LFS 保存 Goose V0.1 的四个大型文件和 Gorilla V0.2 V10 Frame 的完整 GLB、Blender 场景及 STEP。指针记录每个文件的 SHA-256 和长度。Gorilla 的[轻量预览](../../robots/gorilla_v0_2/models/full/v10_frame/preview.glb)可以直接下载。

在安装 Git LFS 的机器上拉取交付分支后执行：

```bash
git lfs install --local
git lfs pull
git lfs fsck
```

未拉取 LFS 时，对应文件是三行文本指针，不能直接拿来加载 Blender 或仿真。工程参数、验证证据中的 SHA256 均指展开后的原始资产，不是指针文本的哈希。

首次大型资产快照以远端已有提交 `80bff91f42343ff42733c96fb92abc7af5439972` 为父提交，以避开未发布本地历史中超过 GitHub 单文件限制的旧版本。主干交付随后从这个远端快照向前同步本地工程提交 `498b1e06` 的460件一体头壳训练检查点，并补充主页及自动检查。四个大型资产仍保持原始字节和 LFS 身份。PR 分支向前推进，不强推；本地 `codex/goose-stage-three-four` 原始历史及提交哈希不改写。

历史报告中引用的未发布本地提交仍指原本版本，不能假定 GitHub 快照包含这些历史对象。需重现历史模型时，使用保留的本地工程分支；当前交付的文件、原交接包资料、图片和采购表均在快照中。当前快照不代表第三、第四阶段或制造验收通过。

只查看 Gorilla 时，可以在克隆前设置 `GIT_LFS_SKIP_SMUDGE=1`，进入仓库后按路径下载。

~~~sh
git lfs pull --include="robots/gorilla_v0_2/cad/**"
~~~

完整性和文件大小见 [V10 Frame 复核记录](../../robots/gorilla_v0_2/evidence/v10_frame/verification.json)。
