"""Read raw IRI NetCDF, apply fixed member-level calibration, aggregate, export Excel."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import shutil
import time
from pathlib import Path
from typing import Callable, Optional

import numpy as np
from scipy.io import netcdf_file

from .config import (
    AGG_LABELS,
    HEADER_ROW,
    LEADS,
    MODEL_X,
    MODEL_Y,
    MONTH_TO_SEASON_INDEX,
    OUTPUT_REGION_COLUMNS,
    REGION_IDS,
)
from .paths import asset_path

CAL_ASSET_DIR = asset_path("calibration")
RAW_FILL_THRESHOLD = 1e19


class PreprocessingError(RuntimeError):
    pass


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_weights() -> np.ndarray:
    w = np.load(CAL_ASSET_DIR / "region_weights.npy")
    if w.shape != (35, 28 * 47):
        raise PreprocessingError(f"区域权重形状异常：{w.shape}")
    if not np.allclose(w.sum(axis=1), 1.0, atol=1e-6):
        raise PreprocessingError("区域权重行和不为 1。")
    return w.astype(np.float64, copy=False)


def _load_aggregation_weights() -> np.ndarray:
    import pandas as pd

    frame = pd.read_csv(CAL_ASSET_DIR / "aggregation_weight_matrix.csv", index_col=0)
    wanted_cols = [cn for cn, _ in OUTPUT_REGION_COLUMNS]
    if list(frame.index) != AGG_LABELS or not set(wanted_cols) <= set(frame.columns):
        raise PreprocessingError("汇总权重表标签与内置标签不一致。")
    Wagg = frame.loc[AGG_LABELS, wanted_cols].to_numpy(dtype=np.float64)
    if Wagg.shape != (8, 35):
        raise PreprocessingError(f"汇总权重形状异常：{Wagg.shape}")
    return Wagg


def _target_grid_indices(lat: np.ndarray, lon: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Locate the fixed China box grid centres in the downloaded native grid."""
    lat = np.asarray(lat, dtype=np.float64).ravel()
    lon = np.asarray(lon, dtype=np.float64).ravel()
    iy = np.array([int(np.argmin(np.abs(lat - v))) for v in MODEL_Y])
    ix = np.array([int(np.argmin(np.abs(lon - v))) for v in MODEL_X])
    if not np.allclose(lat[iy], MODEL_Y, atol=1e-4):
        raise PreprocessingError("原始文件缺少模型所需的全部中国区纬度格点。")
    if not np.allclose(lon[ix], MODEL_X, atol=1e-4):
        raise PreprocessingError("原始文件缺少模型所需的全部中国区经度格点。")
    return iy, ix


def _take_region_subset(arr: np.ndarray, iy: np.ndarray, ix: np.ndarray) -> np.ndarray:
    """Return (..., 28, 47) without building a full-grid temporary."""
    if len(iy) == 28 and len(ix) == 47 and np.array_equal(iy, np.arange(iy[0], iy[0] + 28)) and np.array_equal(ix, np.arange(ix[0], ix[0] + 47)):
        return arr[..., iy[0]:iy[0] + 28, ix[0]:ix[0] + 47]
    return arr[..., iy[:, None], ix]


def read_regional_means(path: Path, kind: str, W: np.ndarray, expected_date: Optional[dt.date] = None) -> dict:
    """Read one raw file, slice China, apply area weights -> regional averages (°C)."""
    path = Path(path)
    if kind not in ("control", "perturbed"):
        raise ValueError(kind)
    if not path.exists():
        raise PreprocessingError(f"原始文件不存在：{path}")
    try:
        f = netcdf_file(str(path), "r", mmap=False)
    except Exception as exc:
        raise PreprocessingError(f"无法打开原始 NetCDF：{path.name}（{exc}）") from exc
    try:
        if "2t" not in f.variables:
            raise PreprocessingError(f"{path.name} 中没有变量 2t。")
        v = f.variables["2t"]
        dims = tuple(v.dimensions)
        expected_dims = ("S", "LA", "Y", "X") if kind == "control" else ("S", "LA", "M", "Y", "X")
        if dims != expected_dims:
            raise PreprocessingError(f"{path.name} 维度 {dims}，预期 {expected_dims}。")
        for name in ("S", "LA", "Y", "X"):
            if name not in f.variables:
                raise PreprocessingError(f"{path.name} 缺少坐标 {name}。")
        la = np.asarray(f.variables["LA"][:], dtype=np.float64).ravel()
        if la.shape != LEADS.shape or not np.allclose(la, LEADS, atol=1e-6):
            raise PreprocessingError(f"{path.name} 的预报时效轴不符合 0.5–45.5 天。")
        s_arr = np.asarray(f.variables["S"][:]).ravel()
        if s_arr.size != 1 or v.shape[0] != 1:
            raise PreprocessingError(f"{path.name} 应只含 1 个起报日期。")
        init_date = dt.date(1960, 1, 1) + dt.timedelta(days=int(round(float(s_arr[0]))))
        if expected_date is not None and init_date != expected_date:
            raise PreprocessingError(f"{path.name} 的 S 轴日期 {init_date} 与请求日期 {expected_date} 不一致。")
        if kind == "perturbed":
            if "M" not in f.variables:
                raise PreprocessingError(f"{path.name} 缺少 M 坐标。")
            m_arr = np.asarray(f.variables["M"][:]).ravel()
            if m_arr.size != v.shape[2] or not np.array_equal(m_arr, np.arange(1, len(m_arr) + 1)):
                raise PreprocessingError(f"{path.name} 的扰动成员坐标 M 不是 1..N。")
        iy, ix = _target_grid_indices(f.variables["Y"][:], f.variables["X"][:])
        arr = v.data
        sub = _take_region_subset(arr, iy, ix)
        expected_sub = (1, 46, 28, 47) if kind == "control" else (1, 46, len(f.variables["M"][:]), 28, 47)
        if tuple(sub.shape) != expected_sub:
            raise PreprocessingError(f"{path.name} 数据形状异常：{tuple(sub.shape)}，预期 {expected_sub}。")
        sub_np = np.asarray(sub[0])  # drop the single S coordinate
        bad = (~np.isfinite(sub_np)) | (sub_np > RAW_FILL_THRESHOLD)
        n_bad = int(bad.sum())
        if n_bad:
            raise PreprocessingError(f"{path.name} 含 {n_bad} 个缺测/填充值，不能用于订正。")
        min_k, max_k = float(sub_np.min()), float(sub_np.max())
        WT = W.T
        if kind == "control":
            raw_c = np.asarray(sub_np, dtype=np.float64).reshape(46, -1) @ WT - 273.15
        else:
            nm = sub_np.shape[1]
            raw_c = np.empty((46, nm, 35), dtype=np.float64)
            for m in range(nm):
                raw_c[:, m, :] = np.asarray(sub_np[:, m], dtype=np.float64).reshape(46, -1) @ WT - 273.15
        if kind == "perturbed" and raw_c.shape != (46, 100, 35):
            raise PreprocessingError(f"{path.name} 扰动成员数不是 100（实际 {raw_c.shape[1]}）。")
        if not np.isfinite(raw_c).all():
            raise PreprocessingError(f"{path.name} 区域平均出现非有限值。")
        return {
            "init_date": init_date,
            "raw_C": raw_c,
            "shape": tuple(int(x) for x in v.shape),
            "n_bad": n_bad,
            "min_K": min_k,
            "max_K": max_k,
            "source": str(path),
        }
    except PreprocessingError:
        raise
    except Exception as exc:
        raise PreprocessingError(f"读取 {path.name} 失败：{exc}") from exc
    finally:
        f.close()


def _load_calibration():
    old = np.load(CAL_ASSET_DIR / "control_bundle.npz", allow_pickle=True)
    mem = np.load(CAL_ASSET_DIR / "perturbed_member_bundle.npz", allow_pickle=True)
    for b in (old, mem):
        if list(b["regions"]) != REGION_IDS:
            raise PreprocessingError("订正资产的区域顺序与内置区域不一致。")
        if not np.allclose(b["leads"], LEADS):
            raise PreprocessingError("订正资产的 lead 轴不一致。")
    old_d = {k: old[k] for k in old.files}
    mem_d = {k: mem[k] for k in mem.files}
    old.close()
    mem.close()
    if not np.allclose(old_d["obs_monthly_clim_C"], mem_d["obs_monthly_clim_C"], atol=1e-5):
        raise PreprocessingError("控制与扰动订正资产的气候态不一致。")
    sources = [str(s) for s in old_d["sources"]]
    if "control" not in sources:
        raise PreprocessingError("控制订正资产缺少 control 系数。")
    return old_d, mem_d, sources.index("control")


def calibrate_and_aggregate(
    ctrl_raw_C: np.ndarray,
    pert_raw_C: Optional[np.ndarray],
    init_date: dt.date,
    member_mode: str,
    Wagg: np.ndarray,
) -> dict:
    """Apply the frozen 2021–2024 calibration and return all 43 output columns."""
    if member_mode not in ("all", "control"):
        raise ValueError(member_mode)
    old, mem, ci = _load_calibration()
    obs_mu = mem["obs_monthly_clim_C"].astype(np.float64)
    valid_dates = [init_date + dt.timedelta(days=int(round(float(l) - 0.5))) for l in LEADS]
    months = np.array([d.month - 1 for d in valid_dates], dtype=np.int64)
    seasons = MONTH_TO_SEASON_INDEX[months]

    # control (existing 10-member-mean-era control coefficients)
    ctrl_fc_mu = old["fc_monthly_clim_C"][ci].astype(np.float64)  # (L,12,R)
    ctrl_b = old["bias_anomaly_C"][ci].astype(np.float64)  # (4,L,R)
    ctrl_a = old["scale_std_deseason"][ci].astype(np.float64)
    ctrl_cal = np.empty((46, 35), dtype=np.float64)
    for j in range(46):
        m, q = int(months[j]), int(seasons[j])
        fa = ctrl_raw_C[j] - ctrl_fc_mu[j, m]
        ctrl_cal[j] = obs_mu[:, m] + ctrl_a[q, j] * (fa - ctrl_b[q, j])

    member_names = ["member_0"]
    member_mapping = ["member_0=control"]
    temps_list = [ctrl_cal]
    if member_mode == "all":
        if pert_raw_C is None:
            raise PreprocessingError("全部成员模式缺少扰动预报文件。")
        nm = pert_raw_C.shape[1]
        if pert_raw_C.shape != (46, 100, 35) or nm != 100:
            raise PreprocessingError(f"扰动成员数组形状异常：{pert_raw_C.shape}")
        mem_fc_mu = mem["fc_monthly_clim_C"].astype(np.float64)  # (L,12,R)
        mem_b = mem["bias_anomaly_C"].astype(np.float64)  # (4,L,R)
        mem_a = mem["scale_std_deseason"].astype(np.float64)
        mem_cal = np.empty((100, 46, 35), dtype=np.float64)
        for j in range(46):
            m, q = int(months[j]), int(seasons[j])
            fa = pert_raw_C[j] - mem_fc_mu[j, m][None, :]
            mem_cal[:, j, :] = obs_mu[:, m][None, :] + mem_a[q, j][None, :] * (fa - mem_b[q, j][None, :])
        for i in range(1, 101):
            member_names.append(f"member_{i}")
            member_mapping.append(f"member_{i}=perturbed_M{i}")
        temps_internal = np.concatenate([ctrl_cal[None, :, :], mem_cal], axis=0)
    else:
        temps_internal = ctrl_cal[None, :, :]
    if not np.isfinite(temps_internal).all():
        raise PreprocessingError("订正结果出现非有限值。")

    # internal REGION_IDS -> reference J..AR order
    out_idx = [REGION_IDS.index(rid) for _, rid in OUTPUT_REGION_COLUMNS]
    vals = temps_internal[..., out_idx]
    agg = vals @ Wagg.T
    all_cols = np.concatenate([agg, vals], axis=-1)
    assert all_cols.shape[0] == len(member_names) and all_cols.shape[1:] == (46, 43)
    assert np.isfinite(all_cols).all()
    return {
        "member_names": member_names,
        "member_mapping": member_mapping,
        "valid_dates": [d.isoformat() for d in valid_dates],
        "columns": HEADER_ROW[1:],
        "temperature_C": all_cols,
        "raw_control_C": ctrl_raw_C,
        "raw_perturbed_C": pert_raw_C if member_mode == "all" else None,
        "month": months + 1,
        "season_index": seasons,
    }


def _round_array(values: np.ndarray) -> np.ndarray:
    return np.round(values, 4)


def _write_excel(out_path: Path, member_names: list[str], valid_dates: list[str], columns: list[str], temperatures: np.ndarray) -> None:
    """Write the reference.xlsx-style deliverable (centred, frozen first row)."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter

    dates = [dt.datetime.strptime(s, "%Y-%m-%d") for s in valid_dates]
    header = ["Time"] + list(columns)
    alignment = Alignment(horizontal="center", vertical="center")
    wb = Workbook()
    for si, name in enumerate(member_names):
        ws = wb.active if si == 0 else wb.create_sheet()
        ws.title = name
        ws.append(header)
        for j in range(46):
            ws.append([dates[j]] + [float(v) for v in _round_array(temperatures[si, j, :])])
        for row in ws.iter_rows(min_row=1, max_row=47, min_col=1, max_col=44):
            for cell in row:
                cell.alignment = alignment
                cell.font = Font(name="Calibri", size=11)
                if cell.row > 1:
                    # Match the reference/previous deliverable: date only on
                    # column A, General on the (already 4-decimal) values.
                    cell.number_format = "YYYY-MM-DD" if cell.column == 1 else "General"
        ws.freeze_panes = "A2"
        ws.column_dimensions["A"].width = 18.33
        for col in range(2, 45):
            ws.column_dimensions[get_column_letter(col)].width = 11.92
    wb.properties.creator = "IRI S2S Workbench"
    wb.properties.title = "ECMWF S2S CY49 2m temperature - calibrated members"
    tmp = out_path.with_name(out_path.stem + "__writing.xlsx")
    wb.save(tmp)
    os.replace(tmp, out_path)


def run_preprocess(
    control_path: Path,
    perturbed_path: Optional[Path],
    out_dir: Path,
    member_mode: str,
    log_cb: Optional[Callable[[str], None]] = None,
) -> dict:
    """Whole preprocessing step for one forecast run. Returns paths and facts."""
    def log(message: str) -> None:
        if log_cb:
            log_cb(message)

    if member_mode not in ("all", "control"):
        raise ValueError(member_mode)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    W = _load_weights()
    Wagg = _load_aggregation_weights()

    log("读取并校验原始控制预报 NetCDF …")
    ctrl = read_regional_means(Path(control_path), "control", W)
    init_date = ctrl["init_date"]
    pert_raw = None
    pert = None
    if member_mode == "all":
        if not perturbed_path:
            raise PreprocessingError("全部 101 成员模式缺少扰动预报 NetCDF 路径。")
        log("读取并校验原始扰动预报 NetCDF（100 个成员，体积较大）…")
        pert = read_regional_means(Path(perturbed_path), "perturbed", W, expected_date=init_date)
        pert_raw = pert["raw_C"]

    log("按固定 2021–2024 基线应用逐成员订正与汇总权重 …")
    calibrated = calibrate_and_aggregate(ctrl["raw_C"], pert_raw, init_date, member_mode, Wagg)
    tag = "101" if member_mode == "all" else "control"
    npz_name = "calibrated_101_members.npz" if member_mode == "all" else "calibrated_control_member.npz"
    xlsx_name = (
        f"{init_date:%Y%m%d}_ECMWF_S2S_2t_101成员订正.xlsx"
        if member_mode == "all"
        else f"{init_date:%Y%m%d}_ECMWF_S2S_2t_仅控制订正.xlsx"
    )
    npz_path = out_dir / npz_name
    xlsx_path = out_dir / xlsx_name

    log("写入订正数组（NPZ）…")
    dates = np.array(calibrated["valid_dates"])
    np.savez_compressed(
        npz_path,
        member_names=np.array(calibrated["member_names"]),
        control_is_member_0=np.array(True),
        member_mode=np.array(member_mode),
        init_date=np.array(init_date.isoformat()),
        lead_days=LEADS,
        valid_dates=dates.astype("U10"),
        columns=np.array(calibrated["columns"]),
        temperature_C=calibrated["temperature_C"],
        member_mapping=np.array(calibrated["member_mapping"]),
    )
    log("写入 Excel 工作表（每位成员一张 sheet；首行冻结）…")
    _write_excel(
        xlsx_path,
        calibrated["member_names"],
        calibrated["valid_dates"],
        calibrated["columns"],
        calibrated["temperature_C"],
    )
    shutil.copyfile(CAL_ASSET_DIR / "aggregation_weight_matrix.csv", out_dir / "aggregation_weight_matrix.csv")

    values = calibrated["temperature_C"]
    summary = {
        "created_local": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "init_date": init_date.isoformat(),
        "valid_first": calibrated["valid_dates"][0],
        "valid_last": calibrated["valid_dates"][-1],
        "member_mode": member_mode,
        "n_members": len(calibrated["member_names"]),
        "n_leads": 46,
        "columns": HEADER_ROW,
        "units": "degC",
        "calibration_baseline": "2021-2024 fixed coefficients (control plus pooled single-member perturbed)",
        "member_mapping": calibrated["member_mapping"],
        "temperature_range_C": [float(values.min()), float(values.max())],
        "aggregation_weights_sums": {label: float(Wagg[i].sum()) for i, label in enumerate(AGG_LABELS)},
        "source_files": {
            "control": {"path": str(Path(control_path)), "shape": ctrl["shape"], "range_K": [ctrl["min_K"], ctrl["max_K"]]},
            "perturbed": None if pert is None else {"path": str(Path(perturbed_path)), "shape": pert["shape"], "range_K": [pert["min_K"], pert["max_K"]]},
        },
        "outputs": {
            "npz": {"name": npz_name, "bytes": npz_path.stat().st_size, "sha256": _sha256_file(npz_path)},
            "xlsx": {"name": xlsx_name, "bytes": xlsx_path.stat().st_size, "sha256": _sha256_file(xlsx_path)},
        },
    }
    summary_path = out_dir / "preprocess_summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"预处理完成：{len(calibrated['member_names'])} 个成员 × 46 个预报日 × 43 个区域列。")
    return {
        "init_date": init_date,
        "member_mode": member_mode,
        "npz_path": npz_path,
        "xlsx_path": xlsx_path,
        "summary_path": summary_path,
        "summary": summary,
    }
