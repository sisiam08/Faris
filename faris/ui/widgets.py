"""Shared FARIS widgets: HUD glass panels, navigation buttons, status pills,
animated typing/voice indicators, cards, empty states and a responsive grid."""
from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap, QRadialGradient)
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QSizePolicy, QVBoxLayout,
                               QWidget)

from faris.ui import icons, theme as theme_mod

_TOKENS = theme_mod.DARK


def set_tokens(tokens) -> None:
    global _TOKENS
    _TOKENS = tokens


def tokens():
    return _TOKENS


def repolish(widget: QWidget) -> None:
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


def set_state(widget: QWidget, state: str) -> None:
    widget.setProperty("state", state)
    repolish(widget)


def set_kind(widget: QWidget, kind: str) -> None:
    widget.setProperty("kind", kind)
    repolish(widget)


class NavButton(QPushButton):
    def __init__(self, key: str, label: str, icon_name: str, *, color: str,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.key = key
        self.label = label
        self.icon_name = icon_name
        self._icon_color = color
        self._active_color = theme_mod.DARK.accent
        self._idle_color = color
        self.setObjectName("NavButton")
        self.setCheckable(True)
        self.setAutoExclusive(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(42)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setIconSize(QSize(18, 18))
        self.setIcon(icons.icon(icon_name, color, 18))
        self.setText(label)
        self.setToolTip(label)
        self._collapsed = False

    def set_icon_color(self, color: str) -> None:
        self._idle_color = color
        self._icon_color = color
        self.setIcon(icons.icon(self.icon_name, color, 18))

    def set_active(self, active: bool, accent: str, idle: str) -> None:
        self._active_color = accent
        self._idle_color = idle
        color = accent if active else idle
        if color != self._icon_color:
            self._icon_color = color
            self.setIcon(icons.icon(self.icon_name, color, 18))

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = collapsed
        self.setText("" if collapsed else self.label)
        self.setToolTip(self.label)


class StatusPill(QFrame):
    def __init__(self, text: str = "", state: str = "muted",
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("StatusPill")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(11, 5, 12, 5)
        lay.setSpacing(7)
        self.dot = QLabel("")
        self.dot.setObjectName("PillDot")
        self.dot.setProperty("state", state)
        self.text_label = QLabel(text)
        self.text_label.setObjectName("PillText")
        lay.addWidget(self.dot)
        lay.addWidget(self.text_label)
        self._state = state
        self.set_state(text, state)

    def set_state(self, text: str, state: str) -> None:
        self._state = state
        self.text_label.setText(text)
        self.setProperty("state", state)
        self.dot.setProperty("state", state)
        repolish(self)
        repolish(self.dot)
        repolish(self.text_label)

    @property
    def state(self) -> str:
        return self._state

    @property
    def text(self) -> str:
        return self.text_label.text()


class Card(QFrame):
    """Glassmorphism HUD panel with luminous cyan borders and corner brackets."""

    def __init__(self, title: str = "", hint: str = "",
                 parent: QWidget | None = None, *, primary: bool = False):
        super().__init__(parent)
        self.setObjectName("Card")
        self.primary = primary
        self.setProperty("primary", primary)
        self._animations_enabled = True
        self._phase = 0.0
        self._last_tick: float | None = None
        self._bg_cache: QPixmap | None = None
        self._bg_key: tuple | None = None
        self._sweep_timer = QTimer(self)
        self._sweep_timer.setInterval(90)
        self._sweep_timer.timeout.connect(self._sweep_tick)
        if primary:
            self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(18, 16, 18, 16)
        self.body.setSpacing(10)
        self.title_label: QLabel | None = None
        self.hint_label: QLabel | None = None
        if title:
            self.title_label = QLabel(title)
            self.title_label.setObjectName("CardTitle")
            self.body.addWidget(self.title_label)
        if hint:
            self.hint_label = QLabel(hint)
            self.hint_label.setObjectName("CardHint")
            self.hint_label.setWordWrap(True)
            self.body.addWidget(self.hint_label)

    def refresh_style(self) -> None:
        self._bg_cache = None
        self._bg_key = None
        self.update()

    # ── primary card border sweep animation ────────────────────────────────
    def set_animations_enabled(self, enabled: bool) -> None:
        self._animations_enabled = bool(enabled)
        self._update_sweep()
        self.update()

    def is_animating(self) -> bool:
        return self._sweep_timer.isActive()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._update_sweep()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._sweep_timer.stop()
        super().hideEvent(event)

    def _update_sweep(self) -> None:
        if self.primary and self._animations_enabled and self.isVisible():
            if not self._sweep_timer.isActive():
                self._last_tick = time.monotonic()
                self._sweep_timer.start()
        else:
            self._sweep_timer.stop()

    def _sweep_tick(self) -> None:
        if not self.primary or not self._animations_enabled or not self.isVisible():
            self._sweep_timer.stop()
            return
        now = time.monotonic()
        last = self._last_tick if self._last_tick is not None else now
        self._phase = (self._phase + max(0.0, min(0.1, now - last)) * 0.55) % 1.0
        self._last_tick = now
        r = self.rect()
        m = 6
        if r.width() > 2 * m and r.height() > 2 * m:
            self.update(QRect(r.left(), r.top(), r.width(), m))
            self.update(QRect(r.left(), r.bottom() - m + 1, r.width(), m))
            self.update(QRect(r.left(), r.top(), m, r.height()))
            self.update(QRect(r.right() - m + 1, r.top(), m, r.height()))
        else:
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        t = _TOKENS
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        if rect.width() <= 4 or rect.height() <= 4:
            p.end()
            return
        radius = 16.0
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)

        if not self.primary:
            self._paint_static(p, rect, path, t)
            p.end()
            return

        key = (self.width(), self.height(), id(t))
        if self._bg_cache is None or self._bg_key != key:
            dpr = max(1.0, float(self.devicePixelRatioF() or 1.0))
            pm = QPixmap(max(1, int(round(self.width() * dpr))),
                         max(1, int(round(self.height() * dpr))))
            pm.setDevicePixelRatio(dpr)
            pm.fill(Qt.GlobalColor.transparent)
            cp = QPainter(pm)
            cp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            self._paint_static(cp, rect, path, t)
            cp.end()
            self._bg_cache = pm
            self._bg_key = key
        p.drawPixmap(0, 0, self._bg_cache)

        # Animated light travelling around the primary card border
        sweep = QLinearGradient(rect.left(), 0.0, rect.right(), 0.0)
        span = max(rect.width(), 60.0)
        pos = self._phase * (span + 180.0) - 90.0
        left_px = rect.left() + pos - 90.0
        x1 = 1.0 if span <= 0 else (left_px - rect.left()) / span
        x2 = 1.0 if span <= 0 else (left_px + 140.0 - rect.left()) / span
        xm = 1.0 if span <= 0 else (left_px + 70.0 - rect.left()) / span
        c0 = QColor(t.core_hi)
        c0.setAlpha(0)
        c1 = QColor(t.core_hi)
        c1.setAlpha(220 if self._animations_enabled else 120)
        c2 = QColor(t.accent)
        c2.setAlpha(0)
        sweep.setColorAt(max(0.0, min(1.0, x1)), c0)
        sweep.setColorAt(max(0.0, min(1.0, xm)), c1)
        sweep.setColorAt(max(0.0, min(1.0, x2)), c2)
        sweep_pen = QPen(sweep, 1.9)
        sweep_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(sweep_pen)
        p.drawPath(path)
        p.end()

    def _paint_static(self, p: QPainter, rect: QRectF,
                      path: QPainterPath, t) -> None:
        # Glass fill: translucent gradient over the navy backdrop
        top = QColor(t.surface)
        top.setAlpha(236)
        bottom = QColor(t.bg)
        bottom.setAlpha(226)
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0.0, top)
        grad.setColorAt(1.0, bottom)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        p.drawPath(path)

        # Subtle cyan light bloom in the top-left corner
        p.save()
        p.setClipPath(path)
        accent = QColor(t.accent)
        accent.setAlpha(22 if self.primary else 13)
        bloom = QRadialGradient(QPointF(rect.left() + 30, rect.top()),
                                max(rect.width() * 0.65, 140))
        bloom.setColorAt(0.0, accent)
        accent.setAlpha(0)
        bloom.setColorAt(1.0, accent)
        p.setBrush(bloom)
        p.drawRect(rect)
        p.restore()

        # Luminous border: soft outer glow + crisp 1px line
        p.setBrush(Qt.BrushStyle.NoBrush)
        glow_color = QColor(t.accent)
        glow_color.setAlpha(34 if self.primary else 12)
        glow_pen = QPen(glow_color)
        glow_pen.setWidthF(5.4 if self.primary else 4.4)
        p.setPen(glow_pen)
        p.drawPath(path)
        line = QColor(t.accent)
        line.setAlpha(165 if self.primary else 62)
        pen = QPen(line)
        pen.setWidthF(1.3 if self.primary else 1.1)
        p.setPen(pen)
        p.drawPath(path)

        # Top light edge
        edge = QLinearGradient(rect.left() + rect.width() * 0.08, 0,
                               rect.left() + rect.width() * 0.62, 0)
        hi = QColor(t.accent)
        hi.setAlpha(170 if self.primary else 90)
        edge.setColorAt(0.0, hi)
        hi2 = QColor(t.accent_2)
        hi2.setAlpha(0)
        edge.setColorAt(1.0, hi2)
        edge_pen = QPen(edge, 1.3)
        p.setPen(edge_pen)
        y = rect.top() + 1.2
        p.drawLine(QPointF(rect.left() + 16, y),
                   QPointF(rect.right() - 16, y))

        # Corner brackets (HUD accent)
        b = QColor(t.accent)
        b.setAlpha(200 if self.primary else 110)
        bpen = QPen(b)
        bpen.setWidthF(1.6 if self.primary else 1.2)
        bpen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(bpen)
        ln = 13.0 if self.primary else 9.0
        m = 7.0
        corners = [(rect.left(), rect.top(), 1, 1),
                   (rect.right(), rect.top(), -1, 1),
                   (rect.left(), rect.bottom(), 1, -1),
                   (rect.right(), rect.bottom(), -1, -1)]
        for i, (x, y, dx, dy) in enumerate(corners):
            if not self.primary and i in (1, 3):
                continue
            p.drawLine(QPointF(x + dx * m, y + dy * (m + ln)),
                       QPointF(x + dx * m, y + dy * m))
            p.drawLine(QPointF(x + dx * m, y + dy * m),
                       QPointF(x + dx * (m + ln), y + dy * m))


class Badge(QLabel):
    def __init__(self, text: str, kind: str = "", parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setObjectName("Badge")
        self.set_kind(kind)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

    def set_kind(self, kind: str) -> None:
        self.setProperty("kind", kind)
        repolish(self)


class SectionTitle(QLabel):
    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(text.upper(), parent)
        self.setObjectName("SectionTitle")


class IconButton(QPushButton):
    def __init__(self, icon_name: str, tooltip: str, color: str,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.icon_name = icon_name
        self._color = color
        self.setObjectName("IconButton")
        self.setIcon(icons.icon(icon_name, color, 18))
        self.setIconSize(QSize(18, 18))
        self.setFixedSize(34, 34)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tooltip)
        self.setAccessibleName(tooltip)

    def set_icon_color(self, color: str) -> None:
        self._color = color
        self.setIcon(icons.icon(self.icon_name, color, 18))


class EmptyState(QWidget):
    def __init__(self, icon_name: str, title: str, text: str, *,
                 color: str, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 32, 24, 32)
        lay.setSpacing(10)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon_name = icon_name
        self._icon_color = color
        glyph = QLabel("")
        glyph.setObjectName("EmptyGlyph")
        glyph.setFixedSize(68, 68)
        glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        glyph.setPixmap(icons.pixmap(icon_name, color, 30))
        self._glyph = glyph
        self.title_label = QLabel(title)
        self.title_label.setObjectName("EmptyTitle")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text_label = QLabel(text)
        self.text_label.setObjectName("EmptyText")
        self.text_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text_label.setWordWrap(True)
        self.text_label.setMaximumWidth(460)
        lay.addWidget(glyph, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(self.title_label)
        lay.addWidget(self.text_label, 0, Qt.AlignmentFlag.AlignHCenter)

    def set_icon_color(self, color: str) -> None:
        if color == self._icon_color:
            return
        self._icon_color = color
        self._glyph.setPixmap(icons.pixmap(self._icon_name, color, 30))


class StatTile(Card):
    def __init__(self, label: str, value: str = "0", hint: str = "",
                 parent: QWidget | None = None):
        super().__init__(parent=parent)
        self._hover = False
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.body.setContentsMargins(16, 14, 16, 14)
        self.body.setSpacing(2)
        self.value_label = QLabel(str(value))
        self.value_label.setObjectName("StatValue")
        self.label_widget = QLabel(label)
        self.label_widget.setObjectName("StatLabel")
        self.hint_widget = QLabel(hint)
        self.hint_widget.setObjectName("StatHint")
        self.hint_widget.setVisible(bool(hint))
        self.body.addWidget(self.value_label)
        self.body.addWidget(self.label_widget)
        self.body.addWidget(self.hint_widget)
        self.setMinimumWidth(150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_value(self, value, hint: str | None = None) -> None:
        self.value_label.setText(str(value))
        if hint is not None:
            self.hint_widget.setText(hint)
            self.hint_widget.setVisible(bool(hint))

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()

    def _paint_static(self, p: QPainter, rect: QRectF,
                      path: QPainterPath, t) -> None:
        super()._paint_static(p, rect, path, t)
        strength = 1.55 if self._hover else 1.0
        p.save()
        p.setBrush(Qt.BrushStyle.NoBrush)
        for width, alpha in ((13.0, 22), (8.0, 42), (3.4, 92)):
            glow = QColor(t.accent)
            glow.setAlpha(int(alpha * strength))
            pen = QPen(glow)
            pen.setWidthF(width)
            p.setPen(pen)
            p.drawPath(path)
        inner = QColor(t.core_hi)
        inner.setAlpha(int(105 * strength))
        pen = QPen(inner)
        pen.setWidthF(1.2)
        p.setPen(pen)
        p.drawPath(path)
        p.restore()


class ResponsiveGrid(QWidget):
    """Re-flows its child widgets into as many columns as fit."""

    def __init__(self, min_column_width: int = 170, spacing: int = 12,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self._min_col = min_column_width
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(spacing)
        self._items: list[QWidget] = []
        self._columns = 0

    def add_widget(self, widget: QWidget) -> None:
        self._items.append(widget)
        self._reflow(force=True)

    def _columns_for_width(self, width: int) -> int:
        width = max(width, self._min_col)
        return max(1, min(len(self._items) or 1, width // self._min_col))

    def _reflow(self, force: bool = False) -> None:
        cols = self._columns_for_width(self.width())
        if not force and cols == self._columns:
            return
        self._columns = cols
        while self._grid.count():
            self._grid.takeAt(0)
        for i, w in enumerate(self._items):
            self._grid.addWidget(w, i // cols, i % cols)
        for c in range(cols):
            self._grid.setColumnStretch(c, 1)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._reflow()


class TypingIndicator(QWidget):
    """Three pulsing dots while waiting, a pulsing cursor while streaming."""

    def __init__(self, color: str | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self._color = color or _TOKENS.accent
        self._mode = "dots"
        self._phase = 0.0
        self._enabled = True
        self._last = None
        self.setFixedHeight(16)
        self.setMinimumWidth(38)
        self.setMaximumWidth(56)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._timer = QTimer(self)
        self._timer.setInterval(60)
        self._timer.timeout.connect(self._tick)
        self.hide()

    def set_color(self, color: str) -> None:
        self._color = color
        self.update()

    def set_animations_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self._update_timer()
        self.update()

    def start(self, mode: str = "dots") -> None:
        self._mode = mode
        self.show()
        self._update_timer()
        self.update()

    def set_mode(self, mode: str) -> None:
        if mode == self._mode:
            return
        self._mode = mode
        self.update()

    def stop(self) -> None:
        self._timer.stop()
        self.hide()

    def is_animating(self) -> bool:
        return self._timer.isActive()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._update_timer()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def _update_timer(self) -> None:
        if self._enabled and self.isVisible():
            if not self._timer.isActive():
                self._last = time.monotonic()
                self._timer.start()
        else:
            self._timer.stop()

    def _tick(self) -> None:
        if not self._enabled or not self.isVisible():
            self._timer.stop()
            return
        now = time.monotonic()
        last = self._last if self._last is not None else now
        self._phase += max(0.0, min(0.1, now - last)) * 2.2
        self._last = now
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        c = QColor(self._color)
        if self._mode == "cursor":
            alpha = 120 + int(110 * (0.5 + 0.5 * math.sin(self._phase * 2.0)))
            c.setAlpha(alpha)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(QRectF(2, 2.5, 3.4, 11.5), 1.4, 1.4)
        else:
            for i in range(3):
                a = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(self._phase * 1.6 - i * 0.9))
                c.setAlpha(int(60 + 170 * a))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(c)
                p.drawEllipse(QPointF(7 + i * 11, 8), 2.4, 2.4)
        p.end()


class VoiceWave(QWidget):
    """Compact animated waveform reflecting voice/assistant activity."""

    ENERGY = {"idle": 0.14, "armed": 0.28, "listening": 0.9,
              "processing": 0.55, "speaking": 1.0, "error": 0.35,
              "offline": 0.04}

    def __init__(self, color: str | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self._color = color or _TOKENS.accent
        self._state = "idle"
        self._phase = 0.0
        self._level = 0.0
        self._enabled = True
        self._last = None
        self.setFixedSize(82, 26)
        self.setAccessibleName("Voice activity waveform")
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._tick)

    def set_color(self, color: str) -> None:
        self._color = color
        self.update()

    def set_state(self, state: str) -> None:
        if state not in self.ENERGY:
            state = "idle"
        self._state = state
        self._update_timer()
        self.update()

    @property
    def state(self) -> str:
        return self._state

    @property
    def level(self) -> float:
        return self._level

    def set_level(self, level: float) -> None:
        try:
            level = max(0.0, min(1.0, float(level)))
        except Exception:  # noqa: BLE001
            level = 0.0
        if abs(level - self._level) < 0.002:
            return
        self._level = level
        self.update()

    def set_animations_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self._update_timer()
        self.update()

    def is_animating(self) -> bool:
        return self._timer.isActive()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._update_timer()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def _update_timer(self) -> None:
        if self._enabled and self.isVisible():
            if not self._timer.isActive():
                self._last = time.monotonic()
                self._timer.start()
        else:
            self._timer.stop()

    def _tick(self) -> None:
        if not self._enabled or not self.isVisible():
            self._timer.stop()
            return
        now = time.monotonic()
        last = self._last if self._last is not None else now
        self._phase += max(0.0, min(0.1, now - last)) * 3.4
        self._last = now
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        n = 11
        if self._state in ("listening", "speaking"):
            energy = 0.06 + 0.94 * self._level
        else:
            energy = self.ENERGY.get(self._state, 0.15)
        base = QColor(self._color)
        if self._state == "listening":
            base = QColor(_TOKENS.success)
        elif self._state == "error":
            base = QColor(_TOKENS.danger)
        elif self._state == "offline":
            base = QColor(_TOKENS.text_faint)
        gap = 3.0
        bw = (w - gap * (n - 1)) / n
        for i in range(n):
            center = i - (n - 1) / 2.0
            env = math.exp(-(center * center) / 14.0)
            wave = 0.5 + 0.5 * math.sin(self._phase + i * 0.85)
            wave2 = 0.5 + 0.5 * math.sin(self._phase * 0.6 - i * 0.5 + 1.2)
            amp = 0.16 + energy * env * (0.35 + 0.65 * (0.6 * wave + 0.4 * wave2))
            bh = max(3.0, h * min(1.0, amp))
            x = i * (bw + gap) + bw / 2.0
            base.setAlpha(int(90 + 150 * energy) if self._state != "offline" else 70)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(base)
            p.drawRoundedRect(QRectF(x - bw / 2.0, (h - bh) / 2.0, bw, bh),
                              bw / 2.0, bw / 2.0)
        p.end()
