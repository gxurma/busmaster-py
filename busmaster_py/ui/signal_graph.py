"""Signal graph view: live, zoomable time-series plot of decoded signals.

Implemented purely with ``QPainter`` so it adds no dependencies beyond PyQt5.

Interaction:
  * Mouse wheel            -> zoom the time (X) axis around the cursor
  * Ctrl + mouse wheel     -> zoom the value (Y) axis around the cursor
  * Left-drag              -> pan
  * Toolbar buttons        -> Zoom In / Out, Fit All, Auto-scroll, Clear
  * Legend checkboxes      -> toggle individual signals on/off
"""
from __future__ import annotations

import bisect
from dataclasses import dataclass, field
from typing import Iterable, Optional

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PyQt5.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

# Distinct, readable colours cycled across signals.
_PALETTE = [
    "#e6194b", "#3cb44b", "#4363d8", "#f58231", "#911eb4",
    "#42d4f4", "#f032e6", "#bfef45", "#fabed4", "#469990",
    "#dcbeff", "#9a6324", "#800000", "#808000", "#000075",
]

_MAX_POINTS = 200_000  # per signal, trimmed oldest-first


@dataclass
class _Series:
    color: QColor
    visible: bool = True
    t: list[float] = field(default_factory=list)
    v: list[float] = field(default_factory=list)

    def add(self, ts: float, value: float) -> None:
        self.t.append(ts)
        self.v.append(value)
        if len(self.t) > _MAX_POINTS:
            drop = len(self.t) - _MAX_POINTS
            del self.t[:drop]
            del self.v[:drop]


def _nice_step(rough: float) -> float:
    """Round a rough axis step up to a 1/2/5 * 10^n value."""
    if rough <= 0:
        return 1.0
    import math

    exp = math.floor(math.log10(rough))
    base = 10 ** exp
    for mult in (1, 2, 5, 10):
        if rough <= mult * base:
            return mult * base
    return 10 * base


class SignalPlotCanvas(QWidget):
    """The drawing surface: axes, grid and polylines with zoom/pan."""

    _M_LEFT = 64
    _M_RIGHT = 12
    _M_TOP = 10
    _M_BOTTOM = 30

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(320, 200)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.WheelFocus)

        self._series: dict[str, _Series] = {}
        self._t0: Optional[float] = None  # reference time (first sample)

        # View window (relative seconds / value units). None => auto.
        self._x_min: Optional[float] = None
        self._x_max: Optional[float] = None
        self._y_min: Optional[float] = None
        self._y_max: Optional[float] = None
        self._auto_scroll = True
        self._auto_y = True

        self._pan_anchor: Optional[QPointF] = None
        self._pan_view: Optional[tuple[float, float, float, float]] = None

    # -- data ---------------------------------------------------------
    def add_samples(self, samples: Iterable) -> None:
        changed = False
        for s in samples:
            try:
                value = float(s.value)
            except (TypeError, ValueError):
                continue  # skip non-numeric (enum/string) signals
            key = f"{s.message}.{s.signal}"
            series = self._series.get(key)
            if series is None:
                color = QColor(_PALETTE[len(self._series) % len(_PALETTE)])
                series = _Series(color=color)
                self._series[key] = series
                self._on_series_added(key, series)
            if self._t0 is None:
                self._t0 = s.timestamp
            series.add(s.timestamp - self._t0, value)
            changed = True
        if changed:
            self.update()

    # Overridden by the parent view to keep the legend in sync.
    def _on_series_added(self, key: str, series: _Series) -> None:  # noqa: D401
        pass

    def clear(self) -> None:
        self._series.clear()
        self._t0 = None
        self._x_min = self._x_max = self._y_min = self._y_max = None
        self._auto_scroll = True
        self._auto_y = True
        self.update()

    def set_visible(self, key: str, visible: bool) -> None:
        if key in self._series:
            self._series[key].visible = visible
            self.update()

    # -- data extents -------------------------------------------------
    def _data_x_extent(self) -> Optional[tuple[float, float]]:
        lo = hi = None
        for s in self._series.values():
            if not s.t:
                continue
            lo = s.t[0] if lo is None else min(lo, s.t[0])
            hi = s.t[-1] if hi is None else max(hi, s.t[-1])
        if lo is None:
            return None
        return lo, hi

    def _visible_y_extent(self, x0: float, x1: float) -> Optional[tuple[float, float]]:
        lo = hi = None
        for s in self._series.values():
            if not s.visible or not s.t:
                continue
            i0 = bisect.bisect_left(s.t, x0)
            i1 = bisect.bisect_right(s.t, x1)
            for v in s.v[i0:i1]:
                lo = v if lo is None else min(lo, v)
                hi = v if hi is None else max(hi, v)
        if lo is None:
            return None
        if lo == hi:
            lo, hi = lo - 1.0, hi + 1.0
        return lo, hi

    def _current_x_window(self) -> Optional[tuple[float, float]]:
        ext = self._data_x_extent()
        if ext is None:
            return None
        dlo, dhi = ext
        if self._x_min is not None and self._x_max is not None:
            if self._auto_scroll:
                width = self._x_max - self._x_min
                return dhi - width, dhi
            return self._x_min, self._x_max
        # Default: last 10 s (or all data if shorter).
        width = min(10.0, max(dhi - dlo, 1.0))
        return dhi - width, dhi

    # -- painting -----------------------------------------------------
    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#1b1b1b"))
        rect = QRectF(
            self._M_LEFT, self._M_TOP,
            max(1, self.width() - self._M_LEFT - self._M_RIGHT),
            max(1, self.height() - self._M_TOP - self._M_BOTTOM),
        )
        p.setPen(QPen(QColor("#555"), 1))
        p.drawRect(rect)

        xwin = self._current_x_window()
        if xwin is None:
            p.setPen(QColor("#888"))
            p.drawText(self.rect(), Qt.AlignCenter,
                       "No numeric signals yet — connect / select signals to plot")
            return
        x0, x1 = xwin
        if x1 <= x0:
            x1 = x0 + 1.0

        if self._auto_y or self._y_min is None or self._y_max is None:
            yext = self._visible_y_extent(x0, x1) or (0.0, 1.0)
            pad = (yext[1] - yext[0]) * 0.08 or 1.0
            y0, y1 = yext[0] - pad, yext[1] + pad
        else:
            y0, y1 = self._y_min, self._y_max
        if y1 <= y0:
            y1 = y0 + 1.0

        self._draw_grid(p, rect, x0, x1, y0, y1)
        self._draw_series(p, rect, x0, x1, y0, y1)

    def _mapx(self, rect, x0, x1, x):
        return rect.left() + (x - x0) / (x1 - x0) * rect.width()

    def _mapy(self, rect, y0, y1, y):
        return rect.top() + (y1 - y) / (y1 - y0) * rect.height()

    def _draw_grid(self, p, rect, x0, x1, y0, y1) -> None:
        font = QFont()
        font.setPointSize(8)
        p.setFont(font)
        fm = QFontMetrics(font)

        # Vertical grid (time).
        xstep = _nice_step((x1 - x0) / 6)
        import math

        tick = math.ceil(x0 / xstep) * xstep
        while tick <= x1:
            px = self._mapx(rect, x0, x1, tick)
            p.setPen(QPen(QColor("#333"), 1))
            p.drawLine(QPointF(px, rect.top()), QPointF(px, rect.bottom()))
            p.setPen(QColor("#aaa"))
            label = f"{tick:.3g}s"
            p.drawText(QPointF(px - fm.width(label) / 2, rect.bottom() + 16), label)
            tick += xstep

        # Horizontal grid (value).
        ystep = _nice_step((y1 - y0) / 5)
        tick = math.ceil(y0 / ystep) * ystep
        while tick <= y1:
            py = self._mapy(rect, y0, y1, tick)
            p.setPen(QPen(QColor("#333"), 1))
            p.drawLine(QPointF(rect.left(), py), QPointF(rect.right(), py))
            p.setPen(QColor("#aaa"))
            label = f"{tick:.4g}"
            p.drawText(QPointF(rect.left() - fm.width(label) - 6, py + 4), label)
            tick += ystep

    def _draw_series(self, p, rect, x0, x1, y0, y1) -> None:
        p.setClipRect(rect)
        for s in self._series.values():
            if not s.visible or len(s.t) < 1:
                continue
            i0 = max(0, bisect.bisect_left(s.t, x0) - 1)
            i1 = min(len(s.t), bisect.bisect_right(s.t, x1) + 1)
            if i1 - i0 < 1:
                continue
            pen = QPen(s.color, 1.6)
            p.setPen(pen)
            span = i1 - i0
            stride = max(1, span // (int(rect.width()) * 3 or 1))
            prev = None
            for i in range(i0, i1, stride):
                px = self._mapx(rect, x0, x1, s.t[i])
                py = self._mapy(rect, y0, y1, s.v[i])
                pt = QPointF(px, py)
                if prev is not None:
                    p.drawLine(prev, pt)
                prev = pt
        p.setClipping(False)

    # -- interaction --------------------------------------------------
    def _plot_rect(self) -> QRectF:
        return QRectF(
            self._M_LEFT, self._M_TOP,
            max(1, self.width() - self._M_LEFT - self._M_RIGHT),
            max(1, self.height() - self._M_TOP - self._M_BOTTOM),
        )

    def wheelEvent(self, event) -> None:  # noqa: N802
        xwin = self._current_x_window()
        if xwin is None:
            return
        rect = self._plot_rect()
        factor = 0.8 if event.angleDelta().y() > 0 else 1.25
        pos = event.position() if hasattr(event, "position") else event.posF()

        if event.modifiers() & Qt.ControlModifier:
            # Zoom Y around cursor.
            if self._auto_y or self._y_min is None:
                yext = self._visible_y_extent(*xwin) or (0.0, 1.0)
                pad = (yext[1] - yext[0]) * 0.08 or 1.0
                self._y_min, self._y_max = yext[0] - pad, yext[1] + pad
            self._auto_y = False
            frac = (pos.y() - rect.top()) / rect.height()
            cy = self._y_max - frac * (self._y_max - self._y_min)
            self._y_min = cy - (cy - self._y_min) * factor
            self._y_max = cy + (self._y_max - cy) * factor
        else:
            # Zoom X around cursor.
            x0, x1 = xwin
            self._auto_scroll = False
            frac = (pos.x() - rect.left()) / rect.width()
            cx = x0 + frac * (x1 - x0)
            self._x_min = cx - (cx - x0) * factor
            self._x_max = cx + (x1 - cx) * factor
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            xwin = self._current_x_window()
            if xwin is None:
                return
            if self._auto_y or self._y_min is None:
                yext = self._visible_y_extent(*xwin) or (0.0, 1.0)
                pad = (yext[1] - yext[0]) * 0.08 or 1.0
                self._y_min, self._y_max = yext[0] - pad, yext[1] + pad
            self._x_min, self._x_max = xwin
            self._auto_scroll = False
            self._auto_y = False
            self._pan_anchor = event.pos()
            self._pan_view = (self._x_min, self._x_max, self._y_min, self._y_max)
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._pan_anchor is None or self._pan_view is None:
            return
        rect = self._plot_rect()
        x0, x1, y0, y1 = self._pan_view
        dx = (event.x() - self._pan_anchor.x()) / rect.width() * (x1 - x0)
        dy = (event.y() - self._pan_anchor.y()) / rect.height() * (y1 - y0)
        self._x_min, self._x_max = x0 - dx, x1 - dx
        self._y_min, self._y_max = y0 + dy, y1 + dy
        self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._pan_anchor = None
        self._pan_view = None
        self.unsetCursor()

    # -- toolbar actions ---------------------------------------------
    def zoom(self, factor: float) -> None:
        xwin = self._current_x_window()
        if xwin is None:
            return
        x0, x1 = xwin
        cx = (x0 + x1) / 2
        self._auto_scroll = False
        self._x_min = cx - (cx - x0) * factor
        self._x_max = cx + (x1 - cx) * factor
        self.update()

    def fit(self) -> None:
        ext = self._data_x_extent()
        if ext is None:
            return
        self._x_min, self._x_max = ext
        self._auto_scroll = False
        self._auto_y = True
        self._y_min = self._y_max = None
        self.update()

    def set_auto_scroll(self, on: bool) -> None:
        self._auto_scroll = on
        if on and self._x_min is not None and self._x_max is not None:
            ext = self._data_x_extent()
            if ext is not None:
                width = self._x_max - self._x_min
                self._x_max = ext[1]
                self._x_min = ext[1] - width
        self.update()


class SignalGraphView(QWidget):
    """Toolbar + plot canvas + legend, driven by decoded signal samples."""

    def __init__(self) -> None:
        super().__init__()
        self.canvas = SignalPlotCanvas()
        self.canvas._on_series_added = self._add_legend_entry  # type: ignore[assignment]
        self._legend_rows: dict[str, QCheckBox] = {}

        zoom_in = QPushButton("Zoom +")
        zoom_out = QPushButton("Zoom -")
        fit = QPushButton("Fit")
        clear = QPushButton("Clear")
        self.follow = QPushButton("Auto-scroll")
        self.follow.setCheckable(True)
        self.follow.setChecked(True)

        zoom_in.clicked.connect(lambda: self.canvas.zoom(0.8))
        zoom_out.clicked.connect(lambda: self.canvas.zoom(1.25))
        fit.clicked.connect(self.canvas.fit)
        clear.clicked.connect(self.clear)
        self.follow.toggled.connect(self.canvas.set_auto_scroll)

        toolbar = QHBoxLayout()
        toolbar.addWidget(QLabel("Signal Graph"))
        toolbar.addStretch(1)
        toolbar.addWidget(zoom_out)
        toolbar.addWidget(zoom_in)
        toolbar.addWidget(fit)
        toolbar.addWidget(self.follow)
        toolbar.addWidget(clear)

        # Legend (scrollable list of colour-coded toggles).
        self._legend_box = QVBoxLayout()
        self._legend_box.setContentsMargins(4, 2, 4, 2)
        self._legend_box.setSpacing(1)
        self._legend_box.addStretch(1)
        legend_host = QWidget()
        legend_host.setLayout(self._legend_box)
        legend_scroll = QScrollArea()
        legend_scroll.setWidgetResizable(True)
        legend_scroll.setWidget(legend_host)
        legend_scroll.setMaximumHeight(120)

        hint = QLabel("Wheel: zoom time · Ctrl+Wheel: zoom value · Drag: pan")
        hint.setStyleSheet("color:#888;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addLayout(toolbar)
        layout.addWidget(self.canvas, 1)
        layout.addWidget(hint)
        layout.addWidget(legend_scroll)

    def add_samples(self, samples) -> None:
        self.canvas.add_samples(samples)

    def _add_legend_entry(self, key: str, series: _Series) -> None:
        cb = QCheckBox(key)
        cb.setChecked(True)
        color = series.color.name()
        cb.setStyleSheet(
            f"QCheckBox{{color:#ddd;}} "
            f"QCheckBox::indicator{{width:12px;height:12px;border:1px solid #666;"
            f"background:{color};}}"
        )
        cb.toggled.connect(lambda on, k=key: self.canvas.set_visible(k, on))
        self._legend_box.insertWidget(self._legend_box.count() - 1, cb)
        self._legend_rows[key] = cb

    def clear(self) -> None:
        self.canvas.clear()
        for cb in self._legend_rows.values():
            cb.setParent(None)
            cb.deleteLater()
        self._legend_rows.clear()
