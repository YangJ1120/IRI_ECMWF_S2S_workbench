"""Single-window desktop UI for the IRI S2S workbench.

The window deliberately contains every option: account, date, download domain,
member mode, plotting window, output folder, run/stage buttons and the log.
"""
from __future__ import annotations

import datetime as dt
import os
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QDate, QObject, Qt, Signal
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from . import APP_NAME, __version__
from .config import DOMAIN_LABELS, MEMBER_MODE_LABELS
from .credentials import clear_credentials, load_credentials, save_credentials
from .iri_client import IRIClient, IRIDownloadCancelled, IRIError
from .paths import APP_DIR, STATE_DIR, asset_path, default_output_root
from .pipeline import (
    latest_local_init_date,
    plot_stage,
    preprocess_stage,
    download_stage,
    run_all,
)
from .settings import load_settings, save_settings

LEAD_PRESETS: list[tuple[str, Optional[tuple[int, int]]]] = [
    ("前两周（第 1–14 天）", (1, 14)),
    ("前四周（第 1–28 天）", (1, 28)),
    ("第 3–4 周（第 15–28 天）", (15, 28)),
    ("全时效（第 1–46 天）", (1, 46)),
    ("自定义", None),
]


# --------------------------------------------------------------------------
# Background work → Qt signals
# --------------------------------------------------------------------------
class WorkerSignals(QObject):
    log = Signal(str)
    progress = Signal(str, object, object)  # kind, received bytes, total bytes|None
    stage = Signal(str)
    finished = Signal(str, object)  # job kind, result
    failed = Signal(str, str, bool)  # job kind, message, cancelled


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_NAME}  v{__version__}")
        self.resize(1280, 850)
        self.setMinimumSize(1080, 720)
        self.setStyleSheet(self._stylesheet())
        icon_path = asset_path("app_icon.ico")
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        self._settings = load_settings()
        self._signals = WorkerSignals()
        self._signals.log.connect(self._append_log)
        self._signals.progress.connect(self._on_progress)
        self._signals.stage.connect(self._on_stage)
        self._signals.finished.connect(self._on_finished)
        self._signals.failed.connect(self._on_failed)

        self._busy = False
        self._job = ""
        self._stop_event: Optional[threading.Event] = None
        self._last_init_date: Optional[dt.date] = None
        self._last_result: object = None
        self._lockable: list[QWidget] = []
        self._lead_syncing = False

        self._build_ui()
        self._load_state()

    # ---------------------------------------------------------------- styling
    def _stylesheet(self) -> str:
        return """
        QMainWindow, QWidget#root { background: #f1f5f9; }
        QWidget { color: #1e2d3b; }
        QFrame#banner { background: #123b58; border-radius: 12px; }
        QLabel#appTitle { color: white; font-size: 26px; font-weight: 700; }
        QLabel#appSub { color: #c9dceb; font-size: 11px; }
        QLabel#appBadge { color: #e7f3fb; background: #205b7e; border-radius: 9px;
                          padding: 4px 12px; font-size: 10px; }
        QScrollArea { background: transparent; border: none; }
        QWidget#leftPanel { background: transparent; }
        QGroupBox { background: white; border: 1px solid #d9e2eb; border-radius: 9px;
                    margin-top: 12px; padding: 18px 11px 8px 11px;
                    font-size: 11px; font-weight: 700; color: #164661; }
        QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left;
                           left: 10px; padding: 0 5px; }
        QFrame#rightCard { background: white; border: 1px solid #d9e2eb; border-radius: 9px; }
        QLabel#sectionTitle { font-size: 15px; font-weight: 700; color: #164661; }
        QLabel#hint { color: #687d8f; font-size: 10px; }
        QLabel#progressNote { color: #4a657a; font-size: 10px; }
        QLineEdit, QComboBox, QSpinBox, QDateEdit {
            background: white; color: #172b3a; border: 1px solid #c7d4e1;
            border-radius: 5px; padding: 4px 7px; min-height: 20px; font-size: 11px;
            selection-background-color: #2d7ba6; selection-color: white;
        }
        QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDateEdit:focus {
            border: 1px solid #257498;
        }
        QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDateEdit:disabled {
            background: #eef2f6; color: #8a9baa;
        }
        QComboBox::drop-down { border: none; width: 22px; }
        QComboBox QAbstractItemView { background: white; color: #172b3a;
            selection-background-color: #d8e9f5; selection-color: #142b3a; }
        QPushButton { background: #edf3f8; color: #16425c; border: 1px solid #c5d4e1;
                      border-radius: 6px; padding: 5px 9px; font-weight: 600;
                      font-size: 11px; min-height: 20px; }
        QPushButton:hover { background: #dfedf7; border-color: #8eb4cc; }
        QPushButton:pressed { background: #cfe3f1; }
        QPushButton:disabled { background: #e9edf1; color: #9aaab8; border-color: #d7e0e8; }
        QPushButton#primary { background: #1d6b94; color: white; border: none;
                              font-size: 14px; font-weight: 700; padding: 11px 15px; }
        QPushButton#primary:hover { background: #175a7e; }
        QPushButton#primary:pressed { background: #124b69; }
        QPushButton#primary:disabled { background: #a9c3d3; color: #f4f8fb; }
        QPushButton#danger { color: #9a342c; }
        QPushButton#danger:hover { background: #fbeceb; border-color: #dda19a; }
        QCheckBox { font-size: 11px; spacing: 5px; }
        QPlainTextEdit#log { background: #0c2030; color: #dbe8f2; border: 1px solid #274456;
            border-radius: 7px; padding: 9px; font-family: "Consolas", "Microsoft YaHei UI";
            font-size: 11px; selection-background-color: #2d6e92; selection-color: white; }
        QProgressBar { background: #eaf0f5; border: none; border-radius: 5px; height: 12px;
                       text-align: center; color: #22435a; font-size: 9px; }
        QProgressBar::chunk { background: #2d7fa8; border-radius: 5px; }
        QLabel#resultPath { color: #3c5c71; font-size: 10px; }
        QToolTip { background: #17384f; color: white; border: none; padding: 4px 6px; }
        """

    # -------------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(18, 16, 18, 16)
        outer.setSpacing(12)

        # Banner
        banner = QFrame()
        banner.setObjectName("banner")
        bl = QVBoxLayout(banner)
        bl.setContentsMargins(22, 14, 22, 14)
        bl.setSpacing(2)
        top = QHBoxLayout()
        title = QLabel("IRI S2S 气温工作台")
        title.setObjectName("appTitle")
        sub = QLabel("ECMWF CY49 · 2 m 气温  ·  下载 → 固定参数订正 → 制图")
        sub.setObjectName("appSub")
        badge = QLabel(f"单机版  v{__version__}")
        badge.setObjectName("appBadge")
        top.addWidget(title)
        top.addSpacing(12)
        left_col = QVBoxLayout()
        left_col.setSpacing(0)
        left_col.addWidget(sub)
        top.addLayout(left_col, 1)
        top.addWidget(badge, 0, Qt.AlignVCenter)
        bl.addLayout(top)
        outer.addWidget(banner)

        # Body
        body = QHBoxLayout()
        body.setSpacing(14)
        outer.addLayout(body, 1)

        # Left column inside a scroll area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFixedWidth(500)
        scroll.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        left = QWidget()
        left.setObjectName("leftPanel")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 6, 2)
        ll.setSpacing(8)
        scroll.setWidget(left)
        body.addWidget(scroll, 0)

        # ---- Account ---------------------------------------------------------
        grp = QGroupBox("① IRI 账号")
        fl = QFormLayout(grp)
        fl.setContentsMargins(2, 2, 2, 0)
        fl.setHorizontalSpacing(9)
        fl.setVerticalSpacing(6)
        self.email_edit = QLineEdit()
        self.email_edit.setPlaceholderText("IRI 注册邮箱")
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.Password)
        self.password_edit.setPlaceholderText("IRI 密码")
        self.show_password = QCheckBox("显示")
        self.show_password.toggled.connect(self._toggle_password)
        pw_row = QHBoxLayout()
        pw_row.setSpacing(6)
        pw_row.addWidget(self.password_edit, 1)
        pw_row.addWidget(self.show_password)
        fl.addRow("邮箱", self.email_edit)
        fl.addRow("密码", pw_row)
        self.save_cred_btn = QPushButton("保存账号")
        self.test_login_btn = QPushButton("验证登录")
        self.clear_cred_btn = QPushButton("清除记录")
        self.clear_cred_btn.setObjectName("danger")
        self.save_cred_btn.clicked.connect(self._save_credentials_now)
        self.test_login_btn.clicked.connect(self._start_login_test)
        self.clear_cred_btn.clicked.connect(self._clear_credentials_now)
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(self.save_cred_btn)
        row.addWidget(self.test_login_btn)
        row.addWidget(self.clear_cred_btn)
        fl.addRow(row)
        hint = QLabel("登录成功后会自动用 Windows 加密保存在本机，下次直接使用。")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        fl.addRow(hint)
        ll.addWidget(grp)

        # ---- Forecast / options --------------------------------------------
        grp2 = QGroupBox("② 预报与绘图选项")
        f2 = QFormLayout(grp2)
        f2.setContentsMargins(2, 2, 2, 0)
        f2.setHorizontalSpacing(9)
        f2.setVerticalSpacing(7)

        self.auto_date_check = QCheckBox("自动选最新可用")
        self.auto_date_check.setToolTip(
            "从当前 UTC 日期向前探测 IRI 最新可用起报日（最多 45 天）。\n"
            "取消勾选后可手选日期；若所选日期尚未发布，会匹配到更早的最近可用日。"
        )
        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setMinimumDate(QDate(2000, 1, 1))
        self.date_edit.setMaximumDate(QDate.currentDate())
        self.date_edit.setDate(QDate.currentDate())
        self.date_edit.setToolTip("手选的起报日期（UTC 口径）；IRI 若尚未发布该日，会向前匹配最近可用日。")
        self.auto_date_check.toggled.connect(self._on_auto_date_toggled)
        date_row = QHBoxLayout()
        date_row.setSpacing(8)
        date_row.addWidget(self.auto_date_check)
        date_row.addWidget(self.date_edit, 1)
        f2.addRow("起报日期", date_row)

        self.domain_combo = QComboBox()
        for key in ("china", "world"):
            self.domain_combo.addItem(DOMAIN_LABELS[key], key)
        self.domain_combo.setToolTip("下载范围只影响原始数据的经纬度范围；\n订正参数与制图模板固定使用中国区域。")
        f2.addRow("下载范围", self.domain_combo)

        self.members_combo = QComboBox()
        for key in ("all", "control"):
            self.members_combo.addItem(MEMBER_MODE_LABELS[key], key)
        f2.addRow("成员模式", self.members_combo)
        mem_hint = QLabel("101 成员 = 控制 + 100 扰动；仅控制只整理 member_0。")
        mem_hint.setObjectName("hint")
        mem_hint.setWordWrap(True)
        f2.addRow("", mem_hint)

        self.lead_preset = QComboBox()
        for label, values in LEAD_PRESETS:
            self.lead_preset.addItem(label, values)
        self.lead_preset.currentIndexChanged.connect(self._on_preset_changed)
        f2.addRow("绘图时效", self.lead_preset)
        lead_row = QHBoxLayout()
        lead_row.setSpacing(5)
        self.lead_start = QSpinBox()
        self.lead_end = QSpinBox()
        for sp in (self.lead_start, self.lead_end):
            sp.setRange(1, 46)
            sp.setPrefix("第 ")
            sp.setSuffix(" 天")
            sp.setValue(1)
        self.lead_start.valueChanged.connect(self._on_lead_spin_changed)
        self.lead_end.valueChanged.connect(self._on_lead_spin_changed)
        lead_row.addWidget(self.lead_start)
        lead_row.addWidget(QLabel("至"))
        lead_row.addWidget(self.lead_end)
        lead_row.addStretch(1)
        f2.addRow("", lead_row)
        lead_hint = QLabel("默认前两周。图 2 只画所选窗口，图 1 取窗口中控制预报平均。")
        lead_hint.setObjectName("hint")
        lead_hint.setWordWrap(True)
        f2.addRow("", lead_hint)
        ll.addWidget(grp2)

        # ---- Output & run ---------------------------------------------------
        grp3 = QGroupBox("③ 输出与运行")
        v3 = QVBoxLayout(grp3)
        v3.setContentsMargins(2, 2, 2, 0)
        v3.setSpacing(6)
        out_label = QLabel("输出目录")
        out_label.setObjectName("hint")
        v3.addWidget(out_label)
        out_row = QHBoxLayout()
        out_row.setSpacing(6)
        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText(str(default_output_root()))
        self.output_edit.setToolTip("所有运行按 起报日_成员模式 建立子目录；\n默认在应用目录的 outputs 下，也可选择任意可写目录。")
        self.browse_btn = QPushButton("浏览…")
        self.browse_btn.clicked.connect(self._browse_output)
        out_row.addWidget(self.output_edit, 1)
        out_row.addWidget(self.browse_btn)
        v3.addLayout(out_row)
        out_hint = QLabel("按 YYYYMMDD_101/ 或 YYYYMMDD_control/ 保存；有效原始文件自动复用。")
        out_hint.setObjectName("hint")
        out_hint.setWordWrap(True)
        v3.addWidget(out_hint)

        self.run_btn = QPushButton("一键运行（下载 → 订正 → 出图）")
        self.run_btn.setObjectName("primary")
        self.run_btn.setMinimumHeight(42)
        self.run_btn.clicked.connect(self._start_run_all)
        v3.addWidget(self.run_btn)

        row2 = QHBoxLayout()
        row2.setSpacing(6)
        self.download_btn = QPushButton("仅下载")
        self.preprocess_btn = QPushButton("仅预处理")
        self.plot_btn = QPushButton("仅出图")
        self.download_btn.setToolTip("只下载并校验原始 NetCDF；需要登录 IRI。")
        self.preprocess_btn.setToolTip("用已有原始 NetCDF 重新订正并生成 Excel；不联网。\n自动使用最近解析的起报日，或在手选日期时用所选日期。")
        self.plot_btn.setToolTip("用已有订正结果按上方「绘图时效」重新出图；不联网。")
        self.download_btn.clicked.connect(self._start_download_only)
        self.preprocess_btn.clicked.connect(self._start_preprocess_only)
        self.plot_btn.clicked.connect(self._start_plot_only)
        row2.addWidget(self.download_btn)
        row2.addWidget(self.preprocess_btn)
        row2.addWidget(self.plot_btn)
        v3.addLayout(row2)

        row3 = QHBoxLayout()
        row3.setSpacing(6)
        self.open_btn = QPushButton("打开输出目录")
        self.open_btn.clicked.connect(self._open_output)
        self.cancel_btn = QPushButton("取消当前任务")
        self.cancel_btn.setObjectName("danger")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel_job)
        row3.addWidget(self.open_btn)
        row3.addWidget(self.cancel_btn)
        v3.addLayout(row3)
        ll.addWidget(grp3)
        ll.addStretch(1)

        # ---- Right card: status + log --------------------------------------
        right = QFrame()
        right.setObjectName("rightCard")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(14, 13, 14, 13)
        rl.setSpacing(8)
        head = QHBoxLayout()
        log_title = QLabel("运行日志")
        log_title.setObjectName("sectionTitle")
        self.status_label = QLabel("就绪")
        head.addWidget(log_title)
        head.addStretch(1)
        head.addWidget(self.status_label, 0, Qt.AlignVCenter)
        rl.addLayout(head)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 1000)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        rl.addWidget(self.progress_bar)
        self.progress_note = QLabel("")
        self.progress_note.setObjectName("progressNote")
        self.progress_note.setMinimumHeight(17)
        rl.addWidget(self.progress_note)
        self.log_view = QPlainTextEdit()
        self.log_view.setObjectName("log")
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(3000)
        self.log_view.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        rl.addWidget(self.log_view, 1)
        self.result_label = QLabel("等待运行。完成后此处会显示本次起报日与输出位置。")
        self.result_label.setObjectName("resultPath")
        self.result_label.setWordWrap(True)
        self.result_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        rl.addWidget(self.result_label)
        foot = QLabel("提示：中国区域 101 成员原始下载约 24.5 MB/起报日，世界范围更大；下载中断后不会续传，已完成的文件自动复用。")
        foot.setObjectName("hint")
        foot.setWordWrap(True)
        rl.addWidget(foot)
        body.addWidget(right, 1)

        # keep references for enabling/disabling
        self._lockable = [
            self.email_edit, self.password_edit, self.show_password,
            self.save_cred_btn, self.test_login_btn, self.clear_cred_btn,
            self.auto_date_check, self.domain_combo, self.members_combo,
            self.lead_preset, self.lead_start, self.lead_end,
            self.output_edit, self.browse_btn, self.run_btn,
            self.download_btn, self.preprocess_btn, self.plot_btn,
        ]
        self._set_status("就绪", "idle")

    # ------------------------------------------------------------- load state
    def _load_state(self) -> None:
        s = self._settings
        idx = self.domain_combo.findData(s.get("domain", "china"))
        if idx >= 0:
            self.domain_combo.setCurrentIndex(idx)
        idx = self.members_combo.findData(s.get("member_mode", "all"))
        if idx >= 0:
            self.members_combo.setCurrentIndex(idx)
        self.output_edit.setText(str(s.get("output_root") or default_output_root()))
        auto = bool(s.get("auto_date", True))
        self.auto_date_check.setChecked(auto)
        self.date_edit.setEnabled(not auto)
        self.lead_start.blockSignals(True)
        self.lead_end.blockSignals(True)
        self.lead_start.setValue(int(s.get("lead_start", 1)))
        self.lead_end.setValue(int(s.get("lead_end", 14)))
        self.lead_start.blockSignals(False)
        self.lead_end.blockSignals(False)
        self._sync_preset_to_spins()
        stored = load_credentials()
        if stored:
            self.email_edit.setText(stored.get("email", ""))
            self.password_edit.setText(stored.get("password", ""))
            self._append_log("已载入本机保存的 IRI 账号。")
        self._append_log("欢迎使用 IRI S2S 工作台。填写账号 → 选择选项 → 一键运行。")
        self._append_log("默认绘图时效为前两周；下载和订正参数固定。")

    def _sync_preset_to_spins(self) -> None:
        start, end = self.lead_start.value(), self.lead_end.value()
        match = -1
        for i, (_, vals) in enumerate(LEAD_PRESETS):
            if vals == (start, end):
                match = i
                break
        if match < 0:
            match = len(LEAD_PRESETS) - 1
        self._lead_syncing = True
        self.lead_preset.blockSignals(True)
        self.lead_preset.setCurrentIndex(match)
        self.lead_preset.blockSignals(False)
        self._lead_syncing = False

    # ------------------------------------------------------------- UI signals
    def _toggle_password(self, checked: bool) -> None:
        self.password_edit.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)

    def _on_auto_date_toggled(self, checked: bool) -> None:
        if not self._busy:
            self.date_edit.setEnabled(not checked)

    def _on_preset_changed(self) -> None:
        if self._lead_syncing:
            return
        vals = self.lead_preset.currentData()
        if vals is not None:
            self._lead_syncing = True
            self.lead_start.blockSignals(True)
            self.lead_end.blockSignals(True)
            self.lead_start.setValue(int(vals[0]))
            self.lead_end.setValue(int(vals[1]))
            self.lead_start.blockSignals(False)
            self.lead_end.blockSignals(False)
            self._lead_syncing = False

    def _on_lead_spin_changed(self) -> None:
        if self._lead_syncing:
            return
        s, e = self.lead_start.value(), self.lead_end.value()
        if s > e:
            if self.sender() is self.lead_start:
                self.lead_end.setValue(s)
            else:
                self.lead_start.setValue(e)
            s, e = self.lead_start.value(), self.lead_end.value()
        match = -1
        for i, (_, vals) in enumerate(LEAD_PRESETS):
            if vals == (s, e):
                match = i
                break
        if match < 0:
            match = len(LEAD_PRESETS) - 1
        self._lead_syncing = True
        self.lead_preset.blockSignals(True)
        self.lead_preset.setCurrentIndex(match)
        self.lead_preset.blockSignals(False)
        self._lead_syncing = False

    # ----------------------------------------------------------- helper texts
    def _append_log(self, message: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        for line in str(message).splitlines() or [""]:
            self.log_view.appendPlainText(f"[{stamp}]  {line}")
        self.log_view.verticalScrollBar().setValue(self.log_view.verticalScrollBar().maximum())

    def _set_status(self, text: str, state: str) -> None:
        palette = {
            "idle": ("#e7eef5", "#345d78"),
            "busy": ("#e0f0fa", "#145e86"),
            "ok": ("#e3f2e8", "#1e6a43"),
            "error": ("#fbe8e6", "#a2332b"),
            "muted": ("#edf0f3", "#6d8090"),
        }
        bg, fg = palette.get(state, palette["idle"])
        self.status_label.setText(text)
        self.status_label.setStyleSheet(
            f"background:{bg}; color:{fg}; border-radius:10px; padding:3px 11px; "
            f"font-size:10px; font-weight:600;"
        )

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        for w in self._lockable:
            w.setEnabled(not busy)
        if not busy:
            self.date_edit.setEnabled(not self.auto_date_check.isChecked())
        else:
            self.date_edit.setEnabled(False)
        self.cancel_btn.setEnabled(busy)
        if busy:
            self.progress_bar.setRange(0, 0)
            self.progress_note.setText("")
        self._set_status("运行中…" if busy else "就绪", "busy" if busy else "idle")

    def _resolved_output_root(self) -> Path:
        text = self.output_edit.text().strip()
        if not text:
            text = str(default_output_root())
        p = Path(text).expanduser()
        if not p.is_absolute():
            p = APP_DIR / p
        return p.resolve()

    def _ui_date(self) -> dt.date:
        q = self.date_edit.date()
        return dt.date(q.year(), q.month(), q.day())

    def _collect_settings(self) -> dict:
        return {
            "output_root": str(self._resolved_output_root()),
            "domain": self.domain_combo.currentData() or "china",
            "member_mode": self.members_combo.currentData() or "all",
            "auto_date": bool(self.auto_date_check.isChecked()),
            "lead_start": int(self.lead_start.value()),
            "lead_end": int(self.lead_end.value()),
        }

    def _form_credentials(self) -> tuple[str, str]:
        return self.email_edit.text().strip(), self.password_edit.text()

    def _validate_and_persist_settings(self) -> Optional[dict]:
        settings = self._collect_settings()
        if settings["lead_start"] > settings["lead_end"]:
            QMessageBox.warning(self, "时效范围", "起始预报日不能晚于结束预报日。")
            return None
        if not (1 <= settings["lead_start"] <= settings["lead_end"] <= 46):
            QMessageBox.warning(self, "时效范围", "预报日必须在 1–46 天之间。")
            return None
        self.output_edit.setText(settings["output_root"])
        save_settings(settings)
        self._settings = settings
        return settings

    # ----------------------------------------------------------- account ops
    def _save_credentials_now(self) -> None:
        email, password = self._form_credentials()
        if not email or not password:
            QMessageBox.information(self, "保存账号", "请先填写 IRI 邮箱和密码。")
            return
        try:
            save_credentials(email, password)
        except Exception as exc:
            QMessageBox.warning(self, "保存失败", f"无法保存账号：{exc}")
            return
        self._append_log("账号已用 Windows 加密保存到本机。")
        self._set_status("已保存账号", "ok")

    def _clear_credentials_now(self) -> None:
        ans = QMessageBox.question(
            self, "清除已存账号",
            "清除已保存在本机的 IRI 账号？\n清除后当前输入框仍保留内容。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        try:
            clear_credentials()
        except Exception as exc:
            QMessageBox.warning(self, "清除失败", str(exc))
            return
        self._append_log("已清除本机保存的 IRI 账号。")
        self._set_status("已清除记录", "muted")

    def _save_after_login(self, email: str, password: str) -> None:
        """Called from a worker thread; emits log messages via signals."""
        try:
            save_credentials(email, password)
            self._signals.log.emit("账号已用 Windows 加密保存到本机，下次自动填入。")
        except Exception as exc:
            self._signals.log.emit(f"提示：账号未能保存（{exc}），不影响本次运行。")

    def _start_login_test(self) -> None:
        if self._busy:
            return
        email, password = self._form_credentials()
        if not email or not password:
            QMessageBox.information(self, "验证登录", "请先填写 IRI 邮箱和密码。")
            return
        self._append_log("开始验证 IRI 登录 …")

        def task(stop_event: threading.Event):
            client = IRIClient()
            client.login(email, password)
            self._save_after_login(email, password)
            return {"email": email}

        self._launch("login", task)

    # --------------------------------------------------------------- workflow
    def _launch(self, kind: str, task: Callable[[threading.Event], object]) -> None:
        if self._busy:
            return
        self._busy = True
        self._job = kind
        self._stop_event = threading.Event()
        self._set_busy(True)
        self._set_status("运行中…", "busy")
        self.progress_bar.setRange(0, 0)
        self.progress_note.setText("")

        def runner() -> None:
            try:
                result = task(self._stop_event)
                self._signals.finished.emit(kind, result)
            except Exception as exc:  # noqa: BLE001 — boundary of a thread
                cancelled = isinstance(exc, (IRIDownloadCancelled, KeyboardInterrupt)) or (
                    isinstance(exc, IRIError) and "取消" in str(exc)
                )
                message = str(exc) or exc.__class__.__name__
                try:
                    STATE_DIR.mkdir(parents=True, exist_ok=True)
                    (STATE_DIR / "last_error.log").write_text(
                        traceback.format_exc(), encoding="utf-8"
                    )
                except Exception:
                    pass
                self._signals.failed.emit(kind, message, cancelled)

        threading.Thread(target=runner, name=f"s2s-{kind}", daemon=True).start()

    def _start_run_all(self) -> None:
        if self._busy:
            return
        settings = self._validate_and_persist_settings()
        if settings is None:
            return
        email, password = self._form_credentials()
        if not email or not password:
            QMessageBox.information(self, "缺少账号", "请先填写 IRI 邮箱和密码。")
            return
        self._append_log("开始一键运行：下载 → 订正 → 出图。")
        self._append_log(f"起报日期：{'自动选择最新可用' if settings['auto_date'] else self._ui_date().isoformat()}；"
                         f"范围：{DOMAIN_LABELS[settings['domain']]}；成员：{MEMBER_MODE_LABELS[settings['member_mode']]}。")
        self._append_log(f"输出目录：{settings['output_root']}")
        selected_date = None if settings["auto_date"] else self._ui_date()

        def task(stop_event: threading.Event):
            client = IRIClient()
            self._signals.log.emit("[登录] 正在登录 IRI …")
            client.login(email, password)
            self._signals.log.emit("[登录] 成功。")
            self._save_after_login(email, password)
            result = run_all(
                client, Path(settings["output_root"]), settings["domain"], settings["member_mode"],
                auto_date=settings["auto_date"], selected_date=selected_date,
                lead_start=settings["lead_start"], lead_end=settings["lead_end"],
                log_cb=self._signals.log.emit, progress_cb=self._signals.progress.emit,
                stop_event=stop_event, stage_cb=self._signals.stage.emit,
            )
            return result

        self._launch("run", task)

    def _start_download_only(self) -> None:
        if self._busy:
            return
        settings = self._validate_and_persist_settings()
        if settings is None:
            return
        email, password = self._form_credentials()
        if not email or not password:
            QMessageBox.information(self, "缺少账号", "请先填写 IRI 邮箱和密码。")
            return
        self._append_log("开始仅下载（已存在的有效文件会自动复用）。")
        self._append_log(f"输出目录：{settings['output_root']}")
        selected_date = None if settings["auto_date"] else self._ui_date()

        def task(stop_event: threading.Event):
            client = IRIClient()
            self._signals.stage.emit("download")
            self._signals.log.emit("[登录] 正在登录 IRI …")
            client.login(email, password)
            self._signals.log.emit("[登录] 成功。")
            self._save_after_login(email, password)
            result = download_stage(
                client, Path(settings["output_root"]), settings["domain"], settings["member_mode"],
                auto_date=settings["auto_date"], selected_date=selected_date,
                log_cb=self._signals.log.emit, progress_cb=self._signals.progress.emit,
                stop_event=stop_event,
            )
            return result

        self._launch("download", task)

    def _stage_init_date(self, require_npz: bool) -> Optional[dt.date]:
        if not self.auto_date_check.isChecked():
            date = self._ui_date()
            self._append_log(f"阶段运行使用手选起报日：{date:%Y-%m-%d}")
            return date
        if self._last_init_date is not None:
            self._append_log(f"阶段运行沿用最近解析的起报日：{self._last_init_date:%Y-%m-%d}")
            return self._last_init_date
        out_root = self._resolved_output_root()
        mode = self.members_combo.currentData() or "all"
        found = latest_local_init_date(out_root, mode, require_npz=require_npz)
        if found is not None:
            self._append_log(f"使用输出目录中最近的本地运行：{found:%Y-%m-%d}")
            return found
        return None

    def _start_preprocess_only(self) -> None:
        if self._busy:
            return
        settings = self._validate_and_persist_settings()
        if settings is None:
            return
        date = self._stage_init_date(require_npz=False)
        if date is None:
            QMessageBox.information(
                self, "没有起报日",
                "输出目录中还没有可用的本地运行。\n请先点「一键运行」或「仅下载」，或取消自动日期后手选已有起报日。",
            )
            return
        self._append_log("开始仅预处理（不联网）：订正并生成 Excel 成员表。")

        def task(stop_event: threading.Event):
            self._signals.stage.emit("preprocess")
            return preprocess_stage(
                Path(settings["output_root"]), date, settings["domain"], settings["member_mode"],
                log_cb=self._signals.log.emit,
            )

        self._launch("preprocess", task)

    def _start_plot_only(self) -> None:
        if self._busy:
            return
        settings = self._validate_and_persist_settings()
        if settings is None:
            return
        date = self._stage_init_date(require_npz=True)
        if date is None:
            QMessageBox.information(
                self, "没有起报日",
                "输出目录中还没有包含订正结果（NPZ）的本地运行。\n请先完成一次「一键运行」或「仅预处理」。",
            )
            return
        self._append_log(f"开始仅出图：第 {settings['lead_start']}–{settings['lead_end']} 预报日。")

        def task(stop_event: threading.Event):
            self._signals.stage.emit("plot")
            return plot_stage(
                Path(settings["output_root"]), date, settings["member_mode"],
                settings["lead_start"], settings["lead_end"], domain=settings["domain"],
                log_cb=self._signals.log.emit,
            )

        self._launch("plot", task)

    def _cancel_job(self) -> None:
        if not self._busy or self._stop_event is None:
            return
        self._stop_event.set()
        self._append_log("已请求取消：当前数据块结束后停止；预处理/绘图阶段会在阶段结束时响应。")
        self.progress_note.setText("正在取消…")
        self._set_status("正在取消…", "busy")

    # -------------------------------------------------------------- callbacks
    def _on_progress(self, kind: str, got: object, total: object) -> None:
        if not self._busy:
            return
        try:
            got_n = int(got)
            total_n = int(total) if total is not None else None
        except (TypeError, ValueError):
            return
        if total_n is not None and total_n > 0:
            self.progress_bar.setRange(0, 1000)
            self.progress_bar.setValue(max(0, min(1000, int(got_n * 1000 / total_n))))
            self.progress_note.setText(
                f"下载 {kind}：{got_n / 1e6:.1f} / {total_n / 1e6:.1f} MB"
            )
        else:
            self.progress_bar.setRange(0, 0)
            self.progress_note.setText(f"下载 {kind}：已接收 {got_n / 1e6:.1f} MB")

    def _on_stage(self, stage: str) -> None:
        if not self._busy:
            return
        text = {
            "download": "正在下载 IRI 原始数据…",
            "preprocess": "正在订正并生成 Excel 成员表…",
            "plot": "正在绘制图件…",
        }.get(stage, "运行中…")
        self._set_status(text.rstrip("…"), "busy")
        self.progress_bar.setRange(0, 0)
        self.progress_note.setText("")

    def _on_finished(self, kind: str, result: object) -> None:
        self._busy = False
        self._set_busy(False)
        self.progress_bar.setRange(0, 1000)
        self.progress_bar.setValue(1000)
        self._last_result = result
        self._set_status("完成", "ok")
        try:
            if kind == "login":
                self._append_log("登录验证成功。")
                self.progress_note.setText("登录验证成功")
                self.result_label.setText("登录验证成功，账号可用于下载。")
                return
            if kind == "run":
                self._last_init_date = result["init_date"]
                p = result["paths"]
                self._append_log(f"完成：起报日 {result['init_date']:%Y-%m-%d}。")
                self._append_log(f"Excel 成员表：{result['preprocess']['xlsx_path']}")
                self._append_log(f"图件目录：{p.figures_dir}")
                self.progress_note.setText(f"完成 · 起报日 {result['init_date']:%Y-%m-%d}")
                self.result_label.setText(
                    f"最近一次运行：起报日 {result['init_date']:%Y-%m-%d}  ·  {p.run_dir}"
                )
            elif kind == "download":
                self._last_init_date = result["init_date"]
                p = result["paths"]
                self._append_log(f"下载完成：起报日 {result['init_date']:%Y-%m-%d}。")
                self.progress_note.setText(f"下载完成 · 起报日 {result['init_date']:%Y-%m-%d}")
                self.result_label.setText(f"最近一次运行：起报日 {result['init_date']:%Y-%m-%d}  ·  {p.raw_dir}")
            elif kind == "preprocess":
                p = result["paths"]
                self._last_init_date = p.init_date
                self._append_log(f"预处理完成：{p.init_date:%Y-%m-%d}。")
                self._append_log(f"Excel 成员表：{result['xlsx_path']}")
                self.progress_note.setText(f"预处理完成 · 起报日 {p.init_date:%Y-%m-%d}")
                self.result_label.setText(f"最近一次预处理：起报日 {p.init_date:%Y-%m-%d}  ·  {p.run_dir}")
            elif kind == "plot":
                p = result["paths"]
                self._last_init_date = p.init_date
                self._append_log(f"出图完成：{p.init_date:%Y-%m-%d}。")
                self._append_log(f"图件目录：{p.figures_dir}")
                self.progress_note.setText(f"出图完成 · 起报日 {p.init_date:%Y-%m-%d}")
                self.result_label.setText(f"最近一次出图：起报日 {p.init_date:%Y-%m-%d}  ·  {p.figures_dir}")
        except Exception as exc:  # keep the UI alive even if result display fails
            self._append_log(f"结果展示时出现问题：{exc}")

    def _on_failed(self, kind: str, message: str, cancelled: bool) -> None:
        self._busy = False
        self._set_busy(False)
        self.progress_bar.setRange(0, 1000)
        self.progress_bar.setValue(0)
        self.progress_note.setText("")
        if cancelled:
            self._set_status("已取消", "muted")
            self._append_log("任务已取消。已下载完成的文件会保留，下次自动复用。")
            self.result_label.setText("任务已取消。")
            return
        self._set_status("未完成", "error")
        self._append_log(f"失败：{message}")
        self.progress_note.setText("任务失败，详见日志")
        QMessageBox.warning(
            self, "运行未完成",
            f"{message}\n\n完成后可在同一窗口重试；详细日志已显示在右侧。",
        )

    # ----------------------------------------------------------- file dialogs
    def _browse_output(self) -> None:
        start = str(self._resolved_output_root())
        chosen = QFileDialog.getExistingDirectory(self, "选择输出目录", start)
        if chosen:
            self.output_edit.setText(str(Path(chosen).resolve()))

    def _open_output(self) -> None:
        folder = self._resolved_output_root()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if os.name == "nt":
                os.startfile(str(folder))  # type: ignore[attr-defined]
            else:
                QMessageBox.information(self, "输出目录", str(folder))
        except Exception as exc:
            QMessageBox.warning(self, "打开失败", f"无法打开输出目录：{exc}")

    # ------------------------------------------------------------------- close
    def closeEvent(self, event) -> None:  # noqa: N802 — Qt API name
        if self._busy:
            ans = QMessageBox.question(
                self, "任务进行中",
                "已有任务正在运行。确定退出？未完成的下载会保留已有部分。",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
            if ans != QMessageBox.Yes:
                event.ignore()
                return
            if self._stop_event is not None:
                self._stop_event.set()
        try:
            self._validate_and_persist_settings()
        except Exception:
            pass
        event.accept()


def main(argv: Optional[list[str]] = None) -> int:
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "IRI.S2S.Workbench.1"
            )
        except Exception:
            pass
    app = QApplication(sys.argv if argv is None else argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("IRI S2S Workbench")
    app.setStyle("Fusion")
    font = QFont("Microsoft YaHei UI", 10)
    app.setFont(font)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
