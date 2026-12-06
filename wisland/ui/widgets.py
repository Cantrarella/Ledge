# -*- coding: utf-8 -*-
"""通用控件：全部自绘、跟随主题；背景透明，直接落在毛玻璃上。"""
from __future__ import annotations

import math
import time

from PySide6 import QtCore, QtGui, QtWidgets

from .anim import Spring
from .theme import W, icon_font, resolve_theme, ui_font

Qt = QtCore.Qt
AA = QtGui.QPainter.RenderHint.Antialiasing


def painter(w: QtWidgets.QWidget) -> QtGui.QPainter:
    p = QtGui.QPainter(w)
    p.setRenderHint(AA)
    p.setRenderHint(QtGui.QPainter.RenderHint.TextAntialiasing)
    p.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
    return p


def _bind_theme_slot(widget: QtCore.QObject, slot) -> None:
    """将控件的主题刷新回调绑定到当前解析出的 Theme，并支持后续上下文切换重连。"""
    slots: list = getattr(widget, "_theme_slots", None)
    if slots is None:
        slots = []
        setattr(widget, "_theme_slots", slots)
    if slot not in slots:
        slots.append(slot)
    t = resolve_theme(widget)
    bound_map: dict = getattr(widget, "_bound_themes", None)
    if bound_map is None:
        bound_map = {}
        setattr(widget, "_bound_themes", bound_map)
    old_t = bound_map.get(id(slot))
    if old_t is not t:
        if old_t is not None:
            try:
                old_t.changed.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        t.changed.connect(slot)
        bound_map[id(slot)] = t

    if not hasattr(widget, "_rebind_theme"):
        def _rebind(target_theme, _slots=slots, _bmap=bound_map):
            for cb in list(_slots):
                prev_t = _bmap.get(id(cb))
                if prev_t is not target_theme:
                    if prev_t is not None:
                        try:
                            prev_t.changed.disconnect(cb)
                        except (RuntimeError, TypeError, SystemError):
                            pass
                    target_theme.changed.connect(cb)
                    _bmap[id(cb)] = target_theme
                try:
                    cb()
                except RuntimeError:
                    pass

        def _cleanup_theme_slots(_obj=None, _slots=slots, _bmap=bound_map):
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                for cb in list(_slots):
                    prev_t = _bmap.pop(id(cb), None)
                    if prev_t is not None:
                        try:
                            prev_t.changed.disconnect(cb)
                        except (RuntimeError, TypeError, SystemError):
                            pass
            _slots.clear()
            _bmap.clear()

        setattr(widget, "_rebind_theme", _rebind)
        if hasattr(widget, "destroyed"):
            try:
                widget.destroyed.connect(_cleanup_theme_slots)
            except (RuntimeError, TypeError):
                pass


class Themed:
    """混入：主题切换时自动重绘。"""
    def _hook_theme(self):
        _bind_theme_slot(self, self._on_theme)

    def _on_theme(self):
        try:
            self.update()
        except RuntimeError:
            pass


class Hoverable(QtWidgets.QWidget, Themed):
    clicked = QtCore.Signal()
    right_clicked = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hover = Spring(0, 420, 1.0, 0.01)
        self._press = Spring(0, 600, 0.7, 0.01)
        self._timer = QtCore.QTimer(self, interval=16, timeout=self._tick)
        self._last = time.perf_counter()
        self._hook_theme()

    def _kick(self):
        if not self._timer.isActive():
            self._last = time.perf_counter()
            self._timer.start()

    def _tick(self):
        now = time.perf_counter()
        dt = min(0.05, now - self._last)
        self._last = now
        self._hover.step(dt)
        self._press.step(dt)
        self.update()
        if self._hover.rest and self._press.rest:
            self._timer.stop()

    def enterEvent(self, e):
        self._hover.to(1)
        self._kick()

    def leaveEvent(self, e):
        self._hover.to(0)
        self._press.to(0)
        self._kick()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._press.to(1)
            self._kick()
        e.accept()

    def mouseReleaseEvent(self, e):
        self._press.to(0)
        self._kick()
        if self.rect().contains(e.position().toPoint()):
            if e.button() == Qt.MouseButton.LeftButton:
                self.clicked.emit()
            elif e.button() == Qt.MouseButton.RightButton:
                self.right_clicked.emit()
        e.accept()

    def press_scale(self) -> float:
        return 1.0 - 0.06 * self._press.x


class IconButton(Hoverable):
    """圆形图标按钮：悬停时出现半透明白底。"""
    def __init__(self, glyph: str, size: int = 32, icon_px: int = 15, tip: str = "", parent=None,
                 filled: bool = False):
        super().__init__(parent)
        self.glyph = glyph
        self.icon_px = icon_px
        self.filled = filled
        self.active = False
        self.color: QtGui.QColor | None = None
        self.setFixedSize(size, size)
        if tip:
            self.setToolTip(tip)

    def set_glyph(self, g: str):
        if g != self.glyph:
            self.glyph = g
            self.update()

    def set_active(self, on: bool):
        if on != self.active:
            self.active = on
            self.update()

    def enterEvent(self, e):
        if not self.isEnabled():
            return
        super().enterEvent(e)

    def mousePressEvent(self, e):
        if not self.isEnabled():
            e.ignore()
            return
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if not self.isEnabled():
            e.ignore()
            return
        super().mouseReleaseEvent(e)

    def paintEvent(self, e):
        p = painter(self)
        r = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        enabled = self.isEnabled()
        t = resolve_theme(self)
        s = self.press_scale() if enabled else 1.0
        p.translate(r.center())
        p.scale(s, s)
        p.translate(-r.center())
        if self.active and enabled:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self.color or t.fill())
            p.drawEllipse(r)
        elif (self.filled or self._hover.x > 0.01) and enabled:
            bg = QtGui.QColor(t.card() if self.filled else t.hover())
            if not self.filled:
                bg.setAlphaF(bg.alphaF() * self._hover.x)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawEllipse(r)
        if not enabled:
            fg = t.text3(0.35)
        else:
            fg = QtGui.QColor(20, 20, 24) if self.active else (self.color or t.text(0.9))
            if self.active and self.color is not None:
                fg = QtGui.QColor("white")
        from .icons import draw_ui_glyph
        if not draw_ui_glyph(p, r, self.glyph, self.icon_px, fg):
            p.setFont(icon_font(self.icon_px))
            p.setPen(fg)
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.glyph)


class PillButton(Hoverable):
    """胶囊按钮：图标 + 文字，支持主色（primary）、危险操作描边（danger）与禁用弱化态。"""
    def __init__(self, text: str, glyph: str = "", parent=None, height: int = 28, primary: bool = False,
                 danger: bool = False):
        super().__init__(parent)
        self.text = text
        self.glyph = glyph
        self.primary = primary
        self.danger = danger
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFixedHeight(height)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
        self._fit()

    def _fit(self):
        fm = QtGui.QFontMetrics(ui_font(12.0, W.Medium))
        w = fm.horizontalAdvance(self.text) + 22 + (18 if self.glyph else 0)
        w = max(w, 52)
        self.setFixedWidth(min(w, self.maximumWidth()))

    def set_text(self, t: str):
        self.text = t
        self._fit()
        self.update()

    def mousePressEvent(self, e):
        if not self.isEnabled():
            e.ignore()
            return
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if not self.isEnabled():
            e.ignore()
            return
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        if self.isEnabled() and e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            e.accept()
            return
        super().keyPressEvent(e)

    def paintEvent(self, e):
        p = painter(self)
        r = QtCore.QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        enabled = self.isEnabled()
        s = self.press_scale() if enabled else 1.0
        p.translate(r.center())
        p.scale(s, s)
        p.translate(-r.center())

        t = resolve_theme(self)
        if not enabled:
            bg = t.card(0.55)
            fg = t.text3(0.6)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        elif self.danger:
            dc = QtGui.QColor(t.up())
            bg = QtGui.QColor(dc)
            bg.setAlphaF(0.16 * self._hover.x)
            pen_c = QtGui.QColor(dc)
            pen_c.setAlphaF(0.78 + 0.22 * self._hover.x)
            p.setPen(QtGui.QPen(pen_c, 1.3))
            p.setBrush(bg)
            p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
            fg = dc
        elif self.primary:
            bg = QtGui.QColor(t.on_color())
            if self._hover.x > 0.01:
                bg = bg.lighter(100 + round(10 * self._hover.x))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
            fg = t.on_fg(0.98)
        else:
            bg = t.card(1.0 + 0.6 * self._hover.x)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
            fg = t.text(0.92)

        if self.hasFocus() and enabled:
            fc = QtGui.QColor(t.up() if self.danger else t.on_color())
            p.setPen(QtGui.QPen(fc, 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, r.height() / 2, r.height() / 2)

        p.setPen(fg)
        f_txt = ui_font(12.0, W.Medium)
        fm = QtGui.QFontMetrics(f_txt)
        if self.glyph:
            max_tw = max(12.0, r.width() - 34.0)
            elided = fm.elidedText(self.text, Qt.TextElideMode.ElideRight, int(max_tw))
            tw = fm.horizontalAdvance(elided)
            total_w = 15.0 + 5.0 + tw
            start_x = r.center().x() - total_w / 2.0
            p.setFont(icon_font(12.5))
            p.drawText(QtCore.QRectF(start_x, r.y(), 15.0, r.height()), Qt.AlignmentFlag.AlignCenter, self.glyph)
            p.setFont(f_txt)
            p.drawText(QtCore.QRectF(start_x + 20.0, r.y(), tw + 2.0, r.height()),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)
        else:
            p.setFont(f_txt)
            txt_r = r.adjusted(8, 0, -8, 0)
            elided = fm.elidedText(self.text, Qt.TextElideMode.ElideRight, int(txt_r.width()))
            p.drawText(txt_r, Qt.AlignmentFlag.AlignCenter, elided)


class Label(QtWidgets.QWidget, Themed):
    """主题文字：level 1/2/3 = 主/次/弱。"""
    clicked = QtCore.Signal()

    def __init__(self, text: str = "", px: float = 13, weight=W.Normal, level: int = 1, parent=None,
                 align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, num: bool = False,
                 color: QtGui.QColor | None = None, wrap: bool = False):
        super().__init__(parent)
        self._text = text
        self.font_ = ui_font(px, weight, num)
        self.level = level
        self.align = align
        self.color = color
        self.wrap = wrap
        fm = QtGui.QFontMetrics(self.font_)
        if not wrap:
            self.setFixedHeight(fm.height() + 2)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Preferred if not wrap else QtWidgets.QSizePolicy.Policy.Expanding,
                           QtWidgets.QSizePolicy.Policy.Fixed if not wrap else QtWidgets.QSizePolicy.Policy.Expanding)
        self._hook_theme()

    def sizeHint(self):
        fm = QtGui.QFontMetrics(self.font_)
        return QtCore.QSize(fm.horizontalAdvance(self._text) + 4, fm.height() + 2)

    def minimumSizeHint(self):
        return QtCore.QSize(0, QtGui.QFontMetrics(self.font_).height() + 2)

    def setText(self, t: str):
        t = t or ""
        if t != self._text:
            self._text = t
            self.updateGeometry()
            self.update()

    def text(self) -> str:
        return self._text

    def set_color(self, c: QtGui.QColor | None):
        self.color = c
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def paintEvent(self, e):
        t = resolve_theme(self)
        p = painter(self)
        p.setFont(self.font_)
        c = self.color or (t.text() if self.level == 1 else t.text2() if self.level == 2 else t.text3())
        p.setPen(c)
        r = QtCore.QRectF(self.rect())
        if self.wrap:
            p.drawText(r, int(self.align) | int(Qt.TextFlag.TextWordWrap), self._text)
        else:
            fm = QtGui.QFontMetrics(self.font_)
            p.drawText(r, self.align, fm.elidedText(self._text, Qt.TextElideMode.ElideRight, int(r.width())))


class Card(QtWidgets.QFrame, Themed):
    """轻卡片：极淡的白色圆角底（平时无描边，展开态聚光灯扫过时透射星群并浮现探照流光边）。"""
    def __init__(self, parent=None, radius: float = 18, alpha: float = 1.0):
        super().__init__(parent)
        self.radius = radius
        self.alpha = alpha
        self._hook_theme()

    def paintEvent(self, e):
        p = painter(self)
        t = resolve_theme(self)
        r = QtCore.QRectF(self.rect())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(t.card(self.alpha))
        p.drawRoundedRect(r, self.radius, self.radius)
        win = self.window()
        paint_spot = getattr(win, "paint_card_spotlight", None)
        if callable(paint_spot):
            paint_spot(p, self, r, self.radius, t)


class WheelScrollArea(QtWidgets.QScrollArea):
    """统一滚轮行为的透明滚动区：指针位于内部滚动区时始终消费滚轮事件，支持触控板与横向映射。"""

    def __init__(self, parent=None, orientation: str = "vertical"):
        super().__init__(parent)
        self.orientation = orientation if orientation in ("vertical", "horizontal") else "vertical"
        self.setWidgetResizable(True)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        if self.orientation == "horizontal":
            self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        else:
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.viewport().setAutoFillBackground(False)
        self.setStyleSheet("QScrollArea{background:transparent;border:none}")
        self.viewport().setStyleSheet("background:transparent")
        self.inner = QtWidgets.QWidget()
        self.inner.setAutoFillBackground(False)
        self.inner.setObjectName("scrollInner")
        self.inner.setStyleSheet("#scrollInner{background:transparent}")
        self.setWidget(self.inner)
        self.inner.setAutoFillBackground(False)   # setWidget 会强制打开
        _bind_theme_slot(self, self._style_bar)
        self._style_bar()

    @QtCore.Slot()
    def _style_bar(self):
        t = resolve_theme(self)
        c = t.qss_color(t.text(0.28))
        if self.orientation == "horizontal":
            self.horizontalScrollBar().setStyleSheet(
                "QScrollBar:horizontal{background:transparent;height:2px;margin:0px}"
                f"QScrollBar::handle:horizontal{{background:{c};border-radius:1px;min-width:18px}}"
                "QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal{width:0;border:none;background:none}"
                "QScrollBar::add-page:horizontal,QScrollBar::sub-page:horizontal{background:transparent}")
        else:
            self.verticalScrollBar().setStyleSheet(
                "QScrollBar:vertical{background:transparent;width:2px;margin:2px 0 2px 0}"
                f"QScrollBar::handle:vertical{{background:{c};border-radius:1px;min-height:14px}}"
                "QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;border:none;background:none}"
                "QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:transparent}")

    def clamp_scroll(self):
        """清理或刷新后将滚动位置保持在有效范围内。"""
        sb = self.horizontalScrollBar() if self.orientation == "horizontal" else self.verticalScrollBar()
        sb.setValue(max(sb.minimum(), min(sb.maximum(), sb.value())))

    def reset_scroll(self):
        """切换页面或重置列表时回到起始位置。"""
        sb = self.horizontalScrollBar() if self.orientation == "horizontal" else self.verticalScrollBar()
        sb.setValue(sb.minimum())

    def scrollContentsBy(self, dx: int, dy: int):
        # 透明分层窗口内禁止 QScrollArea 默认的 viewport->scroll BitBlt 像素搬运，避免半透明背景重影拖尾
        ox = self.horizontalScrollBar().value()
        oy = self.verticalScrollBar().value()
        self.inner.move(-ox, -oy)
        self.viewport().update()
        win = self.window()
        if win is not None and win is not self and win.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground):
            vp = self.viewport()
            top_left = vp.mapTo(win, QtCore.QPoint(0, 0))
            win.update(QtCore.QRect(top_left, vp.size()))

    def wheelEvent(self, e):
        sb = self.horizontalScrollBar() if self.orientation == "horizontal" else self.verticalScrollBar()
        if sb.maximum() <= sb.minimum():
            e.ignore()
            return
        px = e.pixelDelta()
        ang = e.angleDelta()
        if self.orientation == "horizontal":
            delta = px.x() if abs(px.x()) >= abs(px.y()) else px.y()
            if delta == 0:
                ang_d = ang.x() if abs(ang.x()) >= abs(ang.y()) else ang.y()
                delta = int(round(ang_d * 0.45)) if ang_d else 0
        else:
            delta = px.y()
            if delta == 0 and ang.y():
                delta = int(round(ang.y() * 0.45))
        if delta:
            current = sb.value()
            target = max(sb.minimum(), min(sb.maximum(), current - delta))
            if target != current:
                sb.setValue(target)
                e.accept()
                return
        e.ignore()


class ScrollArea(WheelScrollArea):
    """透明垂直滚动区，复用 WheelScrollArea 统一滚轮规则。"""
    def __init__(self, parent=None):
        super().__init__(parent, orientation="vertical")


def hbox(*items, spacing: int = 8, margins=(0, 0, 0, 0)) -> QtWidgets.QHBoxLayout:
    lay = QtWidgets.QHBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for it in items:
        _add(lay, it)
    return lay


def vbox(*items, spacing: int = 8, margins=(0, 0, 0, 0)) -> QtWidgets.QVBoxLayout:
    lay = QtWidgets.QVBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for it in items:
        _add(lay, it)
    return lay


def _add(lay, it):
    if it is None:
        lay.addStretch(1)
    elif isinstance(it, int):
        lay.addSpacing(it)
    elif isinstance(it, QtWidgets.QLayout):
        lay.addLayout(it)
    elif isinstance(it, tuple):
        if isinstance(it[0], QtWidgets.QLayout):
            lay.addLayout(it[0], it[1])
        else:
            lay.addWidget(it[0], it[1])
    else:
        lay.addWidget(it)


def rounded_pixmap(img: QtGui.QImage | QtGui.QPixmap | None, size: int, radius: float,
                   dpr: float = 2.0) -> QtGui.QPixmap | None:
    if img is None:
        return None
    src = QtGui.QPixmap.fromImage(img) if isinstance(img, QtGui.QImage) else img
    if src.isNull():
        return None
    px = round(size * dpr)
    out = QtGui.QPixmap(px, px)
    out.fill(Qt.GlobalColor.transparent)
    p = QtGui.QPainter(out)
    p.setRenderHint(AA)
    p.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
    path = QtGui.QPainterPath()
    path.addRoundedRect(QtCore.QRectF(0, 0, px, px), radius * dpr, radius * dpr)
    p.setClipPath(path)
    scaled = src.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
    p.drawPixmap((px - scaled.width()) // 2, (px - scaled.height()) // 2, scaled)
    p.end()
    out.setDevicePixelRatio(dpr)
    return out


class LineEdit(QtWidgets.QLineEdit):
    """需要键盘焦点的输入框：点击时通知灵动岛临时接受焦点，自带清晰键盘焦点描边。"""
    focus_wanted = QtCore.Signal()

    def __init__(self, placeholder: str = "", parent=None, width: int = 196):
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setProperty("wants_focus", True)
        self.setFixedHeight(32)
        if width:
            self.setFixedWidth(width)
        self.setFont(ui_font(13))
        _bind_theme_slot(self, self._style)
        self._style()

    def _style(self):
        t = resolve_theme(self)
        bg = "rgba(255,255,255,16)" if t.dark else "rgba(0,0,0,11)"
        fg = t.qss_color(t.text())
        bd = t.qss_color(t.text(0.14))
        fc = t.qss_color(t.on_color())
        self.setStyleSheet(
            f"QLineEdit{{background:{bg};border:1px solid transparent;border-radius:9px;"
            f"padding:0 12px;color:{fg};"
            f"selection-background-color:rgba(79,140,255,120)}}"
            f"QLineEdit:hover{{background:rgba({'255,255,255,22' if t.dark else '0,0,0,16'});}}"
            f"QLineEdit:focus{{border:1.5px solid {fc};}}")
        pal = self.palette()
        pal.setColor(QtGui.QPalette.ColorRole.PlaceholderText, t.text3())
        self.setPalette(pal)

    def mousePressEvent(self, e):
        self.focus_wanted.emit()
        super().mousePressEvent(e)


class PasswordEdit(QtWidgets.QWidget):
    """带显示/隐藏明文切换按钮的密钥输入框（默认宽度 196px）。"""
    textChanged = QtCore.Signal(str)

    def __init__(self, placeholder: str = "粘贴 API Key（可选）", parent=None, width: int = 196):
        super().__init__(parent)
        from .theme import G
        self._G = G
        self.setFixedHeight(32)
        self.setFixedWidth(width)
        self.edit = LineEdit(placeholder, self, width=0)
        self.edit.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.edit.setMinimumWidth(120)
        self.edit.setMaximumWidth(16777215)
        self.btn_eye = IconButton(G.EYE, size=28, icon_px=13, tip="显示 / 隐藏密钥", parent=self)
        self.btn_eye.clicked.connect(self._toggle_echo)
        self.edit.textChanged.connect(self.textChanged.emit)
        self.setLayout(hbox((self.edit, 1), self.btn_eye, spacing=4, margins=(0, 0, 0, 0)))

    def _toggle_echo(self):
        is_pwd = self.edit.echoMode() == QtWidgets.QLineEdit.EchoMode.Password
        self.edit.setEchoMode(QtWidgets.QLineEdit.EchoMode.Normal if is_pwd else QtWidgets.QLineEdit.EchoMode.Password)
        self.btn_eye.set_glyph(self._G.EYE_OFF if is_pwd else self._G.EYE)

    def text(self) -> str:
        return self.edit.text()

    def setText(self, t: str):
        self.edit.setText(t)


def fmt_time(sec: float) -> str:
    sec = max(0, int(sec or 0))
    return f"{sec // 60}:{sec % 60:02d}"


def glyph_pixmap(glyph: str, px: int, color: QtGui.QColor) -> QtGui.QPixmap:
    pm = QtGui.QPixmap(px * 2, px * 2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QtGui.QPainter(pm)
    p.setFont(icon_font(px * 2 * 0.8))
    p.setPen(color)
    p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, glyph)
    p.end()
    pm.setDevicePixelRatio(2)
    return pm


class Switch(Hoverable):
    """自绘平滑弹簧开关控件（支持 Tab 焦点与空格/回车切换）。"""
    toggled = QtCore.Signal(bool)

    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self._checked = bool(checked)
        self._knob = Spring(1.0 if self._checked else 0.0, 480, 0.82, 0.008)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFixedSize(44, 24)
        self.clicked.connect(self.toggle)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.toggle()
            e.accept()
            return
        super().keyPressEvent(e)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, on: bool, emit: bool = False):
        on = bool(on)
        if on != self._checked:
            self._checked = on
            self._knob.to(1.0 if on else 0.0)
            self._kick()
            if emit:
                self.toggled.emit(on)
        else:
            self._knob.snap(1.0 if on else 0.0)
            self.update()

    def toggle(self):
        self.setChecked(not self._checked, emit=True)

    def _tick(self):
        now = time.perf_counter()
        dt = min(0.05, now - self._last)
        self._last = now
        self._hover.step(dt)
        self._press.step(dt)
        self._knob.step(dt)
        self.update()
        if self._hover.rest and self._press.rest and self._knob.rest:
            self._timer.stop()

    def paintEvent(self, e):
        th = resolve_theme(self)
        p = painter(self)
        r = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        t = max(0.0, min(1.0, self._knob.x))
        off_c = th.track()
        on_c = th.on_color()
        bg = QtGui.QColor(
            round(off_c.red() + (on_c.red() - off_c.red()) * t),
            round(off_c.green() + (on_c.green() - off_c.green()) * t),
            round(off_c.blue() + (on_c.blue() - off_c.blue()) * t),
            round(off_c.alpha() + (on_c.alpha() - off_c.alpha()) * t),
        )
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        pad = 3.0
        d = r.height() - pad * 2
        w_stretch = d + 3.0 * self._press.x
        x0 = r.left() + pad
        x1 = r.right() - pad - w_stretch
        kx = x0 + (x1 - x0) * t
        knob_r = QtCore.QRectF(kx, r.top() + pad, w_stretch, d)
        p.setBrush(QtGui.QColor(255, 255, 255, 248))
        p.drawRoundedRect(knob_r, d / 2, d / 2)
        if self.hasFocus():
            p.setPen(QtGui.QPen(th.on_color(), 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, r.height() / 2, r.height() / 2)


class _ComboPopup(QtWidgets.QWidget):
    """纯 QPainter 绘制的无缝抽屉式下拉浮窗（与 ComboBox 共享外框与底色，向下/向上平滑展开，无黑角）。"""
    picked = QtCore.Signal(int)
    closed = QtCore.Signal()

    def __init__(self, combo: ComboBox):
        super().__init__(None)
        self._combo = combo
        self._hover_idx = -1
        self._open_up = False
        self._pressed_inside = False
        self._combo_w = 0
        self._full_h = 0
        self._anim_h = 0.0
        self._anim = QtCore.QVariantAnimation(self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim_val)
        self.setWindowFlags(
            Qt.WindowType.Popup
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.setFont(ui_font(13))

    def _on_anim_val(self, v):
        self._anim_h = float(v)
        self.update()
        if self._full_h > 0:
            prog = max(0.0, min(1.0, self._anim_h / float(self._full_h)))
            self._combo._set_arrow_progress(prog)

    def open_for(self, combo: ComboBox):
        n = combo.count()
        if n <= 0:
            return
        self._pressed_inside = False
        self._hover_idx = combo.currentIndex()
        self._combo_w = combo.width()
        fm = QtGui.QFontMetrics(self.font())
        max_tw = max((fm.horizontalAdvance(combo.itemText(i)) for i in range(n)), default=60)
        w = max(self._combo_w, max_tw + 36)
        item_h = 30
        h = n * item_h + 8
        self._full_h = h
        self.setFixedSize(w, h)

        top_left = combo.mapToGlobal(QtCore.QPoint(0, 0))
        gx = top_left.x()
        gy_down = top_left.y() + combo.height()
        scr = QtWidgets.QApplication.screenAt(top_left) or QtWidgets.QApplication.primaryScreen()
        self._open_up = False
        x, y = gx, gy_down
        if scr is not None:
            ag = scr.availableGeometry()
            if gy_down + h > ag.bottom() and top_left.y() - h >= ag.top():
                y = top_left.y() - h
                self._open_up = True
            if x + w > ag.right():
                x = max(ag.left(), ag.right() - w)
                # 若因屏幕右边缘发生水平偏移，不再与选择框宽对齐时仍保持平整顶边
        # 若水平坐标未偏移，记录对齐宽度以实现像素级无缝竖边连接
        self._aligned_w = self._combo_w if x == gx else 0

        combo._set_popup_state(True, self._open_up)
        self.move(x, y)
        self._anim.stop()
        start_h = float(min(12, h))
        self._anim.setStartValue(start_h)
        self._anim.setEndValue(float(h))
        self._anim_h = start_h
        self.show()
        self.raise_()
        self._anim.start()

    def _idx_at(self, pos: QtCore.QPoint) -> int:
        if not (0 <= pos.x() < self.width()):
            return -1
        y = pos.y() - 4
        if y < 0:
            return -1
        idx = y // 30
        return idx if 0 <= idx < self._combo.count() else -1

    def mousePressEvent(self, e):
        pos = e.position().toPoint()
        if self.rect().contains(pos):
            if e.button() == Qt.MouseButton.LeftButton:
                self._pressed_inside = True
                idx = self._idx_at(pos)
                if idx != self._hover_idx:
                    self._hover_idx = idx
                    self.update()
            e.accept()
            return
        # 点击落在浮窗外部：若正好点在上方 ComboBox 本体，标记抑制重开，确保点击一下干净收起
        gpos = e.globalPosition().toPoint()
        c_tl = self._combo.mapToGlobal(QtCore.QPoint(0, 0))
        c_rect = QtCore.QRect(c_tl, self._combo.size())
        if c_rect.contains(gpos):
            self._combo._suppress_press_until = time.monotonic() + 0.25
        self.close()
        e.accept()

    def mouseMoveEvent(self, e):
        idx = self._idx_at(e.position().toPoint())
        if idx != self._hover_idx:
            self._hover_idx = idx
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            pos = e.position().toPoint()
            if self.rect().contains(pos):
                idx = self._idx_at(pos)
                self._pressed_inside = False
                self.close()
                if idx >= 0:
                    self.picked.emit(idx)
                e.accept()
                return
            # 在 ComboBox 本体上单击打开后的松手事件：鼠标仍在浮窗外且未在浮窗内按下，保持展开不关闭
            self._pressed_inside = False
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        k = e.key()
        n = self._combo.count()
        if k == Qt.Key.Key_Escape:
            self.close()
            e.accept()
            return
        if k in (Qt.Key.Key_Down, Qt.Key.Key_Up) and n > 0:
            step = 1 if k == Qt.Key.Key_Down else -1
            base = self._hover_idx if 0 <= self._hover_idx < n else self._combo.currentIndex()
            self._hover_idx = max(0, min(n - 1, base + step))
            self.update()
            e.accept()
            return
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            idx = self._hover_idx
            self.close()
            if 0 <= idx < n:
                self.picked.emit(idx)
            e.accept()
            return
        super().keyPressEvent(e)

    def wheelEvent(self, e):
        # 抽屉展开时拦截滚轮，避免穿透至底层设置页 ScrollArea 导致选择框与抽屉错位
        e.accept()

    def hideEvent(self, e):
        self._anim.stop()
        self._pressed_inside = False
        super().hideEvent(e)
        self.closed.emit()

    def paintEvent(self, e):
        try:
            _ = self._combo.count()
        except RuntimeError:
            return
        t = resolve_theme(self._combo)
        p = painter(self)
        p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_Source)
        p.fillRect(self.rect(), Qt.GlobalColor.transparent)
        p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_SourceOver)

        w = float(self.width())
        h = float(self.height())
        cur_h = max(8.0, min(h, self._anim_h if self._anim_h > 0 else h))
        if self._open_up:
            p.setClipRect(QtCore.QRectF(0.0, h - cur_h, w, cur_h))
        else:
            p.setClipRect(QtCore.QRectF(0.0, 0.0, w, cur_h))

        pad = 0.7
        rad = 9.0
        aligned_w = float(getattr(self, "_aligned_w", 0))
        bg = QtGui.QColor(34, 36, 44) if t.dark else QtGui.QColor(255, 255, 255)
        bd = QtGui.QColor(t.on_color())

        fill_path = QtGui.QPainterPath()
        stroke_path = QtGui.QPainterPath()

        if not self._open_up:
            left, top, right, bot = pad, 0.0, w - pad, cur_h - pad
            # 填充区域（顶部直通 y=0 与选择框底边零缝拼接）
            if aligned_w > 0 and w > aligned_w + 1.0:
                seam_r = aligned_w - pad
                fill_path.moveTo(left, top)
                fill_path.lineTo(seam_r, top)
                fill_path.lineTo(seam_r, pad)
                fill_path.lineTo(right - rad, pad)
                fill_path.quadTo(right, pad, right, pad + rad)
                fill_path.lineTo(right, bot - rad)
                fill_path.quadTo(right, bot, right - rad, bot)
                fill_path.lineTo(left + rad, bot)
                fill_path.quadTo(left, bot, left, bot - rad)
                fill_path.closeSubpath()

                stroke_path.moveTo(left, top)
                stroke_path.lineTo(left, bot - rad)
                stroke_path.quadTo(left, bot, left + rad, bot)
                stroke_path.lineTo(right - rad, bot)
                stroke_path.quadTo(right, bot, right, bot - rad)
                stroke_path.lineTo(right, pad + rad)
                stroke_path.quadTo(right, pad, right - rad, pad)
                stroke_path.lineTo(seam_r, pad)
            else:
                fill_path.moveTo(left, top)
                fill_path.lineTo(right, top)
                fill_path.lineTo(right, bot - rad)
                fill_path.quadTo(right, bot, right - rad, bot)
                fill_path.lineTo(left + rad, bot)
                fill_path.quadTo(left, bot, left, bot - rad)
                fill_path.closeSubpath()

                stroke_path.moveTo(left, top)
                stroke_path.lineTo(left, bot - rad)
                stroke_path.quadTo(left, bot, left + rad, bot)
                stroke_path.lineTo(right - rad, bot)
                stroke_path.quadTo(right, bot, right, bot - rad)
                stroke_path.lineTo(right, top)
                if aligned_w <= 0:
                    stroke_path.lineTo(left, top)
        else:
            left, top, right, bot = pad, h - cur_h + pad, w - pad, h
            fill_path.moveTo(left, bot)
            fill_path.lineTo(left, top + rad)
            fill_path.quadTo(left, top, left + rad, top)
            fill_path.lineTo(right - rad, top)
            fill_path.quadTo(right, top, right, top + rad)
            fill_path.lineTo(right, bot)
            fill_path.closeSubpath()

            stroke_path.moveTo(left, bot)
            stroke_path.lineTo(left, top + rad)
            stroke_path.quadTo(left, top, left + rad, top)
            stroke_path.lineTo(right - rad, top)
            stroke_path.quadTo(right, top, right, top + rad)
            stroke_path.lineTo(right, bot)
            if aligned_w <= 0 or w > aligned_w + 1.0:
                stroke_path.lineTo(max(left, aligned_w - pad), bot)

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawPath(fill_path)

        pen = QtGui.QPen(bd, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(stroke_path)

        # 抽屉衔接内部分隔细线
        sep = QtGui.QColor(255, 255, 255, 22) if t.dark else QtGui.QColor(0, 0, 0, 16)
        p.setPen(QtGui.QPen(sep, 1.0))
        seam_w = aligned_w if aligned_w > 0 else w
        seam_y = (h - 0.5) if self._open_up else 0.5
        p.drawLine(QtCore.QPointF(10.0, seam_y), QtCore.QPointF(seam_w - 10.0, seam_y))

        cur = self._combo.currentIndex()
        sel_bg = QtGui.QColor(255, 255, 255, 22) if t.dark else QtGui.QColor(0, 0, 0, 12)
        fg = t.text()
        n = self._combo.count()
        for i in range(n):
            ir = QtCore.QRectF(5.0, 4.0 + i * 30.0, w - 10.0, 30.0)
            if i == self._hover_idx:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(sel_bg)
                p.drawRoundedRect(ir, 6.5, 6.5)
            f = ui_font(13, W.DemiBold if i == cur else W.Normal)
            p.setFont(f)
            p.setPen(t.on_color() if i == cur else fg)
            p.drawText(
                ir.adjusted(8.0, 0.0, -8.0, 0.0),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                self._combo.itemText(i),
            )


class ComboBox(QtWidgets.QComboBox):
    """主题化一体抽屉式下拉框：支持 (value, label) 键值对绑定（默认宽度 196px）。"""
    value_changed = QtCore.Signal(object)

    def __init__(self, items: list[tuple[object, str]] | None = None, parent=None, width: int = 196):
        super().__init__(parent)
        self.setFixedHeight(32)
        self.setFixedWidth(width)
        self.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setFont(ui_font(13))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        if items:
            self.set_items(items)
        self._popup: _ComboPopup | None = None
        self._popup_open = False
        self._popup_up = False
        self._arrow_prog = 0.0
        self._suppress_press_until = 0.0
        self.currentIndexChanged.connect(self._on_idx)
        _bind_theme_slot(self, self._style)
        self._style()

    def _set_popup_state(self, is_open: bool, open_up: bool = False):
        self._popup_open = bool(is_open)
        self._popup_up = bool(open_up)
        if not is_open:
            self._arrow_prog = 0.0
        self.update()

    def _set_arrow_progress(self, prog: float):
        self._arrow_prog = prog
        self.update()

    def wheelEvent(self, e):
        if self._popup is not None and self._popup.isVisible():
            super().wheelEvent(e)
        else:
            e.ignore()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            if not self.isEnabled():
                e.ignore()
                return
            if time.monotonic() < self._suppress_press_until:
                self._suppress_press_until = 0.0
                e.accept()
                return
            if self._popup is not None and self._popup.isVisible():
                self.hidePopup()
            else:
                self.showPopup()
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.mousePressEvent(e)
            return
        super().mouseDoubleClickEvent(e)

    def hideEvent(self, e):
        if self._popup is not None and self._popup.isVisible():
            self._popup.close()
        super().hideEvent(e)

    def showPopup(self):
        if self.count() <= 0 or not self.isEnabled():
            return
        if self._popup is None:
            p = _ComboPopup(self)
            p.picked.connect(self._pick_popup_index)
            p.closed.connect(self._on_popup_hidden)
            self.destroyed.connect(p.close)
            self.destroyed.connect(p.deleteLater)
            self._popup = p
        self._popup.open_for(self)

    def hidePopup(self):
        if self._popup is not None and self._popup.isVisible():
            self._popup.close()

    def _pick_popup_index(self, idx: int):
        if 0 <= idx < self.count():
            self.setCurrentIndex(idx)

    def _on_popup_hidden(self):
        self._set_popup_state(False, False)
        if self.hasFocus():
            self.clearFocus()
        self.update()

    def set_items(self, items: list[tuple[object, str]]):
        self.blockSignals(True)
        self.clear()
        for val, label in items:
            self.addItem(label, val)
        self.blockSignals(False)
        self.update()

    def current_value(self):
        return self.currentData()

    def set_value(self, val):
        for i in range(self.count()):
            if self.itemData(i) == val:
                if self.currentIndex() != i:
                    self.setCurrentIndex(i)
                break

    def _on_idx(self, _):
        self.value_changed.emit(self.currentData())
        if self.hasFocus():
            self.clearFocus()
        self.update()

    def _style(self):
        self.update()

    def paintEvent(self, e):
        t = resolve_theme(self)
        p = painter(self)
        w = float(self.width())
        h = float(self.height())
        pad = 0.7
        rad = 9.0
        hovered = self.isEnabled() and self.underMouse()

        if self._popup_open:
            bg = QtGui.QColor(34, 36, 44) if t.dark else QtGui.QColor(255, 255, 255)
            bd = QtGui.QColor(t.on_color())
            fill_path = QtGui.QPainterPath()
            stroke_path = QtGui.QPainterPath()
            if not self._popup_up:
                left, top, right, bot = pad, pad, w - pad, h
                fill_path.moveTo(left, bot)
                fill_path.lineTo(left, top + rad)
                fill_path.quadTo(left, top, left + rad, top)
                fill_path.lineTo(right - rad, top)
                fill_path.quadTo(right, top, right, top + rad)
                fill_path.lineTo(right, bot)
                fill_path.closeSubpath()

                stroke_path.moveTo(left, bot)
                stroke_path.lineTo(left, top + rad)
                stroke_path.quadTo(left, top, left + rad, top)
                stroke_path.lineTo(right - rad, top)
                stroke_path.quadTo(right, top, right, top + rad)
                stroke_path.lineTo(right, bot)
            else:
                left, top, right, bot = pad, 0.0, w - pad, h - pad
                fill_path.moveTo(left, top)
                fill_path.lineTo(right, top)
                fill_path.lineTo(right, bot - rad)
                fill_path.quadTo(right, bot, right - rad, bot)
                fill_path.lineTo(left + rad, bot)
                fill_path.quadTo(left, bot, left, bot - rad)
                fill_path.closeSubpath()

                stroke_path.moveTo(left, top)
                stroke_path.lineTo(left, bot - rad)
                stroke_path.quadTo(left, bot, left + rad, bot)
                stroke_path.lineTo(right - rad, bot)
                stroke_path.quadTo(right, bot, right, bot - rad)
                stroke_path.lineTo(right, top)

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawPath(fill_path)

            pen = QtGui.QPen(bd, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap, Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(stroke_path)
        else:
            r = QtCore.QRectF(pad, pad, w - pad * 2.0, h - pad * 2.0)
            if hovered:
                bg = QtGui.QColor(255, 255, 255, 22) if t.dark else QtGui.QColor(0, 0, 0, 16)
            else:
                bg = QtGui.QColor(255, 255, 255, 16) if t.dark else QtGui.QColor(0, 0, 0, 11)
            p.setBrush(bg)
            if hovered or self.hasFocus():
                p.setPen(QtGui.QPen(t.on_color(), 1.4))
            else:
                p.setPen(QtGui.QPen(t.text(0.14), 1.0))
            p.drawRoundedRect(r, rad, rad)

        # 绘制当前选中文本
        txt = self.currentText()
        if txt:
            p.setFont(self.font())
            fg = t.text() if self.isEnabled() else t.text3()
            tr = QtCore.QRectF(12.0, 0.0, max(10.0, w - 40.0), h)
            fm = QtGui.QFontMetrics(self.font())
            elided = fm.elidedText(txt, Qt.TextElideMode.ElideRight, int(tr.width()))
            p.setPen(fg)
            p.drawText(tr, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)

        # 绘制右侧可平滑翻转的箭头（prog=0 朝下 ∨，prog=1 朝上 ∧）
        col = t.on_color() if self._popup_open else (t.text() if (hovered or self.hasFocus()) else (t.text2() if self.isEnabled() else t.text3()))
        pen = QtGui.QPen(col, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        cx = w - 15.0
        cy = h / 2.0 + 0.3
        prog = self._arrow_prog if self._popup_open else 0.0
        dy = 2.1 * (1.0 - 2.0 * prog)
        chev = QtGui.QPainterPath()
        chev.moveTo(cx - 4.0, cy - dy)
        chev.lineTo(cx, cy + dy)
        chev.lineTo(cx + 4.0, cy - dy)
        p.drawPath(chev)


def _init_spinbox_common(box: QtWidgets.QAbstractSpinBox, suffix: str, width: int):
    """统一初始化主题化 SpinBox / DoubleSpinBox 的尺寸、内嵌单位边距与信号绑定。"""
    box._unit_text = (suffix or "").strip()
    box.setFixedHeight(32)
    box.setFixedWidth(width)
    box.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
    box.setFont(ui_font(13, num=True))
    le = box.lineEdit()
    if le is not None:
        right_margin = 24
        if box._unit_text:
            fm = QtGui.QFontMetrics(ui_font(12, W.Medium))
            right_margin += fm.horizontalAdvance(box._unit_text) + 10
        le.setTextMargins(8, 0, right_margin, 0)


def _style_spinbox_common(box: QtWidgets.QAbstractSpinBox, cls_name: str):
    t = resolve_theme(box)
    bg = "rgba(255,255,255,16)" if t.dark else "rgba(0,0,0,11)"
    fg = t.qss_color(t.text())
    fc = t.qss_color(t.on_color())
    box.setStyleSheet(
        f"{cls_name}{{background:{bg};border:1px solid transparent;border-radius:9px;"
        f"padding:0 6px;color:{fg};}}"
        f"{cls_name}:hover{{background:rgba({'255,255,255,22' if t.dark else '0,0,0,16'});}}"
        f"{cls_name}:focus{{border:1.5px solid {fc};}}"
        f"{cls_name}::up-button,{cls_name}::down-button{{width:20px;border:none;background:transparent;}}"
    )


def _paint_spinbox_overlay(box: QtWidgets.QAbstractSpinBox):
    """在 SpinBox 内侧右侧绘制单位文字与极简矢量上下微调箭头（无多余竖线）。"""
    p = painter(box)
    t = resolve_theme(box)
    h = box.height()
    w = box.width()
    btn_x = w - 24

    arrow_c = QtGui.QColor(t.text2(0.75))
    p.setPen(QtGui.QPen(arrow_c, 1.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    cx = w - 12.5
    cy_up = h * 0.35
    p.drawPolyline([QtCore.QPointF(cx - 2.8, cy_up + 1.4), QtCore.QPointF(cx, cy_up - 1.4), QtCore.QPointF(cx + 2.8, cy_up + 1.4)])
    cy_dn = h * 0.65
    p.drawPolyline([QtCore.QPointF(cx - 2.8, cy_dn - 1.4), QtCore.QPointF(cx, cy_dn + 1.4), QtCore.QPointF(cx + 2.8, cy_dn - 1.4)])

    unit = getattr(box, "_unit_text", "")
    if unit:
        p.setFont(ui_font(12, W.Medium))
        p.setPen(t.text2(0.76))
        fm = p.fontMetrics()
        uw = fm.horizontalAdvance(unit)
        ur = QtCore.QRectF(btn_x - uw - 6, 0, uw, h)
        p.drawText(ur, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, unit)


class SpinBox(QtWidgets.QSpinBox):
    """主题化整数微调框（默认宽度 196px，支持框内右侧内嵌单位）。"""
    def __init__(self, min_v: int = 0, max_v: int = 9999, step: int = 1, suffix: str = "", parent=None, width: int = 196):
        super().__init__(parent)
        self.setRange(min_v, max_v)
        self.setSingleStep(step)
        _init_spinbox_common(self, suffix, width)
        _bind_theme_slot(self, self._style)
        self._style()

    def wheelEvent(self, e):
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()

    def _style(self):
        _style_spinbox_common(self, "QSpinBox")

    def paintEvent(self, e):
        super().paintEvent(e)
        _paint_spinbox_overlay(self)


class DoubleSpinBox(QtWidgets.QDoubleSpinBox):
    """主题化浮点数微调框（默认宽度 196px，支持框内右侧内嵌单位）。"""
    def __init__(self, min_v: float = 0.0, max_v: float = 100.0, step: float = 0.05, decimals: int = 2,
                 suffix: str = "", parent=None, width: int = 196):
        super().__init__(parent)
        self.setDecimals(decimals)
        self.setRange(min_v, max_v)
        self.setSingleStep(step)
        _init_spinbox_common(self, suffix, width)
        _bind_theme_slot(self, self._style)
        self._style()

    def wheelEvent(self, e):
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()

    def _style(self):
        _style_spinbox_common(self, "QDoubleSpinBox")

    def paintEvent(self, e):
        super().paintEvent(e)
        _paint_spinbox_overlay(self)


class SettingRow(Card):
    """标准设置项卡片行：
    - 最小高度 60px，说明文字使用原生 QLabel 自动折行，绝不用省略号截断；
    - 支持就地展示校验错误信息（set_error）；
    - 响应式布局：当内容区宽度小于 640px（卡片宽 < 580px）时，右侧控件自动移到说明文字下方。
    """
    def __init__(self, title: str, subtitle: str = "", control: QtWidgets.QWidget | None = None,
                 badge: str = "", parent=None):
        super().__init__(parent, radius=14, alpha=1.0)
        self.setMinimumHeight(58 if subtitle else 48)
        self.control = control
        self._stacked_mode = False

        self.title_lbl = QtWidgets.QLabel(title, self)
        self.title_lbl.setFont(ui_font(13.5, W.DemiBold))
        self.title_lbl.setWordWrap(True)

        top_items: list = [self.title_lbl]
        if badge:
            self.badge_lbl = Label(badge, 11, W.Medium, 2, color=resolve_theme(self).on_color())
            top_items.append(self.badge_lbl)
        top_items.append(None)
        left_items: list = [hbox(*top_items, spacing=8)]

        self.sub_lbl: QtWidgets.QLabel | None = None
        if subtitle:
            self.sub_lbl = QtWidgets.QLabel(subtitle, self)
            self.sub_lbl.setFont(ui_font(12, W.Normal))
            self.sub_lbl.setWordWrap(True)
            self.sub_lbl.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Preferred)
            left_items.append(self.sub_lbl)

        self.err_lbl = QtWidgets.QLabel("", self)
        self.err_lbl.setFont(ui_font(11.5, W.Medium))
        self.err_lbl.setWordWrap(True)
        self.err_lbl.hide()
        left_items.append(self.err_lbl)

        self._left_lay = vbox(*left_items, spacing=4)
        self._ctrl_wrap = QtWidgets.QWidget(self)
        self._unit_lbl: QtWidgets.QLabel | None = None
        self._grouped = False
        self._show_divider = False
        self._ctrl_lay = hbox(control, spacing=0, margins=(0, 0, 0, 0)) if control is not None else hbox()
        self._ctrl_wrap.setLayout(self._ctrl_lay)

        self._main_lay = QtWidgets.QBoxLayout(QtWidgets.QBoxLayout.Direction.LeftToRight, self)
        self._main_lay.setContentsMargins(16, 12, 16, 12)
        self._main_lay.setSpacing(14)
        self._main_lay.addLayout(self._left_lay, 1)
        if control is not None:
            self._main_lay.addWidget(self._ctrl_wrap, 0, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)

        _bind_theme_slot(self, self._style_labels)
        self._style_labels()

    def set_grouped(self, grouped: bool, show_divider: bool = False):
        """切换极简扁平分组模式：去掉外框与圆角卡片底，行间仅保留极淡 1px 分割线。"""
        self._grouped = bool(grouped)
        self._show_divider = bool(show_divider)
        if self._grouped:
            self._main_lay.setContentsMargins(4, 13, 4, 13)
        else:
            self._main_lay.setContentsMargins(16, 12, 16, 12)
        self.update()

    def paintEvent(self, e):
        if not self._grouped:
            super().paintEvent(e)
            return
        if self._show_divider:
            p = painter(self)
            t = resolve_theme(self)
            line_c = QtGui.QColor(255, 255, 255, 11) if t.dark else QtGui.QColor(0, 0, 0, 10)
            p.setPen(QtGui.QPen(line_c, 1.0))
            p.drawLine(QtCore.QPointF(4, 0.5), QtCore.QPointF(max(4, self.width() - 4), 0.5))

    def _style_labels(self):
        t = resolve_theme(self)
        self.title_lbl.setStyleSheet(f"QLabel{{color:{t.qss_color(t.text())};background:transparent;}}")
        if self.sub_lbl is not None:
            sub_c = t.text2(0.84 if not t.dark else 0.76)
            self.sub_lbl.setStyleSheet(f"QLabel{{color:{t.qss_color(sub_c)};background:transparent;}}")
        self.err_lbl.setStyleSheet(f"QLabel{{color:{t.qss_color(t.up())};background:transparent;}}")
        if hasattr(self, "badge_lbl") and self.badge_lbl is not None:
            self.badge_lbl.set_color(t.on_color())

    def set_error(self, msg: str):
        msg = (msg or "").strip()
        if msg:
            self.err_lbl.setText(msg)
            self.err_lbl.show()
        else:
            self.err_lbl.clear()
            self.err_lbl.hide()
        self.updateGeometry()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.control is None:
            return
        # 内容区宽度 < 640px（扣除左右边距后卡片宽 < 580px）时，将控件移至说明文字下方
        want_stack = self.width() < 580
        if want_stack != self._stacked_mode:
            self._stacked_mode = want_stack
            if want_stack:
                self._main_lay.setDirection(QtWidgets.QBoxLayout.Direction.TopToBottom)
                self._main_lay.setSpacing(8)
                self._main_lay.setAlignment(self._ctrl_wrap, Qt.AlignmentFlag.AlignLeft)
            else:
                self._main_lay.setDirection(QtWidgets.QBoxLayout.Direction.LeftToRight)
                self._main_lay.setSpacing(14)
                self._main_lay.setAlignment(self._ctrl_wrap, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)


class SettingGroup(QtWidgets.QWidget):
    """极简扁平分组容器：直接铺在纯净主背景上，不绘制外层卡片框，仅靠留白与行间极淡细线区隔。"""
    def __init__(self, *rows: SettingRow, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self._rows: list[SettingRow] = []
        for idx, row in enumerate(rows):
            row.setParent(self)
            row.set_grouped(True, show_divider=(idx > 0))
            lay.addWidget(row)
            self._rows.append(row)


class ConfirmDialog(QtWidgets.QDialog):
    """主题化轻量确认/提示对话框。"""
    def __init__(self, title: str, message: str, confirm_text: str = "确定", cancel_text: str | None = "取消", parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setFixedWidth(380)
        t_lbl = Label(title, 15, W.DemiBold, 1)
        m_lbl = Label(message, 13, W.Normal, 2, wrap=True)
        m_lbl.setMinimumHeight(44)
        btns = [None]
        if cancel_text:
            btn_cancel = PillButton(cancel_text, height=32)
            btn_cancel.clicked.connect(self.reject)
            btns.append(btn_cancel)
        btn_ok = PillButton(confirm_text, height=32, primary=True)
        btn_ok.clicked.connect(self.accept)
        btns.append(btn_ok)
        self.setLayout(vbox(t_lbl, m_lbl, 8, hbox(*btns, spacing=10), spacing=10, margins=(20, 18, 20, 18)))
        _bind_theme_slot(self, self._style)
        self._style()

    def _style(self):
        t = resolve_theme(self)
        bg = "#1e2028" if t.dark else "#f5f6fa"
        fg = "#ffffff" if t.dark else "#14161c"
        self.setStyleSheet(f"QDialog{{background:{bg};color:{fg};}}")

    @classmethod
    def ask(cls, parent, title: str, message: str, confirm_text: str = "确定") -> bool:
        dlg = cls(title, message, confirm_text=confirm_text, cancel_text="取消", parent=parent)
        return dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted

    @classmethod
    def info(cls, parent, title: str, message: str):
        dlg = cls(title, message, confirm_text="知道了", cancel_text=None, parent=parent)
        dlg.exec()


_ = math
