"""Fast, offline smoke tests for the IRI S2S Workbench.

Run from the project root with the virtual environment:

    .venv\\Scripts\\python.exe -m unittest discover -s tests -v
"""
from __future__ import annotations

import datetime as dt
import inspect
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np

from s2s_app import cli, config, credentials, pipeline, settings
from s2s_app.iri_client import build_forecast_url
from s2s_app.paths import ASSETS_DIR


CALIBRATION_DIR = ASSETS_DIR / "calibration"
CALIBRATION_FILES = (
    "aggregation_weight_matrix.csv",
    "control_bundle.npz",
    "obs_daily_4pt_2021-2024.csv",
    "obs_monthly_climatology_C.csv",
    "perturbed_member_bundle.npz",
    "region_mapping.csv",
    "region_weights.npy",
)
HAS_PRIVATE_CALIBRATION = all((CALIBRATION_DIR / name).is_file() for name in CALIBRATION_FILES)
PRIVATE_ASSETS_REASON = (
    "private calibration assets are not included in the public repository "
    "(see assets/calibration/README.md)"
)


class AssetsAndConfigTests(unittest.TestCase):
    def test_public_assets_and_reference_columns(self) -> None:
        geo = ASSETS_DIR / "geography"
        for name in (
            "china_provinces.geojson",
            "ne_50m_land.shp",
            "ne_50m_land.shx",
            "ne_50m_land.dbf",
            "app_icon.ico",
        ):
            self.assertTrue((ASSETS_DIR / name).is_file() or (geo / name).is_file(), name)

        self.assertEqual(len(config.HEADER_ROW), 44)
        self.assertEqual(config.HEADER_ROW[0], "Time")
        self.assertEqual(config.ALL_COLUMNS[:8], config.AGG_LABELS)
        self.assertEqual(config.ALL_COLUMNS[8], "北京")
        self.assertEqual(config.ALL_COLUMNS[-1], "内蒙古-蒙西")
        self.assertEqual(len(config.REGION_IDS), 35)

    @unittest.skipUnless(HAS_PRIVATE_CALIBRATION, PRIVATE_ASSETS_REASON)
    def test_calibration_assets_present(self) -> None:
        for name in CALIBRATION_FILES:
            self.assertTrue((CALIBRATION_DIR / name).is_file(), name)

    @unittest.skipUnless(HAS_PRIVATE_CALIBRATION, PRIVATE_ASSETS_REASON)
    def test_reference_columns_and_weights(self) -> None:
        w = np.load(CALIBRATION_DIR / "region_weights.npy")
        self.assertEqual(w.shape, (35, 28 * 47))
        self.assertTrue(np.allclose(w.sum(axis=1), 1.0, atol=1e-6))
        mem = np.load(CALIBRATION_DIR / "perturbed_member_bundle.npz", allow_pickle=True)
        self.assertEqual(mem["scale_std_deseason"].shape[0], 4)
        self.assertEqual(mem["scale_std_deseason"].shape[1], 46)
        self.assertEqual(mem["scale_std_deseason"].shape[2], 35)


class CredentialTests(unittest.TestCase):
    def test_dpapi_roundtrip(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="s2s_cred_"))
        try:
            path = tmp / "credentials.bin"
            credentials.save_credentials("tester@example.com", "pässwörd-123", path)
            raw = path.read_bytes()
            self.assertNotIn(b"tester@example.com", raw)
            self.assertNotIn(b"password", raw.lower())
            self.assertEqual(
                credentials.load_credentials(path),
                {"email": "tester@example.com", "password": "pässwörd-123"},
            )
            credentials.clear_credentials(path)
            self.assertIsNone(credentials.load_credentials(path))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class SettingsAndCliTests(unittest.TestCase):
    def test_settings_roundtrip_and_sanitising(self) -> None:
        old = settings.SETTINGS_PATH
        tmp = Path(tempfile.mkdtemp(prefix="s2s_settings_"))
        try:
            settings.SETTINGS_PATH = tmp / "settings.json"
            settings.save_settings(
                {"output_root": str(tmp / "out"), "domain": "world",
                 "member_mode": "control", "auto_date": False,
                 "lead_start": 15, "lead_end": 28}
            )
            loaded = settings.load_settings()
            self.assertEqual(loaded["domain"], "world")
            self.assertEqual(loaded["member_mode"], "control")
            self.assertFalse(loaded["auto_date"])
            self.assertEqual((loaded["lead_start"], loaded["lead_end"]), (15, 28))
            settings.save_settings({"domain": "bad", "lead_start": 40, "lead_end": 2})
            loaded = settings.load_settings()
            self.assertEqual(loaded["domain"], "china")
            self.assertEqual((loaded["lead_start"], loaded["lead_end"]), (1, 14))
        finally:
            settings.SETTINGS_PATH = old
            shutil.rmtree(tmp, ignore_errors=True)

    def test_cli_parser(self) -> None:
        parser = cli.build_parser(settings.DEFAULTS)
        args = parser.parse_args(
            ["--output", "out", "--domain", "world", "--members", "control",
             "plot", "--date", "2026-12-23", "--lead-start", "1", "--lead-end", "14"]
        )
        self.assertEqual(args.command, "plot")
        self.assertEqual(args.domain, "world")
        self.assertEqual(args.members, "control")
        self.assertEqual(args.date, dt.date(2026, 12, 23))
        with self.assertRaises(SystemExit):
            parser.parse_args(["plot", "--output", "out"])


class IRIClientTests(unittest.TestCase):
    def test_forecast_urls(self) -> None:
        day = dt.date(2026, 12, 23)
        c = build_forecast_url(day, "control", "china")
        p = build_forecast_url(day, "perturbed", "china")
        cw = build_forecast_url(day, "control", "world")
        pw = build_forecast_url(day, "perturbed", "world")
        self.assertIn(".CY49/.forecast/.control/.2m_above_ground/.2t", c)
        self.assertIn("/Y/", c)
        self.assertIn("/X/", c)
        self.assertIn("/M/1/100/RANGE", p)
        self.assertNotIn("/Y/", cw)
        self.assertNotIn("/X/", cw)
        self.assertIn("/M/1/100/RANGE", pw)
        self.assertTrue(c.endswith("/data.nc"))
        with self.assertRaises(ValueError):
            build_forecast_url(day, "control", "mars")
        with self.assertRaises(ValueError):
            build_forecast_url(day, "mean", "china")

    def test_search_start_and_latest_local(self) -> None:
        self.assertEqual(
            pipeline.resolve_search_start(False, dt.date(2099, 1, 1)),
            pipeline.utc_today(),
        )
        tmp = Path(tempfile.mkdtemp(prefix="s2s_local_"))
        try:
            for name, with_npz in (("20261222_101", True), ("20261223_101", True), ("20261224_101", False)):
                raw = tmp / name
                raw.mkdir()
                if with_npz:
                    d = raw / "preprocess"
                    d.mkdir()
                    (d / "calibrated_101_members.npz").write_bytes(b"placeholder")
            self.assertEqual(pipeline.latest_local_init_date(tmp, "all"), dt.date(2026, 12, 24))
            self.assertEqual(pipeline.latest_local_init_date(tmp, "all", require_npz=True), dt.date(2026, 12, 23))
            self.assertIsNone(pipeline.latest_local_init_date(tmp, "control"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class PlotLabelTests(unittest.TestCase):
    def test_window_labels(self) -> None:
        from s2s_app.plotting import window_label
        self.assertEqual(window_label(1, 14), "前两周")
        self.assertEqual(window_label(1, 28), "第1-28天")
        self.assertEqual(window_label(15, 28), "第15-28天")
        self.assertEqual(window_label(5, 5), "第5天")


class PlotOutputContractTests(unittest.TestCase):
    def test_png_only_contract_and_old_artifact_cleanup(self) -> None:
        from s2s_app import plotting

        self.assertEqual(plotting.PNG_DPI, 300)
        for func in (plotting.plot_figures, plotting.make_spatial,
                     plotting.make_timeseries, pipeline.plot_stage, pipeline.run_all):
            self.assertNotIn("dpi", inspect.signature(func).parameters)

        tmp = Path(tempfile.mkdtemp(prefix="s2s_plot_contract_"))
        try:
            old_names = [
                "图1_前两周平均气温_空间分布.png",
                "图1_前两周平均气温_空间分布.pdf",
                "图1_前两周平均气温_数值.csv",
                "图2_时间序列_前两周_观测气候态与101成员预报.png",
                "图2_时间序列_前两周_观测气候态与101成员预报.pdf",
                "图2_时间序列_前两周_数据.csv",
            ]
            for name in old_names:
                (tmp / name).write_text("old", encoding="utf-8")
            keep = tmp / "unrelated.txt"
            keep.write_text("keep", encoding="utf-8")

            plotting._remove_old_figure_files(tmp)

            self.assertTrue(keep.is_file())
            for name in old_names:
                self.assertFalse((tmp / name).exists(), name)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
