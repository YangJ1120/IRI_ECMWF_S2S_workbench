"""Fixed domain knowledge: labels, region mapping, model constants."""
from __future__ import annotations

import numpy as np

DATASET_LABEL = "ECMWF S2S CY49 2 m 气温"
IRI_BASE = "https://iridl.ldeo.columbia.edu"
FORECAST_BASE = "/SOURCES/.ECMWF/.S2S/.ECMF/.CY49/.forecast"

AGG_LABELS = ["经营区", "华北", "华东", "华中", "东北", "西北", "西南", "全国"]
MONTHLY_REGIONS = ["经营区", "华北", "华东", "华中", "东北", "西北", "西南"]
REGION_SIX = ["华北", "华东", "华中", "东北", "西北", "西南"]

# Excel J..AR order (same order as the reference workbook and calibrated NPZ).
OUTPUT_REGION_COLUMNS: list[tuple[str, str]] = [
    ("北京", "beijing"), ("天津", "tianjin"), ("山西", "shanxi"), ("山东", "shandong"),
    ("上海", "shanghai"), ("江苏", "jiangsu"), ("浙江", "zhejiang"), ("安徽", "anhui"),
    ("福建", "fujian"), ("湖北", "hubei"), ("湖南", "hunan"), ("河南", "henan"),
    ("江西", "jiangxi"), ("辽宁", "liaoning"), ("吉林", "jilin"), ("黑龙江", "hlj"),
    ("陕西", "shanxi2"), ("甘肃", "gansu"), ("青海", "qinghai"), ("宁夏", "ningxia"),
    ("新疆", "xinjiang"), ("四川", "sichuan"), ("重庆", "chongqing"), ("西藏", "xizang"),
    ("广东", "guangdong"), ("广西", "guangxi"), ("贵州", "guizhou"), ("云南", "yunnan"),
    ("海南", "hainan"), ("河北", "hebei"), ("河北-北部", "hebei1"), ("河北-南部", "hebei2"),
    ("内蒙古", "nmg"), ("内蒙古-蒙东", "nmg1"), ("内蒙古-蒙西", "nmg2"),
]

CN_TO_ID: dict[str, str] = {cn: rid for cn, rid in OUTPUT_REGION_COLUMNS}
ID_TO_CN: dict[str, str] = {rid: cn for cn, rid in OUTPUT_REGION_COLUMNS}
ALL_COLUMNS: list[str] = AGG_LABELS + [cn for cn, _ in OUTPUT_REGION_COLUMNS]
HEADER_ROW: list[str] = ["Time"] + ALL_COLUMNS

# Internal order used by calibration bundles and region_weights.npy.
REGION_IDS = [
    "anhui", "beijing", "chongqing", "fujian", "gansu", "guangdong", "guangxi",
    "guizhou", "hainan", "hebei", "hebei1", "hebei2", "henan", "hlj", "hubei",
    "hunan", "jiangsu", "jiangxi", "jilin", "liaoning", "ningxia", "nmg", "nmg1",
    "nmg2", "qinghai", "shandong", "shanghai", "shanxi", "shanxi2", "sichuan",
    "tianjin", "xinjiang", "xizang", "yunnan", "zhejiang",
]
assert len(REGION_IDS) == 35 and set(REGION_IDS) == set(ID_TO_CN)

LEADS = np.arange(0.5, 46.0, 1.0)
MONTH_TO_SEASON_INDEX = np.array([0, 0, 1, 1, 1, 2, 2, 2, 3, 3, 3, 0], dtype=np.int64)
SEASONS = ["DJF", "MAM", "JJA", "SON"]

MODEL_X = np.array([70.5 + 1.5 * i for i in range(47)], dtype=np.float64)
MODEL_Y = np.array([15.0 + 1.5 * i for i in range(28)], dtype=np.float64)
GRID_DX = GRID_DY = 1.5

# The 35 observation/calibration units with their GIS split rules.
# Fields: internal id, GeoJSON province name, part label, lat_min, lat_max, lon_min, lon_max.
# A None bound means unbounded on that side; lat_max/lon_max are strict (<).
REGION_DEFS = [
    ("anhui", "安徽省", "全省", None, None, None, None),
    ("beijing", "北京市", "全市", None, None, None, None),
    ("chongqing", "重庆市", "全市", None, None, None, None),
    ("fujian", "福建省", "全省", None, None, None, None),
    ("gansu", "甘肃省", "全省", None, None, None, None),
    ("guangdong", "广东省", "全省", None, None, None, None),
    ("guangxi", "广西壮族自治区", "全区", None, None, None, None),
    ("guizhou", "贵州省", "全省", None, None, None, None),
    ("hainan", "海南省", "全省", None, None, None, None),
    ("hebei", "河北省", "全省", None, None, None, None),
    ("hebei1", "河北省", "冀北（≥39.3°N）", 39.3, None, None, None),
    ("hebei2", "河北省", "冀南（<39.3°N）", None, 39.3, None, None),
    ("henan", "河南省", "全省", None, None, None, None),
    ("hlj", "黑龙江省", "全省", None, None, None, None),
    ("hubei", "湖北省", "全省", None, None, None, None),
    ("hunan", "湖南省", "全省", None, None, None, None),
    ("jiangsu", "江苏省", "全省", None, None, None, None),
    ("jiangxi", "江西省", "全省", None, None, None, None),
    ("jilin", "吉林省", "全省", None, None, None, None),
    ("liaoning", "辽宁省", "全省", None, None, None, None),
    ("ningxia", "宁夏回族自治区", "全区", None, None, None, None),
    ("nmg", "内蒙古自治区", "全区", None, None, None, None),
    ("nmg1", "内蒙古自治区", "蒙东（≥118.5°E）", None, None, 118.5, None),
    ("nmg2", "内蒙古自治区", "蒙西（<118.5°E）", None, None, None, 118.5),
    ("qinghai", "青海省", "全省", None, None, None, None),
    ("shandong", "山东省", "全省", None, None, None, None),
    ("shanghai", "上海市", "全市", None, None, None, None),
    ("shanxi", "山西省", "全省", None, None, None, None),
    ("shanxi2", "陕西省", "全省", None, None, None, None),
    ("sichuan", "四川省", "全省", None, None, None, None),
    ("tianjin", "天津市", "全市", None, None, None, None),
    ("xinjiang", "新疆维吾尔自治区", "全区", None, None, None, None),
    ("xizang", "西藏自治区", "全区", None, None, None, None),
    ("yunnan", "云南省", "全省", None, None, None, None),
    ("zhejiang", "浙江省", "全省", None, None, None, None),
]

# GeoJSON full names -> short province name used by figures.
GEO_NAME_TO_CN = {
    "北京市": "北京", "天津市": "天津", "河北省": "河北", "山西省": "山西",
    "内蒙古自治区": "内蒙古", "辽宁省": "辽宁", "吉林省": "吉林", "黑龙江省": "黑龙江",
    "上海市": "上海", "江苏省": "江苏", "浙江省": "浙江", "安徽省": "安徽",
    "福建省": "福建", "江西省": "江西", "山东省": "山东", "河南省": "河南",
    "湖北省": "湖北", "湖南省": "湖南", "广东省": "广东", "广西壮族自治区": "广西",
    "海南省": "海南", "重庆市": "重庆", "四川省": "四川", "贵州省": "贵州",
    "云南省": "云南", "西藏自治区": "西藏", "陕西省": "陕西", "甘肃省": "甘肃",
    "青海省": "青海", "宁夏回族自治区": "宁夏", "新疆维吾尔自治区": "新疆",
}

DOMAIN_LABELS = {
    "china": "中国区域（70–140°E，15–55°N）",
    "world": "全球（1.5° 完整网格）",
}
MEMBER_MODE_LABELS = {"all": "全部 101 个成员（控制 + 100 扰动）", "control": "仅控制预报"}
RUN_MODE_SUFFIX = {"all": "101", "control": "control"}
DOMAIN_FILE_TAG = {"china": "china", "world": "world"}

def init_date_from_npz(npz) -> str:
    """Return ISO init date stored inside a preprocessed NPZ."""
    return str(np.asarray(npz["init_date"]).item())
