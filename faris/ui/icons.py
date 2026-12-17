"""FARIS's own icon set, drawn in code with QPainter. No image files, no
third-party icon fonts, no borrowed artwork."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QIcon, QLinearGradient, QPainter,
                           QPainterPath, QPen, QPixmap)


def _pen(color: str, width: float = 1.7) -> QPen:
    pen = QPen(QColor(color))
    pen.setWidthF(width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def _draw(name: str, p: QPainter, color: str) -> None:
    """Draw `name` in a 24x24 logical box."""
    p.setPen(_pen(color))
    p.setBrush(Qt.BrushStyle.NoBrush)

    if name == "home":
        path = QPainterPath()
        path.moveTo(3, 11)
        path.lineTo(12, 3.5)
        path.lineTo(21, 11)
        p.drawPath(path)
        p.drawRoundedRect(QRectF(5.5, 10.5, 13, 10), 1.5, 1.5)
        p.drawLine(QPointF(10, 20.5), QPointF(10, 15))
        p.drawLine(QPointF(10, 15), QPointF(14, 15))
        p.drawLine(QPointF(14, 15), QPointF(14, 20.5))
    elif name == "assistant":
        # Abstract orbital core — no character or face.
        p.drawEllipse(QPointF(12, 12), 3.0, 3.0)
        p.drawEllipse(QPointF(12, 12), 7.4, 7.4)
        p.drawArc(QRectF(4.6, 8.2, 14.8, 7.6), 20 * 16, 140 * 16)
        p.drawArc(QRectF(4.6, 8.2, 14.8, 7.6), 200 * 16, 140 * 16)
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(19.2, 12), 1.15, 1.15)
        p.drawEllipse(QPointF(4.8, 12), 1.15, 1.15)
        p.setBrush(Qt.BrushStyle.NoBrush)
    elif name == "agents":
        # Network of nodes (abstract orchestration), not a person.
        nodes = [(12, 4.2), (4.8, 17.8), (19.2, 17.8), (12, 12)]
        for i, (x, y) in enumerate(nodes[:3]):
            p.drawLine(QPointF(x, y), QPointF(12, 12))
        p.drawLine(QPointF(4.8, 17.8), QPointF(19.2, 17.8))
        for x, y in nodes[:3]:
            p.drawEllipse(QPointF(x, y), 2.0, 2.0)
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(12, 12), 1.5, 1.5)
    elif name == "memory":
        p.drawRoundedRect(QRectF(5.5, 5.5, 13, 13), 2.5, 2.5)
        p.drawRoundedRect(QRectF(9.5, 9.5, 5, 5), 1, 1)
        for t in (8.5, 12, 15.5):
            p.drawLine(QPointF(t, 2.5), QPointF(t, 5.5))
            p.drawLine(QPointF(t, 18.5), QPointF(t, 21.5))
            p.drawLine(QPointF(2.5, t), QPointF(5.5, t))
            p.drawLine(QPointF(18.5, t), QPointF(21.5, t))
    elif name == "tasks":
        p.drawRoundedRect(QRectF(4.5, 4.5, 15, 15), 3, 3)
        path = QPainterPath()
        path.moveTo(8, 12.2)
        path.lineTo(10.8, 15)
        path.lineTo(16, 9.3)
        p.drawPath(path)
    elif name == "notes":
        path = QPainterPath()
        path.moveTo(6, 3.5)
        path.lineTo(14.5, 3.5)
        path.lineTo(19, 8)
        path.lineTo(19, 20.5)
        path.lineTo(6, 20.5)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(14.5, 3.5), QPointF(14.5, 8))
        p.drawLine(QPointF(14.5, 8), QPointF(19, 8))
        p.drawLine(QPointF(9, 12.5), QPointF(16, 12.5))
        p.drawLine(QPointF(9, 16), QPointF(16, 16))
    elif name == "files":
        path = QPainterPath()
        path.moveTo(3.5, 7)
        path.cubicTo(3.5, 5.8, 4.4, 5, 5.5, 5)
        path.lineTo(9.5, 5)
        path.lineTo(11.5, 7.5)
        path.lineTo(18.5, 7.5)
        path.cubicTo(19.6, 7.5, 20.5, 8.3, 20.5, 9.5)
        path.lineTo(20.5, 17.5)
        path.cubicTo(20.5, 18.6, 19.6, 19.5, 18.5, 19.5)
        path.lineTo(5.5, 19.5)
        path.cubicTo(4.4, 19.5, 3.5, 18.6, 3.5, 17.5)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "skills":
        path = QPainterPath()
        path.moveTo(13.2, 2.8)
        path.lineTo(5.5, 13.5)
        path.lineTo(11, 13.5)
        path.lineTo(10, 21.2)
        path.lineTo(18.5, 10.2)
        path.lineTo(12.8, 10.2)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "activity":
        path = QPainterPath()
        path.moveTo(2.5, 12.5)
        path.lineTo(7, 12.5)
        path.lineTo(9.5, 6.5)
        path.lineTo(13, 18)
        path.lineTo(15.8, 10.5)
        path.lineTo(17.5, 12.5)
        path.lineTo(21.5, 12.5)
        p.drawPath(path)
    elif name == "settings":
        p.drawEllipse(QPointF(12, 12), 3.1, 3.1)
        for i in range(8):
            import math
            a = math.radians(i * 45)
            p.drawLine(QPointF(12 + 6.2 * math.cos(a), 12 + 6.2 * math.sin(a)),
                       QPointF(12 + 8.8 * math.cos(a), 12 + 8.8 * math.sin(a)))
        p.drawEllipse(QPointF(12, 12), 6.2, 6.2)
    elif name == "send":
        path = QPainterPath()
        path.moveTo(3.5, 11.2)
        path.lineTo(20.5, 4)
        path.lineTo(14.5, 20.5)
        path.lineTo(11.2, 13.2)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(11.2, 13.2), QPointF(20.5, 4))
    elif name == "plus":
        p.drawLine(QPointF(12, 5), QPointF(12, 19))
        p.drawLine(QPointF(5, 12), QPointF(19, 12))
    elif name == "sun":
        p.drawEllipse(QPointF(12, 12), 4, 4)
        import math
        for i in range(8):
            a = math.radians(i * 45)
            p.drawLine(QPointF(12 + 6.4 * math.cos(a), 12 + 6.4 * math.sin(a)),
                       QPointF(12 + 8.8 * math.cos(a), 12 + 8.8 * math.sin(a)))
    elif name == "moon":
        path = QPainterPath()
        path.moveTo(19.5, 14.5)
        path.cubicTo(17.8, 15.4, 15.8, 15.7, 14, 15.1)
        path.cubicTo(9.8, 13.8, 7.6, 9.8, 8.6, 5.8)
        path.cubicTo(9, 4.2, 9.7, 3.2, 10.8, 2.5)
        path.cubicTo(5.9, 2.4, 2.6, 6.5, 3.1, 11.4)
        path.cubicTo(3.6, 16.2, 7.8, 19.7, 12.6, 19.2)
        path.cubicTo(15.6, 18.9, 18.1, 17.2, 19.5, 14.5)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "sidebar":
        p.drawRoundedRect(QRectF(3.5, 4.5, 17, 15), 2.5, 2.5)
        p.drawLine(QPointF(9.5, 4.5), QPointF(9.5, 19.5))
    elif name == "mic":
        p.drawRoundedRect(QRectF(9, 3, 6, 11), 3, 3)
        path = QPainterPath()
        path.moveTo(5.5, 11.5)
        path.cubicTo(5.5, 15.2, 8.4, 17.5, 12, 17.5)
        path.cubicTo(15.6, 17.5, 18.5, 15.2, 18.5, 11.5)
        p.drawPath(path)
        p.drawLine(QPointF(12, 17.5), QPointF(12, 21))
        p.drawLine(QPointF(8.8, 21), QPointF(15.2, 21))
    elif name == "edit":
        path = QPainterPath()
        path.moveTo(4, 20)
        path.lineTo(5, 15)
        path.lineTo(15.5, 4.5)
        path.lineTo(19.5, 8.5)
        path.lineTo(9, 19)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(13.5, 6.5), QPointF(17.5, 10.5))
    elif name == "trash":
        p.drawLine(QPointF(4.5, 6.8), QPointF(19.5, 6.8))
        p.drawRoundedRect(QRectF(6.8, 6.8, 10.4, 13.7), 1.8, 1.8)
        p.drawLine(QPointF(9.5, 3.8), QPointF(14.5, 3.8))
        p.drawLine(QPointF(10, 10.5), QPointF(10, 17))
        p.drawLine(QPointF(14, 10.5), QPointF(14, 17))
    elif name == "lock":
        p.drawRoundedRect(QRectF(5.5, 10.5, 13, 9.5), 2.5, 2.5)
        path = QPainterPath()
        path.moveTo(8.5, 10.5)
        path.lineTo(8.5, 8)
        path.cubicTo(8.5, 4.8, 10, 3.5, 12, 3.5)
        path.cubicTo(14, 3.5, 15.5, 4.8, 15.5, 8)
        path.lineTo(15.5, 10.5)
        p.drawPath(path)
    elif name == "refresh":
        path = QPainterPath()
        path.arcMoveTo(QRectF(4, 4, 16, 16), 40)
        path.arcTo(QRectF(4, 4, 16, 16), 40, 280)
        p.drawPath(path)
        p.drawLine(QPointF(16.2, 3.5), QPointF(16.6, 8.4))
        p.drawLine(QPointF(16.6, 8.4), QPointF(11.8, 7.6))
    elif name == "check":
        path = QPainterPath()
        path.moveTo(5, 12.5)
        path.lineTo(10, 17.5)
        path.lineTo(19, 6.5)
        p.drawPath(path)
    elif name == "arrow-up":
        p.drawLine(QPointF(12, 19), QPointF(12, 5))
        path = QPainterPath()
        path.moveTo(6, 11)
        path.lineTo(12, 5)
        path.lineTo(18, 11)
        p.drawPath(path)
    else:
        p.drawEllipse(QPointF(12, 12), 5, 5)


@lru_cache(maxsize=512)
def icon(name: str, color: str, size: int = 18) -> QIcon:
    scale = 2
    pm = QPixmap(size * scale, size * scale)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(size * scale / 24.0, size * scale / 24.0)
    _draw(name, p, color)
    p.end()
    ic = QIcon(pm)
    return ic


def pixmap(name: str, color: str, size: int = 18) -> QPixmap:
    scale = 2
    pm = QPixmap(size * scale, size * scale)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(size * scale / 24.0, size * scale / 24.0)
    _draw(name, p, color)
    p.end()
    return pm


@lru_cache(maxsize=8)
def brand_mark(size: int = 34, accent: str = "#38D9FF", accent2: str = "#4C9DFF") -> QPixmap:
    """Original FARIS mark: a hexagonal holographic core with an F glyph.
    Abstract geometry only — no character or borrowed artwork."""
    import math
    scale = 2
    px = size * scale
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(scale, scale)
    cx = cy = size / 2.0

    # Soft outer glow ring
    glow = QColor(accent)
    for w, alpha in ((size * 0.10, 28), (size * 0.045, 55)):
        glow.setAlpha(alpha)
        pen = QPen(glow)
        pen.setWidthF(w)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(cx, cy), size * 0.46, size * 0.46)

    # Hexagonal body
    path = QPainterPath()
    r = size * 0.36
    for i in range(6):
        a = math.radians(60 * i - 90)
        pt = QPointF(cx + r * math.cos(a), cy + r * math.sin(a))
        if i == 0:
            path.moveTo(pt)
        else:
            path.lineTo(pt)
    path.closeSubpath()
    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor(accent))
    grad.setColorAt(1.0, QColor(accent2))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawPath(path)

    # Inner holographic ring
    ring = QPen(QColor(255, 255, 255, 140))
    ring.setWidthF(max(1.0, size * 0.035))
    p.setPen(ring)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(cx, cy), r * 0.64, r * 0.64)

    # F glyph
    pen = QPen(QColor("#FFFFFF"))
    pen.setWidthF(size * 0.085)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    x0, x1 = size * 0.38, size * 0.64
    y0, y1, y2 = size * 0.30, size * 0.50, size * 0.70
    p.drawLine(QPointF(x0, y0), QPointF(x0, y2))
    p.drawLine(QPointF(x0, y0), QPointF(x1, y0))
    p.drawLine(QPointF(x0, y1), QPointF(x1 - size * 0.05, y1))
    p.end()
    pm.setDevicePixelRatio(scale)
    return pm
