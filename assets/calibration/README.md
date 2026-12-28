# 私有校准资产（不随公开仓库分发）

`IRI_S2S_Workbench` 的下载、日期探测和图形界面可以在没有本目录数据文件的情况下启动；
但 **预处理（订正）和出图** 需要下列固定校准资产。它们由 2021–2024 年观测聚合数据、
区域权重和对应的订正系数构成，**不包含在本公开仓库中，也不得通过公开 Release 分发**。

授权使用者需将私有交付中的以下 7 个文件放到本目录，文件名保持不变：

| 文件 | 用途 |
|---|---|
| `aggregation_weight_matrix.csv` | 35 个区域列 → 经营区/六大区域/全国 的汇总权重 |
| `region_mapping.csv` | 区域内部 ID 与中文列名对应 |
| `region_weights.npy` | 35 个区域 × 1316 个中国格点的权重矩阵（形状 `35×28×47` 展平） |
| `obs_daily_4pt_2021-2024.csv` | 2021–2024 年逐日 4 时次平均观测序列（35 列） |
| `obs_monthly_climatology_C.csv` | 观测月气候态 |
| `control_bundle.npz` | 控制成员的单成员季–时效–区域订正系数 |
| `perturbed_member_bundle.npz` | 扰动成员的单成员订正系数 |

注意：两个 `.npz` bundle 内部也包含 `obs_monthly_clim_C` 等观测派生量，因此必须和
CSV/NPY 一起视为私有资产；不要只排除其中几个文件。

## 没有私有资产时

- `python -m unittest discover -s tests -v`：与私有资产相关的测试会明确跳过，其余测试照常运行。
- 运行预处理或出图：会在日志中报告缺少校准资产，不会生成错误结果。
- 重新打包便携版：PyInstaller 会把当前 `assets/` 带入程序；**包含这些私有资产的 `dist/`
  和便携版 zip 只能私下给授权用户，不要上传到公开仓库或公开 Release。**
