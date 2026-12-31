# -*- coding: utf-8 -*-
"""灵动岛拆出子模块（win32_hooks / island_overlays）的单元测试与向后兼容校验。"""
from __future__ import annotations

from wisland.ui import island as island_mod
from wisland.ui.island_overlays import BlankDoubleClick, LifeReminderBanner, Veil
from wisland.ui.win32_hooks import MOD, MOD_NOREPEAT, RightClickHook, parse_hotkey


def test_parse_hotkey_variants_and_reexport():
    assert parse_hotkey("Ctrl+Alt+I") == (MOD["ctrl"] | MOD["alt"] | MOD_NOREPEAT, ord("I"))
    assert parse_hotkey("Shift+F10") == (MOD["shift"] | MOD_NOREPEAT, 0x70 + 9)
    assert parse_hotkey("Win+Space") == (MOD["win"] | MOD_NOREPEAT, 0x20)
    assert parse_hotkey("") is None
    assert parse_hotkey("Ctrl+Alt") is None

    assert island_mod.parse_hotkey is parse_hotkey
    assert island_mod._RightClickHook is RightClickHook
    assert island_mod._Veil is Veil
    assert island_mod._BlankDoubleClick is BlankDoubleClick
    assert island_mod._LifeReminderBanner is LifeReminderBanner


def test_life_reminder_banner_signals_and_close_hit():
    from PySide6 import QtCore, QtGui, QtWidgets

    _app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    banner = LifeReminderBanner()
    banner.resize(395, 40)
    banner.set_reminder({"kind": "water", "title": "该喝水了", "sub": "今日 500/2000 ml"})

    clicked: list[str] = []
    dismissed: list[bool] = []
    banner.clicked_kind.connect(clicked.append)
    banner.dismissed.connect(lambda: dismissed.append(True))

    # 点击主体触发 clicked_kind
    ev_body = QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseButtonRelease,
        QtCore.QPointF(80.0, 20.0),
        QtCore.QPointF(80.0, 20.0),
        QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.KeyboardModifier.NoModifier,
    )
    banner.mouseReleaseEvent(ev_body)
    assert clicked == ["water"]
    assert dismissed == []

    # 点击关闭按钮区域触发 dismissed
    cr = banner._close_rect().center()
    ev_close = QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseButtonRelease,
        cr,
        cr,
        QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.KeyboardModifier.NoModifier,
    )
    banner.mouseReleaseEvent(ev_close)
    assert dismissed == [True]


def test_backdrop_thread_blocks_when_want_is_none(monkeypatch):
    from PySide6 import QtWidgets
    from wisland.ui.glass import Backdrop

    _app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    bd = Backdrop()
    wait_timeouts = []

    def fake_wait(timeout=None):
        wait_timeouts.append(timeout)
        bd._stop = True
        return True

    monkeypatch.setattr(bd._wake, "wait", fake_wait)
    bd._run()
    assert wait_timeouts == [None]

    bd._want = (None, (0, 0, 10, 10))
    bd.pause()
    assert bd._want is None


def test_expanded_spotlight_and_constellation_all_skins():
    from PySide6 import QtCore, QtGui, QtWidgets
    from wisland.ui.island import Island
    from wisland.ui.pages.base import Page
    from wisland.ui.theme import PALETTES, theme
    from wisland.ui.widgets import Card

    _app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    required_keys = (
        "spot_tech",
        "spot_pulse",
        "spot_alpha",
        "spot_card_supp",
        "spot_surface",
        "spot_card_fill",
        "spot_card_border",
        "spot_rim",
    )
    for skin_name, pal in PALETTES.items():
        for k in required_keys:
            assert k in pal, f"{skin_name} missing {k}"

    pg = Page()
    pg.key, pg.title, pg.panel_width, pg.panel_height = "home", "主页", 419, 140
    card = Card(pg, radius=14, alpha=1.0)
    card.setGeometry(12, 36, 395, 76)

    isl = Island([pg])
    try:
        isl.expanded = True
        w, h = isl.target_size()
        isl.sw.snap(w)
        isl.sh.snap(h)
        isl._update_geometry(force=True)
        isl._spot_pos = isl.body.center()
        isl._spot_target = isl.body.center()
        isl._spot_a.snap(1.0)

        old_mode = theme.mode
        try:
            for skin_name in PALETTES:
                theme.set_mode(skin_name)
                canvas = QtGui.QImage(isl.width(), isl.height(), QtGui.QImage.Format.Format_ARGB32_Premultiplied)
                canvas.fill(QtCore.Qt.GlobalColor.transparent)
                isl.render(canvas)

                card_img = QtGui.QImage(card.width(), card.height(), QtGui.QImage.Format.Format_ARGB32_Premultiplied)
                card_img.fill(QtCore.Qt.GlobalColor.transparent)
                p = QtGui.QPainter(card_img)
                isl.paint_card_spotlight(p, card, QtCore.QRectF(card.rect()), card.radius, theme)
                p.end()
        finally:
            theme.set_mode(old_mode)

        isl.collapse(force=True)
        assert isl._spot_a.x == 0.0
    finally:
        isl.close()


def test_spotlight_nested_card_skip_and_transition_sync():
    from PySide6 import QtCore, QtGui, QtWidgets
    from wisland.ui.island import Island
    from wisland.ui.pages.base import Page
    from wisland.ui.theme import theme
    from wisland.ui.widgets import Card

    _app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    pg = Page()
    pg.key, pg.title, pg.panel_width, pg.panel_height = "tools", "工具", 419, 140
    outer_card = Card(pg, radius=14, alpha=1.0)
    outer_card.setGeometry(12, 36, 395, 76)
    inner_card = Card(outer_card, radius=10, alpha=0.55)
    inner_card.setGeometry(2, 1, 391, 74)

    isl = Island([pg])
    try:
        isl.expanded = True
        w, h = isl.target_size()
        isl.sw.snap(w)
        isl.sh.snap(h)
        isl._update_geometry(force=True)
        isl._spot_pos = isl.body.center()
        isl._spot_target = isl.body.center()
        isl._spot_a.snap(1.0)

        # 内容已显现但 content_a 为 0 时，有效聚光透明度应同步为 0（防展开初段闪烁）
        isl.content.show()
        isl.content_a.snap(0.0)
        assert isl._effective_spot_alpha() == 0.0
        isl.content_a.snap(1.0)
        assert isl._effective_spot_alpha() == 1.0

        # 嵌套在 outer_card 内的 inner_card 应跳过重复聚光描边
        inner_img = QtGui.QImage(inner_card.width(), inner_card.height(), QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        inner_img.fill(QtCore.Qt.GlobalColor.transparent)
        p = QtGui.QPainter(inner_img)
        isl.paint_card_spotlight(p, inner_card, QtCore.QRectF(inner_card.rect()), inner_card.radius, theme)
        p.end()
        assert inner_img.pixelColor(0, 0).alpha() == 0
    finally:
        isl.close()


def test_spotlight_constellation_keeps_its_phase_between_frames(monkeypatch):
    from types import SimpleNamespace

    from PySide6 import QtCore, QtGui, QtWidgets
    from wisland.ui.pages.base import Page
    from wisland.ui.theme import Theme

    _app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    pg = Page()
    pg.key, pg.title, pg.panel_width, pg.panel_height = "home", "主页", 419, 140
    isl = island_mod.Island([pg])
    try:
        isl.expanded = True
        w, h = isl.target_size()
        isl.sw.snap(w)
        isl.sh.snap(h)
        isl.content.show()
        isl.content_a.snap(1.0)
        isl.compact_a.snap(0.0)
        isl.neck_s.snap(1.0)
        isl._update_geometry(force=True)
        isl._spot_pos = isl.body.center()
        isl._spot_target = isl.body.center()
        isl._spot_a.snap(1.0)
        isl.timer.stop()
        now = isl._last + 2.0
        monkeypatch.setattr(
            island_mod, "time", SimpleNamespace(perf_counter=lambda: now, monotonic=lambda: now)
        )
        skin = Theme("classic")

        def paint_stars():
            img = QtGui.QImage(isl.size(), QtGui.QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(QtCore.Qt.GlobalColor.transparent)
            p = QtGui.QPainter(img)
            isl._paint_constellation(p, isl.body, skin)
            p.end()
            return img

        isl._spot_last_move = now - 2.0
        assert not isl._needs_frames()
        idle_image = paint_stars()
        now += 3.0
        assert paint_stars() == idle_image
        isl._tick()
        assert paint_stars() == idle_image

        isl._spot_last_move = now
        now += 0.03
        isl._tick()
        assert paint_stars() != idle_image
    finally:
        isl.close()


def test_spotlight_settings_config_and_general_page():
    from PySide6 import QtWidgets
    from wisland.core.config import ConfigDraft, cfg, validate_config
    from wisland.ui.settings.general import GeneralSettingsPage

    _app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    ok, errs, merged = validate_config({
        "island": {
            "spotlight_enabled": False,
            "spotlight_style": "soft",
            "spotlight_radius": 180,
        }
    }, strict=True)
    assert ok, errs
    assert merged["island"]["spotlight_enabled"] is False
    assert merged["island"]["spotlight_style"] == "soft"
    assert merged["island"]["spotlight_radius"] == 180

    bad_ok, bad_errs, _ = validate_config({
        "island": {
            "spotlight_style": "invalid_style",
            "spotlight_radius": 500,
        }
    }, strict=True)
    assert not bad_ok
    assert len(bad_errs) >= 2

    draft = cfg.create_draft()
    pg = GeneralSettingsPage()
    pg.ensure_built()
    pg.load_from_draft(draft)
    assert pg.sw_spotlight.isChecked() is True
    assert pg.cb_spotlight_style.current_value() == "constellation"
    assert pg.sp_spotlight_radius.value() == 155

    pg.sw_spotlight.setChecked(False)
    pg.cb_spotlight_style.set_value("soft")
    pg.sp_spotlight_radius.setValue(140)
    pg.save_to_draft(draft)
    assert draft.get("island.spotlight_enabled") is False
    assert draft.get("island.spotlight_style") == "soft"
    assert draft.get("island.spotlight_radius") == 140


def test_settings_window_lazy_init_preserves_theme_and_spotlight(tmp_path):
    """回归：SettingsWindow 初始化懒加载常规页时，不得将已保存的岛体皮肤重置为 auto 或将聚光灯开关洗回 False。"""
    from PySide6 import QtWidgets
    from wisland.core.config import Config
    from wisland.ui.settings.general import GeneralSettingsPage
    from wisland.ui.settings_window import SettingsWindow

    _app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    cfg_path = tmp_path / "config.json"
    custom_cfg = Config(cfg_path)
    custom_cfg.set("island.theme", "dark", save=False)
    custom_cfg.set("island.spotlight_enabled", True, save=False)
    custom_cfg.set("island.spotlight_style", "soft", save=False)
    custom_cfg.set("island.spotlight_radius", 200, save=True)

    win = SettingsWindow(ctx=None, config_obj=custom_cfg, initial_category="general")
    try:
        gen_pg = next(pg for pg in win.leaf_pages if isinstance(pg, GeneralSettingsPage))
        assert gen_pg.cb_theme.current_value() == "dark"
        assert gen_pg.sw_spotlight.isChecked() is True
        assert gen_pg.cb_spotlight_style.current_value() == "soft"
        assert gen_pg.sp_spotlight_radius.value() == 200
        assert win.is_dirty() is False

        # 切换到其他分类修改设置并保存后，常规页的皮肤与聚光灯配置依然完整保留在磁盘上
        win.switch_category("weather")
        win.draft.set("weather.interval_min", 30)
        assert win.save_settings() is True

        reloaded = Config(cfg_path)
        assert reloaded.get("island.theme") == "dark"
        assert reloaded.get("island.spotlight_enabled") is True
        assert reloaded.get("island.spotlight_style") == "soft"
        assert reloaded.get("island.spotlight_radius") == 200
    finally:
        win.close()
        win.deleteLater()


def test_subtitle_compact_dimensions_sub_idle_suppresses_media_and_side_drag_clamp():
    """回归：500×46 紧凑字幕尺寸、无台词 7s 后缩回 116×34 聆听待命窄胶囊（压制视频播放态）、以及拖拽边界夹紧与横转竖防方形。"""
    import time
    from PySide6 import QtCore, QtWidgets
    from wisland.ui.compact import H_SUB, H_SUB_WAIT, SUB_HOLD_S, W_SUB_WAIT, W_TEXT
    from wisland.ui.island import Island

    _app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    class _DummyPage(QtWidgets.QWidget):
        key = "home"
        title = "首页"
        glyph = "H"
        island = None

        def preferred_panel_width(self):
            return 419

        def preferred_panel_height(self):
            return 140

        def preferred_height(self):
            return 100

        def on_show(self):
            pass

        def on_hide(self):
            pass

    isl = Island([_DummyPage()])
    try:
        c = isl.compact
        c.set_edge("top")
        c.badges = {}
        # 模拟后台正在播放视频
        c.set_media({"has_session": True, "playing": True, "title": "测试日语视频", "artist": "Bilibili"})
        c.set_view("music")
        assert c.mode() == "media"

        # 开启实时聆听但尚无台词：立即进入安静的 sub_idle 窄胶囊，压制 media 播放态
        c.set_sub_running(True, bilingual=True)
        assert c.layout_state() == ("horizontal", "sub_idle")
        assert c.size_hint() == (float(W_SUB_WAIT), float(H_SUB_WAIT))

        # 出现双语字幕：固定为 500×46
        c.set_sub("おはようございます", "早上好")
        assert c.layout_state() == ("horizontal", "subtitle")
        assert c.size_hint() == (float(W_TEXT), float(H_SUB)) == (500.0, 46.0)

        # 超过 SUB_HOLD_S 无新台词：缩回 sub_idle 窄胶囊，不跳回 media 视频标题条
        c.sub_t = time.monotonic() - (SUB_HOLD_S + 0.5)
        assert c.layout_state() == ("horizontal", "sub_idle")
        assert c.size_hint() == (float(W_SUB_WAIT), float(H_SUB_WAIT))

        # 关闭聆听后恢复原 media 视图
        c.set_sub_running(False)
        assert c.mode() == "media"

        # 单屏右边缘拖拽夹紧：不允许横向胶囊大半截捅出屏幕右边界
        R = isl._avail()
        isl.sw.snap(500.0)
        isl.sh.snap(46.0)
        clamped = isl._clamp_drag_center(QtCore.QPointF(R.right() + 120.0, R.top() + 40.0), QtCore.QPoint(int(R.right()) - 2, int(R.top()) + 40))
        assert clamped.x() <= R.right() - 250.0 + 4.5
        assert isl._is_orthogonal_drag_edge("right", 500.0, 46.0) is True
    finally:
        isl.close()


def test_settings_reopen_resets_to_general_and_page_gear_routes_context(tmp_path):
    """回归：设置窗口关闭后从通用入口重开固定回第一页常规，各页面右上角齿轮直达对应设置页，且隐藏期间不受后台时间戳干扰正常回收。"""
    from types import SimpleNamespace
    from PySide6 import QtTest, QtWidgets
    from wisland.core.config import Config
    from wisland.ui.header import PageHeader
    from wisland.ui.settings_window import SettingsWindow

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    orig_inst = SettingsWindow._instance
    SettingsWindow._instance = None
    try:
        c = Config(tmp_path / "sw_cfg.json")
        win = SettingsWindow(ctx=None, config_obj=c, initial_category="quota")
        SettingsWindow._instance = win
        win._idle_release_ms = 5000
        win.show()
        app.processEvents()
        assert win.stack.currentWidget().key == "ai_content"

        # 1) 关闭窗口（未过 20s 回收期）后从通用入口 (category=None) 重开：必须重置回第一页 appearance (general)
        win.close()
        app.processEvents()
        assert not win.isVisible()
        win2 = SettingsWindow.open_instance(ctx=None, category=None)
        app.processEvents()
        assert win2 is win
        assert win.stack.currentWidget().key == "appearance"

        # 2) PageHeader 齿轮根据父页面 key 精准路由到对应设置分类（含 MailPage 嵌套视图中的双 PageHeader）
        routed: list[str | None] = []
        ctx = SimpleNamespace(open_settings=lambda cat=None: routed.append(cat))
        for page_key, expect_cat in (("home", None), ("weather", "weather"), ("trans", "subtitles"), ("tools", "tools")):
            parent_pg = QtWidgets.QWidget()
            parent_pg.key = page_key  # type: ignore[attr-defined]
            hdr = PageHeader(ctx, parent=parent_pg)
            hdr._open_settings()
            assert routed[-1] == expect_cat
            parent_pg.deleteLater()

        mail_owner = QtWidgets.QWidget()
        mail_owner.key = "mail"  # type: ignore[attr-defined]
        nested_view = QtWidgets.QWidget(mail_owner)
        nested_hdr = PageHeader(ctx, parent=nested_view)
        nested_hdr._open_settings()
        assert routed[-1] == "mail_accounts"
        mail_owner.deleteLater()

        # 3) 旧配置中残留的 battery 页面与顶层配置在加载时自动剥离且回退 last_tab
        legacy_p = tmp_path / "legacy_bat.json"
        legacy_p.write_text(
            '{"pages":{"order":["home","battery","mail"],"visible":{"home":true,"battery":true,"mail":true}},'
            '"island":{"last_tab":"battery"},"battery":{"enabled":true}}',
            encoding="utf-8",
        )
        legacy_c = Config(legacy_p)
        assert "battery" not in legacy_c.get("pages.order")
        assert "battery" not in legacy_c.get("pages.visible")
        assert legacy_c.get("battery") is None
        assert legacy_c.get("island.last_tab") == "home"

        # 3) 关闭后即使后台修改了 draft/config（模拟自动刷新时间戳），到期后依然正常回收释放实例
        win._idle_release_ms = 30
        win.close()
        app.processEvents()
        win.draft.set("weather.interval_min", 99)
        QtTest.QTest.qWait(80)
        app.processEvents()
        assert SettingsWindow._instance is None
    finally:
        if SettingsWindow._instance is not None:
            SettingsWindow._instance.close()
            SettingsWindow._instance.deleteLater()
        SettingsWindow._instance = orig_inst


def test_island_drag_survives_uipi_async_key_blocked(monkeypatch):
    """回归：前台为管理员权限窗口时 GetAsyncKeyState(0x01) 被 UIPI 屏蔽返回 0，grabMouse 期间仍保持拖拽不秒断，直到左键释放。"""
    from PySide6 import QtCore, QtGui, QtWidgets
    from wisland.ui import island as island_mod
    from wisland.ui.island import Island
    from wisland.ui.pages.base import Page

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    class _StubPage(Page):
        key, glyph, title, height, panel_width, panel_height = "home", "h", "首页", 120, 419, 140

    isl = Island(pages=[_StubPage(None)])
    isl.show()
    app.processEvents()
    try:
        # 模拟 UIPI 屏蔽 GetAsyncKeyState(0x01) 返回 0，且窗口已 grabMouse()
        monkeypatch.setattr(island_mod.user32, "GetAsyncKeyState", lambda vk: 0)
        monkeypatch.setattr(QtWidgets.QWidget, "mouseGrabber", staticmethod(lambda: isl))

        start_pt = isl.body.center().toPoint() + isl._win_origin
        isl.begin_drag(start_pt)
        assert isl.mode == "drag"
        assert isl._drag_grabbed is True

        # _tick 运行时虽然 GetAsyncKeyState 返回 0，但因处于 grabMouse 状态，绝不误判松手
        isl._tick()
        assert isl.mode == "drag"

        # 真实收到左键 mouseReleaseEvent 时正常结束拖拽并释放抓手
        rel = QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseButtonRelease,
            isl.body.center(),
            QtCore.QPointF(start_pt),
            QtCore.Qt.MouseButton.LeftButton,
            QtCore.Qt.MouseButton.NoButton,
            QtCore.Qt.KeyboardModifier.NoModifier,
        )
        isl.mouseReleaseEvent(rel)
        assert isl.mode in ("snap", "anchored")
        assert isl._drag_grabbed is False
    finally:
        isl.close()
