"""PDF / 影像樂譜高解析原圖無損寬螢幕重排引擎 (PDFScoreReflow)

利用已辨識之每行五線譜譜頭（譜號、調號、大括弧）與各小節精準座標，
將 PDF 高解析原圖的每個小節無損裁切並依螢幕寬度（或使用者指定的每行 3~10 小節）重新橫向拼接：
- 完整保留原 PDF 印刷字體、符槓、圓滑線、表情記號與指法，零重繪失真
- 同一行內以五線譜頂線像素精準對齊，跨頁／跨行拼接毫無高低落差
- 所有 StaffInfo / MeasureInfo / NoteEvent 座標皆以精準仿射換算，紅線游標、發聲、點擊跳轉與浮動預覽 100% 同步
"""

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple
import numpy as np
from PyQt6.QtCore import Qt, QRectF
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPixmap

from src.core.score_analyzer import (
    MeasureInfo,
    NoteEvent,
    PageAnalysis,
    PlaybackMeasure,
    ScoreAnalysis,
    ScoreAnalyzer,
    StaffInfo,
)


@dataclass
class _MeasureSlice:
    page_index: int
    orig_pw: int
    orig_ph: int
    sys_staves: List[StaffInfo]
    per_staff_measures: List[MeasureInfo]
    slice_y0: int
    slice_y1: int
    y_top_raw: float
    y_bot_raw: float
    sp_px: float
    hdr_x0_px: int
    hdr_x1_px: int
    m_x0_px: int
    m_x1_px: int
    m_w_px: int
    measure_number: int


class PDFScoreReflow:
    """將已分析之 PDF/影像高解析頁面依目標寬度或固定每行小節數進行無損小節重排。"""

    @staticmethod
    def _group_page_systems(page_res: PageAnalysis) -> List[List[StaffInfo]]:
        if not page_res.staves:
            return []
        by_key: Dict[int, List[StaffInfo]] = {}
        for st in page_res.staves:
            k = st.system_index if st.system_index >= 0 else st.staff_index
            by_key.setdefault(k, []).append(st)
        systems: List[List[StaffInfo]] = []
        for grp in by_key.values():
            grp.sort(key=lambda s: s.staff_index)
            systems.append(grp)
        systems.sort(key=lambda g: min(s.y_top_norm for s in g))
        return systems

    @classmethod
    def reflow(
        cls,
        orig_pixmaps: List[QPixmap],
        orig_analysis: ScoreAnalysis,
        target_page_w: Optional[int] = None,
        measures_per_line: Optional[int] = None,
    ) -> Optional[Tuple[List[QPixmap], ScoreAnalysis]]:
        """執行無損小節裁切重排，回傳 (重排後 QPixmap 清單, 對應座標之新 ScoreAnalysis)。
        若原譜無有效五線譜或無小節資訊則回傳 None。
        """
        if not orig_pixmaps or orig_analysis is None or not orig_analysis.has_staves:
            return None

        # 1. 收集全曲所有實體小節切片（按頁、按系統、由左而右）
        slices: List[_MeasureSlice] = []
        first_page_title_y1: int = 0
        first_page_pw: int = orig_pixmaps[0].width()
        first_page_ph: int = orig_pixmaps[0].height()

        for p_idx, page_res in enumerate(orig_analysis.pages):
            if p_idx >= len(orig_pixmaps):
                continue
            pm = orig_pixmaps[p_idx]
            pw, ph = pm.width(), pm.height()
            if pw <= 20 or ph <= 20:
                continue
            systems = cls._group_page_systems(page_res)
            if not systems:
                continue

            sys_raw_tops = [min(s.y_top_norm for s in g) * ph for g in systems]
            sys_raw_bots = [max(s.y_bot_norm for s in g) * ph for g in systems]

            for s_pos, grp in enumerate(systems):
                lead_st = grp[0]
                if not lead_st.measures:
                    continue
                y_top_raw = sys_raw_tops[s_pos]
                y_bot_raw = sys_raw_bots[s_pos]
                sp_px = max((s.spacing_norm for s in grp), default=0.008) * ph
                max_pad_top = max(18.0, sp_px * 5.2)
                max_pad_bot = max(26.0, sp_px * 7.4)

                if s_pos == 0:
                    # 首系統上方多留空間完整包住速度標題（如 Allegro.），避免被標題區切半
                    pad_top = min(max(24.0, sp_px * 5.2), y_top_raw)
                else:
                    gap_above = max(0.0, y_top_raw - sys_raw_bots[s_pos - 1])
                    pad_top = min(max_pad_top, gap_above * 0.49)

                if s_pos == len(systems) - 1:
                    pad_bot = min(max_pad_bot, ph - y_bot_raw)
                else:
                    gap_below = max(0.0, sys_raw_tops[s_pos + 1] - y_bot_raw)
                    pad_bot = min(max_pad_bot, gap_below * 0.49)

                slice_y0 = max(0, int(round(y_top_raw - pad_top)))
                slice_y1 = min(ph, int(round(y_bot_raw + pad_bot)))
                if p_idx == 0 and s_pos == 0:
                    # 標題區底緣往上退縮，確保絕不重複包含第一行速度文字
                    first_page_title_y1 = max(0, slice_y0 - int(round(sp_px * 0.6)))

                # 系統左側譜頭（含完整樂器名稱如 Violin / Piano、花括弧、譜號、調號；首系統亦含拍號）
                left_x_px = int(round(min(s.x_left_norm for s in grp) * pw))
                hdr_x0 = max(0, left_x_px - int(round(sp_px * 14.0)))
                first_m_x0 = int(round(lead_st.measures[0].x_start_norm * pw))
                hdr_x1 = max(hdr_x0 + 24, min(pw, first_m_x0 + 1))

                n_m = len(lead_st.measures)
                for m_k in range(n_m):
                    lm = lead_st.measures[m_k]
                    m_x0 = max(0, int(round(lm.x_start_norm * pw)))
                    m_x1 = min(pw, int(round(lm.x_end_norm * pw)) + 2)
                    if m_x1 - m_x0 < 12:
                        continue
                    per_st_ms: List[MeasureInfo] = []
                    for st_i in grp:
                        if m_k < len(st_i.measures):
                            per_st_ms.append(st_i.measures[m_k])
                        else:
                            # 少數聲部缺小節時以主聲部邊界補齊
                            per_st_ms.append(
                                MeasureInfo(
                                    page_index=p_idx,
                                    staff_index=st_i.staff_index,
                                    measure_number=lm.measure_number,
                                    x_start_norm=lm.x_start_norm,
                                    x_end_norm=lm.x_end_norm,
                                    y_top_norm=st_i.y_top_norm,
                                    y_bot_norm=st_i.y_bot_norm,
                                    beat_start=lm.beat_start,
                                    beat_end=lm.beat_end,
                                    repeat_start=lm.repeat_start,
                                    repeat_end=lm.repeat_end,
                                    volta_ending=lm.volta_ending,
                                    time_sig=lm.time_sig,
                                    nav_marker=lm.nav_marker,
                                    nav_jump=lm.nav_jump,
                                    nav_label=lm.nav_label,
                                )
                            )
                    slices.append(
                        _MeasureSlice(
                            page_index=p_idx,
                            orig_pw=pw,
                            orig_ph=ph,
                            sys_staves=grp,
                            per_staff_measures=per_st_ms,
                            slice_y0=slice_y0,
                            slice_y1=slice_y1,
                            y_top_raw=y_top_raw,
                            y_bot_raw=y_bot_raw,
                            sp_px=sp_px,
                            hdr_x0_px=hdr_x0,
                            hdr_x1_px=hdr_x1,
                            m_x0_px=m_x0,
                            m_x1_px=m_x1,
                            m_w_px=m_x1 - m_x0,
                            measure_number=lm.measure_number,
                        )
                    )

        if not slices:
            return None

        # 2. 決定新畫布寬度與每行分組（支援「自動依螢幕寬度」與「手動固定 3~10 小節」）
        med_mw = float(np.median([sl.m_w_px for sl in slices]))
        med_hw = float(np.median([sl.hdr_x1_px - sl.hdr_x0_px for sl in slices]))
        margin_l = 42
        margin_r = 42

        new_systems: List[List[_MeasureSlice]] = []
        if measures_per_line is not None and measures_per_line >= 1:
            n_fixed = max(1, min(12, int(measures_per_line)))
            reflow_W = max(1400, min(5200, int(round(margin_l + med_hw + n_fixed * med_mw + margin_r))))
            cur_grp: List[_MeasureSlice] = []
            for sl in slices:
                if cur_grp and (len(cur_grp) >= n_fixed or len(sl.sys_staves) != len(cur_grp[0].sys_staves)):
                    new_systems.append(cur_grp)
                    cur_grp = [sl]
                else:
                    cur_grp.append(sl)
            if cur_grp:
                new_systems.append(cur_grp)
        else:
            reflow_W = max(900, min(5200, int(target_page_w or first_page_pw)))
            cur_grp = []
            cur_w = 0.0
            for sl in slices:
                hdr_w = float((cur_grp[0] if cur_grp else sl).hdr_x1_px - (cur_grp[0] if cur_grp else sl).hdr_x0_px)
                usable_w = max(320.0, (reflow_W - margin_l - margin_r) - hdr_w)
                if cur_grp and (
                    len(sl.sys_staves) != len(cur_grp[0].sys_staves)
                    or len(cur_grp) >= 12
                    or (cur_w + sl.m_w_px > usable_w * 1.04 and len(cur_grp) >= 1)
                ):
                    new_systems.append(cur_grp)
                    cur_grp = [sl]
                    cur_w = float(sl.m_w_px)
                else:
                    cur_grp.append(sl)
                    cur_w += float(sl.m_w_px)
            if cur_grp:
                new_systems.append(cur_grp)

        # 3. 將新系統分頁並以五線譜頂線精準對齊繪製高解析 QPixmap
        reflow_H = max(first_page_ph, 2100)
        title_h = min(int(reflow_H * 0.22), first_page_title_y1) if first_page_title_y1 > 40 else 0
        sys_gap_px = max(24, int(round(slices[0].sp_px * 2.0)))

        pages_sys: List[List[List[_MeasureSlice]]] = []
        cur_p_sys: List[List[_MeasureSlice]] = []
        y_cursor = (title_h + 24) if title_h > 0 else 48
        for n_sys in new_systems:
            ref_top_off = max(int(round(sl.y_top_raw - sl.slice_y0)) for sl in n_sys)
            ref_bot_off = max(int(round(sl.slice_y1 - sl.y_top_raw)) for sl in n_sys)
            sys_total_h = ref_top_off + ref_bot_off
            if cur_p_sys and (y_cursor + sys_total_h > reflow_H - 48):
                pages_sys.append(cur_p_sys)
                cur_p_sys = [n_sys]
                y_cursor = 48 + sys_total_h + sys_gap_px
            else:
                cur_p_sys.append(n_sys)
                y_cursor += sys_total_h + sys_gap_px
        if cur_p_sys:
            pages_sys.append(cur_p_sys)

        new_pixmaps: List[QPixmap] = []
        new_analysis = ScoreAnalysis(
            beats_per_measure=orig_analysis.beats_per_measure,
            enable_repeats=orig_analysis.enable_repeats,
            expression_directives=list(orig_analysis.expression_directives),
            detected_time_sig=orig_analysis.detected_time_sig,
            detected_bpm=orig_analysis.detected_bpm,
            detected_key_fifths=orig_analysis.detected_key_fifths,
            detected_instrument_label=orig_analysis.detected_instrument_label,
            detected_instrument_timbre=orig_analysis.detected_instrument_timbre,
            is_grand_staff=orig_analysis.is_grand_staff,
            source_format=orig_analysis.source_format,
        )

        global_sys_idx = 0
        ev_counter = 0

        for np_idx, p_sys_list in enumerate(pages_sys):
            canvas = QImage(reflow_W, reflow_H, QImage.Format.Format_RGB888)
            canvas.fill(QColor(255, 255, 255))
            painter = QPainter(canvas)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

            # 第 1 頁置中貼上原譜曲名／作曲家標題區
            if np_idx == 0 and title_h > 0:
                t_pm = orig_pixmaps[0]
                t_w = min(reflow_W - 40, first_page_pw)
                tx = max(0, (reflow_W - t_w) // 2)
                painter.drawPixmap(
                    QRectF(tx, 0, t_w, title_h),
                    t_pm,
                    QRectF(0, 0, first_page_pw, title_h),
                )
                y_cur = title_h + 24
            else:
                y_cur = 48

            new_page_res = PageAnalysis(
                page_index=np_idx,
                width=reflow_W,
                height=reflow_H,
                skew_angle=0.0,
                detected_time_sig=orig_analysis.detected_time_sig,
                detected_bpm=orig_analysis.detected_bpm,
                detected_key_fifths=orig_analysis.detected_key_fifths,
                is_grand_staff=orig_analysis.is_grand_staff,
            )

            for s_in_p, n_sys in enumerate(p_sys_list):
                is_last_sys_overall = (np_idx == len(pages_sys) - 1 and s_in_p == len(p_sys_list) - 1)
                ref_top_off = max(int(round(sl.y_top_raw - sl.slice_y0)) for sl in n_sys)
                ref_bot_off = max(int(round(sl.slice_y1 - sl.y_top_raw)) for sl in n_sys)
                dest_staff0_top_y = float(y_cur + ref_top_off)

                # 繪製本系統左側譜頭（取本行首小節所屬系統的譜頭）
                sl0 = n_sys[0]
                hdr_w = float(sl0.hdr_x1_px - sl0.hdr_x0_px)
                hdr_dest_y = dest_staff0_top_y - (sl0.y_top_raw - sl0.slice_y0)
                hdr_h = float(sl0.slice_y1 - sl0.slice_y0)
                painter.drawPixmap(
                    QRectF(margin_l, hdr_dest_y, hdr_w, hdr_h),
                    orig_pixmaps[sl0.page_index],
                    QRectF(sl0.hdr_x0_px, sl0.slice_y0, hdr_w, hdr_h),
                )

                # 動態重排後本行首小節往往不再是原譜系統的首小節，原譜頭左上角印刷的舊小節號會與實際小節號不符；
                # 在非全曲第一行時，先將譜頭五線譜左上方的舊小節號白底覆蓋，再重繪正確的 sl0.measure_number！
                if global_sys_idx > 0 and sl0.measure_number > 1:
                    sp_h = max(6.0, float(sl0.sp_px))
                    orig_left_x = float(min(s.x_left_norm for s in sl0.sys_staves)) * float(sl0.orig_pw)
                    staff_left_dst_x = float(margin_l) + (orig_left_x - float(sl0.hdr_x0_px))
                    mask_x0 = max(float(margin_l), staff_left_dst_x - sp_h * 1.8)
                    mask_x1 = min(float(margin_l) + hdr_w, staff_left_dst_x + sp_h * 4.2)
                    mask_y0 = max(hdr_dest_y, dest_staff0_top_y - sp_h * 3.1)
                    mask_y1 = dest_staff0_top_y - sp_h * 0.45
                    if mask_x1 > mask_x0 + 4.0 and mask_y1 > mask_y0 + 4.0:
                        painter.fillRect(
                            QRectF(mask_x0, mask_y0, mask_x1 - mask_x0, mask_y1 - mask_y0),
                            QColor(255, 255, 255),
                        )
                        m_font = QFont("Serif")
                        m_font.setPixelSize(max(10, int(round(sp_h * 1.35))))
                        painter.setFont(m_font)
                        painter.setPen(QColor(30, 30, 30))
                        painter.drawText(
                            QRectF(staff_left_dst_x - sp_h * 0.4, mask_y0, sp_h * 4.5, mask_y1 - mask_y0),
                            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom,
                            str(sl0.measure_number),
                        )

                # 計算水平縮放係數（避免擠壓或過度拉寬，並讓非末行自然左右對齊）
                avail_mw = max(200.0, (reflow_W - margin_r) - (margin_l + hdr_w))
                sum_mw = max(1.0, sum(float(sl.m_w_px) for sl in n_sys))
                if sum_mw > avail_mw:
                    x_scale = avail_mw / sum_mw
                elif not is_last_sys_overall:
                    x_scale = min(1.25, avail_mw / sum_mw)
                else:
                    x_scale = min(1.08, avail_mw / sum_mw)

                n_st = len(sl0.sys_staves)
                base_st_idx = len(new_page_res.staves)
                sys_st_indices = [base_st_idx + i for i in range(n_st)]

                # 建立本行各聲部之新 StaffInfo（垂直位置以首小節對齊為準）
                new_staves: List[StaffInfo] = []
                for pos_i in range(n_st):
                    old_st = sl0.sys_staves[pos_i]
                    dy_st = dest_staff0_top_y - sl0.y_top_raw
                    ny_top = (old_st.y_top_norm * sl0.orig_ph + dy_st) / reflow_H
                    ny_bot = (old_st.y_bot_norm * sl0.orig_ph + dy_st) / reflow_H
                    pair_i = (base_st_idx + 1 if pos_i == 0 else base_st_idx) if n_st == 2 else None
                    new_staves.append(
                        StaffInfo(
                            page_index=np_idx,
                            staff_index=base_st_idx + pos_i,
                            y_top_norm=max(0.0, min(1.0, ny_top)),
                            y_bot_norm=max(0.0, min(1.0, ny_bot)),
                            x_left_norm=margin_l / reflow_W,
                            x_right_norm=min(1.0, (margin_l + hdr_w + sum_mw * x_scale) / reflow_W),
                            spacing_norm=(old_st.spacing_norm * sl0.orig_ph) / reflow_H,
                            clef=old_st.clef,
                            key_fifths=old_st.key_fifths,
                            system_index=global_sys_idx,
                            paired_staff_index=pair_i,
                            system_staff_indices=list(sys_st_indices),
                            part_name=old_st.part_name,
                            instrument_timbre=old_st.instrument_timbre,
                        )
                    )

                cur_x = float(margin_l) + hdr_w
                ref_span_y = max(1.0, sl0.y_bot_raw - sl0.y_top_raw)
                for sl in n_sys:
                    draw_mw = float(sl.m_w_px) * x_scale
                    # 若跨系統拼接之雙手／多聲部行距略有差異，輕微垂直縮放使上下所有五線譜線 100% 像素對齊！
                    sl_span_y = max(1.0, sl.y_bot_raw - sl.y_top_raw)
                    y_scale = (ref_span_y / sl_span_y) if (n_st >= 2 and 0.78 <= (ref_span_y / sl_span_y) <= 1.28) else 1.0
                    sl_h_src = float(sl.slice_y1 - sl.slice_y0)
                    sl_h_dst = sl_h_src * y_scale
                    sl_dest_y = dest_staff0_top_y - (sl.y_top_raw - sl.slice_y0) * y_scale
                    painter.drawPixmap(
                        QRectF(cur_x, sl_dest_y, draw_mw, sl_h_dst),
                        orig_pixmaps[sl.page_index],
                        QRectF(sl.m_x0_px, sl.slice_y0, sl.m_w_px, sl_h_src),
                    )

                    m_x0_n = cur_x / reflow_W
                    m_x1_n = (cur_x + draw_mw) / reflow_W
                    combined_m: List[NoteEvent] = []

                    for pos_i in range(n_st):
                        old_m = sl.per_staff_measures[pos_i]
                        new_st = new_staves[pos_i]
                        new_st.barlines_norm.append(m_x1_n)
                        new_m = MeasureInfo(
                            page_index=np_idx,
                            staff_index=new_st.staff_index,
                            measure_number=old_m.measure_number,
                            x_start_norm=m_x0_n,
                            x_end_norm=m_x1_n,
                            y_top_norm=new_st.y_top_norm,
                            y_bot_norm=new_st.y_bot_norm,
                            beat_start=old_m.beat_start,
                            beat_end=old_m.beat_end,
                            repeat_start=old_m.repeat_start,
                            repeat_end=old_m.repeat_end,
                            volta_ending=old_m.volta_ending,
                            time_sig=old_m.time_sig,
                            nav_marker=old_m.nav_marker,
                            nav_jump=old_m.nav_jump,
                            nav_label=old_m.nav_label,
                        )
                        for old_ev in old_m.notes:
                            old_x_px = old_ev.x_norm * sl.orig_pw
                            frac_x = (old_x_px - sl.m_x0_px) / max(1.0, float(sl.m_w_px))
                            frac_x = max(0.0, min(1.0, frac_x))
                            new_x_n = (cur_x + frac_x * draw_mw) / reflow_W
                            new_y_px = dest_staff0_top_y + (old_ev.y_norm * sl.orig_ph - sl.y_top_raw) * y_scale
                            new_y_n = max(0.0, min(1.0, new_y_px / reflow_H))
                            new_ys = [
                                max(0.0, min(1.0, (dest_staff0_top_y + (yn * sl.orig_ph - sl.y_top_raw) * y_scale) / reflow_H))
                                for yn in old_ev.note_ys_norm
                            ]
                            nev = NoteEvent(
                                event_index=0,
                                page_index=np_idx,
                                staff_index=new_st.staff_index,
                                measure_number=old_ev.measure_number,
                                note_index_in_measure=old_ev.note_index_in_measure,
                                notes_in_measure=old_ev.notes_in_measure,
                                x_norm=new_x_n,
                                y_norm=new_y_n,
                                beat_offset=old_ev.beat_offset,
                                duration_beats=old_ev.duration_beats,
                                is_rest=old_ev.is_rest,
                                rest_measures=old_ev.rest_measures,
                                is_grace=old_ev.is_grace,
                                is_hollow=old_ev.is_hollow,
                                is_dotted=old_ev.is_dotted,
                                beam_count=old_ev.beam_count,
                                midi_note=old_ev.midi_note,
                                note_name=old_ev.note_name,
                                note_type=old_ev.note_type,
                                articulation=old_ev.articulation,
                                repeat_start=old_ev.repeat_start,
                                repeat_end=old_ev.repeat_end,
                                repeat_pass=1,
                                repeat_jump_to=old_ev.repeat_jump_to,
                                midi_notes=list(old_ev.midi_notes),
                                note_ys_norm=new_ys,
                                clef=old_ev.clef,
                                hand=old_ev.hand,
                                system_index=global_sys_idx,
                                part_name=old_ev.part_name,
                                instrument_timbre=old_ev.instrument_timbre,
                                velocity_scale=old_ev.velocity_scale,
                                dynamic_mark=old_ev.dynamic_mark,
                                tempo_scale=old_ev.tempo_scale,
                                tempo_mark=old_ev.tempo_mark,
                                tremolo_alt_notes=list(old_ev.tremolo_alt_notes),
                                gliss_target_midi=old_ev.gliss_target_midi,
                            )
                            new_m.notes.append(nev)
                            combined_m.append(nev)
                        new_st.measures.append(new_m)

                    combined_m.sort(key=lambda e: (round(e.beat_offset, 4), e.staff_index, e.is_rest))
                    for nev in combined_m:
                        ev_counter += 1
                        nev.event_index = ev_counter
                        new_page_res.events.append(nev)
                        new_analysis.events.append(nev)

                    lead_new_m = new_staves[0].measures[-1]
                    new_analysis.playback_measures.append(
                        PlaybackMeasure(
                            measure=lead_new_m,
                            beat_start=lead_new_m.beat_start,
                            beat_end=lead_new_m.beat_end,
                            repeat_pass=1,
                        )
                    )
                    cur_x += draw_mw

                new_page_res.staves.extend(new_staves)
                global_sys_idx += 1
                y_cur += (ref_top_off + ref_bot_off) + sys_gap_px

            painter.end()
            new_pixmaps.append(QPixmap.fromImage(canvas))
            new_analysis.pages.append(new_page_res)

        new_analysis.total_beats = orig_analysis.total_beats
        new_analysis.total_measures = orig_analysis.total_measures

        # 若原譜有反覆或導航跳躍記號，重算展開第 1/2 遍時間軸
        has_repeats = any(
            m.repeat_start or m.repeat_end or bool(m.nav_jump)
            for p in new_analysis.pages
            for st in p.staves
            for m in st.measures
        )
        if has_repeats:
            ScoreAnalyzer.rebuild_timeline(
                new_analysis,
                beats_per_measure=new_analysis.beats_per_measure,
                enable_repeats=new_analysis.enable_repeats,
            )

        return new_pixmaps, new_analysis
