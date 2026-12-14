"""自動翻譜頁 - 支援 PDF/拍照樂譜載入、OpenCV OMR 音符分析、方案 A 游標、逐音符步進校準與即時發聲"""

import os
import time
from typing import List, Optional, Tuple

import fitz  # PyMuPDF
import numpy as np
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QToolButton, QMenu, QWidgetAction, QSlider, QLabel, QFileDialog,
    QMessageBox, QScrollArea, QFrame, QSizePolicy,
    QSpinBox, QDoubleSpinBox, QComboBox, QCheckBox
)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QPointF, QRectF, QEvent
from PyQt6.QtGui import (
    QImage, QPixmap, QKeyEvent, QDragEnterEvent, QDropEvent,
    QPainter, QColor, QPen, QBrush, QPolygonF, QMouseEvent, QFont
)

from src.core.score_analyzer import (
    ScoreAnalyzer, ScoreAnalysis, PageAnalysis, StaffInfo, NoteEvent, PlaybackMeasure
)
from src.core.pdf_vector_analyzer import PDFVectorAnalyzer
from src.core.pdf_reflow import PDFScoreReflow
from src.core.symbolic_score_loader import (
    SymbolicScoreLoader, SUPPORTED_SYMBOLIC_EXTS, format_key_signature_label
)
from src.core.expression_utils import trill_lower_midi, trill_upper_midi, unify_score_part_names
from src.core.note_synth import NoteSynthesizer


class ScorePageWidget(QWidget):
    """單頁樂譜顯示元件，內建方案 A 演奏游標與 OMR 偵測校準標記疊層"""

    clicked = pyqtSignal(int, float, float)  # (page_index, x_norm, y_norm)

    def __init__(self, page_index: int, pixmap: QPixmap, parent=None):
        super().__init__(parent)
        self.page_index = page_index
        self._pixmap = pixmap
        self.setFixedSize(pixmap.size())
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        # 演奏游標狀態（歸一化座標 0.0~1.0，支援鋼琴雙手大譜表與多樂器重奏總譜同步高亮）
        self._active_staff: Optional[StaffInfo] = None
        self._paired_staff: Optional[StaffInfo] = None
        self._system_staves: List[StaffInfo] = []
        self._cursor_x_norm: Optional[float] = None
        self._note_x_norm: Optional[float] = None
        self._note_y_norm: Optional[float] = None
        self._active_note_pts: List[Tuple[float, float, bool]] = []
        self._is_rest: bool = False
        self._is_grace: bool = False
        self._repeat_pass: int = 1

        # OMR 視覺校準標記狀態
        self._page_analysis: Optional[PageAnalysis] = None
        self._show_debug_overlay: bool = False

    def set_pixmap(self, pixmap: QPixmap):
        self._pixmap = pixmap
        self.setFixedSize(pixmap.size())
        self.update()

    def set_page_analysis(self, page_analysis: Optional[PageAnalysis], show_debug: bool):
        self._page_analysis = page_analysis
        self._show_debug_overlay = show_debug
        self.update()

    def set_show_debug(self, show_debug: bool):
        if self._show_debug_overlay != show_debug:
            self._show_debug_overlay = show_debug
            self.update()

    def set_playhead(
        self,
        staff: Optional[StaffInfo],
        cursor_x_norm: Optional[float],
        note_x_norm: Optional[float] = None,
        note_y_norm: Optional[float] = None,
        is_rest: bool = False,
        is_grace: bool = False,
        repeat_pass: int = 1,
        paired_staff: Optional[StaffInfo] = None,
        active_note_pts: Optional[List[Tuple[float, float, bool]]] = None,
        system_staves: Optional[List[StaffInfo]] = None,
    ):
        """更新本頁的演奏游標位置；若 staff 為 None 則清除本頁游標"""
        self._active_staff = staff
        self._paired_staff = paired_staff
        self._system_staves = list(system_staves) if system_staves else []
        self._cursor_x_norm = cursor_x_norm
        self._note_x_norm = note_x_norm
        self._note_y_norm = note_y_norm
        self._active_note_pts = list(active_note_pts) if active_note_pts else []
        self._is_rest = is_rest
        self._is_grace = is_grace
        self._repeat_pass = repeat_pass
        self.update()

    def clear_playhead(self):
        if self._active_staff is not None or self._cursor_x_norm is not None:
            self._active_staff = None
            self._paired_staff = None
            self._system_staves = []
            self._cursor_x_norm = None
            self._note_x_norm = None
            self._note_y_norm = None
            self._active_note_pts = []
            self.update()

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton and self.width() > 0 and self.height() > 0:
            x_norm = event.position().x() / float(self.width())
            y_norm = event.position().y() / float(self.height())
            self.clicked.emit(self.page_index, x_norm, y_norm)
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # 1. 繪製樂譜底圖與細框
        painter.drawPixmap(0, 0, self._pixmap)
        painter.setPen(QPen(QColor(210, 214, 220), 1))
        painter.drawRect(0, 0, self.width() - 1, self.height() - 1)

        w = float(self.width())
        h = float(self.height())

        # 2. 若開啟「🔬 顯示 OMR 校準標記」，繪製小節線、小節編號與所有偵測音符點
        if self._show_debug_overlay and self._page_analysis is not None:
            self._paint_debug_overlay(painter, w, h)

        # 3. 方案 A：繪製作用中五線譜整行高亮 + 半透明垂直光條 + 頂部紅標 ▼ + 當前音符光圈
        if self._active_staff is None or self._cursor_x_norm is None:
            return

        st = self._active_staff
        sp_px = max(5.0, st.spacing_norm * h)
        pad_y = sp_px * 1.6

        # 3a. 整行五線譜暖黃淡色底光（自動貼合傾斜或微彎五線譜軌跡）
        if st.curve_xs_norm and len(st.curve_xs_norm) >= 2:
            top_pts = []
            bot_pts = []
            for idx_pt, xn in enumerate(st.curve_xs_norm):
                yt_n, yb_n = st.y_range_at(xn)
                px = xn * w
                if idx_pt == 0:
                    px = max(4.0, px - sp_px * 0.8)
                elif idx_pt == len(st.curve_xs_norm) - 1:
                    px = min(w - 4.0, px + sp_px * 0.8)
                top_pts.append(QPointF(px, max(4.0, yt_n * h - pad_y)))
                bot_pts.append(QPointF(px, min(h - 4.0, yb_n * h + pad_y)))
            band_poly = QPolygonF(top_pts + list(reversed(bot_pts)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(255, 224, 102, 55)))
            painter.drawPolygon(band_poly)

            l_yt, l_yb = st.y_range_at(st.x_left_norm)
            l_top = max(4.0, l_yt * h - pad_y)
            l_bot = min(h - 4.0, l_yb * h + pad_y)
            staff_left = max(4.0, st.x_left_norm * w - sp_px * 0.8)
            painter.setBrush(QBrush(QColor(235, 160, 20, 185)))
            painter.drawRoundedRect(QRectF(staff_left, l_top, 4.0, max(16.0, l_bot - l_top)), 2.0, 2.0)
        else:
            band_top_s = max(4.0, st.y_top_norm * h - pad_y)
            band_bot_s = min(h - 4.0, st.y_bot_norm * h + pad_y)
            band_h_s = max(16.0, band_bot_s - band_top_s)
            staff_left = max(4.0, st.x_left_norm * w - sp_px * 0.8)
            staff_right = min(w - 4.0, st.x_right_norm * w + sp_px * 0.8)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(255, 224, 102, 55)))
            painter.drawRoundedRect(QRectF(staff_left, band_top_s, max(20.0, staff_right - staff_left), band_h_s), 6.0, 6.0)
            painter.setBrush(QBrush(QColor(235, 160, 20, 185)))
            painter.drawRoundedRect(QRectF(staff_left, band_top_s, 4.0, band_h_s), 2.0, 2.0)

        # 3b. 半透明垂直光條 + 紅色中心細線（鋼琴大譜表或 N 行多樂器重奏總譜自動貫穿整個系統所有行！）
        c_yt_n, c_yb_n = st.y_range_at(self._cursor_x_norm)
        extra_staves = [s for s in self._system_staves if s is not st]
        if not extra_staves and self._paired_staff is not None:
            extra_staves = [self._paired_staff]
        for ex_st in extra_staves:
            p_yt_n, p_yb_n = ex_st.y_range_at(self._cursor_x_norm)
            c_yt_n = min(c_yt_n, p_yt_n)
            c_yb_n = max(c_yb_n, p_yb_n)
            p_top = max(4.0, p_yt_n * h - pad_y)
            p_bot = min(h - 4.0, p_yb_n * h + pad_y)
            p_left = max(4.0, ex_st.x_left_norm * w - sp_px * 0.8)
            p_right = min(w - 4.0, ex_st.x_right_norm * w + sp_px * 0.8)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(255, 224, 102, 48)))
            painter.drawRoundedRect(QRectF(p_left, p_top, max(20.0, p_right - p_left), max(16.0, p_bot - p_top)), 6.0, 6.0)
        band_top = max(4.0, c_yt_n * h - pad_y)
        band_bot = min(h - 4.0, c_yb_n * h + pad_y)
        band_h = max(16.0, band_bot - band_top)
        cx = self._cursor_x_norm * w
        bar_w = max(10.0, sp_px * 1.35)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(231, 76, 60, 46)))
        painter.drawRoundedRect(QRectF(cx - bar_w / 2.0, band_top, bar_w, band_h), 4.0, 4.0)

        painter.setPen(QPen(QColor(220, 38, 38, 215), 2.0))
        painter.drawLine(QPointF(cx, band_top), QPointF(cx, band_bot))

        # 3c. 頂部紅色倒三角指標 ▼
        tri_half_w = max(6.0, sp_px * 0.72)
        tri_h = max(8.0, sp_px * 0.95)
        tri_tip_y = band_top + 2.0
        tri_top_y = max(2.0, tri_tip_y - tri_h)
        triangle = QPolygonF([
            QPointF(cx - tri_half_w, tri_top_y),
            QPointF(cx + tri_half_w, tri_top_y),
            QPointF(cx, tri_tip_y),
        ])
        painter.setPen(QPen(QColor(180, 20, 20, 230), 1.0))
        painter.setBrush(QBrush(QColor(231, 45, 45, 235)))
        painter.drawPolygon(triangle)

        # 若目前處於反覆記號「第 2 遍」，於紅標旁顯示醒目紫紅徽章
        if self._repeat_pass >= 2:
            badge_font = QFont("Sans Serif", 8)
            badge_font.setBold(True)
            painter.setFont(badge_font)
            bx_badge = min(w - 54.0, cx + tri_half_w + 3.0)
            by_badge = max(2.0, tri_top_y - 2.0)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(190, 24, 93, 225)))
            painter.drawRoundedRect(QRectF(bx_badge, by_badge, 48.0, 15.0), 4.0, 4.0)
            painter.setPen(QColor(255, 255, 255))
            painter.drawText(QRectF(bx_badge, by_badge, 48.0, 15.0), Qt.AlignmentFlag.AlignCenter, f"第{self._repeat_pass}遍")

        # 3d. 目前播放音符柔和光圈（支援雙手和弦多顆音符同時高亮）
        pts_to_draw = self._active_note_pts
        if not pts_to_draw and (not self._is_rest) and self._note_x_norm is not None and self._note_y_norm is not None:
            pts_to_draw = [(self._note_x_norm, self._note_y_norm, self._is_grace)]
        for px_n, py_n, pt_grace in pts_to_draw:
            nx = px_n * w
            ny = py_n * h
            if pt_grace:
                r = max(5.0, sp_px * 0.68)
                painter.setPen(QPen(QColor(147, 51, 234, 230), 2.0))
                painter.setBrush(QBrush(QColor(168, 85, 247, 75)))
            else:
                r = max(6.5, sp_px * 0.88)
                painter.setPen(QPen(QColor(220, 38, 38, 225), 2.2))
                painter.setBrush(QBrush(QColor(239, 68, 68, 70)))
            painter.drawEllipse(QPointF(nx, ny), r, r)

    def _paint_debug_overlay(self, painter: QPainter, w: float, h: float):
        """繪製 OMR 校準輔助層：小節分界線、小節編號、休止框與每個音符中心標記"""
        font_small = QFont("Sans Serif", 8)
        font_small.setBold(True)
        painter.setFont(font_small)

        for st in self._page_analysis.staves:
            sp_px = max(5.0, st.spacing_norm * h)

            # 五線譜外框（淡綠細虛線，自動貼合傾斜或彎曲五線譜）
            pen_staff = QPen(QColor(16, 185, 129, 135), 1.1, Qt.PenStyle.DashLine)
            painter.setPen(pen_staff)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if st.curve_xs_norm and len(st.curve_xs_norm) >= 2:
                t_pts = [QPointF(xn * w, st.y_range_at(xn)[0] * h) for xn in st.curve_xs_norm]
                b_pts = [QPointF(xn * w, st.y_range_at(xn)[1] * h) for xn in reversed(st.curve_xs_norm)]
                painter.drawPolygon(QPolygonF(t_pts + b_pts))
            else:
                painter.drawRect(
                    QRectF(
                        st.x_left_norm * w,
                        st.y_top_norm * h,
                        (st.x_right_norm - st.x_left_norm) * w,
                        (st.y_bot_norm - st.y_top_norm) * h,
                    )
                )

            for m in st.measures:
                mx1 = m.x_start_norm * w
                mx2 = m.x_end_norm * w
                m_yt1, m_yb1 = st.y_range_at(m.x_start_norm)
                yt1_px, yb1_px = m_yt1 * h, m_yb1 * h
                # 小節起點線與小節號 M#（若為前反覆記號 ||: 則以醒目洋紅雙線標示）
                if m.repeat_start:
                    painter.setPen(QPen(QColor(190, 24, 93, 235), 2.2))
                    painter.drawLine(QPointF(mx1, yt1_px - sp_px * 1.2), QPointF(mx1, yb1_px + sp_px * 0.8))
                else:
                    painter.setPen(QPen(QColor(37, 99, 235, 175), 1.2, Qt.PenStyle.DashLine))
                    painter.drawLine(QPointF(mx1, yt1_px - sp_px * 1.2), QPointF(mx1, yb1_px + sp_px * 0.8))

                base_m_title = f"M{m.measure_number}" if m.rest_measures <= 1 else f"M{m.measure_number}..{m.measure_number + m.rest_measures - 1}"
                m_title = f"||: {base_m_title}" if m.repeat_start else base_m_title
                painter.setPen(QColor(190, 24, 93, 245) if m.repeat_start else QColor(29, 78, 216, 225))
                painter.drawText(QPointF(mx1 + 3.0, yt1_px - sp_px * 1.3), m_title)

                # 若此小節結尾具後反覆記號 :||，於小節右界繪製醒目洋紅 :|| 標記
                if m.repeat_end:
                    m_yt2_r, m_yb2_r = st.y_range_at(m.x_end_norm)
                    yt2_px, yb2_px = m_yt2_r * h, m_yb2_r * h
                    painter.setPen(QPen(QColor(190, 24, 93, 235), 2.2))
                    painter.drawLine(QPointF(mx2, yt2_px - sp_px * 1.2), QPointF(mx2, yb2_px + sp_px * 0.8))
                    painter.setPen(QColor(190, 24, 93, 245))
                    painter.drawText(QPointF(max(4.0, mx2 - 22.0), yt2_px - sp_px * 1.3), ":||")

                # 若為休止小節，沿五線譜傾角畫淡橘色區塊標示
                if m.rest_measures > 0:
                    m_yt2, m_yb2 = st.y_range_at(m.x_end_norm)
                    rest_poly = QPolygonF([
                        QPointF(mx1 + 2, yt1_px),
                        QPointF(max(mx1 + 6, mx2 - 2), m_yt2 * h),
                        QPointF(max(mx1 + 6, mx2 - 2), m_yb2 * h),
                        QPointF(mx1 + 2, yb1_px),
                    ])
                    painter.setPen(QPen(QColor(234, 88, 12, 165), 1.2, Qt.PenStyle.DotLine))
                    painter.setBrush(QBrush(QColor(251, 146, 60, 48)))
                    painter.drawPolygon(rest_poly)

                # 標示每個偵測到的音符中心點與音名
                for ev in m.notes:
                    if ev.is_rest:
                        continue
                    ex = ev.x_norm * w
                    ey = ev.y_norm * h
                    _, ev_yb_n = st.y_range_at(ev.x_norm)
                    if ev.is_grace:
                        color = QColor(147, 51, 234, 215)  # 紫色：裝飾音
                        r = 3.2
                    elif ev.is_hollow:
                        color = QColor(5, 150, 105, 215)   # 綠色：空心音符(二分/全音)
                        r = 4.2
                    else:
                        color = QColor(2, 132, 199, 215)   # 藍色：實心主音符
                        r = 3.8
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QBrush(color))
                    painter.drawEllipse(QPointF(ex, ey), r, r)
                    painter.setPen(color)
                    painter.drawText(QPointF(ex - 7.0, ev_yb_n * h + sp_px * 2.1), ev.note_name)
                    if ev.dynamic_mark and (ev.note_index_in_measure == 1 or "<" in ev.dynamic_mark or ">" in ev.dynamic_mark or "𝄐" in ev.dynamic_mark):
                        painter.setPen(QColor(180, 83, 9, 235))
                        painter.drawText(QPointF(ex - 7.0, ev_yb_n * h + sp_px * 3.15), f"[{ev.dynamic_mark}]")


class ScoreViewWidget(QWidget):
    """樂譜多頁連續排列元件"""

    page_clicked = pyqtSignal(int, float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(10, 10, 10, 10)
        self.layout.setSpacing(15)
        self.layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.page_labels: List[ScorePageWidget] = []

    def clear_pages(self):
        for widget in self.page_labels:
            self.layout.removeWidget(widget)
            widget.setParent(None)
            widget.deleteLater()
        self.page_labels.clear()

    def set_pages(
        self,
        pixmaps: List[QPixmap],
        analysis: Optional[ScoreAnalysis] = None,
        show_debug: bool = False,
    ):
        self.clear_pages()
        for i, pm in enumerate(pixmaps):
            page_w = ScorePageWidget(i, pm)
            if analysis and i < len(analysis.pages):
                page_w.set_page_analysis(analysis.pages[i], show_debug)
            page_w.clicked.connect(self.page_clicked.emit)
            self.layout.addWidget(page_w)
            self.page_labels.append(page_w)
        self.layout.activate()
        self.updateGeometry()

    def set_show_debug(self, show_debug: bool):
        for page_w in self.page_labels:
            page_w.set_show_debug(show_debug)

    def update_playhead(
        self,
        page_index: int,
        staff: Optional[StaffInfo],
        cursor_x_norm: Optional[float],
        note_x_norm: Optional[float] = None,
        note_y_norm: Optional[float] = None,
        is_rest: bool = False,
        is_grace: bool = False,
        repeat_pass: int = 1,
        paired_staff: Optional[StaffInfo] = None,
        active_note_pts: Optional[List[Tuple[float, float, bool]]] = None,
        system_staves: Optional[List[StaffInfo]] = None,
    ):
        for i, page_w in enumerate(self.page_labels):
            if i == page_index and staff is not None and cursor_x_norm is not None:
                page_w.set_playhead(
                    staff, cursor_x_norm, note_x_norm, note_y_norm,
                    is_rest, is_grace, repeat_pass,
                    paired_staff=paired_staff,
                    active_note_pts=active_note_pts,
                    system_staves=system_staves,
                )
            else:
                page_w.clear_playhead()

    def clear_playhead(self):
        for page_w in self.page_labels:
            page_w.clear_playhead()


class FloatingMeasureOverlay(QWidget):
    """浮動最後一小節預覽視窗：當主畫面預先翻至下一顯示畫面時，將正在演奏的最後一小節浮動顯示於右下角並同步紅線游標。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        # 滑鼠事件穿透，讓使用者仍可直接點擊底層已預先翻頁的新畫面音符
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._crop_pixmap: Optional[QPixmap] = None
        self._crop_x0_norm: float = 0.0
        self._crop_x1_norm: float = 1.0
        self._crop_y0_norm: float = 0.0
        self._crop_y1_norm: float = 1.0
        self._header_text: str = ""
        self._cursor_x_norm: float = 0.0
        self._active_note_pts: List[Tuple[float, float, bool]] = []
        self._is_rest: bool = False
        self._header_h: int = 26
        self._pad: int = 6
        self._anchor_rect: Optional[QRectF] = None
        self.hide()

    def set_measure_snapshot(
        self,
        crop_pixmap: QPixmap,
        crop_x0_norm: float,
        crop_x1_norm: float,
        crop_y0_norm: float,
        crop_y1_norm: float,
        header_text: str,
        cursor_x_norm: float,
        active_note_pts: List[Tuple[float, float, bool]],
        is_rest: bool = False,
        anchor_rect: Optional[QRectF] = None,
    ):
        self._crop_pixmap = crop_pixmap
        self._crop_x0_norm = crop_x0_norm
        self._crop_x1_norm = max(crop_x0_norm + 1e-4, crop_x1_norm)
        self._crop_y0_norm = crop_y0_norm
        self._crop_y1_norm = max(crop_y0_norm + 1e-4, crop_y1_norm)
        self._header_text = header_text
        self._cursor_x_norm = cursor_x_norm
        self._active_note_pts = list(active_note_pts)
        self._is_rest = is_rest
        self._anchor_rect = anchor_rect
        self.reposition_in_viewport()
        self.raise_()
        self.show()
        self.update()

    def update_playhead(
        self,
        cursor_x_norm: float,
        active_note_pts: List[Tuple[float, float, bool]],
        is_rest: bool = False,
    ):
        self._cursor_x_norm = cursor_x_norm
        self._active_note_pts = list(active_note_pts)
        self._is_rest = is_rest
        if self.isVisible():
            self.update()

    def reposition_in_viewport(self):
        parent = self.parentWidget()
        if parent is None or self._crop_pixmap is None or self._crop_pixmap.isNull():
            return
        vp_w = max(240, parent.width())
        vp_h = max(180, parent.height())

        if self._anchor_rect is not None and self._anchor_rect.width() > 20 and self._anchor_rect.height() > 20:
            # 精準定錨於原本最後一小節在畫面上的實際位置與大小（翻頁時眼睛完全不需移動視線！）
            draw_w = min(int(round(self._anchor_rect.width())), vp_w - 28)
            draw_h = min(int(round(self._anchor_rect.height())), vp_h - self._header_h - 28)
            card_w = max(180, draw_w + self._pad * 2)
            card_h = max(84, draw_h + self._header_h + self._pad * 2)
            card_w = min(card_w, vp_w - 16)
            card_h = min(card_h, vp_h - 16)
            x = int(round(self._anchor_rect.left())) - self._pad
            y = int(round(self._anchor_rect.top())) - self._header_h - self._pad
            x = max(8, min(x, vp_w - card_w - 8))
            y = max(8, min(y, vp_h - card_h - 8))
            self.setGeometry(x, y, card_w, card_h)
            return

        max_img_w = max(180, min(int(vp_w * 0.46), 540))
        max_img_h = max(90, min(int(vp_h * 0.42), 310))
        pm_w = max(1, self._crop_pixmap.width())
        pm_h = max(1, self._crop_pixmap.height())
        scale = min(1.0, max_img_w / pm_w, max_img_h / pm_h)
        if scale >= 1.0 and pm_w < 260:
            scale = min(1.35, max_img_w / pm_w, max_img_h / pm_h)
        draw_w = max(170, int(round(pm_w * scale)))
        draw_h = max(68, int(round(pm_h * scale)))

        card_w = min(draw_w + self._pad * 2, vp_w - 24)
        card_h = min(draw_h + self._header_h + self._pad * 2, vp_h - 24)
        x = max(12, vp_w - card_w - 18)
        y = max(12, vp_h - card_h - 18)
        self.setGeometry(x, y, card_w, card_h)

    def paintEvent(self, event):
        if self._crop_pixmap is None or self._crop_pixmap.isNull():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        w, h = float(self.width()), float(self.height())
        outer = QRectF(2.0, 2.0, max(10.0, w - 4.0), max(10.0, h - 4.0))

        # 外框陰影與暖琥珀金邊框（醒目提示這是浮動中的最後一小節）
        painter.setPen(QPen(QColor(0, 0, 0, 55), 4.0))
        painter.setBrush(QBrush(QColor(255, 255, 255, 250)))
        painter.drawRoundedRect(outer.adjusted(1.0, 2.0, 1.0, 2.0), 10.0, 10.0)

        painter.setPen(QPen(QColor(245, 158, 11), 2.5))
        painter.setBrush(QBrush(QColor(255, 255, 255, 252)))
        painter.drawRoundedRect(outer, 10.0, 10.0)

        # 頂部提示標題列
        hdr_rect = QRectF(outer.left() + 1.5, outer.top() + 1.5, outer.width() - 3.0, self._header_h)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(255, 251, 235)))
        painter.drawRoundedRect(hdr_rect, 8.0, 8.0)
        painter.drawRect(QRectF(hdr_rect.left(), hdr_rect.bottom() - 8.0, hdr_rect.width(), 8.0))

        painter.setPen(QPen(QColor(245, 158, 11, 140), 1.0))
        painter.drawLine(QPointF(hdr_rect.left(), hdr_rect.bottom()), QPointF(hdr_rect.right(), hdr_rect.bottom()))

        hdr_font = QFont("Sans Serif", 9)
        hdr_font.setBold(True)
        painter.setFont(hdr_font)
        painter.setPen(QColor(146, 64, 14))
        painter.drawText(
            hdr_rect.adjusted(8.0, 0.0, -8.0, 0.0),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self._header_text,
        )

        # 繪製裁切的最後一小節原譜影像
        img_rect = QRectF(
            outer.left() + self._pad,
            hdr_rect.bottom() + self._pad * 0.6,
            max(10.0, outer.width() - self._pad * 2),
            max(10.0, outer.bottom() - hdr_rect.bottom() - self._pad * 1.6),
        )
        painter.drawPixmap(img_rect, self._crop_pixmap, QRectF(self._crop_pixmap.rect()))

        # 繪製即時同步的紅線演奏游標與發聲音符紅圈
        span_x = max(1e-4, self._crop_x1_norm - self._crop_x0_norm)
        span_y = max(1e-4, self._crop_y1_norm - self._crop_y0_norm)
        cx_frac = max(0.0, min(1.0, (self._cursor_x_norm - self._crop_x0_norm) / span_x))
        cx_px = img_rect.left() + cx_frac * img_rect.width()

        # 淡紅光條＋紅線游標＋頂部倒三角指標
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(239, 68, 68, 42)))
        painter.drawRect(QRectF(cx_px - 4.0, img_rect.top(), 8.0, img_rect.height()))
        painter.setPen(QPen(QColor(220, 38, 38, 230), 2.0))
        painter.drawLine(QPointF(cx_px, img_rect.top()), QPointF(cx_px, img_rect.bottom()))

        tri = QPolygonF([
            QPointF(cx_px, img_rect.top() + 8.0),
            QPointF(cx_px - 5.5, img_rect.top()),
            QPointF(cx_px + 5.5, img_rect.top()),
        ])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(220, 38, 38)))
        painter.drawPolygon(tri)

        if not self._is_rest and self._active_note_pts:
            for nx_n, ny_n, is_g in self._active_note_pts:
                if not (self._crop_x0_norm - 0.02 <= nx_n <= self._crop_x1_norm + 0.02):
                    continue
                px_n = img_rect.left() + ((nx_n - self._crop_x0_norm) / span_x) * img_rect.width()
                py_n = img_rect.top() + ((ny_n - self._crop_y0_norm) / span_y) * img_rect.height()
                if img_rect.top() - 4 <= py_n <= img_rect.bottom() + 4:
                    rad = 5.5 if is_g else 7.5
                    painter.setPen(QPen(QColor(220, 38, 38, 225), 2.0))
                    painter.setBrush(QBrush(QColor(239, 68, 68, 90)))
                    painter.drawEllipse(QPointF(px_n, py_n), rad, rad)
        painter.end()


class AutoScrollPage(QWidget):
    """自動翻譜與樂譜音符校準播放頁面"""

    DEFAULT_SCORE_DIR = "/home/aping/下載/MusicScore"

    TIME_SIGNATURES = {
        "2/4": 2.0,
        "3/4": 3.0,
        "4/4": 4.0,
        "2/2": 4.0,
        "3/8": 1.5,
        "6/8": 3.0,
        "9/8": 4.5,
        "12/8": 6.0,
        "5/4": 5.0,
    }

    def __init__(self):
        super().__init__()
        self._doc = None
        self._page_count = 0
        self._current_page = 0
        self._is_playing = False
        self._scroll_speed = 1.0
        self._bpm = 100
        self._beats_per_measure = 4.0
        self._zoom_factor = 1.0
        self._raw_pixmaps: List[QPixmap] = []
        self._enhanced_pixmaps: List[QPixmap] = []
        self._raw_rgb_pages: List[np.ndarray] = []
        self._enhance_view: bool = True
        self._scroll_subpixel = 0.0

        # 音符分析、合成器與步進校準狀態
        self._analyzer = ScoreAnalyzer()
        self._analysis: Optional[ScoreAnalysis] = None
        self._synth = NoteSynthesizer()
        self._current_beat = 0.0
        self._stop_at_beat: Optional[float] = None  # 用於「單小節播放」結束自動停止
        self._last_tick_time = 0.0
        self._last_scrolled_staff: Tuple[int, int] = (-1, -1)
        self._floating_measure_key: Optional[Tuple[int, int, int]] = None
        self._last_played_event_idx: int = -1
        self._show_debug_overlay: bool = False
        self._enable_repeats: bool = True
        self._metronome = None
        self._metronome_enabled: bool = False
        self._count_in_active: bool = False
        self._count_in_beats_done: float = 0.0
        self._count_in_total_beats: float = 4.0
        self._count_in_bpb: int = 4
        self._count_in_unit_q: float = 1.0
        self._count_in_last_click: int = -1
        self._last_metro_beat: int = -1
        self._last_metro_key: Optional[Tuple[int, int, int]] = None
        self._part_enabled: dict = {}
        self._part_checkboxes: dict = {}
        self._part_status_rows: dict = {}  # part_key -> (QToolButton speaker_btn, QLabel text_lbl)
        self._sym_score = None
        self._sym_source_format: str = ""
        self._orig_raw_pixmaps: List[QPixmap] = []
        self._orig_enhanced_pixmaps: List[QPixmap] = []
        self._orig_analysis: Optional[ScoreAnalysis] = None
        self._measures_per_line_mode: str = "auto"  # "auto" | "orig" | "3".."10"
        self._last_reflow_vp_w: int = 0
        self._reflow_timer = QTimer(self)
        self._reflow_timer.setSingleShot(True)
        self._reflow_timer.setInterval(350)
        self._reflow_timer.timeout.connect(lambda: self._reflow_current_score(force=False, keep_zoom=True))

        # 滾動 / 游標定時器（約 30 FPS）
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setInterval(16)
        self._scroll_timer.timeout.connect(self._on_scroll_tick)

        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._setup_ui()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # 頂部控制工具列面板（單列極簡化，最大化樂譜顯示空間）
        toolbar = QFrame()
        toolbar.setStyleSheet(
            "QFrame { background-color: #f8f9fa; border-bottom: 1px solid #cbd5e1; }"
        )
        row1 = QHBoxLayout(toolbar)
        row1.setContentsMargins(8, 5, 8, 5)
        row1.setSpacing(6)

        # === 「⚙ 樂譜設定」下拉選單按鈕（整合聲部發聲 CheckBox、音符狀態顯示與各項樂譜開關） ===
        self.score_settings_btn = QToolButton()
        self.score_settings_btn.setText("⚙ 樂譜設定")
        self.score_settings_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.score_settings_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.score_settings_btn.setMinimumHeight(26)
        self.score_settings_btn.setToolTip("點擊展開樂譜設定：可選擇各聲部發聲／靜音、顯示或隱藏音符狀態列、反覆記號與偵測標記")
        self.score_settings_btn.setStyleSheet(
            "QToolButton { font-weight: bold; padding: 3px 10px; background-color: #eef6ff; "
            "color: #1e40af; border: 1px solid #93c5fd; border-radius: 4px; }"
            "QToolButton:hover { background-color: #dbeafe; }"
            "QToolButton::menu-indicator { subcontrol-position: right center; right: 4px; }"
        )

        self.score_settings_menu = QMenu(self)
        self.score_settings_menu.setStyleSheet(
            "QMenu { background-color: #ffffff; border: 1px solid #cbd5e1; border-radius: 6px; padding: 4px; }"
        )
        self._settings_panel = QWidget()
        self._settings_panel.setMinimumWidth(230)
        sp_vbox = QVBoxLayout(self._settings_panel)
        sp_vbox.setContentsMargins(10, 8, 10, 8)
        sp_vbox.setSpacing(6)

        # 區塊 1：顯示與播放設定
        lbl_disp = QLabel("顯示與播放設定")
        lbl_disp.setStyleSheet("font-weight: bold; font-size: 12px; color: #475569;")
        sp_vbox.addWidget(lbl_disp)

        self.show_note_status_chk = QCheckBox("📋 顯示音符狀態列")
        self.show_note_status_chk.setChecked(True)
        self.show_note_status_chk.setToolTip("勾選：顯示正在播放的音符狀態列；取消勾選：隱藏以騰出更多樂譜空間")
        self.show_note_status_chk.setStyleSheet("font-weight: bold; color: #b45309;")
        sp_vbox.addWidget(self.show_note_status_chk)

        self.repeat_chk = QCheckBox("🔁 啟用反覆記號")
        self.repeat_chk.setChecked(True)
        self.repeat_chk.setToolTip("遇到後反覆記號 :|| 時自動跳回前反覆記號 ||:（或樂曲開頭）重播第 2 遍")
        self.repeat_chk.setStyleSheet("font-weight: bold; color: #be185d;")
        self.repeat_chk.toggled.connect(self._on_repeat_toggle)
        sp_vbox.addWidget(self.repeat_chk)

        self.enhance_view_chk = QCheckBox("✨ 去底色強化")
        self.enhance_view_chk.setChecked(True)
        self.enhance_view_chk.setToolTip("自動濾除泛黃底色、陰影與背面透字，強化五線譜與音符黑度")
        self.enhance_view_chk.setStyleSheet("font-weight: bold; color: #7c3aed;")
        self.enhance_view_chk.toggled.connect(self._on_enhance_view_toggle)
        sp_vbox.addWidget(self.enhance_view_chk)

        self.debug_overlay_chk = QCheckBox("🔬 顯示偵測標記")
        self.debug_overlay_chk.setStyleSheet("font-weight: bold; color: #0f766e;")
        self.debug_overlay_chk.toggled.connect(self._on_debug_overlay_toggle)
        sp_vbox.addWidget(self.debug_overlay_chk)

        # 每行小節數設定（所有樂譜通用：自動依螢幕寬度 / 手動 3~10 小節 / 原版排版）
        mpl_row = QHBoxLayout()
        mpl_row.setContentsMargins(0, 2, 0, 2)
        mpl_row.setSpacing(6)
        mpl_lbl = QLabel("📐 每行小節數:")
        mpl_lbl.setStyleSheet("font-weight: bold; font-size: 12px; color: #334155;")
        mpl_row.addWidget(mpl_lbl)
        self.measures_per_line_combo = QComboBox()
        self.measures_per_line_combo.addItem("自動 (依螢幕)", "auto")
        for n_m_opt in range(3, 11):
            self.measures_per_line_combo.addItem(f"{n_m_opt} 小節", str(n_m_opt))
        self.measures_per_line_combo.addItem("原版排版 (PDF)", "orig")
        self.measures_per_line_combo.setCurrentIndex(0)
        self.measures_per_line_combo.setMinimumWidth(112)
        self.measures_per_line_combo.setToolTip(
            "設定每行顯示的小節數（適用於數位樂譜與 PDF）：\n"
            "• 自動 (依螢幕)：依目前螢幕寬度自動最佳化\n"
            "• 3~10 小節：手動指定每行固定顯示小節數（建議 5~7 小節最舒適）\n"
            "• 原版排版 (PDF)：還原 PDF 原始頁面排版"
        )
        self.measures_per_line_combo.currentIndexChanged.connect(self._on_measures_per_line_changed)
        mpl_row.addWidget(self.measures_per_line_combo)
        sp_vbox.addLayout(mpl_row)

        # 區塊 2：動態聲部發聲開關（放入樂譜設定下拉清單中）
        self.part_mixer_bar = QFrame()
        self.part_mixer_bar.setStyleSheet(
            "QFrame { border-top: 1px solid #e2e8f0; margin-top: 4px; padding-top: 6px; background: transparent; }"
        )
        self.part_mixer_layout = QVBoxLayout(self.part_mixer_bar)
        self.part_mixer_layout.setContentsMargins(0, 4, 0, 0)
        self.part_mixer_layout.setSpacing(5)
        self.part_mixer_bar.hide()
        sp_vbox.addWidget(self.part_mixer_bar)

        settings_action = QWidgetAction(self.score_settings_menu)
        settings_action.setDefaultWidget(self._settings_panel)
        self.score_settings_menu.addAction(settings_action)
        self.score_settings_menu.aboutToShow.connect(self._refresh_settings_menu_size)
        self.score_settings_btn.setMenu(self.score_settings_menu)

        self.play_btn = QPushButton("▶ 播放")
        self.play_btn.setToolTip("播放 / 暫停 (Space)")
        self.play_btn.setMinimumHeight(28)
        self.play_btn.setMinimumWidth(76)
        self.play_btn.setStyleSheet(
            "QPushButton { font-weight: bold; padding: 4px 10px; background-color: #107c41; color: white; border-radius: 4px; }"
            "QPushButton:hover { background-color: #0c5e31; }"
        )
        self.play_btn.clicked.connect(self._on_play_toggle)
        row1.addWidget(self.play_btn)

        self.restart_btn = QPushButton("⏮ 重頭")
        self.restart_btn.setMinimumHeight(28)
        self.restart_btn.clicked.connect(self._on_restart)
        row1.addWidget(self.restart_btn)

        row1.addWidget(QLabel("BPM:"))
        self.bpm_spin = QSpinBox()
        self.bpm_spin.setRange(30, 260)
        self.bpm_spin.setValue(self._bpm)
        self.bpm_spin.setFixedWidth(58)
        self.bpm_spin.setMinimumHeight(26)
        self.bpm_spin.valueChanged.connect(self._on_bpm_change)
        row1.addWidget(self.bpm_spin)

        self.metronome_chk = QCheckBox("🥁 節拍器")
        self.metronome_chk.setToolTip(
            "勾選後於播放樂譜期間持續跟拍響節拍器\n"
            "（註：不論是否勾選，按播放前皆會先響 1 小節預備拍以利抓拍！）"
        )
        self.metronome_chk.setStyleSheet("font-weight: bold; color: #334155; padding: 0 4px;")
        self.metronome_chk.toggled.connect(self._on_metronome_toggle)
        row1.addWidget(self.metronome_chk)

        row1.addWidget(QLabel("拍號:"))
        self.time_sig_combo = QComboBox()
        self.time_sig_combo.addItems(list(self.TIME_SIGNATURES.keys()))
        self.time_sig_combo.setCurrentText("4/4")
        self.time_sig_combo.setFixedWidth(60)
        self.time_sig_combo.setMinimumHeight(26)
        self.time_sig_combo.currentTextChanged.connect(self._on_time_sig_change)
        row1.addWidget(self.time_sig_combo)

        row1.addWidget(QLabel("倍率:"))
        self.speed_spin = QDoubleSpinBox()
        self.speed_spin.setRange(0.5, 3.0)
        self.speed_spin.setSingleStep(0.1)
        self.speed_spin.setDecimals(1)
        self.speed_spin.setSuffix("x")
        self.speed_spin.setValue(1.0)
        self.speed_spin.setFixedWidth(68)
        self.speed_spin.setMinimumHeight(26)
        self.speed_spin.valueChanged.connect(self._on_speed_change)
        row1.addWidget(self.speed_spin)

        self.sound_btn = QPushButton("🔊 聲音：開")
        self.sound_btn.setCheckable(True)
        self.sound_btn.setChecked(True)
        self.sound_btn.setMinimumHeight(26)
        self.sound_btn.setStyleSheet(
            "QPushButton { padding: 2px 8px; border-radius: 4px; font-weight: bold; "
            "background-color: #e6f4ea; color: #137333; border: 1px solid #a8dab5; }"
            "QPushButton:!checked { background-color: #f1f3f4; color: #5f6368; border: 1px solid #dadce0; }"
        )
        self.sound_btn.toggled.connect(self._on_sound_toggle)
        row1.addWidget(self.sound_btn)

        self.timbre_combo = QComboBox()
        self.timbre_combo.addItems(list(NoteSynthesizer.TIMBRES.keys()))
        self.timbre_combo.setCurrentText("小提琴")
        self._synth.timbre = "小提琴"
        self.timbre_combo.setMinimumWidth(86)
        self.timbre_combo.setMinimumHeight(26)
        self.timbre_combo.setMaxVisibleItems(19)
        self.timbre_combo.setToolTip(
            f"選擇真實樂器音色 ({self._synth.soundfont_name})\n"
            "• 單行獨奏：使用此處所選樂器（預設小提琴）\n"
            "• 鋼琴雙手譜：預設鋼琴；改選其他樂器時右手切換為所選樂器、左手維持鋼琴\n"
            "• 多樂器重奏總譜：一律依各聲部原樂器發聲"
        )
        self.timbre_combo.currentTextChanged.connect(self._on_timbre_change)
        row1.addWidget(self.timbre_combo)

        row1.addWidget(self.score_settings_btn)

        row1.addStretch()

        # 縮放與頁數（整合至同一列右側）
        zoom_out_btn = QPushButton("🔍-")
        zoom_out_btn.setFixedSize(30, 25)
        zoom_out_btn.clicked.connect(lambda: self._adjust_zoom(-0.1))
        row1.addWidget(zoom_out_btn)

        self.zoom_label = QLabel("100%")
        self.zoom_label.setMinimumWidth(38)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row1.addWidget(self.zoom_label)

        zoom_in_btn = QPushButton("🔍+")
        zoom_in_btn.setFixedSize(30, 25)
        zoom_in_btn.clicked.connect(lambda: self._adjust_zoom(0.1))
        row1.addWidget(zoom_in_btn)

        fit_width_btn = QPushButton("適應")
        fit_width_btn.setToolTip("適應視窗寬度")
        fit_width_btn.setMinimumHeight(25)
        fit_width_btn.clicked.connect(self._fit_to_width)
        row1.addWidget(fit_width_btn)

        self.prev_btn = QPushButton("◀")
        self.prev_btn.setFixedSize(26, 25)
        self.prev_btn.clicked.connect(self._on_prev_page)
        row1.addWidget(self.prev_btn)

        self.page_label = QLabel("第 0 / 0 頁")
        self.page_label.setMinimumWidth(64)
        self.page_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_label.setStyleSheet("font-weight: bold; color: #333;")
        row1.addWidget(self.page_label)

        self.next_btn = QPushButton("▶")
        self.next_btn.setFixedSize(26, 25)
        self.next_btn.clicked.connect(self._on_next_page)
        row1.addWidget(self.next_btn)

        self.top_btn = QPushButton("⏫")
        self.top_btn.setToolTip("回到樂譜頂端")
        self.top_btn.setFixedSize(28, 25)
        self.top_btn.clicked.connect(self._scroll_to_top)
        row1.addWidget(self.top_btn)

        main_layout.addWidget(toolbar)

        # === 音符即時資訊檢視與校準列 (Note Inspector & Calibration Panel) ===
        self.inspector_bar = QFrame()
        self.inspector_bar.setStyleSheet(
            "QFrame { background-color: #fffbeb; border-bottom: 1px solid #fde68a; padding: 3px 10px; }"
        )
        insp_layout = QVBoxLayout(self.inspector_bar)
        insp_layout.setContentsMargins(6, 2, 6, 2)
        insp_layout.setSpacing(2)

        # 保留 measure_label 物件供內部狀態紀錄，但不顯示重複的左側紅框以保持畫面簡潔
        self.measure_label = QLabel("小節：-- / --")
        self.measure_label.hide()

        self.note_detail_label = QLabel(
            "🔎 音符狀態：尚未載入樂譜（載入後可直接點擊樂譜任意音符跳轉並試聽）"
        )
        self.note_detail_label.setStyleSheet("font-size: 13px; color: #1e293b; font-weight: 500;")
        insp_layout.addWidget(self.note_detail_label)

        # 各聲部獨立狀態列（每聲部前方附可點擊喇叭 🔊 / 🔇 按鈕，點擊即可切換靜音並與樂譜設定雙向同步）
        self._part_status_container = QWidget()
        self._part_status_container.setStyleSheet("background: transparent;")
        self._part_status_layout = QVBoxLayout(self._part_status_container)
        self._part_status_layout.setContentsMargins(0, 0, 0, 0)
        self._part_status_layout.setSpacing(1)
        self._part_status_container.hide()
        insp_layout.addWidget(self._part_status_container)

        self.show_note_status_chk.toggled.connect(self.inspector_bar.setVisible)
        main_layout.addWidget(self.inspector_bar)

        # === 樂譜捲動檢視區域 (QScrollArea) ===
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll_area.setStyleSheet(
            "QScrollArea { background-color: #525659; border: none; }"
        )
        self.scroll_area.verticalScrollBar().valueChanged.connect(self._on_scroll_changed)

        self.score_view = ScoreViewWidget()
        self.score_view.page_clicked.connect(self._on_score_clicked)
        self.scroll_area.setWidget(self.score_view)
        self.floating_measure_overlay = FloatingMeasureOverlay(self.scroll_area.viewport())
        self.scroll_area.viewport().installEventFilter(self)

        self.placeholder_label = QLabel(
            "<h3>🎼 尚未載入樂譜</h3>"
            "<p>支援 <b>PDF、MuseScore (.mscz/.mscx)、MusicXML、MIDI</b> 與 <b>拍照圖片 (JPG / PNG / WEBP)</b></p>"
            "<p>載入後自動偵測五線譜、調號、休止符與各聲部音符，支援 <b>全曲播放 / 點擊音符試聽 / 單聲部靜音伴奏</b></p>"
            "<p>點擊上方選單「<b>檔案 → 開啟樂譜 (Ctrl+O)</b>」或直接將檔案<b>拖曳至此處</b></p>"
        )
        self.placeholder_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.placeholder_label.setStyleSheet(
            "QLabel { color: #d0d0d0; font-size: 15px; padding: 60px; line-height: 160%; }"
        )
        self.score_view.layout.addWidget(self.placeholder_label)

        main_layout.addWidget(self.scroll_area)

        # === 底部狀態與快捷鍵指引列 ===
        self.status_bar = QFrame()
        self.status_bar.setStyleSheet(
            "QFrame { background-color: #f1f3f5; border-top: 1px solid #ced4da; padding: 4px 12px; }"
        )
        sb_layout = QHBoxLayout(self.status_bar)
        sb_layout.setContentsMargins(0, 0, 0, 0)

        self.status_text = QLabel("準備就緒。支援拖曳 PDF / 圖檔，點擊樂譜任意音符可跳轉並檢視資訊。")
        self.status_text.setStyleSheet("color: #495057; font-size: 12px;")
        sb_layout.addWidget(self.status_text)

        sb_layout.addStretch()

        shortcut_hint = QLabel(
            "快捷鍵：[Space] 播放/暫停 | [Home] 重頭 | [ [ / ] ] 上/下一音 | [點擊樂譜] 跳轉試聽 | [F11] 全螢幕"
        )
        shortcut_hint.setStyleSheet("color: #6c757d; font-size: 12px;")
        sb_layout.addWidget(shortcut_hint)

        main_layout.addWidget(self.status_bar)

    def load_file(self, file_path: str):
        """載入 PDF 或圖片檔案並自動執行五線譜與音符分析"""
        if not os.path.exists(file_path):
            QMessageBox.critical(self, "錯誤", f"找不到檔案：{file_path}")
            return False

        ext = os.path.splitext(file_path)[1].lower()
        try:
            self._stop_playing()
            if self._doc is not None:
                try:
                    self._doc.close()
                except Exception:
                    pass
            self._raw_pixmaps.clear()
            self._enhanced_pixmaps.clear()
            self._loaded_file_path = file_path
            self._orig_raw_pixmaps.clear()
            self._orig_enhanced_pixmaps.clear()
            self._orig_analysis = None
            self._raw_rgb_pages.clear()
            self._analysis = None
            self._doc = None
            self._sym_score = None
            self._sym_source_format = ""
            self._reflow_timer.stop()

            self._current_page = 0
            self._current_beat = 0.0
            self._stop_at_beat = None
            self._last_scrolled_staff = (-1, -1)
            self._hide_floating_measure()
            self._last_played_event_idx = -1

            if SymbolicScoreLoader.is_symbolic_file(file_path):
                # 原生載入 MusicXML (.musicxml/.xml/.mxl)、MuseScore (.mscz/.mscx) 或 MIDI (.mid/.midi)
                # 依目前螢幕檢視區寬度（或手動每行 3~10 小節）動態計算畫布寬度與每行小節數
                sym, sym_fmt = SymbolicScoreLoader.parse(file_path)
                self._sym_score = sym
                self._sym_source_format = sym_fmt
                target_w = self._calc_symbolic_page_width()
                self._last_reflow_vp_w = self.scroll_area.viewport().width()
                rgb_pages, analysis = SymbolicScoreLoader.render(
                    sym,
                    sym_fmt,
                    page_width=target_w,
                    measures_per_line=self._selected_measures_per_line(),
                )
                self._doc = None
                self._page_count = len(rgb_pages)
                self._raw_rgb_pages = rgb_pages
                self._analysis = analysis
                for rgb in rgb_pages:
                    rh, rw, _ = rgb.shape
                    qimg = QImage(rgb.data, rw, rh, rw * 3, QImage.Format.Format_RGB888)
                    pm = QPixmap.fromImage(qimg.copy())
                    self._raw_pixmaps.append(pm)
                    self._enhanced_pixmaps.append(pm)
            else:
                if ext == ".pdf":
                    doc = fitz.open(file_path)
                elif ext in [".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"]:
                    img_doc = fitz.open(file_path)
                    pdf_bytes = img_doc.convert_to_pdf()
                    doc = fitz.open("pdf", pdf_bytes)
                    img_doc.close()
                else:
                    QMessageBox.warning(
                        self,
                        "不支援的格式",
                        f"未支援的樂譜檔案格式：{ext}\n支援 PDF、MuseScore (.mscz/.mscx)、MusicXML (.musicxml/.mxl/.xml)、MIDI (.mid/.midi) 與圖片檔。",
                    )
                    return False

                self._doc = doc
                self._page_count = doc.page_count

                # 1. PDF 以 300 DPI 高解析渲染（純白向量 PDF 自動保留原字體抗鋸齒不套用翻拍濾鏡！）；一般圖片保持 150 DPI 避免雙重縮放
                self._render_all_pages(is_pdf=(ext == ".pdf"))

                # 2. 數位向量 PDF 優先讀取內嵌音樂字型座標，掃描 PDF/照片則執行 OpenCV OMR 分析
                self._run_score_analysis(is_pdf=(ext == ".pdf"))

                # 2a. 保存原版高解析頁面與分析結果，並依螢幕寬度（或手動小節數）自動對 PDF 進行無損小節重排！
                self._orig_raw_pixmaps = list(self._raw_pixmaps)
                self._orig_enhanced_pixmaps = list(self._enhanced_pixmaps)
                self._orig_analysis = self._analysis
                self._last_reflow_vp_w = self.scroll_area.viewport().width()
                if self._orig_analysis is not None and self._orig_analysis.has_staves and self._measures_per_line_mode != "orig":
                    self._apply_pdf_reflow_inplace()

            # 2b. 若樂譜上辨識到明確拍號（如 2/4、4/4、2/2）與速度標記（如 ♩ = 116），自動同步設定至工具列！
            auto_meta_tags = []
            if self._analysis:
                det_ts = self._analysis.detected_time_sig
                if det_ts and det_ts in self.TIME_SIGNATURES:
                    new_beats = self.TIME_SIGNATURES[det_ts]
                    self.time_sig_combo.blockSignals(True)
                    self.time_sig_combo.setCurrentText(det_ts)
                    self.time_sig_combo.blockSignals(False)
                    need_rebuild = (
                        abs(new_beats - self._analysis.beats_per_measure) > 1e-6
                        or (not self._enable_repeats and bool(self._analysis.repeat_sections))
                    )
                    self._beats_per_measure = new_beats
                    if need_rebuild:
                        self._analyzer.rebuild_timeline(
                            self._analysis,
                            beats_per_measure=self._beats_per_measure,
                            enable_repeats=self._enable_repeats,
                        )
                    auto_meta_tags.append(f"拍號 {det_ts}")

                det_bpm = self._analysis.detected_bpm
                if det_bpm and 30 <= det_bpm <= 260:
                    self._bpm = det_bpm
                    self.bpm_spin.blockSignals(True)
                    self.bpm_spin.setValue(det_bpm)
                    self.bpm_spin.blockSignals(False)
                    auto_meta_tags.append(f"速度 {det_bpm} BPM")

                if self._analysis.detected_key_fifths != 0:
                    auto_meta_tags.append(f"調號 {format_key_signature_label(self._analysis.detected_key_fifths)}")
                # 先執行通用跨系統樂器名稱統一與無標示主奏/伴奏預設規則，確保狀態列與聲部選單完全一致
                unify_score_part_names(self._analysis)
                if self._is_piano_grand_staff():
                    auto_meta_tags.append("鋼琴雙手大譜表")
                    # 鋼琴譜預設自動切換右上方樂器選單為「鋼琴」（後續改選其他樂器時右手隨選、左手維持鋼琴！）
                    self.timbre_combo.setCurrentText("鋼琴")
                    self._synth.timbre = "鋼琴"
                elif self._analysis.is_grand_staff:
                    part_descs = []
                    seen_p = set()
                    for pg_o in self._analysis.pages:
                        for st_o in pg_o.staves:
                            nm_o = (st_o.part_name or st_o.instrument_timbre or "").strip()
                            if nm_o and nm_o not in seen_p:
                                seen_p.add(nm_o)
                                if st_o.instrument_timbre and st_o.instrument_timbre not in nm_o:
                                    part_descs.append(f"{nm_o}({st_o.instrument_timbre})")
                                else:
                                    part_descs.append(nm_o)
                    if part_descs:
                        auto_meta_tags.append(f"多樂器重奏總譜（{' / '.join(part_descs[:5])}）")
                    else:
                        auto_meta_tags.append("多樂器重奏總譜")
                else:
                    # 單一樂器獨奏譜（非鋼琴雙手譜、非重奏譜）：
                    # 若譜面有明確標示獨奏樂器（如「♭E調中音薩克斯」/ Flute / Cello / Viola），自動選用並顯示說明；否則一律預設為「小提琴」！
                    det_lbl = (self._analysis.detected_instrument_label or "").strip()
                    det_imb = (self._analysis.detected_instrument_timbre or "").strip()
                    if not det_imb:
                        for pg_o in self._analysis.pages:
                            for st_o in pg_o.staves:
                                if st_o.instrument_timbre and st_o.instrument_timbre != "鋼琴":
                                    det_imb = st_o.instrument_timbre
                                    det_lbl = det_lbl or st_o.part_name or det_imb
                                    break
                            if det_imb:
                                break
                    if det_imb and det_imb != "鋼琴" and det_imb in NoteSynthesizer.TIMBRES:
                        self.timbre_combo.setCurrentText(det_imb)
                        self._synth.timbre = det_imb
                        if det_lbl and det_lbl != det_imb:
                            auto_meta_tags.append(f"樂器標示：{det_lbl}（{det_imb}）")
                        else:
                            auto_meta_tags.append(f"樂器標示：{det_imb}")
                    else:
                        self.timbre_combo.setCurrentText("小提琴")
                        self._synth.timbre = "小提琴"
                        auto_meta_tags.append("單一樂器預設：小提琴")

            # 2c. 依偵測到的聲部數量建立「聲部發聲開關 CheckBox 列」
            self._rebuild_part_mixer_ui()

            # 3. 預設自適應寬度呈現並顯示初始游標與第一音符校準資訊
            self._fit_to_width()

            file_name = os.path.basename(file_path)
            if self._analysis and self._analysis.has_staves:
                n_staves = sum(len(p.staves) for p in self._analysis.pages)
                n_events = len(self._analysis.events)
                rep_info = ""
                if self._analysis.repeat_sections:
                    sec_str = ", ".join(f"M{s}~M{e}" for s, e in self._analysis.repeat_sections)
                    rep_info = f"、反覆 ||: {sec_str} :||"
                meta_info = f"、自動套用 {' / '.join(auto_meta_tags)}" if auto_meta_tags else ""
                self.status_text.setText(
                    f"已載入：{file_name}（{self._page_count} 頁 | 偵測到 {n_staves} 行五線譜、"
                    f"共 {self._analysis.total_measures} 小節{rep_info}{meta_info}、{n_events} 個演奏事件）"
                )
                self._sync_playhead_visual(scroll_to_staff=False)
            else:
                self.status_text.setText(
                    f"已載入：{file_name}（共 {self._page_count} 頁，未偵測到五線譜，已切換為純垂直捲動模式）"
                )
                self.measure_label.setText("小節：-- / --")
                self.note_detail_label.setText("🔎 此檔案未偵測到五線譜結構，目前使用純垂直捲動模式。")

            self.page_label.setText(f"第 1 / {self._page_count} 頁")
            return True

        except Exception as e:
            QMessageBox.critical(self, "開啟失敗", f"無法解析樂譜檔案：\n{str(e)}")
            return False

    def _render_all_pages(self, is_pdf: bool = True):
        if not self._doc:
            return

        self._raw_pixmaps.clear()
        self._enhanced_pixmaps.clear()
        self._raw_rgb_pages.clear()
        for page_idx in range(self._page_count):
            page = self._doc[page_idx]
            # 真實 PDF 以 300 DPI 高解析向量渲染（單頁寬度上限 3000px）；一般圖片檔維持原 150 DPI 避免雙重內插模糊
            if is_pdf:
                scale = min(300.0 / 72.0, 3000.0 / max(1.0, float(page.rect.width)))
            else:
                scale = 150.0 / 72.0
            zoom_matrix = fitz.Matrix(scale, scale)
            pix = page.get_pixmap(matrix=zoom_matrix, alpha=False)
            qimg = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888)
            pm = QPixmap.fromImage(qimg.copy())
            self._raw_pixmaps.append(pm)

            rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3).copy()
            self._raw_rgb_pages.append(rgb)

            # 純白數位向量 PDF 保留原始抗鋸齒高清字體，僅泛黃/翻拍照片套用去底色增強濾鏡
            if ScoreAnalyzer.is_clean_digital_page(rgb):
                self._enhanced_pixmaps.append(pm)
            else:
                enh_rgb = np.ascontiguousarray(ScoreAnalyzer.enhance_score_rgb(rgb))
                eh, ew, _ = enh_rgb.shape
                enh_qimg = QImage(enh_rgb.data, ew, eh, ew * 3, QImage.Format.Format_RGB888)
                self._enhanced_pixmaps.append(QPixmap.fromImage(enh_qimg.copy()))

    def _run_score_analysis(self, is_pdf: bool = False):
        if not self._raw_rgb_pages:
            self._analysis = None
            return
        try:
            # 若為數位向量 PDF（如 MuseScore 匯出），優先解析內嵌向量音樂字型（100% 精準支援大譜表/調號/低音譜號）
            if is_pdf and self._doc is not None:
                vec_res = PDFVectorAnalyzer.analyze_pdf_document(
                    self._doc,
                    beats_per_measure=self._beats_per_measure,
                    enable_repeats=self._enable_repeats,
                )
                if vec_res is not None and vec_res.has_staves:
                    self._analysis = vec_res
                    return
            self._analysis = self._analyzer.analyze_pages(
                self._raw_rgb_pages,
                beats_per_measure=self._beats_per_measure,
                enable_repeats=self._enable_repeats,
            )
            # 混合型 PDF（音符為掃描圖或曲線、但內含文字層／向量開口線）：同步借用 PDF 原生層補強樂器、速度與表情！
            if is_pdf and self._doc is not None and self._analysis is not None:
                PDFVectorAnalyzer.enrich_omr_from_pdf(self._doc, self._analysis)
        except Exception:
            self._analysis = None

    def _update_view_scale(self):
        if not self._raw_pixmaps:
            return

        if self.placeholder_label:
            self.placeholder_label.hide()

        source_pixmaps = (
            self._enhanced_pixmaps
            if (self._enhance_view and len(self._enhanced_pixmaps) == len(self._raw_pixmaps))
            else self._raw_pixmaps
        )

        scaled_pixmaps = []
        for pm in source_pixmaps:
            target_w = max(200, int(pm.width() * self._zoom_factor))
            scaled_pm = pm.scaledToWidth(target_w, Qt.TransformationMode.SmoothTransformation)
            scaled_pixmaps.append(scaled_pm)

        self.score_view.set_pages(scaled_pixmaps, self._analysis, self._show_debug_overlay)
        self.score_view.resize(self.score_view.sizeHint())
        self.zoom_label.setText(f"{int(self._zoom_factor * 100)}%")
        # 縮放比例變更後每個畫面可容納的小節數會改變，先收起舊比例浮動預覽並即時重算游標
        self._hide_floating_measure()

        if self._use_note_tracking():
            self._sync_playhead_visual(scroll_to_staff=False)

    def _use_note_tracking(self) -> bool:
        return (
            self._analysis is not None
            and self._analysis.has_staves
            and len(self._analysis.events) > 0
        )

    def _fit_to_width(self):
        if not self._raw_pixmaps:
            return
        viewport_w = self.scroll_area.viewport().width() - 40
        if viewport_w <= 100:
            viewport_w = 800
        base_w = self._raw_pixmaps[0].width()
        if base_w > 0:
            factor = viewport_w / base_w
            self._zoom_factor = max(0.2, min(3.0, factor))
            self._update_view_scale()

    def _adjust_zoom(self, delta: float):
        if not self._raw_pixmaps:
            return
        new_factor = round(self._zoom_factor + delta, 1)
        self._zoom_factor = max(0.3, min(3.0, new_factor))
        has_reflowable = (self._sym_score is not None) or (
            self._orig_analysis is not None and self._orig_analysis.has_staves
        )
        # 放大／縮小音符尺寸時（非 PDF 原版模式），同步動態重新計算每行可容納的小節數，絕不超出畫面右側或浪費留白！
        if has_reflowable and self._measures_per_line_mode != "orig" and not self._is_playing:
            if self._measures_per_line_mode != "auto":
                self._measures_per_line_mode = "auto"
                self.measures_per_line_combo.blockSignals(True)
                self.measures_per_line_combo.setCurrentIndex(0)
                self.measures_per_line_combo.blockSignals(False)
            self._reflow_current_score(force=True, keep_zoom=True)
            return
        self._update_view_scale()

    @staticmethod
    def _part_key_for_staff(st: StaffInfo, pos_in_sys: int, sys_len: int) -> str:
        if st.part_name:
            return st.part_name
        if sys_len == 1:
            return "主聲部 (獨奏)"
        if sys_len == 2:
            return "右手 RH" if pos_in_sys == 0 else "左手 LH"
        if sys_len >= 3:
            return f"聲部 {pos_in_sys + 1}"
        return "主聲部 (獨奏)"

    @staticmethod
    def _part_key_for_event(ev: NoteEvent) -> str:
        if ev.part_name:
            return ev.part_name
        if ev.hand == "RH":
            return "右手 RH"
        if ev.hand == "LH":
            return "左手 LH"
        return ev.hand or "主聲部 (獨奏)"

    def _rebuild_part_mixer_ui(self):
        """依目前樂譜聲部數量動態建立各聲部發聲開關 CheckBox，以及音符狀態列前方可點擊的喇叭 (🔊 / 🔇) 圖案列"""
        self._part_enabled.clear()
        self._part_checkboxes.clear()
        self._part_status_rows.clear()
        while self.part_mixer_layout.count():
            item = self.part_mixer_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        while self._part_status_layout.count():
            item = self._part_status_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        if not self._analysis or not self._analysis.has_staves:
            self.part_mixer_bar.hide()
            self._part_status_container.hide()
            self.note_detail_label.show()
            self._update_score_settings_btn_label()
            self._refresh_settings_menu_size()
            return

        # 蒐集所有不重複聲部 (key, display_text)（單行獨奏也會顯示 1 個 CheckBox 與喇叭按鈕！）
        ordered_parts: List[Tuple[str, str]] = []
        seen_keys = set()
        for page in self._analysis.pages:
            for st in page.staves:
                sys_ids = st.system_staff_indices if st.system_staff_indices else (
                    sorted({st.staff_index, st.paired_staff_index}) if st.paired_staff_index is not None else [st.staff_index]
                )
                pos = sys_ids.index(st.staff_index) if st.staff_index in sys_ids else 0
                pk = self._part_key_for_staff(st, pos, len(sys_ids))
                if pk and pk not in seen_keys:
                    seen_keys.add(pk)
                    disp = f"{pk} ({st.instrument_timbre})" if (st.instrument_timbre and st.instrument_timbre not in pk and len(sys_ids) >= 3) else pk
                    ordered_parts.append((pk, disp))

        if not ordered_parts:
            self.part_mixer_bar.hide()
            self._part_status_container.hide()
            self.note_detail_label.show()
            self._update_score_settings_btn_label()
            self._refresh_settings_menu_size()
            return

        lbl = QLabel("🎛 聲部發聲（取消勾選即靜音）")
        lbl.setToolTip("勾選：播放該聲部聲音；取消勾選：將該聲部靜音（自彈練習／獨奏自動翻頁）")
        lbl.setStyleSheet("font-weight: bold; font-size: 12px; color: #1e40af; border: none; background: transparent;")
        self.part_mixer_layout.addWidget(lbl)

        for pk, disp in ordered_parts:
            self._part_enabled[pk] = True
            chk = QCheckBox(disp)
            chk.setChecked(True)
            chk.setStyleSheet("font-weight: bold; font-size: 12px; color: #0f172a;")
            chk.setToolTip(f"勾選：播放【{disp}】聲音；取消勾選：將【{disp}】靜音以自行演奏")
            chk.toggled.connect(lambda checked, key=pk: self._on_part_sound_toggled(key, checked))
            self.part_mixer_layout.addWidget(chk)
            self._part_checkboxes[pk] = chk

            # 同步於音符狀態列建立該聲部專屬列（左側可點擊喇叭 🔊 / 🔇 + 右側即時音符資訊）
            row_w = QWidget()
            row_w.setStyleSheet("background: transparent;")
            row_h = QHBoxLayout(row_w)
            row_h.setContentsMargins(0, 0, 0, 0)
            row_h.setSpacing(6)

            spk_btn = QToolButton()
            spk_btn.setText("🔊")
            spk_btn.setCheckable(True)
            spk_btn.setChecked(True)
            spk_btn.setFixedSize(24, 20)
            spk_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            spk_btn.setToolTip(f"點擊切換【{disp}】發聲／靜音")
            spk_btn.setStyleSheet(
                "QToolButton { border: none; background: transparent; font-size: 14px; padding: 0px; }"
                "QToolButton:hover { background-color: #fef3c7; border-radius: 4px; }"
            )
            spk_btn.clicked.connect(lambda checked, key=pk: self._on_part_speaker_clicked(key, checked))
            row_h.addWidget(spk_btn)

            info_lbl = QLabel(f"[{pk}] 就緒")
            info_lbl.setStyleSheet("font-size: 13px; color: #1e293b; font-weight: 500; background: transparent;")
            row_h.addWidget(info_lbl, 1)

            self._part_status_layout.addWidget(row_w)
            self._part_status_rows[pk] = (spk_btn, info_lbl)

        self.note_detail_label.hide()
        self._part_status_container.show()
        self.part_mixer_bar.show()
        self._update_score_settings_btn_label()
        self._refresh_settings_menu_size()

    def _on_part_speaker_clicked(self, part_key: str, checked: bool):
        """點擊音符狀態列左側喇叭按鈕：立即切換該聲部靜音並雙向同步「樂譜設定」內的 CheckBox"""
        chk = self._part_checkboxes.get(part_key)
        if chk is not None and chk.isChecked() != bool(checked):
            chk.setChecked(bool(checked))
        else:
            self._on_part_sound_toggled(part_key, checked)

    def _sync_part_speaker_visual(self, part_key: str, enabled: bool):
        row_pair = self._part_status_rows.get(part_key)
        if row_pair is None:
            return
        spk_btn, info_lbl = row_pair
        spk_btn.blockSignals(True)
        spk_btn.setChecked(bool(enabled))
        spk_btn.setText("🔊" if enabled else "🔇")
        spk_btn.blockSignals(False)
        info_lbl.setStyleSheet(
            "font-size: 13px; color: #1e293b; font-weight: 500; background: transparent;"
            if enabled
            else "font-size: 13px; color: #94a3b8; font-weight: 500; background: transparent;"
        )

    def _refresh_settings_menu_size(self):
        """動態更新「⚙ 樂譜設定」QMenu 與內嵌面板尺寸，確保新增的聲部 CheckBox 完整顯示不被裁切"""
        self.part_mixer_layout.activate()
        self.part_mixer_bar.adjustSize()
        self._settings_panel.setMinimumSize(250, 0)
        self._settings_panel.setMaximumSize(16777215, 16777215)
        if self._settings_panel.layout() is not None:
            self._settings_panel.layout().activate()
        sh = self._settings_panel.sizeHint()
        w = max(250, sh.width())
        h = max(140, sh.height())
        self._settings_panel.setFixedSize(w, h)
        self.score_settings_menu.setFixedSize(w + 12, h + 12)

    def _update_score_settings_btn_label(self):
        self.score_settings_btn.setText("⚙ 樂譜設定")

    def _on_part_sound_toggled(self, part_key: str, checked: bool):
        self._part_enabled[part_key] = bool(checked)
        self._sync_part_speaker_visual(part_key, bool(checked))
        self._update_score_settings_btn_label()
        if not checked and self._is_playing:
            # 靜音某聲部時微調提示，不中斷其他聲部伴奏
            self.status_text.setText(f"已將【{part_key}】設為靜音（自彈練習模式），其餘聲部持續伴奏。")
        elif checked:
            self.status_text.setText(f"已恢復【{part_key}】發聲。")
        if self._use_note_tracking():
            self._sync_playhead_visual(scroll_to_staff=False)

    def _is_piano_grand_staff(self) -> bool:
        """判斷目前樂譜是否為雙手鋼琴譜（含右手 RH 與左手 LH 兩個聲部，而非多樂器重奏總譜）"""
        if not self._analysis or not self._analysis.has_staves:
            return False
        hands = set()
        part_keys = set()
        for p in self._analysis.pages:
            for st in p.staves:
                sys_ids = st.system_staff_indices if st.system_staff_indices else (
                    sorted({st.staff_index, st.paired_staff_index}) if st.paired_staff_index is not None else [st.staff_index]
                )
                if len(sys_ids) >= 3:
                    return False
                if len(sys_ids) == 2:
                    pos = sys_ids.index(st.staff_index) if st.staff_index in sys_ids else 0
                    pk = self._part_key_for_staff(st, pos, 2)
                    part_keys.add(pk)
                    if "RH" in pk or "右手" in pk:
                        hands.add("RH")
                    elif "LH" in pk or "左手" in pk:
                        hands.add("LH")
        return hands == {"RH", "LH"} and len(part_keys) == 2

    def _resolve_event_timbre(self, ev_k: NoteEvent, sys_len: int) -> Optional[str]:
        """依樂譜型態決定單一音符實際發聲音色：
        0. 若音符標記撥弦奏法 (pizz. / +)，一律切換為內建真實弦樂撥弦音色 (GM Program 45)
        1. 多樂器重奏總譜（非鋼琴雙手）：一律使用該聲部原樂器音色，不受右上角選單影響
        2. 鋼琴雙手譜：左手 (LH) 永遠保持「鋼琴」，右手 (RH) 跟隨右上角所選樂器（預設鋼琴）
        3. 單行獨奏譜：使用右上角所選樂器（預設小提琴）
        """
        if "撥弦" in (ev_k.articulation or ""):
            return "撥弦"
        if self._is_piano_grand_staff():
            if ev_k.hand == "LH" or "LH" in (ev_k.part_name or "") or "左手" in (ev_k.part_name or ""):
                return "鋼琴"
            return None  # 右手跟隨右上角選單
        if sys_len >= 2:
            return ev_k.instrument_timbre or None
        return None

    def _trigger_note_event_audio(self, ev_k: NoteEvent, dur_sec: float, sys_len: int) -> None:
        """統一觸發單一音符／和弦事件之真實奏法發聲（支援震音、滑音、顫音、波音、迴音、琶音、撥弦、弱音器、泛音與上下弓）。"""
        mids = ev_k.all_midi_notes
        if not mids:
            return
        art = ev_k.articulation or ""
        ev_timbre = self._resolve_event_timbre(ev_k, sys_len)
        v_scale = float(getattr(ev_k, "velocity_scale", 1.0) or 1.0)
        if "下弓" in art:
            v_scale = min(1.42, v_scale * 1.06)
        is_muted = "弱音器" in art
        is_harm = "泛音" in art
        mute_kw = {"muted": True} if is_muted else {}
        tone_kw = {**mute_kw, **({"harmonic": True} if is_harm else {})}
        trem_alt = getattr(ev_k, "tremolo_alt_notes", None)
        gliss_tgt = int(getattr(ev_k, "gliss_target_midi", 0) or 0)

        st_ev_k = self._analysis.get_staff(ev_k.page_index, ev_k.staff_index) if self._analysis else None
        kf_k = st_ev_k.key_fifths if st_ev_k is not None else (self._analysis.detected_key_fifths if self._analysis else 0)

        if trem_alt:
            self._synth.play_tremolo(
                mids, trem_alt, duration_sec=dur_sec, volume_scale=v_scale, timbre=ev_timbre, **mute_kw,
            )
        elif gliss_tgt > 0 and gliss_tgt != mids[-1]:
            self._synth.play_glissando(
                mids[-1], gliss_tgt, duration_sec=dur_sec, volume_scale=v_scale, timbre=ev_timbre, **mute_kw,
            )
            if len(mids) > 1:
                self._synth.play_chord(
                    mids[:-1], duration_sec=dur_sec, volume_scale=v_scale * 0.85,
                    timbre=ev_timbre, **tone_kw,
                )
        elif "顫音" in art:
            tr_main = mids[-1]
            tr_up = trill_upper_midi(tr_main, key_fifths=kf_k)
            self._synth.play_trill(
                tr_main, tr_up, duration_sec=dur_sec, volume_scale=v_scale, timbre=ev_timbre, **mute_kw,
            )
            if len(mids) > 1:
                self._synth.play_chord(
                    mids[:-1], duration_sec=dur_sec, volume_scale=v_scale * 0.85,
                    timbre=ev_timbre, **tone_kw,
                )
        elif any(k in art for k in ("下波音", "波音", "逆迴音", "迴音")):
            orn_kind = (
                "lower_mordent" if "下波音" in art else (
                    "mordent" if "波音" in art else (
                        "inverted_turn" if "逆迴音" in art else "turn"
                    )
                )
            )
            tr_main = mids[-1]
            tr_up = trill_upper_midi(tr_main, key_fifths=kf_k)
            tr_lo = trill_lower_midi(tr_main, key_fifths=kf_k)
            self._synth.play_ornament(
                tr_main, tr_up, tr_lo, kind=orn_kind, duration_sec=dur_sec,
                volume_scale=v_scale, timbre=ev_timbre, **mute_kw,
            )
            if len(mids) > 1:
                self._synth.play_chord(
                    mids[:-1], duration_sec=dur_sec, volume_scale=v_scale * 0.85,
                    timbre=ev_timbre, **tone_kw,
                )
        elif "琶音" in art and len(mids) > 1:
            self._synth.play_arpeggio(
                mids, duration_sec=dur_sec, volume_scale=v_scale,
                timbre=ev_timbre, downward=("下行琶音" in art), **mute_kw,
            )
        elif len(mids) > 1:
            self._synth.play_chord(
                mids, duration_sec=dur_sec, volume_scale=v_scale,
                timbre=ev_timbre, **tone_kw,
            )
        else:
            self._synth.play_note(
                mids[0], duration_sec=dur_sec, volume_scale=v_scale,
                timbre=ev_timbre, **tone_kw,
            )

    def set_metronome(self, metronome):
        """連結節拍器頁面的 Metronome 引擎，讓自動翻譜預備拍與跟拍直接使用使用者於節拍器選定的音色與音量"""
        self._metronome = metronome

    @staticmethod
    def _metronome_pulse_info(time_sig: str) -> Tuple[int, float]:
        """依拍號回傳 (每小節節拍器點擊次數, 每次點擊間隔之四分音符拍數)：
        - 2/2 (¢): 每小節 2 拍（以二分音符 = 2.0 四分拍為 1 拍）
        - 6/8, 9/8, 12/8: 複拍子 2 / 3 / 4 大拍（以附點四分音符 = 1.5 四分拍為 1 拍）
        - 3/8: 每小節 3 拍（以八分音符 = 0.5 四分拍為 1 拍）
        - 2/4, 3/4, 4/4, 5/4 等: 每小節 num 拍（以四分音符 = 1.0 四分拍為 1 拍）
        """
        if time_sig and "/" in time_sig:
            try:
                num_s, den_s = time_sig.split("/", 1)
                num, den = int(num_s), int(den_s)
                if den == 2:
                    return max(1, num), 2.0
                if den == 8 and num in (6, 9, 12):
                    return num // 3, 1.5
                if den == 8:
                    return max(1, num), 0.5
                if den > 0:
                    return max(1, num), 4.0 / float(den)
            except ValueError:
                pass
        return 4, 1.0

    def _play_metronome_click(self, accent: bool = False):
        if self._metronome is not None:
            self._metronome.play_click(is_accent=accent)
        else:
            self._synth.play_metronome_click(accent=accent)

    def _on_open(self):
        init_dir = self.DEFAULT_SCORE_DIR if os.path.isdir(self.DEFAULT_SCORE_DIR) else ""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "開啟樂譜檔案", init_dir,
            "所有支援樂譜 (*.pdf *.mscz *.mscx *.musicxml *.xml *.mxl *.mid *.midi *.jpg *.jpeg *.png *.webp *.bmp);;"
            "MuseScore / MusicXML / MIDI (*.mscz *.mscx *.musicxml *.xml *.mxl *.mid *.midi);;"
            "PDF 樂譜 (*.pdf);;圖片 (*.jpg *.jpeg *.png *.webp *.bmp);;所有檔案 (*)"
        )
        if file_path:
            self.load_file(file_path)

    def _on_play_toggle(self):
        if not self._raw_pixmaps:
            return
        if self._is_playing:
            self._stop_playing()
        else:
            self._stop_at_beat = None  # 全曲連續播放模式
            self._start_playing()

    def _start_playing(self, count_in: bool = True):
        if self._use_note_tracking() and self._analysis:
            if self._current_beat >= self._analysis.total_beats:
                self._current_beat = 0.0
                self._last_scrolled_staff = (-1, -1)

        self._is_playing = True
        self.play_btn.setText("⏸ 暫停")
        self.play_btn.setStyleSheet(
            "QPushButton { font-weight: bold; padding: 4px 14px; background-color: #d83b01; color: white; border-radius: 4px; }"
            "QPushButton:hover { background-color: #a82e00; }"
        )
        self._scroll_subpixel = 0.0
        self._last_metro_beat = int(self._current_beat) - 1
        self._last_metro_key = None

        # 播放前不論節拍器是否啟用，先響 1 小節預備拍再開始播放（依拍號真實拍點打拍：如 2/2 打 2 拍、6/8 打 2 大拍、4/4 打 4 拍）
        if count_in and self._use_note_tracking() and self._analysis:
            cur_ts_txt = self.time_sig_combo.currentText()
            clicks_per_m, unit_q = self._metronome_pulse_info(cur_ts_txt)
            self._count_in_bpb = clicks_per_m
            self._count_in_unit_q = unit_q
            self._count_in_total_beats = float(clicks_per_m) * unit_q
            self._count_in_beats_done = 0.0
            self._count_in_last_click = 0
            self._count_in_active = True
            self._last_tick_time = time.perf_counter()
            self._play_metronome_click(accent=True)
            self.status_text.setText(f"🥁 預備拍：第 1 / {self._count_in_bpb} 拍")
            self._scroll_timer.start()
            return

        self._count_in_active = False
        # 計算起播拍點之前最後一個事件索引，避免中途起播重播前面小節，同時確保當前拍點雙手／全樂器同步發聲
        self._set_played_index_before(self._current_beat)
        self._last_tick_time = time.perf_counter()

    def _on_metronome_toggle(self, checked: bool):
        self._metronome_enabled = checked
        if checked and self._is_playing and not self._count_in_active:
            self._last_metro_beat = int(self._current_beat)

    def _set_played_index_before(self, beat: float):
        """將已觸發索引精準對齊至指定拍點之前，杜絕點擊跳轉或中途起播時一次重播所有舊音造成破音！"""
        self._last_played_event_idx = -1
        if self._use_note_tracking() and self._analysis:
            for k_i, ev_k in enumerate(self._analysis.events):
                if ev_k.beat_offset < beat - 1e-3:
                    self._last_played_event_idx = k_i
                else:
                    break
        # 立即觸發當前音符發聲與畫面更新
        if self._use_note_tracking():
            self._sync_playhead_visual(scroll_to_staff=True)
        self._scroll_timer.start()

    def _stop_playing(self):
        self._is_playing = False
        self._count_in_active = False
        self._last_metro_beat = -1
        self._last_metro_key = None
        self._stop_at_beat = None
        self._scroll_timer.stop()
        self._hide_floating_measure()
        self._synth.stop_all()
        self._last_played_event_idx = -1
        self.play_btn.setText("▶ 播放")
        self.play_btn.setStyleSheet(
            "QPushButton { font-weight: bold; padding: 4px 14px; background-color: #107c41; color: white; border-radius: 4px; }"
            "QPushButton:hover { background-color: #0c5e31; }"
        )

    def _on_sound_toggle(self, checked: bool):
        self._synth.enabled = checked
        self.sound_btn.setText("🔊 聲音：開" if checked else "🔇 聲音：關")

    def _on_timbre_change(self, text: str):
        self._synth.timbre = text

    def _on_repeat_toggle(self, checked: bool):
        self._enable_repeats = checked
        if self._analysis and self._analysis.has_staves:
            was_playing = self._is_playing
            self._stop_playing()
            self._analyzer.rebuild_timeline(
                self._analysis,
                beats_per_measure=self._beats_per_measure,
                enable_repeats=self._enable_repeats,
            )
            self._current_beat = min(self._current_beat, max(0.0, self._analysis.total_beats - 1e-4))
            self._last_scrolled_staff = (-1, -1)
            self._sync_playhead_visual(scroll_to_staff=False)
            state_str = "已啟用反覆記號重播" if checked else "已關閉反覆記號（直通單遍播放）"
            self.status_text.setText(f"{state_str}（總演奏事件：{len(self._analysis.events)} 個）。")
            if was_playing:
                self._start_playing()

    def _on_enhance_view_toggle(self, checked: bool):
        self._enhance_view = checked
        self._update_view_scale()

    def _on_debug_overlay_toggle(self, checked: bool):
        self._show_debug_overlay = checked
        self.score_view.set_show_debug(checked)

    def _on_restart(self):
        self._stop_playing()
        self._current_beat = 0.0
        self._last_scrolled_staff = (-1, -1)
        self._scroll_to_top()
        if self._use_note_tracking():
            self._sync_playhead_visual(scroll_to_staff=True)

    # === 逐音符步進與單音校準試聽 ===
    def _on_prev_note(self):
        """退回上一個音符，顯示詳細資訊並發聲"""
        if not self._use_note_tracking() or not self._analysis:
            return
        self._stop_playing()
        idx, _ = self._find_event_at_beat(self._current_beat)
        new_idx = max(0, idx - 1)
        self._step_to_event_index(new_idx)

    def _on_next_note(self):
        """前進下一個音符，顯示詳細資訊並發聲"""
        if not self._use_note_tracking() or not self._analysis:
            return
        self._stop_playing()
        idx, _ = self._find_event_at_beat(self._current_beat)
        new_idx = min(len(self._analysis.events) - 1, idx + 1)
        self._step_to_event_index(new_idx)

    def _on_replay_current_note(self):
        """重新試聽目前停留的音符"""
        if not self._use_note_tracking() or not self._analysis:
            return
        self._stop_playing()
        idx, _ = self._find_event_at_beat(self._current_beat)
        self._step_to_event_index(idx)

    def _step_to_event_index(self, idx: int):
        if not self._analysis or not (0 <= idx < len(self._analysis.events)):
            return
        ev = self._analysis.events[idx]
        # 微加 1e-4 確保二分搜尋精準命中此事件
        self._current_beat = ev.beat_offset + min(1e-4, ev.duration_beats * 0.05)
        self._sync_playhead_visual(scroll_to_staff=True)
        if not ev.is_rest and ev.all_midi_notes:
            beats_per_sec = max(0.2, (self._bpm / 60.0) * self._scroll_speed)
            dur_sec = max(0.18, min(0.8, ev.duration_beats / beats_per_sec))
            sys_len = 1
            if 0 <= ev.page_index < len(self._analysis.pages):
                st_match = next(
                    (s for s in self._analysis.pages[ev.page_index].staves if s.staff_index == ev.staff_index),
                    None,
                )
                if st_match is not None:
                    sys_len = len(st_match.system_staff_indices) if st_match.system_staff_indices else (
                        2 if st_match.paired_staff_index is not None else 1
                    )
            self._trigger_note_event_audio(ev, dur_sec, sys_len)
        else:
            self._synth.stop_all()
        self.status_text.setText(
            f"單音步進 [#{ev.event_index}/{len(self._analysis.events)}]："
            f"第 {ev.measure_number} 小節第 {ev.note_index_in_measure} 個 → {ev.note_name} ({ev.note_type})"
        )

    def _on_bpm_change(self, value: int):
        self._bpm = value

    def _on_time_sig_change(self, text: str):
        beats = self.TIME_SIGNATURES.get(text, 4.0)
        if beats != self._beats_per_measure:
            self._beats_per_measure = beats
            if self._analysis and self._analysis.has_staves:
                was_playing = self._is_playing
                self._stop_playing()
                self._analyzer.rebuild_timeline(
                    self._analysis,
                    beats_per_measure=self._beats_per_measure,
                    enable_repeats=self._enable_repeats,
                )
                self._current_beat = 0.0
                self._last_scrolled_staff = (-1, -1)
                if self._use_note_tracking():
                    self._sync_playhead_visual(scroll_to_staff=False)
                if was_playing:
                    self._start_playing()

    def _on_speed_change(self, value):
        self._scroll_speed = round(float(value), 1)

    def _on_scroll_tick(self):
        if not self._is_playing:
            return

        if self._use_note_tracking() and self._analysis:
            now = time.perf_counter()
            dt = max(0.0, min(0.25, now - self._last_tick_time))
            self._last_tick_time = now

            beats_per_sec = (self._bpm / 60.0) * self._scroll_speed

            # 1 小節預備拍倒數階段（不論節拍器是否勾選皆先響 1 小節再正式起播）
            if self._count_in_active:
                self._count_in_beats_done += dt * beats_per_sec
                if self._count_in_beats_done >= self._count_in_total_beats - 1e-4:
                    self._count_in_active = False
                    self._last_metro_beat = int(self._current_beat) - 1
                    self._last_metro_key = None
                    self._set_played_index_before(self._current_beat)
                    self.status_text.setText("▶ 開始播放樂譜。")
                else:
                    unit_q = max(0.25, float(getattr(self, "_count_in_unit_q", 1.0) or 1.0))
                    click_idx = int((self._count_in_beats_done + 1e-4) / unit_q)
                    if click_idx > self._count_in_last_click:
                        self._count_in_last_click = click_idx
                        beat_i = (click_idx % max(1, self._count_in_bpb)) + 1
                        self._play_metronome_click(accent=(beat_i == 1))
                        self.status_text.setText(
                            f"🥁 預備拍：第 {beat_i} / {self._count_in_bpb} 拍"
                        )
                return

            # 套用目前拍點之速度表情倍率（accel. / rit. / rall. / a tempo / più mosso / 曲中換速）與延長記號 (Fermata 𝄐)
            fermata_slowdown = 1.0
            tempo_scale = 1.0
            if self._analysis.events:
                cur_idx_f, cur_ev_f = self._find_event_at_beat(self._current_beat)
                tempo_scale = max(0.45, min(3.20, float(getattr(cur_ev_f, "tempo_scale", 1.0) or 1.0)))
                win_f_lo = max(0, cur_idx_f - 6)
                win_f_hi = min(len(self._analysis.events), cur_idx_f + 6)
                for kf in range(win_f_lo, win_f_hi):
                    ef = self._analysis.events[kf]
                    if "延長記號" in (ef.articulation or "") and ef.beat_offset - 1e-3 <= self._current_beat < ef.beat_offset + max(0.2, ef.duration_beats):
                        fermata_slowdown = 0.55
                        break
            self._current_beat += dt * beats_per_sec * tempo_scale * fermata_slowdown

            # 若為「單小節播放」，到達本小節結尾時自動停止並停在下一小節起點（或本小節尾）
            if self._stop_at_beat is not None and self._current_beat >= self._stop_at_beat:
                target_end = min(self._analysis.total_beats, self._stop_at_beat)
                self._stop_playing()
                # 將游標停在下一小節開頭方便接著按「播本小節」繼續聽下一小節！
                self._current_beat = target_end
                if self._current_beat < self._analysis.total_beats:
                    self._sync_playhead_visual(scroll_to_staff=True)
                    _, next_ev = self._find_event_at_beat(self._current_beat)
                    self.status_text.setText(
                        f"單小節播放完畢，已自動停在第 {next_ev.measure_number} 小節開頭（可再按「播本小節」或 [M] 繼續）。"
                    )
                else:
                    self._current_beat = max(0.0, self._analysis.total_beats - 1e-4)
                    self._sync_playhead_visual(scroll_to_staff=True)
                    self.status_text.setText("最後一小節播放完畢。")
                return

            if self._current_beat >= self._analysis.total_beats:
                self._current_beat = max(0.0, self._analysis.total_beats - 1e-4)
                self._sync_playhead_visual(scroll_to_staff=True)
                self._stop_playing()
                self.status_text.setText("樂譜已播放至最後一小節結尾。")
                return

            self._sync_playhead_visual(scroll_to_staff=True)
            return

        # 無五線譜檔案（純圖檔／未辨識出五線譜）之後備捲動
        vbar = self.scroll_area.verticalScrollBar()
        if vbar.value() >= vbar.maximum():
            self._stop_playing()
            self.status_text.setText("樂譜已滾動至結尾。")
            return

        step = self._scroll_speed * 1.0
        self._scroll_subpixel += step
        int_step = int(self._scroll_subpixel)
        if int_step > 0:
            self._scroll_subpixel -= int_step
            vbar.setValue(vbar.value() + int_step)

    def _find_event_at_beat(self, beat: float) -> Tuple[int, NoteEvent]:
        events = self._analysis.events
        # 找到最後一個 beat_offset <= beat + 1e-4 的事件，再於同一拍點內優先選取非休止音符（右手優先）作主游標
        lo, hi = 0, len(events) - 1
        best = 0
        while lo <= hi:
            mid = (lo + hi) // 2
            if events[mid].beat_offset <= beat + 1e-4:
                best = mid
                lo = mid + 1
            else:
                hi = mid - 1
        target_b = events[best].beat_offset
        group_start = best
        while group_start > 0 and abs(events[group_start - 1].beat_offset - target_b) <= 1e-3:
            group_start -= 1
        # 優先級：右手實體音 > 左手實體音 > 右手休止 > 左手休止
        chosen = best
        best_rank = 99
        for k_g in range(group_start, best + 1):
            eg = events[k_g]
            rank = (2 if eg.is_rest else 0) + (1 if eg.hand == "LH" else 0)
            if rank < best_rank:
                best_rank = rank
                chosen = k_g
        return chosen, events[chosen]

    def _sync_playhead_visual(self, scroll_to_staff: bool = True):
        """根據 _current_beat 計算游標位置、更新音符詳細校準面板，並於播放時雙手同步發聲"""
        if not self._analysis or not self._analysis.events:
            return

        events = self._analysis.events
        idx, ev = self._find_event_at_beat(self._current_beat)
        staff = self._analysis.get_staff(ev.page_index, ev.staff_index)
        if staff is None:
            return
        paired_staff = (
            self._analysis.get_staff(ev.page_index, staff.paired_staff_index)
            if staff.paired_staff_index is not None
            else None
        )

        # 蒐集目前 System 的所有行（單行、2 行鋼琴雙手、或 N 行多樂器重奏總譜）
        system_staves: List[StaffInfo] = []
        if staff.system_staff_indices:
            for s_idx_i in staff.system_staff_indices:
                st_i = self._analysis.get_staff(ev.page_index, s_idx_i)
                if st_i is not None:
                    system_staves.append(st_i)
        if not system_staves:
            system_staves = [staff]
            if paired_staff is not None:
                system_staves.append(paired_staff)
        system_staves.sort(key=lambda s: s.staff_index)
        valid_staves = {s.staff_index for s in system_staves}

        # 若同一拍點有多聲部同時觸發且選到的事件為休止符或裝飾音，
        # 優先改以同拍點的非休止、非裝飾實體主音作為游標錨點，避免整小節休止或裝飾音拖曳游標造成前後回跳！
        if ev.is_rest or ev.is_grace:
            for k_sim in range(max(0, idx - 12), min(len(events), idx + 12)):
                cand = events[k_sim]
                if (
                    not cand.is_rest
                    and not cand.is_grace
                    and cand.page_index == ev.page_index
                    and cand.repeat_pass == ev.repeat_pass
                    and cand.staff_index in valid_staves
                    and abs(cand.beat_offset - ev.beat_offset) <= 1e-3
                ):
                    ev = cand
                    idx = k_sim
                    break

        # 查找當前小節範圍（供全小節休止與最後一音滑行至小節線用）
        cur_m_obj = None
        for m in staff.measures:
            if m.measure_number == ev.measure_number:
                cur_m_obj = m
                break

        # 單音步進暫停狀態下，讓垂直光條精準對齊在該音符符頭正中央（便於校準比對！）
        if not self._is_playing:
            cursor_x = ev.x_norm
        elif ev.is_rest and (ev.rest_measures >= 1 or ev.notes_in_measure <= 1):
            # 僅「整小節／多小節休止」才橫跨整小節均勻前進；部分拍休止符（如四分／八分休止）依節拍滑行至下一事件，絕不來回跳動！
            start_x = cur_m_obj.x_start_norm if cur_m_obj is not None else ev.x_norm
            end_x = cur_m_obj.x_end_norm if cur_m_obj is not None else staff.x_right_norm
            span_b = max(1e-6, ev.duration_beats)
            frac = max(0.0, min(1.0, (self._current_beat - ev.beat_offset) / span_b))
            cursor_x = start_x + (end_x - start_x) * frac
        else:
            # 尋找同一小節（或同系統同遍）下一個起拍事件，依實際拍距 (nxt.beat_offset - ev.beat_offset) 嚴格由左至右單調插值！
            next_x = cur_m_obj.x_end_norm if cur_m_obj is not None else staff.x_right_norm
            span_b = (
                max(1e-4, cur_m_obj.beat_end - ev.beat_offset)
                if cur_m_obj is not None and cur_m_obj.beat_end > ev.beat_offset + 1e-4
                else max(1e-4, ev.duration_beats)
            )
            for j in range(idx + 1, min(len(events), idx + 32)):
                nxt = events[j]
                if nxt.beat_offset <= ev.beat_offset + 1e-4:
                    continue
                if nxt.page_index != ev.page_index or nxt.repeat_pass != ev.repeat_pass:
                    break
                if nxt.staff_index not in valid_staves:
                    break
                if nxt.measure_number == ev.measure_number:
                    if nxt.x_norm >= ev.x_norm - 1e-4:
                        next_x = nxt.x_norm
                        span_b = max(1e-4, nxt.beat_offset - ev.beat_offset)
                        break
                    continue
                break
            frac = max(0.0, min(1.0, (self._current_beat - ev.beat_offset) / span_b))
            cursor_x = ev.x_norm + (next_x - ev.x_norm) * frac

        # 蒐集本拍點整個系統所有行（雙手／多樂器）正在發聲的事件與光圈座標
        active_pts: List[Tuple[float, float, bool]] = []
        active_by_staff: dict = {}
        win_lo = max(0, idx - 24)
        win_hi = min(len(events), idx + 24)
        for k_a in range(win_lo, win_hi):
            ev_a = events[k_a]
            if ev_a.page_index != ev.page_index or ev_a.staff_index not in valid_staves:
                continue
            if ev_a.beat_offset - 1e-3 <= self._current_beat < (ev_a.beat_offset + max(0.05, ev_a.duration_beats)):
                # 同一行若有多重聲部，保留最新起拍或非休止事件
                prev_s = active_by_staff.get(ev_a.staff_index)
                if prev_s is None or (prev_s.is_rest and not ev_a.is_rest) or ev_a.beat_offset >= prev_s.beat_offset:
                    active_by_staff[ev_a.staff_index] = ev_a
                if not ev_a.is_rest:
                    if ev_a.note_ys_norm:
                        for yn_v in ev_a.note_ys_norm:
                            active_pts.append((ev_a.x_norm, yn_v, ev_a.is_grace))
                    else:
                        active_pts.append((ev_a.x_norm, ev_a.y_norm, ev_a.is_grace))

        self.score_view.update_playhead(
            page_index=ev.page_index,
            staff=staff,
            cursor_x_norm=cursor_x,
            note_x_norm=ev.x_norm,
            note_y_norm=ev.y_norm,
            is_rest=ev.is_rest,
            is_grace=ev.is_grace,
            repeat_pass=ev.repeat_pass,
            paired_staff=paired_staff,
            active_note_pts=active_pts,
            system_staves=system_staves,
        )

        # 曲中換拍號即時同步工具列「拍號」顯示（不重算時間軸，純反映目前小節之真實拍號）
        if cur_m_obj is not None and getattr(cur_m_obj, "time_sig", ""):
            m_ts = cur_m_obj.time_sig
            if m_ts in self.TIME_SIGNATURES and self.time_sig_combo.currentText() != m_ts:
                self.time_sig_combo.blockSignals(True)
                self.time_sig_combo.setCurrentText(m_ts)
                self.time_sig_combo.blockSignals(False)

        # 組裝反覆與結構導航 (D.C. / D.S. / Coda) 狀態標籤
        pass_badge = f" [🔁第{ev.repeat_pass}遍]" if ev.repeat_pass >= 2 else ""
        rep_notes = []
        if ev.repeat_start:
            rep_notes.append("||: 反覆起點")
        if ev.repeat_end:
            if ev.repeat_jump_to > 0:
                rep_notes.append(f":|| 播畢回跳 M{ev.repeat_jump_to}")
            else:
                rep_notes.append(":|| 反覆終點")
        elif ev.repeat_jump_to > 0:
            nav_lbl_m = getattr(cur_m_obj, "nav_label", "") if cur_m_obj is not None else ""
            rep_notes.append(f"{nav_lbl_m or '導航'} → 跳至 M{ev.repeat_jump_to}")
        rep_detail = f"  |  反覆：{' • '.join(rep_notes)}" if rep_notes else ""
        if ev.repeat_pass >= 2:
            rep_detail += f" (目前第 {ev.repeat_pass} 遍)"

        # 更新多行狀態資訊列（單行譜顯示 1 行；鋼琴雙手顯示 2 行；N 種樂器重奏總譜依聲部數顯示 N 行，每聲部左側附可點擊喇叭 🔊 / 🔇！）
        clef_zh_map = {"treble": "高音譜", "alto": "中音譜", "tenor": "次中音譜", "bass": "低音譜"}
        if len(system_staves) >= 2:
            badge_parts: List[str] = []
            detail_lines: List[str] = []
            for s_pos, st_obj in enumerate(system_staves):
                st_ev = active_by_staff.get(st_obj.staff_index)
                p_label = self._part_key_for_staff(st_obj, s_pos, len(system_staves))
                clef_tag = clef_zh_map.get((st_ev.clef if st_ev is not None else st_obj.clef) or "treble", "高音譜")
                is_part_on = self._part_enabled.get(p_label, True)
                mute_icon = "🔊" if is_part_on else "🔇"
                mute_tag = "" if is_part_on else " (靜音)"
                short_tag = (
                    "RH" if "RH" in p_label else ("LH" if "LH" in p_label else p_label[:4])
                )
                if st_ev is None or st_ev.is_rest:
                    r_txt = st_ev.note_type if st_ev is not None else "休止"
                    badge_parts.append(f"{short_tag}:休")
                    row_txt = (
                        f"[{p_label} • {clef_tag}{mute_tag}] 第 {ev.measure_number}/{self._analysis.total_measures} 小節  |  類型：【{r_txt}】  |  音高：靜音 (Rest)"
                    )
                else:
                    mids_str = ", ".join(str(m) for m in st_ev.all_midi_notes) if len(st_ev.all_midi_notes) > 1 else f"{st_ev.midi_note} • {st_ev.freq_hz:.1f} Hz"
                    badge_parts.append(f"{short_tag}:{st_ev.note_name}")
                    dyn_info = f"  |  表情：{st_ev.dynamic_mark} ({int(round(st_ev.velocity_scale * 100))}%)" if st_ev.dynamic_mark else ""
                    t_lbl_st = getattr(st_ev, "tempo_mark", "")
                    tempo_st_info = f"  |  速度：{t_lbl_st}" if t_lbl_st else ""
                    art_st_info = f"  |  奏法：{st_ev.articulation}" if st_ev.articulation else ""
                    row_txt = (
                        f"[{p_label} • {clef_tag}{mute_tag}] 第 {st_ev.measure_number}/{self._analysis.total_measures} 小節 第 {st_ev.note_index_in_measure}/{st_ev.notes_in_measure} 音  |  "
                        f"類型：【{st_ev.note_type}】  |  音高：{st_ev.note_name} (MIDI {mids_str})  |  時長：{st_ev.duration_beats:.2f} 拍{dyn_info}{art_st_info}{tempo_st_info}"
                    )
                detail_lines.append(f"{mute_icon} {row_txt}")
                row_pair = self._part_status_rows.get(p_label)
                if row_pair is not None:
                    row_pair[1].setText(row_txt + (f"  {rep_detail.strip()}" if (s_pos == 0 and rep_detail) else ""))
                    self._sync_part_speaker_visual(p_label, is_part_on)
            rep_sym = "||: " if (ev.repeat_start and ev.note_index_in_measure == 1) else ""
            expr_tags = [t for t in (ev.dynamic_mark, getattr(ev, "tempo_mark", "")) if t]
            dyn_badge = f" [{' • '.join(expr_tags)}]" if expr_tags else ""
            summary_str = " | ".join(badge_parts[:3]) + (" ..." if len(badge_parts) > 3 else "")
            self.measure_label.setText(
                f"小節：{rep_sym}{ev.measure_number} / {self._analysis.total_measures}{pass_badge}{dyn_badge}  ♪ {summary_str}"
            )
            self.note_detail_label.setText("\n".join(detail_lines) + (f"\n{rep_detail.strip()}" if rep_detail else ""))
        elif ev.is_rest:
            m_range = (
                f"{ev.measure_number}~{ev.measure_number + ev.rest_measures - 1}"
                if ev.rest_measures > 1 else f"{ev.measure_number}"
            )
            self.measure_label.setText(f"小節：{m_range} / {self._analysis.total_measures}{pass_badge}  ({ev.note_type})")
            solo_txt = (
                f"事件 #{ev.event_index}/{len(events)}  |  "
                f"第 {ev.staff_index + 1} 行 • 第 {m_range} 小節 (第 1/1 個事件)  |  "
                f"類型：【{ev.note_type}】  |  音高：靜音 (Rest)  |  "
                f"時值：{ev.duration_beats:.2f} 拍 (起始 {ev.beat_offset:.2f} 拍){rep_detail}"
            )
            self.note_detail_label.setText(f"🔎 {solo_txt}")
            solo_pk = self._part_key_for_staff(staff, 0, 1)
            row_pair = self._part_status_rows.get(solo_pk)
            if row_pair is not None:
                row_pair[1].setText(solo_txt)
                self._sync_part_speaker_visual(solo_pk, self._part_enabled.get(solo_pk, True))
        else:
            rep_sym = "||: " if (ev.repeat_start and ev.note_index_in_measure == 1) else ""
            expr_tags = [t for t in (ev.dynamic_mark, getattr(ev, "tempo_mark", "")) if t]
            dyn_badge = f" [{' • '.join(expr_tags)}]" if expr_tags else ""
            t_lbl_s = getattr(ev, "tempo_mark", "")
            t_sc_s = getattr(ev, "tempo_scale", 1.0)
            tempo_info = f"  |  速度：{t_lbl_s} ({int(round(t_sc_s * 100))}%)" if t_lbl_s else ""
            dyn_info = f"  |  表情：{ev.dynamic_mark} ({int(round(ev.velocity_scale * 100))}%)" if ev.dynamic_mark else ""
            self.measure_label.setText(
                f"小節：{rep_sym}{ev.measure_number} / {self._analysis.total_measures}{pass_badge}{dyn_badge}  ♪ {ev.note_name}"
            )
            solo_txt = (
                f"事件 #{ev.event_index}/{len(events)}  |  "
                f"第 {ev.staff_index + 1} 行 • 第 {ev.measure_number} 小節 "
                f"第 {ev.note_index_in_measure}/{ev.notes_in_measure} 個音符  |  "
                f"類型：【{ev.note_type}】  |  "
                f"音高：{ev.note_name} (MIDI {ev.midi_note} • {ev.freq_hz:.1f} Hz)  |  "
                f"時長：{ev.duration_beats:.2f} 拍{dyn_info}{tempo_info}{rep_detail}"
            )
            self.note_detail_label.setText(f"🔎 {solo_txt}")
            solo_pk = self._part_key_for_staff(staff, 0, 1)
            row_pair = self._part_status_rows.get(solo_pk)
            if row_pair is not None:
                row_pair[1].setText(solo_txt)
                self._sync_part_speaker_visual(solo_pk, self._part_enabled.get(solo_pk, True))

        # 連續播放中：一次觸發所有 beat_offset <= _current_beat 的未發聲事件（並略過超過 0.5 拍的過期事件，徹底防跳轉破音！）
        if self._is_playing:
            if self._metronome_enabled and not self._count_in_active:
                cur_ts_m = (
                    cur_m_obj.time_sig
                    if (cur_m_obj is not None and getattr(cur_m_obj, "time_sig", ""))
                    else self.time_sig_combo.currentText()
                )
                _, unit_q = self._metronome_pulse_info(cur_ts_m)
                if cur_m_obj is not None:
                    local_slot = max(0, int(((self._current_beat - cur_m_obj.beat_start) + 1e-4) / unit_q))
                    metro_key = (cur_m_obj.measure_number, ev.repeat_pass, local_slot)
                    if metro_key != self._last_metro_key:
                        self._last_metro_key = metro_key
                        self._play_metronome_click(accent=(local_slot == 0))
                else:
                    cur_slot = int((self._current_beat + 1e-4) / unit_q)
                    if cur_slot > self._last_metro_beat:
                        self._last_metro_beat = cur_slot
                        self._play_metronome_click(accent=False)

            beats_per_sec = max(0.2, (self._bpm / 60.0) * self._scroll_speed)
            next_k = self._last_played_event_idx + 1
            triggered_any_note = False
            saw_rest_only = False
            while next_k < len(events) and events[next_k].beat_offset <= self._current_beat + 1e-4:
                ev_k = events[next_k]
                self._last_played_event_idx = next_k
                if ev_k.beat_offset < self._current_beat - 0.5:
                    next_k += 1
                    continue
                mids = ev_k.all_midi_notes
                p_key_k = self._part_key_for_event(ev_k)
                part_audible = self._part_enabled.get(p_key_k, True) if p_key_k else True
                if mids and part_audible:
                    art_k = ev_k.articulation or ""
                    if "跳音" in art_k:
                        gate = 0.48
                    elif "延長記號" in art_k:
                        gate = 1.80
                    elif "保持音" in art_k:
                        gate = 0.99
                    elif "換氣" in art_k:
                        gate = 0.82
                    else:
                        gate = 0.94
                    eff_t_scale = max(0.45, min(3.20, float(getattr(ev_k, "tempo_scale", 1.0) or 1.0)))
                    dur_sec = max(0.08, (ev_k.duration_beats / (beats_per_sec * eff_t_scale)) * gate)
                    self._trigger_note_event_audio(ev_k, dur_sec, len(system_staves))
                    triggered_any_note = True
                elif ev_k.is_rest and not self._analysis.is_grand_staff:
                    saw_rest_only = True
                next_k += 1
            if saw_rest_only and not triggered_any_note:
                self._synth.stop_all()

        self._update_viewport_and_floating_measure(
            ev=ev,
            idx=idx,
            staff=staff,
            system_staves=system_staves,
            cur_m_obj=cur_m_obj,
            cursor_x=cursor_x,
            active_pts=active_pts,
            scroll_to_staff=scroll_to_staff,
        )

    def _selected_measures_per_line(self) -> Optional[int]:
        """回傳使用者手動指定之每行小節數 (3~10)，若為自動或原版則回傳 None。"""
        if self._measures_per_line_mode.isdigit():
            return max(3, min(10, int(self._measures_per_line_mode)))
        return None

    def _on_measures_per_line_changed(self, _index: int):
        mode = self.measures_per_line_combo.currentData() or "auto"
        if mode == self._measures_per_line_mode:
            return
        self._measures_per_line_mode = mode
        if self._is_playing:
            self._stop_playing()
        self._reflow_current_score(force=True)

    def _calc_symbolic_page_width(self, use_zoom: Optional[float] = None) -> int:
        """依目前視窗檢視區寬度與目標縮放倍率計算數位樂譜最佳畫布寬度：
        保證 `target_w * zoom == usable_vp_w`，放大時自動減少每行小節數、縮小時自動增加每行小節數，絕不切邊也不留白！
        """
        vp_w = self.scroll_area.viewport().width()
        if vp_w <= 200:
            vp_w = max(800, self.width() - 40)
        usable_vp_w = max(600, vp_w - 40)
        z = max(0.3, min(3.0, float(use_zoom))) if use_zoom is not None else 0.65
        return max(900, min(4800, int(round(usable_vp_w / z))))

    def _calc_pdf_reflow_width(self, orig_pw: int, use_zoom: Optional[float] = None) -> int:
        """依目前視窗寬度與目標縮放倍率計算 PDF 無損重排最佳畫布寬度。"""
        vp_w = self.scroll_area.viewport().width()
        if vp_w <= 200:
            vp_w = max(800, self.width() - 40)
        usable_vp_w = max(600, vp_w - 40)
        if use_zoom is not None:
            z = max(0.3, min(3.0, float(use_zoom)))
            return max(900, min(5200, int(round(usable_vp_w / z))))
        # 初始載入：300 DPI A4 PDF 原寬約 2480px，於寬螢幕自動每行放 6~8 小節
        scale_div = 0.48 if orig_pw >= 2100 else 0.65
        return max(orig_pw, min(4800, int(round(usable_vp_w / scale_div))))

    def _apply_pdf_reflow_inplace(self, use_zoom: Optional[float] = None) -> bool:
        """對已載入之 PDF/影像高解析原圖執行無損小節重排並更新 _raw_pixmaps/_enhanced_pixmaps/_analysis。"""
        if not self._orig_raw_pixmaps or self._orig_analysis is None or not self._orig_analysis.has_staves:
            return False
        mpl = self._selected_measures_per_line()
        orig_pw = self._orig_raw_pixmaps[0].width()
        target_w = self._calc_pdf_reflow_width(orig_pw, use_zoom=use_zoom) if mpl is None else None
        # 初始載入自動模式下，若無手動縮放且目標寬度與原頁接近，沿用原版頁面
        if mpl is None and use_zoom is None and target_w is not None and target_w <= int(orig_pw * 1.15):
            self._raw_pixmaps = list(self._orig_raw_pixmaps)
            self._enhanced_pixmaps = list(self._orig_enhanced_pixmaps)
            self._analysis = self._orig_analysis
            self._page_count = len(self._raw_pixmaps)
            return False

        src_raw = self._orig_raw_pixmaps
        src_enh = self._orig_enhanced_pixmaps if len(self._orig_enhanced_pixmaps) == len(src_raw) else src_raw
        res_enh = PDFScoreReflow.reflow(
            src_enh,
            self._orig_analysis,
            target_page_w=target_w,
            measures_per_line=mpl,
        )
        if res_enh is None:
            return False
        new_enh_pms, new_ana = res_enh
        if src_raw is not src_enh:
            res_raw = PDFScoreReflow.reflow(
                src_raw,
                self._orig_analysis,
                target_page_w=target_w,
                measures_per_line=mpl,
            )
            new_raw_pms = res_raw[0] if res_raw is not None else new_enh_pms
        else:
            new_raw_pms = new_enh_pms

        self._raw_pixmaps = new_raw_pms
        self._enhanced_pixmaps = new_enh_pms
        self._analysis = new_ana
        self._page_count = len(new_enh_pms)
        return True

    def _reflow_current_score(self, force: bool = False, keep_zoom: bool = False):
        """視窗寬度改變、放大／縮小頁面尺寸或切換「每行小節數」時，免重讀檔案即時重新安排每行小節數（同時支援數位樂譜與 PDF）。"""
        if self._is_playing:
            return
        vp_w = self.scroll_area.viewport().width()
        if not force:
            if self._measures_per_line_mode != "auto":
                if vp_w > 200 and abs(vp_w - self._last_reflow_vp_w) >= 80:
                    self._last_reflow_vp_w = vp_w
                    self._fit_to_width()
                return
            if vp_w <= 200 or abs(vp_w - self._last_reflow_vp_w) < 80:
                return
        self._last_reflow_vp_w = vp_w
        saved_beat = self._current_beat
        active_zoom = self._zoom_factor if keep_zoom else None

        if self._sym_score is not None:
            mpl = self._selected_measures_per_line()
            target_w = (
                self._calc_symbolic_page_width(use_zoom=active_zoom)
                if self._measures_per_line_mode != "orig"
                else SymbolicScoreLoader.PAGE_W
            )
            try:
                rgb_pages, analysis = SymbolicScoreLoader.render(
                    self._sym_score,
                    self._sym_source_format,
                    page_width=target_w,
                    measures_per_line=mpl,
                )
            except Exception:
                return
            if not self._enable_repeats and analysis.has_staves:
                self._analyzer.rebuild_timeline(
                    analysis,
                    beats_per_measure=self._beats_per_measure,
                    enable_repeats=False,
                )
            self._raw_pixmaps.clear()
            self._enhanced_pixmaps.clear()
            self._raw_rgb_pages = rgb_pages
            self._page_count = len(rgb_pages)
            self._analysis = analysis
            for rgb in rgb_pages:
                rh, rw, _ = rgb.shape
                qimg = QImage(rgb.data, rw, rh, rw * 3, QImage.Format.Format_RGB888)
                pm = QPixmap.fromImage(qimg.copy())
                self._raw_pixmaps.append(pm)
                self._enhanced_pixmaps.append(pm)
        elif self._orig_raw_pixmaps and self._orig_analysis is not None:
            if self._measures_per_line_mode == "orig":
                self._raw_pixmaps = list(self._orig_raw_pixmaps)
                self._enhanced_pixmaps = list(self._orig_enhanced_pixmaps)
                self._analysis = self._orig_analysis
                self._page_count = len(self._raw_pixmaps)
            else:
                self._apply_pdf_reflow_inplace(use_zoom=active_zoom)
        else:
            return

        if self._analysis is not None:
            self._current_beat = min(saved_beat, max(0.0, self._analysis.total_beats - 1e-4))
        self._hide_floating_measure()
        if keep_zoom:
            self._update_view_scale()
        else:
            self._fit_to_width()
        self.page_label.setText(f"第 {min(self._current_page + 1, self._page_count)} / {self._page_count} 頁")
        if self._use_note_tracking():
            self._sync_playhead_visual(scroll_to_staff=False)

    def eventFilter(self, obj, event):
        if obj is self.scroll_area.viewport() and event.type() == QEvent.Type.Resize:
            if hasattr(self, "floating_measure_overlay") and self.floating_measure_overlay.isVisible():
                self.floating_measure_overlay.reposition_in_viewport()
            has_reflowable = (self._sym_score is not None) or (self._orig_analysis is not None and self._orig_analysis.has_staves)
            if has_reflowable and not self._is_playing:
                vp_w = self.scroll_area.viewport().width()
                if vp_w > 200 and abs(vp_w - self._last_reflow_vp_w) >= 80:
                    self._reflow_timer.start()
        return super().eventFilter(obj, event)

    def _hide_floating_measure(self):
        self._floating_measure_key = None
        if hasattr(self, "floating_measure_overlay"):
            self.floating_measure_overlay.hide()

    def _get_system_staves_for_event(self, ev: NoteEvent) -> List[StaffInfo]:
        if not self._analysis:
            return []
        st = self._analysis.get_staff(ev.page_index, ev.staff_index)
        if st is None:
            return []
        out: List[StaffInfo] = []
        if st.system_staff_indices:
            for si in st.system_staff_indices:
                s_obj = self._analysis.get_staff(ev.page_index, si)
                if s_obj is not None:
                    out.append(s_obj)
        if not out:
            out = [st]
            if st.paired_staff_index is not None:
                ps = self._analysis.get_staff(ev.page_index, st.paired_staff_index)
                if ps is not None:
                    out.append(ps)
        out.sort(key=lambda s: s.staff_index)
        return out

    def _get_system_vertical_bounds_px(
        self,
        page_index: int,
        system_staves: List[StaffInfo],
    ) -> Optional[Tuple[int, int]]:
        if not system_staves or not (0 <= page_index < len(self.score_view.page_labels)):
            return None
        page_w = self.score_view.page_labels[page_index]
        py = page_w.y()
        ph = page_w.height()
        if ph <= 0:
            return None
        y_top_n = min(s.y_top_norm for s in system_staves)
        y_bot_n = max(s.y_bot_norm for s in system_staves)
        # 涵蓋系統內實際最高與最低加線音符（如高把位小提琴 C7/Eb7 與低音加線），確保捲動與浮窗永不裁切高音！
        for s_obj in system_staves:
            for m_obj in s_obj.measures:
                for ev_n in m_obj.notes:
                    if ev_n.is_rest:
                        continue
                    ys_ev = ev_n.note_ys_norm if ev_n.note_ys_norm else ([ev_n.y_norm] if ev_n.y_norm > 0 else [])
                    for yv in ys_ev:
                        if 0.0 < yv < y_top_n:
                            y_top_n = yv
                        if yv > y_bot_n:
                            y_bot_n = yv
        pad_px = max(18, int(0.020 * ph))
        return (max(0, py + int(y_top_n * ph) - pad_px), py + int(y_bot_n * ph) + pad_px)

    def _is_system_visible_in_viewport(
        self,
        sys_top_px: int,
        sys_bot_px: int,
        scroll_y: Optional[int] = None,
    ) -> bool:
        vp_h = self.scroll_area.viewport().height()
        if vp_h <= 20:
            return True
        sy = self.scroll_area.verticalScrollBar().value() if scroll_y is None else scroll_y
        sys_h = sys_bot_px - sys_top_px
        if sys_h >= vp_h - 12:
            # 極度放大導致單一樂譜系統比整個視窗還高時：以系統頂部對齊視窗為基準
            return sys_top_px <= sy + 24 and sys_bot_px >= sy + vp_h - 24
        return (sys_top_px >= sy - 10) and (sys_bot_px <= sy + vp_h + 10)

    def _find_next_measure_event_after(self, ev: NoteEvent, idx: int) -> Optional[NoteEvent]:
        if not self._analysis or not self._analysis.events:
            return None
        events = self._analysis.events
        for j in range(idx + 1, len(events)):
            nxt = events[j]
            if (
                nxt.measure_number != ev.measure_number
                or nxt.repeat_pass != ev.repeat_pass
                or nxt.page_index != ev.page_index
            ):
                return nxt
        return None

    def _show_floating_measure_snapshot(
        self,
        ev: NoteEvent,
        nxt_ev: NoteEvent,
        system_staves: List[StaffInfo],
        cur_m_obj,
        cursor_x: float,
        active_pts: List[Tuple[float, float, bool]],
    ):
        if not (0 <= ev.page_index < len(self.score_view.page_labels)):
            return
        page_w = self.score_view.page_labels[ev.page_index]
        # 優先取原始高解析度底圖進行裁切，即使主畫面縮小至 60% 浮動視窗依然銳利清晰！
        if self._enhance_view and ev.page_index < len(self._enhanced_pixmaps):
            base_pm = self._enhanced_pixmaps[ev.page_index]
        elif ev.page_index < len(self._raw_pixmaps):
            base_pm = self._raw_pixmaps[ev.page_index]
        else:
            base_pm = page_w._pixmap
        if base_pm is None or base_pm.isNull():
            return

        bw, bh = base_pm.width(), base_pm.height()
        if cur_m_obj is not None:
            x0_n = max(0.0, cur_m_obj.x_start_norm - 0.014)
            x1_n = min(1.0, cur_m_obj.x_end_norm + 0.014)
        else:
            x0_n = max(0.0, ev.x_norm - 0.12)
            x1_n = min(1.0, ev.x_norm + 0.12)
        sp_max_n = max((s.spacing_norm for s in system_staves), default=0.008)
        y_pad_n = max(0.022, sp_max_n * 3.0)
        y0_n = max(0.0, min(s.y_top_norm for s in system_staves) - y_pad_n)
        y1_n = min(1.0, max(s.y_bot_norm for s in system_staves) + y_pad_n)

        cx = int(round(x0_n * bw))
        cy = int(round(y0_n * bh))
        cw = max(16, int(round((x1_n - x0_n) * bw)))
        ch = max(16, int(round((y1_n - y0_n) * bh)))
        if cx + cw > bw:
            cw = max(16, bw - cx)
        if cy + ch > bh:
            ch = max(16, bh - cy)

        crop_pm = base_pm.copy(cx, cy, cw, ch)
        # 計算翻頁前「原先最後一小節」在目前檢視區 (viewport) 上的精準像素矩形，讓浮窗原地定錨不跳位！
        vbar_val = self.scroll_area.verticalScrollBar().value()
        hbar_val = self.scroll_area.horizontalScrollBar().value()
        norm_x0 = cx / max(1, bw)
        norm_x1 = (cx + cw) / max(1, bw)
        norm_y0 = cy / max(1, bh)
        norm_y1 = (cy + ch) / max(1, bh)
        disp_x = page_w.x() + norm_x0 * page_w.width() - hbar_val
        disp_y = page_w.y() + norm_y0 * page_w.height() - vbar_val
        disp_w = (norm_x1 - norm_x0) * page_w.width()
        disp_h = (norm_y1 - norm_y0) * page_w.height()
        anchor_rect = QRectF(disp_x, disp_y, disp_w, disp_h)

        hdr = f"📌 最後一小節 M{ev.measure_number}（已預翻 → M{nxt_ev.measure_number}）"
        self.floating_measure_overlay.set_measure_snapshot(
            crop_pixmap=crop_pm,
            crop_x0_norm=norm_x0,
            crop_x1_norm=norm_x1,
            crop_y0_norm=norm_y0,
            crop_y1_norm=norm_y1,
            header_text=hdr,
            cursor_x_norm=cursor_x,
            active_note_pts=active_pts,
            is_rest=ev.is_rest,
            anchor_rect=anchor_rect,
        )

    def _update_viewport_and_floating_measure(
        self,
        ev: NoteEvent,
        idx: int,
        staff: StaffInfo,
        system_staves: List[StaffInfo],
        cur_m_obj,
        cursor_x: float,
        active_pts: List[Tuple[float, float, bool]],
        scroll_to_staff: bool = True,
    ):
        """動態依目前視窗高度與縮放倍率判斷顯示畫面邊界：
        1. 同顯示畫面內保持樂譜穩定不跳動；
        2. 演奏進入本畫面「最後一小節」且下一小節位於畫面外時，立即將最後一小節浮動顯示於右下角（同步紅線游標）並預先翻至下一顯示畫面；
        3. 進入下一小節時自動收起浮動視窗，無縫銜接新畫面左上角，全程免背譜。
        """
        cur_measure_key = (ev.page_index, ev.measure_number, ev.repeat_pass)

        if not scroll_to_staff:
            if self._floating_measure_key == cur_measure_key:
                self.floating_measure_overlay.update_playhead(cursor_x, active_pts, ev.is_rest)
            return

        if not self._is_playing:
            self._hide_floating_measure()
            cur_bounds = self._get_system_vertical_bounds_px(ev.page_index, system_staves)
            if cur_bounds is not None and not self._is_system_visible_in_viewport(cur_bounds[0], cur_bounds[1]):
                self._scroll_to_staff(ev.page_index, staff)
            return

        # 仍在已浮動的最後一小節內：持續更新浮動視窗內的即時紅線與音符紅圈，主畫面保持在已預翻的下一畫面！
        if self._floating_measure_key == cur_measure_key:
            self.floating_measure_overlay.update_playhead(cursor_x, active_pts, ev.is_rest)
            return

        # 離開上一個浮動的最後一小節（已進入下一顯示畫面的首小節）：自動關閉浮動視窗
        if self._floating_measure_key is not None:
            self._hide_floating_measure()

        # 確保目前系統位於可視範圍內（若使用者剛起播或手動捲遠了，先將目前系統捲至視窗上方）
        cur_bounds = self._get_system_vertical_bounds_px(ev.page_index, system_staves)
        if cur_bounds is None:
            return
        vbar = self.scroll_area.verticalScrollBar()
        if not self._is_system_visible_in_viewport(cur_bounds[0], cur_bounds[1]):
            target_cur = max(0, min(vbar.maximum(), cur_bounds[0] - 16))
            vbar.setValue(target_cur)

        # 判斷本小節是否為「目前顯示畫面的最後一小節」（即播放順序的下一小節已超出目前視窗可視範圍）
        nxt_ev = self._find_next_measure_event_after(ev, idx)
        if nxt_ev is None:
            return
        nxt_staves = self._get_system_staves_for_event(nxt_ev)
        nxt_bounds = self._get_system_vertical_bounds_px(nxt_ev.page_index, nxt_staves)
        if nxt_bounds is None:
            return

        if not self._is_system_visible_in_viewport(nxt_bounds[0], nxt_bounds[1]):
            est_max = max(vbar.maximum(), self.score_view.sizeHint().height() - self.scroll_area.viewport().height())
            target_next = max(0, min(est_max, nxt_bounds[0] - 16))
            if abs(target_next - vbar.value()) >= 12:
                self._show_floating_measure_snapshot(
                    ev=ev,
                    nxt_ev=nxt_ev,
                    system_staves=system_staves,
                    cur_m_obj=cur_m_obj,
                    cursor_x=cursor_x,
                    active_pts=active_pts,
                )
                self._floating_measure_key = cur_measure_key
                vbar.setValue(target_next)

    def _scroll_to_staff(self, page_index: int, staff: StaffInfo):
        if not (0 <= page_index < len(self.score_view.page_labels)):
            return
        page_w = self.score_view.page_labels[page_index]
        staff_top_y = page_w.y() + int(staff.y_top_norm * page_w.height())
        target_scroll = max(0, staff_top_y - 24)
        self.scroll_area.verticalScrollBar().setValue(target_scroll)

    def _on_score_clicked(self, page_index: int, x_norm: float, y_norm: float):
        """點擊樂譜任意音符：直接跳轉至該音符、更新校準面板並試聽音高"""
        if not self._use_note_tracking() or not self._analysis:
            return
        if not (0 <= page_index < len(self._analysis.pages)):
            return

        page_res = self._analysis.pages[page_index]
        if not page_res.staves:
            return

        best_staff = min(
            page_res.staves,
            key=lambda s: abs((sum(s.y_range_at(x_norm)) / 2.0) - y_norm),
        )
        staff_events = [
            ev for ev in page_res.events
            if ev.staff_index == best_staff.staff_index
        ]
        if not staff_events:
            return

        nearest_ev = min(staff_events, key=lambda ev: abs(ev.x_norm - x_norm))
        self._hide_floating_measure()
        self._last_metro_key = None
        self._current_beat = nearest_ev.beat_offset + min(1e-4, nearest_ev.duration_beats * 0.05)
        self._last_scrolled_staff = (
            page_index,
            best_staff.system_index if best_staff.system_index >= 0 else best_staff.staff_index,
        )
        # 播放中點選跳轉：先淡出舊音、精準重置已觸發索引至目標拍點前，徹底根除一次爆播前面全部音符的破音問題！
        if self._is_playing:
            self._synth.stop_all()
            self._set_played_index_before(self._current_beat)
            self._last_tick_time = time.perf_counter()
        else:
            self._last_played_event_idx = -1
        self._sync_playhead_visual(scroll_to_staff=False)
        if not self._is_playing and not nearest_ev.is_rest and nearest_ev.all_midi_notes:
            sys_len = len(best_staff.system_staff_indices) if best_staff.system_staff_indices else (
                2 if best_staff.paired_staff_index is not None else 1
            )
            click_dur = max(0.32, min(0.75, nearest_ev.duration_beats * 0.45))
            self._trigger_note_event_audio(nearest_ev, click_dur, sys_len)
        self.status_text.setText(
            f"已點選：第 {nearest_ev.measure_number} 小節第 {nearest_ev.note_index_in_measure} 個 → "
            f"{nearest_ev.note_name} ({nearest_ev.note_type})"
        )

    def _on_scroll_changed(self, value):
        if not self.score_view.page_labels or self._page_count == 0:
            return

        viewport_mid = value + (self.scroll_area.viewport().height() // 2)
        cur_idx = 0
        for i, lbl in enumerate(self.score_view.page_labels):
            lbl_top = lbl.y()
            lbl_bottom = lbl_top + lbl.height()
            if lbl_top <= viewport_mid <= lbl_bottom:
                cur_idx = i
                break
            elif lbl_top > viewport_mid:
                cur_idx = max(0, i - 1)
                break
        else:
            cur_idx = self._page_count - 1

        self._current_page = cur_idx
        self.page_label.setText(f"第 {cur_idx + 1} / {self._page_count} 頁")

    def _on_prev_page(self):
        if not self.score_view.page_labels:
            return
        self._scroll_to_page(max(0, self._current_page - 1))

    def _on_next_page(self):
        if not self.score_view.page_labels:
            return
        self._scroll_to_page(min(self._page_count - 1, self._current_page + 1))

    def _scroll_to_page(self, page_index: int):
        if 0 <= page_index < len(self.score_view.page_labels):
            target_y = self.score_view.page_labels[page_index].y()
            self.scroll_area.verticalScrollBar().setValue(target_y)
            self._current_page = page_index
            self.page_label.setText(f"第 {page_index + 1} / {self._page_count} 頁")

    def _scroll_to_top(self):
        self.scroll_area.verticalScrollBar().setValue(0)
        self._current_page = 0
        if self._page_count > 0:
            self.page_label.setText(f"第 1 / {self._page_count} 頁")

    # --- 拖放事件支援 ---
    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent):
        urls = event.mimeData().urls()
        if urls:
            file_path = urls[0].toLocalFile()
            if file_path:
                self.load_file(file_path)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    # --- 鍵盤快捷鍵 ---
    def keyPressEvent(self, event: QKeyEvent):
        key = event.key()
        if key == Qt.Key.Key_Space:
            self._on_play_toggle()
            event.accept()
        elif key == Qt.Key.Key_BracketLeft:
            self._on_prev_note()
            event.accept()
        elif key == Qt.Key.Key_BracketRight:
            self._on_next_note()
            event.accept()
        elif key == Qt.Key.Key_Home:
            self._on_restart()
            event.accept()
        elif key == Qt.Key.Key_F11:
            win = self.window()
            if win:
                if win.isFullScreen():
                    win.showNormal()
                else:
                    win.showFullScreen()
            event.accept()
        elif key == Qt.Key.Key_Escape:
            win = self.window()
            if win and win.isFullScreen():
                win.showNormal()
                event.accept()
            else:
                super().keyPressEvent(event)
        else:
            super().keyPressEvent(event)

    def get_printable_pixmaps(self) -> List[QPixmap]:
        """取得目前開啟樂譜之高解析度可列印頁面清單（適用數位譜、重排／原版 PDF 與圖片譜）。"""
        if self._enhance_view and self._enhanced_pixmaps and len(self._enhanced_pixmaps) == len(self._raw_pixmaps):
            return list(self._enhanced_pixmaps)
        if self._raw_pixmaps:
            return list(self._raw_pixmaps)
        return [pw._pixmap for pw in self.score_view.page_labels if pw._pixmap and not pw._pixmap.isNull()]

    def render_pages_to_printer(self, printer, pixmaps: Optional[List[QPixmap]] = None) -> int:
        """將樂譜頁面等比例平滑繪製至 QPrinter（支援指定頁碼範圍與高解析度列印）。"""
        from PyQt6.QtPrintSupport import QPrinter

        pages = pixmaps if pixmaps is not None else self.get_printable_pixmaps()
        if not pages:
            return 0

        start_idx = 0
        end_idx = len(pages) - 1
        if printer.printRange() == QPrinter.PrintRange.PageRange:
            fp = max(1, int(printer.fromPage()))
            tp = int(printer.toPage())
            if tp <= 0:
                tp = len(pages)
            start_idx = min(len(pages) - 1, fp - 1)
            end_idx = min(len(pages) - 1, max(start_idx, tp - 1))

        selected = pages[start_idx : end_idx + 1]
        if not selected:
            return 0

        painter = QPainter()
        if not painter.begin(printer):
            return 0
        try:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            page_rect = printer.pageRect(QPrinter.Unit.DevicePixel)
            pw_t = max(1, int(round(page_rect.width())))
            ph_t = max(1, int(round(page_rect.height())))
            printed = 0
            for idx, pm in enumerate(selected):
                if pm.isNull():
                    continue
                if printed > 0:
                    printer.newPage()
                scaled = pm.scaled(
                    pw_t,
                    ph_t,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                dx = int(round((pw_t - scaled.width()) * 0.5))
                dy = int(round((ph_t - scaled.height()) * 0.5))
                painter.drawPixmap(dx, dy, scaled)
                printed += 1
            return printed
        finally:
            painter.end()

    def print_score(self) -> bool:
        """開啟系統列印對話框，將目前開啟的樂譜列印（或另存為 PDF）。"""
        from PyQt6.QtPrintSupport import QPrinter, QPrintDialog
        from PyQt6.QtWidgets import QDialog

        pages = self.get_printable_pixmaps()
        if not pages:
            QMessageBox.information(self, "列印樂譜", "目前尚未載入樂譜，請先開啟樂譜再進行列印。")
            return False

        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        loaded_path = getattr(self, "_loaded_file_path", "") or ""
        doc_name = os.path.splitext(os.path.basename(loaded_path))[0] if loaded_path else "MusicMate_Score"
        printer.setDocName(doc_name)

        dialog = QPrintDialog(printer, self)
        dialog.setWindowTitle("列印樂譜")
        dialog.setMinMax(1, len(pages))
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return False

        n_printed = self.render_pages_to_printer(printer, pages)
        if n_printed > 0:
            self.status_label.setText(f"已送出列印：{doc_name}（共 {n_printed} 頁）")
            return True
        QMessageBox.warning(self, "列印失敗", "無法啟動印表機進行列印，請檢查印表機狀態或改為列印至 PDF。")
        return False

    def cleanup(self):
        """關閉視窗前安全停止播放並釋放 PDF 檔案資源"""
        self._stop_playing()
        if self._doc is not None:
            try:
                self._doc.close()
            except Exception:
                pass
            self._doc = None

    def closeEvent(self, event):
        self.cleanup()
        super().closeEvent(event)
