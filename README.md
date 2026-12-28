# IRI S2S 气温工作台 v1.0.0

Windows 单机便携桌面工具：从 IRI 下载 ECMWF CY49 S2S 2 m 气温（`2t`），按固定的 2021–2024 年基线做偏差、幅度订正，输出 101 成员 Excel 明细表、两张 300 dpi PNG 图和时间序列 CSV。界面中的所有步骤都在一个窗口内完成，下载范围和绘图时效可选。

> **公开仓库说明**：本仓库只公开源码、构建说明、地图底图和图标。2021–2024 年观测聚合数据、区域权重、观测月气候态及包含这些内容的订正 bundle（`assets\calibration\` 下的数据文件）**不包含在本仓库中**，也不会通过公开 Release 分发。公开仓库的 Release 只提供不含私有数据的源码备份（见下）。公开源码需要配合另行授权的私有校准资产才能运行订正/出图；详见 [`assets/calibration/README.md`](assets/calibration/README.md)。

- 项目根目录：本 README 所在目录。
- 本地构建目录：`dist\IRI_S2S_Workbench\`（由打包命令生成，不提交）。
- 完整便携版 zip：本地构建或由项目作者私下提供给授权用户（不提交到本仓库）。
- 公开源码备份 Release：[`v1.0.0-source`](https://github.com/YangJ1120/IRI_ECMWF_S2S_workbench/releases/tag/v1.0.0-source)，附件 `IRI_ECMWF_S2S_workbench_v1.0.0_source_only.zip` 只含受版本控制的公开源码、测试、文档和底图，**不是完整便携版**。

## 1. 直接使用（需取得完整的便携版）

完整便携版包含私有校准资产，由项目作者私下交付；本公开仓库不含该压缩包。如果你拿到的是源码备份 Release（`source_only.zip`），请按 §1.1 配置私有校准资产后从源码运行，或向项目作者取得完整便携版。拿到完整便携包后：

1. 把整个 `IRI_S2S_Workbench` 文件夹复制到目标电脑任意目录（可含中文、空格）；不要只复制 `.exe`，同目录的 `_internal` 必须一起保留。
2. 双击 `IRI_S2S_Workbench.exe`。无需安装 Python、无需联网安装依赖；目标电脑需为 64 位 Windows。
3. 首次使用时填写 IRI 邮箱和密码，点「保存账号」或「验证登录」。账号用当前 Windows 用户的 DPAPI 加密保存在 `%LOCALAPPDATA%\IRI_S2S_Workbench\credentials.bin`，**不随之迁移**；换电脑或换 Windows 账号后需要重新填写。
4. 在「预报与绘图选项」里选择起报日、下载范围、成员模式和绘图时效，然后点「一键运行（下载 → 订正 → 出图）」。只做某一步时用下面的「仅下载」「仅预处理」「仅出图」。
5. 右侧日志区显示进度；完成后「打开输出目录」直接打开本次结果，「查看两张图」给出图件路径。

退出程序后，设置保存在 `%LOCALAPPDATA%\IRI_S2S_Workbench\settings.json`（不随文件夹迁移；新电脑使用默认设置）。

### 界面选项

| 选项 | 可选值 | 说明 |
|---|---|---|
| 起报日期 | 自动最新可用 / 手动日期 | 自动：从今天（UTC）向前最多探测 45 天；手动：不晚于所选日期且不晚于今天（UTC）的最近可用日。探测期间会逐步查 IRI。正式触发下载后才会把该次运行写入输出目录。 |
| 下载范围 | 中国区域 / 全球 | 中国区域：IRI 原始网格经度 70–140°E、纬度 15–55°N（实际格点中心 70.5–139.5°E、15–55.5°N，1.5°）；全球：整幅 121×240 网格。**只影响下载的原始 NC**；订正阶段始终先在固定中国区域（35 个区域、70×28 格点）上聚合。 |
| 成员模式 | 全部 101 个成员 / 仅控制预报 | 101 = 控制预报 `control` + 100 个扰动成员 `perturbed`（M=1…100）。仅控制只下载控制文件，Excel 只有 `member_0` 一张表；画图只画控制线。 |
| 绘图时效 | 前两周（第 1–14 天）/ 前四周（第 1–28 天）/ 自定义（1–46） | 默认第 1–14 个预报日，共 14 个逐日值（起报日为第 1 天）。第 k 个预报日 = 起报日 + (k−1) 天（对应 IRI lead = k−0.5 天）。 |
| 输出目录 | 默认 `<应用目录>\outputs`，可「浏览」选择 | 每次运行保存为 `YYYYMMDD_101\` 或 `YYYYMMDD_control\`；已有且有效的文件自动复用。 |

### 1.1 已有私有校准资产：把公开源码跑起来

如果你只下载了本公开仓库，但已经从项目作者处单独拿到私有校准资产，可以按下列步骤把两者结合。这里说的“私有校准资产”是指 §3.0 列出的 **7 个校准文件**（含两个 `.npz` bundle）；仅有 2021–2024 年原始观测表或参考 Excel 还不够。

本仓库地址为 `https://github.com/YangJ1120/IRI_ECMWF_S2S_workbench.git`，克隆后的本地目录名以实际命令为准（下文的命令以 `IRI_S2S_Workbench` 作为示例目录名）。

1. 下载源码并进入仓库根目录（即包含 `README.md`、`requirements.txt` 和 `s2s_app` 文件夹的目录）：

   ```powershell
   git clone https://github.com/YangJ1120/IRI_ECMWF_S2S_workbench.git IRI_S2S_Workbench
   cd IRI_S2S_Workbench
   ```

   也可以下载 [源码备份 Release](https://github.com/YangJ1120/IRI_ECMWF_S2S_workbench/releases/tag/v1.0.0-source) 的 `IRI_ECMWF_S2S_workbench_v1.0.0_source_only.zip`（只含公开源码，不含私有校准资产），或在 GitHub 页面点 **Code → Download ZIP**，解压后进入该目录。

2. 把私有交付中的 7 个文件按原文件名复制到 `assets\calibration\`，即：

   ```text
   assets\calibration\aggregation_weight_matrix.csv
   assets\calibration\region_mapping.csv
   assets\calibration\region_weights.npy
   assets\calibration\obs_daily_4pt_2021-2024.csv
   assets\calibration\obs_monthly_climatology_C.csv
   assets\calibration\control_bundle.npz
   assets\calibration\perturbed_member_bundle.npz
   ```

   该目录的 `README.md` 是公开说明，**不要覆盖**；文件名、大小写和目录层级都要与上表一致。以上 7 个数据文件已被 `.gitignore` 忽略，不要在仓库里用 `git add -f` 强制添加它们，也不要上传到公开仓库。复制完成后可执行 `git status --short`，应当看不到这些校准文件（工作区为干净状态）。

3. 在仓库根目录创建 Python 3.12 虚拟环境并安装依赖：

   ```powershell
   py -3.12 -m venv .venv
   .venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

4. 先把私有资产放到位的自检跑一遍：

   ```powershell
   .venv\Scripts\python.exe -m unittest discover -s tests -v
   ```

   正确放入 7 个文件时应当 **10 项测试全部通过**。如果结果里有 2 项 `skipped`，说明 `assets\calibration\` 中的私有校准文件不完整或放错位置。

5. 启动图形界面：

   ```powershell
   .venv\Scripts\python.exe main.py
   ```

   后面的用法与 §1–§2 相同：填写 IRI 账号（或只做本地步骤），选起报日、下载范围、成员模式和绘图时效，再点「一键运行」。默认输出在本仓库的 `outputs\` 下，也可在界面里换目录。命令行用法见 §5。

6. 只有在需要生成 `.exe` 时才需要按 §6 重新打包。打包会把当时的 `assets\`（包括私有校准资产）一起放进 `dist\IRI_S2S_Workbench\`；这个打包目录和 zip **只能私下给授权用户**，不要提交或上传到公开仓库。

如果你拿到的是完整的私有便携版 zip，则不需要执行上述 1–6 步，直接按 §1 解压运行即可。

## 2. 输出内容

以 2026-12-23 全部成员为例：

```
outputs\
  20261223_101\
    run_manifest.json        run 子命令生成的整次运行清单
    raw\
      ecmwf_s2s_cy49_2t_china_control_20261223.nc
      ecmwf_s2s_cy49_2t_china_perturbed_20261223.nc
    preprocess\
      aggregation_weight_matrix.csv
      calibrated_101_members.npz
      20261223_ECMWF_S2S_2t_101成员订正.xlsx
      preprocess_summary.json
    figures\
      图1_前两周平均气温_空间分布.png
      图2_时间序列_前两周_观测气候态与101成员预报.png
      图2_时间序列_前两周_数据.csv
      plot_manifest.json
```

- 仅控制模式目录后缀为 `_control`；输出文件为 `calibrated_control_member.npz`、`20261223_ECMWF_S2S_2t_仅控制订正.xlsx`、`图1_…`、`图2_时间序列_前两周_观测气候态与控制预报.png` 等。
- 全球范围只是把原始 NC 换成整幅网格；订正/Excel 仍是中国区域的 43 列，文件名和结构相同。
- 绘图时效不是「前两周」时，文件名中的 `前两周` 会替换为 `第1-28天`、`第15-28天` 等；标题对应改变。
- `plot_manifest.json` 记录了本次绘图所用的 `npz`、成员数、成员模式、窗口、输出文件和源数据 SHA-256。
- 画图模块只输出两张 300 dpi PNG（`图1_…空间分布.png`、`图2_…时间序列.png`）和本次时间序列的 CSV（`图2_时间序列_{时效}_数据.csv`）；不再生成 PDF 或图 1 的数值 CSV。
- 每次出图会替换 `figures\` 中上一次生成的 `图1_*` / `图2_*` 文件，保证目录中只有本次时效的 PNG 与 CSV；`plot_manifest.json` 同步更新。
- 图中灰带是所选成员集合逐日的**最小–最大值**，不是百分位带；红/控制线是订正后逐日值；蓝线是 2021–2024 年逐日日历日气候态。图 1 的填色和数字用 `member_0`（控制预报）的窗口平均。

## 3. 固定的数据口径与订正方法

程序不会调用外部可执行文件，不使用网络插件或宏，全部运算在本地 Python 运行时内完成。公开的底图与图标在 `assets\geography\`、`assets\app_icon.ico`。

### 3.0 私有校准资产（不在本仓库）

以下数据文件被 `.gitignore` 排除，不随公开仓库分发；需要由授权交付单独放入 `assets\calibration\`（文件清单和用途见 [`assets/calibration/README.md`](assets/calibration/README.md)）：`aggregation_weight_matrix.csv`、`region_mapping.csv`、`region_weights.npy`、`obs_daily_4pt_2021-2024.csv`、`obs_monthly_climatology_C.csv`、`control_bundle.npz`、`perturbed_member_bundle.npz`。两个 bundle 含观测月气候态，因此整个目录的数据文件都按私有资产管理。没有这些文件时，下载和界面仍可启动，但订正/出图不可用，相关测试会自动跳过。

### 3.1 原始数据与预处理

- 数据源：IRI Data Library 的 ECMWF S2S `CY49` 预报，2 m 气温 `2t`（单位 K；输出换算为 °C）。只读取 `.forecast`。
- 预测有效日：`时间 = 起报日 00:00 UTC + (la − 0.5) 天`，la 为 0.5…45.5、步长 1，逐日平均气温（ECMWF 00/06/12/18 UTC 4 时次平均）。
- 观测日值：每日 00/06/12/18 UTC 四个时次必须全部有效；任一缺失则该日 NaN，不做部分平均。阈值为 `>50 °C` 的读数和四个全体共有的 0 值哨兵按缺测处理。中国区域逐日观测为 35 个列。
- 35 个区域权重：取 `权重表.xlsx` 中「用电量」行的省/分区权重（33 个带权重的地理单元，归一化到和 1），六区分别用一个工作表定义其成员；`全国` 按用户确认的 35 个省级/分区列等权平均；`经营区` 只包括权重表所列 33 个单元（广东、广西、贵州、云南、海南为 0）。权重在 `assets\calibration\aggregation_weight_matrix.csv`，与原始交付的 `S2S_20261223_101成员表\aggregation_weight_matrix.csv` 相同。
- 世界范围下载的 NC 在预处理时先在固定中国区域权重上聚合（`assets\calibration\region_weights.npy`，形状 35×1316）；因此绘图和订正仍只针对中国区域。

### 3.2 偏差 + 幅度订正

采用已交付的 2021–2024 年固定基线：

- 控制预报 `member_0`：用控制成员自身的 `control_bundle.npz`。
- 100 个扰动成员 `member_1…member_100`：每一位用 `perturbed_member_bundle.npz` 中「单个扰动成员」对应的季–时效–区域订正系数，逐成员独立订正；不套用原 10 成员/101 成员集合平均的系数。`member_1` 对应 `perturbed_M1`，依次至 `member_100` ↔ `perturbed_M100`。
- 对每个区域、预报时效、有效日所在季节（DJF/MAM/JJA/SON），系数为历史回算期拟合的：`b = mean(Fa − Oa)`，`a = std(Oa) / std(Fa)`，订正值 `= μ_obs + a·(Fa − b)`。其中 `Fa/Oa` 为月气候态去季节后的距平，`μ_obs` 为对应日历月的观测气候态。系数和观测/预报月气候态全部内置在 `assets\calibration\*.npz`，程序**不重新拟合、不修改基线**。
- 原始 CSV/NPZ 的月气候态和两套系数来自另行保存的订正系数交付及其验证说明（不随本仓库公开）。幅度订正改善异常标准差的匹配，但在留一年验证中会使 RMSE 相对 `bias-only` 变差；若要用于夏季/概率分布评估请注意这一点。

### 3.3 Excel 表结构（与原 `参考.xlsx` 一致）

- 工作表：101 模式 `member_0`…`member_100`（`member_0`=控制，其余=扰动）；仅控制 `member_0`。
- 每表 47 行×44 列：第 1 行表头（`Time, 经营区, 华北, 华东, 华中, 东北, 西北, 西南, 全国, 北京…内蒙古-蒙西`，共 44 列），第 2–47 行 46 个预报日（`2026-12-23`…`2027-02-06` 当次对应）。
- 日期为 Excel 日期序列（显示 `YYYY-MM-DD`），数值为 °C 保留 4 位小数（通用格式）；首行冻结；空值写入为空白（不写公式）。工作表顺序和成员顺序固定。
- `Time` 与原参考表相同：数据有效日按日递增；`member_0` 的行是控制，不是 101 成员平均。

## 4. 数据来源、网络与安全

- 首次运行需要网络能访问 `https://iridl.ldeo.columbia.edu/`。应用使用 IRI 的登录表单（与浏览器登录同一站点；输入的是 IRI 账号，不是本机账号）。
- 下载的原始文件保存在 `raw\`；下载中若中断会留下 `.part` 并在下次自动忽略/清理，**不支持断点续传**；已存在且通过校验的文件直接复用。
- 凭据用 ctypes 调用 Windows DPAPI（`CryptProtectData`，CurrentUser）加密，绑定到当前 Windows 用户与机器；只存在于 `%LOCALAPPDATA%\IRI_S2S_Workbench\credentials.bin`，不会写进应用目录、输出目录、日志或图中。界面日志不会打印密码。点「清除记录」删除凭据文件。
- 开发/排障时可用 CLI 的 `--credentials-file` 指向两行纯文本文件（第一行邮箱、第二行密码）；这一选项仅供本机脚本使用，不要把该文件放进便携版目录。
- 输出目录可自由选择；请自行保管生成的数据和图片，它们不包含账号密码。

## 5. 从源码运行与命令行

环境：Windows 10/11 x64、Python 3.12（构建时使用 3.12.x）。使用前需按 [`assets/calibration/README.md`](assets/calibration/README.md) 将私有校准资产放到 `assets\calibration\`（仅运行纯界面或下载阶段可不需要）。

在仓库根目录（本 README 所在目录）执行：

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

# 图形界面（开发）
.venv\Scripts\python.exe main.py

# 命令行：全局选项必须放在子命令之前
.venv\Scripts\python.exe -m s2s_app --cli --help
.venv\Scripts\python.exe -m s2s_app --cli --output outputs --domain china --members all run --date 2026-12-23 --lead-start 1 --lead-end 14
.venv\Scripts\python.exe -m s2s_app --cli --output outputs --domain world --members control download --date 2026-12-23
.venv\Scripts\python.exe -m s2s_app --cli --output outputs --domain china --members all preprocess --date 2026-12-23
.venv\Scripts\python.exe -m s2s_app --cli --output outputs --domain world --members all plot --date 2026-12-23 --lead-start 1 --lead-end 14
```

子命令：`run`（下载→订正→出图）、`download`（只下载，已有效复用）、`preprocess`（不联网，要求 `raw\` 已有 NC）、`plot`（不联网，要求已有订正 NPZ）。`--date` 省略时自动探测当前最新可用起报日；手动给定日期时仍会先探测该日或之前最近的可用日。

CLI 省略 `--credentials-file` 时同样使用图形界面保存的凭据（仅限当前 Windows 用户）；若同时给出 `--credentials-file`，则优先读取该两行文件。凭据只用于登录/日期探测，仅做本地 `preprocess`/`plot` 时不会联网读取。不要把凭据文件提交到公共仓库或放进便携版目录。

## 6. 构建便携版

使用项目虚拟环境中的 PyInstaller：

```powershell
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onedir --windowed `
  --name IRI_S2S_Workbench --icon assets\app_icon.ico `
  --add-data "assets;assets" --collect-submodules s2s_app --collect-all pyogrio `
  --distpath dist --workpath build main.py
```

生成 `dist\IRI_S2S_Workbench\IRI_S2S_Workbench.exe` 与 `_internal\`（含 Python 运行时、Qt、地图和校准资产）。`--collect-all pyogrio` 必需：它会带入 GDAL 的 `_geometry` 扩展、`gdal_data` 与 `proj_data`；`s2s_app\entry.py` 在冻结环境启动时把 `pyogrio.libs`/`pyproj.libs`/`Shapely.libs` 加入 PATH 与 DLL 搜索路径。

把 `README.md` 复制到 `dist\IRI_S2S_Workbench\`，整个目录即可复制到其他 64 位 Windows 电脑。默认窗口启动不需要控制台；`--cli` 参数在 windowed exe 中会尝试附加/分配控制台，方便打包后做命令回归。

不要只移动 exe：Qt 插件、地图 GeoJSON、校准 NPZ、`_internal` 都是运行必需的。

## 7. 测试与验收

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

当前测试（`tests\test_smoke.py`，10 项）：地理与公共资产、表头/列定义，校准资产与权重形状（2 项需要私有资产，缺失时明确跳过），DPAPI 加密往返、设置读写/非法值回退、CLI 参数解析、IRI 预报 URL（中国/全球、控制/扰动）、本地最新起报日推导、窗口名称，以及 PNG-only 绘图输出契约（固定 300 dpi、各绘图入口不再接受 `dpi` 参数、旧 PDF/图 1 数值 CSV 会被清理）。有私有资产时 10 项全部通过；没有私有资产时 8 项通过、2 项跳过。

本机已完成的开发验证（2026-12-27 至 2026-12-28）：

- 预处理结果与已交付的 101 成员 xlsx：101 张表、208,868 个单元格；表头/数值/格式/冻结行一致；NPZ 数值与原始交付最大差 4.54e-10 °C。
- 控制模式预处理 + 绘图：1 张 sheet（`member_0`）、46 行、44 列，`plot_manifest.n_members=1`；时间序列只有控制线与观测气候态。
- 真实 IRI 登录、自动起报日探测（2026-12-27 查到 2026-12-23）与全球控制预报下载（46×121×240）通过；GUI 保存账号、自动填充、全流程运行（从缓存/网络→预处理→出图）在 2026-12-27 的临时输出目录通过。
- 2026-12-28 输出契约复验：用真实 101 成员订正 NPZ 出图，只生成两张 PNG（4920×2265、4440×3540；DPI 元数据约 299.9994）、`图2_时间序列_前两周_数据.csv`（98 行 × 9 列，7 个区域 × 14 天，数值全部有限）与 `plot_manifest.json`；不生成 PDF 或图 1 数值 CSV；测试目录里预置的旧 PDF/图 1 数值 CSV 在同一次出图中被清理，其他文件不受影响。
- PyInstaller 6.22.3 onedir 重打包并复验（`dist\IRI_S2S_Workbench`，exe 23,389,923 B）。打包版 `--cli --help` 退出码 0；打包版 `--cli plot` 从 101 成员 NPZ 出图退出码 0（耗时 15.4 s，目录内共 4 个文件：2 张 300 dpi PNG + 时间序列 CSV + `plot_manifest.json`）；打包版 GUI 正常启动到主窗口（标题 `IRI S2S 工作台 v1.0.0`）。2026-12-27 已实测的真实登录、自动探测、下载、预处理与完整 GUI 流程保持不变；控制模式预处理/绘图另经源码 CLI 复验通过（1 张 sheet、仅控制线）。界面底部下载量提示已更正为「中国区域 101 成员原始下载约 24.5 MB/起报日」（旧版误写为 1.9 GB，那是历史 2021–2024 回算数据集的量级）。
- `IRI_S2S_Workbench.exe` SHA-256：`1E7DE39B17964A81EE869EBDF072F501FC903BC34BF8082CDDC75658819F2846`。

## 8. 目录结构

```
IRI_S2S_Workbench\
  main.py                  PyInstaller/直接运行入口
  requirements.txt
  README.md
  s2s_app\
    config.py              参考列、区域映射、固定网格常量
    paths.py               项目/状态/资源/输出路径
    settings.py            settings.json 读写
    credentials.py         Windows DPAPI 凭据
    iri_client.py          IRI 登录、探测日期、下载 NC
    preprocessing.py       读 NC → 逐成员订正 → 聚合 → NPZ/XLSX
    plotting.py            空间分布图 + 时间序列图
    pipeline.py            下载/订正/绘图编排与阶段回调
    cli.py                 命令行子命令
    gui.py                 PySide6 单窗口界面
    entry.py               GUI/CLI 统一入口
    __main__.py
  assets\
    app_icon.ico
    calibration\           固定 2021–2024 基线（NPZ/CSV）
    geography\             中国省界 GeoJSON + Natural Earth 陆地
  tests\test_smoke.py
  dist\IRI_S2S_Workbench\  PyInstaller onedir 便携版
```

## 9. 已知边界与限制

- 仅支持 ECMWF CY49 的 2 m 气温 `2t`；没有风速、降水等其他变量，也没有再预报（reforecast）。
- 订正基线固定为 2021–2024 年，不可在界面替换；若要重新拟合，需要新版本资产和新的系数生成流程。
- IRI 的发布时间和网络状况不受本程序控制；探测最多回溯 45 天。若 IRI 改版、需要验证码或额外认证，登录会失败并给出日志，程序不会绕过认证。
- 大范围（全球）和全部 101 成员下载量远大于中国区域；中国区域 101 模式约 24.5 MB/起报日，先确认磁盘空间。应用固定输出 300 dpi PNG 与时间序列 CSV；自定义窗口越短，图 2 的时间点越少。
- 图中「前两周」是 14 个预报日（第 1–14 天），不是 14×24 h 的逐时序列；原始数据为逐日平均，无法还原日变化。
- 完整的使用说明、方法、区域和 Excel 列定义见本文件及原始订正系数交付的说明（不随本仓库公开）；后者中旧的 10 成员/101 平均系数不用于本应用的单成员订正。

## 10. 许可证

本项目源码采用 MIT License，见 [`LICENSE`](LICENSE)。私有校准资产、2021–2024 年观测聚合数据、区域权重及完整便携版不包含在许可证授权范围内，也不随本公开仓库分发。
