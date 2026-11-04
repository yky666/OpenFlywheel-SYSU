# 归档包登记表

更新时间：2026-11-04

压缩包不进 Git 树：交付包、工具包、数据样例传到本仓库的 GitHub Release（仓库私有，Release 和仓库同权限），在这里登记；仓库要用的内容解压后入库。`scripts/check.sh`（CI 也跑）拒绝新增的压缩包和 10 MB 以上的非 LFS 文件。

下载并校验（仓库根目录）：

```bash
gh release download <tag> -R Zheng-Chong/BanzhiFlywheel -D .cache/archives
echo "<SHA256>  .cache/archives/<文件名>" | shasum -a 256 -c
```

| Release tag | 文件 | 字节 | SHA256 | 来源 | 仓库里的对应 |
| :-- | :-- | --: | :-- | :-- | :-- |
| [`g1d-aurora-fusion-v3-20261024`](https://github.com/Zheng-Chong/BanzhiFlywheel/releases/tag/g1d-aurora-fusion-v3-20261024) | `g1d_aurora_fusion_v3_20261024.zip` | 907,275,550 | `4193982fd25d8ed307213938f6b8b8de09c4bc4b418fb09efc43f3813c1dd339` | Aurora Lite / 四路 G1-WS v3 完整交付（原始视频、轨迹、HDF5/LeRobot 样例、原覆盖文件）；10-25 起 LFS 存在本体 `delivery/` 下（`f5a86f7`），10-31 移到 Release | 已按 `scripts/g1d/xense_gripper/INTEGRATION.md` 归位；来源记录 `real2sim/embodiments/g1d_aurora_lite_ws/delivery/provenance.json` |
| [`g1d-calib-toolkit-20261026`](https://github.com/Zheng-Chong/BanzhiFlywheel/releases/tag/g1d-calib-toolkit-20261026) | `g1d_calib_toolkit_20261026.zip` | 943,150 | `37042a3cc35bccda3128b379f4081ae1fcdff27b082e68e0f12680c9a401e069` | 同事（heming1218-hub）的相机 + 动作标定工具包 V2，网页上传到仓库根目录（`b181b49`） | 原样解压到 `scripts/g1d/calib_toolkit/`，按包内 `SHA256SUMS.txt` 校验 324 个文件一致；未接入本仓库流程 |
| [`g1d-calib-toolkit-20261019`](https://github.com/Zheng-Chong/BanzhiFlywheel/releases/tag/g1d-calib-toolkit-20261019) | `g1d_calib_toolkit_20261019.zip` | 650,769 | `e5ddb57ad0e07519d335e8cec4da617bc1a8e97059a6f42cb8b9103b33da0457` | 同上，初版（`b282688`），已被 V2 取代 | 不解压；`real2sim/embodiments/*` 的标定记录引用它 |
| [`g1d-calibrated-colored-20261026`](https://github.com/Zheng-Chong/BanzhiFlywheel/releases/tag/g1d-calibrated-colored-20261026) | `g1d_calibrated_colored_20261026.zip` | 7,892,235 | `8bfedc295f6d23912372ca556c1bd9780147b20409064511f9bf1c21a1b40117` | 同事（heming1218-hub）九华山 G1-D 的相机 + 关节 + 染色标定版 URDF（标定参数 `sq382j`），网页上传（`6d04384`） | 原样解压到 `real2sim/robot/g1d_calibrated_colored/`，95 个文件校验一致；31 个网格和 `g1d_v4` 字节相同，LFS 按内容去重不另占空间；未接入 `build_asset.py` |
| [`scene3-pour-pack-checklist-assets`](https://github.com/Zheng-Chong/BanzhiFlywheel/releases/tag/scene3-pour-pack-checklist-assets) | `scene3_pour_pack_checklist_assets.zip` | 7,145,045 | `03bf76469b6f758caf595a363756fd38517b07b2eba65dbb452c57c026059bd2` | `scene3_pour_pack` 50 回合 checklist 的 122 个桌面 / 杯子 USD 变体和各自的 `provenance.json`，10-16 随场景包入库（`2642490`），10-31 移出（原 32 MB LFS） | 在 `real2sim/` 下解压还原到原位置（已在 `.gitignore`）；`assets/checklist_asset_manifest.json` 仍在库里。生成脚本要读的回合配置不在仓库，不能重新生成；仓库里没有代码用到这些变体 |

- 两个同事的包是在 Windows 上打的：工具包里的中文文件名是 GBK 编码，URDF 包的路径分隔符是反斜杠，`SHA256SUMS.txt` 带 BOM 和 CRLF。直接 `unzip` 或 `python -m zipfile -e` 会得到乱码或带 `\` 的文件名，解压时要按 GBK 解码文件名、把 `\` 换成 `/`。解压出的目录在 `.gitattributes` 里设了 `-text`，保持原字节。
- 移出 Git 树不会改写历史：三个根目录 zip 仍在上表的提交里（`git show <提交>:<文件名>`），Aurora 包的 LFS 对象也仍在 GitHub 的 LFS 存储里，只是新 clone 不再下载。

## 四套灵巧手完整交付（2026-11-04 已发布）

[下载完整包](https://github.com/Zheng-Chong/BanzhiFlywheel/releases/tag/g1d-four-hands-validation-20261103) · [PR #168](https://github.com/Zheng-Chong/BanzhiFlywheel/pull/168)。发布账号为 `Joker-of-Gotham`，提交邮箱 `1211095767@qq.com`。35 个附件的长度和 GitHub SHA256 均与本地清单一致。

完整 ZIP 为 `G1D_FourHands_Validation_20261103.zip`，4,802,377,091 字节，SHA256 `9b6f211f910960b06098b682c73cefb17cc079c25cc27773be3af383874b6483`。下载25 个 `.chunk001`–`.chunk025` 分卷、`release_manifest.json` 和 `reassemble.py` 到同一目录，再运行 `python reassemble.py`；脚本逐卷验证并验证重组总摘要。分卷布局见 [release_manifest.json](../scripts/dexhands/evidence/20261103/release_manifest.json)。

包内保留原始基线 `2cf5b6d` 上的四套整机、厂家资源、录像、HDF5、冻结输入和核验。新主线集成代码以 PR 分支为准；不要用历史 `repo_overlay` 覆盖新 checkout。136 轴/240 方向和126接触组合通过，抓起/保持/释放22/24，Wuji2.1双手球体保持失败，精确回置等限制见 [综合核验](../scripts/dexhands/FOUR_HAND_VALIDATION.md)。GitHub CPU CI 通过不等于重新运行原生物理或实物标定。
