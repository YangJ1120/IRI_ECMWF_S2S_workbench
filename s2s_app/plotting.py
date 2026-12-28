"""Two final figures: spatial map and 7-panel time series for a chosen lead window."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Callable, Optional

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import colormaps, font_manager
from matplotlib.colors import TwoSlopeNorm, to_rgba
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import MaxNLocator
from pyproj import Transformer
from shapely.geometry import box
from shapely.ops import transform as shp_transform, unary_union

from .config import (
    CN_TO_ID,
    GEO_NAME_TO_CN,
    ID_TO_CN,
    MONTHLY_REGIONS,
    REGION_DEFS,
    REGION_SIX,
)
from .paths import asset_path

CAL_ASSET_DIR = asset_path("calibration")
GEOJSON_PATH = asset_path("geography", "china_provinces.geojson")
WORLD_LAND = asset_path("geography", "ne_50m_land.shp")
PNG_DPI = 300

AEA = "+proj=aea +lat_1=25 +lat_2=47 +lat_0=0 +lon_0=105 +datum=WGS84 +units=m"
FWD = Transformer.from_crs("EPSG:4326", AEA, always_xy=True)
SEA = "#eaf2f8"
LAND_GRAY = "#e7e7e7"
BORDER = "#2b2b2b"
MAIN_BOX = (73.0, 15.0, 136.0, 55.0)
INSET_BOX = (105.0, 3.0, 125.0, 24.0)
REGION_ORDER = list(REGION_SIX)

_STYLE_READY = False


def _configure_style() -> None:
    global _STYLE_READY
    if _STYLE_READY:
        return
    available = {f.name for f in font_manager.fontManager.ttflist}
    en = "Times New Roman" if "Times New Roman" in available else "DejaVu Serif"
    cn = next(
        (name for name in ("SimHei", "Microsoft YaHei", "Noto Sans CJK SC", "SimSun") if name in available),
        "DejaVu Sans",
    )
    families = [en, cn] if cn != en else [en]
    matplotlib.rcParams.update(
        {
            "font.family": families,
            "axes.unicode_minus": False,
            "figure.facecolor": "white",
            "savefig.facecolor": "white",
            "axes.edgecolor": "#555555",
            "axes.linewidth": 0.7,
        }
    )
    _STYLE_READY = True


def window_label(lead_start: int, lead_end: int) -> str:
    if lead_start == 1 and lead_end == 14:
        return "前两周"
    if lead_start == lead_end:
        return f"第{lead_start}天"
    return f"第{lead_start}-{lead_end}天"


def _tick_indices(n_days: int, lead_start: int, lead_end: int) -> list[int]:
    if lead_start == 1 and lead_end == 14:
        return [i for i in [0, 2, 4, 6, 8, 10, 13] if i < n_days]
    if n_days <= 1:
        return [0]
    count = min(7, n_days)
    return np.unique(np.round(np.linspace(0, n_days - 1, count)).astype(int)).tolist()


def proj_extent(box_ll):
    lon0, lat0, lon1, lat1 = box_ll
    xs, ys = [], []
    for lon in np.linspace(lon0, lon1, 60):
        for lat in (lat0, lat1):
            x, y = FWD.transform(lon, lat)
            xs.append(x)
            ys.append(y)
    for lat in np.linspace(lat0, lat1, 60):
        for lon in (lon0, lon1):
            x, y = FWD.transform(lon, lat)
            xs.append(x)
            ys.append(y)
    return min(xs), min(ys), max(xs), max(ys)


def proj_geom(geom):
    return shp_transform(FWD.transform, geom)


def split_geom(geom, lat_min, lat_max, lon_min, lon_max):
    if lat_min is not None:
        geom = geom.intersection(box(60.0, lat_min, 150.0, 60.0))
    if lat_max is not None:
        geom = geom.intersection(box(60.0, 10.0, 150.0, lat_max))
    if lon_min is not None:
        geom = geom.intersection(box(lon_min, -90.0, 180.0, 90.0))
    if lon_max is not None:
        geom = geom.intersection(box(-180.0, -90.0, lon_max, 90.0))
    return geom


def load_geography():
    raw = gpd.read_file(GEOJSON_PATH)
    raw = raw[raw.geometry.notna() & ~raw.geometry.is_empty].copy()
    is_poly = raw.geom_type.isin(["Polygon", "MultiPolygon"])
    polys = raw[is_poly].copy().to_crs("EPSG:4326")
    lines = raw[~is_poly].copy().to_crs("EPSG:4326")
    polys_p = polys.to_crs(AEA)
    lines_p = lines.to_crs(AEA)

    all_ll = unary_union(list(polys.geometry))
    all_p = proj_geom(all_ll)

    world_ll = gpd.read_file(WORLD_LAND).to_crs("EPSG:4326")
    world_ll = world_ll.clip(box(40.0, -5.0, 170.0, 65.0))
    world_p = proj_geom(unary_union(list(world_ll.geometry))).intersection(
        box(*proj_extent((40, -5, 170, 65)))
    )
    study = box(*proj_extent((70, 0, 140, 57)))
    world_p = world_p.intersection(study)

    region_geoms_ll, region_geoms_p = {}, {}
    province_geoms_ll, province_geoms_p = {}, {}
    for rid, province, _part, lat_min, lat_max, lon_min, lon_max in REGION_DEFS:
        base = unary_union(list(polys.loc[polys["name"] == province].geometry))
        g = split_geom(base, lat_min, lat_max, lon_min, lon_max)
        cn = ID_TO_CN[rid]
        region_geoms_ll[cn] = g
        region_geoms_p[cn] = proj_geom(g)
        if lat_min is None and lat_max is None and lon_min is None and lon_max is None:
            province_geoms_ll[cn] = g
            province_geoms_p[cn] = proj_geom(g)
    return {
        "raw": raw, "polys": polys, "lines": lines, "polys_p": polys_p,
        "lines_p": lines_p, "all_p": all_p, "all_ll": all_ll, "world_p": world_p,
        "region_geoms_ll": region_geoms_ll, "region_geoms_p": region_geoms_p,
        "province_geoms_ll": province_geoms_ll, "province_geoms_p": province_geoms_p,
    }


def draw_base(ax, geo, extent_ll, ticks=True, tick_fs=8.5, lat_ticks=True):
    ext = proj_extent(extent_ll)
    ax.set_facecolor(SEA)
    ax.set_xlim(ext[0], ext[2])
    ax.set_ylim(ext[1], ext[3])
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    for s in ax.spines.values():
        s.set_linewidth(0.75)
        s.set_color("#555555")

    world = geo["world_p"].intersection(box(*ext))
    if not world.is_empty:
        gpd.GeoSeries([world], crs=AEA).plot(
            ax=ax, facecolor=LAND_GRAY, edgecolor="#b2b2b2", linewidth=0.32, zorder=1
        )

    gpd.GeoSeries([geo["all_p"]], crs=AEA).plot(
        ax=ax, facecolor=LAND_GRAY, edgecolor="none", zorder=2
    )

    lon0, lat0, lon1, lat1 = extent_ll
    for lon in range(int(np.ceil(lon0 / 10) * 10), int(lon1) + 1, 10):
        lats = np.linspace(lat0, lat1, 240)
        xs, ys = FWD.transform(np.full_like(lats, lon), lats)
        ax.plot(xs, ys, color="#c2ccd4", lw=0.42, ls=(0, (1, 2)), zorder=2.5)
        if ticks:
            k = int(np.argmin(np.abs(ys - ext[1])))
            if ext[0] < xs[k] < ext[2]:
                ax.annotate(
                    f"{lon}\u00b0E", xy=(xs[k], ext[1]), xytext=(0, -7),
                    textcoords="offset points", ha="center", va="top",
                    clip_on=False, fontsize=tick_fs, color="#444444",
                )
    for lat in range(int(np.ceil(lat0 / 10) * 10), int(lat1) + 1, 10):
        lons = np.linspace(lon0, lon1, 240)
        xs, ys = FWD.transform(lons, np.full_like(lons, lat))
        ax.plot(xs, ys, color="#c2ccd4", lw=0.42, ls=(0, (1, 2)), zorder=2.5)
        if ticks and lat_ticks:
            k = int(np.argmin(np.abs(xs - ext[0])))
            if ext[1] < ys[k] < ext[3]:
                ax.annotate(
                    f"{lat}\u00b0N", xy=(ext[0], ys[k]), xytext=(-9, 0),
                    textcoords="offset points", ha="right", va="center",
                    clip_on=False, fontsize=tick_fs, color="#444444",
                )
    return ext


def draw_boundary_overlay(ax, geo, zorder=6):
    gpd.GeoSeries([geo["all_p"]], crs=AEA).boundary.plot(
        ax=ax, color=BORDER, linewidth=0.9, zorder=zorder
    )
    ll = geo["lines_p"].copy()
    if len(ll):
        ll.plot(ax=ax, color=BORDER, linewidth=0.75,
                linestyle=(0, (5, 2, 1, 2)), zorder=zorder + 0.1)


def label_luminance(rgba):
    r, g, b = rgba[:3]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def draw_inset(ax_main, geo, extent_ll, map_kind=None, data=None, colors=None, province_order=None):
    main_ext = proj_extent(MAIN_BOX)
    i_ext = proj_extent(INSET_BOX)
    r_main = (main_ext[2] - main_ext[0]) / (main_ext[3] - main_ext[1])
    r_inset = (i_ext[2] - i_ext[0]) / (i_ext[3] - i_ext[1])
    fw = 0.155
    fh = fw * r_main / r_inset
    axi = ax_main.inset_axes([0.825, 0.018, fw, fh])
    draw_base(axi, geo, INSET_BOX, ticks=False, tick_fs=0)
    if map_kind == "province":
        col = [to_rgba(c) for c in colors]
        sub = gpd.GeoDataFrame(
            {"geometry": [geo["region_geoms_p"][c] for c in province_order], "color": col},
            crs=AEA,
        )
        sub.plot(ax=axi, color=sub["color"], edgecolor="white", linewidth=0.25, zorder=3)
    elif map_kind == "region":
        sub = gpd.GeoDataFrame({"geometry": data["geoms"], "color": data["colors"]}, crs=AEA)
        sub.plot(ax=axi, color=sub["color"], edgecolor="white", linewidth=0.3, zorder=3)
    geo["polys_p"].boundary.plot(ax=axi, color="white", linewidth=0.22, zorder=4)
    draw_boundary_overlay(axi, geo, zorder=6)
    for s in axi.spines.values():
        s.set_linewidth(0.85)
        s.set_color(BORDER)
    return axi


def annotate_map_labels(ax, items, fs):
    for lon, lat, text, fill_rgba, dx, dy, leader in items:
        x, y = FWD.transform(lon, lat)
        lum = label_luminance(fill_rgba)
        dark_fill = lum < 0.48
        tcolor = "white" if dark_fill else "#111111"
        stroke = "#333333" if dark_fill else "white"
        effects = [pe.withStroke(linewidth=1.6, foreground=stroke)]
        kw = dict(
            xy=(x, y), xytext=(dx, dy), textcoords="offset points",
            ha="center", va="center", fontsize=fs, color=tcolor, zorder=9,
            path_effects=effects, clip_on=True,
        )
        if leader:
            kw["arrowprops"] = dict(
                arrowstyle="-", color="#333333", lw=0.55,
                shrinkA=1.0, shrinkB=1.0, connectionstyle="arc3",
            )
        ax.annotate(text, **kw)
        if leader:
            ax.plot([x], [y], marker="o", ms=1.5, color="#333333", zorder=9, clip_on=True)


def load_forecast(npz_path: Path) -> dict:
    with np.load(Path(npz_path), allow_pickle=True) as z:
        files = set(z.files)
        vals = np.asarray(z["temperature_C"], dtype=float)
        cols = [str(c) for c in z["columns"]]
        dates = pd.to_datetime([str(d) for d in z["valid_dates"]])
        leads = np.asarray(z["lead_days"], dtype=float).copy()
        names = [str(n) for n in z["member_names"]]
        mode = str(z["member_mode"].item()) if "member_mode" in files else ("all" if vals.shape[0] > 1 else "control")
        init_date = str(z["init_date"].item()) if "init_date" in files else None
    if vals.ndim != 3 or vals.shape[1:] != (46, 43) or len(dates) != 46 or len(cols) != 43:
        raise ValueError("预报数组/日期/列数不符合预期（应为 M×46×43）。")
    if mode == "all" and vals.shape[0] != 101:
        raise ValueError(f"全成员数据应有 101 个成员，实际 {vals.shape[0]}。")
    if vals.shape[0] != len(names):
        raise ValueError("成员名数量与数组不一致。")
    if not np.isfinite(vals).all():
        raise ValueError("预报数组含非有限值。")
    return {
        "vals": vals, "cols": cols, "dates": dates, "leads": leads,
        "member_names": names, "n_members": vals.shape[0],
        "member_mode": mode, "init_date": init_date,
    }


def make_spatial(geo, vals, cols, dates, outdir, lead_start, lead_end):
    l0, l1 = lead_start - 1, lead_end
    win = vals[0, l0:l1, :].mean(axis=0)  # always control (member_0)
    s = pd.Series(win, index=cols)
    label = window_label(lead_start, lead_end)
    vmin, vcenter, vmax = -24.0, 0.0, 22.0
    norm = TwoSlopeNorm(vmin=vmin, vcenter=vcenter, vmax=vmax)
    cmap = colormaps["RdBu_r"]
    sm = plt.cm.ScalarMappable(norm=norm, cmap=cmap)
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    FW, FH = 16.4, 7.55
    fig = plt.figure(figsize=(FW, FH), dpi=PNG_DPI)
    main_ext = proj_extent(MAIN_BOX)
    r = (main_ext[2] - main_ext[0]) / (main_ext[3] - main_ext[1])
    mw = 7.42
    mh = mw / r
    ax_w = mw / FW
    ax_h = mh / FH
    y0 = 0.135
    x_left = 0.035
    x_right = 0.505
    ax1 = fig.add_axes([x_left, y0, ax_w, ax_h])
    ax2 = fig.add_axes([x_right, y0, ax_w, ax_h])

    draw_base(ax1, geo, MAIN_BOX, ticks=True, tick_fs=10.5)
    prov_order = [cn for cn in GEO_NAME_TO_CN.values()]
    geo_prov_p = gpd.GeoDataFrame(
        {"name": prov_order, "value": [float(s.loc[c]) for c in prov_order]},
        geometry=[geo["region_geoms_p"][c] for c in prov_order], crs=AEA,
    )
    pcolors = [to_rgba(cmap(norm(v))) for v in geo_prov_p["value"]]
    geo_prov_p.plot(ax=ax1, color=pcolors, edgecolor="white", linewidth=0.55, zorder=3)
    geo["polys_p"].boundary.plot(ax=ax1, color="white", linewidth=0.45, zorder=4)
    draw_boundary_overlay(ax1, geo, zorder=6)

    prov_label_xy = {
        "北京": (116.15, 40.30), "天津": (117.52, 39.15), "上海": (121.45, 31.20),
        "河北": (114.30, 38.25), "山西": (112.30, 37.55), "内蒙古": (111.80, 42.60),
        "辽宁": (122.60, 41.35), "吉林": (126.10, 43.70), "黑龙江": (128.00, 48.00),
        "江苏": (119.80, 33.05), "浙江": (120.00, 29.20), "安徽": (117.25, 32.00),
        "福建": (118.20, 25.95), "江西": (115.55, 27.35), "山东": (118.00, 36.35),
        "河南": (113.10, 33.85), "湖北": (112.75, 31.15), "湖南": (111.40, 27.45),
        "广东": (113.55, 22.95), "广西": (108.75, 23.85), "海南": (109.65, 19.20),
        "重庆": (107.85, 30.15), "四川": (103.20, 30.50), "贵州": (106.65, 26.85),
        "云南": (101.30, 25.15), "西藏": (88.60, 31.65), "陕西": (109.50, 35.75),
        "甘肃": (102.50, 38.30), "青海": (95.75, 35.65), "宁夏": (106.00, 37.35),
        "新疆": (85.00, 41.20),
    }
    prov_offsets = {c: (0.0, 0.0) for c in prov_order}
    small_leaders = {
        "北京": (-5.0, 6.0), "天津": (6.0, 2.5), "上海": (17.0, -6.5),
        "海南": (-1.0, 0.0),
    }
    for c, (dx, dy) in small_leaders.items():
        prov_offsets[c] = (dx, dy)
    items = []
    for cn in prov_order:
        lon, lat = prov_label_xy[cn]
        val = float(s.loc[cn])
        rgba = to_rgba(cmap(norm(val)))
        dx, dy = prov_offsets[cn]
        items.append((lon, lat, f"{val:.1f}", rgba, dx, dy, cn in small_leaders))
    annotate_map_labels(ax1, items, fs=8.6)

    draw_base(ax2, geo, MAIN_BOX, ticks=True, tick_fs=10.5, lat_ticks=False)
    W = pd.read_csv(CAL_ASSET_DIR / "aggregation_weight_matrix.csv", index_col=0)
    reg_geoms, reg_vals, reg_cols = [], [], []
    reg_label_xy = {
        "华北": (114.45, 38.55), "华东": (118.45, 31.45), "华中": (112.40, 30.35),
        "东北": (126.20, 45.20), "西北": (97.20, 39.80), "西南": (95.20, 31.20),
    }
    for rname in REGION_ORDER:
        members = [c for c in W.columns if W.loc[rname, c] > 1e-12]
        reg_geoms.append(unary_union([geo["region_geoms_p"][c] for c in members]))
        reg_vals.append(float(s.loc[rname]))
        reg_cols.append(rname)
    reg_colors = [to_rgba(cmap(norm(v))) for v in reg_vals]
    reg_gdf = gpd.GeoDataFrame({"name": reg_cols, "value": reg_vals}, geometry=reg_geoms, crs=AEA)
    reg_gdf.plot(ax=ax2, color=reg_colors, edgecolor="none", zorder=3)
    geo["polys_p"].boundary.plot(ax=ax2, color="white", linewidth=0.40, zorder=4)
    gpd.GeoSeries(reg_geoms, crs=AEA).boundary.plot(ax=ax2, color="#333333", linewidth=0.85, zorder=5)
    draw_boundary_overlay(ax2, geo, zorder=6)

    region_items = []
    for rname, val, rgba in zip(reg_cols, reg_vals, reg_colors):
        lon, lat = reg_label_xy[rname]
        region_items.append((lon, lat, f"{rname}\n{val:.1f}", rgba, 0.0, 0.0, False))
    annotate_map_labels(ax2, region_items, fs=15.0)
    ax2.text(
        0.012, 0.012, "注：区域按权重表成员省合并；灰色为未纳入或无资料区域。",
        transform=ax2.transAxes, ha="left", va="bottom",
        fontsize=8.8, color="#555555", zorder=10,
        bbox=dict(facecolor="white", alpha=0.72, edgecolor="none", pad=1.5),
    )
    draw_inset(ax1, geo, MAIN_BOX, map_kind="province", colors=pcolors, province_order=prov_order)
    draw_inset(ax2, geo, MAIN_BOX, map_kind="region", data={"geoms": reg_geoms, "colors": reg_colors})

    ax1.set_title("(a) 各省份", loc="left", fontsize=15.0, pad=11)
    ax2.set_title("(b) 六大区域（电网经营区）", loc="left", fontsize=15.0, pad=11)
    fig.suptitle(
        f"{label}平均2m气温（{pd.Timestamp(dates[l0]):%Y-%m-%d} 至 {pd.Timestamp(dates[l1 - 1]):%Y-%m-%d}，ECMWF 控制预报）",
        fontsize=20.0, y=0.955,
    )
    cax = fig.add_axes([0.28, 0.079, 0.44, 0.018])
    cb = fig.colorbar(sm, cax=cax, orientation="horizontal", ticks=np.arange(-20, 21, 5))
    cb.set_label("平均气温（°C）", fontsize=13.0, labelpad=6)
    cb.ax.tick_params(labelsize=11.0, length=2.5)
    cb.outline.set_linewidth(0.5)
    cb.outline.set_edgecolor("#666666")
    for a in (ax1, ax2):
        a.set_aspect("equal")
    stem = f"图1_{label}平均气温_空间分布"
    png = outdir / f"{stem}.png"
    fig.savefig(png, dpi=PNG_DPI)
    plt.close(fig)
    return {"png": png, "window_average_C": {str(k): float(v) for k, v in s.items()}}


def make_timeseries(vals, cols, dates, leads, outdir, lead_start, lead_end):
    l0, l1 = lead_start - 1, lead_end
    label = window_label(lead_start, lead_end)
    n_members = int(vals.shape[0])
    all_mode = n_members > 1
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    obs = pd.read_csv(CAL_ASSET_DIR / "obs_daily_4pt_2021-2024.csv", parse_dates=["date"])
    W = pd.read_csv(CAL_ASSET_DIR / "aggregation_weight_matrix.csv", index_col=0)
    W_ID = W.copy()
    W_ID.columns = [CN_TO_ID[c] for c in W_ID.columns]
    arr = obs[W_ID.columns].to_numpy(float)
    obs_md = obs["date"].dt.strftime("%m-%d").to_numpy()
    dts = pd.DatetimeIndex(dates)[l0:l1]
    fc_md = dts.strftime("%m-%d").to_numpy()
    window_leads = np.asarray(leads, dtype=float)[l0:l1]

    series = {}
    rows = []
    for r in MONTHLY_REGIONS:
        w = W_ID.loc[r].to_numpy(float)
        w = w / w.sum()
        numer = np.nansum(arr * w[None, :], axis=1)
        avail = np.where(np.isfinite(arr), w[None, :], 0.0).sum(axis=1)
        daily = np.full(len(arr), np.nan, dtype=float)
        ok = avail > 0
        daily[ok] = numer[ok] / avail[ok]
        clim = np.array([np.nanmean(daily[obs_md == md]) for md in fc_md], dtype=float)
        clim_n = np.array([int(np.isfinite(daily[obs_md == md]).sum()) for md in fc_md])
        if not np.isfinite(clim).all():
            raise ValueError(f"{r} 的观测气候态窗口含缺测。")
        ci = cols.index(r)
        fc_mem = vals[:, l0:l1, ci]
        fc_control = fc_mem[0]
        d = {"clim": clim, "control": fc_control}
        if all_mode:
            d.update(mean=fc_mem.mean(axis=0), low=fc_mem.min(axis=0), high=fc_mem.max(axis=0))
        series[r] = d
        for j in range(len(dts)):
            row = {
                "region": r,
                "valid_date": f"{dts[j]:%Y-%m-%d}",
                "lead_day": float(window_leads[j]),
                "obs_climatology_2021_2024_C": float(clim[j]),
                "forecast_control_member0_C": float(fc_control[j]),
            }
            if all_mode:
                row.update({
                    f"forecast_{n_members}_member_mean_C": float(d["mean"][j]),
                    f"forecast_{n_members}_member_min_C": float(d["low"][j]),
                    f"forecast_{n_members}_member_max_C": float(d["high"][j]),
                })
            row["climatology_n_years"] = int(clim_n[j])
            rows.append(row)
    ts_columns = [
        "region", "valid_date", "lead_day", "obs_climatology_2021_2024_C",
        "forecast_control_member0_C",
    ]
    if all_mode:
        ts_columns += [
            f"forecast_{n_members}_member_mean_C", f"forecast_{n_members}_member_min_C",
            f"forecast_{n_members}_member_max_C",
        ]
    ts_columns.append("climatology_n_years")
    csv_path = outdir / f"图2_时间序列_{label}_数据.csv"
    pd.DataFrame(rows, columns=ts_columns).to_csv(
        csv_path, index=False, encoding="utf-8-sig", float_format="%.6f"
    )

    plt.rcParams.update({"font.size": 9})
    fig = plt.figure(figsize=(14.8, 11.8), dpi=PNG_DPI)
    gs = fig.add_gridspec(
        3, 6, height_ratios=[1.42, 1.0, 1.0],
        left=0.07, right=0.985, top=0.855, bottom=0.065,
        hspace=0.34, wspace=0.56,
    )
    obs_color = "#1f4e79"
    fc_color = "#c0392b"
    ctrl_color = "#1b8a6b"
    band_color = "#9e9e9e"
    tick_idx = _tick_indices(len(dts), lead_start, lead_end)
    for k, r in enumerate(MONTHLY_REGIONS):
        if k == 0:
            outer = gs[0, :]
        else:
            j = k - 1
            outer = gs[1 + j // 3, (j % 3) * 2:(j % 3 + 1) * 2]
        ax = fig.add_subplot(outer)
        d = series[r]
        dd = dts
        if all_mode:
            ax.fill_between(
                dd, d["low"], d["high"], color=band_color, alpha=0.34, linewidth=0, zorder=1,
                label=f"{n_members}成员范围（最小–最大）",
            )
        ax.plot(dd, d["clim"], color=obs_color, lw=1.65, zorder=3,
                label="观测气候态（2021–2024）")
        ax.plot(dd, d["control"], color=ctrl_color, lw=1.65, zorder=4,
                label="控制预报（member_0，订正后）")
        if all_mode:
            ax.plot(dd, d["mean"], color=fc_color, lw=1.9, zorder=5,
                    label=f"预报集合平均（{n_members}成员，订正后）")
        ax.axhline(0.0, color="#888888", lw=0.5, ls=(0, (2, 2)), zorder=2)
        ax.grid(True, axis="y", color="#b8b8b8", lw=0.45, ls=":", alpha=0.8, zorder=0)
        ax.set_axisbelow(True)
        ax.tick_params(axis="both", labelsize=8.5, length=2.5, color="#555555")
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
        for sp in ("left", "bottom"):
            ax.spines[sp].set_linewidth(0.75)
            ax.spines[sp].set_color("#555555")
        pieces = [d["clim"], d["control"]]
        if all_mode:
            pieces += [d["mean"], d["low"], d["high"]]
        fwin = np.concatenate(pieces)
        lo, hi = float(np.nanmin(fwin)), float(np.nanmax(fwin))
        pad = max((hi - lo) * 0.07, 0.15)
        ax.set_ylim(lo - pad, hi + pad)
        ax.set_xlim(dd[0] - pd.Timedelta(hours=8), dd[-1] + pd.Timedelta(hours=8))
        ax.set_xticks(dd[tick_idx])
        ax.set_xticklabels([f"{dd[j]:%m-%d}" for j in tick_idx])
        ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
        ax.set_ylabel("气温（°C）", fontsize=9.2, labelpad=4)
        ax.set_title(r, loc="left", fontsize=13.2 if k == 0 else 11.6, pad=6)

    handles = [
        Line2D([0], [0], color=obs_color, lw=1.65, label="观测气候态（2021–2024）"),
    ]
    if all_mode:
        handles.append(Line2D([0], [0], color=fc_color, lw=1.9, label=f"预报集合平均（{n_members}成员，订正后）"))
    handles.append(Line2D([0], [0], color=ctrl_color, lw=1.65, label="控制预报（member_0，订正后）"))
    if all_mode:
        handles.append(Patch(facecolor=band_color, alpha=0.45, edgecolor="none", label=f"{n_members}成员范围（最小–最大）"))
    fig.legend(
        handles=handles, loc="center", bbox_to_anchor=(0.5, 0.908),
        ncol=len(handles), frameon=False, fontsize=9.7, handlelength=2.2,
        columnspacing=1.25, handletextpad=0.55,
    )
    if all_mode:
        title = f"ECMWF S2S 2m气温（{label}）：观测气候态、{n_members}成员平均与控制预报时间序列"
    else:
        title = f"ECMWF S2S 2m气温（{label}）：观测气候态与控制预报时间序列"
    fig.suptitle(title, fontsize=16.5, y=0.977)
    suffix = f"{n_members}成员预报" if all_mode else "控制预报"
    stem = f"图2_时间序列_{label}_观测气候态与{suffix}"
    png = outdir / f"{stem}.png"
    fig.savefig(png, dpi=PNG_DPI)
    plt.close(fig)
    return {"png": png, "csv": csv_path, "n_members": n_members}


def _remove_old_figure_files(out_dir: Path) -> None:
    """Keep the figure folder limited to the latest plot's PNG/CSV outputs."""
    patterns = (
        "图1_*平均气温_空间分布.png",
        "图1_*平均气温_空间分布.pdf",
        "图1_*平均气温_数值.csv",
        "图2_时间序列_*.png",
        "图2_时间序列_*.pdf",
        "图2_时间序列_*_数据.csv",
    )
    for pattern in patterns:
        for old in out_dir.glob(pattern):
            if old.is_file():
                old.unlink()


def plot_figures(
    npz_path: Path,
    out_dir: Path,
    lead_start: int = 1,
    lead_end: int = 14,
    log_cb: Optional[Callable[[str], None]] = None,
) -> dict:
    """Create both figures from a calibrated NPZ. Returns an output manifest."""
    def log(msg: str) -> None:
        if log_cb:
            log_cb(msg)

    if not (1 <= int(lead_start) <= int(lead_end) <= 46):
        raise ValueError("预报时效窗口需满足 1 ≤ 起始 ≤ 结束 ≤ 46。")
    lead_start, lead_end = int(lead_start), int(lead_end)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    data = load_forecast(npz_path)
    _configure_style()
    log("载入内置地图与省界数据 …")
    geo = load_geography()
    _remove_old_figure_files(out_dir)
    log("绘制空间分布图 …")
    spatial = make_spatial(
        geo, data["vals"], data["cols"], data["dates"], out_dir,
        lead_start, lead_end,
    )
    log("绘制时间序列图 …")
    ts = make_timeseries(
        data["vals"], data["cols"], data["dates"], data["leads"], out_dir,
        lead_start, lead_end,
    )
    dates_window = [f"{d:%Y-%m-%d}" for d in data["dates"][lead_start - 1:lead_end]]
    manifest = {
        "created_local": time.strftime("%Y-%m-%d %H:%M:%S"),
        "source_npz": str(Path(npz_path)),
        "init_date": data["init_date"],
        "lead_start": lead_start,
        "lead_end": lead_end,
        "window_description": window_label(lead_start, lead_end),
        "window_dates": dates_window,
        "n_members": data["n_members"],
        "member_mode": data["member_mode"],
        "dpi": PNG_DPI,
        "impacts": {
            "spatial_control_only": True,
            "spatial_png": str(spatial["png"]),
            "timeseries_csv": str(ts["csv"]),
            "timeseries_png": str(ts["png"]),
        },
    }
    manifest_path = out_dir / "plot_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest["manifest_path"] = str(manifest_path)
    manifest["spatial"] = {k: str(v) if isinstance(v, Path) else v for k, v in spatial.items() if k != "window_average_C"}
    manifest["timeseries"] = {k: str(v) if isinstance(v, Path) else v for k, v in ts.items()}
    log("图件已保存：PNG（300 dpi）×2 + 时间序列 CSV。")
    return manifest
