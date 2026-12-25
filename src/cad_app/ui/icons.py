"""Programmatic vector icon factory matching Autodesk Fusion's crisp toolbar iconography."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import math
from typing import Callable, Literal

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)

ColorMode = Literal["light", "dark"]


@dataclass(frozen=True)
class _IconPalette:
    stroke: QColor
    muted: QColor
    surface: QColor
    surface_alt: QColor
    accent: QColor
    accent_soft: QColor
    amber: QColor
    amber_soft: QColor
    orange: QColor
    orange_light: QColor
    mesh_gold: QColor
    mesh_gold_light: QColor
    purple: QColor
    purple_light: QColor
    green: QColor
    red: QColor
    axis_x: QColor
    axis_y: QColor
    axis_z: QColor


_LIGHT_PALETTE = _IconPalette(
    stroke=QColor("#2D323A"),
    muted=QColor("#64748B"),
    surface=QColor("#E2E8F0"),
    surface_alt=QColor("#B8C3D0"),
    accent=QColor("#0696D7"),
    accent_soft=QColor(6, 150, 215, 76),
    amber=QColor("#EA580C"),
    amber_soft=QColor(245, 158, 11, 82),
    orange=QColor("#D96B27"),
    orange_light=QColor("#F3B37E"),
    mesh_gold=QColor("#D99B26"),
    mesh_gold_light=QColor("#FDE047"),
    purple=QColor("#8B5CF6"),
    purple_light=QColor("#DDD6FE"),
    green=QColor("#16A34A"),
    red=QColor("#DC2626"),
    axis_x=QColor("#DC2626"),
    axis_y=QColor("#16A34A"),
    axis_z=QColor("#0284C7"),
)

_DARK_PALETTE = _IconPalette(
    stroke=QColor("#E2E8F0"),
    muted=QColor("#94A3B8"),
    surface=QColor("#475569"),
    surface_alt=QColor("#334155"),
    accent=QColor("#38BDF8"),
    accent_soft=QColor(56, 189, 248, 86),
    amber=QColor("#FB923C"),
    amber_soft=QColor(251, 191, 36, 86),
    orange=QColor("#FB923C"),
    orange_light=QColor("#FDBA74"),
    mesh_gold=QColor("#FBBF24"),
    mesh_gold_light=QColor("#FEF08A"),
    purple=QColor("#A78BFA"),
    purple_light=QColor("#6D28D9"),
    green=QColor("#4ADE80"),
    red=QColor("#F87171"),
    axis_x=QColor("#F87171"),
    axis_y=QColor("#4ADE80"),
    axis_z=QColor("#38BDF8"),
)


def _pen(color: QColor, width: float = 1.4, dash: bool = False) -> QPen:
    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    if dash:
        pen.setStyle(Qt.PenStyle.DashLine)
        pen.setDashPattern([2.2, 2.0])
    return pen


def _draw_arrow_head(
    p: QPainter, tip: QPointF, dx: float, dy: float, color: QColor, size: float = 3.0
) -> None:
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return
    ux, uy = dx / length, dy / length
    px, py = -uy, ux
    base = QPointF(tip.x() - ux * size, tip.y() - uy * size)
    left = QPointF(base.x() + px * size * 0.68, base.y() + py * size * 0.68)
    right = QPointF(base.x() - px * size * 0.68, base.y() - py * size * 0.68)
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    p.drawPolygon(QPolygonF([tip, left, right]))
    p.restore()


def _draw_plus_badge(p: QPainter, pal: _IconPalette, cx: float = 18.2, cy: float = 18.0) -> None:
    p.save()
    p.setPen(_pen(QColor("#FFFFFF"), 3.4))
    p.drawLine(QPointF(cx, cy - 3.0), QPointF(cx, cy + 3.0))
    p.drawLine(QPointF(cx - 3.0, cy), QPointF(cx + 3.0, cy))
    p.setPen(_pen(pal.green, 2.1))
    p.drawLine(QPointF(cx, cy - 3.0), QPointF(cx, cy + 3.0))
    p.drawLine(QPointF(cx - 3.0, cy), QPointF(cx + 3.0, cy))
    p.restore()


def _draw_blue_circle_badge(
    p: QPainter, pal: _IconPalette, cx: float = 17.5, cy: float = 7.2, kind: str = "up"
) -> None:
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(pal.accent)
    p.drawEllipse(QPointF(cx, cy), 4.2, 4.2)
    p.setPen(_pen(QColor("#FFFFFF"), 1.3))
    if kind == "up":
        p.drawLine(QPointF(cx, cy + 1.9), QPointF(cx, cy - 1.9))
        p.drawPolyline(QPolygonF([
            QPointF(cx - 1.7, cy - 0.3),
            QPointF(cx, cy - 2.1),
            QPointF(cx + 1.7, cy - 0.3),
        ]))
    else:
        bolt = QPolygonF([
            QPointF(cx + 0.6, cy - 2.2),
            QPointF(cx - 1.4, cy + 0.2),
            QPointF(cx + 0.1, cy + 0.2),
            QPointF(cx - 0.6, cy + 2.3),
            QPointF(cx + 1.5, cy - 0.2),
            QPointF(cx + 0.0, cy - 0.2),
        ])
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#FFFFFF"))
        p.drawPolygon(bolt)
    p.restore()


def _draw_iso_cube(
    p: QPainter,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    h: float,
    top_brush: QColor | QBrush,
    left_brush: QColor | QBrush,
    right_brush: QColor | QBrush,
    stroke: QColor,
    width: float = 1.15,
) -> None:
    p_t = QPointF(cx, cy - ry)
    p_r = QPointF(cx + rx, cy)
    p_f = QPointF(cx, cy + ry)
    p_l = QPointF(cx - rx, cy)
    p_rb = QPointF(cx + rx, cy + h)
    p_fb = QPointF(cx, cy + ry + h)
    p_lb = QPointF(cx - rx, cy + h)

    p.save()
    p.setPen(_pen(stroke, width))
    p.setBrush(top_brush)
    p.drawPolygon(QPolygonF([p_t, p_r, p_f, p_l]))
    p.setBrush(left_brush)
    p.drawPolygon(QPolygonF([p_l, p_f, p_fb, p_lb]))
    p.setBrush(right_brush)
    p.drawPolygon(QPolygonF([p_f, p_r, p_rb, p_fb]))
    p.restore()


# ------------------------------------------------------------------ File / Chrome / Utility


def _draw_new(p: QPainter, pal: _IconPalette) -> None:
    path = QPainterPath()
    path.moveTo(5.5, 3.0)
    path.lineTo(14.5, 3.0)
    path.lineTo(18.5, 7.0)
    path.lineTo(18.5, 20.5)
    path.lineTo(5.5, 20.5)
    path.closeSubpath()
    p.setPen(_pen(pal.stroke, 1.5))
    p.setBrush(pal.surface)
    p.drawPath(path)
    p.drawPolyline(QPolygonF([QPointF(14.5, 3.0), QPointF(14.5, 7.0), QPointF(18.5, 7.0)]))
    _draw_plus_badge(p, pal, 16.5, 16.5)


def _draw_open(p: QPainter, pal: _IconPalette) -> None:
    back = QPolygonF([
        QPointF(3.0, 6.0),
        QPointF(9.0, 6.0),
        QPointF(11.0, 8.2),
        QPointF(19.5, 8.2),
        QPointF(19.5, 18.5),
        QPointF(3.0, 18.5),
    ])
    p.setPen(_pen(pal.stroke, 1.4))
    p.setBrush(pal.surface_alt)
    p.drawPolygon(back)
    front = QPolygonF([
        QPointF(3.0, 18.5),
        QPointF(5.6, 11.2),
        QPointF(21.2, 11.2),
        QPointF(19.2, 18.5),
    ])
    p.setBrush(pal.accent_soft)
    p.drawPolygon(front)


def _draw_save(p: QPainter, pal: _IconPalette) -> None:
    body = QPolygonF([
        QPointF(4.0, 3.5),
        QPointF(17.0, 3.5),
        QPointF(20.0, 6.5),
        QPointF(20.0, 20.0),
        QPointF(4.0, 20.0),
    ])
    p.setPen(_pen(pal.stroke, 1.5))
    p.setBrush(pal.surface)
    p.drawPolygon(body)
    p.setBrush(pal.accent_soft)
    p.setPen(_pen(pal.accent, 1.2))
    p.drawRect(QRectF(7.2, 3.5, 7.6, 5.2))
    p.setPen(_pen(pal.stroke, 1.2))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(QRectF(7.0, 12.2, 10.0, 7.8))
    p.drawLine(QPointF(9.0, 15.0), QPointF(15.0, 15.0))
    p.drawLine(QPointF(9.0, 17.5), QPointF(15.0, 17.5))


def _draw_undo(p: QPainter, pal: _IconPalette) -> None:
    path = QPainterPath()
    path.moveTo(6.5, 9.5)
    path.cubicTo(9.5, 5.5, 16.5, 5.5, 18.8, 10.5)
    path.cubicTo(20.2, 13.8, 18.0, 17.8, 13.5, 18.2)
    p.setPen(_pen(pal.stroke, 1.9))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    p.setPen(_pen(pal.accent, 1.9))
    p.drawPolyline(QPolygonF([QPointF(5.5, 5.5), QPointF(5.5, 10.2), QPointF(10.2, 10.2)]))


def _draw_redo(p: QPainter, pal: _IconPalette) -> None:
    path = QPainterPath()
    path.moveTo(17.5, 9.5)
    path.cubicTo(14.5, 5.5, 7.5, 5.5, 5.2, 10.5)
    path.cubicTo(3.8, 13.8, 6.0, 17.8, 10.5, 18.2)
    p.setPen(_pen(pal.stroke, 1.9))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    p.setPen(_pen(pal.accent, 1.9))
    p.drawPolyline(QPolygonF([QPointF(18.5, 5.5), QPointF(18.5, 10.2), QPointF(13.8, 10.2)]))


def _draw_home(p: QPainter, pal: _IconPalette) -> None:
    roof = QPolygonF([QPointF(3.5, 11.5), QPointF(12.0, 4.2), QPointF(20.5, 11.5)])
    p.setPen(_pen(pal.stroke, 1.6))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPolyline(roof)
    p.setBrush(pal.surface)
    p.drawRect(QRectF(6.2, 11.0, 11.6, 8.6))
    p.setBrush(pal.accent_soft)
    p.drawRect(QRectF(10.2, 14.2, 3.6, 5.4))


def _draw_data_panel(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(pal.stroke)
    for row in range(3):
        for col in range(3):
            p.drawRoundedRect(QRectF(4.5 + col * 5.6, 4.5 + row * 5.6, 3.6, 3.6), 0.7, 0.7)


def _draw_file_doc(p: QPainter, pal: _IconPalette) -> None:
    poly = QPolygonF([
        QPointF(6.0, 3.8),
        QPointF(14.5, 3.8),
        QPointF(18.2, 7.5),
        QPointF(18.2, 20.2),
        QPointF(6.0, 20.2),
    ])
    p.setPen(_pen(pal.stroke, 1.4))
    p.setBrush(pal.surface)
    p.drawPolygon(poly)
    p.setPen(_pen(pal.muted, 1.1))
    p.drawPolyline(QPolygonF([QPointF(14.3, 4.0), QPointF(14.3, 7.6), QPointF(18.0, 7.6)]))


def _draw_comments(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.4))
    p.setBrush(pal.surface)
    p.drawRoundedRect(QRectF(3.6, 4.8, 16.8, 11.4), 2.4, 2.4)
    p.drawPolyline(QPolygonF([QPointF(7.6, 16.2), QPointF(7.6, 19.8), QPointF(11.6, 16.2)]))
    p.setPen(_pen(pal.muted, 1.3))
    p.drawLine(QPointF(7.0, 9.2), QPointF(17.0, 9.2))
    p.drawLine(QPointF(7.0, 12.4), QPointF(13.8, 12.4))


def _draw_gear(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.5))
    p.setBrush(pal.surface)
    p.drawEllipse(QPointF(12.0, 12.0), 5.0, 5.0)
    p.setBrush(Qt.GlobalColor.transparent)
    p.drawEllipse(QPointF(12.0, 12.0), 2.1, 2.1)
    p.setPen(_pen(pal.stroke, 2.0))
    for i in range(8):
        ang = i * math.pi / 4.0
        p.drawLine(
            QPointF(12.0 + 5.2 * math.cos(ang), 12.0 + 5.2 * math.sin(ang)),
            QPointF(12.0 + 7.8 * math.cos(ang), 12.0 + 7.8 * math.sin(ang)),
        )


def _draw_theme(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.5))
    p.setBrush(pal.amber_soft)
    p.drawEllipse(QPointF(12.0, 12.0), 4.6, 4.6)
    p.setPen(_pen(pal.amber, 1.5))
    for i in range(8):
        ang = i * math.pi / 4.0
        p.drawLine(
            QPointF(12.0 + 6.5 * math.cos(ang), 12.0 + 6.5 * math.sin(ang)),
            QPointF(12.0 + 8.6 * math.cos(ang), 12.0 + 8.6 * math.sin(ang)),
        )


def _draw_moon(p: QPainter, pal: _IconPalette) -> None:
    outer = QPainterPath()
    outer.addEllipse(QPointF(11.6, 12.0), 6.8, 6.8)
    cut = QPainterPath()
    cut.addEllipse(QPointF(15.2, 9.6), 5.6, 5.6)
    crescent = outer.subtracted(cut)
    p.setPen(_pen(pal.accent, 1.3))
    p.setBrush(pal.accent_soft)
    p.drawPath(crescent)


def _draw_notifications(p: QPainter, pal: _IconPalette) -> None:
    bell = QPainterPath()
    bell.moveTo(6.5, 15.5)
    bell.quadTo(7.2, 6.2, 12.0, 5.4)
    bell.quadTo(16.8, 6.2, 17.5, 15.5)
    bell.closeSubpath()
    p.setPen(_pen(pal.stroke, 1.4))
    p.setBrush(pal.surface)
    p.drawPath(bell)
    p.drawLine(QPointF(4.8, 15.8), QPointF(19.2, 15.8))
    p.setBrush(pal.stroke)
    p.drawEllipse(QPointF(12.0, 18.2), 1.4, 1.4)


def _draw_status_clock(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.4))
    p.setBrush(pal.surface)
    p.drawEllipse(QPointF(12.0, 12.0), 7.6, 7.6)
    p.setPen(_pen(pal.accent, 1.6))
    p.drawLine(QPointF(12.0, 12.0), QPointF(12.0, 7.2))
    p.drawLine(QPointF(12.0, 12.0), QPointF(15.8, 13.8))


def _draw_help_circle(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.4))
    p.setBrush(pal.surface)
    p.drawEllipse(QPointF(12.0, 12.0), 7.6, 7.6)
    p.setPen(pal.stroke)
    p.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
    p.drawText(QRectF(4.0, 4.0, 16.0, 16.0), Qt.AlignmentFlag.AlignCenter, "?")


def _draw_cancel(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.red, 2.2))
    p.drawLine(QPointF(6.5, 6.5), QPointF(17.5, 17.5))
    p.drawLine(QPointF(17.5, 6.5), QPointF(6.5, 17.5))


def _draw_app_logo(p: QPainter, _pal: _IconPalette) -> None:
    """Crisp 3D sculpted orange folded-slab emblem with bold white '3D' mark."""
    bottom = QPolygonF([
        QPointF(4.2, 18.6),
        QPointF(21.4, 18.6),
        QPointF(20.6, 21.4),
        QPointF(5.2, 21.4),
    ])
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#9A3412"))
    p.drawPolygon(bottom)

    left_wing = QPolygonF([
        QPointF(2.4, 4.2),
        QPointF(5.4, 2.8),
        QPointF(5.4, 18.8),
        QPointF(2.4, 20.6),
    ])
    p.setBrush(QColor("#FF9E44"))
    p.drawPolygon(left_wing)

    front_grad = QLinearGradient(5.4, 2.8, 21.6, 18.8)
    front_grad.setColorAt(0.0, QColor("#FF7A18"))
    front_grad.setColorAt(1.0, QColor("#EA580C"))
    p.setBrush(QBrush(front_grad))
    p.drawRoundedRect(QRectF(5.2, 2.8, 16.4, 16.0), 1.6, 1.6)

    p.setPen(QColor("#FFFFFF"))
    font = QFont("Segoe UI", 8, QFont.Weight.Black)
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, -0.4)
    p.setFont(font)
    p.drawText(QRectF(5.0, 2.8, 16.8, 16.2), Qt.AlignmentFlag.AlignCenter, "3D")


# ------------------------------------------------------------------ SOLID Create / Modify (Screenshot 3)


def _draw_sketch(p: QPainter, pal: _IconPalette) -> None:
    # Vertical back frame + floor grid plane + L profile + bold green '+'
    p.setPen(_pen(pal.muted, 1.25))
    p.setBrush(QColor("#FFFFFF") if pal.stroke.lightness() < 128 else pal.surface_alt)
    p.drawRect(QRectF(3.8, 4.8, 13.4, 12.8))
    p.setPen(_pen(pal.accent, 1.1))
    p.drawLine(QPointF(7.2, 4.8), QPointF(7.2, 17.6))
    p.drawLine(QPointF(3.8, 10.6), QPointF(17.2, 10.6))
    p.setPen(_pen(pal.stroke, 1.35))
    p.setBrush(pal.surface)
    p.drawRect(QRectF(7.2, 7.6, 6.4, 6.6))
    _draw_plus_badge(p, pal, 18.0, 17.4)


def _draw_extrude(p: QPainter, pal: _IconPalette) -> None:
    # Orange sketch base pad + raised light-blue extruded 3D prism
    base = QPolygonF([
        QPointF(4.0, 16.2),
        QPointF(12.0, 12.8),
        QPointF(20.0, 16.2),
        QPointF(12.0, 19.8),
    ])
    p.setPen(_pen(pal.orange, 1.15))
    p.setBrush(pal.orange_light)
    p.drawPolygon(base)

    _draw_iso_cube(
        p,
        cx=12.0,
        cy=7.4,
        rx=6.8,
        ry=3.2,
        h=8.2,
        top_brush=QColor("#BCE6FA") if pal.stroke.lightness() < 128 else pal.accent_soft,
        left_brush=QColor("#7CC8EE") if pal.stroke.lightness() < 128 else pal.accent,
        right_brush=QColor("#4CAEDB") if pal.stroke.lightness() < 128 else pal.surface,
        stroke=pal.stroke,
        width=1.15,
    )


def _draw_revolve(p: QPainter, pal: _IconPalette) -> None:
    # Orange swept crescent + light-blue revolved ring segment
    arc = QPainterPath()
    arc.moveTo(4.0, 14.5)
    arc.cubicTo(4.0, 8.0, 20.0, 8.0, 20.0, 14.5)
    arc.lineTo(15.2, 16.2)
    arc.cubicTo(15.2, 12.0, 8.8, 12.0, 8.8, 16.2)
    arc.closeSubpath()
    p.setPen(_pen(pal.stroke, 1.2))
    p.setBrush(pal.surface)
    p.drawPath(arc)

    ring_top = QPainterPath()
    ring_top.moveTo(5.6, 9.5)
    ring_top.cubicTo(8.5, 5.2, 17.5, 5.5, 20.0, 10.6)
    ring_top.lineTo(17.5, 14.8)
    ring_top.cubicTo(15.0, 10.5, 8.6, 10.2, 5.6, 13.8)
    ring_top.closeSubpath()
    p.setPen(_pen(pal.accent, 1.2))
    p.setBrush(pal.accent_soft)
    p.drawPath(ring_top)

    p.setPen(_pen(pal.orange, 1.15))
    p.setBrush(pal.orange_light)
    p.drawRect(QRectF(4.2, 12.5, 4.4, 5.2))


def _draw_sweep(p: QPainter, pal: _IconPalette) -> None:
    path = QPainterPath()
    path.moveTo(5.0, 18.5)
    path.cubicTo(5.0, 11.0, 19.0, 13.0, 18.5, 5.5)
    p.setPen(_pen(pal.accent_soft, 6.4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    p.setPen(_pen(pal.stroke, 1.4))
    p.drawPath(path)
    p.setPen(_pen(pal.accent, 1.5))
    p.setBrush(pal.surface)
    p.drawEllipse(QPointF(5.0, 18.5), 2.5, 1.7)
    p.drawEllipse(QPointF(18.5, 5.5), 2.5, 1.7)


def _draw_loft(p: QPainter, pal: _IconPalette) -> None:
    body = QPolygonF([
        QPointF(3.8, 17.5),
        QPointF(12.0, 20.5),
        QPointF(20.2, 17.5),
        QPointF(16.2, 6.5),
        QPointF(7.8, 6.5),
    ])
    p.setPen(_pen(pal.stroke, 1.4))
    p.setBrush(pal.surface)
    p.drawPolygon(body)
    p.setPen(_pen(pal.accent, 1.5))
    p.setBrush(pal.accent_soft)
    p.drawEllipse(QRectF(7.8, 4.2, 8.4, 4.0))
    p.drawLine(QPointF(12.0, 8.2), QPointF(12.0, 20.5))


def _draw_hole(p: QPainter, pal: _IconPalette) -> None:
    # Metallic cylindrical collar + recessed concentric countersunk bore
    p.setPen(_pen(pal.stroke, 1.3))
    p.setBrush(pal.surface_alt)
    p.drawEllipse(QRectF(3.5, 4.8, 17.0, 14.4))
    p.setBrush(pal.surface)
    p.drawEllipse(QRectF(5.2, 5.8, 13.6, 11.4))
    p.setPen(_pen(pal.muted, 1.15))
    p.setBrush(pal.accent_soft)
    p.drawEllipse(QRectF(8.2, 7.6, 7.6, 6.4))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(pal.stroke)
    p.drawEllipse(QRectF(9.9, 9.2, 4.2, 3.6))


def _draw_pattern(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.muted, 1.3))
    p.setBrush(Qt.BrushStyle.NoBrush)
    for rx, ry in ((4.2, 4.2), (13.4, 4.2), (4.2, 13.4), (13.4, 13.4)):
        p.drawRect(QRectF(rx, ry, 6.4, 6.4))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(pal.accent)
    for px, py in ((7.4, 7.4), (16.6, 7.4), (7.4, 16.6), (16.6, 16.6)):
        p.drawEllipse(QPointF(px, py), 1.45, 1.45)


def _draw_create_form(p: QPainter, pal: _IconPalette) -> None:
    # Purple subdivided rounded cube + bold green '+' (exact SOLID / SURFACE / PLASTIC end item)
    _draw_iso_cube(
        p,
        cx=11.0,
        cy=7.6,
        rx=6.8,
        ry=3.2,
        h=7.4,
        top_brush=pal.purple_light,
        left_brush=pal.purple,
        right_brush=QColor("#6D28D9"),
        stroke=pal.stroke,
        width=1.1,
    )
    p.setPen(_pen(QColor("#FFFFFF"), 0.9))
    p.drawLine(QPointF(7.6, 6.0), QPointF(14.4, 9.2))
    p.drawLine(QPointF(14.4, 6.0), QPointF(7.6, 9.2))
    p.drawLine(QPointF(11.0, 10.8), QPointF(11.0, 18.2))
    _draw_plus_badge(p, pal, 18.2, 17.8)


def _draw_press_pull(p: QPainter, pal: _IconPalette) -> None:
    # Offset solid slab with front cyan pulled wall + arrow
    _draw_iso_cube(
        p,
        cx=10.6,
        cy=8.4,
        rx=5.8,
        ry=3.0,
        h=8.0,
        top_brush=pal.surface,
        left_brush=pal.surface_alt,
        right_brush=pal.accent_soft,
        stroke=pal.stroke,
        width=1.2,
    )
    p.setPen(_pen(pal.accent, 1.8))
    p.drawLine(QPointF(14.5, 12.2), QPointF(20.0, 10.2))
    _draw_arrow_head(p, QPointF(20.6, 9.9), 0.9, -0.35, pal.accent, 3.1)


def _draw_fillet(p: QPainter, pal: _IconPalette) -> None:
    # Grey 3D corner block with bright blue curved fillet strip
    p.setPen(_pen(pal.stroke, 1.3))
    p.setBrush(pal.surface)
    block = QPainterPath()
    block.moveTo(4.0, 7.0)
    block.lineTo(11.5, 4.0)
    block.lineTo(19.5, 7.2)
    block.lineTo(19.5, 16.5)
    block.lineTo(12.0, 20.0)
    block.lineTo(4.0, 16.5)
    block.closeSubpath()
    p.drawPath(block)

    band = QPainterPath()
    band.moveTo(10.0, 8.2)
    band.quadTo(14.5, 9.2, 14.5, 14.5)
    band.lineTo(14.5, 19.0)
    band.lineTo(10.5, 18.2)
    band.quadTo(10.5, 12.8, 7.2, 10.8)
    band.closeSubpath()
    p.setPen(_pen(pal.accent, 1.25))
    p.setBrush(pal.accent)
    p.drawPath(band)


def _draw_chamfer(p: QPainter, pal: _IconPalette) -> None:
    _draw_iso_cube(
        p,
        cx=12.0,
        cy=7.6,
        rx=7.2,
        ry=3.4,
        h=8.2,
        top_brush=pal.surface,
        left_brush=pal.surface,
        right_brush=pal.surface_alt,
        stroke=pal.stroke,
        width=1.2,
    )
    notch = QPolygonF([QPointF(9.0, 9.2), QPointF(15.2, 9.2), QPointF(15.2, 16.2), QPointF(12.0, 17.8)])
    p.setPen(_pen(pal.accent, 1.2))
    p.setBrush(pal.accent_soft)
    p.drawPolygon(notch)


def _draw_combine(p: QPainter, pal: _IconPalette) -> None:
    _draw_iso_cube(
        p,
        cx=10.2,
        cy=10.2,
        rx=5.6,
        ry=2.8,
        h=6.6,
        top_brush=pal.surface,
        left_brush=pal.surface_alt,
        right_brush=pal.surface,
        stroke=pal.stroke,
        width=1.1,
    )
    _draw_iso_cube(
        p,
        cx=14.4,
        cy=7.4,
        rx=5.0,
        ry=2.5,
        h=5.6,
        top_brush=pal.accent_soft,
        left_brush=pal.accent,
        right_brush=pal.accent_soft,
        stroke=pal.stroke,
        width=1.1,
    )


def _draw_shell(p: QPainter, pal: _IconPalette) -> None:
    # Stacked hollowed cyan plates
    for y_off in (5.0, 0.0):
        plate = QPolygonF([
            QPointF(4.0, 10.2 + y_off),
            QPointF(12.0, 6.4 + y_off),
            QPointF(20.0, 10.2 + y_off),
            QPointF(12.0, 14.0 + y_off),
        ])
        p.setPen(_pen(pal.stroke, 1.15))
        p.setBrush(pal.accent if y_off == 0.0 else pal.accent_soft)
        p.drawPolygon(plate)


def _draw_move(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.8))
    p.drawLine(QPointF(12.0, 4.5), QPointF(12.0, 19.5))
    p.drawLine(QPointF(4.5, 12.0), QPointF(19.5, 12.0))
    for tip, dx, dy in (
        (QPointF(12.0, 3.2), 0.0, -1.0),
        (QPointF(12.0, 20.8), 0.0, 1.0),
        (QPointF(3.2, 12.0), -1.0, 0.0),
        (QPointF(20.8, 12.0), 1.0, 0.0),
    ):
        _draw_arrow_head(p, tip, dx, dy, pal.stroke, 3.1)


def _draw_rules_table(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.25))
    p.setBrush(pal.surface)
    p.drawRect(QRectF(4.5, 5.2, 15.0, 13.6))
    p.setPen(_pen(pal.muted, 1.0))
    for y in (8.6, 12.0, 15.4):
        p.drawLine(QPointF(4.5, y), QPointF(19.5, y))
    for x in (9.5, 14.5):
        p.drawLine(QPointF(x, 5.2), QPointF(x, 18.8))
    p.setPen(_pen(pal.accent, 1.4))
    p.drawRect(QRectF(4.5, 5.2, 5.0, 3.4))


def _draw_mirror(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.muted, 1.4, dash=True))
    p.drawLine(QPointF(12.0, 3.0), QPointF(12.0, 21.0))
    p.setPen(_pen(pal.stroke, 1.4))
    p.setBrush(pal.surface)
    p.drawPolygon(QPolygonF([QPointF(3.5, 17.5), QPointF(9.5, 17.5), QPointF(9.5, 6.5)]))
    p.setPen(_pen(pal.accent, 1.4))
    p.setBrush(pal.accent_soft)
    p.drawPolygon(QPolygonF([QPointF(20.5, 17.5), QPointF(14.5, 17.5), QPointF(14.5, 6.5)]))


def _draw_parameters(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.35))
    p.setBrush(pal.surface)
    p.drawRoundedRect(QRectF(3.5, 4.5, 17.0, 15.0), 3.0, 3.0)
    font = QFont("Segoe UI", 10, QFont.Weight.Bold)
    font.setItalic(True)
    p.setFont(font)
    p.setPen(pal.accent)
    p.drawText(QRectF(3.5, 4.5, 17.0, 15.0), Qt.AlignmentFlag.AlignCenter, "fx")


# ------------------------------------------------------------------ Trailing Ribbon Groups (CONFIGURE / CONSTRUCT / INSPECT / INSERT / ASSEMBLE / SELECT)


def _draw_configure_1(p: QPainter, pal: _IconPalette) -> None:
    # Tilted wireframe document + blue up-arrow badge
    p.setPen(_pen(pal.muted, 1.2))
    p.setBrush(pal.surface)
    p.drawRoundedRect(QRectF(4.0, 5.5, 13.0, 14.0), 1.6, 1.6)
    p.setPen(_pen(pal.stroke, 1.0))
    p.drawLine(QPointF(6.5, 10.5), QPointF(14.5, 10.5))
    p.drawLine(QPointF(6.5, 13.8), QPointF(13.0, 13.8))
    p.drawLine(QPointF(6.5, 16.8), QPointF(11.5, 16.8))
    _draw_blue_circle_badge(p, pal, 17.2, 7.6, "up")


def _draw_configure_2(p: QPainter, pal: _IconPalette) -> None:
    # Grid table doc + blue up-arrow badge
    p.setPen(_pen(pal.stroke, 1.15))
    p.setBrush(pal.surface)
    p.drawRect(QRectF(4.0, 6.0, 13.5, 13.2))
    p.setPen(_pen(pal.muted, 0.95))
    for y in (9.5, 13.0, 16.2):
        p.drawLine(QPointF(4.0, y), QPointF(17.5, y))
    for x in (8.5, 13.0):
        p.drawLine(QPointF(x, 6.0), QPointF(x, 19.2))
    _draw_blue_circle_badge(p, pal, 17.5, 7.4, "up")


def _draw_configure_3(p: QPainter, pal: _IconPalette) -> None:
    # Sheet + blue lightning/derive badge
    p.setPen(_pen(pal.muted, 1.2))
    p.setBrush(pal.surface)
    p.drawRoundedRect(QRectF(4.0, 5.5, 13.2, 14.0), 2.0, 2.0)
    p.setPen(_pen(pal.muted, 1.0, dash=True))
    p.drawRect(QRectF(6.5, 9.0, 7.5, 7.5))
    _draw_blue_circle_badge(p, pal, 17.3, 7.5, "bolt")


def _draw_construct_planes(p: QPainter, pal: _IconPalette) -> None:
    # Iconic 3 stacked diagonal planes: Grey -> Green -> Orange!
    for dx, fill, edge in (
        (0.0, pal.surface_alt, pal.muted),
        (3.4, pal.green, pal.green),
        (6.8, pal.orange_light, pal.orange),
    ):
        poly = QPolygonF([
            QPointF(4.4 + dx, 6.5),
            QPointF(9.6 + dx, 4.2),
            QPointF(9.6 + dx, 17.4),
            QPointF(4.4 + dx, 19.6),
        ])
        p.setPen(_pen(edge, 1.15))
        p.setBrush(fill)
        p.drawPolygon(poly)


def _draw_measure(p: QPainter, pal: _IconPalette) -> None:
    # Crisp Fusion horizontal black ruler bar with vertical ticks
    p.setPen(_pen(pal.stroke, 1.5))
    p.drawLine(QPointF(3.0, 12.2), QPointF(21.0, 12.2))
    p.drawLine(QPointF(3.0, 9.0), QPointF(3.0, 15.4))
    p.drawLine(QPointF(21.0, 9.0), QPointF(21.0, 15.4))
    p.setPen(_pen(pal.stroke, 1.2))
    for i, x in enumerate((6.0, 9.0, 12.0, 15.0, 18.0)):
        top = 9.4 if i % 2 == 1 else 10.4
        p.drawLine(QPointF(x, top), QPointF(x, 12.2))


def _draw_section_analysis(p: QPainter, pal: _IconPalette) -> None:
    # Frame bisected vertically by translucent cyan cutting plane
    p.setPen(_pen(pal.muted, 1.2))
    p.setBrush(pal.surface)
    p.drawRect(QRectF(4.5, 5.5, 15.0, 13.0))
    p.setPen(_pen(pal.accent, 1.4))
    p.setBrush(pal.accent_soft)
    p.drawRect(QRectF(11.6, 3.6, 8.2, 16.8))


def _draw_insert_derive(p: QPainter, pal: _IconPalette) -> None:
    _draw_iso_cube(
        p,
        cx=14.4,
        cy=8.0,
        rx=5.8,
        ry=2.7,
        h=7.2,
        top_brush=QColor("#FFFFFF") if pal.stroke.lightness() < 128 else pal.surface,
        left_brush=pal.surface,
        right_brush=pal.surface_alt,
        stroke=pal.stroke,
        width=1.1,
    )
    p.setPen(_pen(pal.stroke, 2.0))
    p.drawLine(QPointF(3.0, 9.6), QPointF(9.6, 9.6))
    _draw_arrow_head(p, QPointF(11.4, 9.6), 1.0, 0.0, pal.stroke, 3.4)


def _draw_insert_canvas(p: QPainter, pal: _IconPalette) -> None:
    # Sky-blue square image with white mountains + sun
    grad = QLinearGradient(4.0, 4.5, 20.0, 19.5)
    grad.setColorAt(0.0, QColor("#7DD3FC"))
    grad.setColorAt(1.0, QColor("#0284C7"))
    p.setPen(_pen(pal.accent, 1.2))
    p.setBrush(QBrush(grad))
    p.drawRoundedRect(QRectF(4.0, 4.5, 16.0, 15.0), 1.6, 1.6)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#FFFFFF"))
    p.drawEllipse(QPointF(15.6, 8.6), 1.9, 1.9)
    p.drawPolygon(QPolygonF([
        QPointF(4.6, 18.8),
        QPointF(9.2, 11.4),
        QPointF(13.0, 16.0),
        QPointF(15.6, 13.0),
        QPointF(19.4, 18.8),
    ]))


def _draw_insert_mesh(p: QPainter, pal: _IconPalette) -> None:
    # Golden box + blue inward arrow
    _draw_iso_cube(
        p,
        cx=14.2,
        cy=8.8,
        rx=5.8,
        ry=2.8,
        h=7.2,
        top_brush=pal.mesh_gold_light,
        left_brush=pal.mesh_gold,
        right_brush=pal.orange,
        stroke=pal.stroke,
        width=1.1,
    )
    p.setPen(_pen(pal.accent, 2.0))
    p.drawLine(QPointF(3.4, 7.6), QPointF(9.2, 7.6))
    _draw_arrow_head(p, QPointF(11.0, 7.6), 1.0, 0.0, pal.accent, 3.2)


def _draw_assembly(p: QPainter, pal: _IconPalette) -> None:
    _draw_iso_cube(
        p,
        cx=10.0,
        cy=6.4,
        rx=4.2,
        ry=2.0,
        h=4.6,
        top_brush=QColor("#FFFFFF") if pal.stroke.lightness() < 128 else pal.surface,
        left_brush=pal.surface,
        right_brush=pal.surface_alt,
        stroke=pal.stroke,
        width=1.05,
    )
    _draw_iso_cube(
        p,
        cx=14.4,
        cy=12.2,
        rx=4.4,
        ry=2.1,
        h=4.8,
        top_brush=QColor("#FFFFFF") if pal.stroke.lightness() < 128 else pal.surface,
        left_brush=pal.surface,
        right_brush=pal.surface_alt,
        stroke=pal.stroke,
        width=1.05,
    )


def _draw_select(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.accent, 1.35, dash=True))
    p.setBrush(pal.accent_soft)
    p.drawRect(QRectF(4.0, 4.0, 14.0, 14.0))
    cursor = QPolygonF([
        QPointF(12.2, 9.6),
        QPointF(12.2, 20.6),
        QPointF(15.0, 17.8),
        QPointF(17.2, 21.4),
        QPointF(19.0, 20.4),
        QPointF(16.8, 16.8),
        QPointF(20.4, 16.8),
    ])
    p.setPen(_pen(pal.stroke, 1.25))
    p.setBrush(QColor("#FFFFFF"))
    p.drawPolygon(cursor)


# ------------------------------------------------------------------ SURFACE Icons (Screenshot 1 - Warm Orange Surfaces)


def _draw_surf_extrude(p: QPainter, pal: _IconPalette) -> None:
    # Vertical L-shaped warm orange thin sheet extrusion
    sheet1 = QPolygonF([QPointF(5.0, 6.2), QPointF(11.5, 4.2), QPointF(11.5, 16.4), QPointF(5.0, 18.8)])
    sheet2 = QPolygonF([QPointF(11.5, 4.2), QPointF(18.5, 7.6), QPointF(18.5, 19.6), QPointF(11.5, 16.4)])
    p.setPen(_pen(pal.orange, 1.2))
    p.setBrush(pal.orange_light)
    p.drawPolygon(sheet1)
    p.setBrush(pal.orange)
    p.drawPolygon(sheet2)


def _draw_surf_revolve(p: QPainter, pal: _IconPalette) -> None:
    # Curved orange cylindrical sheet ribbon
    p.setPen(_pen(pal.accent, 1.3))
    p.setBrush(pal.orange_light)
    band = QPainterPath()
    band.moveTo(4.0, 9.0)
    band.cubicTo(8.0, 4.5, 16.5, 4.5, 20.0, 9.0)
    band.lineTo(18.0, 16.5)
    band.cubicTo(15.0, 13.0, 9.0, 13.0, 6.0, 16.5)
    band.closeSubpath()
    p.drawPath(band)
    p.setPen(_pen(pal.orange, 1.2))
    p.drawArc(QRectF(4.0, 6.0, 16.0, 6.0), 0, 180 * 16)


def _draw_surf_sweep(p: QPainter, pal: _IconPalette) -> None:
    ribbon = QPainterPath()
    ribbon.moveTo(3.8, 12.2)
    ribbon.cubicTo(7.5, 4.8, 15.8, 4.8, 20.2, 11.4)
    ribbon.lineTo(17.2, 17.8)
    ribbon.cubicTo(14.0, 12.2, 8.2, 12.2, 5.2, 17.2)
    ribbon.closeSubpath()
    p.setPen(_pen(pal.orange, 1.25))
    p.setBrush(pal.orange_light)
    p.drawPath(ribbon)


def _draw_surf_loft(p: QPainter, pal: _IconPalette) -> None:
    shell = QPainterPath()
    shell.moveTo(4.5, 8.0)
    shell.quadTo(12.0, 3.8, 19.5, 8.0)
    shell.lineTo(18.0, 18.5)
    shell.quadTo(12.0, 14.5, 6.0, 18.5)
    shell.closeSubpath()
    p.setPen(_pen(pal.orange, 1.25))
    p.setBrush(pal.orange_light)
    p.drawPath(shell)
    p.setPen(_pen(pal.orange, 1.3))
    p.drawLine(QPointF(12.0, 5.8), QPointF(12.0, 16.2))


def _draw_surf_stitch(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.orange, 1.2))
    p.setBrush(pal.orange_light)
    p.drawRect(QRectF(4.2, 5.0, 7.2, 14.0))
    p.setBrush(pal.orange)
    p.drawRect(QRectF(12.6, 5.0, 7.2, 14.0))
    p.setPen(_pen(pal.stroke, 1.6))
    for y in (7.8, 12.0, 16.2):
        p.drawLine(QPointF(9.2, y), QPointF(14.8, y))


def _draw_surf_unstitch(p: QPainter, pal: _IconPalette) -> None:
    _draw_surf_stitch(p, pal)
    p.setPen(_pen(QColor("#FFFFFF"), 3.2))
    p.drawLine(QPointF(14.0, 14.2), QPointF(19.6, 19.8))
    p.drawLine(QPointF(19.6, 14.2), QPointF(14.0, 19.8))
    p.setPen(_pen(pal.red, 2.0))
    p.drawLine(QPointF(14.0, 14.2), QPointF(19.6, 19.8))
    p.drawLine(QPointF(19.6, 14.2), QPointF(14.0, 19.8))


def _draw_surf_trim(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.orange, 1.2))
    p.setBrush(pal.orange_light)
    p.drawPolygon(QPolygonF([QPointF(4.2, 6.0), QPointF(14.5, 4.2), QPointF(14.5, 16.0), QPointF(4.2, 18.0)]))
    # Crisp dark scissors cutting across top-right
    p.setPen(_pen(pal.stroke, 1.6))
    p.drawLine(QPointF(10.5, 9.0), QPointF(19.2, 17.0))
    p.drawLine(QPointF(19.2, 9.0), QPointF(10.5, 17.0))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(8.8, 17.5), 2.1, 2.1)
    p.drawEllipse(QPointF(19.2, 18.2), 2.1, 2.1)


def _draw_surf_extend(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.orange, 1.2))
    p.setBrush(pal.orange_light)
    p.drawRect(QRectF(5.5, 10.0, 13.0, 9.2))
    p.setBrush(pal.orange)
    p.drawRect(QRectF(5.5, 5.2, 13.0, 4.8))
    p.setPen(_pen(QColor("#FFFFFF"), 1.6))
    p.drawLine(QPointF(12.0, 14.5), QPointF(12.0, 7.6))
    _draw_arrow_head(p, QPointF(12.0, 6.2), 0.0, -1.0, QColor("#FFFFFF"), 3.0)


# ------------------------------------------------------------------ MESH Icons (Screenshot 2 - Golden Faceted Mesh)


def _draw_gold_mesh_cube(p: QPainter, pal: _IconPalette, cx: float = 12.0, cy: float = 8.2, s: float = 6.8) -> None:
    _draw_iso_cube(
        p,
        cx=cx,
        cy=cy,
        rx=s,
        ry=s * 0.48,
        h=s * 1.15,
        top_brush=pal.mesh_gold_light,
        left_brush=pal.mesh_gold,
        right_brush=QColor("#B47B1B"),
        stroke=pal.stroke,
        width=1.05,
    )
    # Triangulation facet creases
    p.save()
    p.setPen(_pen(QColor("#92400E"), 0.85))
    p.drawLine(QPointF(cx, cy - s * 0.48), QPointF(cx, cy + s * 0.48))
    p.drawLine(QPointF(cx - s, cy), QPointF(cx, cy + s * 0.48 + s * 1.15))
    p.drawLine(QPointF(cx, cy + s * 0.48), QPointF(cx + s, cy + s * 1.15))
    p.restore()


def _draw_mesh_tessellate(p: QPainter, pal: _IconPalette) -> None:
    _draw_gold_mesh_cube(p, pal, cx=13.6, cy=8.2, s=6.2)
    p.setPen(_pen(pal.accent, 2.0))
    p.drawLine(QPointF(3.2, 7.8), QPointF(7.8, 7.8))
    _draw_arrow_head(p, QPointF(9.6, 7.8), 1.0, 0.0, pal.accent, 3.0)


def _draw_mesh_section(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.2))
    p.setBrush(pal.mesh_gold)
    cup = QPolygonF([QPointF(4.5, 7.0), QPointF(19.5, 7.0), QPointF(16.2, 18.8), QPointF(7.8, 18.8)])
    p.drawPolygon(cup)
    p.setBrush(pal.mesh_gold_light)
    p.drawEllipse(QRectF(4.5, 4.8, 15.0, 4.4))
    p.setPen(_pen(QColor("#92400E"), 0.9))
    p.drawLine(QPointF(12.0, 9.2), QPointF(12.0, 18.8))


def _draw_mesh_repair(p: QPainter, pal: _IconPalette) -> None:
    _draw_gold_mesh_cube(p, pal, cx=12.0, cy=7.4, s=6.4)
    # Band-aid strip diagonally across front
    p.save()
    p.translate(14.5, 16.2)
    p.rotate(-35.0)
    p.setPen(_pen(pal.stroke, 1.1))
    p.setBrush(QColor("#FDE68A"))
    p.drawRoundedRect(QRectF(-5.5, -2.4, 11.0, 4.8), 2.0, 2.0)
    p.setBrush(QColor("#F59E0B"))
    p.drawRect(QRectF(-1.8, -2.2, 3.6, 4.4))
    p.restore()


def _draw_mesh_face_groups(p: QPainter, pal: _IconPalette) -> None:
    # Multicolor faceted cube (Amber top, Coral-Red left, Green right!)
    _draw_iso_cube(
        p,
        cx=12.0,
        cy=8.0,
        rx=6.8,
        ry=3.3,
        h=7.8,
        top_brush=QColor("#F59E0B"),
        left_brush=QColor("#EF4444"),
        right_brush=QColor("#10B981"),
        stroke=pal.stroke,
        width=1.1,
    )


def _draw_mesh_direct_edit(p: QPainter, pal: _IconPalette) -> None:
    _draw_mesh_face_groups(p, pal)
    _draw_plus_badge(p, pal, 18.2, 17.8)


def _draw_mesh_combine(p: QPainter, pal: _IconPalette) -> None:
    _draw_gold_mesh_cube(p, pal, cx=8.4, cy=8.8, s=4.5)
    _draw_gold_mesh_cube(p, pal, cx=16.0, cy=8.8, s=4.5)
    p.setPen(_pen(pal.stroke, 1.8))
    p.drawLine(QPointF(5.5, 12.2), QPointF(11.0, 12.2))
    _draw_arrow_head(p, QPointF(12.2, 12.2), 1.0, 0.0, pal.stroke, 2.8)


def _draw_mesh_reduce(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.1))
    p.setBrush(pal.mesh_gold_light)
    p.drawRect(QRectF(4.0, 6.0, 6.2, 12.0))
    p.setBrush(pal.mesh_gold)
    p.drawRect(QRectF(13.8, 6.0, 6.2, 12.0))
    p.setPen(_pen(pal.stroke, 1.3))
    p.drawLine(QPointF(4.0, 10.0), QPointF(10.2, 10.0))
    p.drawLine(QPointF(4.0, 14.0), QPointF(10.2, 14.0))
    p.drawLine(QPointF(7.1, 6.0), QPointF(7.1, 18.0))
    p.drawLine(QPointF(13.8, 6.0), QPointF(20.0, 18.0))
    p.setPen(_pen(pal.stroke, 1.6))
    p.drawLine(QPointF(9.5, 12.0), QPointF(13.2, 12.0))
    _draw_arrow_head(p, QPointF(14.2, 12.0), 1.0, 0.0, pal.stroke, 2.6)


def _draw_mesh_plane_cut(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.15))
    p.setBrush(pal.mesh_gold_light)
    p.drawRect(QRectF(4.5, 6.0, 10.5, 12.5))
    p.setPen(_pen(QColor("#92400E"), 0.9))
    p.drawLine(QPointF(4.5, 6.0), QPointF(15.0, 18.5))
    # Bursting amber spark top-right
    cx, cy = 16.8, 7.2
    pts = []
    for i in range(10):
        r = 4.6 if i % 2 == 0 else 2.0
        a = i * math.pi / 5.0
        pts.append(QPointF(cx + r * math.cos(a), cy + r * math.sin(a)))
    p.setPen(_pen(pal.orange, 0.9))
    p.setBrush(QColor("#FBBF24"))
    p.drawPolygon(QPolygonF(pts))


def _draw_mesh_export(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.4))
    p.setBrush(QColor("#334155"))
    p.drawRoundedRect(QRectF(4.0, 4.8, 16.0, 14.4), 2.0, 2.0)
    p.setBrush(QColor("#FFFFFF"))
    p.drawPolygon(QPolygonF([
        QPointF(5.2, 17.8),
        QPointF(9.6, 10.6),
        QPointF(13.2, 15.2),
        QPointF(15.8, 12.2),
        QPointF(18.8, 17.8),
    ]))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(pal.orange)
    p.drawEllipse(QPointF(15.4, 8.6), 1.8, 1.8)


# ------------------------------------------------------------------ SHEET METAL / PLASTIC / MANAGE / UTILITIES (Screenshots 4, 5, 6, 8, 9)


def _draw_flange(p: QPainter, pal: _IconPalette) -> None:
    # Classic Sheet Metal steel grey L-bent sheet with blue crease
    p.setPen(_pen(pal.stroke, 1.25))
    p.setBrush(pal.surface)
    flange = QPolygonF([
        QPointF(5.0, 5.2),
        QPointF(10.8, 4.0),
        QPointF(10.8, 12.8),
        QPointF(19.2, 16.2),
        QPointF(13.8, 19.6),
        QPointF(5.0, 15.8),
    ])
    p.drawPolygon(flange)
    p.setPen(_pen(pal.accent, 2.0))
    p.drawLine(QPointF(5.2, 15.6), QPointF(10.8, 12.8))


def _draw_sheet_refold(p: QPainter, pal: _IconPalette) -> None:
    _draw_flange(p, pal)
    p.setPen(_pen(pal.accent, 1.8))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(QRectF(10.0, 4.5, 9.2, 9.2), 10 * 16, 170 * 16)
    _draw_arrow_head(p, QPointF(19.2, 8.8), 0.1, 1.0, pal.accent, 2.8)


def _draw_sheet_corner(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.2))
    p.setBrush(pal.surface)
    p.drawPolygon(QPolygonF([QPointF(4.0, 8.5), QPointF(11.0, 5.5), QPointF(11.0, 16.5), QPointF(4.0, 19.5)]))
    p.drawPolygon(QPolygonF([QPointF(13.0, 5.5), QPointF(20.0, 8.5), QPointF(20.0, 19.5), QPointF(13.0, 16.5)]))
    p.setPen(_pen(pal.accent, 1.3))
    p.setBrush(pal.accent)
    p.drawRect(QRectF(10.4, 5.5, 3.2, 11.2))


def _draw_plastic_boss(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.25))
    p.setBrush(pal.surface)
    p.drawEllipse(QRectF(4.2, 5.0, 15.6, 14.0))
    p.setBrush(pal.surface_alt)
    p.drawEllipse(QRectF(8.0, 7.6, 8.0, 6.8))
    p.setPen(_pen(pal.accent, 1.3))
    p.drawLine(QPointF(12.0, 5.0), QPointF(12.0, 19.0))
    p.drawLine(QPointF(4.5, 11.5), QPointF(19.5, 11.5))


def _draw_plastic_snap(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.3))
    p.setBrush(pal.surface)
    p.drawRect(QRectF(4.2, 5.0, 15.6, 14.0))
    p.setBrush(QColor("#FFFFFF") if pal.stroke.lightness() < 128 else pal.surface_alt)
    for rx, ry in ((6.2, 7.0), (13.0, 7.0), (6.2, 13.0), (13.0, 13.0)):
        p.drawRect(QRectF(rx, ry, 4.6, 4.2))


def _draw_plastic_rib(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.25))
    p.setBrush(pal.surface)
    p.drawRect(QRectF(5.5, 4.8, 3.8, 14.2))
    p.setPen(_pen(pal.accent, 1.25))
    p.setBrush(pal.accent)
    p.drawPolygon(QPolygonF([QPointF(9.3, 6.2), QPointF(19.0, 19.0), QPointF(9.3, 19.0)]))


def _draw_bom_table(p: QPainter, pal: _IconPalette) -> None:
    _draw_rules_table(p, pal)
    _draw_iso_cube(
        p,
        cx=7.5,
        cy=6.5,
        rx=3.8,
        ry=1.8,
        h=4.0,
        top_brush=QColor("#FFFFFF") if pal.stroke.lightness() < 128 else pal.surface,
        left_brush=pal.surface,
        right_brush=pal.surface_alt,
        stroke=pal.stroke,
        width=1.0,
    )


def _draw_make_print(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.6))
    p.setBrush(pal.surface)
    p.drawRoundedRect(QRectF(4.2, 4.2, 15.6, 15.6), 2.0, 2.0)
    p.setBrush(QColor("#FFFFFF") if pal.stroke.lightness() < 128 else pal.surface_alt)
    p.drawRect(QRectF(6.8, 7.6, 10.4, 9.6))
    p.setPen(_pen(pal.orange, 1.2))
    p.setBrush(pal.orange_light)
    p.drawPolygon(QPolygonF([QPointF(8.6, 16.5), QPointF(12.0, 11.4), QPointF(15.4, 16.5)]))


def _draw_addins_console(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.4))
    p.setBrush(QColor("#334155"))
    p.drawRoundedRect(QRectF(4.0, 4.5, 15.2, 13.5), 1.8, 1.8)
    p.setPen(_pen(QColor("#FFFFFF"), 1.6))
    p.drawPolyline(QPolygonF([QPointF(6.8, 9.0), QPointF(9.6, 11.2), QPointF(6.8, 13.4)]))
    p.drawLine(QPointF(10.8, 13.4), QPointF(14.5, 13.4))
    # Small dark gear bottom right
    p.setPen(_pen(QColor("#FFFFFF"), 1.2))
    p.setBrush(pal.stroke)
    p.drawEllipse(QPointF(18.0, 17.5), 3.6, 3.6)
    p.setBrush(QColor("#FFFFFF"))
    p.drawEllipse(QPointF(18.0, 17.5), 1.2, 1.2)


def _draw_utility_lights(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.3))
    p.setBrush(pal.surface)
    p.drawRoundedRect(QRectF(8.2, 3.5, 7.6, 17.0), 3.4, 3.4)
    p.setPen(Qt.PenStyle.NoPen)
    for cy, col in ((6.8, QColor("#EF4444")), (12.0, QColor("#F59E0B")), (17.2, QColor("#22C55E"))):
        p.setBrush(col)
        p.drawEllipse(QPointF(12.0, cy), 2.1, 2.1)


def _draw_zebra_analysis(p: QPainter, _pal: _IconPalette) -> None:
    p.setPen(_pen(QColor("#DC2626"), 1.4))
    p.setBrush(QColor("#FFFFFF"))
    p.drawRect(QRectF(4.8, 4.8, 14.4, 14.4))
    p.setPen(_pen(QColor("#DC2626"), 1.5))
    for x in (7.8, 10.6, 13.4, 16.2):
        path = QPainterPath()
        path.moveTo(x, 5.2)
        path.cubicTo(x - 1.2, 9.0, x + 1.2, 14.5, x, 18.8)
        p.drawPath(path)


def _draw_curvature_comb(p: QPainter, pal: _IconPalette) -> None:
    grad = QLinearGradient(4.5, 4.5, 19.5, 19.5)
    grad.setColorAt(0.0, QColor("#FACC15"))
    grad.setColorAt(0.35, QColor("#4ADE80"))
    grad.setColorAt(0.68, QColor("#EF4444"))
    grad.setColorAt(1.0, QColor("#38BDF8"))
    p.setPen(_pen(pal.stroke, 1.2))
    p.setBrush(QBrush(grad))
    p.drawEllipse(QPointF(12.0, 12.0), 7.6, 7.6)


def _draw_draft_analysis(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.15))
    p.setBrush(pal.accent)
    p.drawEllipse(QRectF(5.5, 12.2, 13.0, 6.2))
    p.setBrush(pal.green)
    p.drawEllipse(QRectF(6.5, 6.4, 11.0, 6.2))


def _draw_accessibility_analysis(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.1))
    cols = (QColor("#FACC15"), QColor("#FB7185"), QColor("#60A5FA"), QColor("#A78BFA"))
    for i, pts in enumerate((
        [QPointF(12.0, 4.2), QPointF(18.5, 9.0), QPointF(12.0, 12.0)],
        [QPointF(12.0, 4.2), QPointF(5.5, 9.0), QPointF(12.0, 12.0)],
        [QPointF(5.5, 9.0), QPointF(8.0, 18.5), QPointF(12.0, 12.0)],
        [QPointF(18.5, 9.0), QPointF(16.0, 18.5), QPointF(12.0, 12.0)],
    )):
        p.setBrush(cols[i])
        p.drawPolygon(QPolygonF(pts))


def _draw_sustainability_co2(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.accent, 1.7))
    p.setBrush(QColor("#FFFFFF") if pal.stroke.lightness() < 128 else pal.surface)
    p.drawEllipse(QPointF(12.0, 12.0), 8.2, 8.2)
    p.setPen(pal.stroke)
    p.setFont(QFont("Segoe UI", 6, QFont.Weight.Bold))
    p.drawText(QRectF(3.5, 4.0, 17.0, 16.0), Qt.AlignmentFlag.AlignCenter, "CO2")


# ------------------------------------------------------------------ Sketch & Remaining Shapes


def _draw_rect_2pt(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.5))
    p.setBrush(pal.accent_soft)
    p.drawRect(QRectF(5.0, 5.5, 14.0, 13.0))
    p.setPen(_pen(pal.accent, 1.4))
    p.setBrush(QColor("#FFFFFF"))
    for pt in (QPointF(5.0, 5.5), QPointF(19.0, 18.5)):
        p.drawEllipse(pt, 2.2, 2.2)


def _draw_rect_center(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.5))
    p.setBrush(pal.accent_soft)
    p.drawRect(QRectF(4.5, 5.5, 15.0, 13.0))
    p.setPen(_pen(pal.muted, 1.1, dash=True))
    p.drawLine(QPointF(4.5, 5.5), QPointF(19.5, 18.5))
    p.drawLine(QPointF(19.5, 5.5), QPointF(4.5, 18.5))
    p.setPen(_pen(pal.accent, 1.4))
    p.setBrush(QColor("#FFFFFF"))
    p.drawEllipse(QPointF(12.0, 12.0), 2.2, 2.2)
    p.drawEllipse(QPointF(19.5, 5.5), 1.9, 1.9)


def _draw_circle(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.6))
    p.setBrush(pal.accent_soft)
    p.drawEllipse(QPointF(12.0, 12.0), 7.5, 7.5)
    p.setPen(_pen(pal.muted, 1.2, dash=True))
    p.drawLine(QPointF(12.0, 12.0), QPointF(19.5, 12.0))
    p.setPen(_pen(pal.accent, 1.4))
    p.setBrush(QColor("#FFFFFF"))
    p.drawEllipse(QPointF(12.0, 12.0), 2.1, 2.1)


def _draw_slot(p: QPainter, pal: _IconPalette) -> None:
    p.save()
    p.translate(12.0, 12.0)
    p.rotate(-32.0)
    p.setPen(_pen(pal.stroke, 1.5))
    p.setBrush(pal.accent_soft)
    p.drawRoundedRect(QRectF(-8.5, -4.2, 17.0, 8.4), 4.2, 4.2)
    p.setPen(_pen(pal.muted, 1.2, dash=True))
    p.drawLine(QPointF(-4.3, 0.0), QPointF(4.3, 0.0))
    p.setPen(_pen(pal.accent, 1.4))
    p.setBrush(QColor("#FFFFFF"))
    p.drawEllipse(QPointF(-4.3, 0.0), 1.9, 1.9)
    p.drawEllipse(QPointF(4.3, 0.0), 1.9, 1.9)
    p.restore()


def _draw_ngon(p: QPainter, pal: _IconPalette) -> None:
    pts = [
        QPointF(12.0 + 7.8 * math.cos(i * math.pi / 3.0), 12.0 + 7.8 * math.sin(i * math.pi / 3.0))
        for i in range(6)
    ]
    p.setPen(_pen(pal.stroke, 1.5))
    p.setBrush(pal.accent_soft)
    p.drawPolygon(QPolygonF(pts))
    p.setPen(_pen(pal.accent, 1.4))
    p.setBrush(QColor("#FFFFFF"))
    p.drawEllipse(QPointF(12.0, 12.0), 2.0, 2.0)


def _draw_polyline(p: QPainter, pal: _IconPalette) -> None:
    pts = [QPointF(4.5, 17.5), QPointF(9.5, 7.0), QPointF(15.0, 14.5), QPointF(19.5, 6.0)]
    p.setPen(_pen(pal.stroke, 1.7))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPolyline(QPolygonF(pts))
    p.setPen(_pen(pal.accent, 1.4))
    p.setBrush(QColor("#FFFFFF"))
    for pt in pts:
        p.drawEllipse(pt, 2.0, 2.0)


def _draw_snap(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(pal.muted)
    for gx in (5.0, 12.0, 19.0):
        for gy in (5.0, 12.0, 19.0):
            p.drawEllipse(QPointF(gx, gy), 1.1, 1.1)
    p.setPen(_pen(pal.accent, 1.7))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(12.0, 12.0), 4.5, 4.5)
    p.drawLine(QPointF(12.0, 4.0), QPointF(12.0, 9.0))
    p.drawLine(QPointF(12.0, 15.0), QPointF(12.0, 20.0))
    p.drawLine(QPointF(4.0, 12.0), QPointF(9.0, 12.0))
    p.drawLine(QPointF(15.0, 12.0), QPointF(20.0, 12.0))


def _draw_look_at(p: QPainter, pal: _IconPalette) -> None:
    plane = QPolygonF([QPointF(4.0, 17.5), QPointF(9.0, 12.5), QPointF(20.0, 12.5), QPointF(15.0, 17.5)])
    p.setPen(_pen(pal.stroke, 1.3))
    p.setBrush(pal.surface)
    p.drawPolygon(plane)
    eye = QPainterPath()
    eye.moveTo(6.5, 7.2)
    eye.quadTo(12.0, 2.8, 17.5, 7.2)
    eye.quadTo(12.0, 11.2, 6.5, 7.2)
    p.setPen(_pen(pal.accent, 1.4))
    p.setBrush(pal.accent_soft)
    p.drawPath(eye)
    p.setBrush(pal.accent)
    p.drawEllipse(QPointF(12.0, 7.1), 1.7, 1.7)


def _draw_finish_sketch(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(QColor("#FFFFFF"), 1.3))
    p.setBrush(pal.green)
    p.drawRoundedRect(QRectF(3.5, 3.5, 17.0, 17.0), 4.0, 4.0)
    p.setPen(_pen(QColor("#FFFFFF"), 2.5))
    p.drawPolyline(QPolygonF([QPointF(7.2, 12.4), QPointF(10.6, 15.8), QPointF(17.0, 8.6)]))


def _draw_project(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.muted, 1.3))
    p.setBrush(pal.surface)
    p.drawRect(QRectF(4.5, 4.5, 10.0, 10.0))
    p.setPen(_pen(pal.accent, 1.6))
    p.setBrush(pal.accent_soft)
    p.drawRect(QRectF(9.5, 9.5, 10.0, 10.0))
    p.setPen(_pen(pal.amber, 1.3, dash=True))
    p.drawLine(QPointF(4.5, 4.5), QPointF(9.5, 9.5))
    p.drawLine(QPointF(14.5, 14.5), QPointF(19.5, 19.5))


def _draw_eye_on(p: QPainter, pal: _IconPalette) -> None:
    path = QPainterPath()
    path.moveTo(3.2, 12.0)
    path.quadTo(12.0, 4.6, 20.8, 12.0)
    path.quadTo(12.0, 19.4, 3.2, 12.0)
    p.setPen(_pen(pal.stroke, 1.5))
    p.setBrush(pal.surface)
    p.drawPath(path)
    p.setPen(_pen(pal.accent, 1.4))
    p.setBrush(pal.accent)
    p.drawEllipse(QPointF(12.0, 12.0), 2.8, 2.8)


def _draw_eye_off(p: QPainter, pal: _IconPalette) -> None:
    path = QPainterPath()
    path.moveTo(3.2, 12.0)
    path.quadTo(12.0, 5.5, 20.8, 12.0)
    path.quadTo(12.0, 18.5, 3.2, 12.0)
    p.setPen(_pen(pal.muted, 1.4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    p.setPen(_pen(pal.muted, 1.7))
    p.drawLine(QPointF(4.8, 18.5), QPointF(19.2, 5.5))


def _draw_origin(p: QPainter, pal: _IconPalette) -> None:
    origin = QPointF(9.0, 14.5)
    p.setPen(_pen(pal.axis_z, 1.9))
    p.drawLine(origin, QPointF(9.0, 4.2))
    p.setPen(_pen(pal.axis_x, 1.9))
    p.drawLine(origin, QPointF(19.2, 18.0))
    p.setPen(_pen(pal.axis_y, 1.9))
    p.drawLine(origin, QPointF(16.8, 9.2))
    p.setPen(_pen(pal.stroke, 1.2))
    p.setBrush(QColor("#FFFFFF"))
    p.drawEllipse(origin, 2.2, 2.2)


def _draw_body(p: QPainter, pal: _IconPalette) -> None:
    _draw_iso_cube(
        p,
        cx=12.0,
        cy=7.8,
        rx=7.2,
        ry=3.8,
        h=8.2,
        top_brush=pal.surface,
        left_brush=pal.surface_alt,
        right_brush=pal.accent_soft,
        stroke=pal.stroke,
        width=1.3,
    )


def _draw_orbit(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.muted, 1.3))
    p.setBrush(pal.surface)
    p.drawEllipse(QPointF(12.0, 12.0), 4.2, 4.2)
    p.save()
    p.translate(12.0, 12.0)
    p.rotate(-22.0)
    p.setPen(_pen(pal.accent, 1.7))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(QRectF(-8.8, -4.4, 17.6, 8.8), 25 * 16, 300 * 16)
    p.restore()
    _draw_arrow_head(p, QPointF(19.5, 9.2), 0.7, 0.8, pal.accent, 2.8)


def _draw_pan(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.7))
    p.drawLine(QPointF(12.0, 4.5), QPointF(12.0, 19.5))
    p.drawLine(QPointF(4.5, 12.0), QPointF(19.5, 12.0))
    _draw_arrow_head(p, QPointF(12.0, 3.5), 0.0, -1.0, pal.accent, 3.0)
    _draw_arrow_head(p, QPointF(12.0, 20.5), 0.0, 1.0, pal.accent, 3.0)
    _draw_arrow_head(p, QPointF(3.5, 12.0), -1.0, 0.0, pal.accent, 3.0)
    _draw_arrow_head(p, QPointF(20.5, 12.0), 1.0, 0.0, pal.accent, 3.0)


def _draw_zoom(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.7))
    p.setBrush(pal.accent_soft)
    p.drawEllipse(QPointF(10.2, 10.2), 5.6, 5.6)
    p.setPen(_pen(pal.stroke, 2.1))
    p.drawLine(QPointF(14.5, 14.5), QPointF(19.6, 19.6))
    p.setPen(_pen(pal.accent, 1.5))
    p.drawLine(QPointF(10.2, 7.6), QPointF(10.2, 12.8))
    p.drawLine(QPointF(7.6, 10.2), QPointF(12.8, 10.2))


def _draw_fit(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.7))
    p.setBrush(Qt.BrushStyle.NoBrush)
    for sx, sy, dx, dy in (
        (4.2, 4.2, 4.2, 4.2),
        (19.8, 4.2, -4.2, 4.2),
        (4.2, 19.8, 4.2, -4.2),
        (19.8, 19.8, -4.2, -4.2),
    ):
        p.drawPolyline(QPolygonF([QPointF(sx + dx, sy), QPointF(sx, sy), QPointF(sx, sy + dy)]))
    p.setPen(_pen(pal.accent, 1.3))
    p.setBrush(pal.accent_soft)
    p.drawRect(QRectF(8.4, 8.4, 7.2, 7.2))


def _draw_display_style(p: QPainter, pal: _IconPalette) -> None:
    _draw_iso_cube(
        p,
        cx=12.0,
        cy=7.8,
        rx=7.0,
        ry=3.8,
        h=8.0,
        top_brush=pal.surface,
        left_brush=pal.accent_soft,
        right_brush=Qt.BrushStyle.NoBrush,
        stroke=pal.stroke,
        width=1.3,
    )


def _draw_appearance(p: QPainter, pal: _IconPalette) -> None:
    grad = QLinearGradient(5.0, 5.0, 19.0, 19.0)
    grad.setColorAt(0.0, QColor("#FFFFFF"))
    grad.setColorAt(0.35, pal.accent)
    grad.setColorAt(1.0, QColor("#1E293B"))
    p.setPen(_pen(pal.stroke, 1.4))
    p.setBrush(QBrush(grad))
    p.drawEllipse(QPointF(12.0, 12.0), 7.6, 7.6)


def _draw_step(p: QPainter, pal: _IconPalette) -> None:
    _draw_insert_derive(p, pal)


def _draw_stl(p: QPainter, pal: _IconPalette) -> None:
    _draw_gold_mesh_cube(p, pal, cx=12.0, cy=8.2, s=6.6)


def _draw_cylinder(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.3))
    p.setBrush(pal.surface_alt)
    p.drawEllipse(QPointF(12.0, 17.0), 6.2, 2.8)
    p.drawRect(QRectF(5.8, 7.0, 12.4, 10.0))
    p.setBrush(pal.accent_soft)
    p.drawEllipse(QPointF(12.0, 7.0), 6.2, 2.8)


def _draw_sphere(p: QPainter, pal: _IconPalette) -> None:
    grad = QLinearGradient(5.0, 5.0, 19.0, 19.0)
    grad.setColorAt(0.0, QColor("#FFFFFF"))
    grad.setColorAt(0.45, pal.surface)
    grad.setColorAt(1.0, pal.surface_alt)
    p.setPen(_pen(pal.stroke, 1.3))
    p.setBrush(QBrush(grad))
    p.drawEllipse(QPointF(12.0, 12.0), 7.4, 7.4)
    p.setPen(_pen(pal.accent, 1.1, dash=True))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(12.0, 12.0), 7.2, 2.6)


def _draw_mbd(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.3))
    p.setBrush(pal.surface)
    p.drawRect(QRectF(4.0, 6.0, 16.0, 12.0))
    p.setPen(_pen(pal.accent, 1.4))
    p.drawLine(QPointF(12.0, 6.0), QPointF(12.0, 18.0))
    p.drawEllipse(QPointF(8.0, 12.0), 2.0, 2.0)


def _draw_pcb(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.3))
    p.setBrush(pal.green)
    p.drawRoundedRect(QRectF(4.0, 5.0, 16.0, 14.0), 2.0, 2.0)
    p.setBrush(QColor("#FFFFFF"))
    p.drawRect(QRectF(8.5, 9.0, 7.0, 6.0))
    p.setPen(_pen(QColor("#FFFFFF"), 1.2))
    p.drawLine(QPointF(5.5, 8.0), QPointF(8.5, 8.0))
    p.drawLine(QPointF(15.5, 15.0), QPointF(18.5, 15.0))


def _draw_drawing(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.3))
    p.setBrush(pal.surface)
    p.drawRect(QRectF(4.0, 4.5, 16.0, 15.0))
    p.setPen(_pen(pal.accent, 1.25))
    p.drawRect(QRectF(6.2, 7.0, 6.0, 6.0))
    p.drawRect(QRectF(6.2, 14.2, 6.0, 3.0))
    p.drawRect(QRectF(14.0, 7.0, 4.0, 6.0))


def _draw_library(p: QPainter, pal: _IconPalette) -> None:
    p.setPen(_pen(pal.stroke, 1.3))
    p.setBrush(pal.surface)
    p.drawRoundedRect(QRectF(5.5, 4.0, 13.0, 16.0), 2.0, 2.0)
    p.setPen(_pen(pal.accent, 1.4))
    p.drawLine(QPointF(8.5, 4.2), QPointF(8.5, 19.8))
    p.drawLine(QPointF(11.0, 9.0), QPointF(15.8, 9.0))


_ICON_DRAWERS: dict[str, Callable[[QPainter, _IconPalette], None]] = {
    "new": _draw_new,
    "open": _draw_open,
    "save": _draw_save,
    "undo": _draw_undo,
    "redo": _draw_redo,
    "home": _draw_home,
    "data_panel": _draw_data_panel,
    "file_doc": _draw_file_doc,
    "comments": _draw_comments,
    "gear": _draw_gear,
    "theme": _draw_theme,
    "moon": _draw_moon,
    "notifications": _draw_notifications,
    "status_clock": _draw_status_clock,
    "help_circle": _draw_help_circle,
    "cancel": _draw_cancel,
    "delete": _draw_cancel,
    "app_logo": _draw_app_logo,
    # Core Solid / Modify / Trailing
    "sketch": _draw_sketch,
    "extrude": _draw_extrude,
    "revolve": _draw_revolve,
    "sweep": _draw_sweep,
    "loft": _draw_loft,
    "hole": _draw_hole,
    "pattern": _draw_pattern,
    "rect_pattern": _draw_pattern,
    "circ_pattern": _draw_pattern,
    "create_form": _draw_create_form,
    "press_pull": _draw_press_pull,
    "fillet": _draw_fillet,
    "chamfer": _draw_chamfer,
    "combine": _draw_combine,
    "shell": _draw_shell,
    "move": _draw_move,
    "rules_table": _draw_rules_table,
    "mirror": _draw_mirror,
    "parameters": _draw_parameters,
    "configure_1": _draw_configure_1,
    "configure_2": _draw_configure_2,
    "configure_3": _draw_configure_3,
    "configure": _draw_configure_1,
    "construct_planes": _draw_construct_planes,
    "offset_plane": _draw_construct_planes,
    "plane": _draw_construct_planes,
    "measure": _draw_measure,
    "section_analysis": _draw_section_analysis,
    "insert_derive": _draw_insert_derive,
    "insert_canvas": _draw_insert_canvas,
    "insert_mesh": _draw_insert_mesh,
    "import_step": _draw_insert_derive,
    "export_step": _draw_insert_derive,
    "step_import": _draw_insert_derive,
    "step": _draw_step,
    "stl": _draw_stl,
    "export_stl": _draw_mesh_export,
    "assembly": _draw_assembly,
    "select": _draw_select,
    # Surface icons
    "surf_extrude": _draw_surf_extrude,
    "surf_revolve": _draw_surf_revolve,
    "surf_sweep": _draw_surf_sweep,
    "surf_loft": _draw_surf_loft,
    "surf_stitch": _draw_surf_stitch,
    "surf_unstitch": _draw_surf_unstitch,
    "surf_trim": _draw_surf_trim,
    "surf_extend": _draw_surf_extend,
    # Mesh icons
    "mesh_insert": _draw_insert_mesh,
    "mesh_tessellate": _draw_mesh_tessellate,
    "remesh": _draw_mesh_tessellate,
    "mesh_section": _draw_mesh_section,
    "mesh_repair": _draw_mesh_repair,
    "mesh_face_groups": _draw_mesh_face_groups,
    "mesh_direct_edit": _draw_mesh_direct_edit,
    "mesh_combine": _draw_mesh_combine,
    "mesh_reduce": _draw_mesh_reduce,
    "mesh_plane_cut": _draw_mesh_plane_cut,
    "split_body": _draw_mesh_plane_cut,
    "mesh_export": _draw_mesh_export,
    # Sheet Metal / Plastic / Manage / Utilities / Automation icons
    "flange": _draw_flange,
    "sheet_flange": _draw_flange,
    "sheet_refold": _draw_sheet_refold,
    "sheet_corner": _draw_sheet_corner,
    "plastic_boss": _draw_plastic_boss,
    "plastic_snap": _draw_plastic_snap,
    "plastic_rib": _draw_plastic_rib,
    "bom_table": _draw_bom_table,
    "make_print": _draw_make_print,
    "addins_console": _draw_addins_console,
    "automation": _draw_addins_console,
    "utility_lights": _draw_utility_lights,
    "zebra_analysis": _draw_zebra_analysis,
    "curvature_comb": _draw_curvature_comb,
    "draft_analysis": _draw_draft_analysis,
    "accessibility_analysis": _draw_accessibility_analysis,
    "sustainability_co2": _draw_sustainability_co2,
    "system_modeler": _draw_configure_3,
    # Sketch & Viewport
    "rect_2pt": _draw_rect_2pt,
    "rect_center": _draw_rect_center,
    "circle": _draw_circle,
    "slot": _draw_slot,
    "ngon": _draw_ngon,
    "polyline": _draw_polyline,
    "snap": _draw_snap,
    "look_at": _draw_look_at,
    "finish_sketch": _draw_finish_sketch,
    "project": _draw_project,
    "project_face": _draw_project,
    "eye_on": _draw_eye_on,
    "eye_off": _draw_eye_off,
    "visibility_on": _draw_eye_on,
    "visibility_off": _draw_eye_off,
    "origin": _draw_origin,
    "body": _draw_body,
    "box": _draw_extrude,
    "cylinder": _draw_cylinder,
    "sphere": _draw_sphere,
    "orbit": _draw_orbit,
    "pan": _draw_pan,
    "zoom": _draw_zoom,
    "fit": _draw_fit,
    "display_style": _draw_display_style,
    "appearance": _draw_appearance,
    "mbd": _draw_mbd,
    "pcb": _draw_pcb,
    "drawing": _draw_drawing,
    "library": _draw_library,
}


@lru_cache(maxsize=512)
def get_pixmap(name: str, color_mode: ColorMode = "light", size: int = 24) -> QPixmap:
    """Render a crisp HiDPI (2x) vector QPixmap for the requested command or tree node."""
    px = max(12, int(size))
    dpr = 2
    pm = QPixmap(px * dpr, px * dpr)
    pm.fill(Qt.GlobalColor.transparent)
    pm.setDevicePixelRatio(float(dpr))

    pal = _DARK_PALETTE if color_mode == "dark" else _LIGHT_PALETTE
    drawer = _ICON_DRAWERS.get(name.strip().lower(), _draw_body)

    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.scale(px / 24.0, px / 24.0)
    drawer(painter, pal)
    painter.end()
    return pm


@lru_cache(maxsize=512)
def get_icon(name: str, color_mode: ColorMode = "light", size: int = 24) -> QIcon:
    """Return a cached crisp vector QIcon for `name` in `'light'` or `'dark'` mode."""
    return QIcon(get_pixmap(name, color_mode=color_mode, size=size))


def get_app_logo_pixmap(size: int = 32) -> QPixmap:
    """Return the 3D CAD application emblem pixmap."""
    return get_pixmap("app_logo", color_mode="light", size=size)


def get_app_logo_icon(size: int = 32) -> QIcon:
    """Return the 3D CAD application window/toolbar icon."""
    return get_icon("app_logo", color_mode="light", size=size)


def available_icon_names() -> tuple[str, ...]:
    """Return all registered icon keys."""
    return tuple(sorted(_ICON_DRAWERS.keys()))
