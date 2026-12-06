# -*- coding: utf-8 -*-
"""页面与导航设置页：对注册表中真实存在的页面（主页、邮箱、天气、实时字幕、工具、生活）进行拖拽/按键自由排序与显示开关控制。"""
from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

from ...core.config import ConfigDraft
from ..theme import G, W, bind_theme_context, icon_font, settings_theme, ui_font
from ..widgets import Card, IconButton, Switch, hbox, painter, vbox
from .base import SettingsPage

Qt = QtCore.Qt

# 真实已注册页面的默认元数据（当独立测试无 ctx.registry 时使用）
_FALLBACK_META = [
    ("home", G.HOME, "主页"),
    ("mail", G.MAIL, "邮箱"),
    ("quota", G.CPU, "AI 额度"),
    ("weather", G.SUN, "天气"),
    ("trans", G.LIVE, "实时字幕"),
    ("tools", G.CLIP, "工具"),
    ("life", G.CHECK, "生活"),
]


class _DragHandle(QtWidgets.QWidget):
    """左侧拖拽手柄图标（六点网格 ⋮⋮）。"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self._active = False
        self.setFixedSize(22, 32)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_active(self, on: bool):
        on = bool(on)
        if self._active != on:
            self._active = on
            self.update()

    def paintEvent(self, e):
        p = painter(self)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(settings_theme.on_color() if self._active else settings_theme.text3(0.85))
        r = 1.75 if self._active else 1.5
        cx, cy = self.width() / 2.0, self.height() / 2.0
        for dx in (-3.0, 3.0):
            for dy in (-6.0, 0.0, 6.0):
                p.drawEllipse(QtCore.QPointF(cx + dx, cy + dy), r, r)


class _PageItemRow(Card):
    """单行页面排序卡片：拖拽手柄 + 图标 + 名称 + 上移 + 下移 + 显示开关。支持跟手浮动拖拽与键盘上下键移动。"""
    move_requested = QtCore.Signal(str, int)                 # (key, delta: -1 or +1)
    drag_started = QtCore.Signal(str, int)                   # (key, grab_offset_y)
    drag_moved = QtCore.Signal(str, int)                     # (key, container_y)
    drag_finished = QtCore.Signal(str, bool)                 # (key, canceled)
    visibility_toggled = QtCore.Signal(str, bool)

    def __init__(self, key: str, glyph: str, title: str, visible: bool = True, parent=None):
        super().__init__(parent, radius=14, alpha=1.0)
        self.key = key
        self.glyph = glyph
        self.title = title
        self._dragging = False
        self._settling = False
        self._press_local: QtCore.QPoint | None = None
        self._grab_offset_y: int = 0
        self.setMinimumHeight(60)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

        self.handle = _DragHandle(self)

        self.icon_lbl = QtWidgets.QLabel(glyph, self)
        self.icon_lbl.setFont(icon_font(16))
        self.icon_lbl.setFixedSize(28, 28)
        self.icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self.title_lbl = QtWidgets.QLabel(title, self)
        self.title_lbl.setFont(ui_font(13.5, W.DemiBold))
        self.title_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self.btn_up = IconButton(G.UP, size=30, icon_px=13, tip="上移（快捷键：↑）", parent=self)
        self.btn_down = IconButton(G.DOWN, size=30, icon_px=13, tip="下移（快捷键：↓）", parent=self)
        self.sw_vis = Switch(checked=visible, parent=self)
        self.sw_vis.setToolTip("显示 / 隐藏该页面")

        self.btn_up.clicked.connect(lambda: self.move_requested.emit(self.key, -1))
        self.btn_down.clicked.connect(lambda: self.move_requested.emit(self.key, 1))
        self.sw_vis.toggled.connect(lambda on: self.visibility_toggled.emit(self.key, on))

        self.setLayout(hbox(
            self.handle,
            self.icon_lbl,
            (self.title_lbl, 1),
            self.btn_up,
            self.btn_down,
            8,
            self.sw_vis,
            spacing=8,
            margins=(14, 12, 16, 12),
        ))
        settings_theme.changed.connect(self._style_labels)
        self._style_labels()

    def _style_labels(self):
        tc = settings_theme.qss_color(settings_theme.text())
        ic = settings_theme.qss_color(settings_theme.on_color())
        self.title_lbl.setStyleSheet(f"QLabel{{color:{tc};background:transparent;}}")
        self.icon_lbl.setStyleSheet(f"QLabel{{color:{ic};background:transparent;}}")

    def set_nav_bounds(self, is_first: bool, is_last: bool):
        self.btn_up.setEnabled(not is_first)
        self.btn_down.setEnabled(not is_last)

    def set_settling(self, on: bool):
        self._settling = bool(on)
        self.update()

    def _end_drag_state(self, canceled: bool = False):
        was_dragging = self._dragging
        self._dragging = False
        self._press_local = None
        if self.mouseGrabber() is self:
            self.releaseMouse()
        self.handle.set_active(False)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.update()
        if was_dragging:
            self.drag_finished.emit(self.key, canceled)

    def event(self, e):
        if (
            self._dragging
            and e.type() == QtCore.QEvent.Type.ShortcutOverride
            and isinstance(e, QtGui.QKeyEvent)
            and e.key() == Qt.Key.Key_Escape
        ):
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape and self._dragging:
            self._end_drag_state(canceled=True)
            e.accept()
            return
        if e.key() == Qt.Key.Key_Up and not self._dragging:
            self.move_requested.emit(self.key, -1)
            e.accept()
            return
        if e.key() == Qt.Key.Key_Down and not self._dragging:
            self.move_requested.emit(self.key, 1)
            e.accept()
            return
        super().keyPressEvent(e)

    def focusOutEvent(self, e):
        if self._dragging:
            self._end_drag_state(canceled=False)
        super().focusOutEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            pos = e.position().toPoint()
            self._press_local = pos
            self._grab_offset_y = pos.y()
            self._dragging = False
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            e.accept()
            return
        if e.button() == Qt.MouseButton.RightButton and self._dragging:
            self._end_drag_state(canceled=True)
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._press_local is not None:
            pos = e.position().toPoint()
            if not self._dragging:
                if (pos - self._press_local).manhattanLength() > 3:
                    self._dragging = True
                    self.grabMouse()
                    self.handle.set_active(True)
                    self.setCursor(Qt.CursorShape.ClosedHandCursor)
                    self.update()
                    self.drag_started.emit(self.key, self._grab_offset_y)
            if self._dragging:
                container_y = self.mapToParent(pos).y()
                self.drag_moved.emit(self.key, container_y)
                e.accept()
                return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            if self._dragging:
                self._end_drag_state(canceled=False)
                e.accept()
                return
            self._press_local = None
        super().mouseReleaseEvent(e)

    def hideEvent(self, e):
        if self._dragging or self._press_local is not None:
            self._end_drag_state(canceled=False)
        super().hideEvent(e)

    def paintEvent(self, e):
        if self._dragging or self._settling:
            p = painter(self)
            r = QtCore.QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
            base_bg = QtGui.QColor(38, 41, 50) if settings_theme.dark else QtGui.QColor(255, 255, 255)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(base_bg)
            p.drawRoundedRect(r, self.radius, self.radius)

            tint = QtGui.QColor(settings_theme.on_color())
            tint.setAlphaF(0.14 if settings_theme.dark else 0.08)
            edge = QtGui.QColor(settings_theme.on_color())
            edge.setAlphaF(0.95 if self._dragging else 0.55)
            p.setBrush(tint)
            p.setPen(QtGui.QPen(edge, 1.8 if self._dragging else 1.3))
            p.drawRoundedRect(r, self.radius, self.radius)
            return

        super().paintEvent(e)
        if self.hasFocus():
            p = painter(self)
            r = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
            c = QtGui.QColor(settings_theme.on_color())
            c.setAlphaF(0.55)
            p.setPen(QtGui.QPen(c, 1.3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, self.radius, self.radius)


class PagesNavSettingsPage(SettingsPage):
    key = "pages_nav"
    title = "页面与导航"
    glyph = G.APPS

    def __init__(self, ctx=None, parent=None):
        super().__init__(ctx, parent)
        self._items_state: list[dict] = []   # [{"key": str, "glyph": str, "title": str, "visible": bool}]
        self._row_widgets: dict[str, _PageItemRow] = {}
        self._row_anims: dict[str, QtCore.QPropertyAnimation] = {}
        self._row_targets: dict[str, int] = {}
        self._settle_anim: QtCore.QPropertyAnimation | None = None
        self._drag_key: str | None = None
        self._drag_grab_offset: int = 0
        self._drag_slot_ys: list[int] = []
        self._drag_start_order: list[str] = []

        self.list_container = QtWidgets.QWidget(self.inner)
        self.list_lay = vbox(spacing=8, margins=(0, 0, 0, 0))
        self.list_container.setLayout(self.list_lay)

        self.tip_lbl = QtWidgets.QLabel("", self.inner)
        self.tip_lbl.setFont(ui_font(12, W.Medium))
        self.tip_lbl.setWordWrap(True)
        self.tip_lbl.hide()

        self.finish_layout(
            self.section(
                "展开态页面顺序与显示",
                "按住任意行上下拖动即可调整灵动岛底部圆点导航顺序，也可使用右侧箭头调整；关闭开关可隐藏页面（至少保留一个可见页面）",
            ),
            self.list_container,
            self.tip_lbl,
        )
        settings_theme.changed.connect(self._style_tip)
        self._style_tip()

    def _style_tip(self):
        self.tip_lbl.setStyleSheet(
            f"QLabel{{color:{settings_theme.qss_color(settings_theme.up())};background:transparent;padding-left:4px;}}"
        )

    def _show_tip(self, msg: str):
        if msg:
            self.tip_lbl.setText(msg)
            self.tip_lbl.show()
        else:
            self.tip_lbl.clear()
            self.tip_lbl.hide()

    def _registry(self):
        return getattr(self.ctx, "registry", None) if self.ctx else None

    def _registered_meta(self) -> list[tuple[str, str, str]]:
        reg = self._registry()
        if reg is not None:
            return [(e.key, e.glyph, e.title) for e in reg.all_entries()]
        return list(_FALLBACK_META)

    def _stop_all_drag_anims(self):
        for anim in list(self._row_anims.values()):
            anim.stop()
        self._row_anims.clear()
        self._row_targets.clear()
        if self._settle_anim is not None:
            self._settle_anim.stop()
            self._settle_anim = None
        for rw in self._row_widgets.values():
            rw.set_settling(False)

    def _commit_layout_order(self):
        self._stop_all_drag_anims()
        self._drag_key = None
        n = len(self._items_state)
        for i, st in enumerate(self._items_state):
            rw = self._row_widgets.get(st["key"])
            if rw is not None:
                self.list_lay.removeWidget(rw)
                self.list_lay.insertWidget(i, rw)
                rw.set_nav_bounds(is_first=(i == 0), is_last=(i == n - 1))
        self.list_lay.setEnabled(True)
        self.list_container.setMinimumHeight(0)
        self.list_container.setMaximumHeight(16777215)
        self.list_lay.activate()

    def _rebuild_rows_ui(self, focus_key: str | None = None):
        self._stop_all_drag_anims()
        self._drag_key = None
        self.list_lay.setEnabled(True)
        self.list_container.setMinimumHeight(0)
        self.list_container.setMaximumHeight(16777215)

        while self.list_lay.count():
            it = self.list_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._row_widgets.clear()

        n = len(self._items_state)
        for idx, item in enumerate(self._items_state):
            row = _PageItemRow(
                key=item["key"],
                glyph=item["glyph"],
                title=item["title"],
                visible=item["visible"],
                parent=self.list_container,
            )
            bind_theme_context(row, settings_theme)
            row.set_nav_bounds(is_first=(idx == 0), is_last=(idx == n - 1))
            row.move_requested.connect(self.move_page)
            row.drag_started.connect(self._on_row_drag_started)
            row.drag_moved.connect(self._on_row_drag_moved)
            row.drag_finished.connect(self._on_row_drag_finished)
            row.visibility_toggled.connect(self.set_page_visible)
            self.list_lay.addWidget(row)
            self._row_widgets[item["key"]] = row
            if focus_key and item["key"] == focus_key:
                row.setFocus(Qt.FocusReason.OtherFocusReason)

    def move_page(self, key: str, delta: int):
        """将指定 key 的页面上移（delta=-1）或下移（delta=+1）。"""
        if self._drag_key is not None:
            return
        if self._settle_anim is not None:
            self._commit_layout_order()
        keys = [x["key"] for x in self._items_state]
        if key not in keys:
            return
        idx = keys.index(key)
        new_idx = idx + delta
        if not (0 <= new_idx < len(self._items_state)):
            return
        self._items_state[idx], self._items_state[new_idx] = self._items_state[new_idx], self._items_state[idx]
        self._show_tip("")
        self._rebuild_rows_ui(focus_key=key)
        self.changed.emit()

    def _animate_row_to_y(self, key: str, target_y: int):
        rw = self._row_widgets.get(key)
        if rw is None:
            return
        if self._row_targets.get(key) == target_y:
            return
        self._row_targets[key] = target_y
        old_anim = self._row_anims.pop(key, None)
        if old_anim is not None:
            old_anim.stop()
        anim = QtCore.QPropertyAnimation(rw, b"pos", self)
        anim.setDuration(150)
        anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        anim.setStartValue(rw.pos())
        anim.setEndValue(QtCore.QPoint(0, target_y))
        self._row_anims[key] = anim
        anim.start()

    def _on_row_drag_started(self, key: str, grab_offset_y: int):
        if self._settle_anim is not None:
            self._commit_layout_order()
        self.list_lay.activate()
        rw = self._row_widgets.get(key)
        if rw is None or len(self._items_state) <= 1:
            return
        self._drag_key = key
        self._drag_grab_offset = grab_offset_y
        self._drag_start_order = [x["key"] for x in self._items_state]

        # 记录标准槽位 y 坐标并冻结布局，使被拖行可自由 1:1 跟手移动，其余行由位移动画平滑让位
        slot_ys: list[int] = []
        step = rw.height() + self.list_lay.spacing()
        for i, st in enumerate(self._items_state):
            w = self._row_widgets.get(st["key"])
            slot_ys.append(w.y() if w is not None and w.y() > 0 or i == 0 else i * step)
        # 确保单调递增槽位
        if len(slot_ys) > 1 and slot_ys[1] <= slot_ys[0]:
            slot_ys = [i * step for i in range(len(self._items_state))]
        self._drag_slot_ys = slot_ys

        total_h = max(self.list_container.height(), slot_ys[-1] + rw.height())
        self.list_container.setFixedHeight(total_h)
        self.list_lay.setEnabled(False)
        for i, st in enumerate(self._items_state):
            k = st["key"]
            w = self._row_widgets.get(k)
            if w is not None:
                w.setGeometry(0, slot_ys[i], self.list_container.width(), w.height())
                self._row_targets[k] = slot_ys[i]
        rw.raise_()

    def _on_row_drag_moved(self, key: str, container_y: int):
        if self._drag_key != key or not self._drag_slot_ys:
            return
        drag_rw = self._row_widgets.get(key)
        if drag_rw is None:
            return
        max_y = max(0, self.list_container.height() - drag_rw.height())
        new_y = max(0, min(max_y, container_y - self._drag_grab_offset))
        drag_rw.move(0, new_y)

        keys = [x["key"] for x in self._items_state]
        if key not in keys:
            return
        cur_idx = keys.index(key)
        row_h = drag_rw.height()
        center_y = new_y + row_h * 0.5
        target_idx = min(
            range(len(self._drag_slot_ys)),
            key=lambda i: abs(center_y - (self._drag_slot_ys[i] + row_h * 0.5)),
        )
        if target_idx != cur_idx:
            moved_item = self._items_state.pop(cur_idx)
            self._items_state.insert(target_idx, moved_item)
            n = len(self._items_state)
            for i, st in enumerate(self._items_state):
                k = st["key"]
                rw = self._row_widgets.get(k)
                if rw is not None:
                    rw.set_nav_bounds(is_first=(i == 0), is_last=(i == n - 1))
                if k != key:
                    self._animate_row_to_y(k, self._drag_slot_ys[i])

    def _on_row_drag_finished(self, key: str, canceled: bool):
        if self._drag_key != key:
            return
        drag_rw = self._row_widgets.get(key)
        if canceled and self._drag_start_order:
            by_key = {x["key"]: x for x in self._items_state}
            self._items_state = [by_key[k] for k in self._drag_start_order if k in by_key]

        cur_order = [x["key"] for x in self._items_state]
        order_changed = bool(self._drag_start_order and cur_order != self._drag_start_order)
        self._drag_key = None

        if drag_rw is None or not self._drag_slot_ys or not self.isVisible():
            self._commit_layout_order()
        else:
            final_idx = cur_order.index(key) if key in cur_order else 0
            target_y = self._drag_slot_ys[final_idx]
            for i, st in enumerate(self._items_state):
                k = st["key"]
                if k != key:
                    self._animate_row_to_y(k, self._drag_slot_ys[i])
            if abs(drag_rw.y() - target_y) <= 1:
                self._commit_layout_order()
            else:
                drag_rw.set_settling(True)
                anim = QtCore.QPropertyAnimation(drag_rw, b"pos", self)
                anim.setDuration(110)
                anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
                anim.setStartValue(drag_rw.pos())
                anim.setEndValue(QtCore.QPoint(0, target_y))
                anim.finished.connect(self._commit_layout_order)
                self._settle_anim = anim
                anim.start()

        if order_changed:
            self._show_tip("")
            self.changed.emit()

    def hideEvent(self, e):
        if self._drag_key is not None or self._settle_anim is not None:
            self._commit_layout_order()
        super().hideEvent(e)

    def set_page_visible(self, key: str, on: bool):
        """切换页面可见性：强制至少保留一个可见页面。"""
        for item in self._items_state:
            if item["key"] == key:
                if not on:
                    other_vis = sum(1 for x in self._items_state if x["key"] != key and x["visible"])
                    if other_vis == 0:
                        item["visible"] = True
                        rw = self._row_widgets.get(key)
                        if rw is not None:
                            rw.sw_vis.setChecked(True, emit=False)
                        self._show_tip("至少需要保留一个可见页面")
                        return
                item["visible"] = bool(on)
                break
        self._show_tip("")
        self.changed.emit()

    def ordered_keys(self) -> list[str]:
        return [x["key"] for x in self._items_state]

    def visible_map(self) -> dict[str, bool]:
        return {x["key"]: bool(x["visible"]) for x in self._items_state}

    def load_from_draft(self, draft: ConfigDraft):
        self._show_tip("")
        reg = self._registry()
        if reg is not None:
            entries = reg.entries_for_draft(draft)
            self._items_state = [
                {"key": e.key, "glyph": e.glyph, "title": e.title, "visible": e.visible}
                for e in entries
            ]
        else:
            meta_map = {k: (g, t) for k, g, t in _FALLBACK_META}
            raw_order = draft.get("pages.order")
            raw_vis = draft.get("pages.visible")
            order_list = raw_order if isinstance(raw_order, list) else []
            vis_map = raw_vis if isinstance(raw_vis, dict) else {}

            ordered_keys: list[str] = []
            for k in order_list:
                if isinstance(k, str) and k in meta_map and k not in ordered_keys:
                    ordered_keys.append(k)
            for k, _, _ in _FALLBACK_META:
                if k not in ordered_keys:
                    ordered_keys.append(k)

            self._items_state = [
                {
                    "key": k,
                    "glyph": meta_map[k][0],
                    "title": meta_map[k][1],
                    "visible": bool(vis_map.get(k, True)),
                }
                for k in ordered_keys
            ]
            if self._items_state and not any(x["visible"] for x in self._items_state):
                self._items_state[0]["visible"] = True

        self._rebuild_rows_ui()

    def save_to_draft(self, draft: ConfigDraft):
        reg = self._registry()
        ordered_reg = self.ordered_keys()
        vis_reg = self.visible_map()
        if reg is not None:
            reg.save_to_draft(draft, ordered_reg, vis_reg)
            return

        # 无 registry 实例时的等效保留未知字段逻辑
        reg_set = {k for k, _, _ in _FALLBACK_META}
        old_order = draft.get("pages.order")
        old_order_list = old_order if isinstance(old_order, list) else []
        new_order: list[str] = []
        reg_iter = iter([k for k in ordered_reg if k in reg_set])
        for k in old_order_list:
            if isinstance(k, str) and k in reg_set:
                nxt = next(reg_iter, None)
                if nxt is not None and nxt not in new_order:
                    new_order.append(nxt)
            elif isinstance(k, str) and k not in new_order:
                new_order.append(k)
        for nxt in reg_iter:
            if nxt not in new_order:
                new_order.append(nxt)
        for rk, _, _ in _FALLBACK_META:
            if rk not in new_order:
                new_order.append(rk)

        old_vis = draft.get("pages.visible")
        new_vis = dict(old_vis) if isinstance(old_vis, dict) else {}
        for rk, val in vis_reg.items():
            new_vis[rk] = bool(val)

        draft.set("pages.order", new_order)
        draft.set("pages.visible", new_vis)
