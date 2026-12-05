# -*- coding: utf-8 -*-
"""验证时钟/天气静止态停帧、多事件唤醒与按进程区分的原生崩溃日志。"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from PySide6 import QtCore, QtWidgets

from wisland.core import diagnostics
from wisland.ui.island import Island


class _DummyHomePage(QtWidgets.QWidget):
    key = "home"
    title = "首页"
    glyph = "H"
    island = None

    def preferred_panel_width(self):
        return 419

    def preferred_panel_height(self):
        return 176

    def preferred_height(self):
        return 140

    def on_show(self):
        pass

    def on_hide(self):
        pass


def _ensure_qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)


def _drain_frames(app, island: Island, max_s: float = 2.2):
    deadline = time.monotonic() + max_s
    while island.timer.isActive() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.015)


def test_clock_weather_idle_stops_timer_and_wakes_on_events():
    app = _ensure_qapp()
    island = Island([_DummyHomePage()])
    try:
        island.compact.set_view("clock")
        island.compact.weather = ("\u2600", "19°", None, "01d")
        island.compact._view_t = time.monotonic() - 5.0
        island.compact._mode_t = time.monotonic() - 5.0
        for s in (
            island.sw,
            island.sh,
            island.along,
            island.gap,
            island.content_a,
            island.compact_a,
            island.neck_s,
            island._spot_a,
            island.poke,
            island._neck_detach_sp,
        ):
            s.snap(s.target)
        island._bd_prev = None
        island._collapse_snap = None
        island._kick()
        _drain_frames(app, island, max_s=2.0)

        # 1) 时钟/天气静止态下，帧循环确实停止
        assert not island.timer.isActive()
        assert island._minute_timer.isActive()

        # 2) 分钟边界触发时能够立刻唤醒重绘并再次回到静止停帧
        island._on_minute_tick()
        assert island.timer.isActive()
        _drain_frames(app, island, max_s=1.5)
        assert not island.timer.isActive()

        # 3) 背景变化时能够唤醒（即使 backdrop 仅在 _bd_prev 淡入阶段也会运行并停帧）
        island._on_backdrop(True)
        assert island.timer.isActive()
        _drain_frames(app, island, max_s=1.5)
        assert not island.timer.isActive()

        # 4) 通知横幅到来时立刻唤醒并保持动画，清除后回到时钟静止停帧
        island.activity({"type": "notify", "title": "QQ", "sub": "你好"}, 0.4)
        assert island.timer.isActive()
        island.compact.clear_activity("notify")
        island.compact._mode_t = time.monotonic() - 5.0
        _drain_frames(app, island, max_s=2.0)
        assert not island.timer.isActive()

        # 5) 切换到小表情（pet）时保持原有持续帧行为不变
        island.compact.set_view("pet")
        island._kick()
        app.processEvents()
        assert island._needs_frames() is True
        assert island.timer.isActive()
    finally:
        island.close()
        island.deleteLater()
        app.processEvents()


def test_per_process_native_fault_log_has_header_and_prunes(tmp_path: Path):
    orig_state = dict(diagnostics._CRASH_STATE)
    diagnostics._CRASH_STATE.update({
        "installed": False,
        "fault_fp": None,
        "fault_path": None,
        "fault_header_bytes": 0,
    })
    try:
        # 预置 5 份包含真实故障堆栈的旧日志 + 1 份仅含启动头的活跃占位文件
        header_only = tmp_path / "crash-native-20261129-235959-99999.log"
        header_only.write_text(
            f"=== {diagnostics.DISPLAY_NAME} {diagnostics.APP_VERSION_TAG} Native Fault Log ===\n"
            "Started: 2026-11-29 23:59:59\n"
            "PID: 99999\n"
            "Frozen: True\n"
            "----------------------------------------\n",
            encoding="utf-8",
        )
        os.utime(header_only, (2000, 2000))

        fault_files = []
        for i in range(5):
            p = tmp_path / f"crash-native-2026110{i}-00000{i}-1{i}.log"
            p.write_text(
                f"=== {diagnostics.DISPLAY_NAME} {diagnostics.APP_VERSION_TAG} Native Fault Log ===\n"
                f"Started: 2026-11-0{i} 00:00:0{i}\nPID: 1{i}\n----------------------------------------\n"
                "Fatal Python error: Segmentation fault\n",
                encoding="utf-8",
            )
            os.utime(p, (1000 + i, 1000 + i))
            fault_files.append(p)

        # 预置 7 份旧 Python 崩溃日志与 1 份旧版单文件 crash-native.log，启动时应分别清理至 5 份与移除旧单文件
        legacy_native = tmp_path / "crash-native.log"
        legacy_native.write_text("legacy native fault", encoding="utf-8")
        py_crashes = []
        for i in range(7):
            cp = tmp_path / f"crash-2026110{i}-00000{i}.log"
            cp.write_text(f"py crash {i}", encoding="utf-8")
            os.utime(cp, (1000 + i, 1000 + i))
            py_crashes.append(cp)

        log_path = tmp_path / "wisland.log"
        diagnostics.setup_crash_logging(tmp_path, log_path)
        assert not legacy_native.exists()
        assert sum(1 for cp in py_crashes if cp.is_file()) == 5
        assert not py_crashes[0].exists() and not py_crashes[1].exists()
        assert all(cp.is_file() for cp in py_crashes[2:])
        fp_path = diagnostics._CRASH_STATE["fault_path"]
        assert isinstance(fp_path, Path) and fp_path.is_file()
        assert f"-{os.getpid()}.log" in fp_path.name

        # 活跃占位文件不得挤占 5 份真实故障记录的保留名额，也不得误删另一活跃占位文件
        assert header_only.is_file()
        for p in fault_files:
            assert p.is_file()

        txt = fp_path.read_text(encoding="utf-8")
        assert f"PID: {os.getpid()}" in txt
        assert "Started:" in txt
        assert diagnostics.APP_VERSION_TAG in txt

        # 正常退出清理无崩溃堆栈的占位文件后，5 份故障记录依然完整
        diagnostics._cleanup_clean_native_fault_log()
        assert not fp_path.exists()
        for p in fault_files:
            assert p.is_file()
    finally:
        diagnostics._cleanup_clean_native_fault_log()
        diagnostics._CRASH_STATE.update(orig_state)
